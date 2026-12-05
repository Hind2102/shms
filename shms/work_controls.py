"""Temporary-control decisions and evidence for separately assigned permanent actions."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from . import notify, risk, services
from .models import Hazard, Role, Status, User, utcnow
from .work_models import ControlDecision, PermanentAction, TemporaryControl

DECISIONS = {
    "accepted": "Accepted",
    "accepted_with_conditions": "Accepted with conditions",
    "rejected": "Rejected",
    "needs_information": "Needs more information",
}


def _text(value: str, subject: str, maximum: int = 4000) -> str:
    value = value.strip()
    if not value or len(value) > maximum:
        raise services.WorkflowError(f"Enter {subject} (1–{maximum} characters).")
    return value


def utc(value: datetime) -> datetime:
    return value.astimezone(UTC).replace(tzinfo=None) if value.tzinfo else value


def _claim(db: Session, h: Hazard, actor: User, at_confirmation: bool) -> None:
    services._require_state(h, services.AWAITING_ACTION, "add work to")
    if at_confirmation:
        if h.reporter_id != actor.id and actor.role != Role.SUPERVISOR:
            raise services.PermissionDenied("Only the person confirming this report may submit its initial controls.")
        return  # The confirmation owns the case revision and transaction.
    if not services.can_act_on(actor, h):
        raise services.PermissionDenied("Only the area owner, assigned case owner or supervisor may add work.")
    services._claim_transition(db, h)
    h.workflow_revision += 1


def _recipients(db: Session, h: Hazard, extra_ids: Iterable[int] = ()) -> list[User]:
    return list(
        db.scalars(select(User).where(or_(User.role == Role.SUPERVISOR, User.id.in_({h.area.owner_id, *extra_ids}))))
    )


def record_control(
    db: Session,
    h: Hazard,
    actor: User,
    *,
    hazard_addressed: str,
    measure: str,
    implemented_by: str,
    implemented_at: datetime,
    residual_consequence: int,
    residual_likelihood: int,
    review_at: datetime,
    expires_at: datetime,
    supersedes_id: int | None = None,
    at: datetime | None = None,
    at_confirmation: bool = False,
) -> TemporaryControl:
    now = utc(at or utcnow())
    hazard_addressed = _text(hazard_addressed, "the hazard addressed by this control")
    measure = _text(measure, "the temporary measure actually implemented")
    implemented_by = _text(implemented_by, "the name of the person who implemented the measure", 150)
    if residual_consequence not in risk.LEVELS or residual_likelihood not in risk.LEVELS:
        raise services.WorkflowError("Assess the temporary residual consequence and likelihood from 1 to 5.")
    if not all(isinstance(t, datetime) for t in (implemented_at, review_at, expires_at)):
        raise services.WorkflowError("Enter the implementation time, review deadline and expiry.")
    implemented_at, review_at, expires_at = map(utc, (implemented_at, review_at, expires_at))
    if implemented_at > now or not now < review_at <= expires_at:
        raise services.WorkflowError(
            "Implementation must already have occurred. Review must be in the future and at or before expiry."
        )
    _claim(db, h, actor, at_confirmation)
    if supersedes_id is not None:
        previous = _control(db, h, supersedes_id)
        previous.replaced_at = now
    c = TemporaryControl(
        hazard_id=h.id,
        hazard_addressed=hazard_addressed,
        measure=measure,
        implemented_by=implemented_by,
        implemented_at=implemented_at,
        recorder_id=actor.id,
        recorded_at=now,
        residual_consequence=residual_consequence,
        residual_likelihood=residual_likelihood,
        review_at=review_at,
        expires_at=expires_at,
        supersedes_id=supersedes_id,
    )
    db.add(c)
    db.flush()
    services._event(
        db,
        h,
        actor,
        "control_recorded",
        f"Temporary control #{c.id} for {hazard_addressed}: {measure}. Applied by {implemented_by} at {implemented_at:%Y-%m-%d %H:%M} UTC. Residual C{residual_consequence} × L{residual_likelihood}. Review by {review_at:%Y-%m-%d %H:%M} UTC. Expires {expires_at:%Y-%m-%d %H:%M} UTC."
        + (f" Replaces control #{supersedes_id}." if supersedes_id else ""),
        at=now,
    )
    notify.send_on_commit(
        db, _recipients(db, h), h, f"Temporary control #{c.id} awaits supervisor review for hazard #{h.id}", at=now
    )
    return c


def _control(db: Session, h: Hazard, control_id: int) -> TemporaryControl:
    c = db.get(TemporaryControl, control_id, populate_existing=True)
    if c is None or c.hazard_id != h.id:
        raise services.WorkflowError("Unknown temporary control for this case.")
    if c.ended_by_verification_at:
        raise services.WorkflowConflict(
            "The earlier verified closure ended this temporary control. Record a new control."
        )
    if c.replaced_at:
        raise services.WorkflowConflict("This control was replaced. Reload the case.")
    return c


def decide_control(
    db: Session,
    h: Hazard,
    actor: User,
    control_id: int,
    decision: str,
    reason: str,
    conditions: str = "",
    *,
    at: datetime | None = None,
) -> ControlDecision:
    if actor.role != Role.SUPERVISOR:
        raise services.PermissionDenied("A safety supervisor must decide the temporary control.")
    services._require_state(h, services.ACTIVE, "review controls for")
    if decision not in DECISIONS:
        raise services.WorkflowError("Choose a temporary-control decision.")
    reason = _text(reason, "the reason for your decision")
    conditions = _text(conditions, "the conditions of acceptance") if decision == "accepted_with_conditions" else ""
    now = utc(at or utcnow())
    services._claim_transition(db, h)
    c = _control(db, h, control_id)
    if now < c.recorded_at or (c.decisions and now < c.decisions[-1].reviewed_at):
        raise services.WorkflowError("Decision time precedes the current control record.")
    if c.expires_at <= now and decision.startswith("accepted"):
        raise services.WorkflowError("This control has expired. Record a replacement control before accepting it.")
    d = ControlDecision(
        control=c,
        revision=len(c.decisions) + 1,
        reviewer_id=actor.id,
        reviewed_at=now,
        decision=decision,
        reason=reason,
        conditions=conditions,
    )
    db.add(d)
    h.workflow_revision += 1
    services._event(
        db,
        h,
        actor,
        "control_reviewed",
        f"Temporary control #{c.id}: {DECISIONS[decision]}. {reason}"
        + (f" Conditions: {conditions}" if conditions else ""),
        at=now,
    )
    notify.send_on_commit(
        db,
        _recipients(db, h, [c.recorder_id]),
        h,
        f"Temporary control #{c.id} for hazard #{h.id}: {DECISIONS[decision]}",
        at=now,
    )
    db.flush()
    return d


def add_action(
    db: Session,
    h: Hazard,
    actor: User,
    description: str,
    owner_id: int,
    due_at: datetime,
    *,
    at: datetime | None = None,
    at_confirmation: bool = False,
) -> PermanentAction:
    now = utc(at or utcnow())
    description = _text(description, "the permanent corrective action")
    owner = db.get(User, owner_id) if owner_id else None
    if owner is None or not isinstance(due_at, datetime) or utc(due_at) <= now:
        raise services.WorkflowError("Choose an accountable action owner and a future deadline.")
    _claim(db, h, actor, at_confirmation)
    item = PermanentAction(
        hazard_id=h.id,
        description=description,
        creator_id=actor.id,
        created_at=now,
        owner_id=owner.id,
        due_at=utc(due_at),
    )
    db.add(item)
    db.flush()
    services._event(
        db,
        h,
        actor,
        "action_assigned",
        f"Permanent action #{item.id}: {description}. Owner {owner.name}. Due {item.due_at:%Y-%m-%d %H:%M} UTC.",
        at=now,
    )
    # Keep the accountable area owner informed even when a supervisor delegates a task.
    recipients = [owner]
    if h.area.owner_id != owner.id and (at_confirmation or h.area.owner_id != actor.id):
        recipients.append(h.area.owner)
    notify.send_on_commit(
        db,
        recipients,
        h,
        f"Permanent action #{item.id} on hazard #{h.id} assigned to {owner.name}",
        description,
        at=now,
    )
    return item


def update_action(
    db: Session, h: Hazard, actor: User, action_id: int, evidence: str | None, *, at: datetime | None = None
) -> PermanentAction:
    services._require_state(h, services.ACTIVE, "update actions for")
    item = db.get(PermanentAction, action_id)
    if item is None or item.hazard_id != h.id:
        raise services.WorkflowError("Unknown permanent action for this case.")
    if item.owner_id != actor.id and not services.can_act_on(actor, h):
        raise services.PermissionDenied(
            "Only the assigned action owner, case owner or supervisor may update this work."
        )
    if item.completed_at or (evidence is None and item.started_at):
        raise services.WorkflowConflict("The action status has changed. Reload the case.")
    now = utc(at or utcnow())
    if now < (item.started_at or item.created_at):
        raise services.WorkflowError("Action update time precedes its last update.")
    if evidence is not None:
        evidence = _text(evidence, "the completion evidence")
    services._claim_transition(db, h)
    h.workflow_revision += 1
    if evidence is None:
        item.started_at = now
        kind, note = "action_started", "In progress"
    else:
        item.completed_at, item.completed_by_id, item.evidence = now, actor.id, evidence
        kind, note = "action_completed", f"Completion evidence: {evidence}"
    services._event(db, h, actor, kind, f"Permanent action #{item.id}: {note}.", at=now)
    if evidence is not None and h.area.owner_id != actor.id:
        notify.send_on_commit(
            db,
            [h.area.owner],
            h,
            f"Completion evidence recorded for permanent action #{item.id} on case #{h.id}",
            note,
            at=now,
        )
    db.flush()
    return item


def complete_action(
    db: Session, h: Hazard, actor: User, action_id: int, evidence: str, *, at: datetime | None = None
) -> PermanentAction:
    return update_action(db, h, actor, action_id, evidence, at=at)


def require_completed_actions(db: Session, h: Hazard) -> None:
    outstanding = db.scalar(
        select(PermanentAction.id)
        .where(PermanentAction.hazard_id == h.id, PermanentAction.completed_at.is_(None))
        .limit(1)
    )
    if outstanding is not None:
        raise services.WorkflowError(
            f"Permanent action #{outstanding} is outstanding. Record completion evidence before verifying closure."
        )


def _control_query():
    return (
        select(TemporaryControl)
        .execution_options(populate_existing=True)
        .options(
            selectinload(TemporaryControl.decisions).selectinload(ControlDecision.reviewer),
            selectinload(TemporaryControl.recorder),
        )
        .order_by(TemporaryControl.id)
    )


def _action_query():
    return (
        select(PermanentAction)
        .options(selectinload(PermanentAction.owner), selectinload(PermanentAction.completed_by))
        .order_by(PermanentAction.due_at, PermanentAction.id)
    )


def case_context(db: Session, h: Hazard, user: User) -> dict:
    return {
        "controls": list(db.scalars(_control_query().where(TemporaryControl.hazard_id == h.id))),
        "actions": list(db.scalars(_action_query().where(PermanentAction.hazard_id == h.id))),
        "owners": list(db.scalars(select(User).order_by(User.name))) if services.can_act_on(user, h) else [],
        "decisions": DECISIONS,
        "now": utcnow(),
    }


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() + "Z" if value else None


def case_export(db: Session, h: Hazard) -> dict:
    controls = []
    for c in db.scalars(_control_query().where(TemporaryControl.hazard_id == h.id)):
        controls.append(
            {
                "id": c.id,
                "hazard_addressed": c.hazard_addressed,
                "measure": c.measure,
                "implemented_by": c.implemented_by,
                "implemented_at": _iso(c.implemented_at),
                "recorder_id": c.recorder_id,
                "recorded_at": _iso(c.recorded_at),
                "residual_consequence": c.residual_consequence,
                "residual_likelihood": c.residual_likelihood,
                "residual_score": c.residual_risk.score,
                "residual_level": c.residual_risk.level,
                "review_at": _iso(c.review_at),
                "expires_at": _iso(c.expires_at),
                "supersedes_id": c.supersedes_id,
                "replaced_at": _iso(c.replaced_at),
                "ended_by_verification_at": _iso(c.ended_by_verification_at),
                "decision": c.decision,
                "decisions": [
                    {
                        "revision": d.revision,
                        "decision": d.decision,
                        "conditions": d.conditions,
                        "reason": d.reason,
                        "reviewer_id": d.reviewer_id,
                        "reviewed_at": _iso(d.reviewed_at),
                    }
                    for d in c.decisions
                ],
                "review_alerted_at": _iso(c.review_alerted_at),
                "expiry_alerted_at": _iso(c.expiry_alerted_at),
            }
        )
    actions = [
        {
            "id": a.id,
            "description": a.description,
            "creator_id": a.creator_id,
            "created_at": _iso(a.created_at),
            "owner_id": a.owner_id,
            "due_at": _iso(a.due_at),
            "status": a.status,
            "started_at": _iso(a.started_at),
            "completed_at": _iso(a.completed_at),
            "completed_by_id": a.completed_by_id,
            "evidence": a.evidence,
            "overdue_alerted_at": _iso(a.overdue_alerted_at),
        }
        for a in db.scalars(_action_query().where(PermanentAction.hazard_id == h.id))
    ]
    return {"temporary_controls": controls, "permanent_actions": actions}


def period_indicators(db: Session, case_ids: Iterable[int], cutoff: datetime) -> dict[str, set[int]]:
    """Case counts at an exclusive cutoff. Caller supplies cases still active at that cutoff."""
    ids = set(case_ids)
    pending = select(TemporaryControl.hazard_id).where(
        TemporaryControl.hazard_id.in_(ids),
        TemporaryControl.recorded_at < cutoff,
        or_(TemporaryControl.ended_by_verification_at.is_(None), TemporaryControl.ended_by_verification_at >= cutoff),
        or_(TemporaryControl.replaced_at.is_(None), TemporaryControl.replaced_at >= cutoff),
        ~TemporaryControl.decisions.any(ControlDecision.reviewed_at < cutoff),
    )
    late = select(PermanentAction.hazard_id).where(
        PermanentAction.hazard_id.in_(ids),
        PermanentAction.created_at < cutoff,
        PermanentAction.due_at < cutoff,
        or_(PermanentAction.completed_at.is_(None), PermanentAction.completed_at >= cutoff),
    )
    return {"pending_controls": set(db.scalars(pending)), "overdue_actions": set(db.scalars(late))}


def queues(db: Session, user: User, now: datetime | None = None) -> dict:
    from collections import defaultdict

    from . import recurrence
    from .models import Area
    from .recurrence_models import Investigation, OccurrenceLink

    now = now or utcnow()
    # An investigation can remain open after the associated hazards have been verified.
    active_investigations = select(Investigation.hazard_id).where(Investigation.status.in_(("open", "monitoring")))
    visible = select(Hazard).where(or_(Hazard.status.in_(services.ACTIVE), Hazard.id.in_(active_investigations)))
    mine = select(PermanentAction.hazard_id).where(
        PermanentAction.owner_id == user.id, PermanentAction.completed_at.is_(None)
    )
    if user.role == Role.AREA_OWNER:
        visible = visible.where(
            or_(
                Hazard.area.has(Area.owner_id == user.id),
                Hazard.assignee_id == user.id,
                Hazard.action_owner_id == user.id,
                Hazard.id.in_(mine),
                Hazard.id.in_(active_investigations.where(Investigation.owner_id == user.id)),
            )
        )
    elif user.role != Role.SUPERVISOR:
        visible = visible.where(
            or_(Hazard.id.in_(mine), Hazard.assignee_id == user.id, Hazard.action_owner_id == user.id)
        )
    hazards = list(
        db.scalars(
            visible.options(
                selectinload(Hazard.events),
                selectinload(Hazard.area).selectinload(Area.owner),
                selectinload(Hazard.assignee),
                selectinload(Hazard.action_owner),
            ).order_by(Hazard.risk_score.desc(), Hazard.due_at, Hazard.id)
        )
    )
    ids = {h.id for h in hazards}
    control_rows = defaultdict(list)
    action_rows = defaultdict(list)
    links = defaultdict(list)
    for c in db.scalars(
        _control_query().where(
            TemporaryControl.hazard_id.in_(ids),
            TemporaryControl.replaced_at.is_(None),
            TemporaryControl.ended_by_verification_at.is_(None),
        )
    ):
        control_rows[c.hazard_id].append(c)
    for a in db.scalars(_action_query().where(PermanentAction.hazard_id.in_(ids))):
        action_rows[a.hazard_id].append(a)
    for link in db.scalars(
        select(OccurrenceLink).where(
            OccurrenceLink.decision.in_(("repeat", "same")),
            or_(OccurrenceLink.left_id.in_(ids), OccurrenceLink.right_id.in_(ids)),
        )
    ):
        links[link.left_id].append((link.right_id, link.decision))
        links[link.right_id].append((link.left_id, link.decision))
    investigations = recurrence.case_investigations(db, hazards)
    groups = {key: [] for key in ("urgent", "waiting", "attention", "investigation", "verification", "actions")}
    rows = []
    for h in hazards:
        active = h.status in services.ACTIVE
        controls = control_rows[h.id]
        actions = action_rows[h.id]
        waiting = any(c.decision == "awaiting_review" for c in controls)
        attention = any(
            c.expires_at <= now
            or c.decision in ("rejected", "needs_information")
            or (c.decision == "awaiting_review" and c.review_at <= now)
            for c in controls
        )
        open_investigations = [i for i in investigations.get(h.id, []) if i.status in ("open", "monitoring")]
        overdue = any(not a.completed_at and a.due_at < now for a in actions)
        last = max(h.events, key=lambda e: (e.at, e.id), default=None)
        if active and attention:
            next_step = "Address the temporary control and record a replacement when needed"
        elif active and waiting:
            next_step = "Safety supervisor to review the temporary control"
        elif active and overdue:
            next_step = "Assigned owner to complete overdue permanent work"
        elif active and any(not a.completed_at for a in actions):
            next_step = "Assigned owner to complete permanent work and record evidence"
        elif h.status == Status.PENDING_VERIFICATION:
            next_step = "Independent reviewer to inspect the permanent repair"
        elif open_investigations:
            next_step = "Investigation owner to record findings and check effectiveness"
        else:
            next_step = "Area owner to document the permanent correction"
        row = dict(
            h=h,
            controls=controls,
            actions=actions,
            related=links[h.id],
            investigations=open_investigations,
            last=last,
            next_step=next_step,
            overdue=overdue
            or bool(
                h.status in services.AWAITING_ACTION
                and (h.action_due_at or h.due_at)
                and (h.action_due_at or h.due_at) < now
            ),
        )
        rows.append(row)
        # The creation transaction can record controls and assignments at confirmation.
        # A later owner/supervisor response or a reopening ends the initial intake stage.
        responded = any(
            e.kind in {"control_reviewed", "action_started", "action_completed", "planned", "reopened", "rejected"}
            or (e.kind in {"control_recorded", "action_assigned"} and h.confirmed_at and e.at > h.confirmed_at)
            for e in h.events
        )
        criteria = {
            "urgent": h.status == Status.OPEN and h.risk_level in services.HIGH_LEVELS and not responded,
            "waiting": active and waiting,
            "attention": active and attention,
            "investigation": bool(open_investigations),
            "verification": h.status == Status.PENDING_VERIFICATION,
            "actions": active and bool(actions),
        }
        for key, show in criteria.items():
            if show:
                groups[key].append(row)
    return {"groups": groups, "rows": rows, "now": now, "decisions": DECISIONS}
