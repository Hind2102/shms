"""Site analysis (v1.7.0): area × hazard-type matrix, top open High/Extreme, overdue by area, monthly trend per area,
most common hazard per area, and CSV export. Every block carries the sentence that states its calculation."""

from __future__ import annotations

import csv
import io
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import heatmap, operations, reporting, taxonomy
from .models import Area, Hazard, Status, utcnow

WINDOWS = (30, 90, 180, 365, 0)
TREND_MONTHS = 6
ACTIVE = (Status.OPEN, Status.PLANNED, Status.PENDING_VERIFICATION)

BASIS = {
    "matrix": "Confirmed reports (drafts excluded) per area and hazard type in the selected window and status; risk "
    "= sum of their risk scores (consequence × likelihood).",
    "top": "Active hazards (open, planned or awaiting verification) rated High or Extreme, any report date, highest risk "
    "score first.",
    "overdue": "Open or planned hazards past their target close date, any report date, per area; the oldest is the "
    "longest time past its target.",
    "trend": "Confirmations by site-local month, including the current month to date. The trend covers six months and "
    "all statuses within the selected area, hazard type and initial risk band. Older confirmed records without a "
    "confirmation timestamp use their creation time. A dated receipt is counted even if its historical status is unknown.",
    "common": "Hazard type with the most confirmed reports per area in the selected window and status (ties: "
    "alphabetical).",
}


@dataclass
class Analysis:
    filters: heatmap.Filters
    areas: list[Area]
    categories: list[str | None]
    matrix: dict[tuple[str, str | None], dict]
    area_totals: dict[str, dict]
    top: list[Hazard]
    overdue: dict[str, dict]
    months: list[str]
    trend: dict[str, list[int]]
    common: dict[str, tuple[str, int] | None]
    total: int
    now: datetime


def compute(db: Session, f: heatmap.Filters, now: datetime | None = None) -> Analysis:
    now = now or utcnow()
    area_query = select(Area).order_by(Area.name)
    if f.area:
        area_query = area_query.where(Area.code == f.area)
    areas = list(db.scalars(area_query))
    by_id = {a.id: a for a in areas}
    confirmed = [
        h for h in db.scalars(reporting.confirmed_query(f.area, f.category, f.level)) if reporting.received_at(h) <= now
    ]
    pool = [h for h in confirmed if heatmap.matches(h, f, now)]

    matrix: dict[tuple[str, str | None], dict] = defaultdict(lambda: {"count": 0, "risk": 0, "active": 0})
    totals: dict[str, dict] = {a.code: {"count": 0, "risk": 0} for a in areas}
    for h in pool:
        code = by_id[h.area_id].code
        cell = matrix[(code, h.category_code)]
        cell["count"] += 1
        cell["risk"] += h.risk_score or 0
        cell["active"] += h.status in ACTIVE
        totals[code]["count"] += 1
        totals[code]["risk"] += h.risk_score or 0
    used = {c for _, c in matrix}
    known = taxonomy.categories()
    categories = [c for c in known if c in used]
    categories.extend(sorted(used.difference(known), key=lambda c: c or ""))

    top = sorted(
        (h for h in confirmed if h.status in ACTIVE and h.risk_level in heatmap.HIGH_LEVELS),
        key=lambda h: (-(h.risk_score or 0), h.created_at),
    )[:15]

    overdue: dict[str, dict] = {}
    for h in confirmed:
        if heatmap.is_overdue(h, now):
            code = by_id[h.area_id].code
            row = overdue.setdefault(code, {"count": 0, "oldest_days": 0, "high": 0})
            row["count"] += 1
            row["high"] += h.risk_level in heatmap.HIGH_LEVELS
            row["oldest_days"] = max(row["oldest_days"], (now - h.due_at).days)

    current_month = operations.bucket(now, "month")
    if f.period:
        start = f.period.start.replace(day=1)
        end = min(f.period.end, operations.site_date(now)).replace(day=1)
        n_months = (end.year - start.year) * 12 + end.month - start.month + 1
        months = (
            [operations.shift_month(start, i) for i in range(n_months)]
            if f.period.start <= operations.site_date(now)
            else []
        )
    else:
        months = [operations.shift_month(current_month, i) for i in range(1 - TREND_MONTHS, 1)]
    trend = {a.code: [0] * len(months) for a in areas}
    for h in pool if f.period else confirmed:
        key = operations.bucket(reporting.received_at(h), "month")
        if key in months:
            trend[by_id[h.area_id].code][months.index(key)] += 1

    common: dict[str, tuple[str, int] | None] = {}
    for a in areas:
        counts = Counter(h.category_code for h in pool if h.area_id == a.id and h.category_code)
        common[a.code] = min(counts.items(), key=lambda kv: (-kv[1], kv[0])) if counts else None

    labels = [m.strftime("%b %Y") for m in months]
    return Analysis(f, areas, categories, dict(matrix), totals, top, overdue, labels, trend, common, len(pool), now)


def csv_text(a: Analysis) -> str:
    """One row per area × hazard type with records, plus the area's overdue count and most common type."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["# " + a.filters.describe() + " · generated " + a.now.strftime("%Y-%m-%d %H:%M") + " UTC"])
    w.writerow(["area_code", "area", "hazard_code", "hazard", "reports", "risk_sum", "active", "area_overdue"])
    for area in a.areas:
        for cat in a.categories:
            cell = a.matrix.get((area.code, cat))
            if cell:
                w.writerow(
                    [
                        area.code,
                        area.name,
                        cat,
                        taxonomy.name(cat),
                        cell["count"],
                        cell["risk"],
                        cell["active"],
                        a.overdue.get(area.code, {}).get("count", 0),
                    ]
                )
    return buf.getvalue()


def heat_class(value: int, peak: int) -> str:
    """Matrix cell shading class (0 = none … 4 = highest), relative to the highest cell in this view."""
    if not value or not peak:
        return "h0"
    return f"h{min(4, 1 + int(3 * value / peak))}"
