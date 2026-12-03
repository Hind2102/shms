"""The briefing and its evidence lists share the historical overview's cohorts."""

import re
from datetime import datetime
from html import unescape

from sqlalchemy import select

from shms import management_insights, operations
from shms.models import Area, Hazard, Status
from tests.conftest import login
from tests.test_operations import NOW, case, selection


def test_tied_findings_and_exact_evidence_at_historical_cutoff(empty_db):
    old = case(empty_db, datetime(2026, 11, 1), score=12, level="High")
    first = case(empty_db, datetime(2026, 12, 1))
    second = case(empty_db, datetime(2026, 12, 2))
    pending = case(
        empty_db,
        datetime(2026, 12, 1),
        code="CAL",
        asset="CAL-PU150",
        score=16,
        level="Extreme",
        transitions=[
            ("closed", datetime(2026, 12, 2), "pending_verification"),
            ("verified", datetime(2026, 12, 3), "closed"),
        ],
    )
    same_pair = case(empty_db, datetime(2026, 12, 2), code="CAL", asset="CAL-PU150")
    pending.category_code = same_pair.category_code = "no_gloves"
    closed = case(
        empty_db,
        datetime(2026, 11, 15),
        transitions=[
            ("closed", datetime(2026, 12, 1), "pending_verification"),
            ("verified", datetime(2026, 12, 2), "closed"),
        ],
    )
    empty_db.commit()
    selected = selection(end="2026-12-02")
    report = management_insights.build(operations.compute(empty_db, selected, NOW))
    actual = {name: {row["hazard"].id for row in rows} for name, rows in report["evidence"].items()}
    assert actual["reported"] == {first.id, second.id, pending.id, same_pair.id}
    assert actual["active"] == actual["reported"] | {old.id}
    assert actual["verified"] == {closed.id}
    assert actual["carryover"] == actual["overdue"] == {old.id}
    assert actual["pending"] == {pending.id}
    assert actual["priority"] == {old.id, pending.id}
    assert {a["code"] for a in report["priority_areas"]} == {"DIG", "CAL"}
    assert {r["id"] for r in report["top_repeats"]} == {"CAL-PU150", "DIG-PU112"}
    assert {r["code"] for r in report["top_types"]} == {"no_gloves", "floor_liquid"}
    assert actual["repeats"] == actual["types"] == actual["reported"]
    narrowed = operations.compute(empty_db, selection(end="2026-12-02", area="DIG", category="no_gloves"), NOW)
    assert not any(management_insights.build(narrowed)["evidence"].values())


def test_missing_assessment_equipment_and_history_do_not_generate_findings(empty_db):
    unclassified = case(empty_db, datetime(2026, 12, 1), asset=None, level=None)
    unclassified.category_code = None
    unknown_state = case(empty_db, datetime(2026, 12, 1))
    unknown_state.events.clear()
    empty_db.commit()
    snapshot = operations.compute(empty_db, selection(end="2026-12-02"), NOW)
    briefing = management_insights.build(snapshot)
    assert snapshot["missing_history"] == 1
    assert [r["hazard"].id for r in briefing["evidence"]["reported"]] == [unclassified.id]
    assert briefing["priority_areas"] == briefing["top_types"] == briefing["top_repeats"] == []


def test_briefing_links_open_exact_reports_with_the_selected_filters(client, db):
    draft = Hazard(
        area=db.scalar(select(Area).where(Area.code == "DIG")),
        reporter_id=2,
        category_code="floor_liquid",
        status=Status.DRAFT,
    )
    db.add(draft)
    db.commit()
    path = "/?period=3years&group=quarter&area=DIG&category=floor_liquid"
    assert client.get(path + "&evidence=reported", follow_redirects=False).status_code == 303
    login(client, 1)
    html = client.get(path).text
    briefing = html[html.index('id="briefing-heading"') : html.index('<div class="ops-chart-grid">')]
    link = re.search(r'href="([^"]*&amp;evidence=reported)"', briefing)
    assert link
    href = unescape(link[1])
    assert "period=custom" in href and "area=DIG" in href and "category=floor_liquid" in href
    response = client.get(href)
    assert response.status_code == 200
    actual = {int(i) for i in re.findall(r'href="/hazards/(\d+)"', response.text)}
    expected = operations.compute(
        db, operations.Selection.parse({"period": "3years", "area": "DIG", "category": "floor_liquid"})
    )
    assert actual == {r["hazard"].id for r in expected["cohort"]}
    assert actual
    assert draft.id not in actual
    assert client.get(path + "&evidence=unsupported").status_code == 404
