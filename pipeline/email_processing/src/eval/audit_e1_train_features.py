"""Train-only, non-selection feature audit for the frozen E1-v2 split.

This diagnostic fits fresh MultinomialNB and LogisticRegression models using
only the training partition. It never loads validation/test bodies or labels,
never persists a model, and never writes canonical metrics.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import numpy as np

from pipeline.email_processing.src.models import e1_v2
from pipeline.email_processing.src.generator.families import FAMILIES


GENERATOR_LIKE = re.compile(
    r"(?i)(?:\b333\b|\bhtml\b|\b(?:freshkart|shopnest|brightpower|foodie|"
    r"exbank|acmepay|streambox)\b)"
)
_BRAND_PATTERNS = [
    (brand, re.compile(r"(?i)(?<!\w)" + r"\s+".join(re.escape(part)
        for part in brand.split()) + r"(?!\w)"))
    for brand in sorted({entry["brand"] for entry in FAMILIES.values()})
]
INTERPRETATION = {
    "MultinomialNB": (
        "Signed difference in class-conditional log feature probabilities; positive "
        "values favor transaction class 1, negative values favor non-transaction class 0."
    ),
    "LogisticRegression": (
        "Signed linear coefficient for class 1 versus class 0; positive values favor "
        "transaction class 1, negative values favor non-transaction class 0."
    ),
}


def _feature_names(word, char):
    return (list(word.get_feature_names_out()) + list(char.get_feature_names_out())
            + list(e1_v2.STRUCTURAL_NAMES))


def _sender_brand_matches(features):
    return sorted({brand for feature in features for brand, pattern in _BRAND_PATTERNS
                   if pattern.search(feature)})


def _ranked_audit(model, model_name, word, char):
    weights = e1_v2._model_weights(model)
    names = _feature_names(word, char)
    if len(names) != len(weights):
        raise ValueError("feature names do not match diagnostic model weights")
    order = np.argsort(weights)
    negative = [{"feature": names[int(i)], "weight": float(weights[i])}
                for i in order[:25]]
    positive = [{"feature": names[int(i)], "weight": float(weights[i])}
                for i in order[-25:][::-1]]
    ranked = positive + negative
    identifiers = [item["feature"] for item in ranked
                   if e1_v2.SYNTHETIC_METADATA.search(item["feature"])]
    domains = [item["feature"] for item in ranked
               if e1_v2.DOMAIN_SUFFIX.search(item["feature"])]
    generator_signals = [item["feature"] for item in ranked
                         if GENERATOR_LIKE.search(item["feature"])]
    brand_matches = _sender_brand_matches([item["feature"] for item in ranked])
    interpretation = (INTERPRETATION.get(model_name)
                      or "Saved train-fit calibrated LinearSVC audit; weights are the average "
                         "of available calibrated linear estimators. Rankings are diagnostic, "
                         "not causal explanations.")
    return {
        "model": model_name,
        "audit_partition": "train",
        "fit_scope": "train-only diagnostic; no validation/test feature or label use",
        "weight_interpretation": interpretation,
        "top25_positive": positive,
        "top25_negative": negative,
        "ranked_identifier_or_debug_matches": identifiers,
        "ranked_domain_suffix_matches": domains,
        "ranked_generator_like_features": generator_signals,
        "ranked_sender_brand_matches": brand_matches,
        "limitations": [
            "Ranked feature inspection is not an exhaustive token, metadata, or template leakage audit.",
            "Correlated TF-IDF features are diagnostic signals and do not establish causality.",
        ],
    }


def audit_train_only(dataset="data/email_processing/synthetic/stage5_v010_50_final",
                     split_path="data/splits/e1_split_v2.csv",
                     validation_path="results/e1_v2_validation.json",
                     out_path="results/e1_train_only_leakage_audit.json"):
    """Fit NB/LR diagnostics on train only and preserve saved train-fit SVC audit."""
    config = json.loads(Path(validation_path).read_text(encoding="utf-8"))
    if not config.get("config_frozen"):
        raise ValueError("saved E1-v2 selection config is not frozen")
    split_file = Path(split_path)
    split_hash = hashlib.sha256(split_file.read_bytes()).hexdigest()
    if split_hash != config.get("split_sha256"):
        raise ValueError("split hash differs from frozen E1-v2 config")

    split_map = e1_v2._read_split(str(split_file))
    train_ids = {email_id for email_id, (_, part) in split_map.items()
                 if part == "train"}
    train_rows = e1_v2._label_rows(dataset, split_map, {"train"})
    if {row["email_id"] for row in train_rows} != train_ids:
        raise ValueError("training labels do not match training split IDs")
    bodies = e1_v2._load_bodies(dataset, train_ids)
    if set(bodies) != train_ids:
        raise ValueError("loaded email bodies are not exactly the training partition")

    texts = [e1_v2._text(bodies[row["email_id"]]) for row in train_rows]
    labels = np.asarray([row["label"] for row in train_rows])
    if set(labels.tolist()) != {0, 1}:
        raise ValueError("training partition must contain both classes for signed ranking")
    word, char = e1_v2._fit_vectors(texts)
    matrix = e1_v2._matrix(texts, word, char)

    models = {}
    for name in ("MultinomialNB", "LogisticRegression"):
        model = e1_v2._model_factories()[name]()
        model.fit(matrix, labels)
        models[name] = _ranked_audit(model, name, word, char)

    saved_linear = config.get("tfidf_leakage_audit")
    if not saved_linear:
        raise ValueError("saved validation config has no selected-model leakage audit")
    models["LinearSVC"] = {
        "model": "LinearSVC",
        "audit_partition": "train",
        "fit_scope": "preserved audit from frozen validation selection; fitted on train only",
        "weight_interpretation": (
            "Average coefficient weights across calibrated LinearSVC estimators; ranked "
            "weights are diagnostic, not causal explanations."
        ),
        "top25_positive": saved_linear["top25_positive"],
        "top25_negative": saved_linear["top25_negative"],
        "ranked_identifier_or_debug_matches": [
            x["feature"] for x in saved_linear["review"]
            if e1_v2.SYNTHETIC_METADATA.search(x["feature"])],
        "ranked_domain_suffix_matches": [
            x["feature"] for x in saved_linear["review"]
            if e1_v2.DOMAIN_SUFFIX.search(x["feature"])],
        "ranked_generator_like_features": [
            x["feature"] for x in saved_linear["review"]
            if GENERATOR_LIKE.search(x["feature"])],
        "ranked_sender_brand_matches": _sender_brand_matches(
            [x["feature"] for x in saved_linear["review"]]),
        "limitations": [
            "Reused from the saved train-fit validation-selection audit; not refit here.",
            "Ranked feature inspection is not an exhaustive token, metadata, or template leakage audit.",
            "Correlated TF-IDF features are diagnostic signals and do not establish causality.",
        ],
    }

    training_inputs = sorted(
        (row["email_id"], row["label"], texts[i])
        for i, row in enumerate(train_rows)
    )
    input_digest = hashlib.sha256(json.dumps(
        training_inputs, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")).hexdigest()
    supports = Counter(labels.tolist())
    result = {
        "audit": "E1 train-only ranked-feature leakage diagnostics",
        "audit_version": "1.0",
        "purpose": "Supplement the saved LinearSVC audit; not model selection or performance evaluation.",
        "dataset_version": config.get("dataset_version"),
        "dataset": str(dataset),
        "split_path": str(split_file),
        "split_sha256": split_hash,
        "training_partition": "train",
        "training_families": config["families"]["train"],
        "training_emails": len(train_rows),
        "training_class_support": {"non_transaction": supports[0],
                                   "transaction": supports[1]},
        "training_input_sha256": input_digest,
        "feature_extraction": {
            "word_tfidf": "word n-grams (1,2), max_features=50000, min_df=2, sublinear_tf=True",
            "char_tfidf": "char_wb n-grams (3,5), max_features=50000, min_df=2, sublinear_tf=True",
            "structural_flags": e1_v2.STRUCTURAL_NAMES,
            "fit_partition": "train only",
        },
        "diagnostic_models_saved": False,
        "validation_or_test_loaded": False,
        "models": models,
        "cross_model_findings": {
            "identifier_or_debug_features_in_ranked_top25": {
                name: model["ranked_identifier_or_debug_matches"] for name, model in models.items()},
            "domain_suffix_features_in_ranked_top25": {
                name: model["ranked_domain_suffix_matches"] for name, model in models.items()},
            "generator_like_features_in_ranked_top25": {
                name: model["ranked_generator_like_features"] for name, model in models.items()},
            "sender_brand_names_in_ranked_top25": {
                name: model["ranked_sender_brand_matches"] for name, model in models.items()},
            "interpretation": (
                "An empty ranked-match list means no matching token appeared in these top-25 lists; "
                "it does not establish absence elsewhere in the vocabulary or metadata."
            ),
        },
    }
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", default="data/email_processing/synthetic/stage5_v010_50_final")
    parser.add_argument("--split", default="data/splits/e1_split_v2.csv")
    parser.add_argument("--validation", default="results/e1_v2_validation.json")
    parser.add_argument("--out", default="results/e1_train_only_leakage_audit.json")
    args = parser.parse_args(argv)
    result = audit_train_only(args.dataset, args.split, args.validation, args.out)
    print(json.dumps({
        "output": args.out,
        "split_sha256": result["split_sha256"],
        "training_families": result["training_families"],
        "training_emails": result["training_emails"],
        "training_class_support": result["training_class_support"],
        "models": {
            name: {
                "identifier_or_debug_matches": len(item["ranked_identifier_or_debug_matches"]),
                "domain_suffix_matches": len(item["ranked_domain_suffix_matches"]),
                "generator_like_features": item["ranked_generator_like_features"],
                "sender_brand_names": item["ranked_sender_brand_matches"],
            } for name, item in result["models"].items()
        },
        "validation_or_test_loaded": result["validation_or_test_loaded"],
        "diagnostic_models_saved": result["diagnostic_models_saved"],
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
