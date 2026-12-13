import json
import os
import tempfile
from pathlib import Path

METRICS_PATH = Path("results/metrics.json")

SKELETON = {
    "schema_version": "1.0",
    "seed": 42,
    "generator": {"version": None, "n_users": None, "n_sender_families": None},
    "real_data": {"n_emails": None, "n_owners": None, "preliminary": None},
    "experiments": {
        "E1": {"synthetic_test": None, "real_test": None},
        "E2": {"synthetic_test": None, "real_test": None},
        "E3": {"synthetic_test": None, "real_test": None},
        "E4": {"synthetic_test": None},
        "E5": {"synthetic_test": None},
        "E6": {"synthetic_test": None},
        "E7": {"synthetic_test": None},
        "E8": {"synthetic_backtest": None},
        "E9": {"synthetic_to_real_drop": None},
        "E10": {"fleiss_kappa": None, "n_emails": None},
    },
    "limitations": [],
}


def _load(path):
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return json.loads(json.dumps(SKELETON))


def _atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, sort_keys=False)
        os.replace(tmp, path)  # atomic: no half-written file
    except Exception:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def write_metric(experiment_id, split_name, payload, path=METRICS_PATH,
                 seed=42, generator_version=None, n_samples=None):
    """Update one experiment/split. Stamps seed, generator version, sample size."""
    path = Path(path)
    data = _load(path)

    if experiment_id not in data["experiments"]:
        raise KeyError(f"unknown experiment {experiment_id}")

    data["seed"] = seed
    if generator_version is not None:
        data["generator"]["version"] = generator_version

    entry = dict(payload)
    if n_samples is not None:
        entry["n_samples"] = n_samples

    data["experiments"][experiment_id][split_name] = entry
    _atomic_write(path, data)


def per_class_report(y_true, y_pred, labels, min_support=10):
    """Per-class P/R/F1 + support. support < 10 -> unreliable."""
    from sklearn.metrics import precision_recall_fscore_support
    p, r, f, s = precision_recall_fscore_support(
        y_true, y_pred, labels=labels, zero_division=0
    )
    return {
        lab: {
            "precision": float(p[i]),
            "recall": float(r[i]),
            "f1": float(f[i]),
            "support": int(s[i]),
            "unreliable": bool(s[i] < min_support),
        }
        for i, lab in enumerate(labels)
    }


def add_limitation(text, path=METRICS_PATH):
    path = Path(path)
    data = _load(path)
    if text not in data["limitations"]:
        data["limitations"].append(text)
    _atomic_write(path, data)