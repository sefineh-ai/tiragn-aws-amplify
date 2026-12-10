"""Amharic for the notifications patients and referring physicians receive (FR-WEB-10).

Notifications are written in English where they are raised; `localize()` rewrites the title and
body for a person who uses Tiragn in Amharic. Case numbers, names and links stay as they are.
Text without a translation is sent in English.
"""

from __future__ import annotations

import re

# (English pattern, Amharic template). Groups are copied into {1}, {2}, ...
_AM: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^Report ready for case (\S+)$"), "የጉዳይ {1} ሪፖርት ዝግጁ ነው"),
    (
        re.compile(r"^Your radiology report is signed\. Sign in to download it\.$"),
        "የራዲዮሎጂ ሪፖርትዎ ተፈርሟል። ለማውረድ ወደ ጥራኝ ይግቡ።",
    ),
    (re.compile(r"^CRITICAL result for case (\S+)$"), "አስቸኳይ ውጤት፦ ጉዳይ {1}"),
    (
        re.compile(r"^Our radiologist flagged a critical finding\. Please review the report now\.$"),
        "የራዲዮሎጂ ባለሙያችን አስቸኳይ ግኝት አግኝተዋል። እባክዎ ሪፖርቱን አሁኑኑ ይመልከቱ።",
    ),
    (re.compile(r"^Addendum to report (\S+)$"), "ለሪፖርት {1} ተጨማሪ ማብራሪያ"),
    (
        re.compile(r"^Our radiologist added an addendum to your report\.$"),
        "የራዲዮሎጂ ባለሙያችን በሪፖርትዎ ላይ ተጨማሪ ማብራሪያ አክለዋል።",
    ),
    (re.compile(r"^New message on case (\S+)$"), "በጉዳይ {1} ላይ አዲስ መልዕክት"),
    (re.compile(r"^(.+) sent a message\.$"), "{1} መልዕክት ልከዋል።"),
    (re.compile(r"^Case (\S+): upload needs attention$"), "ጉዳይ {1}፦ የላኩት ምስል ችግር አለበት"),
    (
        re.compile(r"^We could not read the images\. Please upload them again\.$"),
        "ምስሎቹን ማንበብ አልቻልንም። እባክዎ እንደገና ይላኩ።",
    ),
]

# Words around the link in emails and text messages.
_WORDS = {
    "am": {
        "Open the case": "ጉዳዩን ይክፈቱ",
        "Open Tiragn": "ጥራኝን ይክፈቱ",
        "Tiragn teleradiology. Do not reply to this email.": "ጥራኝ ቴሌራዲዮሎጂ። ለዚህ ኢሜይል መልስ አይላኩ።",
    }
}


def _one(text: str) -> str:
    for pattern, template in _AM:
        m = pattern.match(text)
        if m:
            out = template
            for i, g in enumerate(m.groups(), start=1):
                out = out.replace("{" + str(i) + "}", g)
            return out
    return text


def localize(language: str | None, title: str, body: str) -> tuple[str, str]:
    if language != "am":
        return title, body
    return _one(title), _one(body)


def word(language: str | None, text: str) -> str:
    return _WORDS.get(language or "en", {}).get(text, text)
