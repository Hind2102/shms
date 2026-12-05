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


@pytest.mark.parametrize("user_id", (1, 4, 8, 9))
def test_history_is_shared_and_read_only_for_every_role(client, db, closure, user_id, monkeypatch):
    assert client.get("/history", follow_redirects=False).status_code == 303
    private = Hazard(
        reporter_id=2,
        area=closure.area,
        status=Status.DRAFT,
        description="Confidential draft",
    )
    db.add(private)
    db.commit()
    login(client, user_id)
    for menu in ("Main", "Main (phone)"):
        shell = client.get("/process").text.split(f'<nav aria-label="{menu}"')[1].split("</nav>")[0]
        assert 'href="/history"' in shell and ">Hazard history</span>" in shell
    # Visiting a shared history view must not invoke the opportunistic escalation writer.
    monkeypatch.setattr(
        "shms.web.pages._escalate_on_page_load",
        lambda db: pytest.fail("Escalated on history read"),
    )
    listing = client.get("/history", params={"q": "dry flange", "status": "verified"}).text
    content = listing.split('<main id="main"', 1)[1].split("</main>")[0]
    assert 'method="post"' not in content and "Export" not in content and "audit.zip" not in content
    assert "Replaced worn flange gasket" in content
    assert f'href="/hazards/{closure.id}#case-history"' in content
    assert 'href="/closures"' in content
    assert "0 matching cases" in client.get("/history", params={"q": "Confidential draft"}).text


def test_history_counts_follow_filters_and_current_closure_cycle(client, db, closure):
    login(client, 4)
    now = datetime.now() - timedelta(days=10)
    cases = []
    for state in (
        Status.OPEN,
        Status.PLANNED,
        Status.PENDING_VERIFICATION,
        Status.CLOSED,
    ):
        h = Hazard(
            reporter=closure.reporter,
            area=closure.area,
            status=state,
            description="Flange history sample",
            category_code="floor_liquid",
            due_at=now,
            closure_action="Repair recorded" if state in (Status.PENDING_VERIFICATION, Status.CLOSED) else None,
        )
        cases.append(h)
        db.add(h)
    closure.description = "Flange history sample"
    db.commit()
    params = {"q": "history sample", "area": closure.area.code}
    expected = {
        "": cases + [closure],
        "unclosed": cases[:3],
        "open": cases[:1],
        "planned": cases[1:2],
        "pending_verification": cases[2:3],
        "overdue": cases[:2],
        "verified": [closure],
        "other_closed": cases[3:],
    }
    page = client.get("/history", params=params).text
    for status, rows in expected.items():
        filtered = client.get("/history", params=params | {"status": status}).text
        assert {int(i) for i in re.findall(r'data-history-case="(\d+)"', filtered)} == {h.id for h in rows}
        chip = re.search(
            r'href="([^"]*area=DIG'
            + (f"&amp;status={status}" if status else "")
            + r')" class="status-chip[^<]*<span>(\d+)</span>',
            page,
        )
        assert chip and int(chip[2]) == len(rows)
        assert "q=history+sample" in chip[1]

    legacy = client.get(f"/hazards/{cases[3].id}").text
    assert "Closed · independent verification unrecorded" in legacy
    assert "Verified closed" not in legacy and "closed and verified" not in legacy

    services.reopen(db, closure, closure.reporter, "Oil returned after the last repair")
    db.commit()
    params = {"q": "replaced worn flange gasket"}
    # The previous repair remains in the audit trail after its mutable closure fields have been cleared.
    assert f'data-history-case="{closure.id}"' in client.get("/history", params=params | {"status": "open"}).text
    assert (
        f'data-history-case="{closure.id}"' not in client.get("/history", params=params | {"status": "verified"}).text
    )
    detail = client.get(f"/hazards/{closure.id}").text
    assert 'id="case-history"' in detail and "Oil returned after the last repair" in detail


def test_history_pagination_keeps_status(client):
    login(client, 1)
    first = client.get("/history", params={"status": "verified"}).text
    link = re.search(r'rel="next" href="([^"]+)"', first)
    assert link and "status=verified" in link[1]
    second = client.get(urljoin("/history", unescape(link[1]))).text
    first_ids, second_ids = [set(re.findall(r'data-history-case="(\d+)"', page)) for page in (first, second)]
    assert len(first_ids) == 20 and second_ids and first_ids.isdisjoint(second_ids)
