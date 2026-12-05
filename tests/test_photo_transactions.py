"""A report or closure photo follows the outcome of its database transaction."""

import pytest
from sqlalchemy import event, select, text
from sqlalchemy.orm import Session

from shms.models import Hazard
from shms.web.pages import _level
from tests.conftest import CLOSE, OPEN_RESPONSE, BrowserClient, jpeg_bytes, login
from tests.test_api import OWNER_DIG, REPORTER, create, h


@pytest.mark.parametrize("action", ["report", "confirm", "close"])
@pytest.mark.parametrize("failure", ["event_insert", "before_commit", "after_commit"])
def test_photo_ownership_after_transaction_error(app, db, settings, action, failure):
    with BrowserClient(app, raise_server_exceptions=False) as client:
        case_id = None
        fields = {"time_unknown": True, "area_id": 3, "idem_key": "photo-failure"}
        photo_field = "photo"
        route = "/report"
        if action != "report":
            draft = create(client).json()
            case_id = draft["id"]
            details = {"category_code": "no_hard_hat", "consequence": 2, "likelihood": 1}
            if action == "confirm":
                fields = {
                    **details,
                    **CLOSE,
                    "assessment_note": "Observed exposure before repair.",
                    "fixed_on_spot": True,
                    "closure_action": "Guard replaced",
                }
                photo_field = "closure_photo"
            else:
                saved = client.post(
                    f"/api/hazards/{case_id}/confirm", headers=h(REPORTER), json={**OPEN_RESPONSE, **details}
                )
                assert saved.status_code == 200
                fields = {**CLOSE, "action": "Guard replaced"}
            route = f"/hazards/{case_id}/{action}"
        actor = OWNER_DIG if action == "close" else REPORTER
        login(client, actor)
        baseline = set(settings.upload_dir.iterdir())
        previous = client.get(f"/api/hazards/{case_id}", headers=h(actor)).json() if case_id else None
        if failure == "event_insert":
            db.execute(
                text("""
                CREATE TRIGGER fail_photo_event BEFORE INSERT ON hazard_events
                BEGIN SELECT RAISE(ABORT, 'test event unavailable'); END
            """)
            )
            db.commit()
        else:

            def interrupt_commit(_session):
                raise RuntimeError("Simulated commit acknowledgement failure")

            event.listen(Session, failure, interrupt_commit)
        try:
            response = client.post(
                route, data=fields, files={photo_field: ("evidence.jpg", jpeg_bytes("blue"), "image/jpeg")}
            )
        finally:
            if failure != "event_insert":
                event.remove(Session, failure, interrupt_commit)
        assert response.status_code == 500
        db.expire_all()
        case = (
            db.get(Hazard, case_id) if case_id else db.scalar(select(Hazard).where(Hazard.idem_key == "photo-failure"))
        )
        new_photos = set(settings.upload_dir.iterdir()) - baseline
        if failure == "after_commit":
            assert case is not None
            evidence = case.photo_path if action == "report" else case.closure_photo_path
            assert evidence and new_photos == {settings.upload_dir / evidence}
            if action != "report":
                assert case.status.value == "pending_verification" and case.events[-1].kind == "closed"
        else:
            assert not new_photos
            if case_id:
                assert client.get(f"/api/hazards/{case_id}", headers=h(actor)).json() == previous
            else:
                assert case is None


def test_residual_levels_reject_non_decimal_digit_text():
    assert _level("²") is None
    assert _level("invalid") is None
    assert _level(" 5 ") == 5
