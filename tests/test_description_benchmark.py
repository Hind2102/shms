import importlib


def test_attempts_remain_in_denominators_and_tags_are_not_extra_occurrences():
    assert importlib.util.find_spec("evaluation.description_benchmark"), "frozen evaluation missing"
    from evaluation.description_benchmark import score

    cases = [
        {"id": "1", "status": "suggestions", "observations": [{"category": "x", "subtype": None, "tags": ["y"]}]},
        {"id": "2", "status": "suggestions", "observations": [{"category": "x", "subtype": None, "tags": []}]},
        {"id": "3", "status": "no_hazard", "observations": []},
        {"id": "4", "status": "needs_clarification", "observations": []},
    ]
    predictions = [
        {"id": "1", "status": "suggestions", "observations": [{"category": "x", "subtype": None, "tags": []}]},
        {"id": "2", "status": "unavailable", "observations": []},
        {"id": "3", "status": "no_hazard", "observations": []},
        {"id": "4", "status": "no_hazard", "observations": []},
    ]
    result = score(cases, predictions, ["x", "y", "z"])
    assert result["per_category"]["x"] == {"tp": 1, "fp": 0, "fn": 1, "support": 2, "precision": 1, "recall": 0.5}
    assert result["per_category"]["y"]["fn"] == 1
    assert result["per_category"]["z"]["recall"] is None
    assert result["fully_correct"] == 1
    assert result["reference_occurrences"] == 2
    assert result["predicted_occurrences"] == 1
    assert result["unclear"]["reference"] == 1
    assert result["unavailable"] == 1


def test_separate_frozen_holdouts_cover_every_category_without_shared_descriptions():
    from evaluation.description_benchmark import cases
    from shms.observation_taxonomy import by_id

    first, second = cases("v1"), cases("v2")
    assert len(first) == 38 and len(second) == 34
    assert not {r["description"] for r in first}.intersection(r["description"] for r in second)
    for fixture in (first, second):
        assert {obs["category"] for r in fixture for obs in r["observations"]} == set(by_id())
