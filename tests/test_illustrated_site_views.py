"""Reporting, exploration and monitoring use the same illustrated coordinate space."""

from tests.conftest import login
from tests.test_api import SUPERVISOR


def test_site_and_report_and_board_show_the_same_illustration(client):
    login(client, SUPERVISOR)
    site = client.get("/site?unit=DIG").text
    report = client.get("/report?asset=HYD-PU210").text
    board = client.get("/board").text

    for html in (site, report, board):
        assert 'class="refinery-artwork" href="/static/site_map/refinery-art.jpg"' in html
        assert 'data-area-sign="CLR"' in html

    assert 'id="map-base"' not in site
    assert '<image id="equipment-base"' not in site
    assert 'id="approved-labels"' not in site
    assert 'data-detail-zoom="1.35"' in site
    assert 'id="report-map" class="map-detail-zoom"' in report
    assert 'href="/site" target="_blank"' in report
