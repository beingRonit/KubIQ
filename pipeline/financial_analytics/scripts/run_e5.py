import json
import sys

from pipeline.financial_analytics.src.eval.e5_e7 import evaluate
from pipeline.financial_analytics.src.eval.fixtures import load_fake_txns
from pipeline.financial_analytics.src.eval.metrics_writer import write_metric

users = [load_fake_txns()]          # swap for generator TEST users Day 8+
res = evaluate(users)
print(json.dumps(res, indent=2))
if "--write" in sys.argv:
    write_metric("E5", "synthetic_test", res["E5"], n_samples=res["E5"]["n_truth_series"])
    write_metric("E6", "synthetic_test", res["E6"], n_samples=res["E6"]["n_truth_anomalies"])
