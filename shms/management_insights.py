"""Descriptive management views using the same selected cohort as the overview."""

from collections import Counter

from . import classification_reporting, equipment, observation_taxonomy, taxonomy

EVIDENCE_TITLES = {
    "pending_controls": "Cases with a temporary control awaiting first review at period end",
    "overdue_actions": "Cases with overdue assigned permanent actions at period end",
    "effectiveness": "Cases linked to investigations awaiting effectiveness review at period end",
    "prior_period_returns": "Period reports confirmed as returns of earlier-period occurrences",
    "confirmed_recurrence": "Reports linked to confirmed distinct recurring occurrences",
    "reopened": "Cases reopened during the period",
    "reported": "Reports received during the period",
    "active": "Outstanding at period end",
    "high": "Outstanding High or Extreme cases at period end",
    "extreme": "Outstanding Extreme cases at period end",
    "cohort_closed": "Reports received during the period and closed by period end",
    "reported_areas": "Reports in the most frequently reported areas",
    "carryover": "Outstanding cases carried into the period",
    "verified": "Cases with a verified closure during the period",
    "overdue": "Overdue actions at period end",
    "pending": "Awaiting verification at period end",
    "priority": "Outstanding High or Extreme cases in the leading areas",
    "types": "Most frequently reported hazard types",
    "repeats": "Most frequently repeated equipment and hazard types",
}


def _leaders(rows: list[dict], key: str) -> list[dict]:
    highest = max((row[key] for row in rows), default=0)
    return [row for row in rows if highest and row[key] == highest]


def build(overview: dict) -> dict:
    cohort = overview["cohort"]
    pairs = Counter(
        (r["hazard"].equipment_id, r["hazard"].category_code)
        for r in cohort
        if r["hazard"].equipment_id and r["hazard"].category_code
    )
    repeats = []
    assets = equipment.all_equipment()
    for (asset_id, code), n in sorted(pairs.items(), key=lambda item: (-item[1], item[0])):
        if n < 2:
            continue
        repeats.append(
            {
                "id": asset_id,
                "code": code,
                "label": f"{asset_id} · {taxonomy.name(code)}",
                "n": n,
                "equipment": assets[asset_id].label if asset_id in assets else asset_id,
            }
        )
    cats = overview["charts"]["categories"][:5]
    counts = Counter((r["hazard"].area.code, r["hazard"].category_code) for r in cohort)
    areas = sorted(overview["charts"]["areas"], key=lambda a: (-a["reports"], a["name"]))
    matrix = [
        {
            "code": a["code"],
            "name": a["name"],
            "total": a["reports"],
            "cells": [{"category": c["code"], "n": counts[a["code"], c["code"]]} for c in cats],
        }
        for a in areas
        if a["reports"]
    ][:8]
    groups = Counter(
        observation_taxonomy.GROUP_NAMES.get(
            classification_reporting.for_case(r["hazard"])["group"], "Historical category needs review"
        )
        for r in cohort
    )
    priority_areas = _leaders(overview["charts"]["areas"], "high")
    reported_areas = _leaders(areas, "reports")
    most_reported = {area["code"] for area in reported_areas}
    top_types = _leaders([c for c in overview["charts"]["categories"] if c["code"]], "n")
    top_repeats = _leaders(repeats, "n")
    area_codes = {a["code"] for a in priority_areas}
    type_codes = {c["code"] for c in top_types}
    repeat_pairs = {(r["id"], r["code"]) for r in top_repeats}
    active = overview["outstanding"]
    high = [r for r in active if r["level"] in ("High", "Extreme")]
    return {
        "priority_area": priority_areas[0] if priority_areas else None,
        "reported_areas": reported_areas,
        "priority_areas": priority_areas,
        "top_type": top_types[0] if top_types else None,
        "top_types": top_types,
        "repeat": repeats[0] if repeats else None,
        "top_repeats": top_repeats,
        "evidence": {
            **overview.get("workflow_rows", {}),
            "reopened": overview.get("reopened", []),
            "reported": cohort,
            "active": active,
            "high": high,
            "extreme": [r for r in high if r["level"] == "Extreme"],
            "cohort_closed": [r for r in cohort if r["state"] == "closed"],
            "reported_areas": [r for r in cohort if r["hazard"].area.code in most_reported],
            "carryover": [r for r in active if not r["new_in_period"]],
            "verified": overview["verified"],
            "overdue": [r for r in active if r["overdue"]],
            "pending": [r for r in active if r["state"] == "pending_verification"],
            "priority": [r for r in high if r["hazard"].area.code in area_codes],
            "types": [r for r in cohort if r["hazard"].category_code in type_codes],
            "repeats": [r for r in cohort if (r["hazard"].equipment_id, r["hazard"].category_code) in repeat_pairs],
        },
        "repeats": repeats[:8],
        "matrix": matrix,
        "columns": cats,
        "max_cell": max((c["n"] for a in matrix for c in a["cells"]), default=1) or 1,
        "groups": [{"label": k, "n": n} for k, n in groups.most_common()],
    }
