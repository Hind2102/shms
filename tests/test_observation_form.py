from html.parser import HTMLParser

from tests.conftest import login
from tests.test_api import REPORTER, create


class Inputs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.attributes = []

    def handle_starttag(self, tag, attrs):
        self.attributes.append((tag, dict(attrs)))


def test_confirm_form_has_one_description_and_native_fallback(client):
    draft = create(client).json()
    login(client, REPORTER)
    page = client.get(f"/hazards/{draft['id']}/confirm")
    parser = Inputs()
    parser.feed(page.text)
    assert page.status_code == 200
    assert any(a.get("data-endpoint") == f"/hazards/{draft['id']}/observations" for _, a in parser.attributes)
    fields = [a for tag, a in parser.attributes if tag == "textarea" and a.get("name") == "assessment_note"]
    assert len(fields) == 1 and fields[0]["maxlength"] == "4000"
    assert any(a.get("id") == "cat" and a.get("name") == "category_code" for _, a in parser.attributes)
