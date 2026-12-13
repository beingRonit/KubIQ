import json
import sys
from pathlib import Path

from pipeline.financial_analytics.src.eval.e8 import evaluate
from pipeline.financial_analytics.src.eval.fixtures import load_fake_txns
from pipeline.financial_analytics.src.eval.metrics_writer import write_metric

FAKE24 = Path("tests/fixtures/fake_txns_24m.csv")
users = [load_fake_txns(FAKE24)]    # swap for generator TEST users (>= 24 months each)
res = evaluate(users)
print(json.dumps(res, indent=2))
if "--write" in sys.argv:
    write_metric("E8", "synthetic_backtest", res, n_samples=res["n_folds"]["h1"])
