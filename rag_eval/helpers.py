"""Small functions used in several places."""
import re
from concurrent.futures import ThreadPoolExecutor

from . import config


def parallel(fn, items):
    with ThreadPoolExecutor(config.MAX_WORKERS) as pool:
        return list(pool.map(fn, items))


# -- words shared by two texts
STOPWORDS = set("""
a an the of in on at to for from by with and or as is are was were be been being
what which who whom how why when where does do did has have had this that these those
its it their there than then into over under about during per vs any all each
much many more most less our your his her they them we you i
""".split())


def _stem(word):
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def content_words(text):
    words = re.findall(r"[a-z]+|\d[\d,.]*", text.lower())
    return {_stem(w.replace(",", "")) for w in words if w not in STOPWORDS and len(w) > 1}


def lexical_overlap(question, evidence):
    """Share of the question's content words that appear in the evidence.
    1.0 means every content word is copied; near 0 means only meaning connects
    them. Chinese questions score near 0 by construction."""
    q = content_words(question)
    if not q:
        return 0.0
    return len(q & content_words(evidence)) / len(q)


# -- figures in a text
_FIG = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(billion|million|thousand|%)?", re.I)
_SCALE = {"billion": 1000.0, "million": 1.0, "thousand": 0.001}


def figures(text):
    """Figures as (value, half_precision, is_percent), in millions where a scale
    word is given and as written otherwise (filing tables are in millions).
    Years and one-digit numbers are skipped: they match too much by chance."""
    out = []
    for num, unit in _FIG.findall(text):
        digits = num.replace(",", "").rstrip(".")
        if re.fullmatch(r"20[12]\d", digits) or (len(digits) < 2 and "." not in digits):
            continue
        decimals = len(digits.split(".")[1]) if "." in digits else 0
        scale = _SCALE.get(unit.lower(), 1.0)
        out.append((float(digits) * scale, 0.5 * 10 ** -decimals * scale, unit == "%"))
    return out


def same_figure(a, b):
    """Equal within the coarser of the two roundings: $15.1 billion matches
    15,063 (million) and 162.1 million matches 162. A percentage matches a
    percentage or a bare number (table cells lose the % sign)."""
    if a[2] and b[2] is False and b[1] < 0.5:
        return False
    return abs(a[0] - b[0]) <= max(a[1], b[1]) + 1e-9
