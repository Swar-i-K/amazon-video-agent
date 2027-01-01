"""Plan short AI-generated b-roll scenes (faceless, mood/lifestyle only) that a free-GPU notebook turns into clips.

The planner writes projects/<ASIN>/scenes.md. Rules baked in:
  * no visible faces (hands, silhouettes, people from behind, objects, places, light)
  * no product-performance visuals (no frost / ice / steam / instant results / before-after)
  * no text, logos, brand names, prices
  * a configurable number of 'product' scenes (animate distinct real product photos); the rest are contextual 'mood' scenes
"""
from __future__ import annotations

import re

from .common import extract_json, log
from .llm import ask
from .project import Project
from .scriptgen import assets_block, facts_yaml

DEFAULT_MAX_PRODUCT_SCENES = 6

SCENE_SYSTEM = """TOP PRIORITY — USER'S LOCKED-CAMERA EDITORIAL CAMPAIGN (overrides any conflicting generic scene convention below)

Build one cohesive, curiosity-led product campaign. The camera never moves. The product stays stationary and visually exact. Only a surrounding everyday machine or mechanism moves; in typewriter scenes, keys press one by one and paper advances slightly. For machine-led scenes, the only intended sound is the machine itself. Place the exact product inside, on, or alongside unexpected everyday machines and objects, choosing fresh, product-appropriate settings for each product. Explore typewriters, washing machines, dishwashers, printers, copiers/scanners, filing cabinets, phones, turntables, vending machines, megaphones, garment bags and unusual vehicles, plus new ideas suited to the product. These are surreal editorial sets, not product-use demonstrations. Never imply unsupported compatibility or expose a product to water, heat, pressure, impact or damaging conditions.

Build one unified campaign story that grows in scale and surprise: intimate analog object, machine reveal, printed/product-image cards, street-level curiosity, then an abundant or monumental editorial display where appropriate. Use luxury or analog editorial styling where it suits the product: espresso-brown and warm beige, milky glass and cream paper, soft diffused light, crisp preservation of existing product branding, subtle film grain. No invented text, logos, slogans, prices or promotional claims. Lead with curiosity; reveal a sale only when supported by project facts or an approved script. Use the exact product from its supplied photo, stationary and unchanged. Do not force a listed machine or scene if it is unsafe, nonsensical or misleading for the actual product. Keep every scene simple and readable in about five seconds.

You write shot descriptions for AI-generated b-roll in a faceless product video. A human reviews every scene, a video model renders each one as a 5-second clip, and the clips are cut together with real product photos.

HARD RULES
1. Every scene is FACELESS: hands, cropped bodies, silhouettes, people seen from behind or far away, objects, places and light are allowed. Never show a recognizable face, portrait, selfie or close-up of a person's face.
2. Keep scenes editorial and atmospheric, not demonstrations or proof of performance. Never show a product creating a result or claiming an outcome: no frost, ice, steam, sparks, glowing effects, instant effects, before/after, or comfort/health outcomes. A machine or mechanism may provide a surreal visual setting, but must not imply the product is designed to operate in, withstand, clean, heat, cool or otherwise work with that machine unless FACTS explicitly support it.
3. Do not invent readable words, numbers, interface copy, extra product markings or new logos. Do not introduce branded packaging, prices, shopping UI or captions. Preserve only markings already visible in the supplied source photo. A screen is allowed only when it shows a simple still image of the product, with no interface or readable writing.
4. Use a LOCKED-OFF, completely static camera as the default for this campaign style. The product stays still. In machine-led scenes, the machine or its mechanism supplies the movement (for example, typewriter keys press one by one and the paper advances slightly with each line); do not move the camera to create motion. Keep one clear visual idea and one controlled action. Avoid busy action and clutter. If a camera move is specifically necessary for a different concept, use it only when the campaign brief explicitly asks for it.
5. Write 35 to 60 words per prompt, describing the subject, distinctive placement, setting, light, camera and mood. Use a polished, cinematic commercial aesthetic; avoid generic descriptions that could fit any product.
6. type = "mood" for contextual b-roll without the actual product. type = "product" ONLY for scenes that start from one of the AVAILABLE PHOTOS, at most the number given in the request, each from a DIFFERENT photo. Product scenes should use a distinctive, product-appropriate placement or editorial composition rather than repeatedly placing the item on a plain table. Keep the real product as the hero. Keep the product stationary and the camera locked off; only a surrounding machine or mechanism may move. Use controlled reflections, rim light and shallow depth of field without camera movement. The product must retain its exact shape, proportions, colour and existing markings; do not morph, redesign, open, disassemble or animate it as though it performs a function. For product scenes set ref to that photo's id (e.g. "A03"); for mood scenes ref is "none".
7. Scenes must match the product's real category and plausible context (see FACTS). Do not invent materials, dimensions, features, accessories, compatibility, use cases or product benefits. If a placement would be unsafe, physically implausible or misleading for this product, choose a different visual concept.
8. Build visual variety across the complete set. Do not repeat the same room, surface, camera setup or placement family. Prefer distinctive environments, unusual object pairings, unexpected scale, architectural context, storage reveals, analog objects and clean multi-panel compositions when they suit the product.
9. Mood scenes should establish a relevant setting or human-scale context without showing the actual product; product scenes carry the recognizable item using their supplied photo reference.
Output ONLY JSON."""
SCHEMA = '{"scenes": [{"id": "s01", "type": "mood|product", "ref": "none|A01", "prompt": "..."}]}'

PRODUCT_PLACEMENT_GUIDE = """FIRST PRIORITY — USER'S EDITORIAL CAMPAIGN DIRECTION (apply before the placement menu below; this applies to every future product/ASIN, not to one product only)

Build one cohesive, curiosity-led editorial campaign around the exact product in FACTS and the supplied reference photos. Keep the camera completely locked off. The product remains stationary and visually faithful; only the surrounding machine or mechanism moves. For machine-led scenes, the only intended sound is the machine itself (no music, narration or unrelated sound effects); if the video model produces silent clips, treat this as a sound-design instruction for the later edit rather than claiming the generated clip contains audio.

Place the product inside, on, or alongside unexpected everyday machines and objects, selecting NEW, product-appropriate settings for each product rather than repeating the same locations every time. Creative families include washing machines, dishwashers, typewriters, printers, copiers/scanners, filing cabinets, landline or candy-bar phones, vinyl turntables, vending machines, megaphones, garment bags, and unusual vehicles. These are surreal editorial sets, not demonstrations of compatibility or product function. Do not expose the product to water, heat, pressure, impact, or other damaging conditions unless FACTS explicitly establish that it is designed for that environment. A product may appear to spin, spill out, or be surrounded by a machine only as a clearly surreal visual metaphor, never as a factual use demonstration.

Explore unexpected placement and impractical abundance at an obviously art-directed scale: for example, a vintage car packed with the product, a machine dispensing product-image cards, a printer outputting a sequence of product cards, or a filing drawer revealing an abundant, carefully arranged display. Let the sequence grow in scale and visual surprise while remaining one coherent campaign story. Use analog and luxury-editorial visual languages where appropriate: warm espresso-brown and beige, milky glass and warm cream paper, restrained film grain, soft diffused studio light, and crisp preservation of the real product's existing markings. Do not invent branding, logos, slogans, sale prices, or readable text. Preserve only branding already visible in the supplied product photo.

Lead with curiosity and reveal any sale or promotion only when the project facts or approved script actually establish one. Sale/Black Friday messages, printed cards, and promotional copy must not be invented. Human presence may be used only as faceless street-level context (for example, a person carrying an oversized stack of product-image cards); do not show identifiable faces.

When a scene uses a reference image as its composition, treat that reference as the visual source and preserve the exact product appearance, framing, and lighting. If the brief asks for a matched ending or loop, finish on the specified reference composition; do not add new objects or alter the product. Keep each generated clip simple enough to read in about five seconds. Delete or omit a concept if it does not fit the actual product safely and credibly.

Use these as a creative direction, not a rigid checklist. Choose placements that make visual sense for the actual product in FACTS and the available photo. Each product scene should have one memorable placement idea; vary ideas across the set. Do not force a category that would make the scene unsafe, nonsensical or misleading.

1. UNEXPECTED EVERYDAY MACHINES: open dishwasher racks, a dry staged washing-machine drum, a photocopier/scanner bed, a toaster-shaped display, airport security X-ray tray, coin-operated vending or soap-dispenser slot, glass vending-machine compartment, supermarket checkout scanner, mechanical cash-register drawer or bowling-alley ball-return track. Machinery is an editorial set or visual metaphor, never evidence that the product can be washed, heated, scanned, cleaned or used in it. Avoid heat, water, pressure or damaging contact for electronics, delicate items and anything not suited to that environment.
2. RETRO AND ANALOG PAIRINGS: vintage typewriter with stacked paper, landline phone or handset, keypad-era mobile phone showing a product-only still image, spinning vinyl turntable, reel-to-reel deck, split-flap departure board, classic street telephone booth, vintage camera or outdoor newsstand/magazine-rack ledge. Keep the product prominent and the analog object as framing or contrast.
3. HUGE SCALE AND ABUNDANCE: one monumental oversized hero object in a plaza or gallery, a dramatic but orderly abundance arrangement, or a classic vehicle interior/trunk art-directed as a product display. Oversized scale must read as an obvious surreal editorial illusion, not a real product dimension. Do not multiply or alter the product unless a multi-pack or multiple units are supported by the source photo or FACTS.
4. ARCHITECTURE, STREET AND STORAGE: glossy car hood, stone pavement, cobblestone crosswalk or pedestrian island, storefront or illuminated kiosk, subway turnstile/urban ledge, open wooden filing cabinet or library card-catalog drawer, architectural pedestal, courtyard or glass display vitrine. Make the environment distinctive without implying an unsupported use.
5. OFFICE, WORKSTATION AND SKETCH PAIRINGS: product resting on a vintage typewriter, copier/scanner, drafting table, sketchbook or image-only printed lookbook sheet; an exterior-design sketch may sit beside the real item. Drawings may show only the visible exterior silhouette; do not invent internal components, technical diagrams or unverified features.
6. STREET-LEVEL HUMAN SCALE: a cropped, faceless person carrying oversized product-photo boards or prints, or a product staged at pedestrian scale against urban architecture. Keep people secondary and unidentifiable; avoid visible faces.
7. GRID, COLLAGE AND MULTI-ANGLE SHOWCASES: clean 2x2 or 3x3 contact-sheet grid, six-panel modular tile grid, split-screen macro-and-wide composition, isometric display-cube array, or synchronized angle showcase. An exploded or separated view is allowed only when the supplied photos clearly show those exact removable parts; never invent internals. Keep panels coherent, with no captions or interface text.
8. OTHER UNEXPECTED EDITORIAL PAIRINGS: a product under a glass cloche/terrarium dome with miniature scenery, on a narrow mechanical ledge, inside a pull-out drawer reveal, or framed by an unusual everyday object. Use a clear visual connection, not random prop clutter.

For a set with 4 or more product scenes, aim for at least 3 different placement families; with 6 product scenes, aim for 4 or more. Do not repeat one family more than twice. Across all scenes, avoid defaulting to plain tabletop packshots. Keep every concept visually clear enough to understand in a five-second clip. A placement is an editorial visual, not a claim about product function or compatibility."""

FACE_WORDS = r"\b(face|faces|facial|smile|smiling|smiles|portrait|selfie|eyes?|lips|beaming|grinning|looking at (the )?camera)\b"
CLAIM_WORDS = (r"\b(frost|frosty|icy|ice|ice[- ]cold|steam|steaming|sparkl\w*|magic\w*|miracle|instant\w*|before and after|"
               r"cools? (down )?(instantly|immediately)|relief|sweat\w*|heat ?stroke|sunburn\w*)\b")
OTHER_BAD = r"(\$\s?\d|\b(price|sale|discount|deal|amazon|logo|brand|text overlay|caption|subtitle|label|packaging)\b)"


def check_prompt(text: str) -> list[str]:
    bad = []
    if re.search(FACE_WORDS, text, re.I):
        bad.append("mentions a face")
    if re.search(CLAIM_WORDS, text, re.I):
        bad.append("shows or implies a product effect")
    if re.search(OTHER_BAD, text, re.I):
        bad.append("mentions price/brand/text")
    return bad


def generate_scenes(project: Project, cfg: dict, entries: list[dict], n: int = 10) -> list[dict]:
    photos = [e for e in entries if e["usable"] and e["kind"] == "image"]
    max_prod = int(cfg.get("scenes", {}).get("max_product_scenes", DEFAULT_MAX_PRODUCT_SCENES))
    user = (f"FIRST PRIORITY — FOLLOW THIS EDITORIAL CAMPAIGN DIRECTION BEFORE ALL OTHER PROMPT CONTENT:\n{PRODUCT_PLACEMENT_GUIDE}\n\n"
            f"FACTS:\n{facts_yaml(project)}\n\nAVAILABLE PHOTOS:\n{assets_block(photos)}\n\n"
            f"Write {n} scenes. Use up to {max_prod} product scenes, each anchored to a different available photo. "
            f"Make product scenes visually distinctive and varied; mood scenes provide relevant context without showing the actual product. "
            f"Respect all FACTS and safety constraints. Return JSON in this shape:\n{SCHEMA}")
    data = None
    for attempt in range(3):
        try:
            data = extract_json(ask(cfg["llm"]["model"], SCENE_SYSTEM, user, max_tokens=5000, temperature=0.8))
            if isinstance(data, dict) and isinstance(data.get("scenes"), list) and data["scenes"]:
                break
        except Exception as e:
            log(f"  scene reply unreadable ({e}); retrying")
        data = None
        user += "\n\nIMPORTANT: reply with ONLY one compact JSON object in the shape above."
    if not data:
        raise RuntimeError("The model did not return usable scenes after 3 tries. Try again or choose another model.")
    by_id = {e["id"]: e for e in photos}
    scenes, n_prod, used_refs = [], 0, set()
    for i, s in enumerate(data["scenes"], 1):
        prompt = re.sub(r"\s+", " ", str(s.get("prompt", ""))).strip()
        if not prompt:
            continue
        issues = check_prompt(prompt)
        if issues:
            log(f"  dropped scene {i}: {', '.join(issues)}")
            continue
        typ, ref = str(s.get("type", "mood")).lower(), str(s.get("ref", "none"))
        if typ == "product":
            if ref not in by_id or n_prod >= max_prod or ref in used_refs:
                typ, ref = "mood", "none"
                log(f"  scene {i}: product scene converted to mood (bad or repeated photo, or too many)")
            else:
                n_prod += 1
                used_refs.add(ref)
        else:
            typ, ref = "mood", "none"
        scenes.append({"id": "", "type": typ, "ref": by_id[ref]["file"] if typ == "product" else "none", "prompt": prompt})
    scenes.sort(key=lambda s: s["type"] != "product")      # polished product-ad clips first
    for i, s in enumerate(scenes, 1):
        s["id"] = f"s{i:02d}"
    return scenes


def scenes_to_md(scenes: list[dict], project: Project) -> str:
    L = [f"# SCENES for {project.asin}  (AI-generated clips, about 5 seconds each)",
         "# Next: run notebooks/make_ai_clips.ipynb on a free GPU (Kaggle or Colab). It writes ai_s01.mp4 ... into assets/.",
         "# Edit prompts freely. Keep scenes faceless and fact-safe; vary product placements and avoid unsupported product-use demonstrations. Delete a line to skip a scene.",
         "# Format:  [id] type: mood|product | ref: none|photo file name | prompt: ...",
         ""]
    for s in scenes:
        L.append(f"[{s['id']}] type: {s['type']} | ref: {s['ref']} | prompt: {s['prompt']}")
    return "\n".join(L) + "\n"


def md_to_scenes(md: str) -> list[dict]:
    out = []
    for line in md.splitlines():
        m = re.match(r"^\[(\w+)\]\s*type:\s*(\w+)\s*\|\s*ref:\s*([^|]+?)\s*\|\s*prompt:\s*(.+)$", line.strip())
        if m:
            out.append({"id": m.group(1), "type": m.group(2).lower(), "ref": m.group(3).strip(), "prompt": m.group(4).strip()})
    return out
