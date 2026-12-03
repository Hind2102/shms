"""Browse only current independently verified closures and their recorded evidence."""

import re
from datetime import datetime, timedelta
from html import unescape
from urllib.parse import urljoin

import pytest
from sqlalchemy import select

from shms import services
from shms.models import Area, Hazard, Status, User
from tests.conftest import jpeg_bytes, login


@pytest.fixture
def closure(db):
    reporter = db.scalar(select(User).where(User.username == "ahmed"))
    area = db.scalar(select(Area).where(Area.code == "DIG"))
    at = datetime(2025, 8, 9, 19)
    h = services.create_draft(db, reporter, area, "before.jpg", None, at=at, equipment_id="DIG-PU112")
    services.confirm(
        db,
        h,
        reporter,
        services.Confirmation(
            category_code="floor_liquid",
            description="Droplets on the pump base",
            consequence=4,
            likelihood=2,
            immediate_action="Placed absorbent pads",
        ),
        at=at,
    )
    services.close(
        db,
        h,
        area.owner,
        "Replaced worn flange gasket",
        "after.jpg",
        at=at + timedelta(minutes=45),
        control_type="engineering",
        residual_consequence=3,
        residual_likelihood=1,
        cause_note="Worn gasket at the outlet",
        source_action="Repaired the flange seal",
        closure_evidence_note="No drips during inspection",
    )
    services.verify(db, h, reporter, "Observed dry flange under load", at=at + timedelta(hours=1))
    db.commit()
    return h


def test_library_requires_login_and_links_protected_evidence(client, settings, closure):
    assert client.get("/closures", follow_redirects=False).status_code == 303
    login(client, 2)
    settings.upload_dir.mkdir(exist_ok=True)
    for name in ("before.jpg", "after.jpg"):
        (settings.upload_dir / name).write_bytes(jpeg_bytes())
    page = client.get(
        "/closures",
        params={
            "q": "DRY flange",
            "area": "DIG",
            "category": "floor_liquid",
            "asset": "DIG-PU112",
            "control": "engineering",
        },
    )
    assert page.status_code == 200
    for evidence in (
        "Droplets on the pump base",
        "Placed absorbent pads",
        "Worn gasket at the outlet",
        "Repaired the flange seal",
        "Replaced worn flange gasket",
        "No drips during inspection",
        "Observed dry flange under load",
        "10 Aug 2025",
        "before.jpg",
        "after.jpg",
        f'href="/hazards/{closure.id}"',
    ):
        assert evidence in page.text
    for name in ("before.jpg", "after.jpg"):
        assert client.get(f"/photos/{name}").status_code == 200
    for key, value in (("area", "CAL"), ("asset", "HYD-PU210"), ("category", "open_panel"), ("control", "ppe")):
        page = client.get("/closures", params={"q": "dry flange", key: value})
        assert "No matching verified closures" in page.text


def test_only_current_verification_is_a_library_example(client, db, closure):
    login(client, 2)
    case_url = f'href="/hazards/{closure.id}"'
    params = {"q": "dry flange"}
    assert case_url in client.get("/closures", params=params).text
    services.reopen(db, closure, closure.reporter, "Dripping again")
    db.commit()
    assert case_url not in client.get("/closures", params=params).text
    services.close(
        db,
        closure,
        closure.area.owner,
        "Replaced cracked outlet",
        control_type="engineering",
        residual_consequence=2,
        residual_likelihood=1,
        cause_note="Cracked outlet",
        source_action="Replaced fitting",
        closure_evidence_note="Outlet intact",
    )
    db.commit()
    assert case_url not in client.get("/closures", params={"q": "replaced cracked outlet"}).text
    services.verify(db, closure, closure.reporter, "Observed the new outlet")
    db.commit()
    assert case_url not in client.get("/closures", params=params).text
    assert case_url in client.get("/closures", params={"q": "observed the new outlet"}).text


def test_legacy_closure_and_drafts_do_not_supply_examples(client, db, closure):
    legacy = Hazard(reporter=closure.reporter, area=closure.area, status=Status.CLOSED, closure_action="Legacy-only")
    draft = Hazard(reporter=closure.reporter, area=closure.area, status=Status.DRAFT, description="Unconfirmed-only")
    db.add_all([legacy, draft])
    db.commit()
    login(client, 2)
    for text in ("Legacy-only", "Unconfirmed-only"):
        assert "No matching verified closures" in client.get("/closures", params={"q": text}).text


def test_library_filters_verification_in_site_time_and_initial_risk(client, closure):
    login(client, 9)
    query = {"q": f"#{closure.id}", "start": "2025-08-10", "end": "2025-08-10", "level": closure.risk_level}
    assert f'href="/hazards/{closure.id}"' in client.get("/closures", params=query).text
    for change in (
        {"start": "", "end": "2025-08-09"},
        {"start": "2025-08-11", "end": ""},
        {"level": "Extreme"},
    ):
        assert "No matching verified closures" in client.get("/closures", params=query | change).text
    assert client.get("/closures", params={"start": "invalid"}).status_code == 422
    assert client.get("/closures", params={"start": "2025-08-11", "end": "2025-08-10"}).status_code == 422


def test_library_pagination_keeps_search_and_avoids_duplicate_examples(client):
    login(client, 4)
    first = client.get("/closures", params={"control": "engineering"}).text
    next_link = re.search(r'href="([^"]+)">Next</a>', first)
    assert next_link and "control=engineering" in next_link[1]
    second = client.get(urljoin("/closures", unescape(next_link[1]))).text
    pattern = r'<h2><a href="/hazards/(\d+)">'
    first_ids, second_ids = set(re.findall(pattern, first)), set(re.findall(pattern, second))
    assert first_ids and second_ids and not first_ids.intersection(second_ids)
