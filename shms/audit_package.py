"""Private audit-support archive. Structured fields are allowlisted; image copies have no EXIF."""

from __future__ import annotations

import hashlib
import io
import json
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
from sqlalchemy.orm import Session

from . import classification_reporting, observation_evidence, policy, recurrence, work_controls
from .feedback_export import export_image
from .models import Hazard, Role, Status, User
from .settings import get_settings


def allowed(user: User) -> bool:
    cfg = get_settings()
    return user.role in (Role.SUPERVISOR, Role.MANAGER) and not (cfg.demo_mode or cfg.review_mode)


def _date(value: datetime | None) -> str | None:
    return value.replace(tzinfo=UTC).isoformat() if value else None


def _json(obj) -> bytes:
    return json.dumps(obj, indent=2, ensure_ascii=False).encode("utf-8")


def _summary(rows: list[dict], scope: str) -> bytes:
    data = io.BytesIO()
    pdf = SimpleDocTemplate(data, title="SHMS audit-support summary", leftMargin=18 * mm, rightMargin=18 * mm)
    styles = getSampleStyleSheet()
    flow = []

    def line(value, style="BodyText"):
        flow.append(Paragraph(escape(str(value)), styles[style]))

    line("SHMS audit-support summary", "Title")
    line(scope)
    line(
        f"{len(rows)} case(s). Dates use UTC. The manifest identifies the selection and file checksums. "
        "The JSON includes the full recorded history available at export."
    )
    for r in rows:
        line(f"Case {r['id']} · {r['area']} · {r['equipment'] or 'Area only'}", "Heading2")
        line(
            f"{r['category']} | {r['status'].replace('_', ' ')} | Initial risk: {r['risk']['score']} ({r['risk']['band']})"
        )
        line(r["description"] or "Observation text unavailable.")
        for label, value in (
            ("Immediate action", r["immediate_action"]),
            ("Repair", r["closure_action"]),
            ("Assigned user ID", r["assignee_id"]),
            ("Verified at", r["verified_at"]),
        ):
            if value:
                line(f"{label}: {value}")
        line(
            f"{len(r['temporary_controls'])} structured temporary control(s), {len(r['permanent_actions'])} action item(s), "
            f"{len(r['investigations'])} linked investigation(s), {len(r['history'])} history event(s)."
        )
        for control in r["temporary_controls"]:
            line(
                f"Temporary control #{control['id']}: {control['measure']} | "
                f"residual {control['residual_score']} ({control['residual_level']}) | review due {control['review_at']}."
            )
            if control["decisions"]:
                decision = control["decisions"][-1]
                line(
                    f"Latest review: {decision['decision'].replace('_', ' ')} by user {decision['reviewer_id']} "
                    f"on {decision['reviewed_at']}. {decision['reason']} {decision['conditions']}".strip()
                )
        for item in r["permanent_actions"]:
            line(
                f"Action #{item['id']}: {item['description']} | user {item['owner_id']} | "
                f"due {item['due_at']} | {item['status'].replace('_', ' ')}."
            )
            if item["evidence"]:
                line(f"Completion evidence: {item['evidence']}")
        for investigation in r["investigations"]:
            line(
                f"Investigation #{investigation['id']}: {investigation['status']} | "
                f"user {investigation['owner_id']} | due {investigation['due_at']}."
            )
            if investigation["history"]:
                findings = investigation["history"][-1]["record"]["findings"]
                for label, key in (
                    ("Suspected cause", "suspected_cause"),
                    ("Established cause", "established_cause"),
                    ("Effectiveness check", "effectiveness"),
                ):
                    if findings.get(key):
                        line(f"{label}: {findings[key]}")
        for event in r["history"]:
            if event["kind"] in ("verified", "rejected", "reopened"):
                line(f"{event['at']}: {event['kind']} by user {event['actor_id']}. {event['note']}")
        for proof in r["evidence"]:
            line(f"{proof['role']}: {proof['file'] or proof['availability']}")
        flow.append(Spacer(1, 4 * mm))
    pdf.build(flow)
    return data.getvalue()


def build(db: Session, cases: list[Hazard], user: User, filters: dict, scope: str, populations: dict | None = None):
    if not allowed(user) or any(h.status == Status.DRAFT or not policy.can_view(user, h) for h in cases):
        raise PermissionError("Audit downloads require an authenticated supervisor or manager and confirmed cases.")
    # StreamingResponse owns this handle on success; exceptions close it below.
    result = tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024)  # noqa: SIM115
    checksums, rows, cached = {}, [], {}
    upload_root = get_settings().upload_dir.resolve()
    try:
        with zipfile.ZipFile(result, "w", zipfile.ZIP_DEFLATED) as z:

            def put(name: str, content: bytes) -> None:
                z.writestr(name, content)
                checksums[name] = hashlib.sha256(content).hexdigest()

            def evidence(role: str, stored: str, event_id=None) -> dict:
                if stored not in cached:
                    name = None
                    source = upload_root / stored
                    if (
                        Path(stored).name == stored
                        and not source.is_symlink()
                        and source.is_file()
                        and source.resolve().parent == upload_root
                    ):
                        try:
                            data = export_image(source.read_bytes())
                        except (OSError, ValueError, Image.DecompressionBombError):
                            pass
                        else:
                            name = f"evidence/{hashlib.sha256(data).hexdigest()}.jpg"
                            if name not in checksums:
                                put(name, data)
                    cached[stored] = name
                name = cached[stored]
                return dict(role=role, event_id=event_id, file=name, availability="included" if name else "unavailable")

            draft_ids = {h.classification.submission_id if h.classification else h.id for h in cases}
            runs_by_draft = observation_evidence.read_runs(db, sorted(draft_ids))
            for h in cases:
                draft_id = h.classification.submission_id if h.classification else h.id
                files, names = [], {}
                for role, stored in (
                    ("Reporting photo", h.photo_path),
                    ("Current completion photo", h.closure_photo_path),
                ):
                    if stored:
                        files.append(evidence(role, stored))
                        names[stored] = files[-1]["file"] or "[photo unavailable]"
                history = []
                for e in h.events:
                    if e.evidence_photo_path:
                        files.append(evidence("Completion photo", e.evidence_photo_path, e.id))
                        names[e.evidence_photo_path] = files[-1]["file"] or "[photo unavailable]"
                    note = e.note or ""
                    for raw, alias in names.items():
                        note = note.replace(raw, alias)
                    history.append(
                        dict(
                            event_id=e.id,
                            kind=e.kind,
                            actor_id=e.actor_id,
                            at=_date(e.at),
                            note=note,
                            from_status=e.from_status,
                            to_status=e.to_status,
                        )
                    )
                rows.append(
                    dict(
                        id=h.id,
                        area=h.area.code,
                        equipment=h.equipment_id,
                        category=h.category_code,
                        classification=classification_reporting.for_case(h),
                        description_review=observation_evidence.for_case(db, h, runs=runs_by_draft.get(draft_id, [])),
                        observation_id=h.source_case_id or h.id,
                        submission_id=classification_reporting.submission_id(h),
                        status=h.status.value,
                        description=h.description,
                        confirmed_at=_date(h.confirmed_at),
                        reporter_id=h.reporter_id,
                        assignee_id=h.assignee_id,
                        risk=dict(
                            consequence=h.consequence,
                            likelihood=h.likelihood,
                            score=h.risk_score,
                            band=h.risk_level,
                            basis=h.risk_basis,
                            note=h.assessment_note,
                        ),
                        residual_risk=dict(
                            consequence=h.residual_consequence,
                            likelihood=h.residual_likelihood,
                            score=h.residual_score,
                            band=h.residual_level,
                            reason=h.residual_assessment_note,
                        ),
                        immediate_action=h.immediate_action,
                        no_safe_action_reason=h.no_safe_action_reason,
                        photo_exception=h.photo_exception_reason,
                        photo_follow_up=h.photo_follow_up,
                        planned_action=h.planned_action,
                        action_owner_id=h.action_owner_id,
                        action_due_at=_date(h.action_due_at),
                        closure_action=h.closure_action,
                        cause_note=h.cause_note,
                        source_action=h.source_action,
                        control_type=h.control_type,
                        closure_evidence_note=h.closure_evidence_note,
                        closed_by_id=h.closed_by_id,
                        closed_at=_date(h.closed_at),
                        verified_by_id=h.verified_by_id,
                        verified_at=_date(h.verified_at),
                        evidence=files,
                        history=history,
                        **work_controls.case_export(db, h),
                        **recurrence.case_evidence(db, h),
                    )
                )
            put("records.json", _json(rows))
            put("summary.pdf", _summary(rows, scope))
            z.writestr(
                "manifest.json",
                _json(
                    dict(
                        schema=1,
                        exported_at=datetime.now(UTC).isoformat(),
                        scope=scope,
                        filters=filters,
                        case_ids=[r["id"] for r in rows],
                        populations=populations or {},
                        history_scope="Recorded history through export time. Unavailable legacy evidence is not reconstructed.",
                        privacy="Authorized internal use. Image metadata stripped; human-written notes and visible image contents can identify people.",
                        sha256=checksums,
                    )
                ),
            )
        result.seek(0)
        return result
    except BaseException:
        result.close()
        raise
