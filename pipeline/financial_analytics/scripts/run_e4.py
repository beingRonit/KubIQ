import sys
from pipeline.financial_analytics.src.eval.fixtures import load_fake_txns
from pipeline.financial_analytics.src.eval.e4 import evaluate
from pipeline.financial_analytics.src.eval.metrics_writer import write_metric

users = [load_fake_txns()]          # swap for generator TEST users Day 8+
res = evaluate(users, 0.8)
print(res)
if "--write" in sys.argv:
    write_metric("E4", "synthetic_test", res, n_samples=res["true_pairs"])