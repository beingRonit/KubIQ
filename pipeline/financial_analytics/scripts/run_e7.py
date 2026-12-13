import json
import sys

from pipeline.financial_analytics.src.eval.e7 import evaluate, tune_pct
from pipeline.financial_analytics.src.eval.fixtures import load_fake_txns
from pipeline.financial_analytics.src.eval.metrics_writer import write_metric

users = [load_fake_txns()]          # swap for generator TEST users
val_users = users                   # PLACEHOLDER: use generator VAL users, never TEST
pct = tune_pct(val_users)
res = evaluate(users, pct)
res["pct_tuned_on"] = "fixture (same data as eval; smoke test only)"
print(json.dumps(res, indent=2))
if "--write" in sys.argv:
    write_metric("E7", "synthetic_test", res, n_samples=res["n_injected"])
