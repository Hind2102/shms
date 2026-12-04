"""The role and management maps share the illustrated equipment and pin coordinates."""

from types import SimpleNamespace

from shms import operations_map, role_landing, schematic_map, site_layout


def test_all_home_assets_use_the_site_illustration_and_original_record_locations():
    illustrated = {asset["id"]: asset for asset in operations_map.assets()}
    payload = role_landing.map_payload({"map_rows": []}, None)
    assert len(payload["assets"]) == len(illustrated)
    for marker in payload["assets"]:
        reference = illustrated[marker["id"]]
        for key in ("display_x", "display_y", "x", "y"):
            assert marker[key] == reference[key]

    for code, area in site_layout.REPORTING.items():
        zone = payload["zones"][code]
        assert zone["x"] <= area.x and zone["x"] + zone["w"] >= area.x + area.w
        assert zone["y"] <= area.y and zone["y"] + zone["h"] >= area.y + area.h


def test_case_locations_keep_custom_pin_in_illustrated_image_space():
    asset = next(row for row in operations_map.assets() if row["id"] == "HYD-PU210")
    case = SimpleNamespace(equipment_id=asset["id"], x=asset["x"], y=asset["y"], area=SimpleNamespace(code="HYD"))
    assert schematic_map.position(case) == (asset["display_x"], asset["display_y"])
    case.x += 11
    assert schematic_map.position(case) == (case.x, case.y)
