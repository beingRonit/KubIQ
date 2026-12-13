from pipeline.financial_analytics.src.contracts import Txn
from pipeline.financial_analytics.src.analytics.dedup import dedup
from pipeline.financial_analytics.src.analytics.refunds import link_refunds
from pipeline.financial_analytics.src.eval.fixtures import load_fake_txns


def _t(eid, d, amt, raw, norm, ref=None, direction="DEBIT",
       typ="PURCHASE", cat="Food"):
    return Txn(eid, direction, amt, "INR", d, raw, norm, ref, 0.9,
               category=cat, txn_type=typ)


def test_shared_ref_merges_one_primary():
    a = _t("a", "2025-03-14", 50000, "ZOMATO", "zomato", "R1")
    b = _t("b", "2025-03-15", 50000, "ZOMATO ORDER", "zomato", "R1")
    dedup([a, b])
    assert a.dedup_group == b.dedup_group
    assert a.is_primary + b.is_primary == 1
    assert a.counts_in_totals + b.counts_in_totals == 1


def test_hard_negative_different_refs_not_merged():
    a = _t("a", "2025-10-07", 35000, "CHAI POINT", "chai point", "HN1")
    b = _t("b", "2025-10-07", 35000, "CHAI POINT", "chai point", "HN2")
    dedup([a, b])
    assert a.dedup_group != b.dedup_group


def test_hard_negative_missing_refs_not_merged():
    a = _t("a", "2025-10-07", 18000, "METRO CARD", "metro card")
    b = _t("b", "2025-10-07", 18000, "METRO CARD", "metro card")
    dedup([a, b])
    assert a.dedup_group != b.dedup_group


def test_cross_source_no_ref_merges():
    a = _t("a", "2025-05-01", 90000, "HDFC ALERT AJIO", "ajio")
    b = _t("b", "2025-05-01", 90000, "AJIO RECEIPT", "ajio")
    dedup([a, b], threshold=0.7)
    assert a.dedup_group == b.dedup_group


def test_transfer_excluded_from_totals():
    t = _t("a", "2025-03-12", 500000, "SELF", "self", "U1",
           typ="SELF_TRANSFER", cat="Transfer")
    dedup([t])
    assert t.counts_in_totals == 0


def test_refund_links_and_offsets_category():
    p = _t("p", "2025-04-03", 249900, "MYNTRA", "myntra", cat="Shopping")
    r = _t("r", "2025-04-12", 249900, "MYNTRA REFUND", "myntra",
           direction="CREDIT", typ="REFUND", cat="Other")
    link_refunds(dedup([p, r]))
    assert r.refund_of == "p" and r.category == "Shopping"


def test_unlinked_refund_stays_separate():
    r = _t("r", "2025-04-12", 100, "GHOST", "ghost",
           direction="CREDIT", typ="REFUND")
    link_refunds(dedup([r]))
    assert r.refund_of is None


def test_fixture_dup_groups_and_hard_negs():
    txns = dedup(load_fake_txns())
    by_truth = {}
    for t in txns:
        if t.truth_dup_group:
            by_truth.setdefault(t.truth_dup_group, []).append(t)
    for g in by_truth.values():
        assert len({t.dedup_group for t in g}) == 1
        assert sum(t.is_primary for t in g) == 1
    hn = [t for t in txns if t.truth_flag == "HARD_NEG"]
    assert len({t.dedup_group for t in hn}) == len(hn)