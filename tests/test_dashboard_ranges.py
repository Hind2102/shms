"""The role calendar and consolidated management tables use the displayed inclusive site dates."""

import csv
import re
from datetime import datetime, timedelta
from html import unescape

import pytest

from shms.models import utcnow
from tests.conftest import login
from tests.test_operations import case


@pytest.mark.parametrize("user_id", [1, 4, 8, 9])
def test_role_home_leads_with_current_cases_and_map_before_period_controls(client, user_id):
    login(client, user_id)
    live = client.get("/").text
    date = (utcnow().date() - timedelta(days=100)).isoformat()
    history = client.get("/", params={"period": "custom", "start": date, "end": date}).text
    for page in (live, history):
        form, first_case = page.index('id="overview-filters"'), page.index('id="role-actions"')
        assert page.index("</h1>") < first_case < page.index('id="ops-plan"') < form
        assert form < page.index('id="ops-start"') < page.index('id="ops-end"')
        for secondary in ('id="management-alerts"', 'aria-label="Period findings"', 'class="role-summary'):
            if secondary in page:
                assert page.index('id="ops-plan"') < page.index(secondary)
        assert "<details" not in page[page.rfind("<section", 0, form) : form]
    assert re.findall(r'data-home-case="(\d+)"', live) == re.findall(r'data-home-case="(\d+)"', history)


def test_management_dates_reach_ranking_evidence_table_map_and_csv(client, db):
    year = utcnow().year - 2
    # Midnight 15 December and the end of 15 January in UTC+4.
    first = datetime(year, 12, 14, 20)
    following = datetime(year + 1, 1, 15, 20)
    tick = timedelta(microseconds=1)
    case(db, first - tick, level="High", score=12)
    included = [case(db, at, level="High", score=12) for at in (first, following - tick)]
    case(db, following, level="High", score=12)
    case(db, first, code="CAL", level="High", score=12)
    case(db, first)
    login(client, 9)
    params = {
        "period": "custom",
        "start": f"{year}-12-15",
        "end": f"{year + 1}-01-15",
        "area": "DIG",
        "category": "floor_liquid",
        "level": "High",
        "rank": "risk",
        "map_mode": "reported",
    }
    for path in ("/dashboard", "/analysis"):
        html = client.get(path, params=params).text
        assert "<h1>Management overview</h1>" in html
        assert 'id="category-comparison" open' in html
        table = html.split('id="analysis-tables"', 1)[1]
        assert "2 confirmed reports in this view" in table
        csv_href = unescape(re.search(r'href="(/analysis.csv\?[^"]+)"', table)[1])
        export = list(csv.DictReader(client.get(csv_href).text.splitlines()[1:]))
        assert [(r["area_code"], r["reports"], r["risk_sum"]) for r in export] == [("DIG", "2", "24")]
        map_href = unescape(re.search(r'href="(/site\?[^"]+)"', table)[1])
        map_html = client.get(map_href).text
        assert "2 matching reports" in map_html
        heat_href = unescape(re.search(r'id="heat-layer" href="([^"]+)"', map_html)[1])
        assert params["start"] in heat_href and params["end"] in heat_href
        evidence = unescape(re.search(r'href="([^"]*&amp;evidence=recorded_type[^"]*)"', html)[1])
        assert set(re.findall(r'<td><a href="/hazards/(\d+)">', client.get(evidence).text)) == {
            str(h.id) for h in included
        }


def test_period_in_progress_retains_requested_end_and_excludes_future_receipts(empty_db):
    from shms import operations

    now = datetime(2026, 12, 5, 12)
    received = case(empty_db, datetime(2026, 11, 15, 8))
    case(empty_db, now + timedelta(microseconds=1))
    params = dict(period="custom", start="2026-11-15", end="2026-12-15", group="day", map_mode="reported")
    selected = operations.Selection.parse(params, now)
    assert selected.end.isoformat() == "2026-12-15"
    snapshot = operations.compute(empty_db, selected, now)
    assert snapshot["asof"] == now
    assert [r["hazard"].id for r in snapshot["map_rows"]] == [received.id]
    assert snapshot["charts"]["trend"][-1]["date"] == "2026-12-05"
    future = operations.Selection.parse(dict(params, start="2026-12-06"), now)
    assert future.messages and operations.compute(empty_db, future, now)["rows"] == []


def test_period_export_identifies_selected_area_and_elapsed_site_dates(client):
    from shms.reporting import site_date

    login(client, 9)
    today = site_date(utcnow())
    end = today + timedelta(days=10)
    params = {"period": "custom", "start": today.isoformat(), "end": end.isoformat(), "area": "DIG"}
    rows = list(csv.DictReader(client.get("/overview.csv", params=params).text.splitlines()))
    assert [(r["area_code"], r["period_end"], r["available_through_site_date"]) for r in rows] == [
        ("DIG", end.isoformat(), today.isoformat())
    ]
