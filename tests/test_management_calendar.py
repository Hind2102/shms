"""Management receipts use site-local confirmation dates and drill through to their original cohort."""

import csv
import io
import json
import re
from datetime import datetime, timedelta
from html import unescape
from urllib.parse import parse_qs, urlencode, urlsplit

from sqlalchemy import select

from shms import analysis, heatmap, operations
from shms.models import Area, Hazard, Status, utcnow
from tests.conftest import login
from tests.test_operations import case


def test_analysis_and_dashboard_share_the_local_confirmation_month(empty_db):
    # At this instant it is January in UTC and already February at the site.
    now = datetime(2027, 1, 31, 21)
    before = datetime(2027, 1, 31, 19, 59, 59)
    midnight = before + timedelta(seconds=1)
    case(empty_db, before)
    instant = case(empty_db, midnight)
    delayed = case(empty_db, midnight)
    delayed.created_at = datetime(2026, 12, 5)
    legacy = case(empty_db, midnight)
    legacy.confirmed_at = None
    draft = case(empty_db, midnight)
    draft.status = Status.DRAFT
    draft.confirmed_at = None
    empty_db.commit()
    report = analysis.compute(empty_db, heatmap.Filters(window_days=30, status="all"), now)
    dashboard = operations.compute(empty_db, operations.Selection.parse({"period": "month"}, now), now)
    assert report.months[-2:] == ["Jan 2027", "Feb 2027"]
    assert report.trend["DIG"][-2:] == [1, 3]
    assert dashboard["kpis"]["reported"] == 3
    assert {r["hazard"].id for r in dashboard["cohort"]} == {delayed.id, legacy.id, instant.id}
    # Both UTC instants at the month boundary are inside the 30-day window.
    assert report.total == 4
    assert list(csv.reader(io.StringIO(analysis.csv_text(report))))[2][4] == "4"


def test_six_month_trend_includes_first_dubai_midnight_through_confirmation_instant(empty_db):
    # July–December locally. The first four hours of July are still June in stored UTC.
    first = datetime(2026, 6, 30, 20)
    now = datetime(2026, 12, 5, 14, 52)
    tick = timedelta(microseconds=1)
    case(empty_db, first - tick)
    case(empty_db, first)
    delayed = case(empty_db, first + tick)
    delayed.created_at = first - tick
    case(empty_db, now)
    case(empty_db, now + tick)
    empty_db.commit()

    view = analysis.compute(empty_db, heatmap.Filters(status="all"), now)
    assert view.months == ["Jul 2026", "Aug 2026", "Sep 2026", "Oct 2026", "Nov 2026", "Dec 2026"]
    assert view.trend["DIG"] == [2, 0, 0, 0, 0, 1]


def test_matrix_and_exports_retain_scope_for_filtered_receipts(client, db):
    # Earlier than every rolling seed entry, inside retained management history.
    at = utcnow() - timedelta(days=301)
    at = at.replace(hour=12, minute=0, second=0, microsecond=0)
    day = at.date().isoformat()
    older = case(db, at - timedelta(days=1), score=12, level="High")
    wanted = case(db, at, score=12, level="High")
    case(db, at)  # same cell, Moderate
    case(db, at, code="CAL", score=12, level="High")
    other_type = case(db, at, score=12, level="High")
    other_type.category_code = "no_gloves"
    db.commit()
    login(client, 9)
    params = dict(period="custom", start=day, end=day, level="High", map_mode="reported")
    html = client.get("/dashboard", params=params).text
    matrix = html.split('class="category-matrix">', 1)[1].split("</table>", 1)[0]
    row = matrix.split('data-filter-area="DIG"', 1)[1].split("</tr>", 1)[0]
    hrefs = [(unescape(url), int(n)) for url, n in re.findall(r'<a href="([^"]+)"[^>]*>(\d+)</a>', row)]
    assert sorted(n for _, n in hrefs) == [1, 1]
    case_sets = []
    for href, n in hrefs:
        query = parse_qs(urlsplit(href).query)
        for key in ("start", "end", "level", "period", "map_mode"):
            assert query[key] == [params[key]]
        supporting = client.get(href)
        ids = set(map(int, re.findall(r'href="/hazards/(\d+)"', supporting.text)))
        assert supporting.status_code == 200 and len(ids) == n
        case_sets.append(ids)
    assert {wanted.id} in case_sets and {other_type.id} in case_sets

    chart = json.loads(re.search(r'id="ops-data">(.*?)</script>', html, re.S)[1])
    assert len(chart["map"]["cases"]) == 3 and older.id not in {case["id"] for case in chart["map"]["cases"]}
    export_url = unescape(re.search(r'href="(/overview.csv\?[^"]+)"', html)[1])
    rows = {r["area_code"]: r for r in csv.DictReader(io.StringIO(client.get(export_url).text))}
    assert (rows["DIG"]["reported_in_period"], rows["DIG"]["outstanding_at_period_end"]) == ("2", "3")

    # Current-status Analysis has its own rolling window; the area, type and risk filters still apply to its export.
    path = "/analysis?" + urlencode(dict(window="365", status="all", area="DIG", category="floor_liquid", level="High"))
    html = client.get(path).text
    url = unescape(re.search(r'href="(/analysis.csv\?[^"]+)"', html)[1])
    query = parse_qs(urlsplit(url).query)
    assert (query.get("area"), query.get("category"), query.get("level")) == (["DIG"], ["floor_liquid"], ["High"])
    csv_lines = client.get(url).text.splitlines()
    exported = list(csv.DictReader(csv_lines[1:]))
    assert {(r["area_code"], r["hazard_code"]) for r in exported} == {("DIG", "floor_liquid")}
    # All these seed and controlled confirmations are within the 365-day window.
    scoped_ids = set(
        db.scalars(
            select(Hazard.id)
            .join(Hazard.area)
            .where(
                Area.code == "DIG",
                Hazard.category_code == "floor_liquid",
                Hazard.risk_level == "High",
                Hazard.status != Status.DRAFT,
            )
        )
    )
    assert int(exported[0]["reports"]) == len(scoped_ids)
    assert {wanted.id, older.id} <= scoped_ids


def test_legacy_unclassified_receipts_stay_in_analysis_export(empty_db):
    now = datetime(2026, 12, 8, 12)
    for code in (None, "retired_type", "floor_liquid"):
        report = case(empty_db, now - timedelta(days=1))
        report.category_code = code
    empty_db.commit()

    view = analysis.compute(empty_db, heatmap.Filters(status="all"), now)
    rows = list(csv.DictReader(analysis.csv_text(view).splitlines()[1:]))
    assert {row["hazard_code"] for row in rows} == {"", "retired_type", "floor_liquid"}
    assert sum(int(row["reports"]) for row in rows) == view.total == 3
