"""Versioned E1 experiment on a frozen sender-family split.

This workflow never writes the historical pipeline/email_processing/models/e1.pkl or original E1
metrics. The final test function refuses a second execution after its lock is
created and records standard and heavy-noise E1/E2 results in one pass.
"""
from __future__ import annotations

import csv
import hashlib
import json
import pickle
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix, hstack
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, f1_score, precision_recall_fscore_support
from sklearn.naive_bayes import ComplementNB, MultinomialNB
from sklearn.svm import LinearSVC

from pipeline.email_processing.src.eval.metrics_writer import write_metric
from pipeline.email_processing.src.extract.fields import extract_fields
from pipeline.email_processing.src.models.classify import FLAGS

DEFAULT_DATASET = "data/email_processing/synthetic/stage5_v010_50_final"
DEFAULT_SPLIT = "data/splits/e1_split_v2.csv"
DEFAULT_VALIDATION = "results/e1_v2_validation.json"
DEFAULT_MODEL = "pipeline/email_processing/models/e1_v2.pkl"
DEFAULT_LOCK = "results/e1_v2_test.lock"
STRUCTURAL_NAMES = ["has_amount_pattern", "has_ref_pattern", "has_debit_credit_verb",
                    "has_otp_words", "has_due_or_offer_words", "has_percent_off", "has_url"]
FIELD_NAMES = ("amount_paise", "txn_date", "direction", "merchant_norm", "reference_id")
SYNTHETIC_METADATA = re.compile(r"(?i)(?:fam|tpl|usr|txn)_[a-z0-9_-]+|(?:debug|generated_by|template_id)")
DOMAIN_SUFFIX = re.compile(r"(?i)\.example\b|\.test\b")


def _read_split(path):
    with open(path, encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    mapping = {}
    for row in rows:
        if row["email_id"] in mapping:
            raise ValueError("duplicate email_id in frozen split")
        mapping[row["email_id"]] = (row["sender_family_id"], row["split"])
    return mapping


def _label_rows(dataset, split_map, requested):
    wanted = {email_id for email_id, (_, split) in split_map.items() if split in requested}
    out = []
    seen = set()
    with (Path(dataset) / "gt_emails.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            email_id = row["email_id"]
            if email_id not in wanted:
                continue
            if email_id in seen:
                raise ValueError("duplicate email_id in ground-truth labels")
            family, split = split_map[email_id]
            if family != row["sender_family_id"]:
                raise ValueError("split family does not match ground truth")
            row["split"] = split
            row["label"] = int(row["is_transaction"])
            seen.add(email_id)
            out.append(row)
    if seen != wanted:
        raise ValueError(f"split/GT email coverage mismatch: {len(wanted-seen)} missing labels")
    return out


def _load_bodies(dataset, email_ids):
    """Parse only requested JSONL rows; other families' bodies are not decoded."""
    wanted = set(email_ids)
    bodies = {}
    id_pattern = re.compile(r'"message_id"\s*:\s*"([^"]+)"')
    with (Path(dataset) / "emails.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            match = id_pattern.search(line)
            if match and match.group(1) in wanted:
                row = json.loads(line)
                bodies[row["message_id"]] = row
                if len(bodies) == len(wanted):
                    break
    if set(bodies) != wanted:
        raise ValueError(f"missing rendered emails for {len(wanted-set(bodies))} requested IDs")
    return bodies


def _text(email):
    return str(email.get("subject", "")) + " " + str(email.get("body_text", ""))


def _fit_vectors(texts, word_only=False):
    word = TfidfVectorizer(ngram_range=(1, 2), max_features=50000, min_df=2, sublinear_tf=True).fit(texts)
    if word_only:
        return word, None
    char = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), max_features=50000,
                           min_df=2, sublinear_tf=True).fit(texts)
    return word, char


def _matrix(texts, word, char=None):
    word_features = word.transform(texts)
    if char is None:
        return word_features
    flags = csr_matrix([[int(bool(pattern.search(text))) for pattern in FLAGS] for text in texts])
    return hstack([word_features, char.transform(texts), flags], format="csr")


def _metrics(y_true, y_pred):
    precision, recall, f1, support = precision_recall_fscore_support(
        y_true, y_pred, labels=[0, 1], zero_division=0)
    return {"precision": precision.tolist(), "recall": recall.tolist(), "f1": f1.tolist(),
            "macro_f1": float(f1.mean()), "confusion_matrix": confusion_matrix(
                y_true, y_pred, labels=[0, 1]).tolist(), "support": support.tolist()}


def _threshold_options(y_true, probabilities):
    options = []
    constrained = []
    for threshold in np.arange(0.05, 1.0, 0.01):
        pred = (probabilities >= threshold).astype(int)
        metric = _metrics(y_true, pred)
        options.append((metric["macro_f1"], float(threshold), metric))
        if metric["recall"][1] >= 0.95:
            constrained.append((metric["recall"][0], float(threshold), metric))
    chosen = max(options, key=lambda item: (item[0], item[1]))
    alt = max(constrained, key=lambda item: (item[0], item[1])) if constrained else None
    return chosen, alt


def _model_factories():
    return {
        "MultinomialNB": MultinomialNB,
        "LogisticRegression": lambda: LogisticRegression(class_weight="balanced", max_iter=1000, random_state=42),
        "LinearSVC": lambda: CalibratedClassifierCV(LinearSVC(class_weight="balanced", random_state=42), cv=3),
    }


def _model_weights(model):
    if hasattr(model, "coef_"):
        return model.coef_[0]
    if hasattr(model, "feature_log_prob_"):
        return model.feature_log_prob_[1] - model.feature_log_prob_[0]
    calibrated = getattr(model, "calibrated_classifiers_", [])
    if calibrated:
        weights = [item.estimator.coef_[0] for item in calibrated if hasattr(item.estimator, "coef_")]
        if weights:
            return np.mean(weights, axis=0)
    raise TypeError("selected classifier does not expose a linear feature ranking")


def _leakage_audit(model, word, char):
    weights = _model_weights(model)
    names = list(word.get_feature_names_out()) + list(char.get_feature_names_out()) + STRUCTURAL_NAMES
    if len(names) != len(weights):
        raise ValueError("feature names do not match selected classifier weights")
    ranked = sorted(range(len(weights)), key=lambda i: float(weights[i]))
    negative = [{"feature": names[i], "weight": float(weights[i])} for i in ranked[:25]]
    positive = [{"feature": names[i], "weight": float(weights[i])} for i in reversed(ranked[-25:])]
    audit = []
    for polarity, items in (("negative", negative), ("positive", positive)):
        for item in items:
            feature = item["feature"]
            if SYNTHETIC_METADATA.search(feature):
                verdict = "synthetic identifier/metadata signal; inspect for leakage"
            elif DOMAIN_SUFFIX.search(feature):
                verdict = "fictional domain-style token; held-out-family split prevents same-family overlap"
            else:
                verdict = "ordinary lexical/structural feature; manual review required"
            audit.append({"polarity": polarity, **item, "verdict": verdict})
    return {"top25_positive": positive, "top25_negative": negative, "review": audit,
            "synthetic_metadata_matches": sum(bool(SYNTHETIC_METADATA.search(x["feature"])) for x in positive + negative),
            "fictional_domain_matches": sum(bool(DOMAIN_SUFFIX.search(x["feature"])) for x in positive + negative)}


def _validation_errors(rows, bodies, predictions):
    by_template = defaultdict(list)
    for row, pred in zip(rows, predictions):
        if row["label"] == 0 and pred == 1:
            email = bodies[row["email_id"]]
            by_template[row["template_id"]].append({"email_id": row["email_id"],
                                                       "subject": email.get("subject", ""),
                                                       "body_text": email.get("body_text", "")})
    return [{"template_id": template, "false_positives": len(examples), "examples": examples[:3]}
            for template, examples in sorted(by_template.items(), key=lambda item: (-len(item[1]), item[0]))[:5]]


def _e2_field_stats(rows, bodies):
    levels = {"all": rows, **{name: [r for r in rows if r.get("noise_level") == name]
                              for name in ("clean", "moderate", "heavy")}}
    by_noise = {name: {} for name in levels}
    errors = {name: [] for name in levels}
    predictions = {row["email_id"]: (extract_fields(bodies[row["email_id"]]) or {}) for row in rows}
    for noise_name, selected in levels.items():
        for field in FIELD_NAMES:
            tp = fp = fn = 0
            support = absent = 0
            for row in selected:
                truth = row.get(field, "")
                pred = predictions[row["email_id"]]
                got = pred.get(field)
                present = truth not in (None, "")
                if present:
                    support += 1
                    expected = int(truth) if field == "amount_paise" else truth
                    if got is not None and got == expected:
                        tp += 1
                    else:
                        fn += 1
                        if got is not None:
                            fp += 1
                            if len(errors[noise_name]) < 20:
                                errors[noise_name].append({"email_id": row["email_id"], "field": field,
                                                           "kind": "wrong value"})
                        elif len(errors[noise_name]) < 20:
                            errors[noise_name].append({"email_id": row["email_id"], "field": field,
                                                       "kind": "missed"})
                else:
                    absent += 1
                    if got is not None:
                        fp += 1
                        if len(errors[noise_name]) < 20:
                            errors[noise_name].append({"email_id": row["email_id"], "field": field,
                                                       "kind": "unexpected extraction"})
            precision = tp / (tp + fp) if tp + fp else 0.0
            recall = tp / support if support else 0.0
            f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
            by_noise[noise_name][field] = {"support": support, "absent_by_design": absent,
                                           "correct": tp, "false_positive": fp, "missed": fn,
                                           "precision": precision, "recall": recall, "f1": f1}
    return {"standard": by_noise["all"], "heavy_noise": by_noise["heavy"],
            "by_noise_level": {k: by_noise[k] for k in ("clean", "moderate", "heavy")},
            "synthetic_error_examples": errors}


def evaluate_e2_train_validation(dataset=DEFAULT_DATASET, split_path=DEFAULT_SPLIT,
                                 out_path="results/e2_v2_validation.json"):
    """Evaluate the frozen E2 parser on new train/validation groups only."""
    out = Path(out_path)
    if out.exists():
        raise FileExistsError(f"refusing to overwrite E2-v2 validation report: {out}")
    split_map = _read_split(split_path)
    ground_truth = {s: [r for r in _label_rows(dataset, split_map, {s}) if r["label"] == 1]
                    for s in ("train", "validation")}
    wanted = {r["email_id"] for rows in ground_truth.values() for r in rows}
    txn_by_email = {}
    with (Path(dataset) / "gt_transactions.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["email_id"] in wanted:
                if row["email_id"] in txn_by_email:
                    raise ValueError("duplicate transaction ground truth for email")
                txn_by_email[row["email_id"]] = row
    if set(txn_by_email) != wanted:
        raise ValueError("train/validation transaction labels do not link 1:1 to transaction GT")
    result = {"source": "synthetic_validation", "dataset": dataset,
              "split_sha256": hashlib.sha256(Path(split_path).read_bytes()).hexdigest(),
              "test_families_accessed": False, "metrics": {}, "failure_examples": {}}
    for split, label_rows in ground_truth.items():
        bodies = _load_bodies(dataset, [r["email_id"] for r in label_rows])
        rows = []
        for label in label_rows:
            txn = txn_by_email[label["email_id"]]
            rows.append({**label, **{field: txn[field] for field in FIELD_NAMES}})
        report = _e2_field_stats(rows, bodies)
        result["metrics"][split] = {"n_transaction_emails": len(rows),
                                    "families": len({r["sender_family_id"] for r in rows}),
                                    **{k: v for k, v in report.items() if k != "synthetic_error_examples"}}
        result["failure_examples"][split] = report["synthetic_error_examples"]
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
    return result


def select_validation(dataset=DEFAULT_DATASET, split_path=DEFAULT_SPLIT,
                      out_path=DEFAULT_VALIDATION, model_path=DEFAULT_MODEL):
    """Fit vectorizers/models on train families and select only on validation."""
    out = Path(out_path)
    if out.exists():
        raise FileExistsError(f"refusing to overwrite frozen v2 validation config: {out}")
    if Path(model_path).exists():
        raise FileExistsError(f"refusing to overwrite existing v2 model: {model_path}")
    split_map = _read_split(split_path)
    train = _label_rows(dataset, split_map, {"train"})
    validation = _label_rows(dataset, split_map, {"validation"})
    if {r["label"] for r in train} != {0, 1} or {r["label"] for r in validation} != {0, 1}:
        raise ValueError("train and validation must each contain both classes")
    train_bodies = _load_bodies(dataset, [r["email_id"] for r in train])
    validation_bodies = _load_bodies(dataset, [r["email_id"] for r in validation])
    train_texts = [_text(train_bodies[r["email_id"]]) for r in train]
    validation_texts = [_text(validation_bodies[r["email_id"]]) for r in validation]
    y_train = np.asarray([r["label"] for r in train])
    y_validation = np.asarray([r["label"] for r in validation])

    comparisons = {}
    fitted = {}
    # Required historical-feature NB baseline, fit only on v2 training families.
    word_old, _ = _fit_vectors(train_texts, word_only=True)
    old = ComplementNB().fit(_matrix(train_texts, word_old), y_train)
    old_prob = old.predict_proba(_matrix(validation_texts, word_old))[:, 1]
    old_choice, old_alt = _threshold_options(y_validation, old_prob)
    comparisons["ComplementNB_old_features"] = {**old_choice[2], "threshold": old_choice[1],
        "threshold_max_negative_recall_positive_ge_095": old_alt[1] if old_alt else None,
        "feature_set": "word TF-IDF only (historical baseline)", "vectorizer_fit": "train only"}

    word, char = _fit_vectors(train_texts)
    x_train, x_validation = _matrix(train_texts, word, char), _matrix(validation_texts, word, char)
    for name, factory in _model_factories().items():
        model = factory().fit(x_train, y_train)
        probabilities = model.predict_proba(x_validation)[:, 1]
        chosen, alt = _threshold_options(y_validation, probabilities)
        comparisons[name] = {**chosen[2], "threshold": chosen[1],
            "threshold_max_negative_recall_positive_ge_095": alt[1] if alt else None,
            "alternative_metrics": alt[2] if alt else None,
            "feature_set": "word 1-2 + char_wb 3-5 + seven structural flags",
            "vectorizer_fit": "train only"}
        fitted[name] = (model, chosen[1], chosen[2])

    best = max(fitted, key=lambda name: (comparisons[name]["macro_f1"], name))
    model, threshold, selected_metrics = fitted[best]
    leakage = _leakage_audit(model, word, char)
    errors = _validation_errors(validation, validation_bodies,
                                (model.predict_proba(x_validation)[:, 1] >= threshold).astype(int))
    split_bytes = Path(split_path).read_bytes()
    config = {
        "experiment": "E1_v2", "source": "synthetic_validation", "dataset": dataset,
        "dataset_version": json.loads((Path(dataset) / "meta.json").read_text(encoding="utf-8")).get("generator_version"),
        "split_path": split_path, "split_sha256": hashlib.sha256(split_bytes).hexdigest(),
        "seed": 42, "families": {s: len({f for f, p in split_map.values() if p == s}) for s in ("train", "validation", "test")},
        "n_train": len(train), "n_validation": len(validation),
        "support_train": _metrics(y_train, y_train)["support"],
        "support_validation": _metrics(y_validation, y_validation)["support"],
        "validation_models": comparisons,
        "chosen_model": best, "chosen_threshold": threshold,
        "threshold_rule": "validation maximum macro-F1; ties choose higher threshold",
        "alternative_threshold_rule": "maximum negative recall subject to positive recall >= 0.95",
        "chosen_validation_metrics": selected_metrics,
        "validation_false_positive_templates": errors,
        "tfidf_leakage_audit": leakage,
        "test_families_loaded": False, "config_frozen": True,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    }
    # Refit only after validation selection; this model is versioned separately.
    train_and_validation = train + validation
    final_bodies = {**train_bodies, **validation_bodies}
    final_texts = [_text(final_bodies[r["email_id"]]) for r in train_and_validation]
    final_word, final_char = _fit_vectors(final_texts)
    final_model = _model_factories()[best]().fit(
        _matrix(final_texts, final_word, final_char),
        np.asarray([r["label"] for r in train_and_validation]))
    model_file = Path(model_path)
    if model_file.exists():
        raise FileExistsError(f"refusing to overwrite v2 model: {model_file}")
    model_file.parent.mkdir(parents=True, exist_ok=True)
    with model_file.open("xb") as stream:
        pickle.dump({"word": final_word, "char": final_char, "model": final_model,
                     "threshold": threshold, "model_name": best, "experiment": "E1_v2"}, stream)
    config["final_model_path"] = model_path
    config["final_model_sha256"] = hashlib.sha256(model_file.read_bytes()).hexdigest()
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(config, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
    return config


def _field_value(row, field):
    if field == "amount_paise":
        return int(row[field]) if row.get(field, "") else ""
    return row.get(field, "")


def run_test_once(dataset=DEFAULT_DATASET, split_path=DEFAULT_SPLIT,
                  validation_path=DEFAULT_VALIDATION, model_path=DEFAULT_MODEL,
                  out_path="results/e1_e2_v2_test_raw.json", lock_path=DEFAULT_LOCK):
    """Evaluate frozen E1/E2 once and include the heavy-noise subset in-pass."""
    lock = Path(lock_path)
    if lock.exists():
        raise RuntimeError("E1-v2 test lock exists; refusing another evaluation")
    config = json.loads(Path(validation_path).read_text(encoding="utf-8"))
    if not config.get("config_frozen") or config.get("chosen_model") is None:
        raise ValueError("validation config is not frozen")
    if config.get("split_sha256") != hashlib.sha256(Path(split_path).read_bytes()).hexdigest():
        raise ValueError("frozen split hash differs from validation config")
    model_file = Path(model_path)
    if hashlib.sha256(model_file.read_bytes()).hexdigest() != config.get("final_model_sha256"):
        raise ValueError("frozen v2 model hash differs from validation config")
    out = Path(out_path)
    if out.exists():
        raise FileExistsError(f"refusing to overwrite test result: {out}")
    # Fail early for malformed existing canonical metrics before the one test pass.
    metrics_path = Path("results/metrics.json")
    if metrics_path.exists():
        current = json.loads(metrics_path.read_text(encoding="utf-8-sig"))
        if not isinstance(current, dict):
            raise ValueError("existing metrics.json root is not an object")
    split_map = _read_split(split_path)
    # Persist a one-shot marker before touching held-out labels or bodies. If
    # persistence fails later, the marker remains and prevents a rerun.
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("x", encoding="utf-8") as stream:
        stream.write("running; test access started; do not rerun\n")
    test_rows = _label_rows(dataset, split_map, {"test"})
    if {r["label"] for r in test_rows} != {0, 1}:
        raise ValueError("test partition must contain both classes")
    test_bodies = _load_bodies(dataset, [r["email_id"] for r in test_rows])
    with model_file.open("rb") as stream:
        bundle = pickle.load(stream)
    if bundle.get("experiment") != "E1_v2":
        raise ValueError("model artifact is not E1_v2")
    text = [_text(test_bodies[r["email_id"]]) for r in test_rows]
    x_test = _matrix(text, bundle["word"], bundle["char"])
    probabilities = bundle["model"].predict_proba(x_test)[:, 1]
    predictions = (probabilities >= bundle["threshold"]).astype(int)
    labels = np.asarray([r["label"] for r in test_rows])
    e1 = {"standard_test": _metrics(labels, predictions),
          "heavy_noise_test": _metrics(labels[[r["noise_level"] == "heavy" for r in test_rows]],
                                       predictions[[r["noise_level"] == "heavy" for r in test_rows]]),
          "test_n": len(test_rows), "heavy_noise_n": sum(r["noise_level"] == "heavy" for r in test_rows),
          "families": len({r["sender_family_id"] for r in test_rows}),
          "heavy_noise_families": len({r["sender_family_id"] for r in test_rows if r["noise_level"] == "heavy"})}
    e2_test_rows = [r for r in test_rows if r["label"] == 1]
    e2_test_bodies = {r["email_id"]: test_bodies[r["email_id"]] for r in e2_test_rows}
    gt_tx = {}
    with (Path(dataset) / "gt_transactions.csv").open(encoding="utf-8", newline="") as stream:
        for txn in csv.DictReader(stream):
            if txn["email_id"] in e2_test_bodies:
                gt_tx[txn["email_id"]] = txn
    if set(gt_tx) != set(e2_test_bodies):
        raise ValueError("test transaction labels do not map one-to-one to GT transaction rows")
    e2_rows = []
    for row in e2_test_rows:
        txn = gt_tx[row["email_id"]]
        e2_rows.append({**row, "amount_paise": txn["amount_paise"],
                        "txn_date": txn["txn_date"], "direction": txn["direction"],
                        "merchant_norm": txn["merchant_norm"], "reference_id": txn["reference_id"]})
    e2 = _e2_field_stats(e2_rows, e2_test_bodies)
    result = {
        "source": "synthetic_test", "experiment": "E1_E2_v2", "test_run": 1,
        "dataset_version": config["dataset_version"], "split_sha256": config["split_sha256"],
        "seed": 42, "model": config["chosen_model"], "threshold": config["chosen_threshold"],
        "e1": e1, "e2": e2,
        "note": "Single held-out evaluation after split and validation-selected model config were frozen; standard and heavy-noise results were computed in the same pass.",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
    write_metric("E1_v2", "synthetic_test", {"source": "synthetic", **e1,
        "model": config["chosen_model"], "threshold": config["chosen_threshold"],
        "dataset_version": config["dataset_version"], "split_sha256": config["split_sha256"]})
    write_metric("E2_v2", "synthetic_test", {"source": "synthetic", **e2,
        "dataset_version": config["dataset_version"], "split_sha256": config["split_sha256"]})
    lock.write_text("complete\n", encoding="utf-8")
    return result
