"""Field workflow visibility, historical scope and protected evidence exports."""

import hashlib
import io
import json
import zipfile
from datetime import date, datetime, timedelta

from PIL import Image

from shms import area_profiles
from shms.operations import Selection, compute
from tests.conftest import login
from tests.test_operations import case


def test_six_month_window_distinguishes_calendar_half_and_uses_local_day(settings):
    instant = datetime(2026, 12, 4, 20)
    period = Selection.parse({"period": "last6months"}, instant)
    assert (period.start, period.end) == (date(2026, 6, 6), date(2026, 12, 5))
    assert Selection.parse({"period": "halfyear"}, instant).start == date(2026, 7, 1)
    assert period.includes(period.lower) and not period.includes(period.lower - timedelta(microseconds=1))
    assert not period.includes(period.upper)


def test_ppe_scope_preserves_configured_exceptions():
    hyd = area_profiles.entry_ppe("HYD", ["Hard hat", "Safety glasses", "Gloves", "Hearing protection"])
    assert hyd["baseline"] == ["Hard hat", "Safety glasses", "Gloves"]
    assert hyd["additional"] == ["Hearing protection"] and "vacuum" in hyd["scope"].lower()
    lab = area_profiles.entry_ppe("LAB", ["Lab coat (laboratory)"])
    assert lab["baseline"] == [] and "office" in lab["scope"].lower()


def test_first_assignment_uses_recorded_event_and_excludes_unknown(empty_db):
    at = datetime(2026, 11, 30, 21)
    case(empty_db, at, transitions=[("assigned", at + timedelta(hours=3), "open")])
    case(empty_db, at)
    selected = Selection.parse({"period": "last6months"}, at + timedelta(days=3))
    result = compute(empty_db, selected, now=at + timedelta(days=3))
    assert result["kpis"]["median_assignment_hours"] == 3
    assert result["kpis"]["assignment_n"] == 1
    assert len(result["cohort"]) == 2


def test_case_audit_access_and_metadata_stripping(client, db, settings):
    from sqlalchemy import select

    from shms.models import Hazard, Role, Status, User

    h = db.scalar(select(Hazard).where(Hazard.status != Status.DRAFT))
    settings.upload_dir.mkdir(exist_ok=True, parents=True)
    path = settings.upload_dir / "000000000001_private-staff.jpg"
    exif = Image.Exif()
    exif[315] = "Sensitive author"
    Image.new("RGB", (12, 8), "orange").save(path, exif=exif)
    h.photo_path = path.name
    db.commit()
    url = f"/hazards/{h.id}/audit.zip"
    for role in (Role.REPORTER, Role.AREA_OWNER):
        login(client, db.scalar(select(User.id).where(User.role == role)))
        assert client.get(url).status_code == 403
    login(client, db.scalar(select(User.id).where(User.role == Role.SUPERVISOR)))
    response = client.get(url)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    with zipfile.ZipFile(io.BytesIO(response.content)) as z:
        manifest = json.loads(z.read("manifest.json"))
        assert manifest["case_ids"] == [h.id]
        for name, digest in manifest["sha256"].items():
            assert hashlib.sha256(z.read(name)).hexdigest() == digest
        row = json.loads(z.read("records.json"))[0]
        assert row["id"] == h.id and row["history"]
        assert row["evidence"][0]["file"] in z.namelist()
        assert not Image.open(io.BytesIO(z.read(row["evidence"][0]["file"]))).getexif()
        assert "private-staff" not in str(z.namelist()) + str(row)
        assert z.read("summary.pdf").startswith(b"%PDF")
    assert client.get("/overview/audit.zip?area=typo").status_code == 422


def test_period_archive_reconciles_with_display_and_csv(client, db):
    import csv
    import re
    from urllib.parse import urlencode

    from sqlalchemy import select

    from shms.models import Role, User

    login(client, db.scalar(select(User.id).where(User.role == Role.MANAGER)))
    filters = {"period": "last6months", "area": "DIG", "category": "floor_liquid"}
    for mode, key in (("reported", "reported"), ("outstanding", "active")):
        query = urlencode({**filters, "map_mode": mode})
        display = client.get("/dashboard?" + query).text
        count = int(re.search(r'class="ops-kpi ' + key + r'".*?<strong>(\d+)</strong>', display, re.S)[1])
        rows = list(csv.DictReader(io.StringIO(client.get("/overview.csv?" + query).text)))
        dig = next(r for r in rows if r["area_code"] == "DIG")
        assert count == int(dig["reported_in_period" if mode == "reported" else "outstanding_at_period_end"])
        evidence = client.get("/?" + query + "&evidence=" + key).text
        linked = set(map(int, re.findall(r'<td><a href="/hazards/(\d+)">', evidence)))
        with zipfile.ZipFile(io.BytesIO(client.get("/overview/audit.zip?" + query).content)) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            records = json.loads(archive.read("records.json"))
            assert manifest["filters"]["map_mode"] == mode
            assert count == len(records) and {r["id"] for r in records} == linked == set(manifest["case_ids"])
            assert all(r["area"] == "DIG" and r["category"] == "floor_liquid" for r in records)


def test_preview_blocks_audit_download(client, db, settings, monkeypatch):
    from sqlalchemy import select

    from shms import audit_package
    from shms.models import Role, User

    supervisor = db.scalar(select(User).where(User.role == Role.SUPERVISOR))
    assert audit_package.allowed(supervisor)
    from dataclasses import replace

    from shms import settings as config

    monkeypatch.setattr(config, "_settings", replace(settings, review_mode=True))
    client.post("/review/role", data={"persona": "sara", "password": "123"}).raise_for_status()
    assert not audit_package.allowed(supervisor)
    assert client.get("/overview/audit.zip").status_code == 403
