
import warnings
from collections import defaultdict
from datetime import date, timedelta
from statistics import mean, median

from .recurring import detect_recurring, eligible
from .types import Forecast

DEFAULT_MODEL = "recurring_aware"
MODELS = ("seasonal_naive", "ets", "last_month", "mean3", "recurring_aware")
SPEC_MODELS = ("seasonal_naive", "ets")
SEASON = 12
TARGETS = ("expense", "net")

# Weekly-pattern forecasting configuration.
WEEKLY_LOOKBACK = 8
WEEKLY_MEDIAN_WINDOW = 4
DAYS_PER_MONTH = 30.4375


def _ym(t):
    return t.txn_date[:7]


def _next_month(ym, k=1):
    y, m = int(ym[:4]), int(ym[5:7])
    m += k
    y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
    return f"{y:04d}-{m:02d}"


def _month_range(first, last):
    out, cur = [], first
    while cur <= last:
        out.append(cur)
        cur = _next_month(cur)
    return out


def _signed(t):
    """Return (expense_paise, income_paise) for an eligible transaction."""
    if not eligible(t):
        return 0, 0

    if t.direction == "DEBIT":
        return t.amount_paise - getattr(t, "refunded_paise", 0), 0

    return 0, t.amount_paise


def monthly_totals(txns, exclude_ids=frozenset()):
    """Return monthly expense and income totals."""
    acc = defaultdict(lambda: {"expense": 0, "income": 0})

    for t in txns:
        if t.email_id in exclude_ids:
            continue

        expense, income = _signed(t)
        acc[_ym(t)]["expense"] += expense
        acc[_ym(t)]["income"] += income

    if not acc:
        return {}

    return {
        month: acc.get(month, {"expense": 0, "income": 0})
        for month in _month_range(min(acc), max(acc))
    }


def _full_months(txns):
    months = sorted({_ym(t) for t in txns})
    return _month_range(months[0], months[-1]) if months else []


def _level(vals, model):
    if not vals:
        return 0

    return vals[-1] if model == "last_month" else mean(vals[-3:])


def _seasonal_naive(y, h):
    n = len(y)

    if n < SEASON:
        return [y[-1]] * h

    return [
        y[n - SEASON + (k - 1) % SEASON]
        for k in range(1, h + 1)
    ]


def _ets(y, h):
    """Exponential smoothing with safe fallback to the last observation."""
    from statsmodels.tsa.holtwinters import ExponentialSmoothing

    n = len(y)

    if n < 4:
        return [y[-1]] * h

    kw = dict(trend="add", damped_trend=True)

    if n >= 2 * SEASON:
        kw.update(seasonal="add", seasonal_periods=SEASON)

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")

            fit = ExponentialSmoothing(
                [float(v) for v in y],
                **kw,
            ).fit()

            out = [float(v) for v in fit.forecast(h)]

        if not all(v == v for v in out):
            raise ValueError("Forecast contains NaN")

        return out

    except Exception:
        return [float(y[-1])] * h


def _weekly_observations(txns, exclude_ids=frozenset()):
    """
    Aggregate observed transaction weeks over the latest eight-week window.

    Weeks without transactions are not automatically treated as zero-spend
    weeks because the system cannot establish that the source data is complete.
    Expense and income observations are tracked separately.
    """
    if not txns:
        return [], []

    latest_date = max(date.fromisoformat(t.txn_date) for t in txns)

    latest_week = latest_date - timedelta(days=latest_date.weekday())
    cutoff = latest_week - timedelta(weeks=WEEKLY_LOOKBACK - 1)

    weekly_expenses = defaultdict(int)
    weekly_income = defaultdict(int)

    expense_weeks = set()
    income_weeks = set()

    for t in txns:
        if t.email_id in exclude_ids:
            continue

        if not eligible(t):
            continue

        txn_day = date.fromisoformat(t.txn_date)

        if txn_day < cutoff or txn_day > latest_date:
            continue

        week_start = txn_day - timedelta(days=txn_day.weekday())
        expense, income = _signed(t)

        if expense > 0:
            weekly_expenses[week_start] += expense
            expense_weeks.add(week_start)

        if income > 0:
            weekly_income[week_start] += income
            income_weeks.add(week_start)

    expense_values = [
        weekly_expenses[week]
        for week in sorted(expense_weeks)
    ]

    income_values = [
        weekly_income[week]
        for week in sorted(income_weeks)
    ]

    return expense_values, income_values


def _weekly_monthly_projection(weekly_values):
    """
    Convert the median of up to four latest observed weeks into a
    monthly estimate. Missing weeks are not inserted as zeroes.
    """
    if not weekly_values:
        return 0.0

    recent = weekly_values[-WEEKLY_MEDIAN_WINDOW:]
    typical_week = median(recent)

    return typical_week * DAYS_PER_MONTH / 7


def _recurring_monthly_amount(series, by_id, direction):
    """Convert recurring payments into equivalent monthly amounts."""
    monthly_total = 0.0

    multipliers = {
        "WEEKLY": DAYS_PER_MONTH / 7,
        "MONTHLY": 1,
        "QUARTERLY": 1 / 3,
        "ANNUAL": 1 / 12,
    }

    for item in series:
        if item.status != "ACTIVE":
            continue

        if not item.txn_email_ids:
            continue

        source_txn = by_id.get(item.txn_email_ids[0])

        if source_txn is None or source_txn.direction != direction:
            continue

        multiplier = multipliers.get(item.period, 1)

        monthly_total += item.typical_amount_paise * multiplier

    return monthly_total


def predict_path(txns, model, horizon=1, series=None):
    """
    Return monthly expense and net predictions in paise.

    recurring_aware uses recent weekly spending patterns converted into
    monthly estimates, with active recurring payments added separately.
    """
    months = _full_months(txns)

    if not months:
        return None

    totals = monthly_totals(txns)

    expenses = [
        totals.get(month, {"expense": 0})["expense"]
        for month in months
    ]

    incomes = [
        totals.get(month, {"income": 0})["income"]
        for month in months
    ]

    net = [
        income - expense
        for income, expense in zip(incomes, expenses)
    ]

    if model == "seasonal_naive":
        expense_forecast = _seasonal_naive(expenses, horizon)
        net_forecast = _seasonal_naive(net, horizon)

    elif model == "ets":
        expense_forecast = _ets(expenses, horizon)
        net_forecast = _ets(net, horizon)

    elif model in ("last_month", "mean3"):
        expense_level = _level(expenses, model)
        income_level = _level(incomes, model)

        expense_forecast = [expense_level] * horizon
        net_forecast = [income_level - expense_level] * horizon

    else:
        # Weekly-pattern recurring-aware forecast.
        series = detect_recurring(txns) if series is None else series

        active_series = [
            item for item in series
            if item.status == "ACTIVE"
        ]

        by_id = {
            t.email_id: t
            for t in txns
        }

        # Remove active recurring transactions from the weekly baseline
        # so they are not counted twice.
        recurring_ids = {
            txn_id
            for item in active_series
            for txn_id in item.txn_email_ids
        }

        weekly_expenses, weekly_income = _weekly_observations(
            txns,
            exclude_ids=recurring_ids,
        )

        weekly_expense_monthly = _weekly_monthly_projection(
            weekly_expenses
        )

        weekly_income_monthly = _weekly_monthly_projection(
            weekly_income
        )

        recurring_expense_monthly = _recurring_monthly_amount(
            active_series,
            by_id,
            "DEBIT",
        )

        recurring_income_monthly = _recurring_monthly_amount(
            active_series,
            by_id,
            "CREDIT",
        )

        expense_level = (
            weekly_expense_monthly + recurring_expense_monthly
        )

        income_level = (
            weekly_income_monthly + recurring_income_monthly
        )

        expense_forecast = [expense_level] * horizon
        net_forecast = [income_level - expense_level] * horizon

    expense_forecast = [
        max(0, int(round(value)))
        for value in expense_forecast
    ]

    net_forecast = [
        int(round(value))
        for value in net_forecast
    ]

    return {
        "expense": expense_forecast,
        "net": net_forecast,
    }


def predict(txns, model, series=None):
    """Return a one-month-ahead expense and net prediction."""
    path = predict_path(txns, model, 1, series)

    if path is None:
        return None

    return {
        target: path[target][0]
        for target in TARGETS
    }


def forecast(txns, horizon, model=DEFAULT_MODEL):
    """Forecast monthly expense and net for the next horizon months."""
    if horizon < 1 or not txns:
        return []

    path = predict_path(txns, model, horizon)

    if path is None:
        return []

    last = max(_ym(t) for t in txns)

    return [
        Forecast(
            _next_month(last, k),
            target,
            path[target][k - 1],
            model,
        )
        for k in range(1, horizon + 1)
        for target in TARGETS
    ]
