"""Review possible repeats, count distinct events and preserve the investigation evidence."""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from . import notify
from .models import Area, Hazard, HazardEvent, Role, Status, User, utcnow
from .recurrence_models import Investigation, InvestigationRevision, OccurrenceLink
from .reporting import offset, received_at

CONFIG = Path(__file__).parent / "config" / "recurrence.json"
ACTIVE = ("open", "monitoring")
DECISIONS = {
    "same": "Same occurrence (duplicate observation)",
    "repeat": "Confirmed distinct occurrence of the same issue",
    "rejected": "Unrelated observations",
}
MATCH = {
    "equipment": "Same equipment and hazard type",
    "area_fallback": "Weaker match · equipment unknown on at least one report",
}


class ReviewError(ValueError):
    pass


class ReviewConflict(ReviewError):
    pass


@dataclass(frozen=True)
class Rule:
    distinct_occurrences: int
    window_days: int
    return_after_verification: bool
    investigation_due_days: int

    @classmethod
    def configured(cls) -> Rule:
        rule = cls(**json.loads(CONFIG.read_text()))
        if (
            any(type(n) is not int for n in (rule.distinct_occurrences, rule.window_days, rule.investigation_due_days))
            or rule.distinct_occurrences < 2
            or min(rule.window_days, rule.investigation_due_days) < 1
            or type(rule.return_after_verification) is not bool
        ):
            raise ValueError("Invalid academic recurrence configuration.")
        return rule


def event_time(h: Hazard) -> tuple[datetime, str]:
    if h.observed_at:
        try:
            observed = datetime.fromisoformat(h.observed_at)
            when = observed.astimezone(UTC).replace(tzinfo=None) if observed.tzinfo else observed - offset()
            return when, "observation"
        except (ValueError, OverflowError):
            pass  # A legacy free-text time cannot establish chronology.
    return received_at(h), "confirmation" if h.confirmed_at else "creation (legacy)"


class Components:
    """Disjoint sets of report IDs. The smallest ID consistently identifies a component."""

    def __init__(self) -> None:
        self.parents: dict[int, int] = {}

    def root(self, i: int) -> int:
        while i in self.parents:
            parent = self.parents[i]
            self.parents[i] = self.parents.get(parent, parent)
            i = self.parents[i]
        return i

    def join(self, a: int, b: int) -> None:
        x, y = sorted((self.root(a), self.root(b)))
        if x != y:
            self.parents[y] = x


class ReviewedGraph:
    def __init__(self, links: Iterable[OccurrenceLink], cases: Iterable[Hazard]):
        self.groups, self.occurrences = Components(), Components()
        self.links = list(links)
        sources: dict[tuple[int, str], int] = {}
        for h in cases:
            key = (h.source_case_id or h.id, h.category_code)
            first = sources.setdefault(key, h.id)
            self.groups.join(first, h.id)
            self.occurrences.join(first, h.id)
        for link in self.links:
            self.apply(link.left_id, link.right_id, link.decision)

    def apply(self, left: int, right: int, decision: str) -> None:
        if decision != "rejected":
            self.groups.join(left, right)
        if decision == "same":
            self.occurrences.join(left, right)

    def group_ids(self, ids: Iterable[int], anchor: int) -> list[int]:
        return sorted(i for i in ids if self.groups.root(i) == self.groups.root(anchor))

    def partition(self, ids: Iterable[int]) -> list[list[int]]:
        distinct = defaultdict(list)
        for i in sorted(ids):
            distinct[self.occurrences.root(i)].append(i)
        return list(distinct.values())


def confirmed_groups(db: Session, cases: Iterable[Hazard], as_of: datetime) -> list[list[list[int]]]:
    """Return only confirmed repeat groups represented by two or more distinct selected occurrences.

    A link outside the reporting cohort can establish connectivity. Returned IDs all belong to the cohort.
    """
    selected = [h for h in cases if h.status != Status.DRAFT and received_at(h) < as_of]
    if not selected:
        return []
    links = db.scalars(select(OccurrenceLink).where(OccurrenceLink.decided_at < as_of)).all()
    graph = ReviewedGraph(links, selected)
    grouped = defaultdict(list)
    for h in selected:
        grouped[graph.groups.root(h.id)].append(h.id)
    return [part for ids in grouped.values() if len(part := graph.partition(ids)) > 1]


def prior_period_returns(db: Session, cases: Iterable[Hazard], period_start: datetime, cutoff: datetime) -> set[int]:
    """Selected-period reports for newly reported returns with a reviewed, chronologically earlier prior-period event."""
    selected = {h.id: h for h in cases if h.status != Status.DRAFT and period_start <= received_at(h) < cutoff}
    if not selected:
        return set()
    links = db.scalars(
        select(OccurrenceLink).where(OccurrenceLink.decision != "rejected", OccurrenceLink.decided_at < cutoff)
    ).all()
    if not links:
        return set()
    linked_ids = {i for link in links for i in (link.left_id, link.right_id)}
    members = dict(selected)
    members.update(
        (h.id, h)
        for h in db.scalars(select(Hazard).where(Hazard.id.in_(linked_ids), Hazard.status != Status.DRAFT))
        if received_at(h) < cutoff
    )
    graph = ReviewedGraph(links, members.values())
    group_events = defaultdict(list)
    for ids in graph.partition(members):
        first_receipt = min(received_at(members[i]) for i in ids)
        observed = min(event_time(members[i])[0] for i in ids)
        group_events[graph.groups.root(ids[0])].append((first_receipt, observed, ids))
    found = set()
    for events in group_events.values():
        oldest = min((when for receipt, when, _ in events if receipt < period_start), default=None)
        if oldest is not None:
            for receipt, when, ids in events:
                if receipt >= period_start and oldest < when < cutoff:
                    found.update(i for i in ids if i in selected)
    return found


def case_investigations(db: Session, cases: Iterable[Hazard]) -> dict[int, list[Investigation]]:
    selected = [h for h in cases if h.status != Status.DRAFT]
    graph = ReviewedGraph(db.scalars(select(OccurrenceLink)), selected)
    by_group = defaultdict(list)
    for inv in db.scalars(select(Investigation).order_by(Investigation.id)):
        by_group[graph.groups.root(inv.hazard_id)].append(inv)
    return {h.id: by_group[graph.groups.root(h.id)] for h in selected}


def _scope(db: Session, case: Hazard) -> tuple[dict[int, Hazard], ReviewedGraph]:
    cases = dict(
        (h.id, h)
        for h in db.scalars(
            select(Hazard).where(
                Hazard.status != Status.DRAFT,
                Hazard.area_id == case.area_id,
                Hazard.category_code == case.category_code,
            )
        )
    )
    links = db.scalars(
        select(OccurrenceLink)
        .join(Hazard, Hazard.id == OccurrenceLink.left_id)
        .where(Hazard.area_id == case.area_id, Hazard.category_code == case.category_code)
        .order_by(OccurrenceLink.decided_at, OccurrenceLink.id)
    )
    return cases, ReviewedGraph(links, cases.values())


def match_basis(a: Hazard, b: Hazard) -> str | None:
    if (
        a.id == b.id
        or Status.DRAFT in (a.status, b.status)
        or a.area_id != b.area_id
        or not a.category_code
        or a.category_code != b.category_code
    ):
        return None
    if not a.equipment_id or not b.equipment_id:
        return "area_fallback"
    return "equipment" if a.equipment_id == b.equipment_id else None


def can_review(actor: User, h: Hazard) -> bool:
    return actor.role == Role.SUPERVISOR or (actor.role == Role.AREA_OWNER and actor.id == h.area.owner_id)


def _claim_area(db: Session, h: Hazard, actor: User) -> None:
    # Different candidate pairs can join the same group concurrently. Serialize the complete
    # decision, recomputation, investigation and notifications on their common area row.
    # A no-op UPDATE acquires the row lock on PostgreSQL and the write lock on SQLite.
    if not can_review(actor, h):
        raise PermissionError("The responsible area owner or a safety supervisor must review this decision.")
    db.execute(
        update(Area)
        .where(Area.id == h.area_id)
        .values(owner_id=Area.owner_id)
        .execution_options(synchronize_session=False)
    )
    db.refresh(h.area)
    if not can_review(actor, h):
        raise PermissionError("The responsible area owner has changed.")


def closure_history(db: Session, cases: Iterable[Hazard]) -> list[dict]:
    """Independent sign-offs, including cycles that were later reopened."""
    by_id = {h.id: h for h in cases if h.status != Status.DRAFT}
    if not by_id:
        return []
    entries = {}
    closers = {}
    events = db.scalars(
        select(HazardEvent)
        .where(HazardEvent.hazard_id.in_(by_id), HazardEvent.kind.in_(["closed", "verified", "reopened", "rejected"]))
        .order_by(HazardEvent.at, HazardEvent.id)
    )
    for e in events:
        if e.kind == "closed":
            closers[e.hazard_id] = e.actor_id
        elif e.kind == "verified":
            closer = closers.pop(e.hazard_id, None)
            if closer and closer != e.actor_id:
                entries[e.hazard_id, e.at] = dict(case_id=e.hazard_id, at=e.at, verifier_id=e.actor_id, note=e.note)
        else:
            closers.pop(e.hazard_id, None)
    for h in by_id.values():
        if (
            h.status == Status.CLOSED
            and h.verified_at
            and h.closed_by_id
            and h.verified_by_id
            and h.verified_by_id != h.closed_by_id
        ):
            entries.setdefault(
                (h.id, h.verified_at), dict(case_id=h.id, at=h.verified_at, verifier_id=h.verified_by_id, note=None)
            )
    return sorted(entries.values(), key=lambda row: (row["at"], row["case_id"]))


def _link_data(link: OccurrenceLink) -> dict:
    return dict(
        id=link.id,
        left_id=link.left_id,
        right_id=link.right_id,
        decision=link.decision,
        match_basis=link.match_basis,
        reason=link.reason,
        actor_id=link.actor_id,
        decided_at=link.decided_at.isoformat(),
    )


def investigation_data(inv: Investigation) -> dict:
    revisions = [
        dict(revision=r.revision, actor_id=r.actor_id, at=r.at.isoformat(), record=r.record) for r in inv.history
    ]
    return dict(
        id=inv.id,
        hazard_id=inv.hazard_id,
        created_by_id=inv.created_by_id,
        created_at=inv.created_at.isoformat(),
        status=inv.status,
        owner_id=inv.owner_id,
        due_at=inv.due_at.isoformat(),
        revision=inv.revision,
        closed_at=inv.closed_at.isoformat() if inv.closed_at else None,
        merged_into_id=inv.merged_into_id,
        trigger_snapshot=inv.trigger_snapshot,
        history=revisions,
    )


def case_evidence(db: Session, h: Hazard) -> dict:
    if h.status == Status.DRAFT:
        return dict(occurrence_links=[], occurrence_case_ids=[], distinct_occurrences=[], investigations=[])
    cases, graph = _scope(db, h)
    ids = graph.group_ids(cases, h.id)
    links = [link for link in graph.links if link.left_id in ids or link.right_id in ids]
    investigations = db.scalars(
        select(Investigation).where(Investigation.hazard_id.in_(ids)).order_by(Investigation.id)
    )
    return dict(
        occurrence_links=[_link_data(link) for link in links],
        occurrence_case_ids=ids,
        distinct_occurrences=graph.partition(ids),
        investigations=[investigation_data(i) for i in investigations],
    )


def candidates(db: Session, h: Hazard) -> list[tuple[Hazard, str, OccurrenceLink | None]]:
    cases, graph = _scope(db, h)
    decisions = {
        p.right_id if p.left_id == h.id else p.left_id: p for p in graph.links if h.id in (p.left_id, p.right_id)
    }
    rows = [(other, basis, decisions.get(other.id)) for other in cases.values() if (basis := match_basis(h, other))]
    rows.sort(key=lambda r: (r[1] == "equipment", event_time(r[0])[0], r[0].id), reverse=True)
    return rows


def effectiveness_at(db: Session, case_ids: Iterable[int], cutoff: datetime) -> set[int]:
    """Cases with a linked investigation waiting for its effectiveness check immediately before cutoff."""
    ids = set(case_ids)
    if not ids:
        return set()
    cases = db.scalars(select(Hazard).where(Hazard.id.in_(ids), Hazard.status != Status.DRAFT))
    selected = [h for h in cases if received_at(h) < cutoff]
    graph = ReviewedGraph(db.scalars(select(OccurrenceLink).where(OccurrenceLink.decided_at < cutoff)), selected)
    waiting = set()
    for inv in db.scalars(select(Investigation).where(Investigation.created_at < cutoff)):
        historical = [r for r in inv.history if r.at < cutoff]
        if historical and historical[-1].record["status"] == "monitoring":
            waiting.add(graph.groups.root(inv.hazard_id))
    return {h.id for h in selected if graph.groups.root(h.id) in waiting}


def _validate_group(graph: ReviewedGraph, group: list[int], cases: dict[int, Hazard]) -> None:
    if len({cases[i].equipment_id for i in group if cases[i].equipment_id}) > 1:
        raise ReviewConflict("These links would combine two different registered assets.")
    for link in graph.links:
        if link.decision == "rejected" and graph.groups.root(link.left_id) == graph.groups.root(link.right_id):
            raise ReviewConflict("These findings were reviewed as unrelated. Check the recorded reasons.")
        if link.decision == "repeat" and graph.occurrences.root(link.left_id) == graph.occurrences.root(link.right_id):
            raise ReviewConflict("A distinct occurrence cannot also be a duplicate of the same event.")


def _trigger(
    db: Session,
    cases: dict[int, Hazard],
    graph: ReviewedGraph,
    group: list[int],
    after: datetime | None,
    now: datetime,
    rule: Rule,
) -> dict | None:
    # Represent each occurrence by the earliest dated observation across its duplicate reports.
    rows = []
    for ids in graph.partition(group):
        h = min((cases[i] for i in ids), key=lambda h: (event_time(h)[0], h.id))
        when, basis = event_time(h)
        if when <= now:
            rows.append((when, h.id, basis, ids))
    rows.sort()
    reasons = []
    windows = []
    returns = []
    for idx, (when, _case_id, _, _ids) in enumerate(rows):
        if after is not None and when <= after:
            continue
        window = rows[max(0, idx + 1 - rule.distinct_occurrences) : idx + 1]
        if len(window) == rule.distinct_occurrences and when - window[0][0] <= timedelta(days=rule.window_days):
            windows.append([r[1] for r in window])
    if windows:
        reasons.append("distinct_occurrences_in_window")
    if rule.return_after_verification and len(rows) > 1:
        for closure in closure_history(db, (cases[i] for i in group)):
            prior = next((r for r in rows if closure["case_id"] in r[3]), None)
            if not prior or closure["at"] < prior[0]:
                continue
            for when, case_id, _, ids in rows:
                if (after is None or when > after) and closure["at"] < when and closure["case_id"] not in ids:
                    returns.append(
                        {
                            "verified_case_id": closure["case_id"],
                            "verified_at": closure["at"].isoformat(),
                            "verifier_id": closure["verifier_id"],
                            "return_case_id": case_id,
                        }
                    )
        if returns:
            reasons.append("return_after_independent_verification")
    if not reasons:
        return None
    return dict(
        policy="Academic investigation rule",
        rule=asdict(rule),
        reasons=reasons,
        group_case_ids=group,
        occurrences=[dict(case_id=i, report_ids=ids, at=t.isoformat(), time_basis=b) for t, i, b, ids in rows],
        qualifying_windows=windows,
        returns_after_closure=returns,
        confirmed_links=[
            _link_data(link)
            for link in graph.links
            if link.left_id in group and link.right_id in group and link.decision != "rejected"
        ],
    )


FINDINGS = {
    "suspected_cause": "Suspected source or cause",
    "established_cause": "Established cause",
    "evidence": "Inspection evidence and supporting records",
    "five_whys": "Five Whys (optional)",
    "corrective_action": "Corrective action",
    "preventive_action": "Preventive action",
    "effectiveness_plan": "Planned effectiveness check",
    "effectiveness": "Observed effectiveness and check evidence",
}


def current_findings(inv: Investigation) -> dict:
    return inv.history[-1].record.get("findings", {}) if inv.history else {}


def _revision(db: Session, inv: Investigation, actor: User, at: datetime, findings: dict, note: str) -> None:
    inv.revision += 1
    db.add(
        InvestigationRevision(
            investigation_id=inv.id,
            revision=inv.revision,
            actor_id=actor.id,
            at=at,
            record=dict(
                status=inv.status,
                owner_id=inv.owner_id,
                due_at=inv.due_at.isoformat(),
                findings=findings,
                note=note,
                merged_into_id=inv.merged_into_id,
            ),
        )
    )
    db.flush()
    db.expire(inv, ["history"])


def _investigate(
    db: Session, h: Hazard, actor: User, cases: dict[int, Hazard], graph: ReviewedGraph, group: list[int], at: datetime
) -> None:
    existing = db.scalars(
        select(Investigation)
        .where(Investigation.hazard_id.in_(group))
        .order_by(Investigation.id)
        .execution_options(populate_existing=True)
    ).all()
    active = [inv for inv in existing if inv.status in ACTIVE]
    if active:
        # A newly reviewed bridge may join two previously independent investigations. Keep their evidence.
        for inv in active[1:]:
            inv.status, inv.merged_into_id = "merged", active[0].id
            _revision(
                db,
                inv,
                actor,
                at,
                current_findings(inv),
                f"Continue the joined group in investigation #{active[0].id}.",
            )
        return
    previous_close = max((inv.closed_at for inv in existing if inv.closed_at), default=None)
    rule = Rule.configured()
    trigger = _trigger(db, cases, graph, group, previous_close, at, rule)
    if trigger is None:
        return
    inv = Investigation(
        hazard_id=h.id,
        created_by_id=actor.id,
        created_at=at,
        owner_id=h.area.owner_id,
        due_at=at + timedelta(days=rule.investigation_due_days),
        status="open",
        revision=0,
        trigger_snapshot=trigger,
    )
    db.add(inv)
    db.flush()
    _revision(db, inv, actor, at, {}, "Opened by the configured academic investigation rule.")
    recipients = db.scalars(select(User).where((User.role == Role.SUPERVISOR) | (User.id == h.area.owner_id))).all()
    notify.send_on_commit(
        db,
        list(recipients),
        h,
        f"Recurrence investigation #{inv.id} opened for case #{h.id}. Owner review due {inv.due_at:%Y-%m-%d}.",
        at=at,
    )
    db.add(
        HazardEvent(
            hazard_id=h.id,
            actor_id=actor.id,
            at=at,
            kind="investigation_opened",
            note=f"Investigation #{inv.id} triggered by {', '.join(trigger['reasons'])}.",
        )
    )


def review_link(
    db: Session, h: Hazard, other: Hazard, actor: User, decision: str, reason: str, *, at: datetime | None = None
) -> OccurrenceLink:
    """Save exactly one adjudication per unordered pair. The caller owns commit/rollback."""
    _claim_area(db, h, actor)
    basis = match_basis(h, other)
    if not basis:
        raise ReviewError("Choose another confirmed report with a matching hazard type and equipment or area.")
    reason = reason.strip()
    if decision not in DECISIONS or not reason or len(reason) > 2000:
        raise ReviewError("Choose a listed relationship and give a reason of up to 2,000 characters.")
    a, b = sorted((h.id, other.id))
    prior = db.scalar(select(OccurrenceLink).where(OccurrenceLink.left_id == a, OccurrenceLink.right_id == b))
    if prior is not None:
        if prior.actor_id == actor.id and prior.decision == decision and prior.reason == reason:
            return prior
        raise ReviewConflict("This pair has already been reviewed. Read the recorded decision.")
    now = at or utcnow()
    if now < max(received_at(h), received_at(other)):
        raise ReviewError("A link decision must follow confirmation of both reports.")
    cases, graph = _scope(db, h)
    link = OccurrenceLink(
        left_id=a, right_id=b, decision=decision, match_basis=basis, reason=reason, actor_id=actor.id, decided_at=now
    )
    graph.apply(a, b, decision)
    graph.links.append(link)
    group = graph.group_ids(cases, h.id)
    _validate_group(graph, group, cases)
    db.add(link)
    db.flush()
    for case_id, linked in [(a, b), (b, a)]:
        db.add(
            HazardEvent(
                hazard_id=case_id,
                actor_id=actor.id,
                at=now,
                kind="occurrence_reviewed",
                note=f"{DECISIONS[decision]} · case #{linked}. {reason}",
            )
        )
    if decision != "rejected":
        _investigate(db, h, actor, cases, graph, group, now)
    db.flush()
    return link


def update_investigation(
    db: Session,
    inv: Investigation,
    actor: User,
    *,
    revision: int,
    status: str,
    owner_id: int,
    due_at: datetime,
    findings: dict[str, str],
    at: datetime | None = None,
) -> Investigation:
    anchor = db.get(Hazard, inv.hazard_id)
    _claim_area(db, anchor, actor)
    db.refresh(inv)
    if revision != inv.revision or inv.status not in ACTIVE:
        raise ReviewConflict("This investigation has changed. Reload it before recording findings.")
    if status not in (*ACTIVE, "closed"):
        raise ReviewError("Choose a listed investigation status.")
    owner = db.get(User, owner_id)
    if owner is None or not can_review(owner, anchor):
        raise ReviewError("Assign the responsible area owner or a safety supervisor.")
    if due_at < inv.created_at:
        raise ReviewError("The deadline must follow the opening of the investigation.")
    if set(findings) - set(FINDINGS) or any(len(value) > 4000 for value in findings.values()):
        raise ReviewError("Record up to 4,000 characters per investigation field.")
    facts = {field: findings.get(field, "").strip() for field in FINDINGS}
    if facts["established_cause"] and not facts["evidence"]:
        raise ReviewError("Record inspection evidence supporting the established cause.")
    if status in ("monitoring", "closed") and not (facts["corrective_action"] and facts["effectiveness_plan"]):
        raise ReviewError("Record the corrective action and plan for checking effectiveness.")
    if status == "closed" and not (facts["evidence"] and facts["effectiveness"]):
        raise ReviewError("Record the supporting evidence and observed effectiveness before closing the investigation.")
    now = at or utcnow()
    inv.owner_id, inv.due_at, inv.status = owner.id, due_at, status
    if status == "closed":
        inv.closed_at = now
    _revision(db, inv, actor, now, facts, "Investigation findings updated.")
    db.add(
        HazardEvent(
            hazard_id=anchor.id,
            actor_id=actor.id,
            at=now,
            kind="investigation_updated",
            note=f"Investigation #{inv.id} revision {inv.revision}, status {status}.",
        )
    )
    db.flush()
    return inv
