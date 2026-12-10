"""Turnaround and volume metrics (FR-ADM-04, FR-SHF-06, AC-10; CLAUDE.md "Impact").

Turnaround (TAT) is submission → signed report, in minutes. All aggregation is in SQL so the
dashboard matches the database exactly (AC-10). "Day" is 08:00-20:00 Ethiopian time, read in
Ethiopia; "night" is 20:00-08:00, read in the United States: the same split as the logo and the
landing page (FR-WEB-08).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.orm import Session

from app import settings_store
from app.config import get_settings
from app.services import coverage

_TAT = "extract(epoch from (c.reported_at - c.submitted_at)) / 60.0"
DAY_START_HOUR, DAY_END_HOUR = 8, 20  # Ethiopian time; night is the rest


def shift_of(ts: datetime) -> str:
    """'day' (08:00-20:00 Ethiopian time, read in Ethiopia) or 'night' (read in the United States)."""
    hour = ts.astimezone(ZoneInfo(get_settings().clinical_timezone)).hour
    return "day" if DAY_START_HOUR <= hour < DAY_END_HOUR else "night"


def _stats(row: Any) -> dict[str, Any]:
    return {
        "count": int(row.n or 0),
        "median_minutes": round(float(row.p50), 1) if row.p50 is not None else None,
        "p90_minutes": round(float(row.p90), 1) if row.p90 is not None else None,
    }


def dashboard(db: Session, start: date, end: date, *, tour: bool = False) -> dict[str, Any]:
    """`tour=True`: the judge tour's sample cases and radiologists only (the public tour page).
    Otherwise every case and radiologist counts, the tour's samples included (admin dashboard)."""
    tz = get_settings().clinical_timezone
    only = "c.tour_key is not null" if tour else "true"
    params = {
        "tz": tz,
        "start": datetime.combine(start, datetime.min.time(), tzinfo=UTC),
        "end": datetime.combine(end + timedelta(days=1), datetime.min.time(), tzinfo=UTC),
    }
    reported = (
        "from public.cases c where c.reported_at is not null and c.submitted_at is not null "
        f"and c.submitted_at >= :start and c.submitted_at < :end and {only}"
    )
    pct = (
        f"count(*) n, percentile_cont(0.5) within group (order by {_TAT}) p50, "
        f"percentile_cont(0.9) within group (order by {_TAT}) p90"
    )

    overall = db.execute(text(f"select {pct} {reported}"), params).one()
    by_priority = {
        r.priority: _stats(r)
        for r in db.execute(text(f"select c.priority, {pct} {reported} group by c.priority"), params)
    }
    by_hour_rows = {
        int(r.h): r
        for r in db.execute(
            text(f"select extract(hour from c.submitted_at at time zone :tz) h, {pct} {reported} group by 1"),
            params,
        )
    }
    by_hour = [
        {"hour": h, **_stats(by_hour_rows[h])}
        if h in by_hour_rows
        else {"hour": h, "count": 0, "median_minutes": None, "p90_minutes": None}
        for h in range(24)
    ]
    # Night cases differ from day cases in their mix of priorities, so the fair comparison is the
    # share of each that was reported within its own priority's target (CLAUDE.md "Impact").
    targets = settings_store.get(db, "target_turnaround_minutes") or {}
    day_night = {
        r.shift: {**_stats(r), "within_target": int(r.on_time or 0)}
        for r in db.execute(
            text(
                f"select case when extract(hour from c.submitted_at at time zone :tz) >= :day_start "
                f"and extract(hour from c.submitted_at at time zone :tz) < :day_end "
                f"then 'day' else 'night' end shift, {pct}, "
                f"count(*) filter (where {_TAT} <= case c.priority when 'emergency' then :t_emergency "
                f"when 'urgent' then :t_urgent else :t_routine end) on_time {reported} group by 1"
            ),
            {
                **params,
                "day_start": DAY_START_HOUR,
                "day_end": DAY_END_HOUR,
                **{f"t_{p}": float(targets.get(p) or 0) for p in ("emergency", "urgent", "routine")},
            },
        )
    }
    per_day = [
        {"date": r.d.isoformat(), "submitted": int(r.submitted), "reported": int(r.reported)}
        for r in db.execute(
            text(
                "select (c.submitted_at at time zone :tz)::date d, count(*) submitted, "
                "count(c.reported_at) reported from public.cases c "
                f"where c.submitted_at >= :start and c.submitted_at < :end and {only} "
                "group by 1 order by 1"
            ),
            params,
        )
    ]
    per_radiologist = [
        {
            "radiologist_id": str(r.id),
            "name": r.full_name,
            "country": r.country,
            "reports": int(r.n),
            "median_minutes": round(float(r.p50), 1) if r.p50 is not None else None,
        }
        for r in db.execute(
            text(
                f"select u.id, u.full_name, p.country, count(*) n, "
                f"percentile_cont(0.5) within group (order by {_TAT}) p50 "
                f"from public.reports rp join public.cases c on c.id = rp.case_id "
                f"join public.users u on u.id = rp.radiologist_id "
                f"left join public.radiologist_profiles p on p.user_id = u.id "
                f"where rp.status = 'signed' and c.submitted_at >= :start and c.submitted_at < :end "
                f"and {only} "
                f"group by u.id, u.full_name, p.country order by n desc"
            ),
            params,
        )
    ]
    status_counts = {
        r.status: int(r.n)
        for r in db.execute(
            text(f"select c.status, count(*) n from public.cases c where {only} group by c.status")
        )
    }
    today_local = datetime.now(UTC).astimezone(ZoneInfo(tz)).date()
    return {
        "range": {"start": start.isoformat(), "end": end.isoformat(), "timezone": tz},
        "day_hours": {"start": DAY_START_HOUR, "end": DAY_END_HOUR},
        "turnaround": {
            "overall": _stats(overall),
            "by_priority": {
                p: by_priority.get(p, {"count": 0, "median_minutes": None, "p90_minutes": None})
                for p in ("emergency", "urgent", "routine")
            },
            "by_hour_of_submission": by_hour,
            "day_vs_night": {
                s: day_night.get(
                    s, {"count": 0, "median_minutes": None, "p90_minutes": None, "within_target": 0}
                )
                for s in ("day", "night")
            },
        },
        "cases_per_day": per_day,
        "cases_per_radiologist": per_radiologist,
        "status_counts": status_counts,
        "coverage": {
            "date": today_local.isoformat(),
            "hours": coverage.coverage_by_hour(db, today_local, tz, tour=tour, with_tour=not tour),
        },
    }


def export_rows(db: Session, start: date, end: date) -> list[dict[str, Any]]:
    """FR-ADM-06: one row per case, no patient name (case number identifies it)."""
    params = {
        "start": datetime.combine(start, datetime.min.time(), tzinfo=UTC),
        "end": datetime.combine(end + timedelta(days=1), datetime.min.time(), tzinfo=UTC),
    }
    rows = db.execute(
        text(
            f"select c.case_number, c.priority, c.modality, c.body_part, c.status, c.submitted_at, c.queued_at, "
            f"c.first_claimed_at, c.reported_at, case when c.reported_at is not null then round(({_TAT})::numeric, 1) end "
            f"tat_minutes, u.full_name radiologist from public.cases c "
            f"left join public.reports r on r.case_id = c.id and r.status = 'signed' "
            f"left join public.users u on u.id = r.radiologist_id "
            f"where c.created_at >= :start and c.created_at < :end and c.tour_key is null order by c.created_at"
        ),
        params,
    )
    return [dict(r._mapping) for r in rows]
