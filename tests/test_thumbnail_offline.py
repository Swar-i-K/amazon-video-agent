"""Offline test of the YouTube thumbnail (no API, no video needed):
    python tests/test_thumbnail_offline.py
Also works with pytest."""
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image

from adagent.thumbnail import generate_thumbnail

CFG = {"video": {"template": "best"}, "templates": {"best": {"accent": [255, 176, 0]}}}


def _product(root: Path, name: str, color) -> SimpleNamespace:
    assets, out = root / name / "assets", root / name / "out"
    assets.mkdir(parents=True), out.mkdir(parents=True)
    Image.new("RGB", (900, 900), color).save(assets / "hero.jpg")
    return SimpleNamespace(asin=name, dir=root / name, assets_dir=assets, out_dir=out, compare=None,
                           facts={"product_name": f"Product {name}", "short_name": name, "category": "Home"})


def _entries(product_no=None):
    e = {"usable": True, "kind": "image", "file": "hero.jpg", "width": 900, "height": 900}
    if product_no:
        e["product"] = str(product_no)
    return e


def run() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        # single product
        single = _product(root, "S1", (235, 235, 235))
        res = generate_thumbnail(single, CFG, {"title": "A Better Product for Everyday Use"}, [_entries()], root / "none.mp4")
        assert res == single.out_dir / "thumbnail.png"
        with Image.open(res) as im:
            assert im.size == (1280, 720) and im.format == "PNG"
            # the decorative circles must be translucent: the lower-right corner stays dark, not solid white/orange
            assert sum(im.convert("RGB").getpixel((1250, 690))) < 250, "decorative circle is opaque"

        # comparison with the longest label: the badge must be wide enough for its text
        a, b = _product(root, "C1", (200, 220, 240)), _product(root, "C2", (240, 220, 200))
        cmp_project = SimpleNamespace(
            asin="CMP", dir=root / "CMP", assets_dir=a.assets_dir, out_dir=a.out_dir, facts={"product_name": "Pair"},
            compare={"kind": "compare", "products": [SimpleNamespace(asin="C1", assets_dir=a.assets_dir, facts=a.facts),
                                                      SimpleNamespace(asin="C2", assets_dir=b.assets_dir, facts=b.facts)]})
        res = generate_thumbnail(cmp_project, CFG, {"title": "Which One Should You Buy?"}, [_entries(1), _entries(2)], root / "none.mp4")
        with Image.open(res) as im:
            assert im.size == (1280, 720)
            # right end of the badge row: just past the badge there must be background again, not accent colour
            assert im.convert("RGB").getpixel((700, 111)) != (255, 176, 0)

        # nothing to show: clear error (the CLI catches it so the video is never lost)
        empty = _product(root, "E1", (0, 0, 0))
        (empty.assets_dir / "hero.jpg").unlink()
        try:
            generate_thumbnail(empty, CFG, {"title": "x"}, [], root / "none.mp4")
        except RuntimeError as exc:
            assert "thumbnail" in str(exc)
        else:
            raise AssertionError("expected a RuntimeError when no photo or video frame exists")
    print("OK - thumbnail: 1280x720 PNG, single + comparison layouts, translucent decoration, badge fits text, clear error when empty")


def test_shorts_thumbnail_is_portrait(monkeypatch):
    import importlib
    import adagent.thumbnail as thumb
    monkeypatch.setenv("SHORTS_FORMAT", "true")
    importlib.reload(thumb)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        single = _product(root, "S2", (235, 235, 235))
        result = thumb.generate_thumbnail(single, CFG, {"title": "A Better Product for Everyday Use"}, [_entries()], root / "none.mp4")
        with Image.open(result) as im:
            assert im.size == (2160, 3840) and im.format == "PNG"
    monkeypatch.delenv("SHORTS_FORMAT", raising=False)
    importlib.reload(thumb)


def test_thumbnail():          # pytest entry point
    run()


if __name__ == "__main__":
    run()
