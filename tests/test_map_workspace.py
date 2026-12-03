"""Illustrated map consistency, report links and preservation of historical pin data."""

import importlib
from html import unescape

import sqlalchemy as sa
from alembic import command

from shms import db as dbmod
from shms import equipment, site_layout
from tests.conftest import login
from tests.test_api import REPORTER
from tests.test_migrations import _old_db

MIGRATION = importlib.import_module("shms.migrations.versions.0014_illustrated_asset_pins")


def test_illustration_labels_are_unique_aliases_and_match_the_frozen_asset_points():
    assets = equipment.all_equipment()
    labels = [a.map_label for a in assets.values() if a.map_label]
    assert len(set(labels)) == len(labels)
    assert site_layout.MAP_URL == "/static/site_map/al_taweelah_map.webp"
    assert assets["HYD-PU210"].map_label == "DEMO-P13"
    assert set(MIGRATION.POSITIONS) == set(equipment.all_equipment(equipment.REGISTER))
    for key, asset in assets.items():
        if key in MIGRATION.POSITIONS:  # new empty-history assets do not require a migration
            assert MIGRATION.POSITIONS[key][1] == (asset.x, asset.y)
        assert site_layout.REPORTING[asset.area_code].contains(asset.x, asset.y)
        if asset.map_label:
            assert asset.map_label in asset.aliases


def test_map_asset_links_open_real_reporting_and_history_pages(client):
    login(client, REPORTER)
    page = client.get("/site?status=all&window=90&category=no_gloves")
    assert page.status_code == 200
    for content in (
        'href="/static/site_map/approved_refinery.png"',
        'data-asset="HYD-PU210"',
        'href="/report?asset=HYD-PU210"',
        'href="/equipment/HYD-PU210"',
        'id="asset-search"',
        'id="toggle-pins"',
        'id="toggle-equipment"',
        'href="/site/heat.png?window=90&category=no_gloves&status=all"',
    ):
        assert content in unescape(page.text)
    report = client.get("/report?asset=HYD-PU210")
    assert report.status_code == 200
    assert 'value="HYD-PU210" data-area="HYD" data-x="508" data-y="767" selected' in report.text
    assert "DEMO-P13" in report.text
    assert "/site?asset=HYD-PU210#plan" in client.get("/equipment/HYD-PU210").text


def test_migration_moves_defaults_but_preserves_manual_pins_and_assessments(tmp_path):
    url = _old_db(tmp_path / "pins.db")
    dbmod.migrate_to_head(url, "0013_equipment_assessment")
    engine = sa.create_engine(url)
    with engine.begin() as conn:
        conn.execute(sa.text("UPDATE hazards SET equipment_id='DIG-PU112', x=175, y=625 WHERE id=1"))
        conn.execute(sa.text("UPDATE hazards SET equipment_id='DIG-PU112', x=180, y=630 WHERE id=2"))
        before = conn.execute(sa.text("SELECT id, risk_score, created_at, status FROM hazards ORDER BY id")).all()
    dbmod.migrate_to_head(url)
    with engine.connect() as conn:
        assert conn.execute(sa.text("SELECT x,y FROM hazards ORDER BY id")).all() == [(226, 616), (180, 630)]
        assert (
            conn.execute(sa.text("SELECT id, risk_score, created_at, status FROM hazards ORDER BY id")).all() == before
        )
    cfg = dbmod._alembic_config()
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, "0013_equipment_assessment")
    with engine.connect() as conn:
        assert conn.execute(sa.text("SELECT x,y FROM hazards ORDER BY id")).all() == [(175, 625), (180, 630)]
    engine.dispose()
