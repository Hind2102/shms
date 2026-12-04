"""The shared shell reflects the user's role on desktop and phone and preserves filtered returns."""

import re

import pytest

from tests.conftest import login
from tests.test_api import OWNER_DIG, REPORTER, SUPERVISOR

MANAGER = 9


@pytest.mark.parametrize(
    ("user_id", "destination"),
    [
        (REPORTER, "My reports"),
        (OWNER_DIG, "Area actions"),
        (SUPERVISOR, "Verification queue"),
        (MANAGER, "Management overview"),
    ],
)
def test_navigation_shares_core_actions_and_identifies_role_work(client, user_id, destination):
    login(client, user_id)
    page = client.get("/process").text
    for menu_name in ("Main", "Main (phone)"):
        menu = page.split(f'<nav aria-label="{menu_name}"')[1].split("</nav>")[0]
        for label in ("Home", "Report a hazard", "Site map", destination):
            assert f"<span>{label}</span>" in menu
        assert menu.count('aria-current="page"') == 1
        assert '<a href="/process" aria-current="page">' in menu
        for other in {"My reports", "Area actions", "Verification queue", "Management overview"} - {destination}:
            assert f"<span>{other}</span>" not in menu
    assert 'class="workspace-brand"' in page
    assert "Role selection" not in page


def test_detail_return_preserves_filters_and_defaults_to_role_when_opened_directly(client):
    login(client, REPORTER)
    listing = client.get("/hazards?q=&area=DIG").text
    case = re.search(r'href="(/hazards/\d+)"', listing)[1]
    response = client.get(case, headers={"Referer": str(client.base_url) + "/hazards?area=DIG&status=open"})
    assert '<a class="context-return" href="/hazards?area=DIG&amp;status=open">' in response.text
    for referrer in ("https://elsewhere.example/hazards", "https://[", str(client.base_url) + "/logout", ""):
        response = client.get(case, headers={"Referer": referrer})
        assert '<a class="context-return" href="/work#my-reports">' in response.text
