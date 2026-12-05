"""What the employee can review and recover from the native confirmation page."""

import json
import re

import pytest

from shms.models import Hazard
from tests.conftest import login
from tests.test_api import REPORTER, create


def test_manual_hazard_and_both_axes_start_unselected_even_with_an_offer(client):
    case = create(client).json()
    assert case["ai_top_code"] == "no_hard_hat"
    login(client, REPORTER)
    page = client.get(f"/hazards/{case['id']}/confirm").text
    assert "Has the hazard been corrected?" in page and "cannot establish scene safety" in page
    assert 'id="confirm-suggestion"' in page
    select = page.split('id="cat"', 1)[1].split("</select>", 1)[0]
    assert not re.search(r'<option value="[^"]+"[^>]* selected', select)
    assert not re.search(r'<input[^>]+name="consequence"[^>]* checked', page)
    likelihood = page.split('id="likelihood"', 1)[1].split("</select>", 1)[0]
    assert not re.search(r'<option value="[1-5]"[^>]* selected', likelihood)
    assert 'name="assessment_note"' in page and 'name="description"' not in page


def test_native_retry_renders_selected_branch_notes_and_levels_without_javascript(client):
    case = create(client).json()
    login(client, REPORTER)
    data = {
        "action_path": "corrected",
        "combined_observation": True,
        "category_code": "floor_liquid",
        "assessment_note": "A wet access route makes a slip plausible.",
        "consequence": 3,
        "likelihood": 2,
        "closure_action": "Repaired the leaking seal.",
        "control_type": "engineering",
        "residual_consequence": 2,
        "residual_likelihood": 1,
        "observed_at": "2026-11-01T09:00:00+04:00",
    }
    page = client.post(f"/hazards/{case['id']}/confirm", data=data).text
    assert "alternative inspection evidence" in page
    assert re.search(r'<input id="fixed"[^>]* checked', page)
    assert re.search(r'<option value="floor_liquid" selected', page)
    assert re.search(r'<input[^>]*name="consequence" value="3"[^>]* checked', page)
    assert re.search(r'<textarea id="act"[^>]*>Repaired the leaking seal\.</textarea>', page)
    assert 'value="2026-11-01T09:00:00+04:00"' in page


@pytest.mark.parametrize(
    ("prediction", "expected"),
    [("no", "No gap flagged for hard hat."), (None, "No assessable PPE evidence")],
)
def test_rendered_finding_distinguishes_visible_negative_from_missing_evidence(client, db, prediction, expected):
    case = db.get(Hazard, create(client, name="empty_clean.jpg").json()["id"])
    case.ai_model = "recorded-detector"
    case.feedback_execution = json.dumps(
        {
            code: {"status": "ran", "prediction": prediction if code == "no_hard_hat" else None}
            for code in case.area.check_codes
        }
    )
    db.commit()
    login(client, REPORTER)
    page = client.get(f"/hazards/{case.id}/confirm").text
    assert expected in page
    assert 'id="confirm-suggestion"' not in page and 'id="cat"' in page
    assert ("Other checks have no comparable result" in page) == (prediction == "no")
