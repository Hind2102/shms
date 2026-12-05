"""Additional versioned synthetic scenarios, only in the isolated walkthrough DB.

These are workflow demonstrations, never AI training/test data or measured safety
performance. The existing seed and its equipment associations are retained.
"""

import random
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import equipment, notify, services, taxonomy
from .models import Area, Hazard, Role, User, utcnow
from .roster import STAFF, ZONE_OWNER

SCENARIOS = {
    "floor_liquid": (
        "Liquid beside equipment; identity requires field confirmation",
        "Access restricted and spill response requested",
        "Check the source and repair containment; clean and inspect the walking surface",
        "engineering",
    ),
    "caustic_leak": (
        "Reported caustic leakage at a transfer connection",
        "Access controlled; authorised operations team notified",
        "Investigate the seal/connection and verify repair under the approved isolation procedure",
        "engineering",
    ),
    "walkway_obstruction": (
        "Hose or material obstructing the designated walkway",
        "Pedestrians redirected to an approved clear route",
        "Provide a fixed storage point or protected hose crossing; verify clear access",
        "engineering",
    ),
    "surface_corrosion": (
        "Deteriorated external support identified during a walkdown",
        "Access restricted pending competent inspection",
        "Inspect and repair the affected support; update the inspection schedule",
        "engineering",
    ),
    "dust_release": (
        "Visible dust escaping a transfer enclosure",
        "Affected access restricted and operations notified",
        "Repair the enclosure or extraction system; verify containment",
        "engineering",
    ),
    "no_gloves": (
        "Hand protection gap observed for a task requiring gloves",
        "Task paused and suitable gloves made available",
        "Review glove suitability, sizing and point-of-use availability with the team",
        "ppe",
    ),
    "no_eye_protection": (
        "Eye protection gap during a task with an identified splash exposure",
        "Task paused for suitable protection",
        "Review task design, splash control and availability of suitable eye protection",
        "engineering",
    ),
    "unsafe_access": (
        "Access through a restricted work boundary",
        "Work paused and access redirected",
        "Review the barrier layout and provide a practical authorised access route",
        "engineering",
    ),
    "unsafe_manual_handling": (
        "Manual handling task lacks a suitable lifting aid",
        "Task paused for assistance",
        "Provide a suitable handling aid and redesign the task with the workforce",
        "engineering",
    ),
}


def seed_review_history(db: Session, now: datetime | None = None, *, staff_examples_only: bool = False) -> None:
    now = now or utcnow()
    users = {u.username: u for u in db.scalars(select(User).where(User.username.in_(STAFF)))}
    areas = {a.code: a for a in db.scalars(select(Area))}
    # A walkthrough may contain custom accounts or a different operating structure. Only
    # the full, recognised synthetic setup may receive scenarios attributed to these people.
    if not all(
        (u := users.get(key))
        and (u.name, u.role, u.employee_id, u.principal_plant, u.email)
        == (profile.name, profile.role, profile.employee_id, profile.plant, f"{key}@shms.example")
        for key, profile in STAFF.items()
    ) or not all(code in areas and areas[code].owner_id == users[key].id for code, key in ZONE_OWNER.items()):
        return
    _seed_staff_examples(db, now, users, areas)
    if staff_examples_only or db.scalar(select(Hazard.id).where(Hazard.idem_key == "review-v2-000")):
        db.commit()
        return
    rng = random.Random(20261204)
    reporters = {u.principal_plant: u for u in users.values() if u.role == Role.REPORTER}
    supervisor = users["sara"]
    assets = sorted(equipment.all_equipment().values(), key=lambda a: a.id)
    with notify.no_mail():
        for i, asset in enumerate(assets * 3):
            area = areas[asset.area_code]
            reporter = reporters[STAFF[ZONE_OWNER[area.code]].plant]
            preferred = (
                ("caustic_leak", "floor_liquid", "walkway_obstruction")
                if area.code in {"DIG", "PRC", "HYD", "FLT", "CLR", "TNK"}
                else ("dust_release", "walkway_obstruction", "surface_corrosion")
            )
            choices = [
                *preferred,
                *preferred,
                "unsafe_access",
                "unsafe_manual_handling",
                "no_gloves",
                "no_eye_protection",
            ]
            code = rng.choice([c for c in choices if c in area.report_codes])
            title, immediate, correction, control = SCENARIOS[code]
            # Each asset has a historical and a recent scenario; the third spreads coverage across three years.
            age = rng.uniform(1, 28) if i < len(assets) else rng.uniform(45, 1094)
            t = now - timedelta(days=age)
            h = services.create_draft(
                db, reporter, area, None, None, at=t, idem_key=f"review-v2-{i:03d}", equipment_id=asset.id
            )
            c = min(4, taxonomy.get(code).default_consequence)
            services.confirm(
                db,
                h,
                reporter,
                services.Confirmation(
                    category_code=code,
                    consequence=c,
                    likelihood=rng.choice([1, 2, 2, 3, 4]),
                    description=f"Synthetic scenario · {asset.id}: {title}.",
                    assessment_note="Illustrative exposure and controls; not a measured site assessment.",
                    immediate_action=immediate,
                ),
                at=t,
            )
            h.risk_basis = "synthetic_assessed"
            if age > 28 or i % 4 != 0:
                plan_at = t + timedelta(hours=3)
                services.plan_action(
                    db, h, area.owner, correction, owner_id=area.owner_id, due=t + timedelta(days=7), at=plan_at
                )
                if age > 28 or i % 4 >= 2:
                    closed = min(now - timedelta(hours=3), t + timedelta(days=rng.uniform(0.4, 12)))
                    services.close(
                        db,
                        h,
                        area.owner,
                        correction,
                        at=closed,
                        control_type=control,
                        residual_consequence=c,
                        residual_likelihood=1,
                        cause_note="Synthetic scenario: review task, equipment and organisational contributors.",
                        source_action=correction,
                        closure_evidence_note="Synthetic inspection evidence for workflow demonstration.",
                    )
                    verified = closed + timedelta(hours=2)
                    if age > 28 or i % 4 == 3:
                        services.verify(db, h, supervisor, "Synthetic independent effectiveness check", at=verified)
    db.commit()


# All records below are synthetic. A stable per-reporter key allows an existing
# walkthrough to acquire current examples without rewriting older authors or decisions.
_STAFF_CASES = (
    (
        "ahmed",
        "HYD-PU210",
        "floor_liquid",
        3,
        3,
        "Liquid extends from the pump base onto the inspection route.",
        "The walking surface is wet where operators check the pump.",
        "Inspect the pump seal, repair the source and check the floor after restart.",
    ),
    (
        "ravi",
        "BXH-CV101",
        "floor_opening",
        4,
        4,
        "A section of raised walkway grating is missing beside the feed conveyor.",
        "A person entering from the discharge platform could fall through the opening.",
        "Reinstate the load-rated grating and inspect the adjacent fixings before reopening.",
    ),
    (
        "fatima",
        "CLR-PU142",
        "walkway_obstruction",
        2,
        3,
        "A wash hose crosses the marked route to the underflow pump.",
        "Operators use this narrow route during each round and could trip over the hose.",
        "Install a hose reel away from the route and verify clear access.",
    ),
    (
        "nadia",
        "CAL-KL160",
        "hot_surface",
        3,
        3,
        "Insulation is missing from the calciner inspection access.",
        "The exposed surface is within reach during routine access.",
        "Replace the damaged insulation and verify the external surface temperature.",
    ),
    (
        "bilal",
        "WKS-WS301",
        "walkway_obstruction",
        2,
        2,
        "A pallet of spare parts extends into the marked workshop walkway.",
        "A worker carrying tools may step into the vehicle lane to pass the pallet.",
        "Relocate the pallet and mark a dedicated storage bay.",
    ),
    (
        "hessa",
        "LAB-LB310",
        "no_eye_protection",
        3,
        2,
        "A splash-exposed sample transfer started without eye protection.",
        "Open sample transfer can expose the operator's eyes to a splash.",
        "Restock suitable splash goggles at the transfer bench and check availability each shift.",
    ),
)


def _seed_staff_examples(db: Session, now: datetime, users: dict[str, User], areas: dict[str, Area]) -> None:
    assets = equipment.all_equipment()
    with notify.no_mail():
        for index, (username, asset_id, code, c, likelihood, note, basis, work) in enumerate(_STAFF_CASES):
            reporter = users[username]
            key = f"staff-walkthrough-v1-{username}"
            if services.find_by_idem_key(db, reporter, key):
                continue
            asset = assets[asset_id]
            area = areas[asset.area_code]
            at = now - timedelta(hours=index + 1)
            hazard = services.create_draft(db, reporter, area, None, None, at=at, idem_key=key, equipment_id=asset_id)
            response = services.Confirmation(
                category_code=code,
                consequence=c,
                likelihood=likelihood,
                description=f"Synthetic walkthrough · {note}",
                assessment_note=basis,
                no_safe_action_reason="The permanent work requires the area team's equipment and authorisation.",
                follow_up_action=work,
            )
            if username == "ahmed":
                response.no_safe_action_reason = ""
                response.immediate_action = "Marked the wet section and redirected foot traffic around the pump."
                response.implemented_by = reporter.name
                response.implemented_at = at.replace(tzinfo=UTC)
                response.temporary_consequence, response.temporary_likelihood = 3, 1
                response.review_at = (at + timedelta(hours=4)).replace(tzinfo=UTC)
            services.confirm(db, hazard, reporter, response, at=at, field_submission=True)
            hazard.risk_basis = "synthetic_assessed"
