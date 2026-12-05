"""The compact map follows real assignments. Manual choices remain available across the site."""

import re

import pytest
from sqlalchemy import select

from shms import services
from shms.models import Hazard, User
from tests.conftest import login
from tests.test_field_intake import EXCEPTION
from tests.test_role_landing import map_data


@pytest.mark.parametrize(
    ("username", "codes"),
    [
        ("ahmed", {"PRC", "TNK", "PWR", "EVP", "HYD", "WTR"}),
        ("fatima", {"CLR", "FLT", "LIM"}),
        ("ravi", {"BXH", "GRD", "DIG"}),
        ("nadia", {"CAL", "ALS"}),
        ("bilal", {"WKS"}),
        ("hessa", {"LAB"}),
        ("omar", {"PRC", "TNK", "PWR", "EVP", "HYD", "WTR"}),
        ("sara", None),
        ("yousef", None),
    ],
)
def test_default_map_includes_every_assigned_zone(client, db, username, codes):
    person = db.scalar(select(User).where(User.username == username))
    login(client, person.id)
    page = client.get("/").text
    payload = map_data(page)
    assert payload["scope"] == (sorted(codes) if codes else None)
    assert len(payload["assets"]) == 130
    if codes:
        assert set(re.findall(r'data-entry-area="([A-Z]+)"', page)) == codes
        assert all(row["area"] in codes for row in payload["cases"])


def test_explicit_zone_and_whole_refinery_are_available_outside_assignment(client, db):
    login(client, 1)
    selected = client.get("/?area=LAB&period=previous_week").text
    assert map_data(selected)["scope"] == ["LAB"]
    briefing = selected.split('id="map-area-briefing"', 1)[1].split("</section>", 1)[0]
    area_cases = [
        h for h in db.scalars(select(Hazard).where(Hazard.status.in_(services.ACTIVE))) if h.area.code == "LAB"
    ]
    assert {int(i) for i in re.findall(r'data-area-case="(\d+)"', briefing)} == {h.id for h in area_cases}
    assert "Lab coat" in briefing and "Office-only" in briefing and "Hard hat" not in briefing
    full = map_data(client.get("/?map_scope=site").text)
    assert full["scope"] is None and len({case["area"] for case in full["cases"]}) > 1


def test_unmapped_principal_plant_explicitly_allows_manual_zone_selection(client, db):
    person = db.get(User, 1)
    person.principal_plant = "Unmapped facility"
    db.commit()
    login(client, person.id)
    page = client.get("/").text
    assert "No mapped work area" in page and map_data(page)["scope"] is None
    assert map_data(client.get("/?area=WKS").text)["scope"] == ["WKS"]


@pytest.mark.parametrize(
    ("equipment", "mode", "coords", "expected", "source"),
    [
        ("HYD-PU210", "auto", {}, [508, 767], "equipment"),
        ("HYD-PU210", "manual", {"x": 510, "y": 770}, [510, 770], "manual"),
        ("HYD-PU210", "none", {}, [None, None], "none"),
        ("DIG-PU004", "auto", {}, [None, None], "none"),
        ("", "auto", {}, [None, None], "none"),
    ],
)
def test_intake_pin_tracks_the_reporters_choice(client, db, equipment, mode, coords, expected, source):
    login(client, 1)
    result = client.post(
        "/report",
        data={
            "area_id": 3,
            "area_from_equipment": True,
            "equipment_id": equipment,
            "pin_source": mode,
            "time_unknown": True,
            **coords,
            **EXCEPTION,
        },
        follow_redirects=False,
    )
    assert result.status_code == 303, result.text[-500:]
    case_id = int(result.headers["location"].split("/")[2])
    case = db.get(Hazard, case_id)
    assert case.equipment_id == (equipment or None)
    assert [case.x, case.y] == case.intake_context["pin"] == expected
    assert case.intake_context["pin_source"] == source


def test_first_visible_entry_guidance_matches_the_employees_principal_plant(client):
    login(client, 1)
    page = client.get("/").text
    first_area = re.search(r'data-entry-area="([^"]+)"', page)
    assert first_area and first_area[1] == "HYD"


def test_live_queue_outside_selected_area_keeps_map_filters(client):
    from html import unescape
    from urllib.parse import parse_qs, urlsplit

    login(client, 1)
    page = client.get("/?area=LAB&period=previous_week&group=day&level=High&category=floor_liquid").text
    queue = page.split('id="role-actions"')[1].split("</section>")[0]
    links = re.findall(r'href="([^"]+)"[^>]*>View area</a>', queue)
    assert links
    for link in links:
        target = urlsplit(unescape(link))
        params = parse_qs(target.query)
        assert target.path == "/" and target.fragment == "risk-map"
        assert params["area"] != ["LAB"]
        assert (params["period"], params["group"], params["level"], params["category"]) == (
            ["previous_week"],
            ["day"],
            ["High"],
            ["floor_liquid"],
        )


def test_manually_placed_register_coordinates_remain_at_reported_point_and_replay_preserves_source(client, db):
    from shms import operations_map

    login(client, 1)
    fields = {
        "idem_key": "pin-evidence",
        "area_from_equipment": True,
        "equipment_id": "HYD-PU210",
        "x": 508,
        "y": 767,
        "time_unknown": True,
        **EXCEPTION,
    }
    first = client.post("/report", data={**fields, "pin_source": "manual"}, follow_redirects=False)
    assert first.status_code == 303
    replay = client.post("/report", data={**fields, "pin_source": "manual"}, follow_redirects=False)
    assert replay.headers["location"] == first.headers["location"]
    case = db.get(Hazard, int(first.headers["location"].split("/")[2]))
    assert operations_map.position(case) == (508, 767)
    conflicting = client.post("/report", data={**fields, "pin_source": "equipment"}, follow_redirects=False)
    assert conflicting.status_code == 409


def test_correcting_a_draft_to_approximate_equipment_does_not_add_a_pin(client, db):
    from shms import report_context
    from shms.models import Area

    login(client, 1)
    result = client.post(
        "/report",
        data={
            "area_from_equipment": True,
            "equipment_id": "HYD-PU210",
            "pin_source": "auto",
            "time_unknown": True,
            **EXCEPTION,
        },
        follow_redirects=False,
    )
    case = db.get(Hazard, int(result.headers["location"].split("/")[2]))
    dig = db.scalar(select(Area).where(Area.code == "DIG"))
    report_context.update_draft(db, case, db.get(User, 1), area_id=dig.id, equipment_id="DIG-PU004")
    assert case.equipment_id == "DIG-PU004"
    assert (case.x, case.y) == (None, None)
    assert case.intake_context["equipment_id"] == "HYD-PU210" and case.intake_context["pin_source"] == "equipment"


def test_compact_map_labels_match_scoped_period_records(client):
    from collections import Counter

    login(client, 1)
    page = client.get("/?period=3years&map_mode=reported").text
    expected = Counter(row["area"] for row in map_data(page)["cases"])
    labels = {code: int(count) for code, count in re.findall(r'data-area-count="(\w+)" data-count="(\d+)"', page)}
    assert expected and labels == expected
    assert "area record counts" in page.lower()
