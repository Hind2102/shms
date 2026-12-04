"""The shared map keeps printed signs separate from the selectable equipment layer."""

from xml.etree import ElementTree

from PIL import Image

from shms.settings import PACKAGE_DIR
from shms.web.pages import templates


def test_illustration_and_overview_labels_have_independent_layers():
    markup = templates.get_template("_illustrated_art.html").render()
    art = ElementTree.fromstring(f"<svg>{markup}</svg>")
    image = art.find(".//image[@class='refinery-artwork']")
    assert image is not None
    path = PACKAGE_DIR / image.attrib["href"].removeprefix("/")
    with Image.open(path) as raster:
        assert raster.size == (1672, 941)
    labels = art.find(".//g[@class='refinery-area-labels']")
    assert labels is not None
    signs = {sign.get("data-area-sign"): " ".join(sign.itertext()).split() for sign in labels}
    assert signs["CLR"] == ["02", "Clarification"]
    assert signs["DIG"] == ["01", "Digestion"]
    assert signs["PRC"] == ["03", "Hydrate", "&", "precipitation"]
    assert signs["CAL"] == ["04", "Calcination"]
    assert "/static/site_map/approved_refinery.png" not in markup
    assert "equipment_plan.svg" not in markup


def test_illustration_retains_legacy_fallback_on_request():
    markup = templates.get_template("_illustrated_art.html").render(map_legacy_fallback=True)
    art = ElementTree.fromstring(f"<svg>{markup}</svg>")
    assert art[0].get("href") == "/static/site_map/approved_refinery.png"
    assert art[1].get("class") == "refinery-artwork"
