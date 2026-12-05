"""Current site hazards, personal histories and focused response queues."""

import re
from datetime import timedelta

from sqlalchemy import select, update

from shms import services
from shms.models import Hazard, Status, User, utcnow
from tests.conftest import login
from tests.test_operations import case


def test_current_home_ignores_map_period_and_includes_other_employees(client, db):
    now = utcnow()
    db.execute(update(Hazard).where(Hazard.status.in_(services.ACTIVE)).values(risk_score=1, risk_level="Low"))
    overdue = case(db, now - timedelta(days=9), score=25, level="Extreme")
    upcoming = case(db, now, score=20, level="Extreme")
    for hazard in [overdue, upcoming]:
        hazard.reporter_id = 2
    db.commit()
    for uid in (1, 4, 8, 9):
        login(client, uid)
        home = client.get("/?period=custom&start=2000-01-01&end=2000-01-31").text
        side = home.split('id="role-actions"', 1)[1].split("</section>", 1)[0]
        assert "Current unclosed hazards" in side
        assert re.findall(r'data-home-case="(\d+)"', side)[:2] == [str(overdue.id), str(upcoming.id)]
        for row, state in zip(side.split('class="role-case"')[1:3], ("Overdue", "On time"), strict=True):
            assert state in row and overdue.area.owner.name in row
        assert 'id="my-reports"' not in home


def test_home_view_all_contains_only_current_confirmed_cases_in_risk_order(client, db):
    login(client, 1)
    home = client.get("/").text
    assert 'href="/hazards?status=unclosed"' in home
    cases = db.scalars(
        select(Hazard).where(Hazard.status.in_([Status.OPEN, Status.PLANNED, Status.PENDING_VERIFICATION]))
    ).all()
    page = client.get("/hazards?status=unclosed").text
    rows = re.findall(r'<tr><td><a href="/hazards/(\d+)">', page)
    assert {int(case_id) for case_id in rows} == {h.id for h in cases}
    rendered_risks = [db.get(Hazard, int(case_id)).risk_score for case_id in rows]
    assert rendered_risks == sorted(rendered_risks, reverse=True)


def test_personal_history_includes_every_report_and_excludes_other_reporters(client, db):
    login(client, 1)
    expected = set(db.scalars(select(Hazard.id).where(Hazard.reporter_id == 1)))
    assert len(expected) > 20
    page = client.get("/work").text
    personal = page.split('id="my-reports"', 1)[1].split("</table>", 1)[0]
    assert {int(id_) for id_ in re.findall(r'href="/hazards/(\d+)"', personal)} == expected
    assert db.get(User, 1).name in page


def test_queue_focus_reconciles_counts_and_only_lists_matching_cases(client, db):
    login(client, 8)
    active = case(db, utcnow(), score=25, level="Extreme")
    unclosed = client.get("/queue?focus=active")
    assert unclosed.status_code == 200
    assert f'data-queue-case="{active.id}"' in unclosed.text
    for key in ("active", "overdue", "waiting", "attention", "verification", "investigation", "actions", "escalated"):
        link = re.search(
            r'href="/queue\?focus=' + key + r'#focused-heading"[^>]*>\s*<strong>(\d+)</strong>', unclosed.text
        )
        assert link, key
        page = client.get("/queue?focus=" + key)
        assert page.status_code == 200
        assert len(re.findall(r'data-queue-case="\d+"', page.text)) == int(link[1]), key
        if key in ("verification", "overdue"):
            assert f'data-queue-case="{active.id}"' not in page.text
    assert client.get("/queue?focus=typo").status_code == 422


def test_large_unclosed_register_pages_preserve_search_and_risk_order(client, db):
    from html import unescape

    from sqlalchemy import insert

    from shms.models import Area

    area = db.scalar(select(Area).where(Area.code == "DIG"))
    now = utcnow()
    db.execute(
        insert(Hazard),
        [
            {
                "reporter_id": 1,
                "area_id": area.id,
                "created_at": now,
                "confirmed_at": now,
                "due_at": now,
                "status": Status.OPEN,
                "description": "Scrollable priority population",
                "category_code": "floor_liquid",
                "risk_score": 15 if i % 2 else 12,
                "risk_level": "High",
            }
            for i in range(303)
        ],
    )
    db.commit()
    login(client, 1)
    filters = {
        "area": "DIG",
        "status": "unclosed",
        "category": "floor_liquid",
        "level": "High",
        "q": "Scrollable priority",
    }
    first = client.get("/hazards", params=filters)
    match = re.search(r'<a rel="next" href="([^"]+)"', first.text)
    assert match
    second = client.get(unescape(match[1]))
    for key, value in filters.items():
        assert second.url.params[key] == value
    rows = r'<tr><td><a href="/hazards/(\d+)">'
    first_ids, second_ids = [list(map(int, re.findall(rows, response.text))) for response in (first, second)]
    assert (len(first_ids), len(second_ids)) == (300, 3)
    ids = first_ids + second_ids
    assert len(set(ids)) == 303
    scores = dict(
        db.execute(
            select(Hazard.id, Hazard.risk_score).where(Hazard.description == "Scrollable priority population")
        ).all()
    )
    assert [scores[case_id] for case_id in ids] == [15] * 151 + [12] * 152
    assert '<a rel="next"' not in second.text and '<a rel="prev"' in second.text
