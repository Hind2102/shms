import io
import re
import xml.etree.ElementTree as ET

from PIL import Image

from tests.conftest import login


def test_entrance_workspace_and_board_share_a_local_mark(client):
    mark_url = "/static/shms-mark.svg?v=brackets-1"
    mark = client.get(mark_url)
    assert mark.status_code == 200
    assert mark.headers["content-type"].startswith("image/svg+xml")
    entrance = client.get("/login")
    login(client, 8)
    for page in (entrance, client.get("/process"), client.get("/board")):
        assert page.status_code == 200
        assert 'rel="icon" type="image/png" sizes="32x32" href="/static/shms-bracket-32.png"' in page.text
        assert 'rel="apple-touch-icon" sizes="180x180" href="/static/shms-bracket-180.png"' in page.text
        if page is entrance:
            assert 'src="/static/shms-mark-white.svg?v=brackets-1"' in page.text
        else:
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


def test_safari_icon_files_are_public_and_use_the_bracketed_mark(client):
    for url, size in (("/static/shms-bracket-32.png", 32), ("/static/shms-bracket-180.png", 180)):
        result = client.get(url, follow_redirects=False)
        assert result.status_code == 200
        assert result.headers["content-type"] == "image/png"
        icon = Image.open(io.BytesIO(result.content)).convert("RGB")
        assert icon.size == (size, size)
        # Sample the background, upper-left bracket and tip of the warning triangle.
        for x, y, expected in (
            (0.50, 0.05, (16, 43, 67)),
            (0.17, 0.10, (255, 255, 255)),
            (0.50, 0.24, (237, 154, 11)),
        ):
            actual = icon.getpixel((int(x * size), int(y * size)))
            assert max(abs(a - b) for a, b in zip(actual, expected, strict=True)) < 45

    fallback = client.get("/favicon.ico", follow_redirects=False)
    assert fallback.status_code == 200
    with Image.open(io.BytesIO(fallback.content)) as icon:
        assert icon.format == "ICO"
        assert {(16, 16), (32, 32)} <= icon.ico.sizes()
    assert client.get("/apple-touch-icon.png").content == client.get("/static/shms-bracket-180.png").content
