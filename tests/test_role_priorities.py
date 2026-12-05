"""Dashboard scope, period history and queue navigation through each role's usual routes."""

import json
import re
from datetime import datetime

import pytest
from sqlalchemy import select

from shms import services
from shms.models import Area, Hazard, User
from tests.conftest import login
from tests.test_operations import case


@pytest.mark.parametrize("username", ["ahmed", "omar"])
def test_assigned_cases_stay_with_person_while_browsing_another_area(client, db, username):
    person = db.scalar(select(User).where(User.username == username))
    codes = {"HYD", "PRC", "TNK", "PWR", "EVP", "WTR"}
    cases = db.scalars(select(Hazard).join(Area).where(Area.code.in_(codes), Hazard.status.in_(services.ACTIVE))).all()
    login(client, person.id)
    page = client.get("/?area=LAB&period=previous_week").text
    assigned = page.split('id="my-area-hazards"', 1)[1].split("</section>", 1)[0]
    ids = re.findall(r'href="/hazards/(\d+)" data-assigned-case=', assigned)
    assert {int(i) for i in ids} == {h.id for h in cases}
    scores = [db.get(Hazard, int(i)).risk_score or 0 for i in ids]
    assert scores and scores == sorted(scores, reverse=True)
    assert "My area hazards" in assigned and 'data-entry-area="LAB"' in page and "Lab coat" in page
    assert 'id="my-area-hazards"' not in client.get("/dashboard").text


def test_empty_assigned_list_distinguishes_empty_from_unmapped(client, db):
    person = db.scalar(select(User).where(User.username == "ahmed"))
    person.principal_plant = "LAB"
    lab = db.scalar(select(Area).where(Area.code == "LAB"))
    other_id = db.scalar(select(Area.id).where(Area.code == "HYD"))
    for hazard in lab.hazards:
        if hazard.status in services.ACTIVE:
            hazard.area_id = other_id
    db.commit()
    login(client, person.id)
    assert "No current unclosed hazards in your assigned areas" in client.get("/").text
    person.principal_plant = None
    db.commit()
    assert "No mapped areas are assigned to you" in client.get("/").text


@pytest.mark.parametrize("username", ["omar", "sara"])
def test_work_and_queue_expose_the_same_linked_queue_totals(client, db, username):
    login(client, db.scalar(select(User.id).where(User.username == username)))
    options = []
    for url in ("/work", "/queue"):
        page = client.get(url).text
        assert page.count('id="response-queues"') == 1
        index = page.split('id="response-queues"', 1)[1].split("</nav>", 1)[0]
        options.append(
            re.findall(
                r'href="(/queue\?focus=\w+#focused-heading)"[^>]*>\s*<strong>(\d+)</strong><span>([^<]+)</span>', index
            )
        )
    assert len(options[0]) >= 8 and options[0] == options[1]
    verify_url = next((href, n) for href, n, title in options[0] if "verif" in title.lower())
    assert client.get(verify_url[0]).text.count("data-queue-case=") == int(verify_url[1])


def test_trend_distinguishes_unknown_history_and_zero_in_filtered_period(empty_db):
    from shms import operations

    day = datetime(2026, 10, 5, 8)
    case(empty_db, day, code="CAL", asset=None)
    case(empty_db, datetime(2026, 10, 7), code="DIG")
    selection = operations.Selection.parse(
        dict(period="custom", start="2026-10-03", end="2026-10-08", group="day", area="DIG"), datetime(2026, 10, 8)
    )
    result = operations.compute(empty_db, selection, datetime(2026, 10, 8))
    trend = result["charts"]["trend"]
    assert [r["has_history"] for r in trend] == [False, False, True, True, True, True]
    assert [r["reported"] for r in trend] == [0, 0, 0, 0, 1, 0]
    assert sum(r["reported"] for r in trend) == result["kpis"]["reported"]


def test_dashboard_trend_and_table_reconcile_with_selected_dates(client):
    login(client, 9)
    html = client.get("/dashboard?period=previous_week&group=month&area=HYD").text
    assert html.index('id="reporting-trend-heading"') < html.index('id="briefing-heading"')
    trend = json.loads(re.search(r'id="ops-data">(.*?)</script>', html, re.S)[1])["charts"]["trend"]
    table = html.split("View trend data", 1)[1].split("</table>", 1)[0]
    for row in trend:
        assert row["start"] in table and row["end"] in table
        assert f"<td>{row['reported']}</td><td>{row['verified']}</td>" in table


def test_short_range_defaults_to_daily_points_and_respects_explicit_grouping():
    from shms import operations

    now = datetime(2026, 12, 5)
    assert operations.Selection.parse({"period": "month"}, now).group == "day"
    assert operations.Selection.parse({"period": "month", "group": "week"}, now).group == "week"
