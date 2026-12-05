"""Authoritative human choices must coexist with historical category codes."""

from collections import Counter

import pytest

from shms import taxonomy


def test_observation_catalogue_is_partitioned_and_documented():
    from shms import observation_taxonomy as t

    choices = t.catalog()
    assert Counter(item["group"] for item in choices) == {"act": 9, "condition": 13}
    assert len({item["id"] for item in choices}) == 22
    assert {item["name"] for item in choices if item["group"] == "act"} >= {
        "Required PPE not worn correctly",
        "Entering a restricted or exposed area",
        "Other observed act",
    }
    for item in choices:
        assert item["definition"] and item["include"] and item["exclude"]
        for option in item["subtypes"] or [None]:
            subtype = option["id"] if option else None
            code = t.storage_code(item["group"], item["id"], subtype)
            assert code in taxonomy.categories() and len(code) <= 40
            assert t.project_legacy(code)["category"] == item["id"]
            assert t.project_legacy(code)["subtype"] == subtype


@pytest.mark.parametrize(
    "args",
    [
        ("condition", "ppe", "gloves"),
        ("act", "ppe", None),
        ("act", "ppe", "fall_arrest"),
        ("condition", "electrical", "gloves"),
        ("lsr", "isolation", None),
        ("act", "unknown", None),
    ],
)
def test_invalid_choices_rejected(args):
    from shms import observation_taxonomy as t

    with pytest.raises(ValueError):
        t.validate_choice(*args)


@pytest.mark.parametrize(
    ("code", "group", "category", "subtype"),
    [
        ("no_hard_hat", "act", "ppe", "hard_hat"),
        ("no_gloves", "act", "ppe", "gloves"),
        ("no_eye_protection", "act", "ppe", "eye_face"),
        ("floor_liquid", "condition", "liquid_leak", "unidentified_liquid"),
        ("caustic_leak", "condition", "liquid_leak", "reported_caustic"),
        ("steam_leak", "condition", "pressure_lifting", "steam_leak"),
        ("floor_opening", "condition", "walking_surface", "floor_opening"),
        ("excessive_noise", "condition", "exposure", "noise"),
        ("hot_surface", "condition", "exposure", "heat"),
        ("electrical_hazard", "condition", "electrical", None),
    ],
)
def test_mapped_legacy_values_keep_original_code(code, group, category, subtype):
    from shms import observation_taxonomy as t

    mapping = t.project_legacy(code)
    assert mapping["original_code"] == code and not mapping["needs_review"]
    assert (mapping["group"], mapping["category"], mapping["subtype"]) == (group, category, subtype)
    assert t.storage_code(group, category, subtype) == code


@pytest.mark.parametrize(
    "code", ["unsafe_equipment_use", "work_at_height", "confined_space", "open_panel", "unknown_1998"]
)
def test_ambiguous_and_retired_records_do_not_gain_new_facts(code):
    from shms import observation_taxonomy as t

    value = t.project_legacy(code)
    assert value["original_code"] == code and value["needs_review"]
    assert value["category"] is None and value["reason"]
    assert set(taxonomy.ai_codes()) == {"no_gloves", "no_hard_hat", "no_eye_protection"}


def test_reporting_vocabulary_does_not_expand_photo_output_contract():
    import json

    from shms import services
    from shms.models import Hazard

    evidence = json.dumps([{"code": "no_gloves"}, {"code": "v2_isolation"}])
    observed = Hazard(ai_suggestions=evidence)
    assert services.stored_suggestions(observed) == [{"code": "no_gloves"}]
    assert observed.ai_suggestions == evidence
