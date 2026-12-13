import pytest
import json
from email.message import EmailMessage
import mailbox

from pipeline.email_processing.src.redact.redact import protect, unprotect, redact_text, main


@pytest.mark.parametrize("amount", [
    "Rs.1,23,456.00", "INR 450.00", "₹300", "Rs 2,000.00",
    "Rs 12,34,567", "INR 987654", "₹9,999.50", "450 rupees", "2,000/-",
])
def test_amount_protection_round_trips_exactly(amount):
    source = f"Paid {amount}. Avl Bal {amount}."
    masked, vault = protect(source)
    assert amount not in masked
    assert unprotect(masked, vault) == source
    assert sum(value == amount for value in vault.values()) == 2


@pytest.mark.parametrize("date", [
    "14-01-2025", "14 Jan 2025", "14/01/2025", "14-Jan-25", "2025-01-14",
])
def test_date_protection_round_trips_exactly(date):
    source = f"Transaction date: {date}."
    masked, vault = protect(source)
    assert date not in masked
    assert unprotect(masked, vault) == source
    assert date in vault.values()


def test_amounts_dates_and_balance_survive_next_to_phone_like_digits():
    source = "Rs.450.00 paid; call +91 98765 43210; date 14-01-2025; Avl Bal Rs 12,345.67"
    masked, vault = protect(source)
    assert "+91 98765 43210" in masked
    assert "Rs.450.00" not in masked
    assert "14-01-2025" not in masked
    assert "Rs 12,345.67" not in masked
    assert unprotect(masked, vault) == source


def test_non_amount_phone_number_is_not_protected():
    source = "Call +91 98765 43210 on 14 Jan 2025"
    masked, vault = protect(source)
    assert "+91 98765 43210" in masked
    assert unprotect(masked, vault) == source


def test_existing_opaque_tokens_do_not_collide():
    source = "\x00A0\x00 paid Rs 450 on 2025-01-14"
    masked, vault = protect(source)
    assert unprotect(masked, vault) == source


@pytest.mark.parametrize(("source", "expected", "placeholder"), [
    ("Email: user@example.com", "Email: <EMAIL>", "EMAIL"),
    ("UPI: rahul@okbank", "UPI: <UPI_ID>", "UPI_ID"),
    ("Visit https://example.com/path?token=abc", "Visit <URL>", "URL"),
    ("PAN ABCDE1234F", "PAN <PAN>", "PAN"),
    ("GSTIN 27ABCDE1234F1Z5", "GSTIN <GSTIN>", "GSTIN"),
    ("Aadhaar 1234 5678 9012", "Aadhaar <AADHAAR>", "AADHAAR"),
    ("Card 4111 1111 1111 1111", "Card <CARD>", "CARD"),
    ("Card ending in 1234", "Card ending in <CARD>", "CARD"),
    ("Card **** 1234", "Card <CARD>", "CARD"),
    ("Card XXXX XXXX XXXX 1234", "Card <CARD>", "CARD"),
    ("A/c No: 123456789012", "A/c No: <ACCOUNT>", "ACCOUNT"),
    ("Acct XX1234", "Acct <ACCOUNT>", "ACCOUNT"),
    ("Call +91 98765 43210", "Call <PHONE>", "PHONE"),
    ("Ref No: ABCD12345678", "Ref No: <REF>", "REF"),
    ("Ref 6423150", "Ref <REF>", "REF"),
    ("Order ID: ORD-123456", "Order ID: <ORDER_ID>", "ORDER_ID"),
    ("Order confirmed #ORD-123456", "Order confirmed #<ORDER_ID>", "ORDER_ID"),
    ("Order reference: ORD-123456", "Order reference: <ORDER_ID>", "ORDER_ID"),
    ("Oredr reference: ORD-123456", "Oredr reference: <ORDER_ID>", "ORDER_ID"),
    ("Order refernece: ORD-123456", "Order refernece: <ORDER_ID>", "ORDER_ID"),
    ("Passport: N1234567", "Passport: <ID>", "ID"),
    ("Pincode: 560001", "Pincode: <PIN>", "PIN"),
])
def test_structured_pii_rules_redact_value_and_preserve_cue(source, expected, placeholder):
    result, counts = redact_text(source)
    assert result == expected
    assert counts[placeholder] == 1


@pytest.mark.parametrize("safe_text", [
    "Rs.450.00", "₹9,999", "14-01-2025", "Avl Bal Rs 12,345.67",
    "OTP 123456 is valid for 10 minutes.",
])
def test_structured_rules_leave_amounts_dates_and_otp_digits_unchanged(safe_text):
    result, counts = redact_text(safe_text)
    assert result == safe_text
    assert counts == {}


@pytest.mark.parametrize(("name", "source"), [
    ("EMAIL", "contact user at example dot com"),
    ("UPI_ID", "payment handle person@unlisted"),
    ("URL", "visit the example site"),
    ("PAN", "ABCDE12345"),
    ("GSTIN", "GSTIN 27ABCDE1234F1Z"),
    ("AADHAAR", "OTP 123456"),
    ("CARD", "Card 123456"),
    ("ACCOUNT", "Acct: 123"),
    ("PHONE", "Call 12345"),
    ("REF", "Ref: ABC12"),
    ("ORDER_ID", "Order ID: AB12"),
    ("ID", "Passport: AB12"),
    ("PIN", "OTP 560001"),
])
def test_each_structured_rule_has_a_nonmatching_negative_case(name, source):
    result, counts = redact_text(source)
    assert f"<{name}>" not in result
    assert counts.get(name, 0) == 0


def test_redact_text_preserves_all_a1_amount_and_date_styles():
    source = "Rs.1,23,456.00 INR 450.00 ₹300 Rs 2,000.00 14-01-2025; 14 Jan 2025; 14/01/2025; 14-Jan-25; 2025-01-14"
    result, _ = redact_text(source)
    assert result == source


def test_a1_amount_and_date_survive_address_redaction():
    result, _ = redact_text("Address: 12 Lake Road, Pune 411001; paid Rs.450.00 on 14-01-2025")
    assert "<ADDRESS>" in result
    assert "Rs.450.00" in result and "14-01-2025" in result


def test_a1_amount_and_date_survive_url_query_redaction():
    result, _ = redact_text("https://track.example/path?amount=Rs450.00&date=14-01-2025")
    assert "<URL>" in result
    assert "Rs450.00" in result and "14-01-2025" in result


@pytest.mark.parametrize(("source", "expected", "placeholder"), [
    ("Account number: 123456789012", "Account number: <ACCOUNT>", "ACCOUNT"),
    ("UTR: 1234567890", "UTR: <REF>", "REF"),
    ("UPI Ref No 123456789012", "UPI Ref No <REF>", "REF"),
    ("RRN 123456789012", "RRN <REF>", "REF"),
    ("Account number: 4111111111111111", "Account number: <ACCOUNT>", "ACCOUNT"),
    ("Customer mobile 9876543210", "Customer mobile <PHONE>", "PHONE"),
    ("UPI ID user@okhdfcbank", "UPI ID <UPI_ID>", "UPI_ID"),
    ("UPI ID user@okbank", "UPI ID <UPI_ID>", "UPI_ID"),
    ("UPI ID user@okaxis", "UPI ID <UPI_ID>", "UPI_ID"),
    ("UPI ID user@ibl", "UPI ID <UPI_ID>", "UPI_ID"),
    ("Email user@ordinarymail", "Email user@ordinarymail", "UPI_ID"),
    ("Account number 123456789012", "Account number <ACCOUNT>", "ACCOUNT"),
    ("A/c number: 123456789012", "A/c number: <ACCOUNT>", "ACCOUNT"),
    ("UTR: 1234567890", "UTR: <REF>", "REF"),
    ("Transaction ID 123456789012", "Transaction ID <REF>", "REF"),
    ("Payment confirmed. Account number: 123456789012", "Payment confirmed. Account number: <ACCOUNT>", "ACCOUNT"),
    ("Payment confirmed. Payment ref: 123456789012", "Payment confirmed. Payment ref: <REF>", "REF"),
])
def test_a2_context_overlap_cases(source, expected, placeholder):
    result, counts = redact_text(source)
    assert result == expected
    if "ordinarymail" in source:
        assert counts.get(placeholder, 0) == 0
    else:
        assert counts.get(placeholder, 0) == 1


@pytest.mark.parametrize(("source", "expected"), [
    ("Dear Aman Verma, welcome", "Dear <NAME>, welcome"),
    ("Payee: RAHUL SHARMA", "Payee: <NAME>"),
    ("Payee: EXAMPLE FOOD APP", "Payee: EXAMPLE FOOD APP"),
    ("Payee: NOVA MARKET", "Payee: NOVA MARKET"),
    ("Address: 12 Lake Road, Pune 411001", "Address: <ADDRESS>"),
])
def test_a3_name_address_and_business_keep_rules(source, expected):
    assert redact_text(source)[0] == expected


@pytest.mark.parametrize(("source", "expected"), [
    ("Hi Aman Verma", "Hi <NAME>"),
    ("Hello Priya Nair", "Hello <NAME>"),
    ("Mr. Aman Verma", "Mr. <NAME>"),
    ("Mrs Neha Khan", "Mrs <NAME>"),
    ("Ms Sneha Roy", "Ms <NAME>"),
    ("Shri Vikram Das", "Shri <NAME>"),
    ("Smt. Isha Mehta", "Smt. <NAME>"),
    ("Dr Rohit Iyer", "Dr <NAME>"),
    ("Name: Aman Verma", "Name: <NAME>"),
    ("Beneficiary: Priya Nair", "Beneficiary: <NAME>"),
    ("Account holder: Neha Khan", "Account holder: <NAME>"),
    ("transferred to Rahul Sharma", "transferred to <NAME>"),
    ("received from Amit Das", "received from <NAME>"),
    ("paid to Sunita Roy", "paid to <NAME>"),
    ("Regards,\nKarthik Iyer", "Regards,\n<NAME>"),
    ("Address: 12 Lake Road, Pune 411001", "Address: <ADDRESS>"),
    ("Shipping to 4 Green Nagar, Pune 411002", "Shipping to <ADDRESS>"),
    ("Delivered to Flat 4, Lake Street, Pune 411003", "Delivered to <ADDRESS>"),
    ("Billing address 7 Park Sector, Pune 411004", "Billing address <ADDRESS>"),
    ("9 Hill Road, Pune 411005", "<ADDRESS>"),
])
def test_a3_required_name_cues_and_address_forms(source, expected):
    assert redact_text(source)[0] == expected


def test_a3_uses_names_and_p2p_payees_from_generator_fixtures():
    from pipeline.email_processing.src.generator.personas import FIRST, LAST
    from pipeline.email_processing.src.generator.make_dataset import P2P_NAMES
    for first in FIRST:
        assert redact_text(f"Dear {first} Verma")[0] == "Dear <NAME>"
    for payee in P2P_NAMES:
        assert redact_text(f"sent to {payee.upper()} via UPI")[0] == "sent to <NAME> via UPI"


def test_a3_known_name_partial_match_and_keep_merchant():
    text, _ = redact_text("Aman paid SHOPNEST", keep_merchants={"SHOPNEST"}, known_names={"Aman Verma", "Aman"})
    assert text == "<NAME> paid SHOPNEST"


def test_a3_p2p_cue_keeps_payment_rail():
    assert redact_text("sent to RAHUL SHARMA via UPI")[0] == "sent to <NAME> via UPI"
    assert redact_text("to RAHUL SHARMA via UPI")[0] == "to <NAME> via UPI"


def test_a5_jsonl_filters_ids_headers_and_determinism(tmp_path, capsys):
    source=tmp_path/"raw.jsonl"; allowed=tmp_path/"allowlist.txt"; output=tmp_path/"out.jsonl"
    allowed.write_text("bank.example\n",encoding="utf-8")
    rows=[{"message_id":"m2","sender_domain":"outside.example","received_at":"2025-01-01","subject":"Hello","body_text":"Private body"},
          {"message_id":"m1","sender_domain":"bank.example","received_at":"2025-02-02T12:00:00Z","subject":"OTP alert","body_text":"OTP 123456"},
          {"message_id":"m3","sender_domain":"bank.example","received_at":"2025-01-02T12:00:00Z","subject":"Statement","body_text":"Dear Aman Verma"},
          {"message_id":"m4","sender_domain":"bank.example","received_at":"2025-01-01T12:00:00Z","subject":"Notice","body_text":"No transaction today"}]
    source.write_text("".join(json.dumps(x)+"\n" for x in rows),encoding="utf-8")
    args=["--in",str(source),"--out",str(output),"--owner","T1","--allowlist",str(allowed),"--report",str(tmp_path/"report.json")]
    assert main(args)==0; first=output.read_bytes()
    assert main(args)==0 and output.read_bytes()==first
    outrows=[json.loads(x) for x in output.read_text(encoding="utf-8").splitlines()]
    assert [x["email_id"] for x in outrows]==["T1-0001", "T1-0002"]
    assert [x["body_text"] for x in outrows]==["No transaction today", "Dear <NAME>"]
    assert [x["received_at"] for x in outrows]==["2025-01-01", "2025-01-02"]
    report=json.loads((tmp_path/"report.json").read_text())
    assert (report["emails_seen"],report["skipped_allowlist"],report["skipped_otp"],report["written"])==(4,1,1,2)


def test_a5_eml_and_mbox_readers_drop_headers_and_attachments(tmp_path):
    from pipeline.email_processing.src.redact.readers import iter_emails
    msg=EmailMessage();msg["From"]="Fictional Bank <alerts@bank.example>";msg["To"]="owner@example.com";msg["Subject"]="Statement";msg["Date"]="Tue, 01 Jul 2025 10:00:00 +0000";msg["Message-ID"]="<fixture@bank.example>"
    msg.set_content("INR 450.00 on 01-07-2025")
    emldir=tmp_path/"messages";emldir.mkdir();(emldir/"a.eml").write_bytes(msg.as_bytes())
    eml=list(iter_emails(emldir))[0]
    assert set(eml)=={"message_id","sender_domain","received_at","subject","body_text"}
    assert "owner@example.com" not in json.dumps(eml)
    boxpath=tmp_path/"fixture.mbox"
    box=mailbox.mbox(boxpath);box.add(msg);box.flush();box.close()
    mbox=list(iter_emails(boxpath))
    assert len(mbox)==1 and mbox[0]["sender_domain"]=="bank.example"


def test_a5_html_fallback_ignores_named_attachments(tmp_path):
    from pipeline.email_processing.src.redact.readers import iter_emails
    msg=EmailMessage();msg["From"]="alerts@bank.example";msg["Date"]="Tue, 01 Jul 2025 10:00:00 +0000";msg["Subject"]="Notice"
    msg.set_content("<p>Fictional notice</p><p>INR 450.00</p>",subtype="html")
    msg.add_attachment("Private attachment text",subtype="plain",filename="private.txt")
    directory=tmp_path/"html";directory.mkdir();(directory/"a.eml").write_bytes(msg.as_bytes())
    record=list(iter_emails(directory))[0]
    assert "Fictional notice" in record["body_text"] and "INR 450.00" in record["body_text"]
    assert "<p>" not in record["body_text"] and "Private attachment" not in record["body_text"]


def test_a5_redact_email_emits_only_approved_fields():
    from pipeline.email_processing.src.redact.redact import redact_email
    result=redact_email({"message_id":"private-id","From":"owner@example.com","To":"other@example.com",
                         "sender_domain":"bank.example","received_at":"2025-01-02T12:00:00Z",
                         "subject":"Statement","body_text":"Dear Aman Verma"},owner="T1",email_id="T1-0001")
    assert result == {"email_id":"T1-0001","owner":"T1","sender_domain":"bank.example",
                      "received_at":"2025-01-02","subject":"Statement","body_text":"Dear <NAME>",
                      "redaction_counts":{"<NAME>":1}}


@pytest.mark.parametrize("source_kind", ["eml", "mbox"])
def test_a5_cli_processes_mailbox_formats_without_copying_headers(tmp_path, source_kind):
    msg=EmailMessage();msg["From"]="Fictional Bank <alerts@bank.example>";msg["To"]="owner@example.com";msg["Subject"]="Statement";msg["Date"]="Tue, 01 Jul 2025 10:00:00 +0000";msg["Message-ID"]="<fixture@bank.example>"
    msg.set_content("INR 450.00 on 01-07-2025")
    if source_kind == "eml":
        source=tmp_path/"messages";source.mkdir();(source/"a.eml").write_bytes(msg.as_bytes())
    else:
        source=tmp_path/"fixture.mbox";box=mailbox.mbox(source);box.add(msg);box.flush();box.close()
    allowed=tmp_path/"allow.txt";allowed.write_text("bank.example\n",encoding="utf-8")
    output=tmp_path/f"{source_kind}.jsonl"
    assert main(["--in",str(source),"--out",str(output),"--owner","T1","--allowlist",str(allowed)]) == 0
    content=output.read_text(encoding="utf-8")
    assert "owner@example.com" not in content and "alerts@bank.example" not in content
    row=json.loads(content)
    assert row["body_text"].rstrip() == "INR 450.00 on 01-07-2025"
    assert row["redaction_counts"] == {}


def test_a4_residual_flags_contain_offsets_not_values():
    from pipeline.email_processing.src.redact.residual import scan
    assert scan("Paid INR 450.00 on 2025-01-14") == []
    flags=scan("Leaked +919876543210 user@example.com")
    assert {x.kind for x in flags} >= {"AT_SIGN", "PHONE_LIKE"}
    assert all(hasattr(x,"start") and hasattr(x,"end") and not hasattr(x,"value") for x in flags)


def test_a4_check_mode_returns_two_for_high_flags(tmp_path):
    path=tmp_path/"leak.jsonl"
    path.write_text(json.dumps({"email_id":"T1-0001","subject":"Notice","body_text":"Call 9876543210"})+"\n",encoding="utf-8")
    assert main(["--check",str(path)])==2
