"""Email templates. Each template is a function ctx -> (subject, body).

ctx keys: amt, amt2, date, ref, order, acct, bal, payee, period, otp.
Money and date strings are formatted per email (4 amount styles, 4 date styles).
"""
from datetime import date

MONTH_ABBR = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MONTH_FULL = ["January", "February", "March", "April", "May", "June", "July",
              "August", "September", "October", "November", "December"]


def indian_group(n: int) -> str:
    s = str(n)
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts + [tail])


def fmt_inr(paise: int, style: int) -> str:
    rupees, p = divmod(paise, 100)
    amt = indian_group(rupees)
    if style == 0:
        return f"Rs.{amt}.{p:02d}"
    if style == 1:
        return f"INR {amt}.{p:02d}"
    if style == 2:
        return f"\u20b9{amt}" if p == 0 else f"\u20b9{amt}.{p:02d}"
    return f"Rs {amt}.{p:02d}"


def fmt_date(d: date, style: int) -> str:
    if style == 0:
        return f"{d.day:02d}-{d.month:02d}-{d.year}"
    if style == 1:
        return f"{d.day} {MONTH_ABBR[d.month - 1]} {d.year}"
    if style == 2:
        return f"{d.day:02d}/{d.month:02d}/{d.year}"
    return f"{d.day:02d}-{MONTH_ABBR[d.month - 1]}-{str(d.year)[2:]}"


NEGATIVE_KINDS = {"statement", "otp", "failed", "promo", "newsletter", "due", "refund_initiated"}

TEMPLATES = {
    # ---- Example Bank ----
    ("exbank", "debit_upi"): [
        lambda c: (f"Alert: Debit of {c['amt']}",
                   f"Dear Customer,\nYour A/c {c['acct']} is debited by {c['amt']} on {c['date']} via UPI to {c['payee']}. UPI Ref No {c['ref']}.\nAvl Bal: {c['bal']}.\nIf not done by you, call 1800-000-0000.\n- Example Bank"),
        lambda c: ("UPI transaction successful",
                   f"{c['amt']} paid to {c['payee']} from {c['acct']} on {c['date']}.\nRef: {c['ref']}\nAvailable balance {c['bal']}"),
    ],
    ("exbank", "credit"): [
        lambda c: (f"Credit Alert: {c['amt']}",
                   f"Dear Customer,\nYour A/c {c['acct']} has been credited with {c['amt']} on {c['date']} from {c['payee']}. Ref {c['ref']}.\nAvl Bal: {c['bal']}.\n- Example Bank"),
        lambda c: ("Funds received",
                   f"A/c {c['acct']}: {c['amt']} credited on {c['date']}. Narration: {c['payee']} {c['ref']}\nBalance: {c['bal']}"),
    ],
    ("exbank", "self_transfer"): [
        lambda c: ("Own account transfer completed", f"Transfer of {c['amt']} between your own accounts completed on {c['date']}. Ref {c['ref']}"),
        lambda c: (f"Own account credit {c['amt']}", f"Your account transfer of {c['amt']} was completed on {c['date']}. Ref {c['ref']}. This is not a purchase."),
    ],
    ("exbank", "statement"): [
        lambda c: ("Your monthly statement is ready",
                   f"Dear Customer, your statement for {c['period']} is ready. Total debits {c['amt']}, total credits {c['amt2']}. Download it from net banking."),
        lambda c: (f"Account statement - {c['period']}",
                   f"Summary for {c['acct']}: debits {c['amt']}, credits {c['amt2']}. Closing balance {c['bal']}. This is not a transaction alert."),
    ],
    ("exbank", "otp"): [
        lambda c: ("Your one time password",
                   f"{c['otp']} is your OTP for login. Do not share it with anyone. Valid for 10 minutes."),
        lambda c: ("OTP for transaction",
                   f"Use OTP {c['otp']} to authorise your payment of {c['amt']}. Never share this OTP."),
    ],
    ("exbank", "failed"): [
        lambda c: ("Transaction failed",
                   f"Your UPI payment of {c['amt']} to {c['payee']} on {c['date']} could not be completed. No amount has been debited."),
                lambda c: ("Payment declined",
                   f"Transaction of {c['amt']} to {c['payee']} on {c['date']} was declined. Amount will not be debited from {c['acct']}."),
    ],
    # ---- PayWave (UPI app) ----
    ("paywave", "sent"): [
        lambda c: ("Payment successful",
                   f"You paid {c['amt']} to {c['payee']}.\nDate: {c['date']}\nUPI Ref: {c['ref']}\nThanks for using PayWave"),
        lambda c: (f"Sent {c['amt']}",
                   f"PayWave: {c['amt']} sent to {c['payee']} on {c['date']}. Ref {c['ref']}."),
    ],
    # ---- Foodie ----
    ("foodie", "receipt"): [
        lambda c: ("Your Foodie order is delivered",
                   f"Hi,\nThanks for ordering with Foodie! Order #{c['order']} delivered on {c['date']}.\nItem total and taxes: {c['amt']} paid via UPI.\nEnjoy your meal."),
        lambda c: (f"Foodie receipt - {c['date']}",
                   f"Order {c['order']}\nGrand Total: {c['amt']}\nPayment mode: UPI\nRate your order."),
    ],
    ("foodie", "promo"): [
        lambda c: ("50% off your next order",
                   f"Get 50% off up to {c['amt']} on orders above Rs 299. Use code SAVE50. Valid till {c['date']}."),
        lambda c: ("Weekend feast offers",
                   f"Combos starting at {c['amt']}! Order now on Foodie and save big."),
    ],
    # ---- Freshkart ----
    ("freshkart", "receipt"): [
        lambda c: ("Your Freshkart order invoice",
                   f"Order {c['order']} delivered on {c['date']}.\nBill amount: {c['amt']}\nPaid by UPI."),
        lambda c: (f"Freshkart: {c['amt']} received",
                   f"Thank you for shopping. We have received {c['amt']} for order {c['order']} on {c['date']}."),
    ],
    # ---- Shopnest ----
    ("shopnest", "receipt"): [
        lambda c: (f"Order confirmed #{c['order']}",
                   f"Your order {c['order']} was placed on {c['date']}. Order total: {c['amt']}. Payment: UPI."),
        lambda c: ("Shopnest invoice",
                   f"Invoice for order {c['order']}. Amount paid {c['amt']} on {c['date']}. Thank you for shopping with Shopnest."),
    ],
    ("shopnest", "refund"): [
        lambda c: ("Your refund has been processed",
                   f"Refund of {c['amt']} for order {c['order']} has been credited to your original payment method on {c['date']}."),
        lambda c: (f"Refund credited - {c['amt']}",
                   f"We have credited {c['amt']} against order {c['order']} on {c['date']}."),
    ],
    ("shopnest", "refund_initiated"): [
        lambda c: ("Refund initiated",
                   f"We have started a refund of {c['amt']} for order {c['order']}. It will reach you in 5-7 working days."),
        lambda c: ("Return received",
                   f"Your return for order {c['order']} is received. Refund of {c['amt']} will be initiated after quality check."),
    ],
    # ---- CabGo ----
    ("cabgo", "receipt"): [
        lambda c: ("Your ride receipt",
                   f"Thanks for riding with CabGo! Trip on {c['date']}. Total fare {c['amt']} paid via UPI."),
        lambda c: (f"CabGo trip summary {c['date']}",
                   f"Fare: {c['amt']}\nPayment: UPI\nHave a safe day."),
    ],
    # ---- Bright Power ----
    ("brightpower", "paid"): [
        lambda c: ("Electricity bill payment received",
                   f"Payment of {c['amt']} received towards your electricity bill for {c['period']} on {c['date']}. Consumer no. XXXX4521."),
        lambda c: ("Bill paid successfully",
                   f"Your bill of {c['amt']} for {c['period']} has been paid on {c['date']}. Thank you."),
    ],
    ("brightpower", "due"): [
        lambda c: ("Bill due reminder",
                   f"Your electricity bill of {c['amt']} for {c['period']} is due on {c['date']}. Pay on time to avoid late fee."),
        lambda c: ("Payment due soon",
                   f"Reminder: {c['amt']} is payable by {c['date']} for {c['period']}."),
    ],
    # ---- StreamBox ----
    ("streambox", "renewal"): [
        lambda c: ("Your StreamBox subscription has been renewed",
                   f"Your monthly plan renewed on {c['date']}. Amount charged: {c['amt']}. Next renewal in 30 days."),
        lambda c: (f"Receipt: StreamBox Premium {c['amt']}",
                   f"Thanks for staying with StreamBox. {c['amt']} was charged on {c['date']} for your subscription."),
    ],
    ("streambox", "newsletter"): [
        lambda c: ("New shows this week",
                   f"Fresh releases are here. Plans start at {c['amt']}/month. Watch anywhere."),
        lambda c: ("Top picks for you",
                   f"Our editors picked 10 shows for your weekend. Upgrade from {c['amt']} per month."),
    ],
    # ---- QuickLoan ----
    ("quickloan", "emi"): [
        lambda c: ("EMI debited",
                   f"Your EMI of {c['amt']} for loan LN-5521 has been debited on {c['date']}. Thank you for paying on time."),
        lambda c: ("EMI payment received",
                   f"We have received EMI {c['amt']} on {c['date']} against your loan account."),
    ],
    # ---- ACME payroll ----
    ("acmepay", "salary"): [
        lambda c: ("Salary credited",
                   f"Dear Employee,\nYour salary for {c['period']} of {c['amt']} has been credited to your bank account on {c['date']}.\nHR Team"),
        lambda c: (f"Payslip available - {c['period']}",
                   f"Net pay {c['amt']} processed on {c['date']}. View your payslip in the portal."),
    ],
    ("acmepay", "other_income"): [
        lambda c: ("Freelance payout processed", f"Freelance payout of {c['amt']} was credited on {c['date']}. Ref {c['ref']}"),
        lambda c: ("Project payment received", f"Project payment {c['amt']} credited to your account on {c['date']}. Ref {c['ref']}"),
    ],
}

# ---- Generic templates for additional merchant families ----

from .families import FAMILIES

GENERIC_TEMPLATE_KINDS = {
    "Food": "receipt",
    "Groceries": "receipt",
    "Shopping": "receipt",
    "Travel": "receipt",
    "Utilities": "paid",
    "Subscriptions": "renewal",
    "EMI_Loan": "emi",
    "Health": "receipt",
    "Other": "paid",
}

# ---- Register generic templates for additional merchant families ----

for family_id, info in FAMILIES.items():
    if info.get("role") != "merchant":
        continue

    kind = GENERIC_TEMPLATE_KINDS.get(info.get("category"))

    if kind is None or (family_id, kind) in TEMPLATES:
        continue

    brand = info["brand"]

    if kind == "receipt":
        TEMPLATES[(family_id, kind)] = [
            lambda c, b=brand: (
                f"{b} payment receipt",
                f"Your order #{c['order']} was completed on {c['date']}. "
                f"Amount paid: {c['amt']}. Payment successful. Ref {c['ref']}"
            ),
            lambda c, b=brand: (
                f"{b} order confirmed",
                f"Thank you for using {b}. Total amount: {c['amt']} on {c['date']}. "
                f"Order reference: {c['order']}. Payment ref: {c['ref']}"
            ),
        ]

    elif kind == "paid":
        TEMPLATES[(family_id, kind)] = [
            lambda c, b=brand: (
                f"{b} payment received",
                f"Payment of {c['amt']} received on {c['date']} for {c['period']}. Ref {c['ref']}"
            ),
            lambda c, b=brand: (
                f"{b} bill paid",
                f"Your bill payment of {c['amt']} was successful on {c['date']}. Ref {c['ref']}"
            ),
        ]

    elif kind == "renewal":
        TEMPLATES[(family_id, kind)] = [
            lambda c, b=brand: (
                f"{b} subscription renewed",
                f"Your subscription was renewed on {c['date']}. "
                f"Amount charged: {c['amt']}."
            ),
            lambda c, b=brand: (
                f"{b} renewal receipt",
                f"Payment of {c['amt']} received for your plan on {c['date']}."
            ),
        ]

    elif kind == "emi":
        TEMPLATES[(family_id, kind)] = [
            lambda c, b=brand: (
                f"{b} EMI payment received",
                f"Your EMI payment of {c['amt']} was received on {c['date']}."
            ),
            lambda c, b=brand: (
                f"{b} loan payment confirmation",
                f"Payment of {c['amt']} received against your loan on {c['date']}."
            ),
        ]

# Card issuer notices are additional representations, not transaction origins.
TEMPLATES[("cardcrest", "purchase")] = [
    lambda c: ("Card purchase approved", f"Your card purchase of {c['amt']} at {c['payee']} on {c['date']} was approved. Ref {c['ref']}"),
    lambda c: (f"Card alert: {c['amt']}", f"{c['amt']} charged at {c['payee']} on {c['date']}. Card ending {c['acct']}. Ref {c['ref']}"),
]
TEMPLATES[("cardcrest", "self_transfer")] = [
    lambda c: ("Own account transfer", f"Transfer of {c['amt']} to your own account completed on {c['date']}. Ref {c['ref']}. No purchase was made."),
    lambda c: ("Account transfer confirmation", f"Your transfer of {c['amt']} between your accounts completed on {c['date']}. Ref {c['ref']}"),
]

# ---- Generic refund templates for Shopping merchants ----

for family_id, info in FAMILIES.items():
    if info.get("role") != "merchant":
        continue

    if info.get("category") != "Shopping":
        continue

    brand = info["brand"]

    TEMPLATES.setdefault(
        (family_id, "refund"),
        [
            lambda c, b=brand: (
                f"{b} refund processed",
                f"Your refund of {c['amt']} was processed on {c['date']}. "
                f"Order reference: {c['order']}."
            ),
            lambda c, b=brand: (
                f"{b} refund confirmation",
                f"We have processed a refund of {c['amt']} on {c['date']} "
                f"for your returned order."
            ),
        ],
    )

# Keep sender style varied across the configured private-bank families.
for family_id, info in FAMILIES.items():
    if info.get("role") != "bank" or family_id == "exbank":
        continue
    brand = info["brand"]
    TEMPLATES[(family_id, "credit")] = [
        lambda c, b=brand: (f"{b} credit alert", f"{c['amt']} credited on {c['date']}. Ref {c['ref']}"),
        lambda c, b=brand: ("Funds received", f"{b}: account credited with {c['amt']} on {c['date']}. Ref {c['ref']}"),
    ]
    TEMPLATES[(family_id, "debit_upi")] = [
        lambda c, b=brand: (f"{b} debit alert", f"{c['amt']} paid to {c['payee']} on {c['date']}. Ref {c['ref']}"),
        lambda c, b=brand: ("UPI payment complete", f"{b}: {c['amt']} sent to {c['payee']} on {c['date']}. Ref {c['ref']}"),
    ]
    TEMPLATES[(family_id, "self_transfer")] = [
        lambda c, b=brand: ("Own account transfer", f"{b}: {c['amt']} transferred between your accounts on {c['date']}. Ref {c['ref']}"),
        lambda c, b=brand: ("Transfer completed", f"Your transfer of {c['amt']} completed on {c['date']} at {b}. Ref {c['ref']}"),
    ]
