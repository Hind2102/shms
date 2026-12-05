"""Shared period selection, audit-based status snapshots and management measures.

Dates use the configured site timezone. Historical states use recorded transitions;
missing history is explicit. Risk uses stored initial assessments, not invented exposure.
"""

from __future__ import annotations

import calendar
from collections import Counter
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from statistics import median
from urllib.parse import urlencode

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from . import classification_reporting, equipment, recurrence, risk, taxonomy, work_controls
from .models import Area, Hazard, Status, utcnow
from .reporting import confirmed_query, offset, received_at, site_date

ACTIVE = {"open", "planned", "pending_verification"}
LEVELS = ("Low", "Moderate", "High", "Extreme")
COLORS = {"Low": "#299668", "Moderate": "#e6cc38", "High": "#e89525", "Extreme": "#d64745"}
PERIODS = {
    "week": "This week",
    "previous_week": "Previous week",
    "month": "This month",
    "previous_month": "Previous month",
    "quarter": "This quarter",
    "halfyear": "This half-year",
    "last6months": "Last six months",
    "year": "This year",
    "3years": "Last three years",
    "custom": "Custom dates",
}
GROUPS = {"day": "Daily", "week": "Weekly", "month": "Monthly", "quarter": "Quarterly", "halfyear": "Half-yearly"}


def shift_month(value: date, amount: int) -> date:
    year, month = divmod(value.year * 12 + value.month - 1 + amount, 12)
    return date(year, month + 1, min(value.day, calendar.monthrange(year, month + 1)[1]))


@dataclass(frozen=True)
class Selection:
    period: str
    start: date
    end: date
    group: str = "week"
    area: str = ""
    category: str = ""
    map_mode: str = "outstanding"
    messages: tuple[str, ...] = ()
    level: str = ""
    map_scope: str = ""

    @classmethod
    def parse(cls, params, now: datetime | None = None) -> Selection:
        today = site_date(now or utcnow())
        period = params.get("period", "month")
        if period not in PERIODS:
            period = "month"
        monday = today - timedelta(days=today.weekday())
        first = today.replace(day=1)
        start = {
            "week": monday,
            "previous_week": monday - timedelta(weeks=1),
            "month": first,
            "previous_month": shift_month(first, -1),
            "quarter": today.replace(month=3 * ((today.month - 1) // 3) + 1, day=1),
            "halfyear": today.replace(month=1 if today.month <= 6 else 7, day=1),
            "last6months": shift_month(today, -6) + timedelta(days=1),
            "year": today.replace(month=1, day=1),
            "3years": shift_month(today, -36),
            "custom": today.replace(day=1),
        }[period]
        end = {"previous_week": monday - timedelta(days=1), "previous_month": first - timedelta(days=1)}.get(
            period, today
        )
        messages = []
        if period == "custom":
            try:
                start, end = (date.fromisoformat(params.get(key, "")) for key in ("start", "end"))
            except (TypeError, ValueError):
                messages.append("Choose both valid dates. Showing this month through today.")
            if start > end:
                start, end = end, start
                messages.append("The date order was corrected.")
            if start > today:
                messages.append("This period has not started. No period data is available.")
            elif end > today:
                messages.append(
                    f"Period in progress. Results cover recorded data through {today:%d %b %Y} (site time)."
                )
        earliest = shift_month(today, -36)
        if start < earliest:
            start = earliest
            messages.append("History is limited to the last three years.")
        if end < start:
            end = start
        days = (end - start).days + 1
        default_group = "day" if days <= 14 else "week" if days <= 91 else "month"
        group = params.get("group", default_group)
        if group not in GROUPS:
            group = "week"
        if group == "day" and (end - start).days > 120:
            group = "month"
            messages.append("Long ranges use monthly groups to keep the trend readable.")
        area = params.get("area", "")
        from .site_layout import REPORTING

        # The compact map's native area picker submits one choice. Its canonical
        # query uses the same area as the period filters and preserves a site override.
        view = params.get("map_view")
        map_scope = params.get("map_scope", "")
        if view in ("assigned", "site") or view in REPORTING:
            area = view if view in REPORTING else ""
            map_scope = "site" if view == "site" else ""
        area = area if area in REPORTING else ""
        category = params.get("category", "")
        category = category if taxonomy.valid_filter(category) else ""
        level = params.get("level", "")
        mode = params.get("map_mode", "outstanding")
        return cls(
            period,
            start,
            end,
            group,
            area,
            category,
            mode if mode in ("outstanding", "reported") else "outstanding",
            tuple(messages),
            level if level in LEVELS else "",
            "site" if map_scope == "site" else "",
        )

    @property
    def lower(self) -> datetime:
        return datetime.combine(self.start, time.min) - offset()

    @property
    def upper(self) -> datetime:
        if self.end == date.max:
            return datetime.max
        return datetime.combine(self.end + timedelta(days=1), time.min) - offset()

    def query(self, *, fixed_dates: bool = False, area: str | None = None) -> str:
        return urlencode(
            {
                "period": "custom" if fixed_dates else self.period,
                "start": self.start.isoformat(),
                "end": self.end.isoformat(),
                "group": self.group,
                "area": self.area if area is None else area,
                "category": self.category,
                "map_mode": self.map_mode,
                "level": self.level,
                **({"map_scope": self.map_scope} if self.map_scope else {}),
            }
        )

    def includes(self, value: datetime | None) -> bool:
        return value is not None and self.lower <= value < self.upper

    def period_navigation(self, now: datetime) -> dict:
        """Keep the filters when jumping to a preset or stepping between calendar weeks/months."""
        today = site_date(now)
        presets = [
            {"label": PERIODS[key], "query": replace(self, period=key).query(), "active": self.period == key}
            for key in ("week", "previous_week", "month", "previous_month")
        ]
        if self.start > today:
            return {"presets": presets, "steps": []}
        month = self.period in ("month", "previous_month") or (
            self.period == "custom"
            and self.start.day == 1
            and self.end == min(today, shift_month(self.start, 1) - timedelta(days=1))
        )
        week = self.period in ("week", "previous_week") or (
            self.period == "custom"
            and self.start.weekday() == 0
            and self.end == min(today, self.start + timedelta(days=6))
        )
        steps = []
        if month or week:
            for delta, label in ((-1, "Earlier"), (1, "Later")):
                start = shift_month(self.start, delta) if month else self.start + timedelta(weeks=delta)
                following = shift_month(start, 1) if month else start + timedelta(weeks=1)
                if shift_month(today, -36) <= start <= today:
                    target = replace(self, start=start, end=min(today, following - timedelta(days=1)))
                    steps.append(
                        {"label": f"{label} {'month' if month else 'week'}", "query": target.query(fixed_dates=True)}
                    )
        return {"presets": presets, "steps": steps}


def state_at(hazard: Hazard, cutoff: datetime, now: datetime) -> str | None:
    if hazard.created_at >= cutoff:
        return None
    events = sorted((e for e in hazard.events if e.at < cutoff and e.to_status), key=lambda e: (e.at, e.id or 0))
    if events:
        return events[-1].to_status.lower()
    # Legacy rows cannot manufacture an historical transition from today's status.
    if cutoff >= now:
        return hazard.status.value
    return None


def bucket(value: datetime, group: str) -> date:
    d = site_date(value)
    if group == "week":
        return d - timedelta(days=d.weekday())
    if group == "month":
        return d.replace(day=1)
    if group == "quarter":
        return d.replace(month=3 * ((d.month - 1) // 3) + 1, day=1)
    if group == "halfyear":
        return d.replace(month=1 if d.month <= 6 else 7, day=1)
    return d


def next_bucket(d: date, group: str) -> date:
    return (
        d + timedelta(days={"day": 1, "week": 7}[group])
        if group in ("day", "week")
        else shift_month(d, {"month": 1, "quarter": 3, "halfyear": 6}[group])
    )


def snapshot_rows(hazards: list[Hazard], selection: Selection, now: datetime) -> tuple[list[dict], int]:
    rows, missing = [], 0
    if selection.start > site_date(now):
        return rows, missing
    cutoff = min(selection.upper, now + timedelta(microseconds=1))
    for h in hazards:
        if received_at(h) >= cutoff:
            continue
        state = state_at(h, cutoff, now)
        if state is None:
            missing += 1
            continue
        if state == "draft":
            continue
        # A reopened case may have a new due date which was not in force historically.
        later_deadline_change = any(e.at >= cutoff and e.kind == "reopened" for e in h.events)
        overdue = (
            state in ("open", "planned") and h.due_at is not None and h.due_at < cutoff and not later_deadline_change
        )
        rows.append(
            {
                "hazard": h,
                "state": state,
                "overdue": overdue,
                "historical_due_unknown": later_deadline_change,
                "new_in_period": selection.includes(received_at(h)),
                "score": h.risk_score or 0,
                "level": h.risk_level,
                "active": state in ACTIVE,
            }
        )
    return rows, missing


def compute(db: Session, selection: Selection, now: datetime | None = None) -> dict:
    now = now or utcnow()
    hazards = list(
        db.scalars(
            confirmed_query(selection.area, selection.category, selection.level).options(
                selectinload(Hazard.events), selectinload(Hazard.area), selectinload(Hazard.assignee)
            )
        )
    )
    areas = list(db.scalars(select(Area).order_by(Area.name)))
    rows, missing = snapshot_rows(hazards, selection, now)
    cohort = [r for r in rows if r["new_in_period"]]
    outstanding = [r for r in rows if r["active"]]
    map_rows = outstanding if selection.map_mode == "outstanding" else cohort
    event_pairs = [(r, e) for r in rows for e in r["hazard"].events if selection.includes(e.at) and e.at <= now]
    verified_ids = {r["hazard"].id for r, e in event_pairs if e.kind == "verified"}
    reopen_ids = {r["hazard"].id for r, e in event_pairs if e.kind == "reopened"}
    first_verified = []
    planned_delays = []
    assignment_hours = []
    for row in rows:
        h = row["hazard"]
        verifications = [e for e in h.events if e.kind == "verified" and e.at <= now]
        first = min(verifications, key=lambda e: (e.at, e.id or 0), default=None)
        if first and selection.includes(first.at):
            first_verified.append((h, first))
        if row["new_in_period"]:
            assigned = min(
                (
                    e.at
                    for e in h.events
                    if e.kind == "assigned" and received_at(h) <= e.at < selection.upper and e.at <= now
                ),
                default=None,
            )
            if assigned is not None:
                assignment_hours.append((assigned - received_at(h)).total_seconds() / 3600)
            plan = next(
                (
                    e
                    for e in h.events
                    if e.kind == "planned" and e.at < min(selection.upper, now + timedelta(microseconds=1))
                ),
                None,
            )
            if plan:
                planned_delays.append(max(0, (plan.at - received_at(h)).total_seconds() / 86400))
    cycle_days = [max(0, (e.at - received_at(h)).total_seconds() / 86400) for h, e in first_verified]
    on_time_known = [
        (h, e)
        for h, e in first_verified
        if h.due_at and not any(x.kind == "reopened" and x.at >= e.at for x in h.events)
    ]
    on_time = sum(e.at <= h.due_at for h, e in on_time_known)
    pipeline = Counter(r["state"] for r in cohort)
    levels = Counter(r["level"] for r in outstanding)
    area_rows = []
    for area in areas:
        active = [r for r in outstanding if r["hazard"].area_id == area.id]
        matching = [r for r in map_rows if r["hazard"].area_id == area.id]
        area_rows.append(
            {
                "code": area.code,
                "name": area.name,
                "active": len(active),
                "high": sum(r["level"] in ("High", "Extreme") for r in active),
                "overdue": sum(r["overdue"] for r in active),
                "reports": sum(r["hazard"].area_id == area.id for r in cohort),
                "score": sum(r["score"] for r in active),
                "map_count": len(matching),
                "map_level": max(matching, key=lambda r: r["score"])["level"] if matching else None,
            }
        )
    area_rows.sort(key=lambda r: (-r["high"], -r["overdue"], -r["active"], r["name"]))
    initial_dates = [received_at(h) for h in hazards if received_at(h) <= now]
    coverage_start = min(initial_dates, default=None)
    site_coverage_start = coverage_start
    if selection.area or selection.category or selection.level:
        site_coverage_start = db.scalar(
            select(func.min(func.coalesce(Hazard.confirmed_at, Hazard.created_at))).where(Hazard.status != Status.DRAFT)
        )
    first_site_date = site_date(site_coverage_start) if site_coverage_start else None
    start_bucket = bucket(selection.lower, selection.group)
    trend = []
    d = start_bucket
    available_end = min(selection.end, site_date(now))
    while selection.start <= available_end and d <= available_end:
        matching_reports = [r for r in cohort if bucket(received_at(r["hazard"]), selection.group) == d]
        verified = {
            r["hazard"].id for r, e in event_pairs if e.kind == "verified" and bucket(e.at, selection.group) == d
        }
        interval_start = max(d, selection.start)
        following = next_bucket(d, selection.group)
        interval_end = min(following - timedelta(days=1), available_end)
        trend.append(
            {
                "date": d.isoformat(),
                "start": interval_start.isoformat(),
                "end": interval_end.isoformat(),
                "has_history": first_site_date is not None and first_site_date <= interval_end,
                "label": interval_start.strftime("%d %b %y"),
                "reported": len(matching_reports),
                "verified": len(verified),
            }
        )
        d = following
    counts = Counter(r["hazard"].category_code for r in cohort)
    categories = []
    cumulative = 0
    for code, n in sorted(counts.items(), key=lambda item: (-item[1], taxonomy.name(item[0]))):
        cumulative += n
        categories.append(
            {"code": code, "label": taxonomy.name(code), "n": n, "cumulative": round(100 * cumulative / len(cohort), 1)}
        )
    cutoff = min(selection.upper, now)
    aging = Counter()
    for r in outstanding:
        age = max(0, (cutoff - received_at(r["hazard"])).days)
        aging[
            "0–7 days" if age <= 7 else "8–30 days" if age <= 30 else "31–90 days" if age <= 90 else "Over 90 days"
        ] += 1
    controls = Counter()
    for h, e in first_verified:
        # Only use a control if the stored closure belongs to this verified cycle.
        usable = h.verified_at == e.at and h.status == Status.CLOSED
        controls[h.control_type if usable and h.control_type else "unknown"] += 1
    paired = [
        h
        for h, e in first_verified
        if h.verified_at == e.at and h.status == Status.CLOSED and h.residual_score is not None
    ]

    def med(values):
        return round(median(values), 1) if values else None

    recurring = Counter(r["hazard"].equipment_id for r in cohort if r["hazard"].equipment_id)
    catalogue = equipment.all_equipment()
    exclusive_end = min(selection.upper, now + timedelta(microseconds=1))
    indicators = work_controls.period_indicators(db, [r["hazard"].id for r in outstanding], exclusive_end)
    indicators["effectiveness"] = recurrence.effectiveness_at(db, [r["hazard"].id for r in rows], exclusive_end)
    groups = recurrence.confirmed_groups(db, [r["hazard"] for r in cohort], exclusive_end)
    indicators["confirmed_recurrence"] = {i for group in groups for event in group for i in event}
    indicators["prior_period_returns"] = recurrence.prior_period_returns(
        db, [r["hazard"] for r in cohort], selection.lower, exclusive_end
    )
    by_id = {r["hazard"].id: r["hazard"] for r in cohort}
    confirmed_repeats = [
        {
            "occurrences": len(group),
            "case_ids": [i for event in group for i in event],
            "equipment": sorted(
                {by_id[i].equipment_id or f"{by_id[i].area.code} (area only)" for event in group for i in event}
            ),
            "category": taxonomy.name(by_id[group[0][0]].category_code),
        }
        for group in groups
    ]
    return {
        "selection": selection,
        "classification_counts": classification_reporting.counts(r["hazard"] for r in cohort),
        "now": now,
        "asof": cutoff,
        "available_end": available_end if selection.start <= available_end else None,
        "workflow_rows": {key: [r for r in rows if r["hazard"].id in ids] for key, ids in indicators.items()},
        "confirmed_repeats": confirmed_repeats,
        "areas": areas,
        "rows": rows,
        "cohort": cohort,
        "outstanding": outstanding,
        "verified": [r for r in rows if r["hazard"].id in verified_ids],
        "map_rows": map_rows,
        "reopened": [r for r in rows if r["hazard"].id in reopen_ids],
        "coverage_start": coverage_start,
        "site_coverage_start": site_coverage_start,
        "coverage_end": max(initial_dates) if initial_dates else None,
        "missing_history": missing,
        "kpis": {
            "median_assignment_hours": med(assignment_hours),
            "assignment_n": len(assignment_hours),
            "reported": len(cohort),
            "active": len(outstanding),
            "high": sum(r["level"] in ("High", "Extreme") for r in outstanding),
            "overdue": sum(r["overdue"] for r in outstanding),
            "verified": len(verified_ids),
            "reopened": len(reopen_ids),
            "pending": sum(r["state"] == "pending_verification" for r in outstanding),
            "cohort_closed": pipeline["closed"],
            "cohort_closed_share": round(100 * pipeline["closed"] / len(cohort), 1) if cohort else None,
            "median_close_days": med(cycle_days),
            "median_close_n": len(cycle_days),
            "median_plan_days": med(planned_delays),
            "median_plan_n": len(planned_delays),
            "on_time": on_time,
            "on_time_n": len(on_time_known),
            "on_time_share": round(100 * on_time / len(on_time_known), 1) if on_time_known else None,
            "median_initial": med([h.risk_score for h in paired]),
            "median_residual": med([h.residual_score for h in paired]),
            "paired_n": len(paired),
        },
        "charts": {
            "trend": trend,
            "areas": area_rows,
            "levels": [{"label": level, "n": levels[level], "color": COLORS[level]} for level in LEVELS],
            "pipeline": [
                {"key": s, "label": label, "n": pipeline[s]}
                for s, label in [
                    ("open", "Awaiting plan"),
                    ("planned", "Action planned"),
                    ("pending_verification", "Awaiting verification"),
                    ("closed", "Verified closed"),
                ]
            ],
            "categories": categories,
            "aging": [{"label": a, "n": aging[a]} for a in ["0–7 days", "8–30 days", "31–90 days", "Over 90 days"]],
            "controls": [
                {
                    "label": (
                        "Not recorded / historical cycle unavailable"
                        if key == "unknown"
                        else risk.control_types()[key]["name"]
                    ),
                    "n": n,
                }
                for key, n in controls.items()
            ],
            "recurrence": [
                {"id": key, "label": catalogue[key].label if key in catalogue else key, "n": n}
                for key, n in recurring.most_common(8)
                if n >= 2
            ],
        },
        "priority": sorted(outstanding, key=lambda r: (-r["score"], not r["overdue"], r["hazard"].created_at))[:8],
        "carried_forward": sum(not r["new_in_period"] for r in outstanding),
    }
