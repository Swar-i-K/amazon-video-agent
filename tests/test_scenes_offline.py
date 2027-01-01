"""Offline test of scene planning + AI-scene labelling.   python tests/test_scenes_offline.py  (run make_fixture.py first)"""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from adagent import assets as A
from adagent import cli
from adagent import scenes as SC
from adagent.common import load_config
from adagent.project import load_project

cfg = load_config()
cfg["scenes"]["max_product_scenes"] = 2          # the shipped default is higher; this test checks the cap itself
p = load_project("TEST000001")

# --- prompt rules
# The generator must have a varied product-placement vocabulary, not only generic tabletop/lifestyle shots.
placement_guide = SC.PRODUCT_PLACEMENT_GUIDE.lower()
for concept in ("washing-machine", "typewriter", "turntable", "filing cabinet", "storefront", "oversized", "contact-sheet"):
    assert concept in placement_guide, concept
assert "different placement families" in placement_guide
assert "locked-off" in SC.SCENE_SYSTEM.lower()
assert "first priority" in placement_guide
assert SC.SCENE_SYSTEM.lower().startswith("top priority")
assert "camera never moves" in SC.SCENE_SYSTEM.lower()
assert "only a surrounding machine or mechanism moves" in SC.SCENE_SYSTEM.lower()
assert "every generated scene is a product showcase" in SC.SCENE_SYSTEM.lower()
assert "slow orbit, dolly or push-in" not in SC.SCENE_SYSTEM.lower()
assert "only intended sound is the machine itself" in placement_guide
assert SC.check_prompt("A smiling woman looks at the camera")                  # face
assert SC.check_prompt("Frost spreads across the towel instantly")             # product effect
assert SC.check_prompt("A box with the brand logo and a $19 price")            # brand/price/text
assert not SC.check_prompt("Hands from behind arrange a folded cloth beside a gym bag in warm morning light, locked-off camera")

good = "A sunlit park path at golden hour, long shadows, locked-off camera, calm mood"
reply = {"scenes": [
    {"id": "s01", "type": "mood", "ref": "none", "prompt": good},
    {"id": "s02", "type": "mood", "ref": "none", "prompt": "Close-up of a smiling face in the sun"},          # dropped
    {"id": "s03", "type": "mood", "ref": "none", "prompt": "Ice crystals form on the fabric, steam rising"},  # dropped
    {"id": "s04", "type": "product", "ref": "A01", "prompt": "Product stays still beside a typewriter; keys press one by one, locked-off camera, soft window light"},
    {"id": "s05", "type": "product", "ref": "A02", "prompt": "Product stays still beside a turntable; the record rotates, locked-off camera, soft light"},
    {"id": "s06", "type": "product", "ref": "A03", "prompt": "Product stays still in an open filing drawer, locked-off camera, soft light"},      # 3rd product -> mood
    {"id": "s07", "type": "product", "ref": "A99", "prompt": "Product stays still beside a printer, paper advances, locked-off camera, gentle light"},    # bad ref -> mood
    {"id": "s08", "type": "mood", "ref": "none", "prompt": "Gym bag open on a bench, towel corner visible, locked-off camera, soft light"},
]}
SC.ask = lambda *a, **k: json.dumps(reply)
entries = A.build_index(p, cfg, vision=False)
scenes = SC.generate_scenes(p, cfg, entries, n=8)
assert len(scenes) == 6, [s["id"] for s in scenes]
assert all(s["type"] == "product" for s in scenes)
first_photo = next((e for e in entries if e["usable"] and e["kind"] == "image"), None)
expected_ref = first_photo["file"] if first_photo else "none"
assert all(s["ref"] == expected_ref for s in scenes)
# No eligible product photos must not block or downgrade product-showcase prompts.
no_photo_scenes = SC.generate_scenes(p, cfg, [], n=3)
assert len(no_photo_scenes) == 6
assert all(s["type"] == "product" and s["ref"] == "none" for s in no_photo_scenes)
assert [s["id"] for s in scenes] == [f"s0{i}" for i in range(1, 7)]

md = SC.scenes_to_md(scenes, p)
back = SC.md_to_scenes(md)
assert back == scenes, "markdown round-trip must be lossless"

# --- CLI command writes the file and refuses to overwrite without --force
(Path(p.dir) / "scenes.md").unlink(missing_ok=True)
cli.main(["scenes", "TEST000001", "--no-vision"])
assert (p.dir / "scenes.md").exists()
try:
    cli.main(["scenes", "TEST000001", "--no-vision"])
    raise AssertionError("should refuse to overwrite")
except SystemExit as e:
    assert "already exists" in str(e)

# --- ai_* clips are allowed even when 'shows_product' is false (mood b-roll), other clips are not
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=24", "-t", "6",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(p.assets_dir / "ai_s01.mp4")], check=True)
A.describe = lambda cfg, frames, kind: {"description": "sunlit park path", "shows_product": False, "has_human_face": False,
                                        "has_price_or_rating_ui": False, "has_third_party_logo_or_watermark": False}
(p.cache_dir / "assets_index.json").unlink(missing_ok=True)
ents = A.build_index(p, cfg, vision=True)
by = {e["file"]: e for e in ents}
assert by["ai_s01.mp4"]["usable"], by["ai_s01.mp4"]
assert not by["clip_a_landscape.mp4"]["usable"] and "product" in by["clip_a_landscape.mp4"]["reason"]
print("OK - scene planning: unsafe prompts dropped, product scenes capped at 2, md round-trip, CLI, ai_* clips allowed")
