"""Current role queues and area-scoped map projections for the landing page."""

from . import area_profiles, schematic_map, services, site_layout
from .models import Area, Role, Status, User


def scoped_map_rows(overview: dict, scope: set[str] | None) -> list[dict]:
    rows = overview["map_rows"]
    if scope is None:
        return rows
    return [row for row in rows if row["hazard"].area.code in scope]


def high_outstanding(area: Area) -> int:
    return sum(h.status in services.ACTIVE and h.risk_level in services.HIGH_LEVELS for h in area.hazards)


def assigned_codes(user: User, areas: list[Area]) -> set[str]:
    """Resolve the current roster, including auxiliary units under the same plant."""
    areas = [area for area in areas if area.code in site_layout.REPORTING]
    if user.role == Role.AREA_OWNER:
        return {area.code for area in areas if area.owner_id == user.id}
    plant = (user.principal_plant or "").strip().casefold()
    if user.role != Role.REPORTER or not plant:
        return set()
    matching = {
        area.code for area in areas if area.owner and (area.owner.principal_plant or "").strip().casefold() == plant
    }
    return matching or {area.code for area in areas if plant in (area.code.casefold(), area.name.casefold())}


def area_briefing(overview: dict, home: dict, scope: set[str] | None, plant: str | None) -> list[dict]:
    """Keep today's case list and configured entry requirements separate from the period layer."""
    areas = [area for area in overview["areas"] if scope and area.code in scope]
    if plant:
        # Show the plant's namesake process before its auxiliary facilities.
        name = plant.split("&", 1)[0].strip().casefold()
        areas.sort(key=lambda area: not area.name.casefold().startswith(name))
    return [
        {
            "area": area,
            "open": [h for h in home["outstanding"] if h.area_id == area.id],
            "ppe": area_profiles.entry_ppe(area.code, area.ppe_list),
        }
        for area in areas
    ]


def map_payload(overview: dict, scope: set[str] | None) -> dict:
    data = schematic_map.payload({"map_rows": scoped_map_rows(overview, scope)})
    data["scope"] = sorted(scope) if scope is not None else None
    return data


def current_preview(home: dict) -> list[dict]:
    """Map locations for the highest-risk current cases, independent of historical map filters."""
    rows = []
    for hazard in home["outstanding"][:5]:
        x, y = schematic_map.position(hazard)
        rows.append({"hazard": hazard, "x": x, "y": y})
    return rows


def queue_dashboard(home: dict, controls: dict, user: User, verifiable: set[int]) -> list[dict]:
    """Link each queue total to its exact population, preserving permissions and priority order."""
    all_current = home["outstanding"]
    response = controls["groups"]
    active = [h for h in all_current if h.status in services.AWAITING_ACTION]
    if user.role != Role.SUPERVISOR:
        active = home["assigned_work"]
    review = [h for h in all_current if h.id in verifiable]
    groups = [
        ("verification", "Closures to verify" if user.role == Role.AREA_OWNER else "Awaiting verification", review),
        ("active", "All hazards awaiting action" if user.role == Role.SUPERVISOR else "My assigned work", active),
        (
            "overdue",
            "Past case deadline",
            [h for h in active if h.status in services.AWAITING_ACTION and h.due_at and h.due_at < home["now"]],
        ),
    ]
    if user.role == Role.SUPERVISOR:
        groups.extend(
            [
                ("escalated", "Escalated hazards", [h for h in all_current if h.escalation_level]),
                (
                    "high",
                    "Active High and Extreme hazards",
                    [h for h in all_current if h.risk_level in services.HIGH_LEVELS],
                ),
                (
                    "awaiting",
                    "All pending closures",
                    [h for h in all_current if h.status == Status.PENDING_VERIFICATION],
                ),
            ]
        )
    elif user.role == Role.AREA_OWNER:
        groups.append(
            (
                "awaiting",
                "Waiting for work or another verifier",
                home["waiting_verification"],
            )
        )
    if user.role in (Role.AREA_OWNER, Role.SUPERVISOR) or controls["rows"]:
        for key, title in (
            ("urgent", "New High and Extreme hazards"),
            ("waiting", "Temporary controls awaiting review"),
            ("attention", "Temporary controls needing follow-up"),
            ("investigation", "Open recurrence investigations"),
        ):
            groups.append((key, title, [row["h"] for row in response[key]]))
        groups.append(
            (
                "actions",
                "Open permanent actions",
                [row["h"] for row in response["actions"] if any(not action.completed_at for action in row["actions"])],
            )
        )
    return [{"key": key, "title": title, "cases": cases} for key, title, cases in groups]
