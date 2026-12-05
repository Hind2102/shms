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
        assert 'rel="icon" type="image/png" sizes="32x32" href="/static/shms-bracket-32.png?v=clear-2"' in page.text
        assert 'rel="apple-touch-icon" sizes="180x180" href="/static/shms-bracket-180.png?v=clear-2"' in page.text
        assert f'class="shms-mark" src="{mark_url}" alt=""' in page.text


def test_entrance_uses_the_navy_and_amber_mark_without_a_panel(client):
    entrance = client.get("/login")
    url = re.search(r'<img class="shms-mark" src="([^"]+)"', entrance.text)[1]
    svg = ET.fromstring(client.get(url).content)
    assert svg.find("{*}rect") is None
    paths = svg.findall("{*}path")
    assert [p.get("stroke") for p in paths] == ["var(--ink)", "#ed9a0b", "var(--ink)"]
    assert "#102b43" in svg.find("{*}style").text
    assert svg.find("{*}circle").get("fill") == "var(--ink)"
    assert entrance.text.index('<main id="main"') < entrance.text.index('class="entrance-mark"')


def test_safari_icon_files_are_public_and_use_the_bracketed_mark(client):
    for url, size in (("/static/shms-bracket-32.png?v=clear-2", 32), ("/static/shms-bracket-180.png?v=clear-2", 180)):
        result = client.get(url, follow_redirects=False)
        assert result.status_code == 200
        assert result.headers["content-type"] == "image/png"
        icon = Image.open(io.BytesIO(result.content)).convert("RGBA")
        assert icon.size == (size, size)
        # Open space between brackets and inside the triangle must show the surface below.
        for x, y in ((0, 0), (0.50, 0.05), (0.40, 0.59)):
            assert icon.getpixel((int(x * size), int(y * size)))[3] == 0
        for x, y, expected in (
            (0.17, 0.10, (16, 43, 67)),
            (0.50, 0.24, (237, 154, 11)),
        ):
            actual = icon.getpixel((int(x * size), int(y * size)))
            assert actual[3] >= 200
            assert max(abs(a - b) for a, b in zip(actual[:3], expected, strict=True)) < 45

    fallback = client.get("/favicon.ico", follow_redirects=False)
    assert fallback.status_code == 200
    with Image.open(io.BytesIO(fallback.content)) as icon:
        assert icon.format == "ICO"
        assert {(16, 16), (32, 32)} <= icon.ico.sizes()
        for size in icon.ico.sizes():
            frame = icon.ico.getimage(size).convert("RGBA")
            assert frame.getpixel((0, 0))[3] == 0
            assert frame.getpixel((size[0] // 2, 0))[3] == 0
    assert client.get("/apple-touch-icon.png").content == client.get("/static/shms-bracket-180.png?v=clear-2").content
