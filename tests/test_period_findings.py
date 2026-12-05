"""Manager Home, analysis and the historical dashboard present the same evidence."""

import re
from datetime import date, datetime, timedelta
from html import unescape
from urllib.parse import parse_qsl, urlsplit

from shms import management_insights, operations
from shms.models import utcnow
from tests.conftest import login
from tests.test_operations import case


def test_previous_calendar_periods_and_stepping_keep_scope(settings):
    # 1 March in Dubai while the stored UTC date is still 29 February.
    now = datetime(2024, 2, 29, 20)
    filters = {"area": "DIG", "category": "floor_liquid", "level": "High", "map_mode": "reported"}
    month = operations.Selection.parse(dict(period="previous_month", **filters), now)
    assert (month.start, month.end) == (date(2024, 2, 1), date(2024, 2, 29))
    earlier, later = [
        operations.Selection.parse(dict(parse_qsl(step["query"])), now)
        for step in month.period_navigation(now)["steps"]
    ]
    assert (earlier.start, earlier.end) == (date(2024, 1, 1), date(2024, 1, 31))
    assert (later.start, later.end) == (date(2024, 3, 1), date(2024, 3, 1))
    assert [s["label"] for s in later.period_navigation(now)["steps"]] == ["Earlier month"]
    for link in month.period_navigation(now)["presets"] + earlier.period_navigation(now)["steps"]:
        assert filters.items() <= dict(parse_qsl(link["query"])).items()
    # Monday 4 March at local midnight switches to the next reporting week.
    week = operations.Selection.parse({"period": "previous_week"}, datetime(2024, 3, 3, 20))
    assert (week.start, week.end) == (date(2024, 2, 26), date(2024, 3, 3))


def test_period_change_matches_complete_days_at_site_midnight(empty_db):
    now = datetime(2026, 12, 9, 21)
    case(empty_db, datetime(2026, 11, 1))  # Previous history, outside this reporting cohort.
    early = case(empty_db, datetime(2026, 11, 30, 20))
    middle = case(empty_db, datetime(2026, 12, 4, 20))
    late1 = case(empty_db, datetime(2026, 12, 5, 20))
    late2 = case(empty_db, datetime(2026, 12, 9, 19, 59))
    today = case(empty_db, datetime(2026, 12, 9, 20))
    late1.created_at = datetime(2026, 10, 1)  # Group by confirmation.
    empty_db.commit()
    selected = operations.Selection.parse({"period": "month"}, now)
    findings = management_insights.build(operations.compute(empty_db, selected, now))
    early_range, late_range = findings["change"]["intervals"]
    assert (early_range["start"].day, early_range["end"].day, late_range["start"].day, late_range["end"].day) == (
        1,
        4,
        6,
        9,
    )
    assert findings["change"]["direction"] == "More reports"
    assert [r["hazard"].id for r in early_range["rows"]] == [early.id]
    assert {r["hazard"].id for r in late_range["rows"]} == {late1.id, late2.id}
    assert {middle.id, today.id} <= {r["hazard"].id for r in findings["evidence"]["reported"]}


def test_peak_includes_closed_cases_and_area_matches_do_not_imply_same_equipment(empty_db):
    now = datetime(2026, 12, 10)
    a = case(empty_db, datetime(2026, 12, 1), asset=None, score=16, level="Extreme")
    b = case(
        empty_db,
        datetime(2026, 12, 2),
        asset="CAL-PU150",
        code="CAL",
        score=16,
        level="Extreme",
        transitions=(
            ("closed", datetime(2026, 12, 3), "pending_verification"),
            ("verified", datetime(2026, 12, 4), "closed"),
        ),
    )
    b.category_code = "no_gloves"
    c = case(empty_db, datetime(2026, 12, 8))
    c.risk_score = c.risk_level = None
    case(empty_db, datetime(2026, 11, 1), score=25, level="Extreme")
    empty_db.commit()
    selected = operations.Selection.parse({"period": "month"}, now)
    result = management_insights.build(operations.compute(empty_db, selected, now))
    assert {r["hazard"].id for r in result["evidence"]["highest_risk"]} == {a.id, b.id}
    assert len(result["peak_labels"]) == 2
    assert result["top_repeats"] == []
    assert result["unknown_equipment"] == 1
    assert {r["hazard"].id for r in result["evidence"]["area_repeats"]} == {a.id, c.id}
    assert result["change"]["direction"] == "Fewer reports"


def test_newly_reported_type_uses_established_site_history_for_earlier_zero(empty_db):
    case(empty_db, datetime(2026, 10, 1))
    first_gloves = case(empty_db, datetime(2026, 12, 8), code="CAL")
    first_gloves.category_code = "no_gloves"
    empty_db.commit()
    now = datetime(2026, 12, 10)
    selected = operations.Selection.parse({"period": "month", "area": "CAL", "category": "no_gloves"}, now)
    view = operations.compute(empty_db, selected, now)
    change = management_insights.build(view)["change"]
    assert view["coverage_start"] == first_gloves.confirmed_at
    assert change["direction"] == "More reports"
    assert [interval["n"] for interval in change["intervals"]] == [0, 1]


def test_empty_or_incomplete_windows_do_not_assert_a_trend(empty_db):
    now = datetime(2026, 12, 1)
    selected = operations.Selection.parse({"period": "month"}, now)
    assert (
        management_insights.build(operations.compute(empty_db, selected, now))["change"]["direction"]
        == "No reports in this period"
    )
    case(empty_db, now)
    result = management_insights.build(operations.compute(empty_db, selected, now))
    assert result["change"]["direction"] == "Insufficient completed days" and not result["change"]["intervals"]


def test_category_ranking_and_exact_type_links(client, db):
    at = (utcnow() - timedelta(days=270)).replace(hour=12)
    a = case(db, at)
    b = case(db, at)
    b.risk_score = None
    c = case(db, at, score=20, level="Extreme")
    c.category_code = "no_gloves"
    case(db, at, code="CAL", score=25, level="Extreme")
    db.commit()
    login(client, 9)
    params = dict(period="custom", start=at.date(), end=at.date(), area="DIG")
    for rank, expected in (("risk", [{c.id}, {a.id, b.id}]), ("frequency", [{a.id, b.id}, {c.id}])):
        html = client.get("/analysis", params=dict(**params, rank=rank)).text
        table = html.split('id="category-comparison" open', 1)[1].split("</table>")[0]
        links = re.findall(r'href="([^"]+&amp;evidence=recorded_type[^"]+)"', table)
        assert len(links) == 2 and "20/25" in table and "6/25" in table
        for href, ids in zip(links, expected, strict=True):
            evidence = client.get(unescape(href))
            assert set(map(int, re.findall(r'<td><a href="/hazards/(\d+)">', evidence.text))) == ids


def test_period_shortcuts_and_evidence_across_all_manager_entry_points(client, db):
    # Earlier than the default seed. Supply a known history span and filtered receipts.
    at = (utcnow() - timedelta(days=290)).replace(hour=12, minute=0, second=0, microsecond=0)
    case(db, at - timedelta(days=3), score=12, level="High")
    first = case(db, at, score=12, level="High")
    late = case(db, at + timedelta(days=2), score=15, level="High")
    case(db, at + timedelta(days=2), code="CAL", score=15, level="High")
    login(client, 9)
    params = dict(
        period="custom",
        start=at.date(),
        end=(at + timedelta(days=3)).date(),
        area="DIG",
        level="High",
        map_mode="reported",
    )
    for path in ("/", "/analysis", "/dashboard"):
        html = client.get(path, params=params).text
        assert html.count('aria-label="Period findings"') == 1
        heading = html.index("Most frequently reported")
        for label in ("Highest assessed risk", "Repeated locations", "Change in reporting"):
            assert html.index(label, heading) > heading
        shortcut = unescape(re.search(r'href="([^"]+)"[^>]*>Previous month</a>', html)[1])
        assert urlsplit(shortcut).path == path
        assert {"period": "previous_month", "area": "DIG", "level": "High", "map_mode": "reported"}.items() <= dict(
            parse_qsl(urlsplit(shortcut).query)
        ).items()
        assert "Same report count" in html
        for key, ids in (
            ("highest_risk", {late.id}),
            ("repeats", {first.id, late.id}),
            ("trend_early", {first.id}),
            ("trend_late", {late.id}),
        ):
            href = unescape(re.search(r'href="([^"]*&amp;evidence=' + key + r')"', html)[1])
            evidence = client.get(href)
            assert evidence.status_code == 200
            assert set(map(int, re.findall(r'<td><a href="/hazards/(\d+)">', evidence.text))) == ids
