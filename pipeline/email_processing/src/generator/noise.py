import random
import re

FOOTER = ("This is an automated message. Please do not reply. "
          "Terms and conditions apply. (c) Fictional Brand Pvt Ltd. "
          "To unsubscribe, click the link in your account settings.")


def _typo(word: str, rng: random.Random) -> str:
    if len(word) < 5:
        return word
    i = rng.randrange(1, len(word) - 2)
    return word[:i] + word[i + 1] + word[i] + word[i + 2:]


def add_typos(text: str, rng: random.Random, p: float) -> str:
    """Swap adjacent letters in mixed-case words only.
    Tokens with digits and ALL-CAPS tokens (merchant names) are never touched."""
    def repl(m):
        w = m.group(0)
        if any(ch.islower() for ch in w) and rng.random() < p:
            return _typo(w, rng)
        return w
    return re.sub(r"[A-Za-z]{5,}", repl, text)


def apply_noise(subject: str, body: str, level: str, rng: random.Random, protected=()):
    if level == "clean":
        return subject, body
    if level == "moderate":
        body = add_typos(body, rng, 0.04)
        body = body.replace("\n", "\n\n") if rng.random() < 0.3 else body
        body = re.sub(r" ", "  ", body) if rng.random() < 0.3 else body
        if rng.random() < 0.3:
            subject = subject.upper()
        return subject, body + "\n\n" + FOOTER[: rng.randint(40, len(FOOTER))]
    # heavy: actual rendered-body truncation plus broken-ish HTML and typos
    body = add_typos(body, rng, 0.08)
    cut = int(len(body) * rng.uniform(0.82, 0.95))
    for snippet in protected:
        index = body.find(snippet) if snippet else -1
        if index >= 0:
            cut = max(cut, index + len(snippet))
    cut = min(cut, max(0, len(body) - 1))
    body = body[:cut]
    lines = body.split("\n")
    html = "<html><body><table width=\"100%\"><tr><td style=\"font-family:Arial\">"
    html += "<br>".join(f"<span style=\"color:#333\">{ln}</span>" for ln in lines)
    html += "</td></tr></table>"
    if rng.random() < 0.5:
        html += "&nbsp;&nbsp;<img src=\"cid:logo\">"
    if rng.random() < 0.7:
        html += "</body></html>"   # sometimes left unclosed
    return subject, html
