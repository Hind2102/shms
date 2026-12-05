"""Additive evidence: immutable text-model proposals, human case labels and submission receipts."""

from datetime import datetime

from sqlalchemy import JSON, CheckConstraint, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class DescriptionRun(Base):
    __tablename__ = "description_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    draft_id: Mapped[int] = mapped_column(ForeignKey("hazards.id"), index=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime]
    model: Mapped[str] = mapped_column(String(160))
    prompt_version: Mapped[str] = mapped_column(String(60))
    taxonomy_version: Mapped[str] = mapped_column(String(60))
    description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32))
    observations: Mapped[list] = mapped_column(JSON)


class ObservationSubmission(Base):
    __tablename__ = "observation_submissions"
    draft_id: Mapped[int] = mapped_column(ForeignKey("hazards.id"), primary_key=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    confirmed_at: Mapped[datetime]
    fingerprint: Mapped[str] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(Text)
    decisions: Mapped[list] = mapped_column(JSON)
    case_ids: Mapped[list] = mapped_column(JSON)


class CaseClassification(Base):
    __tablename__ = "case_classifications"
    __table_args__ = (CheckConstraint("group_code IN ('act','condition')", name="ck_classification_group"),)
    hazard_id: Mapped[int] = mapped_column(ForeignKey("hazards.id"), primary_key=True)
    submission_id: Mapped[int] = mapped_column(ForeignKey("observation_submissions.draft_id"), index=True)
    taxonomy_version: Mapped[str] = mapped_column(String(60))
    group_code: Mapped[str] = mapped_column(String(12))
    category: Mapped[str] = mapped_column(String(50))
    subtype: Mapped[str | None] = mapped_column(String(50))
    title: Mapped[str] = mapped_column(String(160))
    tags: Mapped[list] = mapped_column(JSON)
    sources: Mapped[list] = mapped_column(JSON)
