"""Period measures, honest historical snapshots and the approved interactive map."""

import io
import json
import math
import re
from datetime import date, datetime, timedelta
from itertools import combinations
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image
from sqlalchemy import select

from shms import equipment
from shms import operations as ops
from shms import operations_map as plan
from shms.models import Area, Hazard, HazardEvent, Status, User
from tests.conftest import OPEN_RESPONSE, login
from tests.test_api import create, h

NOW = datetime(2026, 12, 3, 12)


def case(db, created, *, code="DIG", score=6, level="Moderate", asset="DIG-PU112", transitions=()):
    area = db.scalar(select(Area).where(Area.code == code))
    item = equipment.all_equipment().get(asset)
    value = Hazard(
        area=area,
        reporter_id=1,
        created_at=created,
        confirmed_at=created,
        status=Status.OPEN,
        category_code="floor_liquid",
        consequence=3,
        likelihood=2,
        risk_score=score,
        risk_level=level,
        equipment_id=asset,
        x=item.x if item else None,
        y=item.y if item else None,
        due_at=created + timedelta(days=7),
        assignee_id=area.owner_id,
    )
    db.add(value)
    db.flush()
    previous = "draft"
    for kind, at, target in [("confirmed", created, "open"), *transitions]:
        value.events.append(HazardEvent(actor_id=1, kind=kind, at=at, from_status=previous, to_status=target))
        previous = target
        value.status = Status(target)
        if kind == "verified":
            value.verified_at = at
    if value.status in (Status.PENDING_VERIFICATION, Status.CLOSED):
        value.closure_action = "Recorded correction"
    db.commit()
    return value


def selection(start="2026-12-01", end="2026-12-03", **kwargs):
    return ops.Selection.parse({"period": "custom", "start": start, "end": end, **kwargs}, NOW)


def test_site_local_periods_and_boundaries(settings):
    before_midnight = datetime(2026, 11, 30, 19, 59)
    after_midnight = datetime(2026, 11, 30, 20)
    assert ops.Selection.parse({}, before_midnight).start == date(2026, 11, 1)
    current = ops.Selection.parse({}, after_midnight)
    assert current.start == date(2026, 12, 1)
    assert current.lower == after_midnight
    assert current.includes(after_midnight) and not current.includes(before_midnight)
    assert not current.includes(current.upper)
    assert ops.Selection.parse({"period": "quarter"}, NOW).start == date(2026, 10, 1)
    assert ops.Selection.parse({"period": "halfyear"}, NOW).start == date(2026, 7, 1)
    assert ops.Selection.parse({"period": "3years"}, NOW).start == date(2023, 12, 3)
    assert ops.shift_month(date(2024, 2, 29), -36) == date(2021, 2, 28)


def test_invalid_and_long_ranges_are_bounded_and_explained(settings):
    value = selection("2027-01-05", "2020-01-01", group="day", area="bad", category="bad")
    assert value.start == date(2023, 12, 3) and value.end == date(2026, 12, 3)
    assert value.group == "month" and value.area == value.category == ""
    assert len(value.messages) == 4
    assert ops.Selection.parse({"period": "nope", "group": "nope"}, NOW).period == "month"


def test_default_carryover_and_reported_cohort_are_different(empty_db):
    old = case(empty_db, datetime(2026, 11, 1), score=20, level="High")
    new = case(empty_db, datetime(2026, 12, 2))
    snap = ops.compute(empty_db, selection(), NOW)
    assert snap["kpis"]["reported"] == 1 and snap["kpis"]["active"] == 2
    assert snap["carried_forward"] == 1 and snap["kpis"]["overdue"] == 1
    assert {r["hazard"].id for r in snap["map_rows"]} == {old.id, new.id}
    cohort = ops.compute(empty_db, selection(map_mode="reported"), NOW)
    assert [r["hazard"].id for r in cohort["map_rows"]] == [new.id]
    assert cohort["kpis"] == snap["kpis"]  # map mode does not silently redefine dashboard denominators
    assert sum(r["reported"] for r in snap["charts"]["trend"]) == 1
    assert sum(r["n"] for r in snap["charts"]["pipeline"]) == 1
    assert next(r for r in snap["charts"]["areas"] if r["code"] == "CAL")["map_level"] is None


def test_past_snapshot_does_not_use_later_closure_or_reopened_deadline(empty_db):
    hazard = case(
        empty_db,
        datetime(2026, 10, 1),
        transitions=[
            ("planned", datetime(2026, 10, 2), "planned"),
            ("closed", datetime(2026, 11, 2), "pending_verification"),
            ("verified", datetime(2026, 11, 3), "closed"),
            ("reopened", datetime(2026, 12, 2), "open"),
        ],
    )
    hazard.due_at = datetime(2026, 12, 5)  # current reopened target is not the October target
    empty_db.commit()
    october = ops.compute(empty_db, selection("2026-10-01", "2026-10-31"), NOW)
    assert october["rows"][0]["state"] == "planned"
    assert october["rows"][0]["historical_due_unknown"]
    assert october["kpis"]["verified"] == october["kpis"]["overdue"] == 0
    november = ops.compute(empty_db, selection("2026-11-01", "2026-11-30"), NOW)
    assert november["kpis"]["active"] == 0 and november["kpis"]["verified"] == 1
    assert november["kpis"]["on_time_n"] == november["kpis"]["paired_n"] == 0
    assert november["charts"]["controls"][0]["label"].startswith("Not recorded")
    december = ops.compute(empty_db, selection(), NOW)
    assert december["kpis"]["active"] == december["kpis"]["reopened"] == 1


def test_verified_closure_and_plan_metrics_have_explicit_cohorts(empty_db):
    value = case(
        empty_db,
        datetime(2026, 11, 30, 22),
        transitions=[
            ("planned", datetime(2026, 12, 1, 22), "planned"),
            ("closed", datetime(2026, 12, 2, 10), "pending_verification"),
            ("verified", datetime(2026, 12, 2, 22), "closed"),
        ],
    )
    value.control_type = "engineering"
    value.residual_score = 2
    pending = case(
        empty_db,
        datetime(2026, 12, 1),
        asset="DIG-TK006",
        transitions=[("closed", datetime(2026, 12, 2), "pending_verification")],
    )
    empty_db.commit()
    snap = ops.compute(empty_db, selection(group="day", map_mode="reported"), NOW)
    k = snap["kpis"]
    assert (k["reported"], k["verified"], k["pending"], k["cohort_closed_share"]) == (2, 1, 1, 50)
    assert (k["median_close_days"], k["median_close_n"]) == (2, 1)
    assert (k["median_plan_days"], k["median_plan_n"]) == (1, 1)
    assert k["on_time_share"] == 100 and k["on_time_n"] == 1
    assert (k["median_initial"], k["median_residual"], k["paired_n"]) == (6, 2, 1)
    assert [r["verified"] for r in snap["charts"]["trend"]] == [0, 0, 1]  # 22:00 UTC is next local day
    assert pending.id in [r["hazard"].id for r in snap["outstanding"]]


def test_filters_empty_history_and_missing_audit_are_not_invented(empty_db):
    value = case(empty_db, datetime(2026, 10, 3))
    value.events.clear()
    empty_db.commit()
    past = ops.compute(empty_db, selection("2026-10-01", "2026-10-31"), NOW)
    assert past["missing_history"] == 1 and not past["rows"]
    current = ops.compute(empty_db, selection(), NOW)
    assert current["kpis"]["active"] == 1
    assert not ops.compute(empty_db, selection(area="CAL"), NOW)["rows"]
    assert not ops.compute(empty_db, selection(category="no_gloves"), NOW)["rows"]
    early = ops.compute(empty_db, selection("2024-01-01", "2024-06-30", group="month"), NOW)
    assert early["kpis"]["reported"] == 0 and len(early["charts"]["trend"]) == 6
    assert all(r["reported"] == r["verified"] == 0 for r in early["charts"]["trend"])
    assert early["coverage_start"] == datetime(2026, 10, 3)
    assert early["kpis"]["median_close_days"] is None


def test_all_approved_targets_are_registered_distinct_and_original_ids_preserved():
    assets = plan.assets()
    assert len(assets) == 130 and {a["id"] for a in assets} == set(equipment.all_equipment())
    assert sum(a["approximate"] for a in assets) == 7
    for first, second in combinations(assets, 2):
        assert first["radius"] + second["radius"] < math.hypot(
            first["display_x"] - second["display_x"], first["display_y"] - second["display_y"]
        )
    assert all(m["asset_id"] in equipment.all_equipment() for m in plan.catalogue()["label_masks"])
    old = equipment.all_equipment(equipment.REGISTER)
    assert len(old) == 36
    for a in assets:
        if a["id"] in old:
            assert (a["x"], a["y"]) == (old[a["id"]].x, old[a["id"]].y)


def test_only_default_equipment_pins_are_projected():
    asset = next(a for a in plan.assets() if (a["x"], a["y"]) != (a["display_x"], a["display_y"]))
    value = SimpleNamespace(equipment_id=asset["id"], x=asset["x"], y=asset["y"])
    assert plan.position(value) == (asset["display_x"], asset["display_y"])
    value.x += 1
    assert plan.position(value) == (value.x, value.y)
    value.x = value.y = None
    assert plan.position(value) == (None, None)


def test_heat_has_no_colour_without_locations_and_accumulates_at_repeated_assets(empty_db):
    empty = ops.compute(empty_db, selection(), NOW)
    assert np.max(plan.density(empty)) == 0
    assert not np.asarray(Image.open(io.BytesIO(plan.png(empty))))[:, :, 3].any()
    first = case(empty_db, datetime(2026, 12, 1))
    first.x = first.y = None
    empty_db.commit()
    unlocated = ops.compute(empty_db, selection(), NOW)
    assert plan.payload(unlocated)["unlocated"] == 1
    assert np.max(plan.density(unlocated)) == 0
    asset = equipment.all_equipment()[first.equipment_id]
    first.x, first.y = asset.x, asset.y
    empty_db.commit()
    one = ops.compute(empty_db, selection(), NOW)
    maximum = np.max(plan.density(one))
    case(empty_db, datetime(2026, 12, 2))
    two = ops.compute(empty_db, selection(), NOW)
    assert np.max(plan.density(two)) == pytest.approx(2 * maximum)
    assert Image.open(io.BytesIO(plan.png(two))).size == (836, 471)


@pytest.mark.parametrize("user_id", [1, 4, 8, 9])
def test_map_first_home_role_workspace_and_reporting_available_to_all(client, user_id):
    login(client, user_id)
    response = client.get("/?period=3years&group=quarter&area=DIG")
    assert response.status_code == 200
    html = response.text
    assert html.index('id="ops-plan"') < html.index('id="management"') < html.index('id="my-work"')
    # User requested native equipment objects instead of the approved raster background.
    assert html.count("data-map-asset=") == 130 and 'class="asset-body"' in html
    assert plan.IMAGE_URL not in html
    payload = json.loads(re.search(r'<script type="application/json" id="ops-data">(.*?)</script>', html, re.S)[1])
    assert {c["area"] for c in payload["map"]["cases"]} <= {"DIG"}
    assert len(payload["charts"]["trend"]) >= 12
    assert client.get("/work").status_code == 200
    assert client.get("/report?asset=DIG-TK006").status_code == 200
    report = create(client, uid=user_id)
    assert report.status_code == 201
    confirmed = client.post(
        f"/api/hazards/{report.json()['id']}/confirm",
        headers=h(user_id),
        json={**OPEN_RESPONSE, "category_code": "floor_liquid", "consequence": 3, "likelihood": 2},
    )
    assert confirmed.status_code == 200 and confirmed.json()["assignee_id"] == 4


def test_new_overview_endpoints_require_login_and_share_filters(client):
    for path in ("/", "/work", "/overview/heat.png", "/overview.csv"):
        assert client.get(path, follow_redirects=False).status_code in (303, 401)
    login(client, 9)
    query = "period=3years&group=quarter&area=DIG&category=floor_liquid"
    png = client.get("/overview/heat.png?" + query)
    assert png.status_code == 200 and png.headers["cache-control"] == "no-store"
    assert Image.open(io.BytesIO(png.content)).size == (836, 471)
    csv = client.get("/overview.csv?" + query)
    assert csv.status_code == 200 and "outstanding_at_period_end" in csv.text
    html = client.get("/?" + query).text
    assert "period=3years" in html and "category=floor_liquid" in html


def test_manager_cannot_complete_another_persons_case(client, db):
    manager = db.get(User, 9)
    assert manager.role.value == "manager"
    value = create(client, uid=1).json()
    client.post(
        f"/api/hazards/{value['id']}/confirm",
        headers=h(1),
        json={**OPEN_RESPONSE, "category_code": "floor_liquid", "consequence": 3, "likelihood": 2},
    )
    denied = client.post(
        f"/api/hazards/{value['id']}/close",
        headers=h(9),
        json={
            "action": "Attempted closure",
            "control_type": "engineering",
            "residual_consequence": 1,
            "residual_likelihood": 1,
            "closure_evidence_note": "Inspected",
        },
    )
    assert denied.status_code in (403, 422)
