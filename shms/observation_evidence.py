"""Read-only, case-scoped provenance for operator-reviewed text suggestions."""

from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session, load_only

from .models import Hazard
from .observation_models import DescriptionRun, ObservationSubmission


def read_runs(db: Session, draft_ids: list[int]) -> dict[int, list[DescriptionRun]]:
    """Bulk lookup for exports. The complete original descriptions are unnecessary for these views."""
    result = defaultdict(list)
    for start in range(0, len(draft_ids), 400):
        query = (
            select(DescriptionRun)
            .where(DescriptionRun.draft_id.in_(draft_ids[start : start + 400]))
            .options(
                load_only(
                    DescriptionRun.id,
                    DescriptionRun.draft_id,
                    DescriptionRun.model,
                    DescriptionRun.prompt_version,
                    DescriptionRun.taxonomy_version,
                    DescriptionRun.created_at,
                    DescriptionRun.observations,
                    DescriptionRun.status,
                )
            )
            .order_by(DescriptionRun.id)
        )
        for run in db.scalars(query):
            result[run.draft_id].append(run)
    return result


def _entry(run: DescriptionRun, index: int, proposal: dict, decision: str | None) -> dict:
    return {
        "run_id": run.id,
        "proposal_index": index,
        "proposed_at_utc": run.created_at.isoformat(),
        "proposal": {k: proposal.get(k) for k in ("title", "group", "category", "subtype", "tags", "quote")},
        "decision": decision,
        "model": run.model,
        "prompt": run.prompt_version,
        "taxonomy_version": run.taxonomy_version,
    }


def for_case(
    db: Session, hazard: Hazard, *, include_shared_dismissals: bool = False, runs: list[DescriptionRun] | None = None
) -> dict | None:
    classification = hazard.classification
    draft_id = classification.submission_id if classification else hazard.id
    if runs is None:
        runs = read_runs(db, [draft_id]).get(draft_id, [])
    if classification is None:
        if not runs:
            return None
        confirmation = next((event for event in hazard.events if event.kind == "confirmed"), None)
        return {
            "mode": "single_case",
            "submission_id": draft_id,
            "case_count": 1,
            "reviewer_id": None,
            "confirmed_by_id": confirmation.actor_id if confirmation else None,
            "confirmed_at_utc": hazard.confirmed_at.isoformat() if hazard.confirmed_at else None,
            "evidence": [
                _entry(run, index, proposal, "unreviewed")
                for run in runs
                for index, proposal in enumerate(run.observations)
            ],
        }
    receipt = db.get(ObservationSubmission, draft_id)
    if receipt is None:
        return None
    decisions = {(d["run_id"], d["index"]): d["decision"] for d in receipt.decisions}
    selected = {(ref["run_id"], ref["index"]) for ref in classification.sources}
    if include_shared_dismissals and hazard.id == receipt.draft_id:
        selected.update(key for key, decision in decisions.items() if decision == "dismissed")
    return {
        "mode": "observation_cards",
        "submission_id": receipt.draft_id,
        "case_count": len(receipt.case_ids),
        "reviewer_id": receipt.actor_id,
        "confirmed_by_id": receipt.actor_id,
        "confirmed_at_utc": receipt.confirmed_at.isoformat(),
        "evidence": [
            _entry(run, index, proposal, decisions.get((run.id, index)))
            for run in runs
            for index, proposal in enumerate(run.observations)
            if (run.id, index) in selected
        ],
    }
