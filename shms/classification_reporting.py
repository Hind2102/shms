"""Read the recorded taxonomy and project old codes without altering their evidence."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable

from sqlalchemy import and_, exists, func, or_, select

from . import observation_taxonomy as vocabulary
from . import taxonomy
from .models import Hazard


def case_label(case: Hazard) -> str:
    if case.classification is not None:
        return vocabulary.display_choice(case.classification.category, case.classification.subtype)
    return taxonomy.name(case.category_code)


def for_case(case: Hazard) -> dict:
    record = case.classification
    if record is not None:
        return {
            "original_code": case.category_code,
            "original_label": case_label(case),
            "source_taxonomy_version": record.taxonomy_version,
            "view_taxonomy_version": vocabulary.VERSION,
            "group": record.group_code,
            "category": record.category,
            "subtype": record.subtype,
            "tags": list(record.tags or []),
            "needs_review": False,
            "reason": "",
        }
    return {
        **vocabulary.project_legacy(case.category_code),
        "original_label": taxonomy.name(case.category_code),
        "source_taxonomy_version": None,
        "view_taxonomy_version": vocabulary.VERSION,
        "tags": [],
    }


def submission_id(case: Hazard) -> int:
    """Use the actual submit receipt when available. Legacy records only captured the shared event."""
    if case.classification is not None:
        return case.classification.submission_id
    return case.source_case_id or case.id


def counts(cases: Iterable[Hazard]) -> dict:
    """Count a shared submission once per scope and every distinct case once per assigned category."""
    submissions = set()
    tally = Counter()
    n = unmapped = 0
    for case in cases:
        view = for_case(case)
        n += 1
        submissions.add(submission_id(case))
        unmapped += int(view["needs_review"])
        categories = set(view["tags"])
        if view["category"]:
            categories.add(view["category"])
        tally.update(categories)
    return {
        "submissions": len(submissions),
        "cases": n,
        "assignments": sum(tally.values()),
        "unmapped_cases": unmapped,
        "categories": [
            {"category": code, "label": vocabulary.display_choice(code), "n": total}
            for code, total in sorted(tally.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
    }


def category_filter(value: str):
    """Use exact equality for old deep links. A v2 parent includes primary or secondary matches."""
    from .observation_models import CaseClassification

    parent = vocabulary.parent_filter(value)
    if not parent:
        return Hazard.category_code == value
    tags = func.json_each(CaseClassification.tags).table_valued("value")
    has_tag = exists(select(1).select_from(tags).where(tags.c.value == parent))
    classified = select(CaseClassification.hazard_id).where(CaseClassification.hazard_id == Hazard.id)
    explicit = exists(classified.where(or_(CaseClassification.category == parent, has_tag)))
    compatible = [key for key, (category, _) in vocabulary.storage_choices().items() if category == parent]
    return or_(explicit, and_(~exists(classified), Hazard.category_code.in_(compatible)))


def matches_category(case: Hazard, value: str) -> bool:
    parent = vocabulary.parent_filter(value)
    if parent:
        view = for_case(case)
        return view["category"] == parent or parent in view["tags"]
    return case.category_code == value
