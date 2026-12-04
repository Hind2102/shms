# Closure decisions and historical review

Each successful confirmation, plan, close, verification, rejection or reopening advances the case's `workflow_revision` once. The service conditionally locks the case using its ID, current status and revision before changing workflow fields. The database transaction commits the status, revision, closure or verification fields and transition event together. If two reviewers load the same pending case, the first committed decision wins. The other reviewer receives HTTP 409 and must read the current case and evidence before deciding again.

All application forms carry the revision shown to the user, including one-click verification on lists. A JSON client reads `workflow_revision` from `GET /api/hazards/{id}` or the previous successful mutation and includes that integer in the next action body. For example, `{"workflow_revision": 3, "note": "Inspected the replacement guard"}` can verify revision 3. After a 409, fetch the case for a new human decision. Automatically retrying the same note against newer evidence can approve a repair the reviewer has never seen.

Older clients may omit the revision during an identifiable first pass through the workflow. Once a case has been rejected or reopened, has an active plan, or has an untracked history, the server requires an explicit revision. An active plan changes the evidence an owner saw on the earlier open-case close form. Migration `0016_workflow_revision` starts tracking existing rows at zero. That baseline describes the start of concurrency tracking. Historical actions, evidence and decisions keep their recorded values.

## Read-only checks for an existing SQLite database

Use a consistent SQLite backup made with the SQLite backup API, or a copy taken with the application stopped, including any required WAL contents. Open the backup with `sqlite3 -readonly /path/to/backup.db`. The following statements work before and after migration 0016 on databases with verification and transition fields. The first query finds incompatible successive transition events and differences between the last recorded transition and the current case. Event IDs give insertion order. Events without status endpoints include notifications, notes and some historical records.

```sql
WITH moves AS (
    SELECT hazard_id, id, kind, from_status, to_status, actor_id, at,
           lag(to_status) OVER (PARTITION BY hazard_id ORDER BY id) AS previous_to,
           row_number() OVER (PARTITION BY hazard_id ORDER BY id DESC) AS newest
    FROM hazard_events
    WHERE from_status IS NOT NULL AND to_status IS NOT NULL
)
SELECT m.hazard_id, m.id AS event_id, m.kind, m.previous_to, m.from_status,
       m.to_status, lower(h.status) AS current_status
FROM moves m JOIN hazards h ON h.id = m.hazard_id
WHERE (m.previous_to IS NOT NULL AND m.previous_to <> m.from_status)
   OR (m.newest = 1 AND m.to_status <> lower(h.status))
   OR (m.newest = 1 AND m.kind = 'verified' AND lower(h.status) = 'closed'
       AND (m.actor_id IS NOT h.verified_by_id OR m.at IS NOT h.verified_at))
ORDER BY m.hazard_id, m.id;
```

The second query finds verification fields carried by an active case, partial verification records, and closures verified by the person who closed them. A legacy closure can legitimately have both verification fields empty. Short or missing histories may require inspection even if neither query returns rows.

```sql
SELECT id, status, closed_at, closed_by_id, verified_at, verified_by_id
FROM hazards
WHERE (lower(status) <> 'closed' AND (verified_at IS NOT NULL OR verified_by_id IS NOT NULL))
   OR ((verified_at IS NULL) <> (verified_by_id IS NULL))
   OR (verified_by_id IS NOT NULL AND verified_by_id = closed_by_id)
ORDER BY id;
```

## Review of a flagged case

1. Retain the original backup and referenced photos. Record the case ID, event IDs, both reviewers' notes, actors, timestamps and the current stored fields. Restrict this material to the people authorised to review it.
2. Ask the accountable owner and independent verifier to determine which evidence supports the current physical condition. Treat conflicting historical states and any dependent closure metrics as unresolved until reviewed. A timestamp alone cannot resolve competing inspections.
3. Document the adjudication, the evidence considered and its author and date. Where the supported workflow permits it, submit a new reasoned rejection or reopening, record the repair and have a different person verify current evidence. Both the original disputed events and the new decision stay in history.
4. If the stored case cannot be reconciled through the normal workflow, retain the record under review. Any exceptional data correction needs a case-specific, owner-approved migration tested on the backup, a preserved copy of all original evidence, and an appended correction identifying the original events and the reason. Rerun both queries and reconcile affected reports. A previously documented historical discontinuity will still appear in the first query.
