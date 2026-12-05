"""Recorded temporary controls, decision history and separately accountable permanent work."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, UniqueConstraint, func, or_, select
from sqlalchemy.orm import Mapped, column_property, mapped_column, relationship

from . import risk
from .db import Base
from .models import HazardEvent, User


class TemporaryControl(Base):
    __tablename__ = "temporary_controls"
    __table_args__ = (
        CheckConstraint(
            "residual_consequence BETWEEN 1 AND 5 AND residual_likelihood BETWEEN 1 AND 5", name="ck_temp_risk"
        ),
        CheckConstraint(
            "implemented_at <= recorded_at AND recorded_at < review_at AND review_at <= expires_at",
            name="ck_temp_dates",
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    hazard_id: Mapped[int] = mapped_column(ForeignKey("hazards.id"), index=True)
    hazard_addressed: Mapped[str] = mapped_column(Text)
    measure: Mapped[str] = mapped_column(Text)
    implemented_by: Mapped[str] = mapped_column(String(150))
    implemented_at: Mapped[datetime] = mapped_column(DateTime)
    recorder_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    recorded_at: Mapped[datetime] = mapped_column(DateTime)
    residual_consequence: Mapped[int]
    residual_likelihood: Mapped[int]
    review_at: Mapped[datetime] = mapped_column(DateTime)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    supersedes_id: Mapped[int | None] = mapped_column(ForeignKey("temporary_controls.id"), unique=True)
    replaced_at: Mapped[datetime | None] = mapped_column(DateTime)
    review_alerted_at: Mapped[datetime | None] = mapped_column(DateTime)
    expiry_alerted_at: Mapped[datetime | None] = mapped_column(DateTime)

    # Verification retires outstanding temporary measures. A later reopening never revives their approval.
    ended_by_verification_at: Mapped[datetime | None] = column_property(
        select(func.min(HazardEvent.at))
        .where(
            HazardEvent.hazard_id == hazard_id,
            HazardEvent.kind == "verified",
            HazardEvent.at >= recorded_at,
            or_(replaced_at.is_(None), HazardEvent.at <= replaced_at),
        )
        .correlate_except(HazardEvent)
        .scalar_subquery()
    )

    recorder: Mapped[User] = relationship()
    decisions: Mapped[list[ControlDecision]] = relationship(order_by="ControlDecision.id", back_populates="control")

    @property
    def decision(self) -> str:
        return self.decisions[-1].decision if self.decisions else "awaiting_review"

    @property
    def residual_risk(self) -> risk.RiskResult:
        return risk.score(self.residual_consequence, self.residual_likelihood)


class ControlDecision(Base):
    __tablename__ = "control_decisions"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('accepted','accepted_with_conditions','rejected','needs_information')",
            name="ck_temp_decision",
        ),
        CheckConstraint(
            "decision != 'accepted_with_conditions' OR length(trim(conditions)) > 0", name="ck_temp_conditions"
        ),
        UniqueConstraint("control_id", "revision", name="uq_control_decision_revision"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    control_id: Mapped[int] = mapped_column(ForeignKey("temporary_controls.id"))
    revision: Mapped[int]
    reviewer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime] = mapped_column(DateTime)
    decision: Mapped[str] = mapped_column(String(28))
    reason: Mapped[str] = mapped_column(Text)
    conditions: Mapped[str] = mapped_column(Text)

    control: Mapped[TemporaryControl] = relationship(back_populates="decisions")
    reviewer: Mapped[User] = relationship()


class PermanentAction(Base):
    __tablename__ = "permanent_actions"
    __table_args__ = (
        CheckConstraint("created_at < due_at", name="ck_action_due"),
        CheckConstraint(
            "(completed_at IS NULL AND completed_by_id IS NULL AND evidence IS NULL) OR (completed_at IS NOT NULL AND completed_by_id IS NOT NULL AND evidence IS NOT NULL AND length(trim(evidence)) > 0)",
            name="ck_action_completion",
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    hazard_id: Mapped[int] = mapped_column(ForeignKey("hazards.id"), index=True)
    description: Mapped[str] = mapped_column(Text)
    creator_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    due_at: Mapped[datetime] = mapped_column(DateTime)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)
    completed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    evidence: Mapped[str | None] = mapped_column(Text)
    overdue_alerted_at: Mapped[datetime | None] = mapped_column(DateTime)

    owner: Mapped[User] = relationship(foreign_keys=[owner_id])
    completed_by: Mapped[User | None] = relationship(foreign_keys=[completed_by_id])

    @property
    def status(self) -> str:
        if self.completed_at:
            return "completed"
        return "in_progress" if self.started_at else "assigned"
