"""Descriptive management views using the same selected cohort as the overview."""

from collections import Counter
from datetime import timedelta

from . import classification_reporting, equipment, observation_taxonomy, taxonomy
from .reporting import received_at, site_date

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
    "area_repeats": "Leading repeated hazard types in the same reporting area",
    "highest_risk": "Period reports with the highest recorded initial risk score",
    "trend_early": "Period reports in the earlier comparison interval",
    "trend_late": "Period reports in the later comparison interval",
}


def _leaders(rows: list[dict], key: str) -> list[dict]:
    highest = max((row[key] for row in rows), default=0)
    return [row for row in rows if highest and row[key] == highest]


def compare_types(overview: dict, rank: str) -> list[dict]:
    """One row per recorded hazard type, keeping unscored cases in the frequency count."""
    peaks = {}
    for row in overview["cohort"]:
        hazard = row["hazard"]
        if hazard.risk_score is not None:
            peaks[hazard.category_code] = max(peaks.get(hazard.category_code, 0), hazard.risk_score)
    types = [{**entry, "peak": peaks.get(entry["code"])} for entry in overview["charts"]["categories"]]
    if rank == "risk":
        types.sort(key=lambda entry: -(entry["peak"] or 0))
    return types


def _reporting_change(overview: dict) -> dict:
    """Compare equally long blocks of completed local days inside the visible reporting history."""
    selected = overview["selection"]
    end = min(selected.end, site_date(overview["now"]) - timedelta(days=1))
    start = selected.start
    first_record = overview["site_coverage_start"]
    if first_record and site_date(first_record) >= start:
        start = site_date(first_record) + timedelta(days=1)
    days = (end - start).days + 1
    change = {"intervals": [], "direction": "Insufficient completed days"}
    if not overview["cohort"]:
        change["direction"] = "No reports in this period"
    elif days >= 2:
        length = days // 2
        for key, lower in (("trend_early", start), ("trend_late", end - timedelta(days=length - 1))):
            upper = lower + timedelta(days=length - 1)
            rows = [r for r in overview["cohort"] if lower <= site_date(received_at(r["hazard"])) <= upper]
            change["intervals"].append({"key": key, "start": lower, "end": upper, "n": len(rows), "rows": rows})
        early, late = [interval["n"] for interval in change["intervals"]]
        if late > early:
            change["direction"] = "More reports"
        elif late < early:
            change["direction"] = "Fewer reports"
        else:
            change["direction"] = "Same report count" if early else "No reports in either interval"
        change["days"] = length
        change["omitted_middle"] = bool(days % 2)
    return change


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
    area_repeats = _leaders(
        [
            {"area": area, "code": code, "label": f"{area} · {taxonomy.name(code)}", "n": n}
            for (area, code), n in sorted(counts.items(), key=lambda item: (item[0][0], item[0][1] or ""))
            if code and n >= 2
        ],
        "n",
    )
    area_pairs = {(r["area"], r["code"]) for r in area_repeats}
    scored = [r for r in cohort if r["hazard"].risk_score is not None]
    peak = _leaders(scored, "score")
    change = _reporting_change(overview)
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
        "navigation": overview["selection"].period_navigation(overview["now"]),
        "change": change,
        "peak_labels": sorted({classification_reporting.case_label(r["hazard"]) for r in peak}),
        "peak_levels": sorted({r["level"] or "Band unrecorded" for r in peak}),
        "area_repeats": area_repeats,
        "unknown_equipment": sum(not r["hazard"].equipment_id for r in cohort),
        "priority_area": priority_areas[0] if priority_areas else None,
        "reported_areas": reported_areas,
        "priority_areas": priority_areas,
        "top_type": top_types[0] if top_types else None,
        "top_types": top_types,
        "repeat": repeats[0] if repeats else None,
        "top_repeats": top_repeats,
        "evidence": {
            **overview.get("workflow_rows", {}),
            "trend_early": [],
            "trend_late": [],
            **{interval["key"]: interval["rows"] for interval in change["intervals"]},
            "highest_risk": peak,
            "area_repeats": [r for r in cohort if (r["hazard"].area.code, r["hazard"].category_code) in area_pairs],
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
