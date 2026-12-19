"""Create a clean, high-contrast 16:9 YouTube thumbnail from the project's own product photos."""
from __future__ import annotations

from pathlib import Path
import re

from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps

SIZE = (2160, 3840) if __import__("os").environ.get("SHORTS_FORMAT", "").lower() in ("1", "true", "yes") else (1280, 720)
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}


def _font(size: int, bold: bool = True):
    candidates = (
        ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
         "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
         "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"]
        if bold else
        ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
         "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
         "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"]
    )
    for name in candidates:
        if Path(name).is_file():
            return ImageFont.truetype(name, size)
    return ImageFont.load_default()


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, width: int, max_lines: int = 3) -> list[str]:
    words = re.sub(r"\s+", " ", str(text or "")).strip().split()
    if not words:
        return ["PRODUCT REVIEW"]
    lines, line = [], ""
    for word in words:
        trial = f"{line} {word}".strip()
        if draw.textbbox((0, 0), trial, font=font)[2] <= width:
            line = trial
        else:
            if line:
                lines.append(line)
            line = word
    if line:
        lines.append(line)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while last and draw.textbbox((0, 0), last + "…", font=font)[2] > width:
            last = last.rsplit(" ", 1)[0] if " " in last else last[:-1]
        lines[-1] = (last.rstrip() + "…") if last else "…"
    return lines


def _source_images(project, entries: list[dict]) -> list[tuple[str, Path]]:
    found: list[tuple[str, Path]] = []
    if project.compare:
        for i, sub in enumerate(project.compare["products"], 1):
            candidates = []
            for e in entries:
                if str(e.get("product")) != str(i) or not e.get("usable") or e.get("kind") != "image":
                    continue
                p = Path(e.get("path") or (sub.assets_dir / e["file"]))
                if p.is_file():
                    candidates.append((int(e.get("width", 0)) * int(e.get("height", 0)), p))
            if not candidates:
                for p in sub.assets_dir.iterdir():
                    if p.suffix.lower() in IMAGE_SUFFIXES and p.is_file():
                        candidates.append((0, p))
            if candidates:
                candidates.sort(key=lambda x: x[0], reverse=True)
                found.append((str(sub.facts.get("short_name") or sub.facts.get("brand") or sub.facts.get("product_name") or sub.asin), candidates[0][1]))
            if len(found) == 3:
                break
    else:
        candidates = []
        for e in entries:
            if not e.get("usable") or e.get("kind") != "image":
                continue
            p = Path(e.get("path") or (project.assets_dir / e["file"]))
            if p.is_file():
                candidates.append((int(e.get("width", 0)) * int(e.get("height", 0)), p))
        if not candidates and project.assets_dir.exists():
            candidates = [(0, p) for p in project.assets_dir.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES]
        if candidates:
            candidates.sort(key=lambda x: x[0], reverse=True)
            found.append((str(project.facts.get("short_name") or project.facts.get("brand") or project.facts.get("product_name") or project.asin), candidates[0][1]))
    return found


def _rounded_photo(canvas: Image.Image, path: Path, rect: tuple[int, int, int, int], label: str | None = None) -> None:
    x, y, w, h = rect
    shadow = Image.new("RGBA", (w + 50, h + 50), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle((18, 18, w + 18, h + 18), radius=28, fill=(0, 0, 0, 125))
    shadow = shadow.filter(ImageFilter.GaussianBlur(16))
    canvas.alpha_composite(shadow, (x - 18, y - 12))

    card = Image.new("RGBA", (w, h), (248, 249, 251, 255))
    try:
        with Image.open(path) as opened:
            photo = ImageOps.contain(opened.convert("RGB"), (w - 34, h - (76 if label else 34)), method=Image.Resampling.LANCZOS)
        px = (w - photo.width) // 2
        py = (h - (76 if label else 34) - photo.height) // 2 + 8
        card.alpha_composite(photo.convert("RGBA"), (px, py))
    except Exception:
        pass
    cd = ImageDraw.Draw(card)
    if label:
        cd.rounded_rectangle((12, h - 62, w - 12, h - 12), radius=16, fill=(18, 22, 32, 245))
        f = _font(44)
        txt = label[:24]
        while cd.textbbox((0, 0), txt, font=f)[2] > w - 42 and len(txt) > 8:
            txt = txt[:-2].rstrip() + "…"
        box = cd.textbbox((0, 0), txt, font=f)
        cd.text(((w - (box[2] - box[0])) / 2, h - 52), txt, font=f, fill=(255, 255, 255))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=28, fill=255)
    card.putalpha(mask)
    canvas.alpha_composite(card, (x, y))


def _frame_from_video(video_path: Path, destination: Path) -> Path | None:
    try:
        import cv2
        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            return None
        count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        seconds = max(1, (count / fps) * 0.22)
        cap.set(cv2.CAP_PROP_POS_MSEC, seconds * 1000)
        ok, frame = cap.read()
        cap.release()
        if not ok:
            return None
        frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        Image.fromarray(frame).save(destination, quality=95)
        return destination
    except Exception:
        return None


def generate_thumbnail(project, cfg: dict, script: dict, entries: list[dict], video_path: Path) -> Path:
    """Write projects/<name>/out/thumbnail.png (1280x720); uses no external API."""
    out = project.out_dir / "thumbnail.png"
    sources = _source_images(project, entries)
    if not sources:
        frame = _frame_from_video(video_path, project.out_dir / "_thumbnail_frame.jpg")
        if frame:
            sources = [(str(project.facts.get("short_name") or project.facts.get("product_name") or "Product"), frame)]
    if not sources:
        raise RuntimeError("No usable product photo or video frame was available for the thumbnail.")

    if SIZE == (2160, 3840):
        canvas = Image.new("RGBA", SIZE, (13, 17, 27, 255))
        draw = ImageDraw.Draw(canvas)
        accent = cfg.get("templates", {}).get(cfg.get("video", {}).get("template", "best"), {}).get("accent")
        if not isinstance(accent, (list, tuple)) or len(accent) < 3:
            accent = cfg.get("video", {}).get("accent_color", [255, 176, 0])
        accent = tuple(max(0, min(255, int(v))) for v in accent[:3])
        draw.rounded_rectangle((144, 200, 176, 780), radius=8, fill=accent)
        draw.rounded_rectangle((240, 220, 1240, 348), radius=26, fill=(*accent, 255))
        draw.text((296, 252), "QUICK PRODUCT LOOK", font=_font(50), fill=(14, 17, 25))
        title = re.sub(r"\s+", " ", str(script.get("title") or project.facts.get("product_name") or project.asin).strip())
        font = _font(152)
        lines = _wrap(draw, title, font, 1680, 4)
        while len(lines) > 3 and font.size > 96:
            font = _font(font.size - 8)
            lines = _wrap(draw, title, font, 1680, 4)
        y = 520
        for line in lines:
            draw.text((240, y), line, font=font, fill=(255, 255, 255), stroke_width=1, stroke_fill=(0, 0, 0))
            y += font.size + 48
        subline = str(project.facts.get("category") or "A practical product look").strip().upper()[:48]
        draw.text((248, y + 60), subline, font=_font(52), fill=(190, 202, 218))
        if len(sources) == 1:
            _rounded_photo(canvas, sources[0][1], (230, 1640, 1700, 1800))
        else:
            count = min(3, len(sources))
            card_w, gap = 520, 70
            start_x = (2160 - (count * card_w + (count - 1) * gap)) // 2
            for i, (label, path) in enumerate(sources[:count]):
                _rounded_photo(canvas, path, (start_x + i * (card_w + gap), 1800, card_w, 1560), label=label)
        draw = ImageDraw.Draw(canvas)
        draw.text((240, 3620), "SUMMER SECTION", font=_font(44), fill=(143, 157, 178))
        canvas.convert("RGB").save(out, format="PNG", optimize=True)
        (project.out_dir / "_thumbnail_frame.jpg").unlink(missing_ok=True)
        return out

    canvas = Image.new("RGBA", SIZE, (13, 17, 27, 255))
    px = canvas.load()
    for y in range(SIZE[1]):
        t = y / SIZE[1]
        c = (int(17 - 6 * t), int(24 - 7 * t), int(39 - 9 * t), 255)
        for x in range(SIZE[0]):
            px[x, y] = c
    draw = ImageDraw.Draw(canvas)
    accent = cfg.get("templates", {}).get(cfg.get("video", {}).get("template", "best"), {}).get("accent")
    if not isinstance(accent, (list, tuple)) or len(accent) < 3:
        accent = cfg.get("video", {}).get("accent_color", [255, 176, 0])
    accent = tuple(max(0, min(255, int(v))) for v in accent[:3])

    # Decorative accent geometry keeps the title area visually distinct.
    draw.rounded_rectangle((58, 58, 68, 650), radius=5, fill=accent)
    deco = Image.new("RGBA", SIZE, (0, 0, 0, 0))             # translucent shapes need their own layer: drawing straight onto
    dd = ImageDraw.Draw(deco)                                  # the RGBA canvas would overwrite pixels and look solid
    dd.ellipse((1010, -180, 1430, 240), fill=(*accent, 30))
    dd.ellipse((1080, 500, 1400, 820), fill=(255, 255, 255, 10))
    canvas.alpha_composite(deco)
    draw = ImageDraw.Draw(canvas)

    is_list = bool(project.compare and project.compare.get("kind") == "list")
    is_compare = bool(project.compare and project.compare.get("kind") == "compare")
    kicker = "TOP PICKS" if is_list else "SIDE-BY-SIDE COMPARISON" if is_compare else "PRODUCT REVIEW"
    kicker_font = _font(22)
    kicker_w = draw.textbbox((0, 0), kicker, font=kicker_font)[2]
    draw.rounded_rectangle((100, 86, 100 + kicker_w + 44, 136), radius=22, fill=(*accent, 255))   # fits the longest label
    draw.text((122, 97), kicker, font=kicker_font, fill=(14, 17, 25))

    title = str(script.get("title") or project.facts.get("product_name") or project.asin).strip()
    title = re.sub(r"\s+", " ", title)
    title_font = _font(64)
    lines = _wrap(draw, title, title_font, 565, 3)
    while len(lines) > 2 and title_font.size > 46:
        title_font = _font(title_font.size - 3)
        lines = _wrap(draw, title, title_font, 565, 3)
    y = 190
    for line in lines:
        draw.text((100, y), line, font=title_font, fill=(255, 255, 255), stroke_width=1, stroke_fill=(0, 0, 0))
        y += title_font.size + 18

    subline = str(project.facts.get("category") or "A practical buying guide").strip()
    subline = subline[:58]
    draw.text((102, min(520, y + 22)), subline.upper(), font=_font(23), fill=(190, 202, 218))

    # Single-product videos get one large hero photo; lists/comparisons get a small lineup.
    if len(sources) == 1:
        _rounded_photo(canvas, sources[0][1], (735, 95, 470, 530))
    else:
        count = min(3, len(sources))
        card_w = 190 if count == 3 else 225
        gap = 18
        total_w = count * card_w + (count - 1) * gap
        start_x = 710 + (500 - total_w) // 2
        for i, (label, path) in enumerate(sources[:count]):
            y_card = 165 + (i % 2) * 34
            _rounded_photo(canvas, path, (start_x + i * (card_w + gap), y_card, card_w, 390), label=label)

    draw = ImageDraw.Draw(canvas)
    draw.text((100, 640), "SUMMER SECTION", font=_font(18), fill=(143, 157, 178))
    canvas.convert("RGB").save(out, format="PNG", optimize=True)
    (project.out_dir / "_thumbnail_frame.jpg").unlink(missing_ok=True)
    return out
