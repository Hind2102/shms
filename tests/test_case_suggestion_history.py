"""The suggestion offered at intake and the final area's suggestion serve different purposes."""

import re

import pytest
from sqlalchemy import select

from shms import report_context, services
from shms.detection.base import DetectorResult
from shms.models import Area, Hazard, User
from tests.conftest import OPEN_RESPONSE, login
from tests.test_api import REPORTER, create, h
from tests.test_workflow import ai


def visible(html):
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


def test_correction_keeps_initial_offer_and_current_area_visible(client, db):
    login(client, REPORTER)
    initial = create(client, name="site_no_hard_hat.jpg", area="DIG").json()
    lab = db.scalar(select(Area).where(Area.code == "LAB"))
    path = f"/hazards/{initial['id']}"
    response = client.post(
        path + "/confirm",
        data=dict(**OPEN_RESPONSE, area_id=lab.id, category_code="floor_liquid", consequence=2, likelihood=1),
        follow_redirects=False,
    )
    assert response.status_code == 303
    case = client.get("/api" + path, headers=h(REPORTER)).json()
    assert case["ai_top_code"] is None and case["ai_accepted"] is False
    text = visible(client.get(path).text)
    assert "Original top PPE suggestion Head protection gap" in text
    assert "Eligible suggestion for current area None" in text
    assert "found none of the checked items" not in text


def test_monitoring_uses_initial_offers_for_numerator_denominator_and_corrections(empty_db):
    reporter = empty_db.get(User, 1)
    origin, destination = [empty_db.scalar(select(Area).where(Area.code == code)) for code in ("DIG", "CAL")]
    origin.ai_checks = "no_hard_hat"
    destination.ai_checks = ""
    empty_db.commit()
    for n, (source, final_area, chosen) in enumerate(
        (
            (origin, origin, "no_hard_hat"),
            (origin, destination, "floor_liquid"),
            (destination, origin, "no_hard_hat"),
        )
    ):
        case = services.create_draft(empty_db, reporter, source, None, ai("no_hard_hat"), intake_fingerprint=str(n))
        report_context.update_draft(empty_db, case, reporter, area_id=final_area.id)
        services.confirm(empty_db, case, reporter, services.Confirmation(chosen, 2, likelihood=1))
    values = services.ai_monitoring(empty_db)
    assert values["acceptance"] == 0.5 and values["without_suggestion"] == 1
    assert {(row["ai"], row["reporter"], row["n"]) for row in values["corrections"]} == {
        ("no_hard_hat", "floor_liquid", 1),
        ("no PPE suggestion", "no_hard_hat", 1),
    }
    assert values["weeks"][-1]["n"] == 2


@pytest.mark.parametrize("outcome", ["empty", "disabled", "failed", "legacy"])
def test_case_detail_distinguishes_known_absence_failure_and_unknown(client, db, monkeypatch, outcome):
    login(client, REPORTER)
    if outcome == "legacy":
        case = db.scalars(select(Hazard).where(Hazard.ai_model.is_not(None), Hazard.ai_top_code.is_not(None))).first()
        assert case.initial_suggestion is None
        text = visible(client.get(f"/hazards/{case.id}").text)
        assert "Original top PPE suggestion Unknown" in text
        return
    if outcome == "disabled":
        lab = db.scalar(select(Area).where(Area.code == "LAB"))
        lab.ai_checks = ""
        db.commit()
    if outcome == "failed":
        monkeypatch.setattr("shms.web.pages.run_detector", lambda _: DetectorResult("mock", [], 0, error="failed"))
    draft = create(client, name="site_clean.jpg", area="LAB" if outcome == "disabled" else "DIG").json()
    path = f"/hazards/{draft['id']}"
    response = client.post(
        "/api" + path + "/confirm",
        headers=h(REPORTER),
        json=dict(**OPEN_RESPONSE, category_code="floor_liquid", consequence=2, likelihood=1),
    )
    assert response.status_code == 200 and response.json()["ai_accepted"] is None
    text = visible(client.get(path).text)
    assert "Original top PPE suggestion None" in text
    if outcome == "failed":
        assert "could not analyse" in text and "found none of the checked items" not in text
    elif outcome == "disabled":
        assert (
            "No PPE suggestion was eligible in the intake area" in text
            and "found none of the checked items" not in text
        )
    else:
        assert "simulated output" in text
