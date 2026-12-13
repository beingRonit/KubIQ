from pipeline.financial_analytics.src.contracts import Txn
from pipeline.financial_analytics.src.eval.fixtures import load_fake_txns
from pipeline.financial_analytics.src.models.categorise import grouped_split, rule_txn_type, resolve


def _t(raw, norm, direction="DEBIT"):
    return Txn("e1", direction, 100, "INR", "2025-01-01", raw, norm, None, 1.0)


def test_no_merchant_leak():
    txns = load_fake_txns()
    tr, va, te = grouped_split(txns)
    m = lambda ix: {txns[i].merchant_norm for i in ix}
    assert not (m(tr) & m(va)) and not (m(tr) & m(te)) and not (m(va) & m(te))


def test_salary_rule():
    assert rule_txn_type(_t("ACME CORP SAL", "acme corp", "CREDIT")) == "SALARY"


def test_self_transfer_excluded_category():
    t = _t("SELF A/C", "self")
    assert resolve(t, "Shopping", 0.5)[:2] == ("Transfer", "SELF_TRANSFER")


def test_refund_keeps_category():
    t = _t("MYNTRA REFUND", "myntra", "CREDIT")
    assert resolve(t, "Shopping", 0.9)[:2] == ("Shopping", "REFUND")