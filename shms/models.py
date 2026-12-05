"""ORM data model.

User ──< Area (owner)            User ──< Hazard (reporter / assignee / closer)
Area ──< Hazard ──< HazardEvent  (audit trail of every state change)
User ──< Notification >── Hazard (alerts for High / Extreme risk or consequence >= 4)
"""

from __future__ import annotations

import enum
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    and_,
    event,
    inspect,
)
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql.elements import ColumnElement

from .db import Base
from .observation_models import CaseClassification


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class Role(str, enum.Enum):
    REPORTER = "reporter"  # field operator, contractor or visitor
    AREA_OWNER = "area_owner"  # accountable for closing hazards in their areas
    SUPERVISOR = "supervisor"  # safety supervisor: alerted on High/Extreme or consequence >= 4; acts on any
    MANAGER = "manager"  # reports hazards and reads site-wide management views


class Status(str, enum.Enum):
    DRAFT = "draft"  # observation: photo uploaded and AI has run; reporter has not confirmed yet
    OPEN = "open"  # human-confirmed hazard, assigned to the Area Owner
    PLANNED = "planned"  # corrective action planned with an action owner and a deadline
    PENDING_VERIFICATION = "pending_verification"  # closed by the owner, waiting for an independent check
    CLOSED = "closed"  # closure independently verified


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    role: Mapped[Role] = mapped_column(Enum(Role))
    email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    employee_id: Mapped[str | None] = mapped_column(String(32), unique=True, index=True, nullable=True)
    principal_plant: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Sign-in name and scrypt password hash (shms/auth.py). A user without a hash cannot sign in.
    username: Mapped[str | None] = mapped_column(String(50), unique=True, nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String(200), nullable=True)

    areas: Mapped[list[Area]] = relationship(back_populates="owner")


class Area(Base):
    __tablename__ = "areas"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    required_ppe: Mapped[str] = mapped_column(Text, default="")  # comma-separated, shown to people entering
    # Hazard codes the AI checks in this area (the PPE this area requires), comma-separated
    ai_checks: Mapped[str] = mapped_column(Text, default="no_hard_hat,no_eye_protection,no_gloves")
    # Rectangle on the synthesized refinery layout (SVG user units, 1000 x 600 canvas)
    x: Mapped[int] = mapped_column(Integer, default=0)
    y: Mapped[int] = mapped_column(Integer, default=0)
    w: Mapped[int] = mapped_column(Integer, default=100)
    h: Mapped[int] = mapped_column(Integer, default=100)

    owner: Mapped[User] = relationship(back_populates="areas")
    hazards: Mapped[list[Hazard]] = relationship(back_populates="area")

    @property
    def ppe_list(self) -> list[str]:
        return [p.strip() for p in self.required_ppe.split(",") if p.strip()]

    @property
    def unchecked_ppe(self) -> list[str]:
        """Required PPE items that no released AI check covers (the AI checks presence, not the type of PPE)."""
        covered = {
            "no_hard_hat": ("hard hat", "helmet"),
            "no_eye_protection": ("glasses", "goggles", "face shield", "visor"),
            "no_gloves": ("glove",),
        }
        words = [w for code in self.check_codes for w in covered.get(code, ())]
        return [p for p in self.ppe_list if not any(w in p.lower() for w in words)]

    @property
    def report_codes(self) -> list[str]:
        """Hazard types a reporter may choose here: physical conditions plus released area PPE."""
        from . import taxonomy

        # People may report required PPE even when the AI is unavailable or unvalidated.
        required = {c.strip() for c in self.ai_checks.split(",")}
        return taxonomy.manual_codes() + [c for c in taxonomy.ai_codes() if c in required]

    @property
    def check_codes(self) -> list[str]:
        """PPE this area requires that the AI is released to check (area rule ∩ release gate)."""
        from . import taxonomy

        enabled = set(taxonomy.enabled_codes())
        return [c.strip() for c in self.ai_checks.split(",") if c.strip() in enabled]


class Hazard(Base):
    __tablename__ = "hazards"
    # Integrity rules live in the database too, so no program (app, script, import) can store invalid values.
    __table_args__ = (
        CheckConstraint("consequence IS NULL OR consequence BETWEEN 1 AND 5", name="ck_consequence_1_5"),
        CheckConstraint("likelihood IS NULL OR likelihood BETWEEN 1 AND 5", name="ck_likelihood_1_5"),
        CheckConstraint("risk_score IS NULL OR risk_score BETWEEN 1 AND 25", name="ck_risk_1_25"),
        CheckConstraint("status != 'CLOSED' OR closure_action IS NOT NULL", name="ck_closed_has_action"),
        CheckConstraint("status != 'PENDING_VERIFICATION' OR closure_action IS NOT NULL", name="ck_pending_has_action"),
        CheckConstraint("(x IS NULL) = (y IS NULL)", name="ck_hazard_pin_pair"),
        CheckConstraint(
            "control_type IS NULL OR control_type IN ('elimination','substitution','engineering','procedural','ppe')",
            name="ck_control_type",
        ),
        CheckConstraint(
            "residual_consequence IS NULL OR residual_consequence BETWEEN 1 AND 5", name="ck_residual_consequence_1_5"
        ),
        CheckConstraint(
            "residual_likelihood IS NULL OR residual_likelihood BETWEEN 1 AND 5", name="ck_residual_likelihood_1_5"
        ),
        UniqueConstraint("reporter_id", "idem_key", name="uq_reporter_idem_key"),
        # Indexes match the hot queries: likelihood look-up, dashboard / register filters.
        Index("ix_hazard_area_cat_time", "area_id", "category_code", "created_at"),
        Index("ix_hazard_status", "status"),
        Index("ix_hazard_created", "created_at"),
        Index("ix_hazard_equipment", "equipment_id", "created_at"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    # Idempotency key sent by the client: a double-tap or retry on poor site Wi-Fi returns the same report.
    idem_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    classification: Mapped[CaseClassification | None] = relationship(lazy="selectin")
    intake_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    intake_context: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    photo_exception_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    photo_follow_up: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_case_id: Mapped[int | None] = mapped_column(ForeignKey("hazards.id"), nullable=True, index=True)
    no_safe_action_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    residual_assessment_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    # NULL means no intake evidence exists. A recorded code of None means no preselection.
    initial_suggestion: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    area_id: Mapped[int] = mapped_column(ForeignKey("areas.id"))
    equipment_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    observed_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    observation_source: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Optional reporter-selected point in the illustrative site plan's SVG coordinates.
    x: Mapped[int | None] = mapped_column(Integer, nullable=True)
    y: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reporter_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    status: Mapped[Status] = mapped_column(Enum(Status), default=Status.DRAFT)
    workflow_revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    photo_captured_at: Mapped[str | None] = mapped_column(String(32), nullable=True)
    photo_latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    photo_longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Report location (not the illustrative map pin): photo EXIF GPS when present, else the reporter's device
    # position from the browser, else none. The source is always stored with it.
    location_latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    location_longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    location_accuracy_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    location_source: Mapped[str] = mapped_column(String(8), default="none", server_default="none")
    photo_path: Mapped[str | None] = mapped_column(String(300), nullable=True)
    description: Mapped[str] = mapped_column(Text, default="")

    # What the AI suggested, and whether the reporter kept it (traceability)
    ai_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    ai_suggestions: Mapped[str] = mapped_column(Text, default="[]")  # JSON list
    ai_top_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    ai_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_accepted: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    feedback_execution: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Confirmed classification and risk
    category_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    consequence: Mapped[int | None] = mapped_column(Integer, nullable=True)
    likelihood: Mapped[int | None] = mapped_column(Integer, nullable=True)
    risk_basis: Mapped[str] = mapped_column(String(24), default="legacy_history", server_default="legacy_history")
    assessment_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    risk_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    risk_level: Mapped[str | None] = mapped_column(String(20), nullable=True)
    due_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Routing and closure
    assignee_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    planned_action: Mapped[str | None] = mapped_column(Text, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    closed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    closure_action: Mapped[str | None] = mapped_column(Text, nullable=True)
    closure_photo_path: Mapped[str | None] = mapped_column(String(300), nullable=True)
    closed_on_spot: Mapped[bool] = mapped_column(Boolean, default=False)
    # ADOSH-SF Sec. 5.3.4(c) hierarchy of controls and Appendix 2 residual risk, chosen by the closer.
    # NULL on closures recorded before v1.4.0 ("not recorded"); never back-filled.
    control_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    residual_consequence: Mapped[int | None] = mapped_column(Integer, nullable=True)
    residual_likelihood: Mapped[int | None] = mapped_column(Integer, nullable=True)
    immediate_action: Mapped[str | None] = mapped_column(Text, nullable=True)
    cause_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_action: Mapped[str | None] = mapped_column(Text, nullable=True)
    closure_evidence_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    residual_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    residual_level: Mapped[str | None] = mapped_column(String(20), nullable=True)

    # Action plan and independent verification of the closure
    action_owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action_due_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    verified_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    # Overdue escalation: 0 = none, 1 = supervisors notified, 2 = managers notified (see shms/escalate.py)
    escalation_level: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    area: Mapped[Area] = relationship(back_populates="hazards")
    reporter: Mapped[User] = relationship(foreign_keys=[reporter_id])
    assignee: Mapped[User | None] = relationship(foreign_keys=[assignee_id])
    closed_by: Mapped[User | None] = relationship(foreign_keys=[closed_by_id])
    action_owner: Mapped[User | None] = relationship(foreign_keys=[action_owner_id])
    verified_by: Mapped[User | None] = relationship(foreign_keys=[verified_by_id])
    events: Mapped[list[HazardEvent]] = relationship(
        back_populates="hazard", order_by="HazardEvent.at", cascade="all, delete-orphan"
    )
    photo_feedback: Mapped[list[PhotoFeedback]] = relationship(
        back_populates="hazard", order_by="PhotoFeedback.category"
    )

    @hybrid_property
    def independently_verified(self) -> bool:
        """The current closure identifies two different people and a verification time."""
        return (
            self.status == Status.CLOSED
            and self.verified_at is not None
            and self.closed_by_id is not None
            and self.verified_by_id is not None
            and self.verified_by_id != self.closed_by_id
        )

    @independently_verified.expression
    def independently_verified(cls) -> ColumnElement[bool]:
        return and_(
            cls.status == Status.CLOSED,
            cls.verified_at.is_not(None),
            cls.closed_by_id.is_not(None),
            cls.verified_by_id.is_not(None),
            cls.verified_by_id != cls.closed_by_id,
        )


@event.listens_for(Hazard, "before_update")
def _keep_intake_evidence(_mapper, _connection, hazard: Hazard) -> None:
    attrs = inspect(hazard).attrs
    frozen = (
        "intake_fingerprint",
        "initial_suggestion",
        "intake_context",
        "source_case_id",
        "photo_exception_reason",
        "photo_follow_up",
    )
    if any(attrs[key].history.has_changes() for key in frozen):
        raise ValueError("Original intake evidence cannot be changed.")


class PhotoFeedback(Base):
    """An operator's original answer to one visual question about one report photo."""

    __tablename__ = "photo_feedback"
    __table_args__ = (
        UniqueConstraint("hazard_id", "category", name="uq_feedback_report_category"),
        CheckConstraint(
            "category IN ('no_hard_hat','no_eye_protection','no_gloves','floor_liquid','walkway_obstruction')",
            name="ck_feedback_category",
        ),
        CheckConstraint("proposed_label IN ('yes','no','uncertain','not_assessable')", name="ck_feedback_proposal"),
        CheckConstraint("provenance IN ('real','synthetic','unknown')", name="ck_feedback_provenance"),
        CheckConstraint(
            "(status = 'pending' AND revision = 0) OR (status IN ('approved','rejected') AND revision > 0)",
            name="ck_feedback_status_revision",
        ),
        Index("ix_feedback_status", "status"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    hazard_id: Mapped[int] = mapped_column(ForeignKey("hazards.id"))
    category: Mapped[str] = mapped_column(String(40))
    proposed_label: Mapped[str] = mapped_column(String(20))
    proposal_source: Mapped[str] = mapped_column(String(20))
    proposer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    proposed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    photo_path: Mapped[str] = mapped_column(String(300))
    image_sha256: Mapped[str] = mapped_column(String(64))
    provenance: Mapped[str] = mapped_column(String(16))
    source_context: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(12), default="pending")
    revision: Mapped[int] = mapped_column(Integer, default=0)

    hazard: Mapped[Hazard] = relationship(back_populates="photo_feedback")
    proposer: Mapped[User] = relationship()
    decisions: Mapped[list[PhotoFeedbackDecision]] = relationship(
        back_populates="feedback", order_by="PhotoFeedbackDecision.revision"
    )


class PhotoFeedbackDecision(Base):
    """One supervisor decision. Corrections and withdrawals append a new revision."""

    __tablename__ = "photo_feedback_decisions"
    __table_args__ = (
        UniqueConstraint("feedback_id", "revision", name="uq_feedback_decision_revision"),
        CheckConstraint("revision > 0", name="ck_feedback_decision_revision"),
        CheckConstraint(
            "(status = 'rejected' AND label IS NULL) OR "
            "(status = 'approved' AND label IS NOT NULL AND label IN ('yes','no','uncertain','not_assessable'))",
            name="ck_feedback_decision_label",
        ),
        CheckConstraint("provenance IN ('real','synthetic','unknown')", name="ck_feedback_decision_provenance"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    feedback_id: Mapped[int] = mapped_column(ForeignKey("photo_feedback.id"))
    revision: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12))
    label: Mapped[str | None] = mapped_column(String(20))
    notes: Mapped[str] = mapped_column(Text, default="")
    auditor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    provenance: Mapped[str] = mapped_column(String(16))

    feedback: Mapped[PhotoFeedback] = relationship(back_populates="decisions")
    auditor: Mapped[User] = relationship()


@event.listens_for(PhotoFeedback, "before_update")
@event.listens_for(PhotoFeedbackDecision, "before_update")
def _keep_original_photo_record(_mapper, _connection, record: PhotoFeedback | PhotoFeedbackDecision) -> None:
    # The review service advances only status/revision with one conditional UPDATE. Adding a child decision
    # can mark a collection dirty; only changes to persisted fields constitute an edit of the original record.
    state = inspect(record)
    if any(state.attrs[column.key].history.has_changes() for column in state.mapper.column_attrs):
        raise ValueError("Photo feedback records are immutable. Append a review decision instead.")


@event.listens_for(PhotoFeedback, "before_delete")
@event.listens_for(PhotoFeedbackDecision, "before_delete")
def _keep_photo_history(_mapper, _connection, _record: PhotoFeedback | PhotoFeedbackDecision) -> None:
    raise ValueError("Photo feedback records are immutable. Reject a sample to withdraw it.")


class HazardEvent(Base):
    """Append-only audit trail: who did what to a hazard, and when."""

    __tablename__ = "hazard_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    hazard_id: Mapped[int] = mapped_column(ForeignKey("hazards.id"))
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(30))  # reported, confirmed, assigned, planned, closed, verified, ...
    note: Mapped[str] = mapped_column(Text, default="")
    evidence_photo_path: Mapped[str | None] = mapped_column(String(300), nullable=True, index=True)
    # Set for every status change (state-machine transition); empty for events that do not change status.
    from_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    to_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    hazard: Mapped[Hazard] = relationship(back_populates="events")
    actor: Mapped[User] = relationship()


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    hazard_id: Mapped[int] = mapped_column(ForeignKey("hazards.id"))
    message: Mapped[str] = mapped_column(Text)
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    hazard: Mapped[Hazard] = relationship()


class ApiToken(Base):
    """Per-user token for the JSON API. Only the SHA-256 of the token is stored; the token is shown once."""

    __tablename__ = "api_tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    label: Mapped[str] = mapped_column(String(100), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    user: Mapped[User] = relationship()
