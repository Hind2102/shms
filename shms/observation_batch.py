"""Validate human decisions and confirm one independently managed hazard for each observation."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import check_execution, photo_feedback, report_context, services
from . import observation_taxonomy as taxonomy
from .models import Hazard, Status, User, utcnow
from .observation_models import CaseClassification, DescriptionRun, ObservationSubmission

Short = Annotated[str, Field(max_length=160, min_length=1)]
Code = Annotated[str, Field(max_length=50, min_length=1)]
Text = Annotated[str, Field(max_length=4000)]
Level = Annotated[int, Field(ge=1, le=5)]


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Source(StrictInput):
    run_id: int = Field(gt=0, le=2**63 - 1, strict=True)
    index: int = Field(ge=0, lt=12, strict=True)

    def key(self):
        return self.run_id, self.index


class Decision(Source):
    decision: Literal["confirmed", "edited", "dismissed", "combined", "split"]
    reviewed_description: Text | None = None
    reviewed_current_text: bool = Field(default=False, strict=True)


class ActionFields(StrictInput):
    consequence: Level
    likelihood: Level
    assessment_note: Text
    action_path: Literal["none", "temporary", "corrected"]
    closure_action: Text = ""
    control_type: Code | None = None
    residual_consequence: Level | None = None
    residual_likelihood: Level | None = None
    residual_assessment_note: Text = ""
    cause_note: Text = ""
    source_action: Text = ""
    closure_evidence_note: Text = ""
    immediate_action: Text = ""
    no_safe_action_reason: Text = ""
    implemented_by: Annotated[str, Field(max_length=150)] = ""
    implemented_at: datetime | None = None
    temporary_consequence: Level | None = None
    temporary_likelihood: Level | None = None
    review_at: datetime | None = None
    expires_at: datetime | None = None

    @field_validator(
        "consequence",
        "likelihood",
        "residual_consequence",
        "residual_likelihood",
        "temporary_consequence",
        "temporary_likelihood",
        mode="before",
    )
    @classmethod
    def whole_level(cls, value):
        if isinstance(value, (bool, float)):
            raise ValueError("Choose a whole risk level from 1 to 5.")
        return value

    def confirmation(self, code: str, description: str, photo: str | None):
        fields = self.model_dump(include={"consequence", "likelihood", "assessment_note"})
        if self.action_path == "corrected":
            fields.update(
                self.model_dump(
                    include={
                        "closure_action",
                        "control_type",
                        "residual_consequence",
                        "residual_likelihood",
                        "residual_assessment_note",
                        "cause_note",
                        "source_action",
                        "closure_evidence_note",
                    }
                )
            )
        elif self.action_path == "temporary":
            fields.update(
                self.model_dump(
                    include={
                        "immediate_action",
                        "implemented_by",
                        "implemented_at",
                        "temporary_consequence",
                        "temporary_likelihood",
                        "review_at",
                        "expires_at",
                    }
                )
            )
        else:
            fields["no_safe_action_reason"] = self.no_safe_action_reason
        return services.Confirmation(
            code,
            **fields,
            description=description,
            fixed_on_spot=self.action_path == "corrected",
            closure_photo_path=photo,
        )


class Observation(StrictInput):
    title: Short
    group: Literal["act", "condition"]
    category: Code
    subtype: Code | None = None
    tags: list[Code] = Field(default_factory=list, max_length=8)
    sources: list[Source] = Field(default_factory=list, max_length=96)
    fields: ActionFields
    photo_confirmation: Code | None = None
    evidence_field: Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,79}$")] | None = None


class Batch(StrictInput):
    workflow_revision: int = Field(ge=0, le=2**31 - 1)
    description: Text
    observations: list[Observation] = Field(min_length=1, max_length=12)
    decisions: list[Decision] = Field(max_length=96)


def parse_batch(revision, description, observations, decisions) -> Batch:
    if len(observations) > 220_000 or len(decisions) > 430_000:
        raise services.WorkflowError("Too many observations or review decisions for one submission.")
    try:
        batch = Batch(
            workflow_revision=revision,
            description=description,
            observations=json.loads(observations),
            decisions=json.loads(decisions),
        )
    except ValidationError as exc:
        problem = exc.errors(include_input=False)[0]
        label = " / ".join(str(x) for x in problem["loc"])
        raise services.WorkflowError(f"Check {label}: {problem['msg']}") from exc
    except (ValueError, RecursionError) as exc:
        raise services.WorkflowError("Could not read the observation cards.") from exc
    titles = set()
    for case in batch.observations:
        try:
            taxonomy.validate_choice(case.group, case.category, case.subtype)
        except ValueError as exc:
            raise services.WorkflowError(str(exc)) from exc
        if (
            case.category in case.tags
            or set(case.tags) - taxonomy.by_id().keys()
            or len(set(case.tags)) != len(case.tags)
        ):
            raise services.WorkflowError("Choose distinct secondary categories from the reporting taxonomy.")
        title = " ".join(case.title.casefold().split())
        if not title or title in titles:
            raise services.WorkflowError(
                "Give distinct observations separate descriptive titles, or combine duplicate cards."
            )
        titles.add(title)
        if case.evidence_field and case.fields.action_path != "corrected":
            raise services.WorkflowError("Attach completion evidence only to a completed correction.")
    return batch


def runs_for(db, draft_id):
    return list(
        db.scalars(select(DescriptionRun).where(DescriptionRun.draft_id == draft_id).order_by(DescriptionRun.id))
    )


def validate_decisions(batch: Batch, runs: list[DescriptionRun]):
    originals = {(run.id, i): (run, proposal) for run in runs for i, proposal in enumerate(run.observations)}
    decisions = {choice.key(): choice for choice in batch.decisions}
    if len(decisions) != len(batch.decisions) or decisions.keys() != originals.keys():
        raise services.WorkflowError("Review or dismiss every original suggestion for this submission.")
    links = defaultdict(list)
    for case in batch.observations:
        seen = set()
        for src in case.sources:
            if src.key() in seen or src.key() not in originals:
                raise services.WorkflowError("A card references an unknown or duplicate suggestion.")
            seen.add(src.key())
            links[src.key()].append(case)
    for key, choice in decisions.items():
        run, proposed = originals[key]
        cards = links[key]
        if run.description != batch.description and not (
            choice.reviewed_current_text or choice.reviewed_description == batch.description
        ):
            raise services.WorkflowError("The description changed. Review each previous suggestion again.")
        if choice.decision == "dismissed" and not cards:
            continue
        if not cards or choice.decision == "dismissed":
            raise services.WorkflowError("The review decision does not match the submitted cards.")
        if len(cards) > 1:
            if choice.decision != "split":
                raise services.WorkflowError("Explicitly split a suggestion before using it for several cases.")
        elif choice.decision == "split" or (choice.decision == "combined") != (len(cards[0].sources) > 1):
            raise services.WorkflowError("Check the split or combined observation decision.")
        if choice.decision == "confirmed":
            case = cards[0]
            if (
                any(getattr(case, k) != proposed.get(k) for k in ("group", "category", "subtype", "title"))
                or set(case.tags) != set(proposed.get("tags", []))
                or proposed["quote"] not in batch.description
            ):
                raise services.WorkflowError("Record a changed suggestion as edited before confirming it.")


def fingerprint(batch, context, evidence):
    data = {"schema": 1, "batch": batch.model_dump(mode="json"), "context": context, "evidence": evidence}
    return hashlib.sha256(
        json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def confirm_batch(
    db: Session, draft: Hazard, actor: User, batch: Batch, context: dict, digest: str, photos: dict
) -> list[int]:
    receipt = db.get(ObservationSubmission, draft.id)
    if receipt is not None:
        if receipt.fingerprint != digest:
            raise services.WorkflowConflict("A different set of observations was already submitted. Reload the case.")
        return receipt.case_ids
    if draft.status != Status.DRAFT:
        raise services.WorkflowConflict("This report has already been submitted. Reload the case.")
    services.check_request_revision(draft, batch.workflow_revision)
    services._claim_transition(db, draft)
    validate_decisions(batch, runs_for(db, draft.id))
    report_context.update_draft(db, draft, actor, **context)
    photo_choices = [item for item in batch.observations if item.photo_confirmation]
    offer = draft.initial_suggestion or {}
    available = set(check_execution.offered_ppe(draft))
    for item in photo_choices:
        code = taxonomy.storage_code(item.group, item.category, item.subtype)
        if item.photo_confirmation != code or code not in available:
            raise services.WorkflowError("The original photo suggestion does not match this choice or current area.")
        available.remove(code)
    receipt = ObservationSubmission(
        draft_id=draft.id,
        actor_id=actor.id,
        confirmed_at=utcnow(),
        fingerprint=digest,
        description=batch.description,
        decisions=[d.model_dump() for d in batch.decisions],
        case_ids=[],
    )
    db.add(receipt)
    db.flush()
    # Prepare siblings before the first confirmation changes status, photo eligibility or owner routing.
    cases = [draft]
    for index in range(1, len(batch.observations)):
        identity = hashlib.sha256(f"batch/{draft.id}/{index}/{digest}".encode()).hexdigest()
        case = report_context.shared_draft(draft, actor, identity, identity)
        if batch.observations[index].photo_confirmation:
            # The reporter saw this same shared photo check. Set it before the immutable intake is inserted.
            case.initial_suggestion = dict(offer)
            case.ai_top_code = draft.ai_top_code
        db.add(case)
        services._event(db, case, actor, "reported", f"Shared intake from case #{draft.id}.")
        cases.append(case)
    db.flush()
    for case, item in zip(cases, batch.observations, strict=True):
        code = taxonomy.storage_code(item.group, item.category, item.subtype)
        if item.photo_confirmation:
            services._event(
                db,
                case,
                actor,
                "photo_check_confirmed",
                f"Reporter explicitly confirmed the displayed photo check: {code}.",
            )
        services.confirm(
            db,
            case,
            actor,
            item.fields.confirmation(code, batch.description, photos.get(item.evidence_field)),
            field_submission=True,
            compare_photo=bool(item.photo_confirmation and item.photo_confirmation == offer.get("code")),
            defer_outbox=True,
        )
        if item.photo_confirmation and item.photo_confirmation != offer.get("code"):
            # A second-ranked finding has its own label and leaves top-suggestion acceptance unknown.
            photo_feedback.capture_confirmation(db, case, actor)
        case.classification = CaseClassification(
            submission_id=draft.id,
            taxonomy_version=taxonomy.VERSION,
            group_code=item.group,
            category=item.category,
            subtype=item.subtype,
            title=item.title,
            tags=item.tags,
            sources=[source.model_dump() for source in item.sources],
        )
        services._event(
            db,
            case,
            actor,
            "observation_classified",
            f"Reporter confirmed {taxonomy.display_choice(item.category, item.subtype)}. Submission #{draft.id}.",
        )
    receipt.case_ids = [case.id for case in cases]
    db.flush()
    return receipt.case_ids
