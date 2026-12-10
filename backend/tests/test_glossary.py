"""Clinical terms protected from Amazon Translate by placeholders (app/services/glossary.py)."""

from __future__ import annotations

import pytest

from app.services import glossary, translation


def fake_translate(text: str, source: str, target: str) -> str:
    """Stands in for Amazon Translate: keeps placeholders and numbers, marks the rest."""
    return f"<{target}>{text}"


def test_terms_become_placeholders_and_numbers_are_untouched():
    text, found = glossary.protect("A solid 32 x 27 mm Mass, suspicious for malignancy.", "en")
    assert text == "A solid 32 x 27 mm QXB, suspicious for QXA."  # the longer term is matched first
    assert found == {"QXA": ("ካንሰር", 1), "QXB": ("እብጠት", 1)}


def test_whole_words_only_and_longest_phrase_first():
    text, found = glossary.protect("Massive ribbon. No pleural effusion; a ground-glass opacity.", "en")
    assert text.startswith("Massive ribbon.")  # "mass" and "rib" are not inside other words
    assert sorted(t for t, _ in found.values()) == sorted(["በሳንባ ሽፋን ውስጥ የተጠራቀመ ፈሳሽ", "ደብዛዛ ጥላ"])
    assert "opacity" not in text  # matched as part of the longer "ground-glass opacity"
    _, found = glossary.protect("ደም ያለበት አክታ ያስለዋል።", "am")
    assert [t for t, _ in found.values()] == ["he coughs up blood-stained sputum"]


def test_restore_puts_the_terms_back_and_capitalises_a_sentence_start():
    found = {"QXA": ("coughed up blood", 1), "QXB": ("is short of breath", 1)}
    assert (
        glossary.restore("QXA twice tonight; QXB.", found, "en")
        == "Coughed up blood twice tonight; is short of breath."
    )
    assert glossary.restore("QXA twice tonight.", found, "en") is None  # QXB was dropped
    assert glossary.restore("QXA QXA QXB.", found, "en") is None  # QXA was repeated


def test_an_amharic_ending_written_apart_is_joined_to_the_term():
    """Translate returned "እባክዎ QXA ን ይገልጹ።" for "Please characterize the QXA."."""
    found = {"QXA": ("ጥላ", 1)}
    assert glossary.restore("እባክዎ QXA ን ይገልጹ።", found, "am") == "እባክዎ ጥላን ይገልጹ።"
    assert glossary.restore("QXA ውን አይተናል፤ QXA ም", {"QXA": ("ጥላ", 2)}, "am") == "ጥላውን አይተናል፤ ጥላም"
    # a whole word after the term is left alone, and English is never touched
    assert glossary.restore("QXA ነው።", found, "am") == "ጥላ ነው።"
    assert glossary.restore("QXA ን", {"QXA": ("opacity", 1)}, "en") == "Opacity ን"


def test_a_text_of_listed_terms_only_is_not_sent_to_translate():
    text, found = glossary.protect("ማታ ማታ ያልበዋል።", "am")
    assert glossary.direct(text, found, "en") == "He sweats at night."
    text, found = glossary.protect("Pneumonia.", "en")
    assert glossary.direct(text, found, "am") == "የሳንባ ምች።"
    text, found = glossary.protect("Pneumonia in 2 lobes.", "en")
    assert glossary.direct(text, found, "am") is None  # there is more to translate


@pytest.mark.parametrize(
    ("returned", "expected"),
    [
        ("<am>በግራ ሳንባ ውስጥ 32 ሚሜ QXA።", "<am>በግራ ሳንባ ውስጥ 32 ሚሜ እብጠት።"),  # placeholder kept
        ("<am>በግራ ሳንባ ውስጥ 32 ሚሜ VAT።", "plain"),  # placeholder garbled: the plain translation
    ],
)
def test_translate_uses_the_list_or_falls_back_to_the_plain_translation(monkeypatch, returned, expected):
    sent: list[str] = []

    def call(text, source, target):
        sent.append(text)
        return returned if "QX" in text else "plain"

    monkeypatch.setattr(translation, "_call", call)
    assert translation._translate("32 mm mass in the left lung.", "en", "am") == expected
    assert sent[0] == "32 mm QXA in the left lung."
    assert len(sent) == (1 if expected != "plain" else 2)


def test_text_that_already_looks_like_a_placeholder_is_left_alone():
    assert glossary.protect("Sample QXA mass.", "en") == ("Sample QXA mass.", {})


def test_a_better_list_makes_stored_translations_again(monkeypatch):
    before = translation._hash("Pneumonia.")
    monkeypatch.setattr(glossary, "DIGEST", "changed")
    assert translation._hash("Pneumonia.") != before


def test_clipped_report_style_is_made_a_whole_sentence_before_translation():
    """ "Recommend CT" came back as an order to the reader; "We recommend" comes back right."""
    assert glossary.prepare("32 mm mass. Recommend CT.\nRecommend PET-CT.", "en") == (
        "32 mm mass. We recommend CT.\nWe recommend PET-CT."
    )
    assert (
        glossary.prepare("Recommended dose; recommend later.", "en") == "Recommended dose; recommend later."
    )
    assert glossary.prepare("Recommend", "am") == "Recommend"
