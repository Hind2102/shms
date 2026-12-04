"""Role landing pages, linked period measures and the assigned-area map."""

import json
import re
from html import unescape

import pytest
from sqlalchemy import select

from shms.models import Area, User
from tests.conftest import login


def map_data(html: str) -> dict:
    return json.loads(re.search(r'<script type="application/json" id="ops-data">(.*?)</script>', html, re.S)[1])["map"]


@pytest.mark.parametrize(
    ("user_id", "heading"),
    [(1, "Reporting workspace"), (4, "Area actions"), (8, "Verification and escalations"), (9, "Management overview")],
)
def test_home_leads_with_role_work_and_locates_cases(client, user_id, heading):
    login(client, user_id)
    page = client.get("/").text
    assert f"<h1>{heading}</h1>" in page
    assert page.index('id="role-actions"') < page.index('id="ops-plan"')
    assert "data-locate-case=" in page
    assert '<details id="management"' in page
    assert '<details id="management" open' in client.get("/dashboard").text


def test_owner_map_uses_owned_areas_and_full_site_is_available(client, db):
    login(client, 4)
    page = client.get("/").text
    owner = db.get(User, 4)
    codes = {a.code for a in db.scalars(select(Area).where(Area.owner_id == owner.id))}
    data = map_data(page)
    assert set(data["scope"]) == codes
    assert all(c["area"] in codes for c in data["cases"])
    assert "scope=assigned" in page
    assert map_data(client.get("/dashboard").text)["scope"] is None


def test_management_links_match_distinct_extreme_and_cohort_counts(client):
    login(client, 9)
    page = client.get("/?period=3years").text
    for measure in ("extreme", "cohort_closed"):
        link = re.search(r'<a class="home-kpi[^"\n]*" href="([^"]*&amp;evidence=' + measure + r')"', page)
        assert link
        evidence = client.get(unescape(link[1]))
        assert evidence.status_code == 200
        cases = re.findall(r'<td><a href="/hazards/(\d+)">', evidence.text)
        if measure == "extreme":
            assert evidence.text.count('class="lvl Extreme"') == len(cases)
        else:
            assert evidence.text.count("<td>Closed</td>") == len(cases)


def test_owner_queue_includes_delegated_actions_and_excludes_unrelated_ones(client, db):
    from shms import services
    from shms.models import Hazard

    owner = db.get(User, 4)
    candidates = db.scalars(
        select(Hazard).where(Hazard.assignee_id != owner.id, Hazard.status.in_(services.AWAITING_ACTION)).limit(2)
    ).all()
    delegated, unrelated = candidates
    delegated.action_owner_id = owner.id
    unrelated.action_owner_id = unrelated.assignee_id
    db.commit()
    login(client, 4)
    queue = client.get("/queue").text
    assert f'href="/hazards/{delegated.id}"' in queue
    assert f'href="/hazards/{unrelated.id}"' not in queue


def test_owner_heat_and_equipment_apply_the_same_area_scope(client, monkeypatch):
    from shms import schematic_map

    login(client, 4)
    page = client.get("/").text
    data = map_data(page)
    expected = {c["id"] for c in data["cases"]}
    captured = []
    monkeypatch.setattr(
        schematic_map, "png", lambda view: captured.extend(r["hazard"].id for r in view["map_rows"]) or b"test"
    )
    heat_path = unescape(re.search(r'<image id="ops-heat" href="([^"]+)"', page)[1])
    assert client.get(heat_path).status_code == 200
    assert set(captured) == expected
    assert all(
        "hidden" in re.search(r'data-map-asset="' + a["id"] + r'"([^>]*)>', page)[1]
        for a in data["assets"]
        if a["area_code"] not in data["scope"]
    )
