from pipeline.financial_analytics.src.eval.fixtures import load_fake_txns
from pipeline.financial_analytics.src.models.categorise import run_e3
import sys

path = sys.argv[1] if len(sys.argv) > 1 else None
txns = load_fake_txns(path) if path else load_fake_txns()
out = run_e3(txns, generator_version="fixture" if not path else None)
print(out["chosen_model"], out["macro_f1"], out["n_test"])