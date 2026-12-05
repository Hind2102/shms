"""A richer interactive map must preserve the evaluation and original demo history."""

import math
from dataclasses import replace
from html.parser import HTMLParser
from itertools import combinations

from sqlalchemy import select

from shms import equipment, heatmap, operations_map, site_layout
from shms.models import Area, Hazard
from tests.conftest import OPEN_RESPONSE, jpeg_bytes, login
from tests.test_api import REPORTER, h


def test_original_assets_keep_identity_geometry_and_metadata_with_unique_area_labels():
    baseline = equipment.all_equipment(equipment.REGISTER)
    full = equipment.all_equipment()
    assert len(baseline) == 36 and len(full) == 130
    for key, original in baseline.items():
        assert replace(full[key], map_name=None) == original
    labels = [(asset.area_code, asset.label) for asset in full.values()]
    assert len(set(labels)) == len(labels)
    assert full["DIG-TK110"].label == "Tank 1" and full["DIG-TK003"].label == "Tank 3"
    assert full["HYD-PU210"].label == "Pump 210"
    for asset in full.values():
        assert site_layout.REPORTING[asset.area_code].contains(asset.x, asset.y)
        assert asset.latitude is None and asset.longitude is None


def test_new_map_assets_have_no_synthetic_history_or_extra_heat(db):
    baseline = equipment.all_equipment(equipment.REGISTER)
    reports = list(db.scalars(select(Hazard).order_by(Hazard.id)))
    assert len(reports) == 254
    for report in reports:
        choices = [a for a in baseline.values() if a.area_code == report.area.code]
        original = choices[(report.id - 1) % len(choices)]
        assert (report.equipment_id, report.x, report.y) == (original.id, original.x, original.y)
    before = heatmap.compute(db, heatmap.Filters())
    rows = equipment.overview(db, before.hazards)
    additions = [row for row in rows if row["id"] not in baseline]
    assert len(additions) == 94
    assert all(row["count"] == row["active"] == 0 and row["score"] is None for row in additions)
    after = heatmap.compute(db, heatmap.Filters())
    assert [h.id for h in after.hazards] == [h.id for h in before.hazards]
    assert before.total_weight == after.total_weight


def test_new_tank_accepts_a_real_report_without_reassigning_existing_reports(client, db):
    login(client, REPORTER)
    asset = equipment.all_equipment()["DIG-TK003"]
    original = [(r.id, r.equipment_id, r.x, r.y, r.risk_score) for r in db.scalars(select(Hazard).order_by(Hazard.id))]
    count = len(heatmap.compute(db, heatmap.Filters()).hazards)
    area = db.scalar(select(Area).where(Area.code == asset.area_code))
    form = client.get("/report?asset=DIG-TK003")
    assert 'value="DIG-TK003" data-area="DIG" data-x="268" data-y="489" selected' in form.text
    response = client.post(
        "/report",
        data={"time_unknown": True, "area_id": area.id, "equipment_id": asset.id},
        files={"photo": ("spill.jpg", jpeg_bytes(), "image/jpeg")},
        follow_redirects=False,
    )
    assert response.status_code == 303
    report_id = int(response.headers["location"].split("/")[2])
    result = client.post(
        f"/api/hazards/{report_id}/confirm",
        headers=h(REPORTER),
        json={**OPEN_RESPONSE, "category_code": "floor_liquid", "consequence": 3, "likelihood": 2},
    )
    assert result.status_code == 200
    assert result.json()["equipment_id"] == asset.id and result.json()["risk_score"] == 6
    db.expire_all()
    report = db.get(Hazard, report_id)
    assert (report.x, report.y) == (asset.x, asset.y)
    assert len(equipment.case_history(db, asset.id)) == 1
    assert len(heatmap.compute(db, heatmap.Filters()).hazards) == count + 1
    assert [
        (r.id, r.equipment_id, r.x, r.y, r.risk_score)
        for r in db.scalars(select(Hazard).where(Hazard.id < report_id).order_by(Hazard.id))
    ] == original


class MapElements(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = {}
        self.markers = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if "id" in attributes:
            self.ids[attributes["id"]] = attributes
        if attributes.get("class") == "equipment-link":
            self.markers.append(attributes)


def test_detailed_image_is_default_and_tanks_have_natural_number_order(client, db):
    login(client, REPORTER)
    page = client.get("/site?unit=DIG").text
    parsed = MapElements()
    parsed.feed(page)
    assert parsed.ids["illustration-base"]["href"] == operations_map.IMAGE_URL
    assert "display:none" not in parsed.ids["illustration-base"].get("style", "")
    assert parsed.ids["equipment-base"]["style"] == "display:none"
    assert parsed.ids["plan"]["data-max-zoom-px"] == "2"
    assert len(parsed.markers) == 130
    assert {"asset-kind", "toggle-labels"} <= parsed.ids.keys()
    tanks = [row["label"] for row in equipment.overview(db) if row["area_code"] == "DIG" and row["kind"] == "tank"]
    assert [label for label in tanks if label.startswith("Tank ")] == ["Tank 1", "Tank 2", "Tank 3", "Tank 4", "Tank 5"]
    assert len(tanks) == 31  # approved illustration adds the adjacent vessel banks
    assert 'data-asset="DIG-TK003"' in page and 'href="/report?asset=DIG-TK003"' in page


def test_dense_equipment_groups_have_distinct_click_targets(db):
    rows = equipment.overview(db)
    assert all(row["hit_radius"] > 0 for row in rows)
    for first, second in combinations(rows, 2):
        distance = math.hypot(first["x"] - second["x"], first["y"] - second["y"])
        assert first["hit_radius"] + second["hit_radius"] < distance
