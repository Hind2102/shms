"""A lone hand can be marked only when its own recorded PPE result supports it."""

import pytest
from sqlalchemy import select

from shms.detection.base import Box
from shms.detection.rules import DEFAULT_RULES
from shms.detection.yolo import YoloDetector
from shms.models import Area
from shms.web import pages
from tests.conftest import jpeg_bytes, login
from tests.test_api import REPORTER


@pytest.mark.parametrize("kind", ["bare_hand", "matched_glove", "no_hand"])
def test_glove_review_uses_local_hand_evidence_without_requiring_a_person(client, db, monkeypatch, kind):
    hand = Box("hands", 0.87, 0.63, 0.17, 0.89, 0.46)
    glove = Box("gloves", 0.92, 0.64, 0.18, 0.87, 0.43)
    boxes = {"bare_hand": [hand], "matched_glove": [hand, glove], "no_hand": []}[kind]
    detector = object.__new__(YoloDetector)
    detector.name = "yolo:sh17_yolo9e"
    detector.weights_sha256 = "a" * 64
    detector.rules = DEFAULT_RULES
    monkeypatch.setattr(detector, "boxes", lambda path: boxes)
    monkeypatch.setattr(pages, "run_detector", detector.detect)
    login(client, REPORTER)
    area = db.scalar(select(Area).where(Area.code == "DIG"))
    response = client.post(
        "/report",
        data={"time_unknown": True, "area_id": area.id},
        files={"photo": ("hand.jpg", jpeg_bytes(size=(240, 400)), "image/jpeg")},
    )
    assert response.status_code == 200
    visible = response.text.split('<details id="photo-check-details">')[0]
    assert 'class="ppe-picture"' in visible
    if kind == "bare_hand":
        assert 'data-region="hand"' in visible
        assert '<span class="ppe-caption">Possible missing gloves</span>' in visible
        assert "No assessable PPE evidence" not in visible
    else:
        assert "data-region=" not in visible
        assert 'aria-label="Enlarge observation photo"' in visible
        if kind == "matched_glove":
            assert "matched a glove" in visible
        else:
            assert "did not locate a hand" in visible and "manually" in visible
