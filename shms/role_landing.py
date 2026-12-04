"""Current role queues and area-scoped map projections for the landing page."""

from . import flow, schematic_map, services
from .models import Area, User


def scoped_map_rows(overview: dict, scope: set[str] | None) -> list[dict]:
    rows = overview["map_rows"]
    if scope is None:
        return rows
    return [row for row in rows if row["hazard"].area.code in scope]


def high_outstanding(area: Area) -> int:
    return sum(h.status in services.ACTIVE and h.risk_level in services.HIGH_LEVELS for h in area.hazards)


def assigned_codes(user: User) -> set[str]:
    return {area.code for area in user.areas}


def map_payload(overview: dict, scope: set[str] | None) -> dict:
    data = schematic_map.payload({"map_rows": scoped_map_rows(overview, scope)})
    data["scope"] = sorted(scope) if scope is not None else None
    return data


def action_groups(home: dict) -> list[dict]:
    """Show a short, ordered preview, with separate queues for independent verification and escalation."""
    role = home["role"]
    if role == "reporter":
        groups = [("My recent reports", home["my_reports"], 5, "You have not submitted a report yet.")]
    elif role == "area_owner":
        groups = [("Assigned actions", home["my_work"], 5, "No corrective actions are assigned to you.")]
    elif role == "supervisor":
        groups = [
            ("Waiting for your verification", home["to_verify"], 3, "No closures await your verification."),
            ("Escalations", home["escalated"], 2, "No active escalations."),
        ]
    else:
        groups = [("Site priorities", home["priorities"], 5, "No outstanding cases.")]
    project = schematic_map.projector()
    result = []
    for label, hazards, limit, empty in groups:
        cases = []
        for hazard in hazards[:limit]:
            x, y = project(hazard)
            stage = "Confirm report" if hazard.status.value == "draft" else flow.chip(hazard, home["now"])["label"]
            cases.append({"hazard": hazard, "x": x, "y": y, "action": stage})
        result.append({"label": label, "cases": cases, "empty": empty})
    return result
