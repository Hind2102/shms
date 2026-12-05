"""Human decisions about related occurrences and the investigation they trigger."""

from datetime import datetime

from sqlalchemy import JSON, CheckConstraint, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


class OccurrenceLink(Base):
    __tablename__ = "occurrence_links"
    __table_args__ = (
        UniqueConstraint("left_id", "right_id", name="uq_occurrence_pair"),
        CheckConstraint("left_id < right_id", name="ck_occurrence_order"),
        CheckConstraint("decision IN ('same','repeat','rejected')", name="ck_occurrence_decision"),
        Index("ix_occurrence_right", "right_id"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    left_id: Mapped[int] = mapped_column(ForeignKey("hazards.id"))
    right_id: Mapped[int] = mapped_column(ForeignKey("hazards.id"))
    decision: Mapped[str] = mapped_column(String(12))
    match_basis: Mapped[str] = mapped_column(String(24))
    reason: Mapped[str] = mapped_column(Text)
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime] = mapped_column(DateTime)


class Investigation(Base):
    __tablename__ = "investigations"
    __table_args__ = (
        CheckConstraint("status IN ('open','monitoring','closed','merged')", name="ck_investigation_status"),
        Index("ix_investigation_anchor", "hazard_id"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    hazard_id: Mapped[int] = mapped_column(ForeignKey("hazards.id"))
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    trigger_snapshot: Mapped[dict] = mapped_column(JSON)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    due_at: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(12))
    revision: Mapped[int] = mapped_column(default=0)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)
    merged_into_id: Mapped[int | None] = mapped_column(ForeignKey("investigations.id"))
    history: Mapped[list["InvestigationRevision"]] = relationship(order_by="InvestigationRevision.revision")


class InvestigationRevision(Base):
    __tablename__ = "investigation_revisions"
    __table_args__ = (UniqueConstraint("investigation_id", "revision", name="uq_investigation_revision"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    investigation_id: Mapped[int] = mapped_column(ForeignKey("investigations.id"))
    revision: Mapped[int]
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    at: Mapped[datetime] = mapped_column(DateTime)
    record: Mapped[dict] = mapped_column(JSON)
