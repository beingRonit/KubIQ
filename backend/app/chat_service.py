"""Read-only, profile-scoped grounded NLP chat service (no LLM, no dynamic SQL)."""
from __future__ import annotations

import calendar
import re
import sqlite3
from datetime import date, timedelta

# Keep this list identical to EXAMPLES in frontend/src/pages/Chat.jsx.
# Period-neutral wording only: the backend resolves an unspecified period to the
# profile's latest recorded month, so no hard-coded month or merchant belongs here.
_SUPPORTED_EXAMPLES = [
    "How much did I spend?",
    "What was my income?",
    "Which category had highest expenses?",
    "What were my largest expenses?",
    "Show my recurring payments.",
    "What anomalies were detected?",
    "What does my expense forecast look like?",
]

_MONTH_NAMES = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}

_CATEGORY_ALIASES = {
    "groceries": "Groceries", "grocery": "Groceries",
    "food": "Food", "dining": "Food", "restaurant": "Food", "cafe": "Food",
    "travel": "Travel", "flight": "Travel", "cab": "Travel", "transport": "Travel",
    "shopping": "Shopping", "retail": "Shopping",
    "utilities": "Utilities", "utility": "Utilities", "electricity": "Utilities", "water": "Utilities",
    "subscriptions": "Subscriptions", "subscription": "Subscriptions",
    "emi_loan": "EMI_Loan", "emi": "EMI_Loan", "loan": "EMI_Loan",
    "health": "Health", "medical": "Health", "pharmacy": "Health",
    "other": "Other",
    "transfer": "Transfer", "transfers": "Transfer",
}

_ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_ISO_MONTH_RE = re.compile(r"\b(\d{4}-(?:0[1-9]|1[0-2]))\b")
_YEAR_RE = re.compile(r"\b(20\d{2})\b")


def format_inr(paise: int) -> str:
    sign = "-" if paise < 0 else ""
    whole, frac = divmod(abs(int(paise)), 100)
    s = str(whole)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        s = ",".join(([head] if head else []) + parts + [tail])
    return f"{sign}\u20b9{s}.{frac:02d}"


def compute_summary(
    conn: sqlite3.Connection,
    profile_id: int,
    *,
    month: str | None = None,
    start: str | None = None,
    end: str | None = None,
) -> dict:
    """Compute server-side integer-paise summary for one profile (read-only)."""
    clauses = ["t.profile_id=?"]
    params: list[object] = [profile_id]
    if month:
        clauses.append("substr(t.txn_date,1,7)=?")
        params.append(month)
    if start:
        clauses.append("t.txn_date>=?")
        params.append(start)
    if end:
        clauses.append("t.txn_date<=?")
        params.append(end)

    rows = conn.execute(
        """SELECT t.id,t.direction,t.txn_type,t.category,t.amount_paise,t.is_primary,
                  t.counts_in_totals,t.linked_txn_id,e.processing_status
           FROM transactions AS t LEFT JOIN emails AS e ON e.id=t.email_id
           WHERE """ + " AND ".join(clauses) + " ORDER BY t.txn_date,t.id",
        params,
    ).fetchall()

    income = sum(
        r["amount_paise"]
        for r in rows
        if r["direction"] == "CREDIT"
        and r["txn_type"] in {"SALARY", "OTHER_INCOME"}
        and r["category"] != "Transfer"
        and r["is_primary"]
        and r["counts_in_totals"]
    )
    income_ids = [
        r["id"] for r in rows
        if r["direction"] == "CREDIT"
        and r["txn_type"] in {"SALARY", "OTHER_INCOME"}
        and r["category"] != "Transfer"
        and r["is_primary"]
        and r["counts_in_totals"]
    ]
    expenses = [
        r for r in rows
        if r["direction"] == "DEBIT"
        and r["is_primary"]
        and r["counts_in_totals"]
        and r["category"] != "Transfer"
        and r["txn_type"] not in {"P2P_TRANSFER", "SELF_TRANSFER"}
    ]
    expense_ids = [r["id"] for r in expenses]
    by_category: dict[str, int] = {}
    category_evidence: dict[str, list[int]] = {}
    for row in expenses:
        cat = row["category"]
        by_category[cat] = by_category.get(cat, 0) + row["amount_paise"]
        category_evidence.setdefault(cat, []).append(row["id"])

    linked_refunds = [
        r for r in rows
        if r["direction"] == "CREDIT"
        and r["txn_type"] == "REFUND"
        and r["linked_txn_id"] is not None
        and r["is_primary"]
        and r["counts_in_totals"]
    ]
    for refund in linked_refunds:
        purchase = conn.execute(
            "SELECT category FROM transactions WHERE id=? AND profile_id=?",
            (refund["linked_txn_id"], profile_id),
        ).fetchone()
        if purchase and purchase["category"] != "Transfer":
            cat = purchase["category"]
            by_category[cat] = by_category.get(cat, 0) - refund["amount_paise"]
            category_evidence.setdefault(cat, []).append(refund["id"])

    by_category = {k: v for k, v in by_category.items() if v != 0}
    expense = sum(by_category.values())
    refunds = sum(
        r["amount_paise"]
        for r in rows
        if r["direction"] == "CREDIT"
        and r["txn_type"] == "REFUND"
        and r["linked_txn_id"] is None
        and r["is_primary"]
        and r["counts_in_totals"]
    )
    return {
        "profile_id": profile_id,
        "month": month,
        "income_paise": income,
        "expense_paise": expense,
        "net_paise": income - expense,
        "refunds_unlinked_paise": refunds,
        "by_category": [{"category": k, "expense_paise": v} for k, v in sorted(by_category.items())],
        "excluded": {
            "transfers": sum(r["txn_type"] in {"P2P_TRANSFER", "SELF_TRANSFER"} or r["category"] == "Transfer" for r in rows),
            "duplicates": sum(not r["is_primary"] for r in rows),
            "pending_review": sum(r["processing_status"] == "NEEDS_REVIEW" for r in rows),
        },
        "_row_count": len(rows),
        "_evidence_ids": [r["id"] for r in rows],
        "_income_evidence_ids": income_ids,
        "_expense_evidence_ids": expense_ids,
        "_category_evidence": category_evidence,
    }


def _month_bounds(ym: str) -> tuple[str, str]:
    year, month = int(ym[:4]), int(ym[5:7])
    last_day = calendar.monthrange(year, month)[1]
    return f"{ym}-01", f"{ym}-{last_day:02d}"


def _extract_period(
    question_lower: str,
    conn: sqlite3.Connection,
    profile_id: int,
    *,
    req_from: str | None,
    req_to: str | None,
    today: date,
) -> tuple[dict, str | None, str | None, str | None, list[str]]:
    """Return (period_dict, month, start, end, notes)."""
    notes: list[str] = []
    if req_from or req_to:
        return {"from": req_from, "to": req_to}, None, req_from, req_to, notes

    dates = _ISO_DATE_RE.findall(question_lower)
    if len(dates) >= 2:
        d1, d2 = sorted(dates[:2])
        return {"from": d1, "to": d2}, None, d1, d2, notes
    if len(dates) == 1:
        return {"from": dates[0], "to": dates[0]}, None, dates[0], dates[0], notes

    months = _ISO_MONTH_RE.findall(question_lower)
    if len(months) >= 2:
        notes.append("Multiple months were mentioned; using the first specified month.")
    if months:
        ym = months[0]
        s, e = _month_bounds(ym)
        return {"from": s, "to": e, "month": ym}, ym, s, e, notes

    if "last month" in question_lower or "previous month" in question_lower:
        first_this = today.replace(day=1)
        last_prev = first_this - timedelta(days=1)
        ym = last_prev.strftime("%Y-%m")
        s, e = _month_bounds(ym)
        return {"from": s, "to": e, "month": ym}, ym, s, e, notes

    if "this month" in question_lower or "current month" in question_lower:
        ym = today.strftime("%Y-%m")
        s, e = _month_bounds(ym)
        return {"from": s, "to": e, "month": ym}, ym, s, e, notes

    if "this year" in question_lower or "current year" in question_lower:
        start_year = f"{today.year:04d}-01-01"
        end_year = today.isoformat()
        return {"from": start_year, "to": end_year, "year": today.year}, None, start_year, end_year, notes

    # Check named months (e.g., "march", "january 2025")
    matched_months = [
        (m_num, m_name)
        for m_name, m_num in _MONTH_NAMES.items()
        if re.search(rf"\b{re.escape(m_name)}\b", question_lower)
    ]
    if matched_months:
        unique_nums = sorted({num for num, _ in matched_months})
        if len(unique_nums) > 1:
            return {}, None, None, None, ["AMBIGUOUS_MONTH"]
        m_num = unique_nums[0]
        year_match = _YEAR_RE.search(question_lower)
        if year_match:
            year = int(year_match.group(1))
        else:
            latest = conn.execute(
                "SELECT MAX(txn_date) AS d FROM transactions WHERE profile_id=?",
                (profile_id,),
            ).fetchone()
            year = int(latest["d"][:4]) if latest and latest["d"] else today.year
            notes.append(f"No year specified; inferred {year} from profile history.")
        ym = f"{year:04d}-{m_num:02d}"
        s, e = _month_bounds(ym)
        return {"from": s, "to": e, "month": ym}, ym, s, e, notes

    # Default to latest transaction month in profile if any
    latest = conn.execute(
        "SELECT MAX(txn_date) AS d FROM transactions WHERE profile_id=?",
        (profile_id,),
    ).fetchone()
    if latest and latest["d"]:
        ym = latest["d"][:7]
        s, e = _month_bounds(ym)
        notes.append(f"No period specified; using latest active month {ym}.")
        return {"from": s, "to": e, "month": ym}, ym, s, e, notes

    ym = today.strftime("%Y-%m")
    s, e = _month_bounds(ym)
    return {"from": s, "to": e, "month": ym}, ym, s, e, notes


def _normalise_question(value: str) -> str:
    """Normalize conversational input without changing financial query text."""
    value = value.lower().strip()
    value = re.sub(r"[^\w\s]", "", value)
    return re.sub(r"\s+", " ", value)


# Conversational recognition runs on the normalised text (lowercase, punctuation
# removed) and only when the message carries no finance vocabulary, so a
# greeting prefix can never hijack a real financial question.
_FINANCE_HINTS_RE = re.compile(
    r"\b(spend|spends|spent|spending|expense|expenses|income|salary|earn|earned|"
    r"net|savings|refund|refunds|budget|transaction|transactions|category|"
    r"categories|categorisation|categorization|categorize|merchant|merchants|"
    r"recurring|subscription|subscriptions|anomaly|anomalies|forecast|forecasts|"
    r"bill|bills|payment|payments|cash\s*flow|balance)\b"
)
_KUBI_GREETING_RE = re.compile(
    r"^(?:(?:hi|hii+|hey|hello|yo|howdy)(?:\s+(?:there|kubi|buddy))*"
    r"|good\s+(?:morning|afternoon|evening|day)(?:\s+kubi)?)"
    r"(?:\s+(?:how\s+are\s+you(?:\s+doing)?|how\s+are\s+things|"
    r"hows\s+it\s+going|how\s+is\s+it\s+going))?$"
)
_KUBI_THANKS_RE = re.compile(
    r"^(?:(?:ok|okay|great|perfect|awesome|nice|alright)\s+)*"
    r"(?:thank\s+you|thankyou|thanks|thank\s+u|thx|ty|cheers|many\s+thanks)"
    r"(?:\s+(?:so\s+much|very\s+much|a\s+lot|a\s+ton|again|kubi))*$"
)
_KUBI_THANKS_PHRASES = {
    "that helps", "thats helpful", "that was helpful", "this helps",
    "appreciate it", "i appreciate it", "much appreciated",
    "thanks for the help", "thanks for your help", "that helped",
    "got it thanks", "great thanks", "okay thanks", "cool thanks",
}
_KUBI_IDENTITY_RE = re.compile(
    r"\b(?:who|what)\s+are\s+you\b"
    r"|\bwhat(?:s|\s+is)\s+your\s+name\b"
    r"|\bare\s+you\s+(?:kubi|a\s+bot|an\s+ai|a\s+robot|human)\b"
    r"|\btell\s+me\s+about\s+(?:yourself|you)\b"
    r"|\bintroduce\s+yourself\b"
)
_KUBI_CAPABILITY_RE = re.compile(
    r"\bwhat\s+can\s+you\s+do\b"
    r"|\bwhat\s+do\s+you\s+do\b"
    r"|\bhow\s+can\s+you\s+help\b"
    r"|\bwhat\s+can\s+i\s+ask\b"
    r"|\bwhat\s+(?:kind\s+of\s+)?questions\s+can\s+i\s+ask\b"
    r"|\byour\s+capabilit(?:y|ies)\b"
)
_KUBI_CREATOR_RE = re.compile(
    r"\bwho\s+(?:created|made|built)\s+you\b|\bwho\s+is\s+your\s+creator\b"
)
_KUBI_HOW_ARE_YOU_RE = re.compile(
    r"^(?:(?:hi|hii+|hey|hello|yo)\s+)?(?:how\s+are\s+you(?:\s+doing)?"
    r"|how\s+are\s+things|hows\s+it\s+going|how\s+is\s+it\s+going)(?:\s+kubi)?$"
)
_KUBI_CONFUSED_RE = re.compile(
    r"\b(?:im|i\s+am)\s+(?:confused|lost|not\s+sure)\b"
    r"|\bi\s+dont\s+(?:understand|get\s+it)\b"
    r"|\bnot\s+sure\s+what\s+to\s+ask\b"
)
_KUBI_AMBIGUOUS_RE = re.compile(
    r"^(?:i|a|hmm+|uh+|um+|eh+|yes|yeah|no|nope|ok|okay|what|why|how|huh|\?+)$"
)

_CAPABILITIES_ANSWER = (
    "I can help you with:\n"
    "• Total income and expenses\n"
    "• Recorded net cash flow\n"
    "• Spending by category and your highest-spending category\n"
    "• Your largest recorded expenses\n"
    "• Spending at a specific merchant\n"
    "• Detected recurring payments\n"
    "• Recorded unusual transactions\n"
    "• Saved expense forecasts\n\n"
    "I answer from the data saved in your KubIQ profile. I don't provide live bank balances or general-purpose answers."
)
_CLARIFICATION_ANSWER = (
    "It looks like I didn't get enough to work with there. I answer questions about "
    "your saved KubIQ records — for example \"How much did I spend?\", "
    "\"What was my income?\" or \"Show my recurring payments.\" What would you like to know?"
)


def _kubi_response(question: str) -> tuple[str, str] | None:
    """Return deterministic Kubi conversational responses; never query the database.

    Priority: thanks, identity, capabilities, creator, how-are-you, greeting,
    clarification. Any finance vocabulary skips this path entirely so supported
    financial questions keep their existing intent/query handling.
    """
    q = _normalise_question(question)
    if not q:
        return ("CLARIFICATION", _CLARIFICATION_ANSWER)
    if _FINANCE_HINTS_RE.search(q):
        return None
    if _KUBI_THANKS_RE.match(q) or q in _KUBI_THANKS_PHRASES:
        return (
            "THANKS",
            "You're welcome! I'm here whenever you need help understanding your finances.",
        )
    if _KUBI_IDENTITY_RE.search(q):
        return (
            "IDENTITY",
            "I'm Kubi, the personal finance assistant inside KubIQ. I explain the financial records saved in your active KubIQ profile — income, expenses, categories, recurring payments, unusual transactions and forecasts.",
        )
    if _KUBI_CAPABILITY_RE.search(q) or q == "help":
        return ("CAPABILITIES", _CAPABILITIES_ANSWER)
    if _KUBI_CREATOR_RE.search(q):
        return ("CREATOR", "I'm Kubi, the finance assistant built for KubIQ.")
    if _KUBI_HOW_ARE_YOU_RE.match(q):
        return (
            "GREETING",
            "I'm doing well, thanks for asking! I'm Kubi, your personal finance assistant. Ask me about your recorded income, expenses, categories, recurring payments or forecasts whenever you're ready.",
        )
    if _KUBI_GREETING_RE.match(q):
        return (
            "GREETING",
            "Hello! I'm Kubi, your personal finance assistant. I can help you understand your recorded income, expenses, spending categories, recurring payments, unusual transactions and forecasts. Try asking \"How much did I spend?\"",
        )
    if _KUBI_CONFUSED_RE.search(q) or _KUBI_AMBIGUOUS_RE.match(q):
        return ("CLARIFICATION", _CLARIFICATION_ANSWER)
    return None


# Words that mark a captured phrase as a question/ranking fragment rather than
# a merchant name, so arbitrary sentence tails cannot become merchant filters.
_MERCHANT_FRAGMENT_WORDS = {
    "did", "do", "does", "i", "me", "my", "you", "your", "we",
    "how", "much", "many", "which", "what", "where", "when",
    "spend", "spent", "spending", "expense", "expenses",
    "transaction", "transactions", "payment", "payments",
    "merchant", "merchants", "rank", "ranking",
    "most", "more", "least", "highest", "lowest", "top", "biggest", "largest",
    "total", "all", "tell", "show", "give", "please",
}

# A "spend at …" shaped question is a merchant lookup even when the captured
# phrase fails validation; it must not fall through to a monthly summary.
_MERCHANT_QUERY_RE = re.compile(
    r"\b(?:spend|spent|spending)\s+at\b|\btransactions\s+at\b|\bmerchant\s*:"
)

# Merchant ranking has no implemented calculation. Recognise the common
# phrasings so they never degrade into a bogus merchant lookup.
_MERCHANT_RANKING_RE = re.compile(
    r"\b(?:top|highest|lowest|most|least|biggest|largest)\s+(?:\w+\s+){0,2}merchants?\b"
    r"|\bmerchant\s+(?:rank|ranking)\b"
    r"|\bby\s+merchant\b"
    r"|\b(?:which|what)\s+merchants?\b.*\b(?:most|least|highest|lowest|top|biggest|largest)\b"
    r"|\bwhere\s+(?:did|do|have)\s+i\s+spend\s+(?:the\s+)?(?:most|least)\b"
    r"|\b(?:most|least)\s+expensive\s+merchants?\b"
)


def _extract_merchant_filter(question_lower: str) -> str | None:
    """Extract a merchant phrase for a parameterized, profile-scoped lookup."""
    # Only explicit "spend at <merchant>" / "merchant: <name>" shapes qualify;
    # a bare "merchant ..." capture used to swallow whole question tails.
    patterns = (
        r"\bspend\s+at\s+(.+)$",
        r"\bspent\s+at\s+(.+)$",
        r"\bspending\s+at\s+(.+)$",
        r"\btransactions\s+at\s+(.+)$",
        r"\bmerchant\s*:\s*(.+)$",
    )
    candidate = None
    for pattern in patterns:
        match = re.search(pattern, question_lower)
        if match:
            candidate = match.group(1).strip().rstrip(" .?!,")
            break
    if not candidate or candidate in {"spend", "spending", "expenses", "expense", "transactions", "payments"}:
        return None

    period_suffixes = (
        r"\s+(?:(?:in|during|for)\s+)?(?:this|last|current|previous)\s+month$",
        r"\s+(?:(?:in|during|for)\s+)?(?:this|last)\s+year$",
        r"\s+(?:in|during|for)\s+20\d{2}(?:-\d{2}(?:-\d{2})?)?$",
        r"\s+(?:in|during|for)\s+(?:january|february|march|april|may|june|july|august|september|october|november|december)(?:\s+20\d{2})?$",
    )
    for suffix in period_suffixes:
        candidate = re.sub(suffix, "", candidate, flags=re.IGNORECASE).strip()
    candidate = candidate.rstrip(" .?!,").strip()
    if not candidate:
        return None
    words = candidate.split()
    if len(words) > 5 or len(candidate) > 48:
        return None
    if any(word in _MERCHANT_FRAGMENT_WORDS for word in words):
        return None
    if not any(word.isalpha() and len(word) >= 2 for word in words):
        return None
    return candidate


def _detect_intent(question_lower: str) -> tuple[str, dict]:
    # Explicit unsupported / out-of-scope checks first
    if _MERCHANT_RANKING_RE.search(question_lower):
        return "UNSUPPORTED", {"reason": "Merchant ranking analytics are not implemented in KubIQ."}
    if re.search(r"\bspending\s+trend|\btrend\b|\bmonth[- ]over[- ]month|\bgrowth\b", question_lower):
        return "UNSUPPORTED", {"reason": "Standalone spending-trend calculations are not implemented in KubIQ."}
    if re.search(r"\b(gmail|mbox|oauth|raw\s+email|email\s+body)\b", question_lower):
        return "UNSUPPORTED", {"reason": "Gmail/mbox ingestion and raw email body access are disabled."}

    if "category" not in question_lower and re.search(
        r"\b(?:largest|biggest)\s+(?:individual\s+)?expenses?\b|"
        r"\btop\s+(?:\d+\s+)?expenses?\b|"
        r"\bmost\s+expensive\s+(?:transaction|purchase)\b|"
        r"\bhighest\s+(?:single|individual)\s+expense\b",
        question_lower,
    ):
        count_match = re.search(r"\btop\s+(\d+)\s+expenses?\b", question_lower)
        return "LARGEST_EXPENSES", {"limit": min(max(int(count_match.group(1)), 1), 10) if count_match else 5}

    merchant = _extract_merchant_filter(question_lower)
    if merchant is not None or re.search(r"\bmerchant\b", question_lower) or _MERCHANT_QUERY_RE.search(question_lower):
        return "MERCHANT_SPENDING", {"merchant": merchant}

    if re.search(r"\b(forecast|predict(?:ion|s)?|projection|expected\s+spend|future\s+spend)\b", question_lower):
        return "FORECAST", {}
    if re.search(r"\b(anomal(?:y|ies)|unusual|spike(?:s)?|bill\s+increase|suspicious|flagged|alert(?:s)?)\b", question_lower):
        return "ANOMALIES", {}
    if re.search(r"\b(recurring|subscription|subscriptions|regular\s+payment(?:s)?|auto[- ]?debit|cadence)\b", question_lower):
        # Distinguish "how much did I spend on Subscriptions" from "show my recurring payments"
        if re.search(r"\b(how\s+much|spend(?:ing)?|spent|expense(?:s)?|categor(?:y|ies))\b", question_lower) and "recurring" not in question_lower:
            pass
        else:
            return "RECURRING_PAYMENTS", {}

    matched_category = None
    for alias, canonical in _CATEGORY_ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", question_lower):
            matched_category = canonical
            break

    category_context = re.search(
        r"\b(categor(?:y|ies)|highest|top\s+spend(?:ing)?|breakdown|spend(?:ing)?|spent|expense(?:s)?)\b",
        question_lower,
    )
    if category_context and (matched_category or re.search(r"\b(categor(?:y|ies)|highest|top\s+spend(?:ing)?|breakdown)\b", question_lower)):
        return "CATEGORY_SPENDING", {"category": matched_category}

    if re.search(r"\b(spend(?:ing)?|spent|expense|expenses|income|salary|earn|earned|net|savings|refund|refunds|summary|overview|total|financial activity)\b", question_lower):
        focus = "summary"
        if re.search(r"\b(income|salary|earn|earned)\b", question_lower) and not re.search(r"\b(spend|spent|expense|net)\b", question_lower):
            focus = "income"
        elif re.search(r"\b(net|savings)\b", question_lower):
            focus = "net"
        elif re.search(r"\b(refund|refunds)\b", question_lower):
            focus = "refunds"
        elif re.search(r"\b(spend|spent|expense|expenses)\b", question_lower):
            focus = "expense"
        return "MONTHLY_SUMMARY", {"focus": focus}

    return "UNSUPPORTED", {"reason": "I could not map that question to a supported KubIQ query."}


def answer_chat_query(
    conn: sqlite3.Connection,
    profile_id: int,
    question: str,
    *,
    req_from: str | None = None,
    req_to: str | None = None,
    today: date | None = None,
) -> dict:
    """Execute one bounded, read-only, profile-scoped chat query."""
    today = today or date.today()
    q_lower = question.strip().lower()

    conversational = _kubi_response(question)
    if conversational:
        intent, answer = conversational
        return {
            "profile_id": profile_id,
            "answer": answer,
            "intent": intent,
            "period": {"from": None, "to": None, "month": None, "label": "Not applicable"},
            "currency": "INR",
            "data": {},
            "evidence_transaction_ids": [],
            "limitations": [],
        }

    intent, params = _detect_intent(q_lower)

    if intent == "UNSUPPORTED":
        reason = params["reason"]
        if reason == "I could not map that question to a supported KubIQ query.":
            return {
                "profile_id": profile_id,
                "answer": (
                    "I'm not quite sure how to interpret that yet. You can ask me about "
                    "your income, expenses, spending categories, specific merchants, "
                    "largest expenses, recurring payments, unusual transactions or forecasts."
                ),
                "intent": "UNRECOGNISED",
                "period": {"from": None, "to": None, "label": "Not applicable"},
                "currency": "INR",
                "data": {"supported_examples": _SUPPORTED_EXAMPLES},
                "evidence_transaction_ids": [],
                "limitations": [],
            }
        answer = f"{reason} Try asking: \"{_SUPPORTED_EXAMPLES[0]}\" or \"{_SUPPORTED_EXAMPLES[2]}\"."
        return {
            "profile_id": profile_id,
            "answer": answer,
            "intent": "UNSUPPORTED",
            "period": None,
            "currency": "INR",
            "data": {"supported_examples": _SUPPORTED_EXAMPLES},
            "evidence_transaction_ids": [],
            "limitations": [reason],
        }

    period, month, start, end, period_notes = _extract_period(
        q_lower, conn, profile_id, req_from=req_from, req_to=req_to, today=today
    )
    if "AMBIGUOUS_MONTH" in period_notes:
        return {
            "profile_id": profile_id,
            "answer": "Your question mentions multiple months. Please ask about one month or specify an explicit from/to date range.",
            "intent": "AMBIGUOUS",
            "period": None,
            "currency": "INR",
            "data": {"supported_examples": _SUPPORTED_EXAMPLES},
            "evidence_transaction_ids": [],
            "limitations": ["Multiple months detected in a single query."],
        }

    if intent == "LARGEST_EXPENSES":
        clauses = [
            "profile_id=?", "direction='DEBIT'", "is_primary=1", "counts_in_totals=1",
            "category!='Transfer'", "txn_type NOT IN ('P2P_TRANSFER','SELF_TRANSFER')",
        ]
        params_sql: list[object] = [profile_id]
        if start:
            clauses.append("txn_date>=?")
            params_sql.append(start)
        if end:
            clauses.append("txn_date<=?")
            params_sql.append(end)
        limit = params.get("limit", 5)
        params_sql.append(limit)
        rows = conn.execute(
            """SELECT id,txn_date,merchant_norm,merchant_raw,amount_paise,currency,category
               FROM transactions WHERE """ + " AND ".join(clauses) +
            " ORDER BY amount_paise DESC,txn_date DESC,id DESC LIMIT ?",
            params_sql,
        ).fetchall()
        items = [
            {
                "transaction_id": row["id"],
                "date": row["txn_date"],
                "merchant": row["merchant_norm"] or row["merchant_raw"] or "Unknown merchant",
                "amount_paise": row["amount_paise"],
                "currency": row["currency"],
                "category": row["category"],
            }
            for row in rows
        ]
        label = month or f"{start or '...'} to {end or '...'}"
        if items:
            lines = [f"Your largest recorded expenses for {label} are:"]
            lines.extend(
                f"• {item['merchant']} — {format_inr(item['amount_paise'])} ({item['date']}, {item['category']})"
                for item in items
            )
            answer = "\n".join(lines)
        else:
            answer = f"No eligible expense transactions were found for {label}."
        return {
            "profile_id": profile_id,
            "answer": answer,
            "intent": "LARGEST_EXPENSES",
            "period": period,
            "currency": "INR",
            "data": {"count": len(items), "items": items, "limit": limit},
            "evidence_transaction_ids": [item["transaction_id"] for item in items],
            "limitations": ["Largest-expense results list qualifying primary debit transactions; linked refunds are not deducted from individual purchase amounts."],
        }

    if intent == "MERCHANT_SPENDING":
        merchant = params.get("merchant")
        label = month or f"{start or '...'} to {end or '...'}"
        if not merchant:
            return {
                "profile_id": profile_id,
                "answer": (
                    "Which merchant would you like me to check? Name the merchant in the question, "
                    "for example: 'How much did I spend at <merchant name> in 2025-03?'"
                ),
                "intent": "MERCHANT_SPENDING",
                "period": period,
                "currency": "INR",
                "data": {},
                "evidence_transaction_ids": [],
                "limitations": [],
            }

        merchant_match = "(instr(lower(COALESCE(merchant_norm,'')),?)>0 OR instr(lower(COALESCE(merchant_raw,'')),?)>0)"
        clauses = [
            "profile_id=?", "direction='DEBIT'", "is_primary=1", "counts_in_totals=1",
            "category!='Transfer'", "txn_type NOT IN ('P2P_TRANSFER','SELF_TRANSFER')",
            merchant_match,
        ]
        params_sql = [profile_id, merchant.lower(), merchant.lower()]
        if start:
            clauses.append("txn_date>=?")
            params_sql.append(start)
        if end:
            clauses.append("txn_date<=?")
            params_sql.append(end)
        rows = conn.execute(
            """SELECT id,txn_date,merchant_norm,merchant_raw,amount_paise,currency,category
               FROM transactions WHERE """ + " AND ".join(clauses) +
            " ORDER BY txn_date,id",
            params_sql,
        ).fetchall()

        if not rows:
            return {
                "profile_id": profile_id,
                "answer": f"I couldn't find recorded spending matching '{merchant}' for {label}.",
                "intent": "MERCHANT_SPENDING",
                "period": period,
                "currency": "INR",
                "data": {"merchant": merchant, "spend_paise": 0, "transaction_count": 0},
                "evidence_transaction_ids": [],
                "limitations": ["Merchant matching is a case-insensitive partial match on saved merchant names."],
            }

        refund_clauses = [
            "r.profile_id=?", "r.direction='CREDIT'", "r.txn_type='REFUND'",
            "r.linked_txn_id IS NOT NULL", "r.is_primary=1", "r.counts_in_totals=1",
            "p.profile_id=r.profile_id", "p.direction='DEBIT'", "p.is_primary=1",
            "p.counts_in_totals=1", "p.category!='Transfer'",
            "p.txn_type NOT IN ('P2P_TRANSFER','SELF_TRANSFER')",
            "(instr(lower(COALESCE(p.merchant_norm,'')),?)>0 OR instr(lower(COALESCE(p.merchant_raw,'')),?)>0)",
        ]
        refund_params: list[object] = [profile_id, merchant.lower(), merchant.lower()]
        if start:
            refund_clauses.extend(["r.txn_date>=?", "p.txn_date>=?"])
            refund_params.extend([start, start])
        if end:
            refund_clauses.extend(["r.txn_date<=?", "p.txn_date<=?"])
            refund_params.extend([end, end])
        refund_rows = conn.execute(
            """SELECT r.id,r.amount_paise FROM transactions AS r
               JOIN transactions AS p ON p.id=r.linked_txn_id AND p.profile_id=r.profile_id
               WHERE """ + " AND ".join(refund_clauses) + " ORDER BY r.txn_date,r.id",
            refund_params,
        ).fetchall()

        debit_total = sum(int(row["amount_paise"]) for row in rows)
        refund_total = sum(int(row["amount_paise"]) for row in refund_rows)
        spend_total = debit_total - refund_total
        matched_display = rows[0]["merchant_norm"] or rows[0]["merchant_raw"] or merchant
        evidence = [row["id"] for row in rows] + [row["id"] for row in refund_rows]
        answer = (
            f"You recorded {format_inr(spend_total)} of spending matching '{merchant}' "
            f"for {label} across {len(rows)} qualifying purchase transactions."
        )
        return {
            "profile_id": profile_id,
            "answer": answer,
            "intent": "MERCHANT_SPENDING",
            "period": period,
            "currency": "INR",
            "data": {
                "merchant": merchant,
                "matched_merchant": matched_display,
                "debit_paise": debit_total,
                "refund_paise": refund_total,
                "spend_paise": spend_total,
                "transaction_count": len(rows),
            },
            "evidence_transaction_ids": evidence,
            "limitations": ["Merchant matching is a case-insensitive partial match on saved merchant names; linked refunds in the selected period are deducted."],
        }

    if intent == "RECURRING_PAYMENTS":
        series_rows = conn.execute(
            """SELECT id,merchant_norm,period_type,typical_amount_paise,last_amount_paise,
                      first_seen,last_seen,next_expected,occurrences,status,confidence
               FROM recurring_series WHERE profile_id=? ORDER BY id""",
            (profile_id,),
        ).fetchall()
        member_rows = conn.execute(
            """SELECT rm.transaction_id
               FROM recurring_members AS rm
               JOIN recurring_series AS rs ON rs.id = rm.series_id
               WHERE rs.profile_id=? ORDER BY rm.transaction_id""",
            (profile_id,),
        ).fetchall()
        evidence = [r["transaction_id"] for r in member_rows]
        items = [dict(r) for r in series_rows]
        if not items:
            answer = "No recurring payments are persisted for this profile yet."
        else:
            preview = ", ".join(
                f"{item['merchant_norm']} ({item['period_type'].lower()}, {format_inr(item['typical_amount_paise'])})"
                for item in items[:5]
            )
            answer = f"Found {len(items)} recurring payment series: {preview}."
        return {
            "profile_id": profile_id,
            "answer": answer,
            "intent": "RECURRING_PAYMENTS",
            "period": period,
            "currency": "INR",
            "data": {"count": len(items), "items": items},
            "evidence_transaction_ids": evidence,
            "limitations": ["Recurring results reflect the profile's current persisted financial analytics analytics cache."],
        }

    if intent == "ANOMALIES":
        anom_rows = conn.execute(
            """SELECT a.id,a.transaction_id,a.anomaly_type,a.method,a.score,a.reason,
                      t.txn_date,t.merchant_norm,t.amount_paise,t.currency
               FROM anomalies AS a
               JOIN transactions AS t ON t.id = a.transaction_id
               WHERE a.profile_id=? AND t.profile_id=?
               ORDER BY a.id""",
            (profile_id, profile_id),
        ).fetchall()
        items = [dict(r) for r in anom_rows]
        evidence = [r["transaction_id"] for r in anom_rows]
        if not items:
            answer = "No anomalies are currently flagged for this profile."
        else:
            preview = ", ".join(
                f"{item['anomaly_type']} on {item['txn_date']} ({item['merchant_norm'] or 'Unknown'}, {format_inr(item['amount_paise'])})"
                for item in items[:4]
            )
            answer = f"Found {len(items)} flagged anomalies: {preview}."
        return {
            "profile_id": profile_id,
            "answer": answer,
            "intent": "ANOMALIES",
            "period": period,
            "currency": "INR",
            "data": {"count": len(items), "items": items},
            "evidence_transaction_ids": evidence,
            "limitations": ["Anomaly explanations are limited to persisted financial analytics detector type and score; rule-specific narratives are not generated."],
        }

    if intent == "FORECAST":
        fc_rows = conn.execute(
            """SELECT id,target_month,metric,model,predicted_paise,generated_at
               FROM forecasts WHERE profile_id=? ORDER BY target_month,metric""",
            (profile_id,),
        ).fetchall()
        items = [dict(r) for r in fc_rows]
        if not items:
            answer = "No forecast estimates are persisted for this profile yet."
        else:
            expense_items = [item for item in items if item["metric"] == "EXPENSE"]
            preview = ", ".join(f"{item['target_month']}: {format_inr(item['predicted_paise'])}" for item in expense_items[:3])
            model = items[0]["model"]
            answer = f"Estimated expense forecast ({model}, based on email-visible activity): {preview}."
        return {
            "profile_id": profile_id,
            "answer": answer,
            "intent": "FORECAST",
            "period": period,
            "currency": "INR",
            "data": {"count": len(items), "items": items, "is_estimate": True},
            "evidence_transaction_ids": [],
            "limitations": [
                "Forecasts are estimates from email-visible activity.",
                "ETS/E8 forecasting is optional and depends on the financial analytics runtime; forecasts are estimates.",
            ],
        }

    # MONTHLY_SUMMARY or CATEGORY_SPENDING (read-only summary over profile transactions)
    summary = compute_summary(conn, profile_id, month=month, start=start, end=end)
    label = month or f"{start or '...'} to {end or '...'}"
    evidence = summary["_evidence_ids"]
    limitations = list(period_notes)

    if summary["_row_count"] == 0:
        return {
            "profile_id": profile_id,
            "answer": f"No transactions were found for {label}.",
            "intent": intent,
            "period": period,
            "currency": "INR",
            "data": {k: v for k, v in summary.items() if not k.startswith("_")},
            "evidence_transaction_ids": [],
            "limitations": limitations + ["No transactions exist in the requested period."],
        }

    if intent == "CATEGORY_SPENDING":
        target_cat = params.get("category")
        by_cat = summary["by_category"]
        if target_cat:
            matched = next((row for row in by_cat if row["category"] == target_cat), None)
            amt = matched["expense_paise"] if matched else 0
            cat_ev = summary["_category_evidence"].get(target_cat, [])
            answer = f"You spent {format_inr(amt)} on {target_cat} in {label}."
            return {
                "profile_id": profile_id,
                "answer": answer,
                "intent": "CATEGORY_SPENDING",
                "period": period,
                "currency": "INR",
                "data": {"category": target_cat, "expense_paise": amt, "by_category": by_cat},
                "evidence_transaction_ids": cat_ev,
                "limitations": limitations,
            }
        if not by_cat:
            answer = f"No categorized expenses were recorded in {label}."
            return {
                "profile_id": profile_id,
                "answer": answer,
                "intent": "CATEGORY_SPENDING",
                "period": period,
                "currency": "INR",
                "data": {"by_category": [], "highest_category": None},
                "evidence_transaction_ids": evidence,
                "limitations": limitations,
            }
        top = max(by_cat, key=lambda row: row["expense_paise"])
        wants_breakdown = bool(re.search(r"\b(categories|category breakdown|by category|category-wise)\b", q_lower))
        if wants_breakdown:
            top_categories = sorted(by_cat, key=lambda row: row["expense_paise"], reverse=True)[:5]
            answer = "Your highest-spending categories are:\n" + "\n".join(
                f"• {row['category']}: {format_inr(row['expense_paise'])}"
                for row in top_categories
            )
            cat_ev = list(dict.fromkeys(
                evidence_id
                for row in top_categories
                for evidence_id in summary["_category_evidence"].get(row["category"], [])
            ))
            data = {"highest_category": top, "top_categories": top_categories, "by_category": by_cat}
        else:
            cat_ev = summary["_category_evidence"].get(top["category"], [])
            answer = f"Highest expense category in {label} was {top['category']} at {format_inr(top['expense_paise'])}."
            data = {"highest_category": top, "by_category": by_cat}
        return {
            "profile_id": profile_id,
            "answer": answer,
            "intent": "CATEGORY_SPENDING",
            "period": period,
            "currency": "INR",
            "data": data,
            "evidence_transaction_ids": cat_ev,
            "limitations": limitations,
        }

    focus = params.get("focus", "summary")
    if focus == "income":
        answer = f"Your income in {label} was {format_inr(summary['income_paise'])}."
    elif focus == "net":
        answer = f"Your net cash flow in {label} was {format_inr(summary['net_paise'])} (income {format_inr(summary['income_paise'])}, expenses {format_inr(summary['expense_paise'])})."
    elif focus == "refunds":
        answer = f"Unlinked refunds in {label} totaled {format_inr(summary['refunds_unlinked_paise'])}."
    elif focus == "expense":
        answer = f"Your total expenses in {label} were {format_inr(summary['expense_paise'])}."
    else:
        answer = (
            f"Summary for {label}: income {format_inr(summary['income_paise'])}, "
            f"expenses {format_inr(summary['expense_paise'])}, net {format_inr(summary['net_paise'])}."
        )

    if focus == "income":
        evidence = summary["_income_evidence_ids"]
    elif focus == "expense":
        evidence = summary["_expense_evidence_ids"]
    elif focus == "refunds":
        evidence = []
    else:
        evidence = summary["_evidence_ids"]

    return {
        "profile_id": profile_id,
        "answer": answer,
        "intent": "MONTHLY_SUMMARY",
        "period": period,
        "currency": "INR",
        "data": {k: v for k, v in summary.items() if not k.startswith("_")},
        "evidence_transaction_ids": evidence,
        "limitations": limitations,
    }
