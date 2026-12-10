"""Who is on duty (FR-SHF-01, FR-SHF-02, FR-SHF-03, FR-SHF-06).

Radiologists set weekly windows in their own time zone. A window whose end is at or before its
start crosses midnight (e.g. a New York radiologist working 20:00-04:00 covers the Ethiopian
morning hours 04:00-12:00 the next day). "Available now" overrides the schedule; unavailable
dates remove the radiologist for those local days. Only approved radiologists with an unexpired
license and an active account count.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AvailabilityWindow, RadiologistProfile, UnavailableDate, User
from app.services import licenses


@dataclass
class Radiologist:
    user_id: uuid.UUID
    country: str
    modalities: list[str]
    subspecialties: list[str]
    available_now: bool | None
    escalation_opt_in: bool
    windows: list[AvailabilityWindow] = field(default_factory=list)
    unavailable: list[UnavailableDate] = field(default_factory=list)


def valid_timezone(name: str) -> bool:
    try:
        ZoneInfo(name)
        return True
    except (ZoneInfoNotFoundError, ValueError):
        return False


def _in_window(w: AvailabilityWindow, at: datetime) -> bool:
    tz = ZoneInfo(w.timezone)
    local = at.astimezone(tz)
    t = local.time()
    if w.start_local < w.end_local:
        return local.weekday() == w.weekday and w.start_local <= t < w.end_local
    # Crosses midnight: the part after start on `weekday`, or before end on the next day.
    if local.weekday() == w.weekday and t >= w.start_local:
        return True
    return local.weekday() == (w.weekday + 1) % 7 and t < w.end_local


def _unavailable(r: Radiologist, at: datetime) -> bool:
    tz = ZoneInfo(r.windows[0].timezone) if r.windows else UTC
    day = at.astimezone(tz).date()
    return any(u.date_from <= day <= u.date_to for u in r.unavailable)


def is_on_duty(r: Radiologist, at: datetime) -> bool:
    if r.available_now is not None:  # FR-SHF-03 override
        return r.available_now
    if _unavailable(r, at):
        return False
    return any(_in_window(w, at) for w in r.windows)


def eligible_radiologists(db: Session, today: date | None = None) -> list[Radiologist]:
    """Approved, active radiologists holding a verified license that has not expired."""
    today = today or datetime.now(UTC).date()
    rows = (
        db.execute(
            select(RadiologistProfile)
            .join(User, User.id == RadiologistProfile.user_id)
            .where(RadiologistProfile.verification_status == "approved", User.status == "active")
        )
        .scalars()
        .all()
    )
    licensed = licenses.verified_ids(db, today)
    out: dict[uuid.UUID, Radiologist] = {}
    for p in rows:
        if p.user_id not in licensed:
            continue
        out[p.user_id] = Radiologist(
            user_id=p.user_id,
            country=p.country,
            modalities=list(p.modalities or []),
            subspecialties=list(p.subspecialties or []),
            available_now=p.available_now,
            escalation_opt_in=p.escalation_opt_in,
        )
    if out:
        for w in db.scalars(select(AvailabilityWindow).where(AvailabilityWindow.radiologist_id.in_(out))):
            out[w.radiologist_id].windows.append(w)
        for u in db.scalars(select(UnavailableDate).where(UnavailableDate.radiologist_id.in_(out))):
            out[u.radiologist_id].unavailable.append(u)
    return list(out.values())


def matches_case(r: Radiologist, modality: str, subspecialty: str | None) -> bool:
    """FR-Q-01: queue shows cases matching declared modalities and subspecialties.
    An empty declaration means "all"."""
    family = {"CR": {"CR", "DX"}, "DX": {"CR", "DX"}}.get(modality, {modality})
    if r.modalities and not (family & set(r.modalities)):
        return False
    return not (subspecialty and r.subspecialties and subspecialty not in r.subspecialties)


def on_duty(db: Session, at: datetime | None = None) -> list[Radiologist]:
    at = at or datetime.now(UTC)
    return [r for r in eligible_radiologists(db, at.date()) if is_on_duty(r, at)]


def tour_radiologists(db: Session) -> list[Radiologist]:
    """The judge tour's own radiologists (suspended accounts, so never in the real roster)."""
    from app.services import tour

    out: dict[uuid.UUID, Radiologist] = {}
    for u in tour.tour_users(db).values():
        profile = db.get(RadiologistProfile, u.id)
        if profile is not None:
            out[u.id] = Radiologist(
                user_id=u.id,
                country=profile.country,
                modalities=list(profile.modalities or []),
                subspecialties=list(profile.subspecialties or []),
                available_now=None,
                escalation_opt_in=False,
            )
    if out:
        for w in db.scalars(select(AvailabilityWindow).where(AvailabilityWindow.radiologist_id.in_(out))):
            out[w.radiologist_id].windows.append(w)
    return list(out.values())


def coverage_by_hour(
    db: Session, day: date, tz_name: str, *, tour: bool = False, with_tour: bool = False
) -> list[dict[str, object]]:
    """FR-SHF-06: on-duty radiologists for each hour of `day` in `tz_name` (Ethiopian time).
    Sampled at the middle of each hour; "Available now" overrides are ignored because they say
    nothing about other hours."""
    tz = ZoneInfo(tz_name)
    rads = tour_radiologists(db) if tour else eligible_radiologists(db, day)
    if with_tour:  # the admin dashboard also shows the tour's radiologists
        seen = {r.user_id for r in rads}
        rads += [r for r in tour_radiologists(db) if r.user_id not in seen]
    for r in rads:
        r.available_now = None
    hours = []
    for h in range(24):
        at = datetime.combine(day, time(h, 30), tzinfo=tz)
        on = [r for r in rads if is_on_duty(r, at)]
        hours.append(
            {
                "hour": h,
                "on_duty": len(on),
                "by_country": {c: sum(1 for r in on if r.country == c) for c in ("ET", "US")},
                "uncovered": not on,
            }
        )
    return hours


def next_day(d: date) -> date:
    return d + timedelta(days=1)


def gaps_ahead(db: Session, start: date, days: int, tz_name: str) -> list[tuple[date, list[tuple[int, int]]]]:
    """Hours with nobody on duty over the next `days` days, as [start, end) hour ranges per day
    in `tz_name` (Ethiopian time). Days with full coverage are left out."""
    out: list[tuple[date, list[tuple[int, int]]]] = []
    for i in range(days):
        day = start + timedelta(days=i)
        uncovered = [h["hour"] for h in coverage_by_hour(db, day, tz_name) if h["uncovered"]]
        ranges: list[tuple[int, int]] = []
        for h in uncovered:
            assert isinstance(h, int)
            if ranges and ranges[-1][1] == h:
                ranges[-1] = (ranges[-1][0], h + 1)
            else:
                ranges.append((h, h + 1))
        if ranges:
            out.append((day, ranges))
    return out


def describe_gaps(gaps: list[tuple[date, list[tuple[int, int]]]]) -> str:
    """One line per day, e.g. "Tue 15 Dec: 02:00-05:00, 22:00-24:00"."""
    lines = []
    for day, ranges in gaps:
        spans = ", ".join(f"{a:02d}:00-{b:02d}:00" for a, b in ranges)
        lines.append(f"{day.strftime('%a')} {day.day} {day.strftime('%b')}: {spans}")
    return "\n".join(lines)
