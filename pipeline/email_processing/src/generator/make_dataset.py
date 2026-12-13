"""Synthetic financial-email generator (prototype).

Usage:
    python -m src.generator.make_dataset --seed 42 --users 1 --months 12 --out data/email_processing/synthetic/proto
"""
import argparse
import csv
import json
import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import List, Optional

from .families import FAMILIES
from .noise import apply_noise
from .personas import Persona, default_personas
from .templates import MONTH_FULL, NEGATIVE_KINDS, TEMPLATES, fmt_date, fmt_inr

GENERATOR_VERSION = "0.10.0"
NOISE_LEVELS = ["clean", "moderate", "heavy"]
NOISE_WEIGHTS = [0.5, 0.35, 0.15]
PAYEE_SUFFIXES = ["", "", " PVT LTD", " TECHNOLOGIES PVT LTD"]
P2P_NAMES = ["Rahul Sharma", "Priya Nair", "Amit Das", "Sunita Roy", "Karthik Iyer", "Meera Pillai"]


@dataclass
class Txn:
    key: str
    day: date
    direction: str
    amount_paise: int
    merchant_norm: str
    category: str
    txn_type: str
    ref: str
    baseline_amount_paise: Optional[int] = None


@dataclass
class Email:
    email_id: str
    user_id: str
    family: str
    template_id: str
    is_txn: bool
    noise: str
    sender_domain: str
    received_at: datetime
    subject: str
    body: str
    txn: Optional[Txn]
    ref_in_email: str
    hard_negative_match_txn_key: Optional[str] = None
    hard_negative_match_amount_paise: Optional[int] = None
    hard_negative_match_date: Optional[str] = None
    body_length_before_noise: int = 0


def add_months(start: date, m: int):
    idx = start.month - 1 + m
    return start.year + idx // 12, idx % 12 + 1


def clamp_day(year: int, month: int, day: int) -> date:
    return date(year, month, min(day, 28))


def with_mild_inflation(base_paise: int, month_index: int) -> int:
    """Simple 2% per elapsed year from the uninflated base; paise stays integral."""
    return base_paise * (100 + 2 * (month_index // 12)) // 100

def merchant_for_category(category: str, rng: random.Random) -> str:
    candidates = [
        info["merchant"]
        for info in FAMILIES.values()
        if info.get("role") == "merchant"
        and info.get("category") == category
        and not info.get("festival_only")
        and not info.get("recurrence_only")
        and not info.get("anomaly_only")
        and info.get("merchant")
    ]

    if not candidates:
        raise ValueError(f"No merchant families configured for category: {category}")

    return rng.choice(candidates)


def build_timeline(p: Persona, start: date, months: int, rng: random.Random) -> List[Txn]:
    txns: List[Txn] = []
    n = 0

    # Stable merchants for recurring transactions.
    utility_merchant = merchant_for_category("Utilities", rng)
    subscription_merchant = merchant_for_category("Subscriptions", rng)
    emi_merchant = merchant_for_category("EMI_Loan", rng) if p.emi_paise else None
    weekly_merchant = "WEEKSTREAM"
    quarterly_merchant = "QUARTERTEL"
    insurance_merchant = "SUREHARBOR"
    festive_merchant = "FESTIVE MARKET"
    festive_month = rng.choice([10, 11])
    has_festival_spend = rng.random() < 0.65

    def add(day, direction, amount, merchant, category, txn_type):
        nonlocal n
        n += 1
        ref = str(rng.randrange(10**11, 10**12))
        txns.append(
            Txn(
                f"{p.user_id}-X{n:05d}",
                day,
                direction,
                amount,
                merchant,
                category,
                txn_type,
                ref,
            )
        )

    # Deterministic skipped-payment months.
    utility_skips = {
        m for m in range(months)
        if rng.random() < 0.05
    }
    emi_skips = {
        m for m in range(months)
        if p.emi_paise and rng.random() < 0.05
    }

    # Recurring payment date variation.
    def shifted_day(year, month, base_day):
        shift = rng.randint(-3, 3)
        return clamp_day(year, month, max(1, base_day + shift))

    for m in range(months):
        y, mo = add_months(start, m)

        # Salary.
        add(
            clamp_day(y, mo, p.salary_day),
            "CREDIT",
            p.salary_paise,
            p.employer,
            "Other",
            "SALARY",
        )

        # Other declared transaction classes use the locked taxonomy.
        add(clamp_day(y, mo, rng.randint(2, 26)), "CREDIT",
            rng.randint(2500, 12000) * 100, "FREELANCE PROJECT", "Other", "OTHER_INCOME")
        add(clamp_day(y, mo, rng.randint(2, 26)), "DEBIT",
            rng.randint(500, 15000) * 100, "OWN ACCOUNTS", "Transfer", "SELF_TRANSFER")
        add(clamp_day(y, mo, rng.randint(2, 26)), "DEBIT",
            rng.randint(200, 4000) * 100, "SUREHARBOR", "Other", "OTHER")
        health_merchant = merchant_for_category("Health", rng)
        add(clamp_day(y, mo, rng.randint(2, 26)), "DEBIT",
            rng.randint(100, 2500) * 100, health_merchant, "Health", "PURCHASE")

        # Groceries.
        for _ in range(p.groceries_per_month):
            merchant = merchant_for_category("Groceries", rng)
            add(
                clamp_day(y, mo, rng.randint(1, 28)),
                "DEBIT",
                with_mild_inflation(rng.randint(300, 2500) * 100 + rng.choice([0, 50, 75]), m),
                merchant,
                "Groceries",
                "PURCHASE",
            )

        # Food.
        for _ in range(p.food_orders_per_month):
            merchant = merchant_for_category("Food", rng)
            add(
                clamp_day(y, mo, rng.randint(1, 28)),
                "DEBIT",
                with_mild_inflation(rng.randint(150, 900) * 100 + rng.choice([0, 50]), m),
                merchant,
                "Food",
                "PURCHASE",
            )

        # Shopping and refunds.
        for _ in range(p.shopping_per_month):
            d = clamp_day(y, mo, rng.randint(1, 24))
            amount = with_mild_inflation(rng.randint(500, 8000) * 100, m)
            merchant = merchant_for_category("Shopping", rng)

            add(d, "DEBIT", amount, merchant, "Shopping", "PURCHASE")

            if rng.random() < 0.15:
                add(
                    d + timedelta(days=rng.randint(3, 6)),
                    "CREDIT",
                    amount,
                    merchant,
                    "Shopping",
                    "REFUND",
                )

        # Cabs and travel.
        for _ in range(p.cabs_per_month):
            merchant = merchant_for_category("Travel", rng)
            add(
                clamp_day(y, mo, rng.randint(1, 28)),
                "DEBIT",
                with_mild_inflation(rng.randint(80, 600) * 100, m),
                merchant,
                "Travel",
                "PURCHASE",
            )

        # Electricity bill. Occasional missed payment.
        if m not in utility_skips:
            season = 1.6 if mo in (4, 5, 6) else 1.0
            bill = (
                int(p.electricity_base_paise * season * rng.uniform(0.9, 1.1))
                // 100 * 100
            )

            add(
                shifted_day(y, mo, 10),
                "DEBIT",
                bill,
                utility_merchant,
                "Utilities",
                "BILL",
            )

        # OTT subscription.
        if p.ott_billing_cycle == "MONTHLY":
            ott = p.ott_price_paise + (
                p.ott_hike_paise if m >= p.ott_hike_month else 0
            )

            add(
                shifted_day(y, mo, 5),
                "DEBIT",
                ott,
                subscription_merchant,
                "Subscriptions",
                "SUBSCRIPTION",
            )

        elif p.ott_billing_cycle == "ANNUAL":
            if m >= p.ott_start_month and (m - p.ott_start_month) % 12 == 0:
                monthly_price = p.ott_price_paise + (
                    p.ott_hike_paise if m >= p.ott_hike_month else 0
                )

                add(
                    clamp_day(y, mo, 5),
                    "DEBIT",
                    monthly_price * 12,
                    subscription_merchant,
                    "Subscriptions",
                    "SUBSCRIPTION",
                )

        else:
            raise ValueError(
                f"Unsupported OTT billing cycle: {p.ott_billing_cycle}"
            )

        # EMI. Occasional missed payment.
        if p.emi_paise and m not in emi_skips:
            add(
                shifted_day(y, mo, p.emi_day),
                "DEBIT",
                p.emi_paise,
                emi_merchant,
                "EMI_Loan",
                "EMI",
            )

        # P2P transfers.
        for _ in range(p.p2p_per_month):
            add(
                clamp_day(y, mo, rng.randint(1, 28)),
                "DEBIT",
                rng.randint(200, 5000) * 100,
                rng.choice(P2P_NAMES).upper(),
                "Transfer",
                "P2P_TRANSFER",
            )

        # Weekly subscription, anchored to the first Monday-like weekly date.
        first_day = start + timedelta(days=4)
        if m == 0:
            weekly_dates = []
            day = first_day
            end_year, end_month = add_months(start, months)
            end_date = date(end_year, end_month, 1)
            while day < end_date:
                weekly_dates.append(day)
                day += timedelta(days=7)
        for weekly_day in weekly_dates:
            if weekly_day.year == y and weekly_day.month == mo:
                add(weekly_day, "DEBIT", 12900, weekly_merchant, "Subscriptions", "SUBSCRIPTION")

        # Quarterly telecom bill: every third month, on a fixed day.
        if m % 3 == 0:
            add(clamp_day(y, mo, 15), "DEBIT", 89900, quarterly_merchant,
                "Utilities", "BILL")

        # Annual insurance: premiums at month 1 and each 12 months thereafter.
        if m % 12 == 0:
            add(clamp_day(y, mo, 20), "DEBIT", 240000, insurance_merchant,
                "Other", "BILL")

        # Variable festive-season participation, modeled in October or November.
        if has_festival_spend and mo == festive_month:
            fest_amount = with_mild_inflation(rng.randint(1200, 9000) * 100, m)
            add(clamp_day(y, mo, rng.randint(5, 25)), "DEBIT", fest_amount,
                festive_merchant, "Shopping", "PURCHASE")

    txns.sort(key=lambda t: t.day)
    return txns


# (family, kind) of the primary email, then secondary emissions (family, kind, probability or 'dup')

def emission_plan(t: Txn):
    """Return primary and secondary email emissions for a transaction."""
    bank = bank_for_user(t.key.split("-")[0])

    if t.txn_type == "SALARY":
        return (bank, "credit"), [("acmepay", "salary", 0.7)]

    if t.txn_type == "P2P_TRANSFER":
        return (bank, "debit_upi"), [("paywave", "sent", "dup")]
    if t.txn_type == "SELF_TRANSFER":
        return ("cardcrest", "self_transfer"), [(bank, "self_transfer", 0.8)]
    if t.txn_type == "OTHER_INCOME":
        return ("acmepay", "other_income"), [(bank, "credit", 0.8)]

    merchant_family = next(
        (
            family_id
            for family_id, info in FAMILIES.items()
            if info.get("role") == "merchant"
            and info.get("merchant") == t.merchant_norm
        ),
        None,
    )

    if merchant_family is None:
        raise ValueError(
            f"No sender family configured for merchant: {t.merchant_norm}"
        )

    kind_by_type = {
        "PURCHASE": "receipt",
        "REFUND": "refund",
        "BILL": "paid",
        "SUBSCRIPTION": "renewal",
        "EMI": "emi",
        "OTHER": "paid",
    }

    kind = kind_by_type.get(t.txn_type)

    if kind is None:
        raise ValueError(f"No template kind configured for transaction: {t.txn_type}")

    secondaries = [(bank, "credit" if t.direction == "CREDIT" else "debit_upi", 0.8)]

    if t.txn_type == "PURCHASE":
        secondaries.append(("paywave", "sent", "dup"))
        secondaries.append(("cardcrest", "purchase", 0.35))

    return (merchant_family, kind), secondaries


def make_ctx(rng, t: Optional[Txn], amount_paise: int, day: date, payee: str, period: str, ref: str):
    astyle, dstyle = rng.randrange(4), rng.randrange(4)
    return {
        "amt": fmt_inr(amount_paise, astyle),
        "amt2": fmt_inr(rng.randint(20000, 90000) * 100, astyle),
        "date": fmt_date(day, dstyle),
        "ref": ref,
        "order": str(rng.randrange(10**7, 10**8)),
        "acct": "XX" + str(rng.randrange(1000, 9999)),
        "bal": fmt_inr(rng.randint(5000, 90000) * 100 + rng.randint(0, 99), astyle),
        "payee": payee,
        "period": period,
        "otp": str(rng.randrange(100000, 999999)),
    }


def render(rng, family, kind, ctx):
    templates = TEMPLATES[(family, kind)]
    i = rng.randrange(len(templates))
    subject, body = templates[i](ctx)
    if ctx.get("date") and ctx["date"] not in body:
        body += f"\nDate: {ctx['date']}\nTransaction details follow."
    before_noise_length = len(body)
    level = rng.choices(NOISE_LEVELS, NOISE_WEIGHTS)[0]
    subject, body = apply_noise(subject, body, level, rng, protected=(ctx.get("amt", ""), ctx.get("date", "")))
    return f"{family}_{kind}_t{i + 1}", level, subject, body, before_noise_length


def bank_for_user(user_id: str) -> str:
    banks = sorted(k for k, value in FAMILIES.items() if value.get("role") == "bank")
    return banks[(int(user_id[1:]) - 1) % len(banks)]


def at_time(rng, day: date, extra_minutes: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, rng.randint(6, 22), rng.randint(0, 59)) + timedelta(minutes=extra_minutes)

def inject_amount_spikes(
    txns: List[Txn],
    rng: random.Random,
) -> dict:
    """Inject reproducible anomalies; evidence is captured before mutation."""
    details = {}
    txns.sort(key=lambda t: (t.day, t.key))
    anomalous_keys = set()
    def add_detail(t, typ, baseline, original, count, hist, observed=None, **extra):
        obs = t.amount_paise if observed is None else observed
        details[t.key] = dict(anomaly_type=typ, baseline_amount_paise=baseline,
            severity_ratio=(obs / baseline if baseline else 0.0), observed_amount_paise=obs,
            original_amount_paise=original, history_count=count,
            history_keys=";".join(x.key for x in hist), user_id=t.key.split("-")[0],
            merchant_norm=t.merchant_norm, anomaly_date=t.day.isoformat(), **extra)

    # Same-user/merchant, past-only, at least 3 normal purchases, median of latest 5.
    for target in txns:
        if target.direction != "DEBIT" or target.txn_type != "PURCHASE":
            continue
        hist = [x for x in txns if x.key != target.key and x.day < target.day and
                x.merchant_norm == target.merchant_norm and x.direction == "DEBIT" and
                x.txn_type == "PURCHASE" and x.key not in anomalous_keys]
        hist = hist[-5:]
        if len(hist) < 3:
            continue
        vals = sorted(x.amount_paise for x in hist)
        baseline = vals[len(vals)//2]
        original = target.amount_paise
        modified = baseline * rng.randint(4, 6)
        if modified / baseline < 3:
            continue
        target.baseline_amount_paise = original
        target.amount_paise = modified
        add_detail(target, "AMOUNT_SPIKE", baseline, original, len(hist), hist)
        anomalous_keys.add(target.key)
        break
    # New merchant: existing user history >=5 across >=3 merchants; add unseen configured merchant.
    history = txns[:]
    if len(history) >= 5 and len({x.merchant_norm for x in history}) >= 3:
        known = {x.merchant_norm for x in history}
        candidates = [(fid,v) for fid,v in FAMILIES.items() if v.get("role") == "merchant" and
            v.get("merchant") and v["merchant"] not in known and not v.get("recurrence_only") and
            not v.get("festival_only") and (fid,"receipt") in TEMPLATES]
        if candidates:
            _,f = candidates[0]; d=history[-1].day + timedelta(days=1)
            t=Txn(f"{history[0].key.split('-')[0]}-AN001",d,"DEBIT",25000,f["merchant"],f["category"],"PURCHASE","AN001")
            txns.append(t); add_detail(t,"NEW_MERCHANT",0,t.amount_paise,len(history),[],prior_user_txn_count=len(history),prior_merchant_count=0,other_merchant_count=len(known))

    # An unusual burst follows a quiet history for a merchant already used by this user.
    txns.sort(key=lambda t:(t.day,t.key))
    for merchant in sorted({t.merchant_norm for t in txns}):
        hist=[x for x in txns if x.merchant_norm==merchant and x.txn_type=="BILL"]
        hist=[x for x in hist if x.key not in anomalous_keys]
        if len(hist)<3: continue
        event_day=hist[-1].day+timedelta(days=2)
        prior=[x for x in hist if x.day<event_day]
        if any((b.day-a.day).days<=1 for i,a in enumerate(prior) for b in prior[i+1:]): continue
        burst=[]
        for j in range(3):
            x=Txn(f"{hist[0].key.split('-')[0]}-UF{j+1:03d}",event_day,"DEBIT",hist[-1].amount_paise,merchant,"Utilities","BILL",f"UF{j+1:03d}")
            txns.append(x); burst.append(x); anomalous_keys.add(x.key)
        for x in burst:
            add_detail(x,"UNUSUAL_FREQUENCY",0,x.amount_paise,len(prior),prior,burst_count=3,window_hours=24,historical_max_24h=1,history_end=prior[-1].day.isoformat())
        break

    # Increase the latest eligible recurring utility bill against 3 earlier payments.
    for merchant in sorted({t.merchant_norm for t in txns}):
        bills=sorted((x for x in txns if x.merchant_norm==merchant and x.txn_type=="BILL" and x.key not in anomalous_keys),key=lambda x:(x.day,x.key))
        if len(bills)<4: continue
        target=bills[-1]; hist=[x for x in bills if x.day<target.day][-3:]
        if len(hist)<3: continue
        vals=sorted(x.amount_paise for x in hist); baseline=vals[1]; original=target.amount_paise
        target.amount_paise=max(original, (baseline*125+99)//100)
        if target.amount_paise*100 < baseline*125: continue
        target.baseline_amount_paise=original
        add_detail(target,"BILL_INCREASE",baseline,original,len(hist),hist,observed=target.amount_paise,history_end=hist[-1].day.isoformat())
        anomalous_keys.add(target.key); break
    return details

def build_emails(p: Persona, txns: List[Txn], start: date, months: int, rng: random.Random, dup_rate: float):
    emails: List[Email] = []
    n = 0

    def new_id():
        nonlocal n
        n += 1
        return f"{p.user_id}-E{n:05d}"

    for t in txns:
        primary, secondaries = emission_plan(t)
        plan = [(primary[0], primary[1], 1.0)] + secondaries
        for idx, (fam, kind, prob) in enumerate(plan):
            if prob == "dup":
                prob = dup_rate
            if rng.random() >= prob:
                continue
            merchant_receipt = fam in ("foodie", "freshkart", "shopnest", "cabgo", "brightpower", "streambox", "quickloan", "acmepay")
            if t.txn_type == "P2P_TRANSFER":
                payee = t.merchant_norm.title()
            elif t.txn_type == "SALARY":
                payee = t.merchant_norm
            elif t.txn_type == "OTHER_INCOME":
                payee = "FREELANCE PROJECT"
            elif t.txn_type == "SELF_TRANSFER":
                payee = "OWN ACCOUNTS"
            else:
                payee = t.merchant_norm + rng.choice(PAYEE_SUFFIXES)
            period = f"{MONTH_FULL[t.day.month - 1]} {t.day.year}"
            ref = "" if merchant_receipt else t.ref
            ctx = make_ctx(rng, t, t.amount_paise, t.day, payee, period, t.ref)
            tid, level, subject, body, original_len = render(rng, fam, kind, ctx)
            emails.append(Email(new_id(), p.user_id, fam, tid, True, level, FAMILIES[fam]["domain"],
                                at_time(rng, t.day, idx * rng.randint(0, 10)), subject, body, t, ref,
                                body_length_before_noise=original_len))

    # hard negatives, every month
    for m in range(months):
        y, mo = add_months(start, m)
        period = f"{MONTH_FULL[mo - 1]} {y}"
        negs = [("foodie", "promo", rng.randint(99, 299) * 100), ("streambox", "newsletter", p.ott_price_paise),
                ("exbank", "otp", rng.randint(100, 5000) * 100), ("exbank", "statement", rng.randint(20000, 90000) * 100),
                ("brightpower", "due", p.electricity_base_paise)]
        if rng.random() < 0.3:
            negs.append(("exbank", "failed", rng.randint(100, 5000) * 100))
        if rng.random() < 0.15:
            negs.append(("shopnest", "refund_initiated", rng.randint(500, 8000) * 100))
        for fam, kind, amount in negs:
            day = clamp_day(y, mo, rng.randint(1, 28))
            ctx = make_ctx(rng, None, amount, day, "FOODIE", period, str(rng.randrange(10**11, 10**12)))
            tid, level, subject, body, original_len = render(rng, fam, kind, ctx)
            emails.append(Email(new_id(), p.user_id, fam, tid, False, level, FAMILIES[fam]["domain"],
                                at_time(rng, day), subject, body, None, "",
                                body_length_before_noise=original_len))
                # Same-day, same-amount hard negative
        month_candidates = [
            t for t in txns
            if t.direction == "DEBIT"
            and t.txn_type == "PURCHASE"
            and t.day.year == y
            and t.day.month == mo
        ]

        if month_candidates:
            target = rng.choice(month_candidates)
            kind = "failed"
            fam = "exbank"

            ctx = make_ctx(
                rng, None, target.amount_paise, target.day,
                target.merchant_norm, period,
                str(rng.randrange(10**11, 10**12))
            )

            tid, level, subject, body, original_len = render(rng, fam, kind, ctx)

            hard_negative_email_id = new_id()

            emails.append(Email(
                hard_negative_email_id, p.user_id, fam, tid,
                False, level, FAMILIES[fam]["domain"],
                at_time(rng, target.day),
                subject, body, None, "",
                hard_negative_match_txn_key=target.key,
                hard_negative_match_amount_paise=target.amount_paise,
                hard_negative_match_date=target.day.isoformat(),
                body_length_before_noise=original_len,
            ))
    return emails


def write_csv(path: Path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--users", type=int, default=1)
    ap.add_argument("--months", type=int, default=12)
    ap.add_argument("--start", default="2025-01-01")
    ap.add_argument("--dup-rate", type=float, default=0.3)
    ap.add_argument("--out", default="data/email_processing/synthetic/proto")
    a = ap.parse_args(argv)

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    start = date.fromisoformat(a.start)
    personas = default_personas(a.users, random.Random(a.seed))

    all_emails: List[Email] = []
    series_rows = []
    anomaly_details_all = {}
    
    for p in personas:
        rng = random.Random(f"{a.seed}-{p.user_id}")
        txns = build_timeline(p, start, a.months, rng)
        anomaly_details_all.update(inject_amount_spikes(txns, rng))

        all_emails.extend(
            build_emails(p, txns, start, a.months, rng, a.dup_rate)
        )

        recurring_groups = {}

        for t in txns:
            if anomaly_details_all.get(t.key, {}).get("anomaly_type") == "UNUSUAL_FREQUENCY":
                continue
            if t.txn_type not in ("SALARY", "BILL", "SUBSCRIPTION", "EMI"):
                continue

            key = (t.merchant_norm, t.txn_type)
            recurring_groups.setdefault(key, []).append(t)

        for (merchant, txn_type), events in recurring_groups.items():
            events.sort(key=lambda t: t.day)
            if len(events) < 2:
                continue
            gaps = [(events[i + 1].day - events[i].day).days for i in range(len(events) - 1)]
            mean_gap = sum(gaps) / len(gaps)
            if 6 <= mean_gap <= 8:
                period_type = "WEEKLY"
            elif 80 <= mean_gap <= 100:
                period_type = "QUARTERLY"
            elif 350 <= mean_gap <= 380:
                period_type = "ANNUAL"
            else:
                period_type = "MONTHLY"
            if period_type == "ANNUAL" and len(events) < 2:
                continue
            if period_type != "ANNUAL" and len(events) < 3:
                continue

            amounts = sorted(t.amount_paise for t in events)

            series_rows.append([
                f"{p.user_id}-S{len(series_rows) + 1:03d}",
                p.user_id,
                merchant,
                period_type,
                amounts[len(amounts) // 2],
                events[0].day.isoformat(),
                events[-1].day.isoformat(),
                ";".join(t.day.isoformat() for t in events),
            ])


    all_emails.sort(key=lambda e: (e.received_at, e.email_id))

    with open(out / "emails.jsonl", "w", encoding="utf-8") as f:
        for e in all_emails:
            persona_type = personas[int(e.user_id[1:]) - 1].persona_type
            f.write(json.dumps({"message_id": e.email_id, "sender_domain": e.sender_domain,
                                "received_at": e.received_at.isoformat(), "subject": e.subject,
                                "body_text": e.body, "persona_type": persona_type,
                                "body_length_before_noise": e.body_length_before_noise}, ensure_ascii=False) + "\n")

    write_csv(out / "gt_emails.csv",
              ["email_id", "user_id", "sender_family_id", "template_id", "is_transaction", "noise_level"],
              [[e.email_id, e.user_id, e.family, e.template_id, int(e.is_txn), e.noise] for e in all_emails])
    write_csv(out / "gt_personas.csv", ["user_id", "persona_type"],
              [[p.user_id, p.persona_type] for p in personas])

    tx_rows, groups = [], {}
    for e in all_emails:
        if e.txn:
            t = e.txn
            txn_id = e.email_id.replace("-E", "-T")
            tx_rows.append([txn_id, e.email_id, e.user_id, t.direction, t.amount_paise, "INR", t.day.isoformat(),
                            t.merchant_norm, t.category, t.txn_type, t.key, e.ref_in_email])
            groups.setdefault(t.key, []).append(txn_id)
    write_csv(out / "gt_transactions.csv",
              ["txn_id", "email_id", "user_id", "direction", "amount_paise", "currency", "txn_date",
               "merchant_norm", "category", "txn_type", "dedup_group_id", "reference_id"], tx_rows)
    write_csv(out / "gt_dedup.csv", ["dedup_group_id", "txn_ids"],
    
              [[g, ";".join(ids)] for g, ids in groups.items() if len(ids) > 1])
    write_csv(out / "gt_recurring.csv",
              ["series_id", "user_id", "merchant_norm", "period_type", "typical_amount_paise", "start_date", "end_date", "events"],
              series_rows)
    anomaly_rows = [
        [e.email_id.replace("-E", "-T"), anomaly_details_all[e.txn.key]["anomaly_type"]]
        for e in all_emails if e.txn and e.txn.key in anomaly_details_all
    ]
    anomaly_detail_rows = [[key, d["anomaly_type"], d["baseline_amount_paise"],
        d["observed_amount_paise"], f"{d['severity_ratio']:.4f}", d["user_id"], d["merchant_norm"],
        d["anomaly_date"], d["original_amount_paise"], d["history_count"], d["history_keys"],
        d.get("prior_user_txn_count", ""), d.get("prior_merchant_count", ""),
        d.get("other_merchant_count", ""), d.get("burst_count", ""), d.get("window_hours", ""),
        d.get("historical_max_24h", ""), d.get("history_end", "")]
        for key,d in sorted(anomaly_details_all.items())]
    write_csv(out / "gt_anomaly_details.csv",
              ["dedup_group_id", "anomaly_type", "baseline_amount_paise", "anomaly_amount_paise", "severity_ratio",
               "user_id", "merchant_norm", "anomaly_date", "original_amount_paise", "history_count", "history_keys",
               "prior_user_txn_count", "prior_merchant_count", "other_merchant_count", "burst_count", "window_hours",
               "historical_max_24h", "history_end"],
              anomaly_detail_rows)
    hard_negative_rows = [
        [
            e.email_id,
            e.user_id,
            e.hard_negative_match_txn_key,
            e.hard_negative_match_amount_paise,
            e.hard_negative_match_date,
        ]
        for e in all_emails
        if e.hard_negative_match_txn_key is not None
    ]

    write_csv(
        out / "gt_hard_negatives.csv",
        ["negative_email_id", "user_id", "matched_dedup_group_id", "matched_amount_paise", "matched_date"],
        hard_negative_rows,
    )
    
    write_csv(
        out / "gt_anomalies.csv",
        ["txn_id", "anomaly_type"],
        anomaly_rows,
    )

    meta = {"generator_version": GENERATOR_VERSION, "seed": a.seed, "users": a.users, "months": a.months,
            "start": a.start, "dup_rate": a.dup_rate, "n_emails": len(all_emails),
            "n_transaction_emails": sum(e.is_txn for e in all_emails),
            "n_sender_families": len({e.family for e in all_emails}),
            "persona_counts": {kind: sum(p.persona_type == kind for p in personas)
                               for kind in ("student", "salaried", "freelancer", "family")}}
    (out / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
