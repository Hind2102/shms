from fastapi.testclient import TestClient
from PIL import Image

from shms.main import create_app
from shms.settings import override_settings


def test_entrance_image_uses_only_the_configured_file_or_the_bundled_map(settings, tmp_path):
    image_path = tmp_path / "entrance.jpg"
    original = settings.site_photo
    try:
        override_settings(site_photo=image_path)
        with TestClient(create_app(database_url="sqlite://", seed_demo=False)) as browser:
            fallback = browser.get("/site-photo")
            assert fallback.status_code == 200
            assert fallback.headers["content-type"] == "image/webp"
            assert fallback.content[:4] == b"RIFF"
            Image.new("RGB", (30, 20), "navy").save(image_path)
            photo = browser.get("/site-photo", params={"path": "different-file"})
            assert photo.headers["content-type"] == "image/jpeg"
            assert photo.content == image_path.read_bytes()
    finally:
        override_settings(site_photo=original)
