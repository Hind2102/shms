import re
import xml.etree.ElementTree as ET

from tests.conftest import login


def test_entrance_workspace_and_board_share_a_local_mark(client):
    mark_url = "/static/shms-mark.svg"
    mark = client.get(mark_url)
    assert mark.status_code == 200
    assert mark.headers["content-type"].startswith("image/svg+xml")
    entrance = client.get("/login")
    login(client, 8)
    for page in (entrance, client.get("/process"), client.get("/board")):
        assert page.status_code == 200
        assert f'rel="icon" type="image/svg+xml" href="{mark_url}"' in page.text
        if page is not entrance:
            assert f'class="shms-mark" src="{mark_url}" alt=""' in page.text


def test_entrance_mark_uses_original_geometry_and_fixed_white_ink(client):
    entrance = client.get("/login")
    url = re.search(r'<img class="shms-mark" src="([^"]+)"', entrance.text)[1]
    svg = ET.fromstring(client.get(url).content)
    original = ET.fromstring(client.get("/static/shms-mark.svg").content)
    paths = svg.findall("{*}path")
    assert [p.get("d") for p in paths] == [p.get("d") for p in original.findall("{*}path")]
    assert [p.get("stroke") for p in paths] == ["#fff", "#ed9a0b", "#fff"]
    assert svg.find("{*}circle").get("fill") == "#fff"
    assert svg.find("{*}style") is None
