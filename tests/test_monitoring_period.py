"""A monitoring period selects intakes by both inclusive site-local dates."""

from datetime import date, datetime, timedelta

from shms import services
from shms.operations import Selection
from tests.conftest import login
from tests.test_workflow import report


def test_monitoring_calendar_matches_count_and_trend_at_site_midnight(empty_db):
    selection = Selection("custom", date(2025, 12, 31), date(2026, 1, 1))
    for instant in (
        selection.lower - timedelta(seconds=1),
        selection.lower,
        selection.upper - timedelta(seconds=1),
        selection.upper,
    ):
        report(empty_db, at=instant)
    results = services.ai_monitoring(empty_db, datetime(2026, 1, 5), period=selection)
    assert results["reports"] == results["confirmed"] == 2
    assert sum(row["n"] for row in results["weeks"]) == 2
    assert len(results["models"]) == 1 and results["models"][0]["reports"] == 2
    future = Selection("custom", date(2026, 2, 1), date(2026, 2, 8))
    assert services.ai_monitoring(empty_db, datetime(2026, 1, 5), period=future)["weeks"] == []


def test_monitoring_page_displays_exact_range_and_separates_process_lifetime(client):
    login(client, 8)
    html = client.get("/monitoring", params={"start": "2025-11-15", "end": "2025-12-15"}).text
    assert 'name="start" value="2025-11-15"' in html and 'name="end" value="2025-12-15"' in html
    assert "Service calls since start" in html and "last 8 weeks" not in html
