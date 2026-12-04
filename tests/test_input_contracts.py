import pytest
from pydantic import TypeAdapter, ValidationError

from shms import auth
from shms.web.deps import MAX_RECORD_ID, RecordId


def test_signed_form_token_accepts_only_ascii_text(settings):
    token = auth.new_csrf_token()
    assert auth.csrf_valid(token, token)
    for value in (None, b"form value", object(), "café"):
        assert not auth.csrf_valid(token, value)
    assert not auth.csrf_valid("café", token)


def test_record_identifier_matches_positive_storage_range():
    adapter = TypeAdapter(RecordId)
    assert adapter.validate_python("1") == 1
    assert adapter.validate_python(str(MAX_RECORD_ID)) == MAX_RECORD_ID
    for value in (0, -1, MAX_RECORD_ID + 1):
        with pytest.raises(ValidationError):
            adapter.validate_python(value)
