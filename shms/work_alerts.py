"""Claim each due control review, expiry and action deadline once across scheduled workers."""

from datetime import datetime

from sqlalchemy import exists, select, update
from sqlalchemy.orm import Session

from . import notify, services
from .models import Hazard, User
from .work_controls import _recipients
from .work_models import ControlDecision, PermanentAction, TemporaryControl


def run(db: Session, now: datetime, actor: User | None) -> list[tuple[int, str]]:
    changed = []
    for model, stamp, due, condition, label in (
        (
            TemporaryControl,
            TemporaryControl.review_alerted_at,
            TemporaryControl.review_at,
            (TemporaryControl.replaced_at.is_(None) & TemporaryControl.ended_by_verification_at.is_(None))
            & ~exists(select(ControlDecision.id).where(ControlDecision.control_id == TemporaryControl.id)),
            "Temporary control review overdue",
        ),
        (
            TemporaryControl,
            TemporaryControl.expiry_alerted_at,
            TemporaryControl.expires_at,
            (TemporaryControl.replaced_at.is_(None) & TemporaryControl.ended_by_verification_at.is_(None)),
            "Temporary control expired",
        ),
        (
            PermanentAction,
            PermanentAction.overdue_alerted_at,
            PermanentAction.due_at,
            PermanentAction.completed_at.is_(None),
            "Permanent action overdue",
        ),
    ):
        active = exists(select(Hazard.id).where(Hazard.id == model.hazard_id, Hazard.status.in_(services.ACTIVE)))
        pending = (stamp.is_(None), due <= now, condition, active)
        candidates = db.scalars(select(model).where(*pending)).all()
        for item in candidates:
            # Recheck the due condition inside the write, including case status and any review/completion.
            claim = db.execute(
                update(model)
                .where(model.id == item.id, *pending)
                .values({stamp: now})
                .execution_options(synchronize_session=False)
            )
            if claim.rowcount != 1:
                continue
            h = db.get(Hazard, item.hazard_id)
            others = [item.owner_id] if isinstance(item, PermanentAction) else [item.recorder_id]
            recipients = _recipients(db, h, others)
            subject = f"{label} · #{item.id} on hazard #{h.id}"
            notify.send_on_commit(db, recipients, h, subject, at=now)
            if actor is not None:
                services._event(
                    db,
                    h,
                    actor,
                    "work_escalated",
                    f"Automatic escalation · {subject}. Notified {', '.join(u.name for u in recipients)}.",
                    at=now,
                )
            changed.append((h.id, label))
            db.expire(item, [stamp.key])
    return changed
