"""Program grader: score answers without a model call wherever a rule can decide.

The model grader costs about eight times as much as the RAG answer it grades.
Most key points are figures, and figures can be compared by a program:

- a key point with figures is covered when its figures appear in the answer
  (same_figure handles units and rounding); for a computed change, both end
  values or the change itself are enough;
- behaviour is decided by rule where it is unambiguous: an "answer" item must
  not be refused, a "refuse" item is right when the system returned NOT FOUND;
- everything else is left undecided for a model: key points without figures
  (reasons, policies, risks), partial answers, premise corrections, and
  refusals phrased inside a normal answer.

grade() returns the same fields as the model grader (points, behaviour_ok) plus
`decided`, so capability.strict_full works on its output unchanged.
"""
import re

from .helpers import figures, same_figure

MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|"
         r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
# Tokens that look like figures but name a period, a date or a label.
NOISE = re.compile("|".join([
    r"\bAT_\d{4}-\d\d-\d\d\b",
    r"\b\d{4}-\d\d-\d\d\b",
    r"\b(?:Q[1-4]|H[12]|9M)?FY\s?\d{2,4}E?\b",
    r"\b(?:Q[1-4]|H[12])\b",
    r"\b" + MONTH + r"\.?\s+(?:\d{4}|\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?)\b",
    r"\bfiscal(?:\s+years?)?\s+\d{2,4}\b",
    r"\b\d{1,2}[-\s](?:for|months?|years?)\b",
    r"\bten-for-one\b",
    r"\b(?:form\s+)?10-[qk]\b",
    r"\b(?:[a-z0-9]+:)?c\d{4}\b",
    r"\bnote\s+\d+\b",
    r"\bitem\s+\d+[a-z]?\b",
    r"\d{4}\s?年\s?\d{1,2}\s?月(?:\s?\d{1,2}\s?日)?",
    r"\d{2,4}\s?财年",
]), re.I)
CJK_UNITS = [(re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*亿"), 100.0),
             (re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*万(?!\s*美元\s*[（(]?百万)"), 0.01)]


def answer_figures(text):
    """Figures in free text, with period labels removed and Chinese units
    (亿 = 100 million, 万 = 10 thousand) converted to millions."""
    text = NOISE.sub(" ", text or "")
    extra = []
    for pat, scale in CJK_UNITS:
        for m in pat.finditer(text):
            digits = m.group(1).replace(",", "")
            dec = len(digits.split(".")[1]) if "." in digits else 0
            extra.append((float(digits) * scale, 0.5 * 10 ** -dec * scale, False))
        text = pat.sub(" ", text)
    return figures(text) + extra


def _has(fig, pool):
    return any(same_figure(fig, g) for g in pool)


CHANGE_FULL = re.compile(r"\s*(?:increased|decreased) from (.+?) to (.+?)\s*\((.+)\)")
CHANGE_LINE = re.compile(r"\s*Change: (?:up|down) (.+)")
EITHER_FORM = re.compile(r"\bby\b[^.]*\(or\b")  # "increased by $1,270 million (or 48%)"


def point(nugget, pool):
    """'covered', 'missing', or None when the key point has no figures."""
    figs = answer_figures(nugget)
    if not figs:
        return None
    m = CHANGE_FULL.match(nugget)
    if m:
        # Both end values must be there. The change or percentage alone is not
        # enough: an answer with a wrong current value can still copy the right
        # change column, and "+20%" matches any 20% in the answer.
        ends = answer_figures(m.group(1)) + answer_figures(m.group(2))
        return "covered" if ends and all(_has(f, pool) for f in ends) else "missing"
    if CHANGE_LINE.match(nugget) or EITHER_FORM.search(nugget):
        return "covered" if any(_has(f, pool) for f in figs) else "missing"
    return "covered" if all(_has(f, pool) for f in figs) else "missing"


def grade(item, answer_text):
    refused = (answer_text or "").lstrip().upper().startswith("NOT FOUND")
    pool = answer_figures(answer_text)  # "NOT FOUND." is often followed by the part that was found
    pts = [point(n, pool) for n in item.get("nuggets", [])]
    exp = item["expected"]
    if exp == "answer":
        behaviour = not refused
    elif exp == "refuse":
        behaviour = True if refused else None  # a refusal inside a normal answer needs a reader
    else:
        behaviour = None  # partial, correct_premise
    req = item.get("required") or [True] * len(pts)
    needed = [p for p, r in zip(pts, req) if r]
    if behaviour is False or any(p == "missing" for p in needed):
        decided, full = True, False  # one sure miss settles it
    elif behaviour is None or any(p is None for p in needed):
        decided, full = False, None
    else:
        decided, full = True, True
    return {"points": pts, "behaviour_ok": behaviour, "decided": decided, "full": full}
