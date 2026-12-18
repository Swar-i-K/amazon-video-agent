"""Animated ranked-product showcase overlays for Top-N list videos.

The existing footage renderer continues to provide the product imagery and camera motion.
This module adds a list-only purple showcase treatment, fact-bound product highlights, and a
closing ranked-card recap. Single-product and comparison videos do not use this module.
"""
from __future__ import annotations

import math

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def _font(size: int, bold: bool = False):
    candidates = (
        ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
         "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"]
        if bold else
        ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
         "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"]
    )
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    return ImageFont.load_default()


def _fit_lines(draw, text, font, max_width, limit=3):
    words, lines, line = str(text or "").split(), [], ""
    for word in words:
        trial = (line + " " + word).strip()
        if draw.textlength(trial, font=font) <= max_width or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines[:limit]


def _rounded(draw, xy, radius, fill, outline=None, width=1):
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)


class ListShowcase:
    """Frame overlay for one ranked product at a time, followed by a Top-N recap."""

    def __init__(self, rows, total, products, labels, rank_labels, best_for, cfg):
        self.W = int(cfg["video"]["width"])
        self.H = int(cfg["video"]["height"])
        # Template "two" uses a black-and-champagne treatment. Other presets keep
        # the established neon-purple List Showcase until their designs are specified.
        self.champagne = (cfg.get("_tpl") or {}).get("key") == "two"
        self.products = products
        self.labels = labels
        self.rank_labels = rank_labels or []
        self.best_for = best_for or []
        # Show the product information panel only at the start of each product section.
        # The footage then plays cleanly, without a persistent card or viewing-frame overlay.
        self.spans = []
        introduced = set()
        intro_seconds = 4.2
        for row in rows:
            p = str(row.seg.get("product", "all"))
            if p.isdigit() and 1 <= int(p) <= len(labels) and p not in introduced:
                introduced.add(p)
                idx = int(p) - 1
                start = float(row.start)
                section_end = float(row.start + row.dur + row.pad * 0.6)
                end = min(section_end, start + intro_seconds)
                if end > start:
                    self.spans.append((idx, start, end))
        self.recap_start = max(0.0, float(total) - min(7.0, max(4.5, total * 0.08)))
        self.total = float(total)
        self._cache = {}

    def _color(self, champagne_color):
        """Select the champagne palette only for numbered template two."""
        if self.champagne:
            return champagne_color
        # Original neon-purple palette, retained for templates one, three, four and best.
        return {
            (17, 15, 13, 92): (23, 8, 48, 92),
            (15, 14, 12, 232): (12, 8, 29, 224),
            (211, 183, 125, 245): (190, 91, 255, 245),
            (207, 177, 112, 255): (211, 110, 255, 255),
            (91, 72, 43, 245): (117, 39, 190, 245),
            (244, 226, 190, 255): (231, 174, 255, 255),
            (250, 244, 230, 255): (255, 255, 255, 255),
            (224, 194, 133, 255): (222, 153, 255, 255),
            (76, 60, 36, 255): (78, 25, 126, 255),
            (232, 222, 202, 255): (235, 228, 248, 255),
            (213, 183, 124, 255): (226, 153, 255, 255),
            (245, 238, 222, 255): (246, 241, 252, 255),
            (211, 183, 125, 235): (220, 145, 255, 235),
            (211, 183, 125, 220): (209, 116, 255, 220),
            (12, 11, 10, 242): (14, 5, 31, 242),
            (20, 18, 15, 242): (25, 8, 52, 242),
            (190, 157, 91, 255): (153, 68, 220, 255),
            (39, 34, 26, 255): (39, 19, 67, 255),
            (225, 215, 193, 255): (220, 207, 235, 255),
        }.get(champagne_color, champagne_color)

    def _product_panel(self, idx):
        key = ("product", idx)
        if key in self._cache:
            return self._cache[key]
        W, H = self.W, self.H
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        # Subtle full-frame violet wash; keeps the actual product footage visible.
        d.rectangle((0, 0, W, H), fill=self._color((17, 15, 13, 92)))
        left, top, right, bottom = int(W*.045), int(H*.12), int(W*.57), int(H*.88)
        _rounded(d, (left, top, right, bottom), int(H*.035), self._color((15, 14, 12, 232)),
                 self._color((211, 183, 125, 245)), max(2, int(H*.004)))
        # Neon accent rail and rank capsule.
        d.rounded_rectangle((left+int(W*.018), top+int(H*.045), left+int(W*.027), bottom-int(H*.045)),
                            radius=8, fill=self._color((207, 177, 112, 255)))
        pill = (left+int(W*.055), top+int(H*.055), left+int(W*.29), top+int(H*.145))
        _rounded(d, pill, int(H*.025), self._color((91, 72, 43, 245)), self._color((244, 226, 190, 255)), 2)
        f_pill = _font(int(H*.034), True)
        d.text((pill[0]+int(W*.018), pill[1]+int(H*.018)), f"TOP {len(self.labels)}  •  #{idx+1}",
               font=f_pill, fill=self._color((250, 244, 230, 255)))
        f_rank = _font(int(H*.16), True)
        d.text((left+int(W*.055), top+int(H*.17)), f"#{idx+1}", font=f_rank,
               fill=self._color((224, 194, 133, 255)), stroke_width=2, stroke_fill=self._color((76, 60, 36, 255)))
        label = self.labels[idx] if idx < len(self.labels) else f"Product {idx+1}"
        f_title = _font(int(H*.055), True)
        title_lines = _fit_lines(d, label, f_title, int(W*.43), 2)
        y = top+int(H*.39)
        for line in title_lines:
            d.text((left+int(W*.055), y), line, font=f_title, fill=self._color((250, 244, 230, 255)))
            y += int(H*.065)
        best = self.best_for[idx] if idx < len(self.best_for) else ""
        if best:
            f_sub = _font(int(H*.031), True)
            d.text((left+int(W*.055), y+int(H*.018)), "BEST FOR", font=f_sub, fill=self._color((224, 194, 133, 255)))
            y += int(H*.07)
            f_body = _font(int(H*.031))
            for line in _fit_lines(d, best, f_body, int(W*.43), 2):
                d.text((left+int(W*.055), y), line, font=f_body, fill=self._color((232, 222, 202, 255)))
                y += int(H*.045)
        facts = self.products[idx].facts if idx < len(self.products) else {}
        pros = [str(x).strip() for x in (facts.get("pros") or []) if str(x).strip()][:3]
        if pros:
            f_bullet = _font(int(H*.028))
            y = max(y+int(H*.025), top+int(H*.66))
            for item in pros:
                if y > bottom-int(H*.07):
                    break
                d.ellipse((left+int(W*.057), y+int(H*.012), left+int(W*.067), y+int(H*.022)),
                          fill=self._color((213, 183, 124, 255)))
                lines = _fit_lines(d, item, f_bullet, int(W*.40), 1)
                if lines:
                    d.text((left+int(W*.08), y), lines[0], font=f_bullet, fill=self._color((245, 238, 222, 255)))
                y += int(H*.055)
        # A framed viewing window on the right intentionally leaves the real product footage exposed.
        rx0, ry0, rx1, ry1 = int(W*.64), int(H*.15), int(W*.955), int(H*.83)
        _rounded(d, (rx0, ry0, rx1, ry1), int(H*.035), (0,0,0,0), self._color((211, 183, 125, 235)), max(3,int(H*.006)))
        # Corner glints.
        for x, y0 in ((rx0,ry0),(rx1-int(H*.04),ry0),(rx0,ry1-int(H*.04)),(rx1-int(H*.04),ry1-int(H*.04))):
            _rounded(d,(x,y0,x+int(H*.04),y0+int(H*.04)),int(H*.012),self._color((211, 183, 125, 220)))
        self._cache[key] = np.asarray(im)
        return self._cache[key]

    def _recap(self):
        key = ("recap", 0)
        if key in self._cache:
            return self._cache[key]
        W, H = self.W, self.H
        im = Image.new("RGBA", (W,H), self._color((12, 11, 10, 242)))
        d = ImageDraw.Draw(im)
        d.rectangle((0,0,W,H), fill=self._color((20, 18, 15, 242)))
        d.text((int(W*.07),int(H*.055)), f"THE TOP {len(self.labels)}", font=_font(int(H*.075),True),
               fill=self._color((250, 244, 230, 255)), stroke_width=1, stroke_fill=self._color((190, 157, 91, 255)))
        d.text((int(W*.072),int(H*.15)), "QUICK COMPARISON", font=_font(int(H*.027),True),
               fill=self._color((224, 194, 133, 255)))
        n = len(self.labels)
        cols = min(3, n)
        rows = int(math.ceil(n / cols))
        gap = int(W*.018)
        x0, y0 = int(W*.055), int(H*.25)
        cw = int((W*.89 - gap*(cols-1))/cols)
        ch = int((H*.62 - gap*(rows-1))/rows)
        compact = n > 6
        rank_size = int(H*(.042 if compact else .06))
        title_size = int(H*(.024 if compact else .031))
        title_advance = int(H*(.029 if compact else .04))
        best_size = int(H*(.018 if compact else .022))
        best_advance = int(H*(.022 if compact else .03))
        for i, label in enumerate(self.labels):
            row, col = divmod(i, cols)
            x, y = x0+col*(cw+gap), y0+row*(ch+gap)
            _rounded(d,(x,y,x+cw,y+ch),int(H*.025),self._color((39, 34, 26, 255)),self._color((190, 157, 91, 255)),3)
            d.text((x+int(cw*.06),y+int(ch*.07)),f"#{i+1}",font=_font(rank_size,True),fill=self._color((224, 194, 133, 255)))
            title_y = y+int(ch*(.30 if compact else .36))
            for line in _fit_lines(d,label,_font(title_size,True),int(cw*.86),2):
                d.text((x+int(cw*.06),title_y),line,font=_font(title_size,True),fill=self._color((250, 244, 230, 255)))
                title_y += title_advance
            best = self.best_for[i] if i < len(self.best_for) else ""
            if best:
                lines = _fit_lines(d,best,_font(best_size),int(cw*.86),2)
                by = y+int(ch*(.65 if compact else .72))
                for line in lines:
                    d.text((x+int(cw*.06),by),line,font=_font(best_size),fill=self._color((225, 215, 193, 255)))
                    by += best_advance
        d.text((int(W*.07),int(H*.92)),"PRODUCT LINKS IN THE DESCRIPTION",font=_font(int(H*.026),True),
               fill=self._color((224, 194, 133, 255)))
        self._cache[key] = np.asarray(im)
        return self._cache[key]

    def apply(self, frame: np.ndarray, t: float) -> None:
        if t >= self.recap_start:
            rgba = self._recap()
            # Smooth recap entrance over the first 0.55 seconds.
            a = min(1.0, max(0.0, (t-self.recap_start)/0.55))
            rgb = rgba[:,:,:3].astype(np.float32)
            alpha = (rgba[:,:,3:4].astype(np.float32)/255.0)*a
            frame[:] = np.clip(frame.astype(np.float32)*(1-alpha) + rgb[:,:,::-1]*alpha,0,255).astype(np.uint8)
            return
        active = next((s for s in self.spans if s[1] <= t <= s[2]), None)
        if not active:
            return
        idx, start, end = active
        rgba = self._product_panel(idx)
        # Fade the showcase in/out at section boundaries.
        fade = min(1.0, max(0.0,(t-start)/0.35), max(0.0,(end-t)/0.35))
        alpha = (rgba[:,:,3:4].astype(np.float32)/255.0)*fade
        frame[:] = np.clip(frame.astype(np.float32)*(1-alpha)+rgba[:,:,:3][:,:,::-1].astype(np.float32)*alpha,0,255).astype(np.uint8)


class BroadcastHUD:
    """Broadcast-style persistent HUD for ranked list videos using template four."""
    RED = (239, 48, 67, 255)
    YELLOW = (255, 218, 0, 255)
    BLUE = (34, 145, 255, 255)
    WHITE = (250, 252, 255, 255)
    DARK = (8, 11, 16, 238)

    def __init__(self, rows, total, products, labels, rank_labels, best_for, cfg):
        self.W, self.H = int(cfg["video"]["width"]), int(cfg["video"]["height"])
        self.products, self.labels = products, labels
        self.rank_labels, self.best_for = rank_labels or [], best_for or []
        self.total = float(total)
        self.spans, seen = [], set()
        for row in rows:
            raw = str(row.seg.get("product", "all"))
            if raw.isdigit() and 1 <= int(raw) <= len(labels) and raw not in seen:
                seen.add(raw)
                self.spans.append((int(raw)-1, float(row.start),
                                   max(float(row.start)+2.5, float(row.start+row.dur+row.pad*.6))))
        self.recap_start = max(0.0, self.total-min(8.0, max(5.0, self.total*.10)))
        self.ticker = "     •     ".join(self._ticker_item(i, v) for i, v in enumerate(labels))
        self.fonts = {}

    def _f(self, size, bold=True):
        key=(size,bold)
        if key not in self.fonts: self.fonts[key]=_font(size,bold)
        return self.fonts[key]

    def _price(self, idx):
        facts=self.products[idx].facts if idx < len(self.products) else {}
        def num(*keys):
            for key in keys:
                value=facts.get(key)
                try:
                    if value is not None and str(value).strip().lower() not in ("","not verified","n/a","unknown"):
                        return float(str(value).replace("$","").replace(",","").strip())
                except (TypeError,ValueError): pass
            return None
        now=num("current_price","price","price_snapshot")
        was=num("list_price","original_price","was_price")
        pct=num("discount_percent","discount")
        if pct is None and now is not None and was is not None and was>now>0:
            pct=round((was-now)/was*100)
        return now,was,pct

    def _ticker_item(self, idx, label):
        now, was, pct = self._price(idx)
        bits = [f"#{idx+1} {str(label).upper()}"]
        if now is not None: bits.append(f"${now:,.2f}")
        if pct is not None and pct > 0: bits.append(f"{pct:.0f}% OFF")
        return "  ".join(bits)

    def _draw(self, idx, t):
        W,H=self.W,self.H
        im=Image.new("RGBA",(W,H),(0,0,0,0)); d=ImageDraw.Draw(im)
        facts=self.products[idx].facts if idx<len(self.products) else {}
        title=str(facts.get("short_name") or self.labels[idx])[:58]
        now,was,pct=self._price(idx)
        verdict=str((self.rank_labels[idx] if idx<len(self.rank_labels) else "") or
                    (self.best_for[idx] if idx<len(self.best_for) else "") or "SEE PRODUCT DETAILS").upper()[:30]
        # Persistent top broadcast rail and active rank stepper.
        d.rectangle((0,0,W,int(H*.078)),fill=self.DARK)
        d.rounded_rectangle((int(W*.025),int(H*.016),int(W*.105),int(H*.063)),16,fill=self.RED)
        d.text((int(W*.065),int(H*.039)),"● LIVE",font=self._f(int(H*.025)),fill=self.WHITE,anchor="mm")
        d.rounded_rectangle((int(W*.12),int(H*.014),int(W*.69),int(H*.064)),16,fill=(29,35,44,245))
        d.text((int(W*.14),int(H*.039)),title,font=self._f(int(H*.025)),fill=self.WHITE,anchor="lm")
        for rank in range(1,min(5,len(self.labels))+1):
            xx=int(W*.73)+(rank-1)*int(W*.047); active=rank==idx+1
            d.rounded_rectangle((xx,int(H*.018),xx+int(W*.039),int(H*.061)),10,
                                fill=self.YELLOW if active else (53,61,72,255))
            d.text((xx+int(W*.0195),int(H*.039)),str(rank),font=self._f(int(H*.025)),
                   fill=(10,12,16,255) if active else self.WHITE,anchor="mm")
        # Floating lower-third with rank, title, verified price fields and verdict.
        y0,y1=int(H*.72),int(H*.91)
        d.rounded_rectangle((int(W*.025),y0,int(W*.975),y1),22,fill=(8,11,16,246),outline=(75,88,105,255),width=2)
        d.rounded_rectangle((int(W*.04),y0+int(H*.025),int(W*.12),y0+int(H*.105)),14,fill=self.RED)
        d.text((int(W*.08),y0+int(H*.065)),f"#{idx+1}",font=self._f(int(H*.055)),fill=self.WHITE,anchor="mm")
        d.text((int(W*.145),y0+int(H*.028)),title[:52],font=self._f(int(H*.032)),fill=self.WHITE)
        if now is None:
            d.text((int(W*.145),y0+int(H*.095)),"PRICE NOT VERIFIED",font=self._f(int(H*.027)),fill=self.YELLOW)
        else:
            d.text((int(W*.145),y0+int(H*.092)),f"NOW  ${now:,.2f}",font=self._f(int(H*.043)),fill=self.YELLOW)
            if was is not None and was>now:
                d.text((int(W*.31),y0+int(H*.092)),f"WAS  ${was:,.2f}",font=self._f(int(H*.024)),fill=(190,196,205,255))
            if pct is not None and pct>0:
                d.rounded_rectangle((int(W*.46),y0+int(H*.055),int(W*.55),y0+int(H*.105)),12,fill=self.RED)
                d.text((int(W*.505),y0+int(H*.08)),f"{pct:.0f}% OFF",font=self._f(int(H*.021)),fill=self.WHITE,anchor="mm")
        d.rounded_rectangle((int(W*.70),y0+int(H*.055),int(W*.95),y0+int(H*.125)),18,fill=self.BLUE)
        d.text((int(W*.825),y0+int(H*.09)),verdict,font=self._f(int(H*.021)),fill=self.WHITE,anchor="mm")
        # Continuous product ticker along the bottom edge.
        tf=self._f(int(H*.021)); ticker=self.ticker+"     •     "+self.ticker
        tw=max(1,int(d.textlength(ticker,font=tf))); off=int((t*W*.12)%tw)
        d.rectangle((0,int(H*.925),W,H),fill=(0,0,0,255))
        d.rectangle((0,int(H*.925),int(W*.13),H),fill=self.RED)
        d.text((int(W*.065),int(H*.963)),"LIVE DEALS",font=self._f(int(H*.021)),fill=self.WHITE,anchor="mm")
        d.text((int(W*.145)-off,int(H*.944)),ticker,font=tf,fill=self.YELLOW)
        d.text((int(W*.145)-off+tw,int(H*.944)),ticker,font=tf,fill=self.YELLOW)
        return im

    def _receipt(self, frame):
        W,H=self.W,self.H
        blurred=cv2.GaussianBlur(frame,(0,0),24)
        frame[:]=(blurred.astype(np.float32)*.20).astype(np.uint8)
        im=Image.new("RGBA",(W,H),(0,0,0,0)); d=ImageDraw.Draw(im)
        x0,y0,x1,y1=int(W*.29),int(H*.08),int(W*.71),int(H*.88)
        d.rectangle((x0,y0,x1,y1),fill=(247,246,239,255))
        d.text((x0+int(W*.035),y0+int(H*.035)),"THE RECEIPT",font=self._f(int(H*.043)),fill=(20,22,26,255))
        d.line((x0+int(W*.025),y0+int(H*.105),x1-int(W*.025),y0+int(H*.105)),fill=(20,22,26,255),width=2)
        yy=y0+int(H*.14)
        for i,label in enumerate(self.labels):
            now,_,_=self._price(i)
            price=f"${now:,.2f}" if now is not None else "PRICE UNVERIFIED"
            d.text((x0+int(W*.025),yy),f"{i+1}. {str(label)[:22]}  {price}",
                   font=self._f(int(H*.020),False),fill=(25,27,30,255))
            yy+=int(H*.075)
        d.line((x0+int(W*.025),yy,x1-int(W*.025),yy),fill=(20,22,26,255),width=2)
        savings = []
        for i in range(len(self.labels)):
            now, was, _ = self._price(i)
            if now is None or was is None or was <= now:
                savings = []
                break
            savings.append(was-now)
        if savings and len(savings) == len(self.labels):
            d.rounded_rectangle((x0+int(W*.025), yy+int(H*.015), x1-int(W*.025), yy+int(H*.085)),
                                10, fill=(229,38,112,255))
            d.text((x0+int(W*.045), yy+int(H*.050)), f"TOTAL YOU'D SAVE  ${sum(savings):,.2f}",
                   font=self._f(int(H*.023)), fill=self.WHITE, anchor="lm")
        else:
            d.text((x0+int(W*.025),yy+int(H*.025)),"VERIFY CURRENT LISTING BEFORE BUYING",
                   font=self._f(int(H*.019)),fill=(195,35,66,255))
        d.rounded_rectangle((int(W*.33),int(H*.80),int(W*.67),int(H*.865)),18,fill=self.BLUE)
        d.text((int(W*.50),int(H*.833)),"WHICH ONE WOULD YOU CHOOSE?",font=self._f(int(H*.021)),
               fill=self.WHITE,anchor="mm")
        rgba=np.asarray(im); a=rgba[:,:,3:4].astype(np.float32)/255.0
        frame[:]=np.clip(frame.astype(np.float32)*(1-a)+rgba[:,:,:3][:,:,::-1].astype(np.float32)*a,0,255).astype(np.uint8)

    def apply(self, frame: np.ndarray, t: float) -> None:
        if t>=self.recap_start:
            self._receipt(frame); return
        active=next((s for s in self.spans if s[1]<=t<=s[2]),None)
        idx=active[0] if active else 0
        rgba=np.asarray(self._draw(idx,t)); a=rgba[:,:,3:4].astype(np.float32)/255.0
        frame[:]=np.clip(frame.astype(np.float32)*(1-a)+rgba[:,:,:3][:,:,::-1].astype(np.float32)*a,0,255).astype(np.uint8)
