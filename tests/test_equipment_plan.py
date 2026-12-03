"""Primary equipment selection and known area guidance remain distinct from live cases."""

import json
import xml.etree.ElementTree as ET
from html import unescape

from scripts.generate_equipment_plan import CONFIG, OUTPUT, render
from shms import area_profiles, equipment, heatmap, operations_map, services, site_layout
from shms.models import Role, Status
from tests.conftest import CLOSE, login
from tests.test_api import REPORTER
from tests.test_workflow import area, users


def test_generated_equipment_plan_matches_every_registered_location_and_is_reproducible():
    assets = json.loads((CONFIG / "equipment.json").read_text())["assets"]
    assets += json.loads((CONFIG / "equipment_additions.json").read_text())["assets"]
    config = json.loads((CONFIG / "site_zones.json").read_text())
    actual = OUTPUT.read_text()
    assert render(config, assets) == actual
    svg = ET.fromstring(actual)
    groups = [node for node in svg.iter() if "data-equipment-id" in node.attrib]
    assert len(groups) == len(assets)
    assert {g.attrib["data-equipment-id"] for g in groups} == set(equipment.all_equipment())
    ns = {"svg": "http://www.w3.org/2000/svg"}
    for group in groups:
        asset = equipment.all_equipment()[group.attrib["data-equipment-id"]]
        symbol = group.find("svg:g", ns)
        assert symbol.attrib["transform"] == f"translate({asset.x} {asset.y})"
        assert asset.id in group.find("svg:title", ns).text
    assert site_layout.EQUIPMENT_MAP_URL.endswith(OUTPUT.name)


def test_every_area_has_conditional_controls_without_normalizing_reportable_defects():
    config = json.loads((CONFIG / "known_area_hazards.json").read_text())
    assert set(config["areas"]) == set(site_layout.REPORTING)
    for code in site_layout.REPORTING:
        entries = area_profiles.known_hazards(code)
        assert entries and all(e["applies_when"] and e["controls"] for e in entries)
        assert all("leak" not in e["name"].lower() and "spill" not in e["name"].lower() for e in entries)
    hyd = area_profiles.known_hazards("HYD")
    assert any(e["code"] == "noise" and len(e["controls"]) >= 3 for e in hyd)
    assert any(e["code"] == "weather" and "outdoor" in e["applies_when"] for e in hyd)
    hyd[0]["controls"].clear()
    assert area_profiles.known_hazards("HYD")[0]["controls"]  # callers cannot edit the shared cache
    assert area_profiles.known_hazards("unknown") == []


def test_area_guidance_never_counts_as_a_spill_or_changes_its_lifecycle(empty_db):
    db = empty_db
    profiles = {code: area_profiles.known_hazards(code) for code in site_layout.REPORTING}
    initial = heatmap.compute(db, heatmap.Filters())
    assert not initial.hazards and initial.total_weight == 0
    assert heatmap.density(initial).max() == 0
    roles = users(db)
    reporter = roles[Role.REPORTER][0]
    draft = services.create_draft(db, reporter, area(db), "pump.jpg", None, equipment_id="DIG-PU112")
    hazard = services.confirm(db, draft, reporter, services.Confirmation("floor_liquid", 3, likelihood=2))
    db.commit()
    heat = heatmap.compute(db, heatmap.Filters())
    assert len(heat.hazards) == 1 and heat.zones["DIG"].count == 1
    assert (hazard.x, hazard.y) == (equipment.all_equipment()["DIG-PU112"].x, equipment.all_equipment()["DIG-PU112"].y)
    assert hazard.risk_score == 6 and hazard.likelihood == 2
    services.close(db, hazard, hazard.area.owner, "Source repaired and liquid removed", **CLOSE)
    services.verify(db, hazard, roles[Role.SUPERVISOR][0], "Checked repair and dry walkway")
    db.commit()
    assert hazard.status == Status.CLOSED
    final = heatmap.compute(db, heatmap.Filters())
    assert not final.hazards and final.total_weight == 0
    assert {code: area_profiles.known_hazards(code) for code in site_layout.REPORTING} == profiles
    assert len(equipment.case_history(db, "DIG-PU112")) == 1  # closure does not erase history


def test_map_renders_both_views_area_controls_and_preselected_equipment_reports(client):
    login(client, REPORTER)
    page = unescape(client.get("/site?unit=HYD").text)
    for text in (
        'id="equipment-base" href="/static/site_map/equipment_plan.svg"',
        'id="illustration-base" href="/static/site_map/approved_refinery.png"',
        'id="toggle-known"',
        'data-focus-area="HYD"',
        'data-guidance-card="HYD"',
        "Equipment noise",
        "Report new hazard here",
        'href="/report?asset=HYD-PU210"',
    ):
        assert text in page
    response = client.get(site_layout.EQUIPMENT_MAP_URL)
    assert response.status_code == 200 and "image/svg+xml" in response.headers["content-type"]
    report = client.get("/report?asset=HYD-PU210").text
    assert f'href="{operations_map.IMAGE_URL}"' in report  # restored detailed drawing is also used while reporting
    assert 'value="HYD-PU210" data-area="HYD" data-x="508" data-y="767" selected' in report
    assert 'href="/static/site_map/approved_refinery.png"' in report
