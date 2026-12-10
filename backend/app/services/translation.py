"""Amharic <-> English with Amazon Translate (FR-WEB-11).

Our radiologists, in Ethiopia and in the United States, read and write in English; patients and
referring physicians may write in Amharic and may use Tiragn in Amharic. So:
- text written in Amharic (Ethiopic script) is translated into English, for every reader;
- English text is translated into Amharic when a patient or referring physician on the case uses
  Tiragn in Amharic.
The original is never replaced: each translation is stored beside it, keyed by the SHA-256 of the
original (and of the clinical term list, glossary.py), and made again only if either changes. Draft reports are not translated (they
change as our radiologists type); signed reports and addenda are. A translation is a reading aid:
the signed English report, its fingerprint and its KMS signature stay the official record.
A failed translation never fails the request; the original is shown and the next view retries.
Text is never logged, only case IDs.
"""

from __future__ import annotations

import hashlib
import logging
import re
import uuid
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass
from functools import lru_cache

import boto3
from botocore.config import Config
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Case, Translation, User
from app.services import glossary

log = logging.getLogger("tiragn.translation")

ETHIOPIC = re.compile(r"[ሀ-᎟ⶀ-⷟꬀-꬯]")  # Ethiopic and its supplements
WORD = re.compile(r"[^\W\d_]+")
MAX_BYTES = 9000  # TranslateText accepts up to 10,000 bytes of UTF-8 per request
BUDGET_SECONDS = 10.0  # per request: well inside API Gateway's 29 s; the rest waits for the next view


def is_amharic(text: str) -> bool:
    """At least as many words are written in Ethiopic script as in any other script, so English
    with an Amharic name in it stays English and Amharic with an English term in it stays Amharic."""
    words = WORD.findall(text)
    ethiopic = sum(1 for w in words if ETHIOPIC.search(w))
    return ethiopic > 0 and ethiopic >= len(words) - ethiopic


def target_for(text: str, amharic_readers: bool) -> str | None:
    if not text.strip():
        return None
    if is_amharic(text):
        return "en"
    return "am" if amharic_readers else None


@lru_cache
def _client():  # noqa: ANN202
    # Short timeouts and two attempts: a slow Translate must not hold a page or a request for long.
    return boto3.client(
        "translate",
        region_name=get_settings().aws_region,
        config=Config(connect_timeout=2, read_timeout=6, retries={"max_attempts": 2, "mode": "standard"}),
    )


def _cut(text: str, limit: int) -> tuple[str, str]:
    """The longest start of `text` within `limit` bytes of UTF-8, preferring to end at a space."""
    head = text.encode()[:limit].decode(errors="ignore")
    space = head.rfind(" ")
    if space > len(head) // 2:
        head = head[: space + 1]
    return head, text[len(head) :]


def _chunks(text: str) -> list[str]:
    """Pieces under the byte limit, split at line ends and sentence ends (never inside "3.2 cm")."""
    parts = re.split(r"(?<=[\n።])|(?<=[.?!])(?=\s)", text)
    out: list[str] = []
    cur = ""
    for p in parts:
        if cur and len((cur + p).encode()) > MAX_BYTES:
            out.append(cur)
            cur = ""
        while len(p.encode()) > MAX_BYTES:  # one very long sentence
            head, p = _cut(p, MAX_BYTES)
            out.append(head)
        cur += p
    if cur:
        out.append(cur)
    return out


def _call(text: str, source: str, target: str) -> str:
    return _client().translate_text(Text=text, SourceLanguageCode=source, TargetLanguageCode=target)[
        "TranslatedText"
    ]


def _translate_chunk(chunk: str, source: str, target: str) -> str:
    """Listed clinical terms are protected by placeholders (glossary.py); if Translate loses one,
    Translate's plain output is used instead."""
    chunk = glossary.prepare(chunk, source)
    protected, found = glossary.protect(chunk, source)
    if found:
        out = glossary.direct(protected, found, target)
        if out is None:
            out = glossary.restore(_call(protected, source, target), found, target)
        if out is not None:
            return out
        log.info("translation.glossary_fallback", extra={"terms": len(found)})
    return _call(chunk, source, target)


def _translate(text: str, source: str, target: str) -> str:
    return "".join(_translate_chunk(c, source, target) if c.strip() else c for c in _chunks(text))


def _hash(text: str) -> str:
    """Of the original and the term list: a better list makes stored translations again."""
    return hashlib.sha256(f"{glossary.DIGEST}\n{text}".encode()).hexdigest()


@dataclass(frozen=True)
class Item:
    source_type: str  # case | message | report | addendum
    source_id: uuid.UUID
    field: str
    text: str


def _amharic_cases(db: Session, cases: list[Case]) -> set[uuid.UUID]:
    """The cases whose patient or referring physician uses Tiragn in Amharic (one query)."""
    people = {i for c in cases for i in (c.submitter_id, c.referring_physician_id) if i}
    if not people:
        return set()
    am = set(db.scalars(select(User.id).where(User.id.in_(people), User.language == "am")))
    return {c.id for c in cases if c.submitter_id in am or c.referring_physician_id in am}


Key = tuple[str, uuid.UUID, str]


def for_case(db: Session, case: Case, items: list[Item], *, create: bool = True) -> dict[Key, dict[str, str]]:
    """Translations for these texts of one case (see for_cases)."""
    return for_cases(db, [(case, items)], create=create)


def for_cases(
    db: Session, groups: list[tuple[Case, list[Item]]], *, create: bool = True
) -> dict[Key, dict[str, str]]:
    """Translations for the texts of one or more cases, looked up in two queries whatever the
    number of cases. With `create`, any that are missing or out of date are made now, all within
    one BUDGET_SECONDS; without it, only stored ones are returned. Code that holds a row lock
    (claims, requeue, signing) uses that, so it never waits on Amazon Translate.
    Returns {(source_type, source_id, field): {"lang": target, "text": translation}}."""
    readers = _amharic_cases(db, [c for c, items in groups if items])
    wanted: dict[Key, tuple[Case, Item, str, str]] = {}
    for case, items in groups:
        for it in items:
            target = target_for(it.text, case.id in readers)
            if target:
                wanted[(it.source_type, it.source_id, it.field)] = (case, it, target, _hash(it.text))
    if not wanted:
        return {}
    rows = db.scalars(
        select(Translation).where(
            Translation.case_id.in_({w[0].id for w in wanted.values()}),
            Translation.source_id.in_({k[1] for k in wanted}),
        )
    ).all()
    have = {(r.source_type, r.source_id, r.field, r.target_lang): r for r in rows}
    out: dict[Key, dict[str, str]] = {}
    todo = []
    for key, (case, it, target, h) in wanted.items():
        row = have.get((*key, target))
        if row is not None and row.source_hash == h:
            out[key] = {"lang": target, "text": row.text}
        else:
            todo.append((key, case, it, target, h))
    if todo and create and get_settings().translate_backend == "aws":

        def work(job):  # noqa: ANN001, ANN202
            key, case, it, target, h = job
            try:
                return key, case, it, target, h, _translate(it.text, "en" if target == "am" else "am", target)
            except Exception as e:  # noqa: BLE001
                log.warning(
                    "translation.failed",
                    extra={"case_id": str(case.id), "source_type": it.source_type, "error": type(e).__name__},
                )
                return key, case, it, target, h, None

        _client()  # created once, here: creating boto3 clients from several threads at once is unsafe
        pool = ThreadPoolExecutor(max_workers=min(8, len(todo)))
        futures = [pool.submit(work, job) for job in todo]
        finished, late = wait(futures, timeout=BUDGET_SECONDS)
        pool.shutdown(wait=False, cancel_futures=True)  # what is not done yet is made on the next view
        if late:
            log.warning(
                "translation.deferred",
                extra={"case_ids": sorted({str(j[1].id) for j in todo}), "count": len(late)},
            )
        done = [f.result() for f in futures if f in finished]
        for key, case, it, target, h, text in done:
            if text is None:
                continue
            db.execute(
                insert(Translation)
                .values(
                    case_id=case.id,
                    source_type=it.source_type,
                    source_id=it.source_id,
                    field=it.field,
                    source_hash=h,
                    target_lang=target,
                    text=text,
                )
                .on_conflict_do_update(
                    index_elements=["source_type", "source_id", "field", "target_lang"],
                    set_={"source_hash": h, "text": text, "updated_at": func.now()},
                )
            )
            out[key] = {"lang": target, "text": text}
        db.flush()
    return out


def english(db: Session, case: Case, field: str, text: str) -> str:
    """English for a case field, for prefilling an English report (the original if it is English).
    Stored translations only: the workspace made it when the case was opened, and starting a report
    holds the claim, so it must not wait on Amazon Translate."""
    tr = for_case(db, case, [Item("case", case.id, field, text)], create=False).get(("case", case.id, field))
    return tr["text"] if tr and tr["lang"] == "en" else text
