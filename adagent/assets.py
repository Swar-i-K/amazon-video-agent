"""Scan project assets, describe them, and screen out unusable footage.

Screening rules:
  * visible prices / star ratings / review text / buy buttons -> excluded
  * neither the product nor a genuine product-specific component / feature detail -> excluded
  * legitimate close-ups and internal views (for example filters, fan assemblies, motors, vents, control panels or other product parts) count as showing the product when they clearly belong to that product
Override a false positive by listing the filename under assets_allow in facts.yaml.
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

from .common import extract_json, log, sha1_file, video_info
from .llm import DailyLimitError, ask
from .project import Project

IMG_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
VID_EXT = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi"}
VISION_RULES_VERSION = 2


def load_image_bgr(path) -> np.ndarray:
    im = Image.open(path)
    im = ImageOps.exif_transpose(im)
    if im.mode in ("RGBA", "LA", "P"):
        bg = Image.new("RGB", im.size, (255, 255, 255))
        im = im.convert("RGBA")
        bg.paste(im, mask=im.split()[-1])
        im = bg
    else:
        im = im.convert("RGB")
    return cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)


def sample_frames(path, n: int = 4) -> list[np.ndarray]:
    cap = cv2.VideoCapture(str(path))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    frames = []
    for i in range(n):
        pos = int(total * (0.1 + 0.8 * i / max(1, n - 1))) if total else 0
        cap.set(cv2.CAP_PROP_POS_FRAMES, pos)
        ok, fr = cap.read()
        if ok:
            frames.append(fr)
    cap.release()
    return frames


def contact_sheet(frames: list[np.ndarray], tile_w: int = 640) -> np.ndarray:
    tiles = []
    for f in frames:
        h, w = f.shape[:2]
        s = tile_w / w
        tiles.append(cv2.resize(f, (tile_w, int(h * s)), interpolation=cv2.INTER_AREA))
    th = max(t.shape[0] for t in tiles)
    tiles = [cv2.copyMakeBorder(t, 0, th - t.shape[0], 0, 0, cv2.BORDER_CONSTANT, value=(0, 0, 0)) for t in tiles]
    while len(tiles) % 2:
        tiles.append(np.zeros_like(tiles[0]))
    rows = [np.hstack(tiles[i:i + 2]) for i in range(0, len(tiles), 2)]
    return np.vstack(rows)


def as_bool(v, default: bool = False) -> bool:
    """Models sometimes answer "false"/"no" as text; bool("false") would wrongly be True."""
    if isinstance(v, bool):
        return v
    if v is None:
        return default
    if isinstance(v, (int, float)):
        return v != 0
    t = str(v).strip().lower()
    if t in ("true", "yes", "y", "1"):
        return True
    if t in ("false", "no", "n", "0", "none", "null", ""):
        return False
    return default


VISION_SYSTEM = (
    "You are a careful assistant for a video editor. You inspect product photos/video frames and answer ONLY with JSON."
)

VISION_PROMPT = """Inspect {what}. Return JSON with exactly these keys:
{{"description": "<=25 words, literal description of what is visible: product, component, feature detail, angle, setting, notable details>",
  "shows_product": true/false,
  "has_price_or_rating_ui": true/false,  // visible price, star rating, review text, Amazon/AliExpress page UI, buy button, badge like 'Best Seller', 'Choice' or 'Free shipping'
  "has_third_party_logo_or_watermark": true/false}}
For "shows_product", answer true when the image/frame shows either the complete product OR a genuine close-up, internal view, component, or feature detail that belongs to the product. Examples that MUST count as showing the product include an air purifier's filter, fan, motor, internal filter compartment, air outlet/vent, control panel, sensor, or other identifiable product part. These detail shots are useful footage for explaining features during narration; do not reject them just because the whole appliance is not visible. Answer false only when the visible content is unrelated to the product, is merely a generic object that cannot reasonably be tied to it, or does not show the product or any product-specific component.
Keep the price/rating/shop-page UI check independent: a genuine product or component image must still be flagged when it also visibly contains price, star-rating, review, buy-button, or shopping-page UI. Do not guess about things you cannot see."""


def describe(cfg: dict, frames: list[np.ndarray], kind: str) -> dict:
    img = frames[0] if kind == "image" else contact_sheet(frames)
    what = "this product photo" if kind == "image" else "this contact sheet of 4 frames from one product video clip"
    last = None
    for _ in range(2):
        try:
            txt = ask(cfg["llm"]["vision_model"], VISION_SYSTEM, VISION_PROMPT.format(what=what),
                      images=[img], max_tokens=400, temperature=0.0)
            return extract_json(txt)
        except DailyLimitError:
            raise
        except Exception as e:
            last = e
    raise RuntimeError(f"Vision check failed: {last}")


def build_index(project: Project, cfg: dict, vision: bool = True, *, select: bool = False, store=None, key: str = "main",
                budget: tuple[int, int] | None = None, reselect: bool = False, report: list | None = None,
                label: str = "") -> list[dict]:
    """Return a list of asset dicts (usable and unusable) and cache it. Progress is saved after every photo, so a stopped
    run never has to re-check what was already checked.
    select=True: a free local pre-scan retains every quality-approved, distinct photo and picks budgeted clips; only those files are
    AI-checked. The pick is saved in `store` (selection.json), and new eligible photos are added to older saved picks."""
    if vision and not cfg.get("llm", {}).get("vision_check", True):
        log("  (AI photo check is turned off in config.yaml: llm.vision_check; check footage for prices and shop page elements yourself.)")
        vision = False
    cache_file = project.cache_dir / "assets_index.json"
    cache = {}
    if cache_file.exists():
        try:
            cache = {e["hash"]: e for e in json.loads(cache_file.read_text())}
        except Exception:
            cache = {}
    allow = {str(x).lower() for x in (project.facts.get("assets_allow") or [])}
    files = sorted(p for p in project.assets_dir.glob("*") if p.suffix.lower() in IMG_EXT | VID_EXT)
    entries: list[dict] = []
    chosen = None
    scan: dict = {}
    starts: dict = {}
    if select:
        from . import prescan
        from . import selection as SEL
        scan = prescan.scan_all(project, files, cfg)
        names = {p.name for p in files}
        low = {n.lower(): n for n in names}
        pins = {low[str(x).lower()] for x in (project.facts.get("assets_pin") or []) if str(x).lower() in low}   # needed by both branches below
        uses, starts = SEL.uses_of(project.dir)
        saved = None if (reselect or store is None) else store.get(key)
        if saved and set(saved) <= names:
            chosen, skipped = set(saved), {n: "not in the saved pick (selection.json)" for n in names - set(saved)}
            # A saved selection may pre-date newly downloaded product photos. Expand it
            # with every currently eligible, distinct image, while preserving its saved
            # clip choices so script/render remain consistent.
            image_pick, image_skips = SEL.choose(scan, cfg, len(files), 0, uses, pins, allow)
            all_images = {n for n in image_pick if scan.get(n, {}).get("kind") == "image"}
            chosen.update(all_images)
            for n in all_images:
                skipped.pop(n, None)
            skipped.update({n: why for n, why in image_skips.items()
                            if scan.get(n, {}).get("kind") == "image" and n not in all_images})
            if store is not None and chosen != set(saved):
                store.put(key, sorted(chosen))
            log(f"  footage: using saved clips plus all {len(all_images)} eligible product photo(s) (selection.json)")
        else:
            if saved:
                log("  the saved footage pick names files that no longer exist: picking again")
            n_img, n_clip = budget or SEL.budgets(cfg, None)
            picked, skipped = SEL.choose(scan, cfg, n_img, n_clip, uses, pins, allow)
            chosen = set(picked)
            if store is not None:
                store.put(key, picked)
            from collections import Counter
            why = Counter(("look-alike" if "near-duplicate" in r else "kept for another video" if "not needed" in r
                           else "face" if "face" in r else r.split(" (")[0]) for r in skipped.values())
            n_p = sum(1 for n in chosen if scan[n]["kind"] == "image")
            log(f"  footage: picked {n_p} photo(s) + {len(chosen) - n_p} clip(s) out of {len(files)} files"
                + (f" (not used: {', '.join(f'{v} {k}' for k, v in why.most_common())})" if skipped else ""))
        if report is not None:
            report.append((label or project.asin, sorted(chosen), skipped, scan))

    def write_cache() -> None:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_file = cache_file.with_suffix(".json.tmp")
        tmp_file.write_text(json.dumps(list(cache.values()), indent=1))
        tmp_file.replace(cache_file)

    def save_entry(e: dict) -> None:
        # Persist each completed vision result immediately, before processing another asset.
        # Atomic replacement prevents a failed/interrupted write from corrupting the cache.
        if "hash" in e:
            cache[e["hash"]] = {k: v for k, v in e.items() if k not in ("windows", "quality")}
            write_cache()

    def save() -> None:
        for x in entries:
            if "hash" in x:
                cache[x["hash"]] = {k: v for k, v in x.items() if k not in ("windows", "quality")}
        write_cache()

    n_new = 0
    n_todo = len(chosen) if chosen is not None else len(files)
    for i, p in enumerate(files, 1):
        if chosen is not None and p.name not in chosen:
            continue
        h = sha1_file(p)
        fresh = False
        if h in cache and (not vision or (
                cache[h].get("vision") and cache[h].get("vision_rules_version") == VISION_RULES_VERSION
                and not cache[h].get("vision_failed")      # failed checks are retried next run (limit/outage may have passed)
                and "shows_product" in cache[h]
        )):
            e = dict(cache[h])
            e["file"], e["id"] = p.name, f"A{i:02d}"
        else:
            fresh = True
            kind = "image" if p.suffix.lower() in IMG_EXT else "clip"
            e = {"id": f"A{i:02d}", "file": p.name, "hash": h, "kind": kind, "vision": vision}
            if kind == "image":
                img = load_image_bgr(p)
                e["width"], e["height"] = img.shape[1], img.shape[0]
                frames = [img]
                e["duration"] = 0.0
            else:
                vi = video_info(p)
                e.update(width=vi["width"], height=vi["height"], duration=vi["duration"], fps=vi["fps"])
                frames = sample_frames(p)
            if not frames:
                e.update(usable=False, reason="could not be read", description=p.stem)
                entries.append(e)
                continue
            if vision:
                log(f"  describing {p.name} ...")
                try:
                    v = describe(cfg, frames, kind)
                except Exception as err:
                    # A provider outage/quota failure is a completed screening outcome for
                    # this asset: cache it as failed and excluded so reruns don't spend quota
                    # repeatedly retrying the same image. A changed file hash or rules
                    # version will naturally trigger a fresh check.
                    e.update(
                        description="Vision check failed; asset excluded.",
                        shows_product=False,
                        price_ui=False,
                        logo_watermark=False,
                        vision_failed=True,
                        vision_error=str(err)[:500],
                    )
                    e["vision_rules_version"] = VISION_RULES_VERSION
                    save_entry(e)
                    log(f"  excluding {p.name}: vision check failed; failure cached ({str(err)[:160]}).")
                    reasons = ["vision check failed"]
                    e["usable"] = False
                    e["reason"] = "; ".join(reasons)
                    entries.append(e)
                    continue
                e["description"] = str(v.get("description", p.stem))
                e["shows_product"] = as_bool(v.get("shows_product"), True)
                e["price_ui"] = as_bool(v.get("has_price_or_rating_ui"), False)
                e["logo_watermark"] = as_bool(v.get("has_third_party_logo_or_watermark"), False)
            else:
                e.update(description=p.stem.replace("_", " ").replace("-", " "), shows_product=True,
                         price_ui=False, logo_watermark=False)
        e["vision_rules_version"] = VISION_RULES_VERSION if vision else 0
        # Save the description and model decisions as soon as they exist. If any later
        # asset/provider fails, this asset will be reused from cache on the next run.
        if fresh and vision and e.get("vision"):
            save_entry(e)
        reasons = []
        if e.get("price_ui") and p.name.lower() not in allow:
            reasons.append("shows price/rating/shop page UI")
        if e.get("vision_failed"):
            reasons.append("vision check failed")
        elif not e.get("shows_product", True) and p.name.lower() not in allow and not p.name.lower().startswith("ai_"):
            reasons.append("does not show the product")
        e["usable"] = not reasons
        e["reason"] = "; ".join(reasons)
        entries.append(e)
        if fresh:
            n_new += 1
            save()
    if select:
        for e in entries:
            f = scan.get(e["file"])
            if f:
                e["quality"] = f["quality"]
                if e["kind"] == "clip":
                    e["windows"] = SEL.ordered_windows(f, starts.get(e["file"], []))
    save()
    return entries


def coverage_report(entries: list[dict], target_seconds: float) -> tuple[float, list[str]]:
    """Estimate how much *distinct* picture the assets provide vs the video length."""
    notes = []
    usable = [e for e in entries if e["usable"]]
    imgs = [e for e in usable if e["kind"] == "image"]
    clips = [e for e in usable if e["kind"] == "clip"]
    unique = sum(c["duration"] for c in clips) + 3 * 4.5 * len(imgs)  # ~3 distinct framings per photo
    cov = unique / max(1.0, target_seconds)
    notes.append(f"{len(imgs)} usable photos + {len(clips)} usable clips = about {unique:.0f}s of distinct picture "
                 f"for a {target_seconds:.0f}s video ({cov:.0%} coverage).")
    if cov < 0.6:
        notes.append("Coverage is low: shots will repeat noticeably. Add more of your own clips "
                     "(aim for 90s+ of footage and 8+ photos) or shorten the video.")
    return cov, notes


def build_compare_index(project: Project, cfg: dict, vision: bool = True, store=None, reselect: bool = False,
                        select_all: bool = False, report: list | None = None) -> list[dict]:
    """Footage for a comparison/list: every product's own assets (ids P1-A01, P2-A01 ...) plus optional shared footage (X-A01)."""
    from . import selection as SEL
    select = (not select_all) and bool(cfg.get("assets", {}).get("select", True))
    bud = SEL.budgets(cfg, project.compare["kind"], len(project.compare["products"])) if select else None
    entries: list[dict] = []
    for i, (sub, label) in enumerate(zip(project.compare["products"], project.compare["labels"]), 1):
        log(f"Product {i} ({label}, {sub.asin}):")
        for e in build_index(sub, cfg, vision=vision, select=select, store=store, key=sub.asin, budget=bud,
                             reselect=reselect, report=report, label=f"{label} ({sub.asin})"):
            e = dict(e)
            e["id"], e["product"], e["label"] = f"P{i}-{e['id']}", str(i), label
            e["path"] = str(sub.assets_dir / e["file"])
            entries.append(e)
    if project.assets_dir.exists() and any(project.assets_dir.glob("*")):
        log("Shared footage (comparison folder):")
        for e in build_index(project, cfg, vision=vision, select=select, store=store, key="X", budget=(4, 2),
                             reselect=reselect, report=report, label="shared footage"):
            e = dict(e)
            e["id"], e["product"], e["label"] = f"X-{e['id']}", "all", "shared"
            e["path"] = str(project.assets_dir / e["file"])
            entries.append(e)
    return entries


def build_index_for(project: Project, cfg: dict, vision: bool = True, lock: str = "read", reselect: bool = False,
                    select_all: bool = False) -> list[dict]:
    """lock='write' (script / all): pick the footage and save it to selection.json. lock='read' (render, scenes, index, preview):
    use the saved pick, or pick without saving. select_all=True: no selection, every file is AI-checked (uses many Groq tokens)."""
    from . import selection as SEL
    select = (not select_all) and bool(cfg.get("assets", {}).get("select", True))
    store = SEL.SelectionStore(project.dir / "selection.json", write=(lock == "write")) if select else None
    report: list = []
    if project.compare:
        entries = build_compare_index(project, cfg, vision, store, reselect, select_all, report)
    else:
        entries = build_index(project, cfg, vision, select=select, store=store, key=project.asin, budget=SEL.budgets(cfg, None),
                              reselect=reselect, report=report, label=project.asin)
    if store is not None:
        store.save()
    if select and report:
        project.out_dir.mkdir(parents=True, exist_ok=True)
        SEL.write_report(project.out_dir / "footage_selection.md", project.asin, report)
    return entries
