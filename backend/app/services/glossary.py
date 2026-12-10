"""Clinical terms Amazon Translate gets wrong between Amharic and English (FR-WEB-11).

Amazon Translate's own custom terminology was tried first (2026-12-10) and dropped for Amharic:
it often left the wrong word in place ("mass" stayed "weight"), and where it applied it repeated
the meaning ("He bled twice coughed up blood") or took the place of a measurement ("32 x 27 mm
mass" lost the 32). Instead, before a text is sent, each listed term is replaced by a placeholder
Translate leaves alone (QXA, QXB, ...), and the placeholder is replaced by the listed translation
afterwards. Numbers are never touched. A text made only of listed terms is not sent at all
(Translate garbles a lone placeholder: "QXA።" came back as "VAT."). If Translate drops or repeats
a placeholder, the caller falls back to Translate's plain output.

The lists hold only terms seen to go wrong (scripts/translation_check.py runs the clinical test
sentences through the live service). The Amharic is a draft for review by an Amharic-speaking
clinician. Longer phrases are matched before shorter ones; English is matched without regard to
case, Amharic as whole words (Amharic adds prefixes and suffixes, so list the forms you need).
"""

from __future__ import annotations

import hashlib
import re

# English -> Amharic: words from our radiologists' reports and messages. Each comment says what
# Amazon Translate made of the term on its own (read back into English).
EN_AM: list[tuple[str, str]] = [
    ("mass", "እብጠት"),  # "weight"
    ("masses", "እብጠቶች"),
    ("malignancy", "ካንሰር"),  # "odor"
    ("malignant", "ካንሰር የሆነ"),
    ("benign", "ካንሰር ያልሆነ"),  # "healthy"
    ("non-contrast", "የንፅፅር መድኃኒት የማይሰጥበት"),  # "non-opposite"
    ("contrast-enhanced", "የንፅፅር መድኃኒት የሚሰጥበት"),  # "In contrast, ... enhanced"
    ("axial slices", "አግድም ምስሎች"),  # "axial pieces"
    ("axial", "አግድም"),  # "stock"
    ("pneumonia", "የሳንባ ምች"),  # "pulmonary artery"
    ("consolidation", "በፈሳሽ የተሞላ የሳንባ ክፍል"),  # "strengthening"
    ("pleural effusion", "በሳንባ ሽፋን ውስጥ የተጠራቀመ ፈሳሽ"),  # "pleural water"
    ("heart size", "የልብ መጠን"),  # "heart rate"
    ("pulmonary tuberculosis", "የሳንባ ቲቢ"),
    ("tuberculosis", "ቲቢ"),
    ("rib", "የጎድን አጥንት"),  # "bone"
    ("ribs", "የጎድን አጥንቶች"),
    ("ground-glass opacity", "ደብዛዛ ጥላ"),  # "ground-glass transparency"
    ("opacity", "ጥላ"),
    ("nodule", "ጉብታ"),  # left as "ኖዱል", a word patients do not know
    ("nodules", "ጉብታዎች"),
    # The report phrases below come out garbled or misleading word by word.
    (
        "non-contrast CT of the chest",
        "ያለ ንፅፅር መድኃኒት የተሠራ የደረት ሲቲ",
    ),  # "CT that does not provide chest contrast medication"
    ("contrast-enhanced chest CT", "በንፅፅር መድኃኒት የሚነሳ የደረት ሲቲ"),  # "improved by opposition"
    ("the longest and shortest axial diameters", "በአግድም ምስል ላይ የተለኩት ረጅሙ እና አጭሩ ዲያሜትሮች"),  # "long and short"
    ("none available", "ለማነፃፀር የቀድሞ ምስል የለም"),  # "Nothing is available": of earlier scans to compare with
]

# English report style leaves out the subject: "Recommend CT ..." comes back in Amharic as an order
# to the reader ("ይመክሩ"). "We recommend" comes back as "we recommend" (እንመክራለን).
REWRITE_EN: list[tuple[str, str]] = [
    (r"((?:^|[.!?:\n])\s*)Recommend\b", r"\1We recommend"),
]

# Amharic -> English: what patients and referring physicians write.
AM_EN: list[tuple[str, str]] = [
    ("ደም አስሏል", "he coughed up blood"),  # "bled"
    ("ደም ያስላል", "he coughs up blood"),
    ("ደም ያለበት አክታ ያስለዋል", "he coughs up blood-stained sputum"),  # "Bloody acne clears up"
    ("አክታ ያስለዋል", "he coughs up sputum"),
    ("ደም ያለበት አክታ", "blood-stained sputum"),  # "bloody acne"
    ("አክታ", "sputum"),  # "aunt", "acne"
    ("ትንፋሽ ያጥረዋል", "he is short of breath"),  # "breathless", "cleared his breath"
    ("ትንፋሽም ያጥረዋል", "he is also short of breath"),
    ("ማታ ማታ ያልበዋል", "he sweats at night"),  # "doesn't eat night after night"
    ("የሳንባ ነቀርሳ ታሞ ነበር", "he had pulmonary tuberculosis"),
    ("የሳንባ ነቀርሳ", "pulmonary tuberculosis"),  # "lung cancer"
    ("የደረት ሕመም አለበት", "he has chest pain"),  # "He must have chest pain"
    ("ቲቢ", "TB"),
]

MARK = "QX"


def _pattern(term: str, english: bool) -> re.Pattern[str]:
    body = r"\s+".join(re.escape(w) for w in term.split())
    return re.compile(rf"(?<![\w-]){body}(?![\w-])", re.IGNORECASE if english else 0)


def _compiled(source: str) -> list[tuple[re.Pattern[str], str]]:
    pairs = EN_AM if source == "en" else AM_EN
    ordered = sorted(pairs, key=lambda p: -len(p[0]))
    return [(_pattern(s, source == "en"), t) for s, t in ordered]


def _token(n: int) -> str:
    letters = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        letters = chr(65 + r) + letters
    return MARK + letters


def prepare(text: str, source: str) -> str:
    """Rewrite clipped English report style into whole sentences before it is translated."""
    if source == "en":
        for pattern, repl in REWRITE_EN:
            text = re.sub(pattern, repl, text)
    return text


def protect(text: str, source: str) -> tuple[str, dict[str, tuple[str, int]]]:
    """Replace listed terms with placeholders. Returns the text and {token: (translation, count)}."""
    if MARK.lower() in text.lower():
        return text, {}  # the text already contains something like a placeholder: leave it alone
    found: dict[str, tuple[str, int]] = {}
    for pattern, target in _compiled(source):
        token = _token(len(found))
        text, n = pattern.subn(token, text)
        if n:
            found[token] = (target, n)
    return text, found


def restore(text: str, found: dict[str, tuple[str, int]], target: str) -> str | None:
    """Put the listed translations back, or None if Translate dropped or repeated a placeholder."""
    for token, (_, n) in found.items():
        if len(re.findall(rf"(?<![A-Za-z]){token}(?![A-Za-z])", text)) != n:
            return None

    def put(m: re.Match[str]) -> str:
        word = found[m.group(0)][0]
        before = text[: m.start()].rstrip()
        if target == "en" and (not before or before[-1] in ".?!:\n"):
            word = word[:1].upper() + word[1:]
        return word

    names = "|".join(sorted(found, key=len, reverse=True))
    if found and target == "am":
        # Translate writes an Amharic suffix after a placeholder as a word of its own ("QXA ን"):
        # join it to the term, so "ጥላ ን" becomes "ጥላን".
        text = re.sub(rf"(?<![A-Za-z])({names})\s+({_AM_SUFFIX})(?=[\s{_AM_PUNCT}.,;:?!]|$)", r"\1\2", text)
    return re.sub(rf"(?<![A-Za-z])(?:{names})(?![A-Za-z])", put, text) if found else text


# Amharic case and number endings that are never words by themselves, longest first.
_AM_SUFFIX = "|".join(["ዎችን", "ዎቹን", "ዎች", "ዎቹ", "ውን", "ዋን", "ን", "ው", "ዋ", "ም"])
_AM_PUNCT = "።፣፤፥፦፧"


# Ethiopic and Latin punctuation, for a text written directly from the list (see direct).
_PUNCT = {
    "en": {"።": ".", "፣": ",", "፤": ";", "፥": ":", "፦": ":", "፧": "?"},
    "am": {".": "።", ",": "፣", ";": "፤", ":": "፦"},
}


def direct(protected: str, found: dict[str, tuple[str, int]], target: str) -> str | None:
    """The translation of a text that is nothing but listed terms and punctuation, written without
    calling Translate; None when there is anything else to translate."""
    if not found:
        return None
    names = "|".join(sorted(found, key=len, reverse=True))
    if re.search(r"\w", re.sub(rf"(?<![A-Za-z])(?:{names})(?![A-Za-z])", "", protected)):
        return None
    return restore("".join(_PUNCT[target].get(ch, ch) for ch in protected), found, target)


DIGEST = hashlib.sha256(repr((EN_AM, AM_EN, REWRITE_EN, _AM_SUFFIX)).encode()).hexdigest()[:12]
"""Changes when the lists change, so stored translations are made again on their next view."""
