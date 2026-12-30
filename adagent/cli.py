"""Command line:  python -m adagent <command> ASIN [options]"""
from __future__ import annotations

import argparse
import re
import shutil
import sys

from . import assets as A
from . import browser_checkpoint as BC
from . import product_intake as PI
from . import finish as F
from . import render as R
from . import scenes as SC
from . import thumbnail as TH
from . import scriptgen as S
from . import timeline as T
from . import tts as V
from .common import load_config, log
from .llm import DailyLimitError
from .overlay import build_overlays
from .list_visuals import ListShowcase, BroadcastHUD
from .compare_visuals import CompareShowcase, CosmicCompareShowcase
from .templates import apply_template, tpl_of
from .project import POLICY_RULES, apply_disclosure, check_text, load_project, stores_of, strip_allowed_stores, validate_facts


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:48] or "video"


def choose_length(cfg: dict, project, choice) -> str:
    """Length preset by video type, or short / shorts for short-form output."""
    presets = cfg.get("length_presets", {})
    if choice == "shorts":
        key = "shorts"
    elif choice == "short":
        key = "short"
    else:
        key = "list" if (project.compare and project.compare["kind"] == "list") else "compare" if project.compare else "review"
    if choice not in (None, "auto", "standard", "short", "shorts"):
        raise SystemExit(f"Unknown length '{choice}'. Options: auto, short, shorts")
    if presets.get(key):
        cfg["length"].update(presets[key])
    # List Shorts have a stricter creator requirement than YouTube's platform limit:
    # keep the complete 3-10 product sequence, pauses and end card inside 30 seconds.
    if key == "shorts" and project.compare and project.compare["kind"] == "list":
        cfg["length"].update({"min_minutes": 0.05, "max_minutes": 0.49, "target_minutes": 0.42})
    return key


def _prep(args, need_vision=True):
    cfg = load_config()
    import os
    if os.environ.get("SHORTS_FORMAT", "").lower() in ("1", "true", "yes"):
        cfg["video"]["width"], cfg["video"]["height"] = 1080, 1920
        cfg["cta"]["intro"] = False
        cfg["cta"]["outro"] = False
        cfg["disclosure"]["mode"] = "on_screen"
    for k in ("width", "height", "fps", "crf"):
        if getattr(args, k, None):
            cfg["video"][k] = getattr(args, k)
    project = load_project(args.asin)
    stores = apply_disclosure(cfg, project)
    if stores != {"amazon"}:
        log("Stores in this video: " + ", ".join(sorted(s.title() if s != "aliexpress" else "AliExpress" for s in stores)))
    key = choose_length(cfg, project, getattr(args, "length", None))
    log(f"Length preset: {key} ({cfg['length']['min_minutes']}-{cfg['length']['max_minutes']} min, aim {cfg['length']['target_minutes']})")
    tpl = apply_template(cfg, getattr(args, "template", None))
    if getattr(args, "template", None) or args.__dict__.get("cmd") in ("render", "all", "preview"):
        log(f"Template: {tpl['key']} ({tpl.get('label', '')})")
    errors, warns = validate_facts(project)
    for w in warns:
        log(f"  WARNING: {w}")
    if errors:
        raise SystemExit("\n".join(["Fix these in facts.yaml first:"] + [f"  - {e}" for e in errors]))
    log("Checking assets ...")
    entries = A.build_index_for(project, cfg, vision=not getattr(args, "no_vision", False),
                                lock="write" if args.__dict__.get("cmd") in ("script", "all") else "read",
                                reselect=getattr(args, "reselect", False), select_all=getattr(args, "all_assets", False))
    for e in entries:
        if not e["usable"]:
            log(f"  EXCLUDED {e.get('label', '')} {e['file']}: {e['reason']}".replace("  EXCLUDED  ", "  EXCLUDED "))
    log(f"  {sum(e['usable'] for e in entries)} of {len(entries)} files usable")
    return cfg, project, entries, warns


def cmd_script(args):
    cfg, project, entries, _ = _prep(args)
    target = project.dir / "script.md"
    if target.exists() and not args.force:
        raise SystemExit(f"{target} already exists (it may contain your edits). Use --force to overwrite.")
    script = S.make_script(project, cfg, entries, angle=args.angle, force=args.force)
    md = S.script_to_md(script, project)
    target.write_text(md, encoding="utf-8")
    (project.out_dir / "script.md").write_text(md, encoding="utf-8")
    S.save_archive(project, script)
    rv = script["review"]
    log(f"\nScript written to projects/{project.asin}/script.md  (~{rv['estimated_minutes']} min)")
    log(f"  open fact-check issues: {len(rv['fact_issues'])}, policy flags: {len(rv['policy'])}, style flags: {len(rv['style'])}")
    if rv.get("length_warning"):
        log("\n  !! " + rv["length_warning"])
    log("  Review/edit the file, then run the render step.")


def cmd_scenes(args):
    cfg, project, entries, _ = _prep(args)
    if project.compare:
        raise SystemExit("AI scenes are made per product. Run 'scenes' on each product folder; the AI clips (ai_*.mp4) in a product's "
                         "assets/ are used automatically by comparison and list videos that include that product.")
    target = project.dir / "scenes.md"
    if target.exists() and not args.force:
        raise SystemExit(f"{target} already exists (it may contain your edits). Use --force to overwrite.")
    scenes = SC.generate_scenes(project, cfg, entries, n=args.count or int(cfg.get("scenes", {}).get("count", 10)))
    if len(scenes) < 3:
        raise SystemExit("Fewer than 3 safe scenes survived the checks. Run it again, or add more detail to facts.yaml (use_cases).")
    md = SC.scenes_to_md(scenes, project)
    target.write_text(md, encoding="utf-8")
    (project.out_dir / "scenes.md").write_text(md, encoding="utf-8")
    n_prod = sum(1 for s in scenes if s["type"] == "product")
    log(f"\n{len(scenes)} scene(s) written to projects/{project.asin}/scenes.md ({n_prod} product, {len(scenes) - n_prod} mood).")
    log("  Review/edit it, then run notebooks/make_ai_clips.ipynb on a free GPU (Kaggle or Colab).")
    log("  The clips arrive in assets/ as ai_s01.mp4 ... and are used automatically on the next render.")


def cmd_preview(args):
    """One sample picture per template, so you can compare the looks before rendering a whole video."""
    from .preview import render_template_preview
    args.no_vision = True   # the preview only needs a photo; price/shop-UI screening still runs on real renders
    cfg, project, entries, _ = _prep(args)
    out = render_template_preview(project, cfg, entries, only=getattr(args, "template", None))
    log(f"\nTemplate preview saved: {out}")


def cmd_render(args):
    cfg, project, entries, warns = _prep(args)
    src = project.dir / "script.md"
    if not src.exists():
        raise SystemExit("No script.md yet. Run the 'script' step first (or use 'all').")
    script = S.md_to_script(src.read_text(encoding="utf-8"))
    run_render(args, cfg, project, entries, warns, script)


def cmd_all(args):
    cfg, project, entries, warns = _prep(args)
    script = S.make_script(project, cfg, entries, angle=args.angle, force=args.force)
    md = S.script_to_md(script, project)
    (project.dir / "script.md").write_text(md, encoding="utf-8")
    (project.out_dir / "script.md").write_text(md, encoding="utf-8")
    S.save_archive(project, script)
    run_render(args, cfg, project, entries, warns, script)


def run_render(args, cfg, project, entries, warns, script):
    if not script["segments"]:
        raise SystemExit("The script has no lines.")
    segs = S.assemble(script, project, cfg)

    bad = []
    for s in segs:
        full = s["text"] + " " + s.get("onscreen", "")
        stores = stores_of(project)
        pol, _ = check_text(full, stores)
        if pol:
            hits = sorted({m.group(0) for pat, _w in POLICY_RULES for m in [re.search(pat, strip_allowed_stores(full, stores), re.I)] if m})
            bad.append(f"  [{s['id']}] {', '.join(pol)} -> matched: {', '.join(repr(h) for h in hits)}\n"
                       f"      text: {s['text']}" + (f"\n      on-screen: {s['onscreen']}" if s.get("onscreen") else ""))
    if bad:
        raise SystemExit("These lines break Amazon Associates / content rules. Edit script.md and retry:\n" + "\n".join(bad))

    if args.max_seconds:  # preview: only voice the opening, so no credits are spent on the rest
        keep, acc = [], cfg["length"]["lead_in"]
        for s in segs:
            keep.append(s)
            acc += len(s["text"].split()) / (cfg["length"]["wpm"] / 60.0) + cfg["voice"]["pause_sentence"]
            if acc >= args.max_seconds + 6:
                break
        segs, args.no_length_check = keep, True
        log(f"PREVIEW: first {args.max_seconds:.0f}s only ({len(segs)} lines voiced).")
    usable = [e for e in entries if e["usable"]]
    if not usable:  # stop BEFORE any voice credits are spent
        why = [f"  - {e['file']}: {e['reason']}" for e in entries if not e["usable"]]
        found = len(entries)
        raise SystemExit(
            f"No usable footage in projects/{project.asin}/assets/ ({found} file(s) found).\n"
            + ("\n".join(["These were excluded:"] + why) + "\n" if why else
               "The folder has no photos or clips. Photos must be .jpg .jpeg .png .webp and clips .mp4 .mov .webm, "
               "placed directly in that folder (not in a sub-folder), and the folder name must match the ASIN exactly.\n")
            + "Nothing was spent on voice. Fix the footage and run render again.")
    est = S.estimate_minutes(segs, cfg)
    lo, hi = cfg["length"]["min_minutes"], cfg["length"]["max_minutes"]
    log(f"Estimated length {est:.1f} min (allowed {lo}-{hi}).")
    if not args.no_length_check and not (lo <= est <= hi):
        if est < lo:
            more = int((lo + 0.2 - est) * 60 * cfg["length"]["wpm"] / 60)
            raise SystemExit(f"Script is only ~{est:.1f} min (minimum {lo:.0f}). Add about {more} more words "
                             f"(~{more // 22} lines) to projects/{project.asin}/script.md, or add facts to facts.yaml "
                             "and re-run the script step with 'force' ticked.")
        raise SystemExit(f"Script is ~{est:.1f} min (maximum {hi:.0f}). Delete some lines from script.md.")

    voice_key, _ = V.resolve_voice(cfg, args.voice)
    log(f"Voice: {voice_key}")
    vinfo = V.preflight(cfg, voice_key, segs, cache_dir=project.cache_dir)
    warns = list(warns) + vinfo["warnings"]
    for w in vinfo["warnings"]:
        log(f"  NOTE: {w}")
    arrays = V.synthesize_all(project, cfg, voice_key, segs)
    tl = T.build_timeline(segs, arrays, cfg, enforce=not args.no_length_check)
    log(f"Timeline: {tl.total / 60:.2f} min")

    if cfg["disclosure"].get("mode", "full") == "description_only":
        warns.append("Disclosure mode is description_only: there is no disclosure inside the video. It is in description.txt (first line) and "
                     "pinned_comment.txt. The FTC says disclosure inside the video is clearer; on_screen mode adds silent text on screen.")
        log("  NOTE: disclosure mode = description_only (nothing in the video; use description.txt and pinned_comment.txt)")
    cov, cov_notes = A.coverage_report(entries, tl.total)
    for n in cov_notes:
        log(f"  {n}")

    out = project.out_dir
    voice_wav = out / "voice.wav"
    T.write_voice(tl, voice_wav)

    W, H = cfg["video"]["width"], cfg["video"]["height"]
    shots = R.plan_shots(tl.rows, tl.total, entries, project.assets_dir, cfg, seed=project.asin, facts=project.facts)
    cine_files = sorted({s.asset["file"] for s in shots if getattr(s, "cine", None) is not None})
    if cine_files:
        n_c = sum(1 for s in shots if s.cine is not None)
        cov_notes.append(f"Cinematic product shots: {n_c} shot(s) from {', '.join(cine_files)}. Check the cut-out edges "
                         "in the video; if one looks rough, add its file name to assets_no_cutout: in facts.yaml.")
        log(f"  cinematic shots: {n_c} (from {len(cine_files)} photo(s))")
    extra = [vinfo["attribution"]] if vinfo.get("attribution") else []
    ai_spans = [(s.start, s.start + s.dur) for s in shots if s.asset["file"].lower().startswith("ai_")]
    if ai_spans:
        vinfo["ai_scenes"] = True
        warns.append("This video contains AI-generated footage. In YouTube's upload form, answer YES to the altered/synthetic "
                     "content question (realistic AI scenes must be labelled). Review each AI clip for odd hands, distorted objects "
                     "or anything that looks like a product claim.")
        log(f"  AI-generated clips in {len(ai_spans)} shot(s); on-screen tag and description note added")
    kind = project.compare["kind"] if project.compare else None
    rank_notes = ([rl or bf for rl, bf in zip(project.compare["rank_labels"], project.compare["best_for"])] if kind == "list" else None)
    ovs = build_overlays(tl.rows, tl.total, cfg, W, H, project.facts["product_name"], extra, ai_spans=ai_spans,
                         product_labels=project.compare["labels"] if project.compare else None, kind=kind, rank_notes=rank_notes,
                         endcard_line=(("Check comments for the link" if kind == "single" else "Check comments for the links") if __import__("os").environ.get("SHORTS_FORMAT", "").lower() in ("1", "true", "yes") else {"list": "Links to every product in the description",
                                       "compare": "Links to each product in the description"}.get(kind, "Link in the description")))
    if kind == "list" and project.compare:
        showcase = BroadcastHUD if tpl_of(cfg).get("key") == "four" else ListShowcase
        ovs.append(showcase(tl.rows, tl.total, project.compare["products"],
                            project.compare["labels"], project.compare.get("rank_labels"),
                            project.compare.get("best_for"), cfg))
    elif kind == "compare" and project.compare:
        compare_showcase = CosmicCompareShowcase if tpl_of(cfg).get("key") == "five" else CompareShowcase
        ovs.append(compare_showcase(tl.rows, tl.total, project.compare["products"],
                                    project.compare["labels"], project.compare["config"].get("compare_points"), cfg))
    silent = out / "_video_only.mp4"
    log(f"Rendering {len(shots)} shots at {W}x{H} ...")
    R.render_video(shots, ovs, tl.total, cfg, silent, out / "ffmpeg.log", max_seconds=args.max_seconds)

    final = out / f"{project.asin}_{_slug(script.get('title') or project.facts['product_name'])}.mp4"
    music = F.find_music(project)
    log(f"Background music: {music.name if music else 'none'}")
    F.mux(silent, voice_wav, final, args.max_seconds or tl.total, music)
    silent.unlink(missing_ok=True)
    if not args.max_seconds:                       # previews (--max-seconds) get no thumbnail
        try:
            log(f"YouTube thumbnail: {TH.generate_thumbnail(project, cfg, script, entries, final)}")
        except Exception as exc:                   # a thumbnail problem must never lose the finished video
            log(f"WARNING: thumbnail skipped ({exc}).")
    F.write_description(project, cfg, script, tl, vinfo, out / "description.txt")
    F.write_captions(tl, out / "captions.srt")
    F.write_review(project, script, entries, cov_notes, warns, tl, final, voice_key, out / "REVIEW_CHECKLIST.md",
                   disclosure_mode=cfg["disclosure"].get("mode", "full"))
    if (project.dir / "script.md").exists():
        shutil.copy(project.dir / "script.md", out / "script_used.md")
    if not args.max_seconds:
        S.save_archive(project, script)
        from . import selection as SEL
        SEL.record_usage(project, shots, script.get("angle"), script.get("title", ""))      # so the next video of this product looks different
    log(f"\nDone: {final}\nAlso: description.txt, REVIEW_CHECKLIST.md")


def cmd_index(args):
    _prep(args)


def cmd_browser_check(args):
    session = BC.open_amazon_product(args.url, timeout_seconds=args.timeout)
    try:
        print(f"Amazon product page ready: ASIN {session.asin}")
        print(f"Current page: {session.page.url}")
        print("The browser session is open for the next browser-review stage.")
        input("Press Enter here to close the browser session...")
    finally:
        session.close()


def cmd_browser_review(args):
    try:
        asin = PI.normalize_asin(args.asin)
        product_url = PI.validate_product_url(args.url, asin)
    except ValueError as exc:
        raise SystemExit(str(exc))
    project_dir = PI.ROOT / "projects" / asin
    if not project_dir.exists():
        project_dir = PI.create_product_project(asin, product_url)
        print(f"Created product project: {project_dir}")
    else:
        if not (project_dir / "facts.yaml").is_file():
            raise SystemExit(f"Existing project {project_dir} is missing facts.yaml; refusing to modify it.")
        existing = load_project(asin)
        if existing.compare or str(existing.facts.get("asin") or "").upper() != asin:
            raise SystemExit(f"Existing project {project_dir} is not a matching single-product project; refusing to modify it.")

    session = BC.open_amazon_product(
        product_url,
        timeout_seconds=args.timeout,
        on_pause=lambda message: print("\n" + message + "\n", flush=True),
    )
    try:
        print(f"Product browser session ready for {asin}.")
        print("Review the exact product and selected variant in the visible browser.")
        print("This command records navigation/checkpoint metadata only; it does not extract page text or download Amazon media.")
        input("After reviewing the product page, press Enter to save the session record...")
        manifest = BC.write_review_manifest(session, project_dir, user_confirmed=True)
        print(f"Browser review record saved: {manifest}")
        print("Next: complete facts.yaml from authorized product sources and add media you have rights to use.")
    finally:
        session.close()


def cmd_product_intake(args):
    try:
        destination = PI.create_product_project(args.asin, args.url)
    except (ValueError, FileExistsError, FileNotFoundError) as exc:
        raise SystemExit(str(exc))
    print(f"Created ASIN project: {destination.relative_to(PI.ROOT)}")
    print(f"Research worksheet: {destination / 'research_sources.md'}")
    print("Next: verify product facts from authorized sources, complete facts.yaml, and add authorized media to assets/.")
    print("No Amazon page data or media was fetched.")


def cmd_voices(args):
    cfg = load_config()
    for k, v in cfg["voice"]["options"].items():
        print(f"{k:16} {v['label']}")


def cmd_eleven_voices(args):
    for v in V.eleven_list_voices():
        g = (v.get("labels") or {}).get("gender", "")
        print(f"{v['voice_id']}  {v['name']:<22} {v['category'] or '':<12} {g}")


def main(argv=None):
    p = argparse.ArgumentParser(prog="adagent", description="Amazon product-ad video builder (you supply the footage).")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp, voice=False, script=False, render=False):
        sp.add_argument("asin")
        sp.add_argument("--no-vision", action="store_true", help="skip AI image checks (tests only)")
        sp.add_argument("--reselect", action="store_true", help="pick the footage again instead of using the saved selection.json")
        sp.add_argument("--all-assets", action="store_true", help="no footage selection: AI-check and use every file (uses many Groq tokens)")
        if script or render:
            sp.add_argument("--length", choices=["auto", "standard", "short", "shorts"], help="auto = by video type; short = 1.5-4.8 min; shorts = 15-57 seconds")
        if script:
            sp.add_argument("--angle", choices=list(S.ANGLES), help="video angle (default: rotates automatically)")
            sp.add_argument("--force", action="store_true", help="overwrite script.md / ignore daily limit")
        if voice:
            sp.add_argument("--voice", help="voice key from config.yaml (see 'voices')")
        if render:
            sp.add_argument("--template", help="visual template: one, two, three, four, five or best (default from config.yaml)")
            sp.add_argument("--no-length-check", action="store_true")
            sp.add_argument("--max-seconds", type=float, help="render only the first N seconds (preview)")
            for k in ("width", "height", "fps", "crf"):
                sp.add_argument(f"--{k}", type=int)

    sp = sub.add_parser("scenes", help="plan AI b-roll scenes (scenes.md) for the free-GPU notebook")
    common(sp, script=False)
    sp.add_argument("--force", action="store_true", help="overwrite scenes.md")
    sp.add_argument("--count", type=int, default=None, help="how many scenes to plan (default from config.yaml)")
    sp2 = sub.add_parser("preview", help="one sample picture per visual template")
    common(sp2)
    sp2.add_argument("--template", help="only this template (default: all five)")
    common(sub.add_parser("index", help="check and describe your assets"))
    common(sub.add_parser("script", help="write script.md for review"), script=True)
    common(sub.add_parser("render", help="voice + render from script.md"), voice=True, render=True)
    common(sub.add_parser("all", help="script + render in one go"), voice=True, script=True, render=True)
    browser = sub.add_parser("browser-check", help="legacy: open an Amazon product page and pause for manual CAPTCHA completion")
    browser.add_argument("url", help="direct HTTPS Amazon.com product URL")
    browser.add_argument("--timeout", type=int, default=600, help="maximum seconds to wait for you to complete a CAPTCHA (default: 600)")
    review = sub.add_parser("browser-review", help="open a product page, pause for manual verification, and save a metadata-only review session")
    review.add_argument("asin", help="10-character Amazon ASIN")
    review.add_argument("--url", required=True, help="direct HTTPS Amazon.com product URL for the same ASIN")
    review.add_argument("--timeout", type=int, default=600, help="maximum seconds to wait for manual verification (default: 600)")
    sub.add_parser("voices", help="list configured voices")
    sub.add_parser("eleven-voices", help="list voices available to your ElevenLabs key")

    args = p.parse_args(argv)
    try:
        _dispatch(args)
    except BC.BrowserCheckpointError as e:
        raise SystemExit(str(e))
    except DailyLimitError as e:
        raise SystemExit(f"{e}\nWhat you can do: run again tomorrow, set another model in config.yaml (llm.model / llm.vision_model) "
                         "from your Groq account's list, or upgrade the Groq tier. Anything already saved (photo checks, voice lines) is kept.")


def _dispatch(args):
    {"index": cmd_index, "script": cmd_script, "render": cmd_render, "all": cmd_all, "scenes": cmd_scenes, "preview": cmd_preview,
     "browser-check": cmd_browser_check, "browser-review": cmd_browser_review, "intake": cmd_product_intake, "voices": cmd_voices, "eleven-voices": cmd_eleven_voices}[args.cmd](args)


if __name__ == "__main__":
    main(sys.argv[1:])
