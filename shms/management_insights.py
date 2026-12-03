"""Descriptive management views using the same selected cohort as the overview."""

from collections import Counter

from . import equipment, taxonomy


def build(overview):
    cohort = overview["cohort"]
    pairs = Counter((r["hazard"].equipment_id, r["hazard"].category_code) for r in cohort if r["hazard"].equipment_id)
    repeats = []
    assets = equipment.all_equipment()
    for (asset_id, code), n in pairs.most_common():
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
    groups = Counter(taxonomy.get(r["hazard"].category_code).group for r in cohort)
    return {
        "priority_area": next((a for a in overview["charts"]["areas"] if a["high"]), None),
        "top_type": cats[0] if cats else None,
        "repeat": repeats[0] if repeats else None,
        "repeats": repeats[:8],
        "matrix": matrix,
        "columns": cats,
        "max_cell": max((c["n"] for a in matrix for c in a["cells"]), default=1) or 1,
        "groups": [{"label": k, "n": n} for k, n in groups.most_common()],
    }
