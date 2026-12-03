"""Remove the hi-vis vest from the app (v1.7.1). Coveralls are mandatory on site, so a missing vest is not a hazard here.

- Hazards whose type is ``no_hi_vis_vest`` are re-categorised as ``other_condition``. Each gets an audit event
  ("recategorised") that names the old and the new type. The report itself, its risk score and its history are kept.
- Area PPE lists lose their hi-vis vest items, and area AI checks lose ``no_hi_vis_vest``.

Stored AI output (``ai_suggestions``, ``ai_top_code``) is left as recorded; the app ignores the retired code when it
displays it. The evaluation results and the release-gate record still contain the vest check: it was evaluated and
rejected (specificity 0.58).

No rows are deleted and no alerts are sent. Downgrade changes nothing: the old type stays readable in the audit events.
"""

import re
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision = "0012_remove_vest"
down_revision = "0011_taweelah_map"
branch_labels = None
depends_on = None

OLD_CODE = "no_hi_vis_vest"
NEW_CODE = "other_condition"
EVENT_KIND = "recategorised"
NOTE = (
    "System migration, no user action (v1.7.1): hazard type changed from 'Worker without high-visibility vest' "
    "(no_hi_vis_vest) to 'Other physical condition' (other_condition). Coveralls are mandatory on site, so a "
    "missing hi-vis vest is no longer a hazard type in this app. The report is kept unchanged otherwise."
)
_VEST = re.compile(r"\bhi-vis\b|\bvests?\b", re.IGNORECASE)


def strip_vest_ppe(ppe: str) -> str:
    """A comma-separated PPE list without hi-vis vest items."""
    return ", ".join(p.strip() for p in (ppe or "").split(",") if p.strip() and not _VEST.search(p))


def strip_vest_checks(checks: str) -> str:
    """A comma-separated AI-check list without the vest check."""
    return ",".join(c.strip() for c in (checks or "").split(",") if c.strip() and c.strip() != OLD_CODE)


def upgrade() -> None:
    conn = op.get_bind()
    areas = sa.table(
        "areas", sa.column("id", sa.Integer), sa.column("required_ppe", sa.Text), sa.column("ai_checks", sa.Text)
    )
    for r in conn.execute(sa.select(areas)).all():
        ppe, checks = strip_vest_ppe(r.required_ppe), strip_vest_checks(r.ai_checks)
        if (ppe, checks) != (r.required_ppe, r.ai_checks):
            conn.execute(areas.update().where(areas.c.id == r.id).values(required_ppe=ppe, ai_checks=checks))

    hz = sa.table(
        "hazards", sa.column("id", sa.Integer), sa.column("reporter_id", sa.Integer), sa.column("category_code")
    )
    ev = sa.table(
        "hazard_events",
        sa.column("hazard_id", sa.Integer),
        sa.column("actor_id", sa.Integer),
        sa.column("kind", sa.String),
        sa.column("note", sa.Text),
        sa.column("at", sa.DateTime),
    )
    now = datetime.now(UTC).replace(tzinfo=None)  # the app stores naive UTC
    for r in conn.execute(sa.select(hz.c.id, hz.c.reporter_id).where(hz.c.category_code == OLD_CODE)).all():
        conn.execute(hz.update().where(hz.c.id == r.id).values(category_code=NEW_CODE))
        # The app has no system user: like migration 0008, the event is recorded under the reporter.
        conn.execute(ev.insert().values(hazard_id=r.id, actor_id=r.reporter_id, kind=EVENT_KIND, note=NOTE, at=now))


def downgrade() -> None:
    """Nothing to undo: data is never deleted, and the original type is kept in the audit events."""
