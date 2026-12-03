"""v1.7.1: the hi-vis vest is removed from the app (coveralls are mandatory on site). Old vest reports are
re-categorised with an audit note, never deleted; the evaluation results and the release-gate record keep the vest."""

import importlib
import json
import re
import sqlite3
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy import select

from shms import area_profiles, services, taxonomy
from shms import db as dbmod
from shms.detection import DetectorResult, Suggestion
from shms.models import Area, Hazard, HazardEvent, Role, Status, User
from tests.conftest import login
from tests.test_api import REPORTER, SUPERVISOR
from tests.test_api import h as h_
from tests.test_migrations import _old_db

MIGRATION = importlib.import_module("shms.migrations.versions.0012_remove_vest")
ROOT = Path(__file__).resolve().parents[1]
VEST = "no_hi_vis_vest"
MANAGER = 9


def _no_vest(text: str) -> bool:
    low = text.lower()
    # "Investigation" is legitimate closure wording, not a vest category.
    return not re.search(r"\bvests?\b", low) and "hi-vis" not in low and "no_hi_vis_vest" not in low


# ---------------------------------------------------------------- configuration and seed


def test_taxonomy_profiles_and_pictograms_have_no_vest():
    assert VEST not in taxonomy.categories() and VEST not in taxonomy.ai_codes()
    for code in area_profiles._all():
        assert all(_no_vest(p) for p in area_profiles.get(code)["required_ppe"]), code
    assert _no_vest((ROOT / "shms/templates/_ppe.html").read_text())


def test_seeded_site_has_no_vest_requirement_check_or_report(db):
    for a in db.scalars(select(Area)):
        assert _no_vest(a.required_ppe) and VEST not in a.ai_checks, a.code
    assert db.scalar(select(sa.func.count()).select_from(Hazard).where(Hazard.category_code == VEST)) == 0


def test_release_gate_record_and_evaluation_results_keep_the_vest():
    release = json.loads((ROOT / "shms/config/ai_release.json").read_text())
    assert VEST in release["rejected"] and VEST not in release["approved"]
    assert "vest" in (ROOT / "evaluation/results/summary_full.md").read_text()
    line = (
        "A hi-vis vest check was evaluated and rejected by the release gate (specificity 0.58); "
        "it was removed from the app because coveralls are mandatory on site."
    )
    assert line in (ROOT / "README.md").read_text() and line in (ROOT / "docs/verification.md").read_text()


# ---------------------------------------------------------------- AI output


def test_a_vest_detection_is_dropped_from_a_new_report(empty_db):
    area = empty_db.scalar(select(Area).where(Area.code == "DIG"))
    user = empty_db.scalar(select(User).where(User.role == Role.REPORTER))
    result = DetectorResult("mock", [Suggestion(VEST, 0.99), Suggestion("no_gloves", 0.6)], 5.0)
    h = services.create_draft(empty_db, user, area, "x.jpg", result)
    assert [s["code"] for s in json.loads(h.ai_suggestions)] == ["no_gloves"]
    assert h.ai_top_code == "no_gloves"
    with pytest.raises(services.WorkflowError):
        services.confirm(empty_db, h, user, services.Confirmation(VEST, 3, likelihood=1))


def test_an_old_report_with_a_vest_suggestion_still_opens_without_vest_text(client, db):
    h = db.scalar(select(Hazard).where(Hazard.status == Status.OPEN))
    h.ai_model = "yolo:sh17_yolo9e"
    h.ai_top_code = VEST
    h.ai_suggestions = json.dumps([{"code": VEST, "confidence": 0.9, "evidence": [], "required": True}])
    db.commit()
    assert services.stored_suggestions(h) == []
    assert taxonomy.name(VEST) == "Retired hazard type"
    login(client, SUPERVISOR)
    r = client.get(f"/hazards/{h.id}")
    assert r.status_code == 200 and "Retired hazard type" in r.text and _no_vest(r.text)
    api = client.get(f"/api/hazards/{h.id}", headers=h_(SUPERVISOR))
    assert api.status_code == 200 and api.json()["ai_suggestions"] == []


@pytest.mark.parametrize("path", ["/", "/report", "/site", "/areas/BXH", "/areas/ALS", "/process", "/analysis"])
def test_pages_do_not_mention_a_vest(client, path):
    for uid in (REPORTER, MANAGER):
        login(client, uid)
        r = client.get(path)
        if r.status_code == 200:
            assert _no_vest(r.text), (path, uid)


# ---------------------------------------------------------------- migration 0012


def test_strip_helpers():
    assert (
        MIGRATION.strip_vest_ppe("Hard hat, Hi-vis vest (where vehicles operate), Dust mask") == "Hard hat, Dust mask"
    )
    assert MIGRATION.strip_vest_ppe("Hard hat, Harvest gloves") == "Hard hat, Harvest gloves"  # word match only
    assert MIGRATION.strip_vest_checks(f"no_hard_hat,{VEST},no_gloves") == "no_hard_hat,no_gloves"


def _at_0011_with_a_vest_report(tmp_path) -> str:
    url = _old_db(tmp_path / "old.db")
    dbmod.migrate_to_head(url, "0011_taweelah_map")
    con = sqlite3.connect(tmp_path / "old.db")
    con.execute(f"UPDATE hazards SET category_code = '{VEST}' WHERE id = 1")
    con.execute(
        "UPDATE areas SET required_ppe = 'Hard hat, Hi-vis vest (where vehicles operate)', "
        f"ai_checks = 'no_hard_hat,{VEST}' WHERE code = 'DIG'"
    )
    con.commit()
    con.close()
    return url


def _read(url: str, sql: str) -> list:
    eng = sa.create_engine(url)
    with eng.connect() as c:
        rows = c.execute(sa.text(sql)).all()
    eng.dispose()
    return rows


def test_migration_recategorises_vest_reports_with_an_audit_note_and_deletes_nothing(tmp_path):
    url = _at_0011_with_a_vest_report(tmp_path)
    counts = {t: _read(url, f"SELECT count(*) FROM {t}")[0][0] for t in ("hazards", "areas", "hazard_events")}
    other = _read(url, "SELECT id, category_code, risk_score, status FROM hazards WHERE id != 1")
    dbmod.migrate_to_head(url)
    assert {t: _read(url, f"SELECT count(*) FROM {t}")[0][0] for t in ("hazards", "areas")} == {
        "hazards": counts["hazards"],
        "areas": counts["areas"],
    }
    assert _read(url, "SELECT count(*) FROM hazard_events")[0][0] == counts["hazard_events"] + 1
    (code,) = _read(url, "SELECT category_code FROM hazards WHERE id = 1")[0]
    assert code == "other_condition"
    assert _read(url, "SELECT id, category_code, risk_score, status FROM hazards WHERE id != 1") == other
    ((kind, note, actor),) = _read(
        url, "SELECT kind, note, actor_id FROM hazard_events WHERE hazard_id = 1 AND kind = 'recategorised'"
    )
    assert VEST in note and "other_condition" in note and "Coveralls are mandatory" in note and actor == 1
    ((ppe, checks),) = _read(url, "SELECT required_ppe, ai_checks FROM areas WHERE code = 'DIG'")
    assert ppe == "Hard hat" and checks == "no_hard_hat"


def test_migrated_report_renders_its_audit_note(tmp_path, db, client):
    """In the app's own DB: a re-categorised event shows on the hazard page like any other event."""
    h = db.scalar(select(Hazard).where(Hazard.status == Status.OPEN))
    db.add(HazardEvent(hazard_id=h.id, actor_id=h.reporter_id, kind=MIGRATION.EVENT_KIND, note=MIGRATION.NOTE))
    db.commit()
    login(client, SUPERVISOR)
    page = client.get(f"/hazards/{h.id}").text
    assert "Recategorised" in page and "Coveralls are mandatory on site" in page
