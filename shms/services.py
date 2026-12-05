"""Business logic: the hazard workflow, risk scoring, routing and dashboard figures.

Web and API routes are thin wrappers around these functions, so the whole
workflow can be tested without HTTP.

Reports move from draft to open and optionally planned. Closing a report, including
a repair at the point of reporting, sends it for independent verification.
See ALLOWED_TRANSITIONS for verification, rejection and reopening.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from statistics import median
from typing import TYPE_CHECKING

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, aliased

from . import check_execution, classification_reporting, equipment, risk, taxonomy
from .detection import DetectorResult
from .detection.conditions_vlm import ConditionCheck
from .models import Area, Hazard, HazardEvent, Notification, Role, Status, User, utcnow
from .photo_metadata import PhotoCapture
from .site_layout import REPORTING

if TYPE_CHECKING:
    from .operations import Selection


# The safety workflow as a state machine. Every status change goes through _move(), which checks this table and
# writes an audit event with the from/to status.
ALLOWED_TRANSITIONS: dict[Status, set[Status]] = {
    Status.DRAFT: {Status.OPEN, Status.PENDING_VERIFICATION},  # confirm (routed) / confirm "fixed on the spot"
    Status.OPEN: {Status.PLANNED, Status.PENDING_VERIFICATION},  # plan action / close
    Status.PLANNED: {Status.PENDING_VERIFICATION},  # close
    Status.PENDING_VERIFICATION: {Status.CLOSED, Status.OPEN},  # verify / reject
    Status.CLOSED: {Status.OPEN},  # reopen
}
# Hazards that still need work (shown as "open" on dashboards and queues).
ACTIVE: frozenset[Status] = frozenset({Status.OPEN, Status.PLANNED, Status.PENDING_VERIFICATION})
# Hazards waiting for the owner's action (these can become overdue and escalate).
AWAITING_ACTION: frozenset[Status] = frozenset({Status.OPEN, Status.PLANNED})


class WorkflowError(ValueError):
    """Invalid input or an illegal state transition."""


class WorkflowConflict(WorkflowError):
    """The decision refers to a different revision of this case."""


class PermissionDenied(PermissionError):
    pass


# ---------------------------------------------------------------- helpers


def check_request_revision(h: Hazard, revision: int | None) -> None:
    """Bind a form or API decision to what the reviewer saw, even across a return to the same state."""
    if revision is not None:
        if revision != h.workflow_revision:
            raise WorkflowConflict("This case changed. Reload the case and review the current evidence.")
        return
    # Older clients never sent a revision. Accept their first pass through the workflow only when
    # its beginning is recorded. A close form can act on both OPEN and PLANNED, so planning also
    # invalidates an unversioned close form. Migrated, untracked histories require an explicit revision.
    if h.status == Status.DRAFT:
        return
    moves = [e for e in h.events if e.from_status and e.to_status]
    if (
        not moves
        or len(moves) != h.workflow_revision
        or not any(e.from_status == Status.DRAFT.value for e in moves)
        or any(e.kind in {"rejected", "reopened"} for e in moves)
        or h.status == Status.PLANNED
    ):
        raise WorkflowConflict("Reload the case and submit its workflow_revision with your decision.")


def _claim_transition(db: Session, h: Hazard) -> None:
    """Lock the matching row for this transaction before changing any workflow fields or appending events."""
    claimed = db.execute(
        update(Hazard)
        .where(Hazard.id == h.id, Hazard.status == h.status, Hazard.workflow_revision == h.workflow_revision)
        .values(workflow_revision=Hazard.workflow_revision)
        .execution_options(autoflush=False, synchronize_session=False)
    )
    if claimed.rowcount != 1:
        if h.status == Status.DRAFT:
            raise WorkflowConflict("This report has already been confirmed. Reload the case.")
        raise WorkflowConflict("This case changed. Reload the case and review the current evidence.")


def _require_state(h: Hazard, allowed: set[Status], action: str) -> None:
    """Each action names the states it may start from. The shared transition table alone is not enough: several
    actions lead to the same target state (e.g. confirm/reject/reopen -> OPEN), so the table would let one action
    be used to bypass another's checks (security review, Phase 1b)."""
    if h.status not in allowed:
        raise WorkflowConflict(
            f"Cannot {action} hazard #{h.id} while it is {h.status.value.replace('_', ' ')}. Reload the case."
        )


def _check_move(h: Hazard, new: Status) -> None:
    if new not in ALLOWED_TRANSITIONS[h.status]:
        raise WorkflowError(f"Cannot move hazard #{h.id} from {h.status.value} to {new.value}")


def _move(db: Session, h: Hazard, actor: User, new: Status, kind: str, note: str = "", at: datetime | None = None):
    """The only place a hazard's status changes: checked against the table and recorded with from/to."""
    _check_move(h, new)
    old = h.status
    h.status = new
    h.workflow_revision += 1
    db.add(
        HazardEvent(
            hazard=h,
            actor_id=actor.id,
            kind=kind,
            note=note,
            at=at or utcnow(),
            evidence_photo_path=h.closure_photo_path if kind == "closed" else None,
            from_status=old.value,
            to_status=new.value,
        )
    )


def stored_suggestions(h: Hazard) -> list[dict]:
    """The AI output stored with a report, without hazard types the app no longer uses (reports made before v1.7.1
    can hold a hi-vis vest suggestion). The stored JSON itself is not changed."""
    return [s for s in json.loads(h.ai_suggestions or "[]") if s.get("code") in taxonomy.legacy_categories()]


def _event(db: Session, h: Hazard, actor: User, kind: str, note: str = "", at: datetime | None = None) -> None:
    db.add(HazardEvent(hazard=h, actor_id=actor.id, kind=kind, note=note, at=at or utcnow()))


def _clear_closure(h: Hazard) -> None:
    h.closed_at = h.closed_by_id = h.closure_action = h.closure_photo_path = None
    h.closed_on_spot = False
    h.verified_at = h.verified_by_id = None
    h.control_type = h.residual_consequence = h.residual_score = h.residual_level = None
    h.residual_assessment_note = None
    h.residual_likelihood = h.cause_note = h.source_action = h.closure_evidence_note = None


def _record_controls(
    h: Hazard, control_type: str | None, residual_consequence: int | None, residual_likelihood: int | None
) -> str:
    """ADOSH-SF Sec. 5.3.4(c) control type and Appendix 2 residual risk, both required for every new closure.
    Both residual dimensions are assessed after the control. Returns the audit-trail suffix."""
    controls = risk.control_types()
    if control_type not in controls:
        raise WorkflowError("Choose the type of control from the hierarchy of controls")
    if residual_consequence not in risk.LEVELS:
        raise WorkflowError("Choose the residual consequence (1-5) after the control")
    if residual_likelihood not in risk.LEVELS:
        raise WorkflowError("Choose the residual likelihood (1-5) after the control")
    r = risk.score(residual_consequence, residual_likelihood)
    h.residual_likelihood = r.likelihood
    h.control_type, h.residual_consequence, h.residual_score, h.residual_level = (
        control_type,
        r.consequence,
        r.score,
        r.level,
    )
    return (
        f" [control: {controls[control_type]['name']}; residual risk C{r.consequence} x L{r.likelihood} = "
        f"{r.score} ({r.level}), was {h.risk_score} ({h.risk_level})]"
    )


def can_act_on(user: User, h: Hazard) -> bool:
    """Area Owner of the hazard's area, its assignee, or any supervisor."""
    return user.role == Role.SUPERVISOR or user.id in {h.assignee_id, h.area.owner_id}


def similar_count(db: Session, area_id: int, category_code: str, now: datetime, exclude_id: int | None = None) -> int:
    """Confirmed hazards of the same category in the same area within the look-back window."""
    since = now - timedelta(days=risk.lookback_days())
    q = select(func.count(Hazard.id)).where(
        Hazard.area_id == area_id,
        Hazard.category_code == category_code,
        Hazard.status != Status.DRAFT,
        Hazard.created_at >= since,
        Hazard.created_at <= now,
    )
    if exclude_id is not None:
        q = q.where(Hazard.id != exclude_id)
    return db.scalar(q) or 0


# ---------------------------------------------------------------- stage 1: report and score


class IdempotencyConflict(WorkflowError):
    """The same idempotency key was reused for a different report."""


def find_by_idem_key(db: Session, reporter: User, key: str | None) -> Hazard | None:
    if not key:
        return None
    return db.scalar(select(Hazard).where(Hazard.reporter_id == reporter.id, Hazard.idem_key == key))


def validate_pin(area: Area, x: int | None, y: int | None) -> None:
    if x is None and y is None:
        return
    if type(x) is not int or type(y) is not int:
        raise WorkflowError("Enter both map coordinates as whole numbers, or clear both to report by area.")
    zone = REPORTING.get(area.code)
    if zone is None or not zone.contains(x, y):
        raise WorkflowError(f"Choose a point inside {area.name} or clear the pin.")


def report_pin(
    area: Area, equipment_id: str | None, x: int | None, y: int | None, *, use_equipment_point: bool = True
) -> tuple[int | None, int | None]:
    if equipment_id:
        asset = equipment.all_equipment().get(equipment_id)
        if asset is None or asset.area_code != area.code:
            raise WorkflowError("Choose equipment registered in the selected area")
        if use_equipment_point and x is None and y is None:
            x, y = asset.x, asset.y
    validate_pin(area, x, y)
    return x, y


def replay_or_conflict(db: Session, reporter: User, key: str | None, fingerprint: str) -> Hazard | None:
    """A replay is identified by the submitted evidence, even after a reporter corrects a case."""
    existing = find_by_idem_key(db, reporter, key)
    if existing is not None:
        if existing.intake_fingerprint is None:
            raise IdempotencyConflict("The original request for this older key cannot be verified. Check your reports.")
        if existing.intake_fingerprint != fingerprint:
            raise IdempotencyConflict("This idempotency key was already used for a different report.")
    return existing


def _acceptance_suggestion(h: Hazard) -> str | None:
    """Use the intake offer for instrumented cases and the recorded comparison for legacy cases."""
    return h.initial_suggestion["code"] if h.initial_suggestion is not None else h.ai_top_code


def _ai_note(h: Hazard) -> str:
    if h.ai_error:
        return f"AI ({h.ai_model}) could not analyse the photo"
    if h.ai_top_code:
        return f"AI ({h.ai_model}) suggested {h.ai_top_code}"
    if not h.area.check_codes:
        return "No PPE suggestion was eligible in the intake area."
    if h.ai_model == "mock":
        return "The mock detector found none of the checked items missing in its simulated output."
    return f"AI ({h.ai_model}) offered no eligible PPE suggestion."


@dataclass(frozen=True)
class DeviceLocation:
    """The reporter's position from the browser (navigator.geolocation), sent only after they tap the button."""

    latitude: float
    longitude: float
    accuracy_m: float | None = None


def intake_fingerprint(
    raw_photo: bytes,
    area_code: str,
    equipment_id: str | None,
    x: int | None,
    y: int | None,
    device: DeviceLocation | None,
    observed_at: str | None,
    *,
    time_unknown: bool = False,
    photo_exception_reason: str = "",
    photo_follow_up: str = "",
    pin_source: str | None = None,
) -> str:
    """Versioned request identity before EXIF removal or case correction. Exclude server-generated values."""
    payload = {
        "version": 1,
        "photo_sha256": hashlib.sha256(raw_photo).hexdigest(),
        "area": area_code,
        "equipment": equipment_id,
        "pin": [x, y],
        "device": asdict(device) if device else None,
        "observed_at": observed_at,
    }
    if time_unknown:
        payload["time_unknown"] = True
    if pin_source:
        payload["pin_source"] = pin_source
    if photo_exception_reason or photo_follow_up:
        payload["photo_exception"] = [photo_exception_reason, photo_follow_up]
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def parse_device_location(lat: str, lon: str, accuracy: str = "") -> DeviceLocation | None:
    """Empty fields -> None (the reporter did not share a location). Anything else must be a valid position."""
    if not lat.strip() and not lon.strip():
        return None
    try:
        la, lo = float(lat), float(lon)
        acc = float(accuracy) if accuracy.strip() else None
    except ValueError as exc:
        raise WorkflowError("The device location could not be read. Tap 'Use my current location' again.") from exc
    if not (-90 <= la <= 90 and -180 <= lo <= 180) or (acc is not None and not 0 <= acc <= 100_000):
        raise WorkflowError("The device location is out of range. Tap 'Use my current location' again.")
    return DeviceLocation(round(la, 6), round(lo, 6), round(acc, 1) if acc is not None else None)


def report_location(
    capture: PhotoCapture, device: DeviceLocation | None
) -> tuple[float | None, float | None, float | None, str]:
    """(latitude, longitude, accuracy_m, source). The photo's own GPS is where the photo was taken, so it wins;
    otherwise the device position at upload time; otherwise none."""
    if capture.latitude is not None and capture.longitude is not None:
        return capture.latitude, capture.longitude, None, "photo"
    if device is not None:
        return device.latitude, device.longitude, device.accuracy_m, "device"
    return None, None, None, "none"


def create_draft(
    db: Session,
    reporter: User,
    area: Area,
    photo_path: str | None,
    result: DetectorResult | None,
    at: datetime | None = None,
    idem_key: str | None = None,
    experimental: list[dict] | ConditionCheck | None = None,
    x: int | None = None,
    y: int | None = None,
    capture: PhotoCapture = PhotoCapture(),
    device: DeviceLocation | None = None,
    equipment_id: str | None = None,
    intake_fingerprint: str | None = None,
    intake_context: dict | None = None,
    photo_exception_reason: str | None = None,
    photo_follow_up: str | None = None,
    use_equipment_point: bool = True,
) -> Hazard:
    x, y = report_pin(area, equipment_id, x, y, use_equipment_point=use_equipment_point)
    lat, lon, accuracy, source = report_location(capture, device)
    h = Hazard(
        area=area,
        equipment_id=equipment_id,
        x=x,
        y=y,
        reporter_id=reporter.id,
        status=Status.DRAFT,
        photo_path=photo_path,
        photo_captured_at=capture.taken_at,
        observed_at=capture.taken_at,
        observation_source="photo" if capture.taken_at else None,
        photo_latitude=capture.latitude,
        photo_longitude=capture.longitude,
        location_latitude=lat,
        location_longitude=lon,
        location_accuracy_m=accuracy,
        location_source=source,
        created_at=at or utcnow(),
        idem_key=idem_key,
        intake_fingerprint=intake_fingerprint,
        intake_context=intake_context,
        photo_exception_reason=photo_exception_reason,
        photo_follow_up=photo_follow_up,
    )
    if result is not None:
        # The AI checks the photo against the PPE this area requires; anything else is kept for
        # traceability but marked as not required and never pre-selected.
        required = set(area.check_codes)
        h.ai_model = result.model
        h.ai_latency_ms = round(result.latency_ms, 1)
        h.ai_error = result.error
        # Detector output for hazard types the app does not use (the evaluated vest check) is dropped.
        known = [s for s in result.suggestions if s.code in taxonomy.legacy_categories()]
        if isinstance(experimental, ConditionCheck):
            # An upload supplies the outcome of each call. Legacy callers and synthetic seed
            # records supply no such evidence and keep their original unknown provenance.
            h.feedback_execution = check_execution.snapshot(result, required, experimental)
            experimental = experimental.suggestions
        h.ai_suggestions = json.dumps(
            [{**s.to_dict(), "required": s.code in required} for s in known] + list(experimental or [])
        )
        top = max((s for s in known if s.code in required), key=lambda s: s.confidence, default=None)
        h.ai_top_code = top.code if top else None
    if intake_fingerprint is not None:
        h.initial_suggestion = {"area": area.code, "code": h.ai_top_code}
    db.add(h)
    db.flush()
    _event(
        db,
        h,
        reporter,
        "reported",
        _ai_note(h)
        if result
        else (
            f"Photography exception: {photo_exception_reason}. Follow-up: {photo_follow_up}"
            if photo_exception_reason
            else "Reported without AI"
        ),
        at=h.created_at,
    )
    return h


@dataclass
class Confirmation:
    category_code: str
    consequence: int
    description: str = ""
    fixed_on_spot: bool | None = False
    closure_action: str = ""
    closure_photo_path: str | None = None
    control_type: str | None = None  # required when fixed on the spot
    residual_consequence: int | None = None  # required when fixed on the spot
    likelihood: int | None = None
    assessment_note: str = ""
    residual_likelihood: int | None = None
    immediate_action: str = ""
    cause_note: str = ""
    source_action: str = ""
    closure_evidence_note: str = ""

    no_safe_action_reason: str = ""
    follow_up_action: str = ""
    action_owner_id: int | None = None
    action_due_at: datetime | None = None
    implemented_by: str = ""
    implemented_at: datetime | None = None
    temporary_consequence: int | None = None
    temporary_likelihood: int | None = None
    review_at: datetime | None = None
    expires_at: datetime | None = None
    residual_assessment_note: str = ""


def field_utc(value: datetime | None) -> datetime | None:
    """The browser sends site-local datetime-local fields. API clients can supply an offset."""
    from .settings import get_settings

    if value is None:
        return None
    if value.tzinfo is None:
        return value - timedelta(hours=get_settings().site_utc_offset_h)
    return value.astimezone(UTC).replace(tzinfo=None)


def _open_response(db: Session, h: Hazard, actor: User, c: Confirmation, now: datetime) -> None:
    from . import work_controls

    measure = c.immediate_action.strip()
    reason = c.no_safe_action_reason.strip()
    if bool(measure) == bool(reason):
        raise WorkflowError("Record a temporary action or explain why no immediate action could safely be taken.")
    if measure:
        work_controls.record_control(
            db,
            h,
            actor,
            hazard_addressed=taxonomy.get(c.category_code).name,
            measure=measure,
            implemented_by=c.implemented_by,
            implemented_at=field_utc(c.implemented_at),
            residual_consequence=c.temporary_consequence,
            residual_likelihood=c.temporary_likelihood,
            review_at=field_utc(c.review_at),
            expires_at=field_utc(c.expires_at or c.review_at),
            at=now,
            at_confirmation=True,
        )
    else:
        h.no_safe_action_reason = reason
        _event(db, h, actor, "no_safe_action", reason, at=now)
    h.action_owner_id, h.action_due_at = h.area.owner_id, h.due_at
    if c.follow_up_action.strip():
        owner_id = c.action_owner_id or h.area.owner_id
        due = field_utc(c.action_due_at) or h.due_at
        work_controls.add_action(db, h, actor, c.follow_up_action.strip(), owner_id, due, at=now, at_confirmation=True)
        h.action_owner_id, h.action_due_at = owner_id, due
    elif c.action_owner_id is not None or c.action_due_at is not None:
        raise WorkflowError("Describe the permanent action for the selected owner or deadline.")


def confirm(
    db: Session,
    h: Hazard,
    actor: User,
    c: Confirmation,
    at: datetime | None = None,
    *,
    field_submission: bool = False,
    compare_photo: bool = True,
    defer_outbox: bool = False,
) -> Hazard:
    """Reporter confirms or corrects the AI suggestion; risk is scored and the hazard is routed or closed."""
    if h.status != Status.DRAFT:
        raise WorkflowError("Only a draft report can be confirmed; this one has already been confirmed")
    if actor.id != h.reporter_id and actor.role != Role.SUPERVISOR:
        raise PermissionDenied("Only the reporter can confirm this report")
    if c.category_code not in taxonomy.categories():
        raise WorkflowError(f"Unknown hazard category: {c.category_code!r}")
    if c.category_code not in h.area.report_codes:
        raise WorkflowError(f"{taxonomy.get(c.category_code).name} is not a PPE requirement in {h.area.name}")
    if c.consequence not in risk.LEVELS:
        raise WorkflowError("Consequence must be 1-5")
    if c.likelihood not in risk.LEVELS:
        raise WorkflowError("Assess likelihood from 1-5; report counts do not determine it")
    if (field_submission or h.intake_context is not None) and not c.assessment_note.strip():
        raise WorkflowError(
            "Explain the credible harm, exposure and existing controls behind the initial risk assessment."
        )
    if c.fixed_on_spot is None:
        raise WorkflowError("Answer ‘Have you completed the corrective action?’")
    if c.fixed_on_spot and c.no_safe_action_reason.strip():
        raise WorkflowError("Use the completed or the incomplete corrective action branch.")
    if c.fixed_on_spot and not c.closure_action.strip():
        raise WorkflowError("Describe the action taken when the hazard was fixed on the spot")
    _claim_transition(db, h)
    now = at or utcnow()

    h.category_code = c.category_code
    h.description = c.description.strip()
    offer = _acceptance_suggestion(h)
    h.ai_accepted = c.category_code == offer if offer and compare_photo else None
    h.likelihood = c.likelihood
    h.risk_basis = "human_assessed"
    h.assessment_note = c.assessment_note.strip() or None
    h.immediate_action = c.immediate_action.strip() or None
    r = risk.score(c.consequence, h.likelihood)
    h.consequence, h.risk_score, h.risk_level = r.consequence, r.score, r.level
    h.due_at = now + timedelta(days=r.target_days)
    h.confirmed_at = now
    _event(
        db,
        h,
        actor,
        "confirmed",
        f"{taxonomy.get(c.category_code).name}; C{r.consequence} x L{r.likelihood} = {r.score} ({r.level}). "
        f"Reporter selected {risk.consequence_levels()[r.consequence]['name']} and "
        f"{risk.likelihood_levels()[r.likelihood]['name']}. {h.assessment_note or h.description}",
        at=now,
    )

    if c.fixed_on_spot:
        suffix = _record_controls(h, c.control_type, c.residual_consequence, c.residual_likelihood)
        _closure_evidence(db, h, c.closure_photo_path, c.closure_evidence_note, c.cause_note, c.source_action)
        h.residual_assessment_note = c.residual_assessment_note.strip() or c.closure_action.strip()
        h.closed_on_spot = True
        h.closed_at, h.closed_by_id = now, actor.id
        h.closure_action = c.closure_action.strip()
        h.closure_photo_path = c.closure_photo_path
        h.assignee_id = h.area.owner_id
        _move(
            db,
            h,
            actor,
            Status.PENDING_VERIFICATION,
            "closed",
            f"Fixed on the spot: {h.closure_action}{suffix}. Basis: {h.residual_assessment_note}. "
            f"Evidence: {h.closure_photo_path or h.closure_evidence_note}",
            at=now,
        )
    else:
        h.assignee_id = h.area.owner_id
        _move(db, h, actor, Status.OPEN, "assigned", f"Routed to Area Owner {h.area.owner.name}", at=now)
        if field_submission or h.intake_context is not None:
            _open_response(db, h, actor, c, now)

    # Assignment is a personal inbox task at every risk level. Combine a photography
    # follow-up with that task so a retry or a second responsibility does not duplicate it.
    assignment = ""
    reason = risk.alert_reason(r.consequence, r.level)
    owner_has_action_notice = bool(c.follow_up_action.strip())
    if h.status == Status.OPEN and (field_submission or h.intake_context is not None) and not owner_has_action_notice:
        assignment = f"Plan permanent corrective action for case #{h.id} in {h.area.name}."
    elif h.status == Status.PENDING_VERIFICATION and not reason:
        assignment = _owner_review_task(db, h)
    if h.photo_exception_reason and h.photo_follow_up:
        follow_up = f"Photography follow-up for case #{h.id}: {h.photo_follow_up}"
        assignment = f"{assignment} {follow_up}".strip()
        _event(
            db, h, actor, "photo_follow_up_assigned", f"Area Owner {h.area.owner.name} notified. {follow_up}", at=now
        )
    if assignment:
        db.add(Notification(user_id=h.area.owner_id, hazard=h, message=assignment, created_at=now))

    from .photo_feedback import capture_confirmation

    if compare_photo:
        capture_confirmation(db, h, actor)
    if reason:
        _alert(db, h, actor, now, reason, defer_outbox=defer_outbox or field_submission)
    db.flush()
    return h


def _alert(db: Session, h: Hazard, actor: User, now: datetime, reason: str, *, defer_outbox: bool) -> None:
    from . import notify

    roles = [Role.SUPERVISOR, Role.MANAGER] if h.risk_level in HIGH_LEVELS else [Role.SUPERVISOR]
    recipients = list(db.scalars(select(User).where(User.role.in_(roles))))
    if h.area.owner not in recipients:
        recipients.append(h.area.owner)
    msg = (
        f"{h.risk_level} risk: {taxonomy.get(h.category_code).name} in {h.area.name} "
        f"(score {h.risk_score}). Alerted because: {reason}. "
        f"Area Owner · {h.area.owner.name}. "
        + (
            "Review the closure evidence."
            if h.status == Status.PENDING_VERIFICATION
            else "Review the corrective action."
        )
    )
    send_alert = notify.send_on_commit if defer_outbox else notify.send
    send_alert(db, recipients, h, msg, f"Hazard #{h.id}: {msg}. Target close {h.due_at:%Y-%m-%d}.", at=now)
    _event(db, h, actor, "alerted", f"Notified {', '.join(u.name for u in recipients)} – {reason}", at=now)


def _owner_review_task(db: Session, h: Hazard) -> str:
    if h.id in verifiable_case_ids(db, h.area.owner, (h,)):
        return f"Review closure evidence for case #{h.id} in {h.area.name}."
    return ""


# ---------------------------------------------------------------- stage 2: close and document


def plan_action(
    db: Session,
    h: Hazard,
    actor: User,
    planned_action: str,
    owner_id: int | None = None,
    due: datetime | None = None,
    at: datetime | None = None,
) -> Hazard:
    """OPEN -> PLANNED: a corrective action with an action owner (default: Area Owner) and a deadline
    (default: the target date from the risk band)."""
    _require_state(h, {Status.OPEN}, "plan an action for")
    if not can_act_on(actor, h):
        raise PermissionDenied("Only the Area Owner or a supervisor can plan actions")
    _check_move(h, Status.PLANNED)
    if not planned_action.strip():
        raise WorkflowError("Planned action cannot be empty")
    now = at or utcnow()
    owner = db.get(User, owner_id) if owner_id is not None else h.area.owner
    if owner is None:
        raise WorkflowError("Unknown action owner")
    due = due or h.due_at
    if due is not None and due <= now:
        raise WorkflowError("The action deadline must be in the future")
    _claim_transition(db, h)
    h.planned_action, h.action_owner_id, h.action_due_at = planned_action.strip(), owner.id, due
    note = f"{h.planned_action} (owner {owner.name}, due {due:%Y-%m-%d})" if due else h.planned_action
    _move(db, h, actor, Status.PLANNED, "planned", note, at=now)
    from . import notify

    recipients = {owner, h.area.owner} - {actor}
    if recipients:
        notify.send_on_commit(
            db,
            list(recipients),
            h,
            f"Case #{h.id} in {h.area.name}: corrective action assigned to {owner.name}",
            note,
            at=now,
        )
    db.flush()
    return h


def close(
    db: Session,
    h: Hazard,
    actor: User,
    action: str,
    photo_path: str | None = None,
    at: datetime | None = None,
    *,
    control_type: str | None = None,
    residual_consequence: int | None = None,
    residual_likelihood: int | None = None,
    cause_note: str = "",
    source_action: str = "",
    closure_evidence_note: str = "",
    residual_assessment_note: str = "",
) -> Hazard:
    """OPEN/PLANNED -> PENDING_VERIFICATION: the owner documents what was done, the type of control
    (ADOSH-SF hierarchy of controls) and the residual consequence; someone else verifies it."""
    _require_state(h, {Status.OPEN, Status.PLANNED}, "close")
    if not can_act_on(actor, h):
        raise PermissionDenied("Only the Area Owner or a supervisor can close this hazard")
    _check_move(h, Status.PENDING_VERIFICATION)
    if not action.strip():
        raise WorkflowError("Describe the action taken to close the hazard")
    _claim_transition(db, h)
    suffix = _record_controls(h, control_type, residual_consequence, residual_likelihood)
    _closure_evidence(db, h, photo_path, closure_evidence_note, cause_note, source_action)
    now = at or utcnow()
    h.closed_at, h.closed_by_id = now, actor.id
    h.closure_action, h.closure_photo_path = action.strip(), photo_path
    h.residual_assessment_note = residual_assessment_note.strip() or action.strip()
    _move(
        db,
        h,
        actor,
        Status.PENDING_VERIFICATION,
        "closed",
        f"{h.closure_action}{suffix}. Basis: {h.residual_assessment_note}. Evidence: {photo_path or h.closure_evidence_note}",
        at=now,
    )
    review_task = _owner_review_task(db, h)
    if review_task:
        db.add(Notification(user_id=h.area.owner_id, hazard=h, message=review_task, created_at=now))
    db.flush()
    return h


def _closure_evidence(
    db: Session, h: Hazard, photo: str | None, evidence_note: str, cause_note: str, source_action: str
) -> None:
    if not photo and not evidence_note.strip():
        raise WorkflowError("Add a closing photo or describe the alternative inspection evidence")
    if equipment.other_equipment_events(db, h) and not (cause_note.strip() and source_action.strip()):
        raise WorkflowError("This equipment has earlier reports: record the source investigation and corrective action")
    h.cause_note = cause_note.strip() or None
    h.source_action = source_action.strip() or None
    h.closure_evidence_note = evidence_note.strip() or None


def can_reopen(user: User, h: Hazard) -> bool:
    """The original reporter or a supervisor may reopen a verified closure."""
    return user.role == Role.SUPERVISOR or user.id == h.reporter_id


def can_verify(user: User, h: Hazard) -> bool:
    """Role and area scope for a pending decision, before checking repair participation."""
    if user.role == Role.AREA_OWNER:
        return h.area.owner_id == user.id and user.id != h.reporter_id and h.closed_by_id is not None
    return can_reopen(user, h)


def _independent_case_ids(db: Session, user: User, cases: Iterable[Hazard]) -> set[int]:
    """Pending closures for which this reviewer is independent of the repair cycle."""
    from .work_models import PermanentAction

    eligible = {
        h.id
        for h in cases
        if h.status == Status.PENDING_VERIFICATION and can_verify(user, h) and h.closed_by_id != user.id
    }
    if not eligible:
        return set()
    # A rejected submission stays in the same repair cycle. A different person
    # resubmitting the evidence cannot make the original closer independent.
    if user.role == Role.AREA_OWNER:
        reopened = aliased(HazardEvent)
        later_reopening = (
            select(reopened.id)
            .where(
                reopened.hazard_id == HazardEvent.hazard_id,
                reopened.kind == "reopened",
                reopened.id > HazardEvent.id,
            )
            .exists()
        )
        prior_repair = (
            select(HazardEvent.id)
            .where(
                HazardEvent.hazard_id == Hazard.id,
                HazardEvent.kind.in_(("closed", "action_started", "action_completed")),
                HazardEvent.actor_id == user.id,
                ~later_reopening,
            )
            .exists()
        )
        eligible = set(
            db.scalars(
                select(Hazard.id)
                .join(Area)
                .where(
                    Hazard.id.in_(eligible),
                    Area.owner_id == user.id,
                    ~prior_repair,
                )
            )
        )
    # Every action must be completed before a cycle is verified. Rejection requests another
    # submission in that same cycle. Only a reopening starts a new scope of accountable work.
    later_reopening = (
        select(HazardEvent.id)
        .where(
            HazardEvent.hazard_id == PermanentAction.hazard_id,
            HazardEvent.kind == "reopened",
            HazardEvent.at > PermanentAction.created_at,
        )
        .exists()
    )
    contributed = select(PermanentAction.hazard_id).where(
        PermanentAction.hazard_id.in_(eligible),
        (PermanentAction.owner_id == user.id) | (PermanentAction.completed_by_id == user.id),
        ~later_reopening,
    )
    if user.role != Role.AREA_OWNER:
        contributed = contributed.where(PermanentAction.completed_at.is_not(None))
    return eligible.difference(db.scalars(contributed))


def can_reject(db: Session, user: User, h: Hazard) -> bool:
    if user.role == Role.AREA_OWNER:
        return h.id in _independent_case_ids(db, user, (h,))
    return h.status == Status.PENDING_VERIFICATION and can_verify(user, h) and h.closed_by_id != user.id


def verifiable_case_ids(db: Session, user: User, cases: Iterable[Hazard]) -> set[int]:
    """Pending closures this reviewer can approve now, with all permanent work completed."""
    from .work_models import PermanentAction

    independent = _independent_case_ids(db, user, cases)
    if not independent:
        return set()
    unfinished = select(PermanentAction.hazard_id).where(
        PermanentAction.hazard_id.in_(independent), PermanentAction.completed_at.is_(None)
    )
    return independent.difference(db.scalars(unfinished))


def verify(db: Session, h: Hazard, actor: User, note: str = "", at: datetime | None = None) -> Hazard:
    """PENDING_VERIFICATION -> CLOSED."""
    _require_state(h, {Status.PENDING_VERIFICATION}, "verify")
    if not can_verify(actor, h) or actor.id == h.closed_by_id:
        raise PermissionDenied("An eligible independent Area Owner, safety supervisor or reporter must verify closure.")
    if (actor.role == Role.AREA_OWNER or h.risk_basis == "human_assessed") and not note.strip():
        raise WorkflowError("Describe what you checked before verifying the closure")
    now = at or utcnow()
    _claim_transition(db, h)
    from .work_controls import require_completed_actions

    if h.id not in _independent_case_ids(db, actor, (h,)):
        raise PermissionDenied(
            "Independent verification requires a reviewer who did not own, complete or submit the repair in this cycle."
        )
    require_completed_actions(db, h)
    _move(db, h, actor, Status.CLOSED, "verified", note.strip() or "Closure verified", at=now)
    h.verified_at, h.verified_by_id = now, actor.id
    db.flush()
    return h


def _notify_returned_case(db: Session, h: Hazard, actor: User, change: str, reason: str, at: datetime) -> None:
    from . import notify

    ids = {h.area.owner_id, h.assignee_id, h.action_owner_id, h.closed_by_id} - {None, actor.id}
    users = list(db.scalars(select(User).where(User.id.in_(ids))))
    notify.send_on_commit(
        db, users, h, f"Case #{h.id} in {h.area.name} {change}: review corrective action", reason, at=at
    )


def reject(db: Session, h: Hazard, actor: User, reason: str, at: datetime | None = None) -> Hazard:
    """PENDING_VERIFICATION -> OPEN: the closure was not good enough. A reason is mandatory."""
    _require_state(h, {Status.PENDING_VERIFICATION}, "reject the closure of")
    _claim_transition(db, h)
    if not can_reject(db, actor, h):
        raise PermissionDenied("An eligible independent Area Owner, safety supervisor or reporter must review closure.")
    if not reason.strip():
        raise WorkflowError("Give a reason for rejecting the closure")
    now = at or utcnow()
    _move(db, h, actor, Status.OPEN, "rejected", reason.strip(), at=now)
    _notify_returned_case(db, h, actor, "returned after verification review", reason, now)
    _clear_closure(h)
    db.flush()
    return h


def reopen(db: Session, h: Hazard, actor: User, reason: str, at: datetime | None = None) -> Hazard:
    """CLOSED -> OPEN, e.g. when the hazard recurs. A reason is mandatory; the earlier closure stays in the audit trail."""
    _require_state(h, {Status.CLOSED}, "reopen")
    if not can_reopen(actor, h):
        raise PermissionDenied("Only a supervisor or the reporter can reopen a hazard")
    if not reason.strip():
        raise WorkflowError("Give a reason for reopening the hazard")
    now = at or utcnow()
    _claim_transition(db, h)
    _move(db, h, actor, Status.OPEN, "reopened", reason.strip(), at=now)
    _clear_closure(h)
    # A reopened hazard gets a fresh target date from its risk band and starts escalation again.
    h.due_at = now + timedelta(days=risk.score(h.consequence, h.likelihood).target_days)
    h.escalation_level = 0
    _notify_returned_case(db, h, actor, "reopened", reason, now)
    db.flush()
    return h


# ---------------------------------------------------------------- stage 3: dashboard


def _open(db: Session):
    return select(Hazard).where(Hazard.status.in_(ACTIVE))


def dashboard(db: Session, now: datetime | None = None) -> dict:
    now = now or utcnow()
    since90 = now - timedelta(days=90)
    confirmed = list(db.scalars(select(Hazard).where(Hazard.status != Status.DRAFT)))
    open_ = [h for h in confirmed if h.status in ACTIVE]
    verified = [h for h in confirmed if h.status == Status.CLOSED and h.closed_at]  # closure performance: verified only
    closed90 = [h for h in verified if h.closed_at >= since90]
    days_to_close = [(h.closed_at - h.created_at).total_seconds() / 86400 for h in closed90]

    ai_judged = [
        h for h in confirmed if h.ai_accepted is not None and h.classification is None and h.source_case_id is None
    ]
    kpis = {
        "open": len(open_),
        "open_high": sum(1 for h in open_ if h.risk_level in ("High", "Extreme")),
        "overdue": sum(1 for h in open_ if h.status in AWAITING_ACTION and h.due_at and h.due_at < now),
        "pending_verification": sum(1 for h in open_ if h.status == Status.PENDING_VERIFICATION),
        "reported_30d": sum(1 for h in confirmed if h.created_at >= now - timedelta(days=30)),
        "closed_30d": sum(1 for h in verified if h.closed_at >= now - timedelta(days=30)),
        "median_days_to_close": round(median(days_to_close), 1) if days_to_close else None,
        "ai_acceptance": round(100 * sum(h.ai_accepted for h in ai_judged) / len(ai_judged)) if ai_judged else None,
    }

    # Heat map: open risk per area (sum of open risk scores) + 90-day history
    areas = list(db.scalars(select(Area).order_by(Area.id)))
    max_heat = max([sum(h.risk_score or 0 for h in open_ if h.area_id == a.id) for a in areas] + [1])
    area_rows = []
    for a in areas:
        a_open = [h for h in open_ if h.area_id == a.id]
        heat = sum(h.risk_score or 0 for h in a_open)
        worst = max(a_open, key=lambda h: h.risk_score or 0, default=None)
        area_rows.append(
            {
                "area": a,
                "open": len(a_open),
                "heat": heat,
                "heat_ratio": heat / max_heat,
                "worst_level": worst.risk_level if worst else None,
                "reported_90d": sum(1 for h in confirmed if h.area_id == a.id and h.created_at >= since90),
            }
        )

    # Weekly trend (12 weeks): reported vs closed
    weeks = []
    start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    for i in range(11, -1, -1):
        ws, we = start - timedelta(weeks=i), start - timedelta(weeks=i - 1)
        weeks.append(
            {
                "label": ws.strftime("%d %b"),
                "reported": sum(1 for h in confirmed if ws <= h.created_at < we),
                "closed": sum(1 for h in verified if ws <= h.closed_at < we),
            }
        )

    by_cat = Counter(h.category_code for h in confirmed if h.created_at >= since90)
    by_level = Counter(h.risk_level for h in open_)
    return {
        "kpis": kpis,
        "areas": area_rows,
        "weeks": weeks,
        "by_category": [(taxonomy.name(c), n) for c, n in by_cat.most_common()],
        "classification_counts": {"population": "all confirmed cases", **classification_reporting.counts(confirmed)},
        "by_level": {lvl: by_level.get(lvl, 0) for lvl in ("Extreme", "High", "Moderate", "Low")},
    }


def area_overview(db: Session, area: Area) -> dict:
    """What a field operator sees before entering an area."""
    open_ = sorted((h for h in area.hazards if h.status in ACTIVE), key=lambda h: h.risk_score or 0, reverse=True)
    recent_closed = sorted(
        (h for h in area.hazards if h.status == Status.CLOSED), key=lambda h: h.closed_at, reverse=True
    )[:5]
    return {"area": area, "open": open_, "recent_closed": recent_closed}


def repeat_hotspots(db: Session, now: datetime | None = None, min_count: int = 3) -> list[dict]:
    """Area x category pairs with repeated reports in the look-back window (problem 1: connect the cases)."""
    now = now or utcnow()
    since = now - timedelta(days=risk.lookback_days())
    counts: dict[tuple[int, str], int] = defaultdict(int)
    for h in db.scalars(select(Hazard).where(Hazard.status != Status.DRAFT, Hazard.created_at >= since)):
        counts[(h.area_id, h.category_code)] += 1
    areas = {a.id: a for a in db.scalars(select(Area))}
    rows = [
        {"area": areas[a], "category": taxonomy.name(c), "count": n} for (a, c), n in counts.items() if n >= min_count
    ]
    return sorted(rows, key=lambda r: r["count"], reverse=True)


# ---------------------------------------------------------------- MLOps: monitoring the AI in production


def slo_config() -> dict:
    from .settings import PACKAGE_DIR

    return json.loads((PACKAGE_DIR / "config" / "slo.json").read_text())


def _pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * q / 100
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def _reviewed_misses(db: Session, since: datetime, until: datetime) -> int:
    """Only approved, assessable positives following a comparable negative from a real check."""
    from .models import PhotoFeedback, PhotoFeedbackDecision

    stmt = (
        select(Hazard, PhotoFeedback.category)
        .join(PhotoFeedback, PhotoFeedback.hazard_id == Hazard.id)
        .join(PhotoFeedbackDecision, PhotoFeedbackDecision.feedback_id == PhotoFeedback.id)
        .where(
            Hazard.created_at >= since,
            Hazard.created_at < until,
            PhotoFeedback.status == "approved",
            PhotoFeedback.revision == PhotoFeedbackDecision.revision,
            PhotoFeedbackDecision.label == "yes",
            PhotoFeedback.source_context == "operational",
            PhotoFeedbackDecision.provenance != "synthetic",
        )
    )
    misses = 0
    for hazard, category in db.execute(stmt):
        execution = check_execution.for_category(hazard, category)
        misses += execution["status"] == "ran" and execution["prediction"] == "no"
    return misses


def _monitoring_trend(judged: Iterable[Hazard], since: datetime, until: datetime, group: str) -> list[dict]:
    from .operations import bucket, next_bucket

    if since >= until:
        return []
    total, accepted = Counter(), Counter()
    for hazard in judged:
        key = bucket(hazard.created_at, group)
        total[key] += 1
        accepted[key] += int(hazard.ai_accepted)

    points = []
    current = bucket(since, group)
    last = bucket(until - timedelta(microseconds=1), group)
    while current <= last:
        count = total[current]
        points.append(
            {
                "label": current.strftime("%d %b" if group in ("day", "week") else "%b %y"),
                "n": count,
                "acceptance": accepted[current] / count if count else None,
            }
        )
        current = next_bucket(current, group)
    return points


def ai_monitoring(db: Session, now: datetime | None = None, *, period: Selection | None = None) -> dict:
    """Production signals for the AI: latency, errors, how often reporters accept or correct it, and which
    corrections they make. A falling acceptance rate is an early warning of drift (new cameras, lighting,
    PPE models) and a reason to re-evaluate the model before trusting it further."""
    now = now or utcnow()
    slo = slo_config()
    since = period.lower if period else now - timedelta(days=slo["window_days"])
    through_now = now + timedelta(microseconds=1)
    until = min(period.upper, through_now) if period else through_now
    query = select(Hazard).where(Hazard.ai_model.is_not(None), Hazard.created_at >= since, Hazard.created_at < until)
    rows = list(db.scalars(query))
    # A shared intake runs the photo model once. Multi-case users may opt into confirming
    # a photo finding, so those positive-only choices cannot estimate photo acceptance.
    explicit_photo_confirmations = db.scalar(
        query.with_only_columns(func.count(Hazard.id)).where(
            Hazard.classification.has(),
            # Historical top-choice agreements and explicit findings of any rank each count once per case.
            Hazard.ai_accepted.is_(True) | Hazard.events.any(HazardEvent.kind == "photo_check_confirmed"),
        )
    )
    rows = [h for h in rows if h.source_case_id is None]
    confirmed = [h for h in rows if h.status != Status.DRAFT]
    latencies = [h.ai_latency_ms for h in rows if h.ai_latency_ms is not None and not h.ai_error]
    errors = sum(1 for h in rows if h.ai_error)
    judged = [h for h in confirmed if h.ai_accepted is not None and h.classification is None]
    comparisons = [(_acceptance_suggestion(h), h.category_code) for h in confirmed if h.classification is None]
    without_suggestion = sum(_acceptance_suggestion(h) is None for h in confirmed)
    acceptance = (sum(h.ai_accepted for h in judged) / len(judged)) if judged else None

    corrections = Counter((offer or "no PPE suggestion", chosen) for offer, chosen in comparisons if offer != chosen)
    by_model: dict[str, dict] = {}
    for h in rows:
        m = by_model.setdefault(h.ai_model, {"reports": 0, "accepted": 0, "judged": 0, "lat": []})
        m["reports"] += 1
        if h.ai_accepted is not None and h.classification is None:
            m["judged"] += 1
            m["accepted"] += int(h.ai_accepted)
        if h.ai_latency_ms is not None and not h.ai_error:
            m["lat"].append(h.ai_latency_ms)
    models = [
        {
            "model": k,
            "reports": v["reports"],
            "acceptance": v["accepted"] / v["judged"] if v["judged"] else None,
            "p95_ms": _pct(v["lat"], 95),
        }
        for k, v in sorted(by_model.items())
    ]

    if period:
        span = (until - since).days
        group = next(
            g
            for limit, g in ((7, "day"), (48, "week"), (186, "month"), (540, "quarter"), (float("inf"), "halfyear"))
            if span < limit
        )
        weeks = _monitoring_trend(judged, since, until, group)
    else:
        # The existing API also supplies an eight-week trend, independently of its rolling SLO window.
        from .reporting import offset, site_date

        today = site_date(now)
        monday = today - timedelta(days=today.weekday(), weeks=7)
        first = datetime.combine(monday, datetime.min.time()) - offset()
        recent = db.scalars(
            select(Hazard).where(
                Hazard.ai_accepted.is_not(None),
                ~Hazard.classification.has(),
                Hazard.source_case_id.is_(None),
                Hazard.created_at >= first,
                Hazard.created_at < until,
            )
        )
        group = "week"
        weeks = _monitoring_trend(recent, first, until, group)

    p95 = _pct(latencies, 95)
    err_rate = errors / len(rows) if rows else 0.0
    enough = len(judged) >= slo["min_reports_for_alert"]
    checks = [
        {
            "name": "AI latency p95",
            "target": f"≤ {slo['ai_latency_p95_ms'] / 1000:.0f} s",
            "value": None if p95 is None else f"{p95 / 1000:.2f} s",
            "ok": None if p95 is None else p95 <= slo["ai_latency_p95_ms"],
        },
        {
            "name": "AI error rate",
            "target": f"≤ {100 * slo['ai_error_rate_max']:.0f}%",
            "value": f"{100 * err_rate:.1f}%" if rows else None,
            "ok": (err_rate <= slo["ai_error_rate_max"]) if rows else None,
        },
        {
            "name": "Reporter acceptance",
            "target": f"≥ {100 * slo['ai_acceptance_min']:.0f}%",
            "value": None if acceptance is None else f"{100 * acceptance:.0f}%",
            "ok": None if acceptance is None or not enough else acceptance >= slo["ai_acceptance_min"],
        },
    ]
    return {
        "window_days": (period.end - period.start).days + 1 if period else slo["window_days"],
        "trend_group": group,
        "reports": len(rows),
        "confirmed": len(confirmed),
        "errors": errors,
        "acceptance": acceptance,
        "without_suggestion": without_suggestion,
        "explicit_photo_confirmations": explicit_photo_confirmations,
        "missed": _reviewed_misses(db, since, until),
        "latency": {"p50_ms": _pct(latencies, 50), "p95_ms": p95, "n": len(latencies)},
        "checks": checks,
        "models": models,
        "weeks": weeks,
        "corrections": [{"ai": a, "reporter": b, "n": n} for (a, b), n in corrections.most_common(8)],
    }


# ---------------------------------------------------------------- role home pages (Phase 3)

HIGH_LEVELS = ("High", "Extreme")
LEVEL_ORDER = {"Low": 1, "Moderate": 2, "High": 3, "Extreme": 4}


def _assigned_work(db: Session, user: User, active: list[Hazard]) -> list[Hazard]:
    """Current owned areas, original case assignees and explicitly delegated work."""
    from .work_models import PermanentAction

    actions = db.execute(
        select(PermanentAction.hazard_id, PermanentAction.owner_id).where(
            PermanentAction.completed_at.is_(None), PermanentAction.hazard_id.in_([h.id for h in active])
        )
    ).all()
    unfinished = {row.hazard_id for row in actions}
    delegated = {row.hazard_id for row in actions if row.owner_id == user.id}
    areas = {area.id for area in user.areas}
    return [
        h
        for h in active
        if h.id in delegated
        or (
            (h.status in AWAITING_ACTION or h.id in unfinished)
            and (h.area_id in areas or user.id in (h.assignee_id, h.action_owner_id))
        )
    ]


def action_cards(
    db: Session,
    user: User,
    now: datetime | None = None,
    *,
    active: list[Hazard] | None = None,
    owner_work: list[Hazard] | None = None,
) -> list[dict]:
    """'What needs my action now' (v1.7.0): three counts per role, each linking to the list behind it."""
    now = now or utcnow()
    confirmed = active if active is not None else list(db.scalars(select(Hazard).where(Hazard.status.in_(ACTIVE))))
    late = [h for h in confirmed if h.status in AWAITING_ACTION and h.due_at and h.due_at < now]
    pending = [h for h in confirmed if h.status == Status.PENDING_VERIFICATION]

    def card(n: int, title: str, desc: str, href: str, tone: str = "") -> dict:
        return {"n": n, "title": title, "desc": desc, "href": href, "tone": tone if n else ""}

    if user.role == Role.REPORTER:
        drafts = db.scalars(select(Hazard).where(Hazard.reporter_id == user.id, Hazard.status == Status.DRAFT)).all()
        mine_pending = verifiable_case_ids(db, user, pending)
        mine_late = [h for h in late if h.reporter_id == user.id]
        return [
            card(len(drafts), "Reports to confirm", "Photo uploaded, not yet confirmed.", "/work#my-reports", "warn"),
            card(len(mine_pending), "Closures to check", "Your reports closed by the owner.", "/queue", "warn"),
            card(
                len(mine_late), "Your reports overdue", "Past target date with the owner.", "/work#my-reports", "danger"
            ),
        ]
    if user.role == Role.AREA_OWNER:
        mine = owner_work if owner_work is not None else _assigned_work(db, user, confirmed)
        return [
            card(len(mine), "My queue", "Plan or close these.", "/queue?focus=active", "warn"),
            card(
                sum(h in late for h in mine),
                "Overdue",
                "Past their target close date.",
                "/queue?focus=overdue",
                "danger",
            ),
            card(
                len(verifiable_case_ids(db, user, pending)),
                "Closures to verify",
                "Inspect repairs in your areas.",
                "/queue?focus=verification",
            ),
        ]
    if user.role == Role.SUPERVISOR:
        waiting = [h for h in confirmed if h.status in AWAITING_ACTION]
        return [
            card(len(waiting), "Awaiting action", "Open or planned, site-wide.", "/queue?focus=active", "warn"),
            card(len(late), "Overdue", "Past target date, site-wide.", "/queue?focus=overdue", "danger"),
            card(
                len(verifiable_case_ids(db, user, pending)),
                "To verify",
                "Closures waiting for your check.",
                "/queue?focus=verification",
                "warn",
            ),
        ]
    high = [h for h in confirmed if h.risk_level in HIGH_LEVELS]
    return [
        card(len(high), "Active High or Extreme", "Site-wide, any report date.", "/analysis#top-h", "danger"),
        card(len(late), "Overdue", "Past target date, site-wide.", "/analysis#od-h", "danger"),
        card(
            len(pending), "Awaiting verification", "Closed, not yet verified.", "/hazards?status=pending_verification"
        ),
    ]


def role_home(db: Session, user: User, now: datetime | None = None) -> dict:
    """What each role needs to act on first. Every list is computed on the server from the same data as the
    dashboard; nothing here is a rating of how safe an area is."""
    now = now or utcnow()
    active = list(db.scalars(select(Hazard).where(Hazard.status.in_(ACTIVE))))
    by_risk = sorted(active, key=lambda h: (-(h.risk_score or 0), h.due_at or datetime.max, h.id))
    mine_work = _assigned_work(db, user, by_risk)
    out: dict = {
        "role": user.role.value,
        "now": now,
        "outstanding": by_risk,
        "assigned_work": mine_work,
        "actions": action_cards(db, user, now, active=active, owner_work=mine_work),
    }
    verifiable = verifiable_case_ids(db, user, active) if user.role != Role.MANAGER else set()
    if user.role == Role.REPORTER:
        mine = db.scalars(
            select(Hazard).where(Hazard.reporter_id == user.id).order_by(Hazard.created_at.desc(), Hazard.id.desc())
        )
        out["my_reports"] = list(mine)
        out["to_verify"] = [h for h in active if h.id in verifiable]
    elif user.role == Role.AREA_OWNER:
        out["today"] = my_areas_today(db, user, now)
        out["my_work"] = mine_work
        out["to_verify"] = [h for h in by_risk if h.id in verifiable]
        out["due_soon"] = [h for h in out["my_work"] if h.due_at and h.due_at <= now + timedelta(days=3)]
        out["waiting_verification"] = [
            h
            for h in by_risk
            if h.status == Status.PENDING_VERIFICATION
            and h.id not in verifiable
            and (h.area.owner_id == user.id or h.closed_by_id == user.id)
        ]
    elif user.role == Role.SUPERVISOR:
        out["shift"] = shift_summary(db, user, now)
        out["to_verify"] = sorted(
            (h for h in active if h.id in verifiable),
            key=lambda h: h.closed_at or now,
        )
        out["urgent"] = [h for h in by_risk if h.risk_level in HIGH_LEVELS]
        out["escalated"] = sorted(
            (h for h in active if (h.escalation_level or 0) > 0), key=lambda h: -(h.escalation_level or 0)
        )
    else:  # manager
        # The confirmation transaction timestamps its alerts with confirmed_at.
        # Subsequent overdue reminders should never displace a newly reported incident.
        unread_at_confirmation = (
            select(Notification.id)
            .where(
                Notification.hazard_id == Hazard.id,
                Notification.created_at == Hazard.confirmed_at,
                Notification.user_id == user.id,
                Notification.read.is_(False),
            )
            .exists()
        )
        out["incident_alerts"] = list(
            db.scalars(
                select(Hazard)
                .where(Hazard.risk_level.in_(HIGH_LEVELS), unread_at_confirmation)
                .order_by(Hazard.confirmed_at.desc(), Hazard.id.desc())
                .limit(3)
            )
        )
        out["priorities"] = by_risk[:8]
        out["overdue"] = [h for h in by_risk if h.status in AWAITING_ACTION and h.due_at and h.due_at < now]
        out["closure"] = closure_performance(db, now)
        out["weeks"] = dashboard(db, now)["weeks"]
    return out


def shift_window(now: datetime) -> tuple[str, datetime]:
    """Current 12-hour shift (project setting): its name and its start in UTC."""
    from .settings import get_settings

    s = get_settings()
    offset = timedelta(hours=s.site_utc_offset_h)
    local = now + offset
    day_start = local.replace(hour=s.shift_start_hour % 24, minute=0, second=0, microsecond=0)
    if local < day_start:
        day_start -= timedelta(days=1)
    elapsed = local - day_start
    if elapsed < timedelta(hours=12):
        return "Day shift", day_start - offset
    return "Night shift", day_start + timedelta(hours=12) - offset


def local_midnight(now: datetime) -> datetime:
    """Start of the site's local day, in UTC."""
    from .settings import get_settings

    offset = timedelta(hours=get_settings().site_utc_offset_h)
    return (now + offset).replace(hour=0, minute=0, second=0, microsecond=0) - offset


def shift_summary(db: Session, user: User, now: datetime) -> dict:
    """Supervisor: what happened since the start of the current shift (counts, with the window stated)."""
    name, start = shift_window(now)
    confirmed = list(db.scalars(select(Hazard).where(Hazard.status != Status.DRAFT, Hazard.confirmed_at >= start)))
    verified = db.scalar(
        select(func.count()).select_from(HazardEvent).where(HazardEvent.kind == "verified", HazardEvent.at >= start)
    )
    alerts = db.scalar(
        select(func.count()).select_from(HazardEvent).where(HazardEvent.kind == "alerted", HazardEvent.at >= start)
    )
    waiting = db.scalar(select(func.count()).select_from(Hazard).where(Hazard.status == Status.PENDING_VERIFICATION))
    return {
        "name": name,
        "start": start,
        "reported": len(confirmed),
        "high": sum(1 for h in confirmed if h.risk_level in HIGH_LEVELS),
        "alerts": alerts or 0,
        "verified": verified or 0,
        "waiting": waiting or 0,
    }


def my_areas_today(db: Session, user: User, now: datetime) -> list[dict]:
    """Area Owner: per owned area, what happened today (local day) and what is due or overdue."""
    midnight = local_midnight(now)
    end_of_day = midnight + timedelta(days=1)
    rows = []
    for area in db.scalars(select(Area).where(Area.owner_id == user.id).order_by(Area.code)):
        active = [h for h in area.hazards if h.status in ACTIVE]
        rows.append(
            {
                "area": area,
                "new_today": sum(1 for h in area.hazards if h.status != Status.DRAFT and h.created_at >= midnight),
                "active": len(active),
                "overdue": sum(1 for h in active if h.status in AWAITING_ACTION and h.due_at and h.due_at < now),
                "due_today": sum(
                    1 for h in active if h.status in AWAITING_ACTION and h.due_at and now <= h.due_at < end_of_day
                ),
                "highest": max(active, key=lambda h: h.risk_score or 0).risk_level if active else None,
            }
        )
    return rows


def closure_performance(db: Session, now: datetime | None = None, window_days: int = 90) -> dict:
    """Verified closures in the window: how many, how many by their target date, median days to verified close."""
    now = now or utcnow()
    since = now - timedelta(days=window_days)
    done = [
        h
        for h in db.scalars(select(Hazard).where(Hazard.status == Status.CLOSED, Hazard.verified_at.is_not(None)))
        if h.verified_at >= since
    ]
    on_time = sum(1 for h in done if h.closed_at and h.due_at and h.closed_at <= h.due_at)
    days = [(h.verified_at - h.created_at).total_seconds() / 86400 for h in done]
    reopened = db.scalar(
        select(func.count()).select_from(HazardEvent).where(HazardEvent.kind == "reopened", HazardEvent.at >= since)
    )
    by_control = Counter(h.control_type for h in done)
    names = {code: c["name"] for code, c in risk.control_types().items()}
    control_share = [{"code": code, "name": name, "n": by_control.get(code, 0)} for code, name in names.items()] + [
        {"code": None, "name": "Not recorded (closed before v1.4.0)", "n": by_control.get(None, 0)}
    ]
    return {
        "window_days": window_days,
        "verified_closures": len(done),
        "by_control_type": control_share,  # denominator: verified_closures
        "on_time": on_time,
        "on_time_share": on_time / len(done) if done else None,
        "median_days_to_verified_close": round(median(days), 1) if days else None,
        "reopened": reopened,
    }


# ---------------------------------------------------------------- refinery plan view (Phase 3)

OVERLAYS = ("open_risk", "overdue", "reports")
WINDOWS = (30, 90, 180)


PIN_CLUSTER_RADIUS = 42  # image pixels on the 1672-wide Al Taweelah image (48 on the 1920-wide concept map)


def pin_groups(pool: list[Hazard]) -> list[list[Hazard]]:
    """Group nearby active cases within a unit. The highest-risk member anchors and colours each marker."""
    pinned = (h for h in pool if h.status in ACTIVE and h.x is not None and h.y is not None)
    groups: list[list[Hazard]] = []
    for hazard in sorted(pinned, key=lambda h: (-(h.risk_score or 0), h.id)):
        for group in groups:
            anchor = group[0]
            if (
                hazard.area_id == anchor.area_id
                and (hazard.x - anchor.x) ** 2 + (hazard.y - anchor.y) ** 2 <= PIN_CLUSTER_RADIUS**2
            ):
                group.append(hazard)
                break
        else:
            groups.append([hazard])
    return groups


def site_overview(
    db: Session,
    overlay: str = "open_risk",
    window_days: int = 90,
    min_level: str | None = None,
    now: datetime | None = None,
) -> dict:
    """Per-area values for the plan view. Each overlay states its calculation, time window and denominator.
    An area with nothing recorded is labelled as such – never as safe – and report volume is not shown as danger."""
    now = now or utcnow()
    overlay = overlay if overlay in OVERLAYS else "open_risk"
    window_days = window_days if window_days in WINDOWS else 90
    since = now - timedelta(days=window_days)
    floor = LEVEL_ORDER.get(min_level or "", 0)

    def level_ok(h: Hazard) -> bool:
        return LEVEL_ORDER.get(h.risk_level or "", 0) >= floor

    confirmed = [h for h in db.scalars(select(Hazard).where(Hazard.status != Status.DRAFT)) if level_ok(h)]
    if overlay == "open_risk":
        pool = [h for h in confirmed if h.status in ACTIVE and h.created_at >= since]
        value = lambda hs: sum(h.risk_score or 0 for h in hs)  # noqa: E731
        basis = (
            f"Sum of risk scores (consequence × likelihood) of active hazards – open, planned or awaiting "
            f"verification – reported in the last {window_days} days, per area."
        )
        empty = "No recorded hazards in this window"
        scale = "risk"
    elif overlay == "overdue":
        pool = [h for h in confirmed if h.status in AWAITING_ACTION and h.due_at and h.due_at < now]
        value = len
        basis = "Number of open or planned hazards past their target close date (any report date), per area."
        empty = "No overdue hazards"
        scale = "risk"
    else:
        pool = [h for h in confirmed if h.created_at >= since]
        value = len
        basis = (
            f"Number of confirmed reports in the last {window_days} days, per area. Report volume reflects how much "
            "people report – it is not a measure of danger."
        )
        empty = "No reports in this window"
        scale = "neutral"
    areas = list(db.scalars(select(Area).order_by(Area.id)))
    rows = []
    for a in areas:
        hs = [h for h in pool if h.area_id == a.id]
        v = value(hs)
        rows.append(
            {
                "code": a.code,
                "name": a.name,
                "x": a.x,
                "y": a.y,
                "w": a.w,
                "h": a.h,
                "value": v,
                "count": len(hs),
                "label": f"{v}" if v else empty,
            }
        )
    total = sum(r["value"] for r in rows)
    peak = max([r["value"] for r in rows] + [1])
    for r in rows:
        r["ratio"] = r["value"] / peak
    return {
        "overlay": overlay,
        "window_days": window_days,
        "min_level": min_level if floor else None,
        "basis": basis,
        "scale": scale,
        "areas": rows,
        "site_total": total,
        "hazards_counted": len(pool),
        "pin_groups": pin_groups(pool),
    }
