"""Build a synthetic Pump 210 investigation in memory or in a new, isolated SQLite file.

Run: python scripts/demo_pump_recurrence.py [--database /tmp/pump-demo.db]
With a file, set SHMS_DATABASE_URL to the printed URL before starting the application.
All inspection findings, people, work orders and times in this demonstration are synthetic.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from shms import db as dbmod
from shms import notify, recurrence, seed, services, work_controls
from shms.models import Area, Hazard, User
from shms.recurrence_models import Investigation
from shms.work_models import PermanentAction, TemporaryControl

PUMP = "HYD-PU210"
DAY = timedelta(days=1)
HOUR = timedelta(hours=1)


def scenario(db: Session, start: datetime) -> dict:
    area = db.scalar(select(Area).where(Area.code == "HYD"))
    reporter = db.scalar(select(User).where(User.username == "ahmed"))
    supervisor = db.scalar(select(User).where(User.username == "sara"))
    owner = area.owner

    def observation(day: int, text: str) -> Hazard:
        at = start + day * DAY
        h = services.create_draft(
            db,
            reporter,
            area,
            None,
            None,
            at=at,
            equipment_id=PUMP,
            photo_exception_reason="Synthetic exercise: no field photograph.",
            photo_follow_up="Compare the synthetic shift inspection and maintenance records.",
        )
        h = services.confirm(
            db,
            h,
            reporter,
            services.Confirmation(
                category_code="floor_liquid",
                consequence=4,
                likelihood=2,
                description=f"Synthetic exercise · {text}",
                assessment_note="Illustrative splash and slip exposure on a shared route, with access restricted.",
                immediate_action="The area team restricted access and arranged spill response.",
                implemented_by="Synthetic area team",
                implemented_at=at.replace(tzinfo=UTC),
                temporary_consequence=4,
                temporary_likelihood=1,
                review_at=(at + 2 * HOUR).replace(tzinfo=UTC),
                expires_at=(at + DAY).replace(tzinfo=UTC),
                follow_up_action="Inspect the source and document a permanent correction under site authorization.",
                action_owner_id=owner.id,
                action_due_at=(at + 3 * DAY).replace(tzinfo=UTC),
            ),
            at=at,
            field_submission=True,
        )
        control = db.scalar(select(TemporaryControl).where(TemporaryControl.hazard_id == h.id))
        work_controls.decide_control(
            db,
            h,
            supervisor,
            control.id,
            "accepted_with_conditions",
            "Inspection found the access restriction in place.",
            "Keep the restriction under shift review.",
            at=at + HOUR,
        )
        return h

    def close_and_verify(h: Hazard, at: datetime, finding: str, action: str, evidence: str) -> None:
        permanent = db.scalar(select(PermanentAction).where(PermanentAction.hazard_id == h.id))
        work_controls.complete_action(db, h, owner, permanent.id, evidence, at=at)
        services.close(
            db,
            h,
            owner,
            action,
            at=at + HOUR,
            control_type="engineering",
            residual_consequence=4,
            residual_likelihood=1,
            cause_note=finding,
            source_action=action,
            closure_evidence_note=evidence,
            residual_assessment_note="Synthetic inspection found containment restored and the access route dry.",
        )
        services.verify(
            db,
            h,
            supervisor,
            f"Synthetic independent walkdown confirmed the recorded work and a dry floor. {evidence}",
            at=at + 2 * HOUR,
        )

    first = observation(0, "Shift A recorded spilled liquid beside Pump 210. The source was unknown.")
    second = observation(5, "After the floor was cleared, Shift B recorded a fresh puddle at Pump 210.")
    recurrence.review_link(
        db,
        second,
        first,
        supervisor,
        "repeat",
        "Separate shift inspections and a documented dry interval.",
        at=start + 5 * DAY + 2 * HOUR,
    )
    close_and_verify(
        first,
        start + 6 * DAY,
        "Source still under monitoring after an initial maintenance inspection.",
        "The site-authorized team restored the previously identified containment defect.",
        "Synthetic work order P210-1 and a completed containment check.",
    )
    close_and_verify(
        second,
        start + 6 * DAY + 3 * HOUR,
        "The two inspections were traced to the same initial defect.",
        "Site-authorized maintenance and area owner checked the repaired connection.",
        "Synthetic work order P210-1, second inspection and dry-route check.",
    )
    third = observation(12, "Spilled liquid returned near Pump 210. A flange leak is suspected pending inspection.")
    recurrence.review_link(
        db,
        third,
        second,
        owner,
        "repeat",
        "Fresh liquid after a verified closure and a dry shift handover.",
        at=start + 12 * DAY + 2 * HOUR,
    )
    inv = db.scalar(select(Investigation).where(Investigation.hazard_id == third.id))
    facts = {"suspected_cause": "A flange leak is suspected from the location of the fresh liquid."}
    recurrence.update_investigation(
        db,
        inv,
        owner,
        revision=inv.revision,
        status="open",
        owner_id=owner.id,
        due_at=inv.due_at,
        findings=facts,
        at=start + 12 * DAY + 3 * HOUR,
    )
    evidence = "Synthetic inspection P210-2 identified leakage at the flange; work order P210-3 records a site-authorized repair."
    action = (
        "The authorized maintenance team repaired the flange under the site's approved work and isolation procedures."
    )
    facts.update(
        established_cause="The synthetic inspection established a leak at the inspected flange.",
        evidence=evidence,
        corrective_action=action,
        preventive_action="Add the connection to the scheduled inspection round.",
        effectiveness_plan="Compare the next two independent shift walkdowns for fresh liquid.",
    )
    close_and_verify(third, start + 14 * DAY, facts["established_cause"], action, evidence)
    recurrence.update_investigation(
        db,
        inv,
        supervisor,
        revision=inv.revision,
        status="monitoring",
        owner_id=owner.id,
        due_at=inv.due_at,
        findings=facts,
        at=start + 14 * DAY + 3 * HOUR,
    )
    facts["effectiveness"] = (
        "Two subsequent synthetic shift inspections recorded a dry floor and no visible leakage at the repaired connection."
    )
    recurrence.update_investigation(
        db,
        inv,
        supervisor,
        revision=inv.revision,
        status="closed",
        owner_id=owner.id,
        due_at=inv.due_at,
        findings=facts,
        at=start + 16 * DAY,
    )
    return {
        "provenance": "Synthetic academic walkthrough",
        "equipment": PUMP,
        "cases": [first.id, second.id, third.id],
        "investigation": inv.id,
        "open_at": f"/investigations/{inv.id}",
        "trigger_reasons": inv.trigger_snapshot["reasons"],
        "status": inv.status,
        "effectiveness": facts["effectiveness"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database", type=Path, help="A new SQLite file for inspecting the synthetic example in the app."
    )
    parser.add_argument(
        "--start-day",
        type=datetime.fromisoformat,
        default=datetime(2026, 11, 1, 8),
        help="UTC start of the synthetic history (ISO date or date-time).",
    )
    args = parser.parse_args()
    url = "sqlite://"
    if args.database:
        path = args.database.resolve()
        try:
            with path.open("xb"):
                pass
        except FileExistsError:
            parser.error("Use a new filename. The supplied file already exists.")
        url = f"sqlite:///{path}"
    dbmod.init_engine(url)
    dbmod.create_all()
    start = args.start_day.astimezone(UTC).replace(tzinfo=None) if args.start_day.tzinfo else args.start_day
    with dbmod.new_session() as db, notify.no_mail():
        seed.seed(db, n_history=0, now=start)
        result = scenario(db, start)
        db.commit()
    if args.database:
        result["SHMS_DATABASE_URL"] = url
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
