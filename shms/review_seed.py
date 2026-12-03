"""Additional versioned synthetic scenarios, only in the isolated walkthrough DB.

These are workflow demonstrations, never AI training/test data or measured safety
performance. The existing seed and its equipment associations are retained.
"""

import random
from datetime import timedelta

from sqlalchemy import select

from . import equipment, notify, services, taxonomy
from .models import Area, Hazard, User, utcnow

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


def seed_review_history(db, now=None):
    if db.scalar(select(Hazard.id).where(Hazard.idem_key == "review-v2-000")):
        return
    now = now or utcnow()
    rng = random.Random(20261204)
    areas = {a.code: a for a in db.scalars(select(Area))}
    reporter = db.scalar(select(User).where(User.username == "ahmed"))
    supervisor = db.scalar(select(User).where(User.username == "sara"))
    assets = sorted(equipment.all_equipment().values(), key=lambda a: a.id)
    with notify.no_mail():
        for i, asset in enumerate(assets * 3):
            area = areas[asset.area_code]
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
