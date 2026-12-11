from pathlib import Path
from types import SimpleNamespace

from PIL import Image

from adagent.thumbnail import generate_thumbnail


def test_generates_1280x720_thumbnail_from_product_photo(tmp_path):
    assets = tmp_path / "assets"
    out = tmp_path / "out"
    assets.mkdir()
    out.mkdir()
    Image.new("RGB", (900, 900), (235, 235, 235)).save(assets / "hero.jpg")

    project = SimpleNamespace(
        asin="TEST123",
        dir=tmp_path,
        assets_dir=assets,
        out_dir=out,
        compare=None,
        facts={"product_name": "Test Product", "short_name": "Test", "category": "Home"},
    )
    entries = [{"usable": True, "kind": "image", "file": "hero.jpg", "width": 900, "height": 900}]

    result = generate_thumbnail(project, {"video": {"template": "best"}, "templates": {"best": {"accent": [255, 176, 0]} }},
                               {"title": "A Better Product for Everyday Use"}, entries, tmp_path / "video.mp4")

    assert result == out / "thumbnail.png"
    with Image.open(result) as thumbnail:
        assert thumbnail.size == (1280, 720)
        assert thumbnail.format == "PNG"
