import re
from pathlib import Path

import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.svm import LinearSVC

from ..eval.metrics_writer import per_class_report, write_metric

SEED = 42
MODEL_PATH = Path("models/categorise.joblib")
CATEGORIES = ["Groceries", "Food", "Travel", "Shopping", "Utilities",
              "Subscriptions", "EMI_Loan", "Health", "Other", "Transfer"]

# --- rule layer: txn_type ---------------------------------------------------

def _text(txn):
    return f"{txn.merchant_raw or ''} {txn.merchant_norm or ''}".lower()


def rule_txn_type(txn):
    """Return txn_type from rules, or None if no rule fires."""
    t = _text(txn)
    credit = txn.direction == "CREDIT"
    if credit and re.search(r"\bsalary\b|\bsal\b|payroll", t):
        return "SALARY"
    if credit and re.search(r"refund|reversal|cashback", t):
        return "REFUND"
    if re.search(r"\bself\b|own a/?c|own account", t):
        return "SELF_TRANSFER"
    if not credit and re.search(r"\bemi\b|loan", t):
        return "EMI"
    if re.search(r"\bp2p\b|upi.*(to|from)\s+\w+", t):
        return "P2P_TRANSFER"
    return None


TYPE_FROM_CATEGORY = {
    "Subscriptions": "SUBSCRIPTION",
    "Utilities": "BILL",
    "EMI_Loan": "EMI",
    "Transfer": "P2P_TRANSFER",
}


def resolve(txn, model_category, conf):
    """Combine rule txn_type + model category."""
    typ = rule_txn_type(txn)
    if typ in ("SELF_TRANSFER", "P2P_TRANSFER"):
        return "Transfer", typ, 1.0
    if typ == "SALARY":
        return "Other", typ, 1.0
    if typ == "EMI":
        return "EMI_Loan", typ, 1.0
    if typ is None:
        typ = TYPE_FROM_CATEGORY.get(model_category)
        if typ is None:
            typ = "OTHER_INCOME" if txn.direction == "CREDIT" else "PURCHASE"
    return model_category, typ, conf  # REFUND keeps model category (offsets purchase)


# --- model ------------------------------------------------------------------

def make_pipeline(kind):
    clf = (LogisticRegression(max_iter=1000, class_weight="balanced",
                              random_state=SEED)
           if kind == "logreg"
           else LinearSVC(class_weight="balanced", random_state=SEED))
    return Pipeline([
        ("tfidf", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4),
                                  lowercase=True, min_df=1)),
        ("clf", clf),
    ])


def to_text(txns):
    return [f"{t.merchant_norm or ''} {t.merchant_raw or ''}".strip() for t in txns]


def grouped_split(txns, seed=SEED):
    """~70/15/15 split, no merchant_norm in two parts."""
    groups = np.array([t.merchant_norm or "__none__" for t in txns])
    idx = np.arange(len(txns))
    gss = GroupShuffleSplit(n_splits=1, test_size=0.30, random_state=seed)
    train, rest = next(gss.split(idx, groups=groups))
    gss2 = GroupShuffleSplit(n_splits=1, test_size=0.50, random_state=seed)
    val_i, test_i = next(gss2.split(rest, groups=groups[rest]))
    return train, rest[val_i], rest[test_i]


def _confidence(pipe, X):
    clf = pipe.named_steps["clf"]
    if hasattr(clf, "predict_proba"):
        return pipe.predict_proba(X).max(axis=1)
    d = pipe.decision_function(X)
    e = np.exp(d - d.max(axis=1, keepdims=True))
    return (e / e.sum(axis=1, keepdims=True)).max(axis=1)


def run_e3(txns, split_name="synthetic_test", generator_version=None):
    """Train both models on train, pick on VAL, report once on TEST."""
    tr, va, te = grouped_split(txns)
    y = np.array([t.category for t in txns])
    X = np.array(to_text(txns), dtype=object)

    assert not (set(np.array([t.merchant_norm for t in txns])[tr])
                & set(np.array([t.merchant_norm for t in txns])[te])), "merchant leak"

    results, best_kind, best_f1 = {}, None, -1
    for kind in ("logreg", "linsvm"):
        pipe = make_pipeline(kind).fit(X[tr], y[tr])   # vectoriser fit on train only
        f1v = f1_score(y[va], pipe.predict(X[va]), average="macro", zero_division=0)
        results[kind] = {"val_macro_f1": float(f1v)}
        if f1v > best_f1:
            best_kind, best_f1 = kind, f1v

    # refit winner on train only (no val/test peeking), evaluate test once
    final = make_pipeline(best_kind).fit(X[tr], y[tr])
    pred = final.predict(X[te])
    labels = [c for c in CATEGORIES if c in set(y)]
    payload = {
        "chosen_model": best_kind,
        "candidates": results,
        "macro_f1": float(f1_score(y[te], pred, labels=labels,
                                   average="macro", zero_division=0)),
        "per_class": per_class_report(list(y[te]), list(pred), labels),
        "n_train": int(len(tr)), "n_val": int(len(va)), "n_test": int(len(te)),
        "unseen_merchants_only": True,
    }
    write_metric("E3", split_name, payload, n_samples=int(len(te)),
                 generator_version=generator_version)

    # artefact: refit on train+val for production use. Gitignored.
    deploy = make_pipeline(best_kind).fit(X[np.concatenate([tr, va])],
                                          y[np.concatenate([tr, va])])
    MODEL_PATH.parent.mkdir(exist_ok=True)
    joblib.dump(deploy, MODEL_PATH)
    return payload


# --- contract fn --------------------------------------------------------------

_pipe = None


def categorise(txn):
    """Contract: (category, txn_type, confidence)."""
    global _pipe
    if _pipe is None and MODEL_PATH.exists():
        _pipe = joblib.load(MODEL_PATH)
    if _pipe is None:
        return resolve(txn, "Other", 0.0)
    X = np.array(to_text([txn]), dtype=object)
    cat = str(_pipe.predict(X)[0])
    return resolve(txn, cat, float(_confidence(_pipe, X)[0]))
