"""The Cover Artist (owner, Dec 22): click-pull covers for EVERY video on BOTH channels, always in English.

Style (approved by MOE): the most exciting frame, brightened and punchy; a 3-line stacked hook at the top
(one line on a tilted colour bar); a big emoji; and 3-4 drawn stickers that each state a TRUE fact from the
video itself (stopwatch with a number, speech bubble, tag, stamp, impact burst, hearts, lightning bolts).
All stickers are drawn here - no borrowed art. Text and stickers stay clear of the middle (the animal).

plan_cover() asks Gemini for the words (English, facts only from the script). render() draws the cover.
"""
import math
import os
import random

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from .common import FONTS, log

W, H = 1080, 1920
YEL, RED, WHITE, BLK = (255, 214, 10), (235, 30, 45), (255, 255, 255), (12, 12, 12)
COLORS = {"yellow": YEL, "red": RED, "blue": (80, 200, 255), "green": (60, 220, 90), "orange": (255, 140, 30),
          "pink": (255, 80, 170), "white": WHITE}
TINTS = {"yellow": (255, 190, 40), "red": (255, 70, 50), "blue": (40, 150, 255), "green": (60, 220, 90),
         "orange": (255, 120, 40), "pink": (255, 80, 170), "white": (200, 200, 200)}
EMOJIS = ["😱", "🤯", "😳", "😮", "🔥", "👀", "😨", "🤔"]

PLAN_PROMPT = """You design the THUMBNAIL (cover) of a vertical wildlife/science Short. It must make people
want to click, but every word must be TRUE according to the script below (no invented numbers, no "deadly",
"death", "world's first", "only" unless the script says exactly that). Write in ENGLISH even if the script is
in Hindi or Hinglish. Use short, punchy, curiosity words.

SCRIPT:
{text}

Return JSON:
{{"lines": ["TOP LINE", "KEY LINE", "BOTTOM LINE"],   // each 1-3 words, max 16 characters, CAPITALS
  "bar_line": 1,          // which line sits on the colour bar (0, 1 or 2) - the most surprising one
  "color": "yellow|red|blue|green|orange|pink",      // bar + mood colour that fits the subject
  "emoji": "one face emoji that fits (e.g. 😱 🤯 😳 😮 👀)",
  "stickers": [            // 3 or 4, each a DIFFERENT true fact or moment from the script
    {{"kind": "stopwatch", "text": "0.07s"}},          // only for a time/speed number from the script
    {{"kind": "bubble", "text": "GOTCHA!"}},           // a short fun reaction (max 12 characters)
    {{"kind": "tag", "text": "TONGUE UP TO 2x BODY"}}, // a true fact, max 24 characters
    {{"kind": "stamp", "text": "REAL FOOTAGE"}},       // a short label, max 16 characters
    {{"kind": "burst", "text": "x3"}},                 // a number or sound word, max 5 characters
    {{"kind": "hearts", "text": ""}},                  // only when hearts are the topic
    {{"kind": "bolts", "text": ""}}                    // speed / power / electricity
  ]}}
Use each kind at most once. Never claim "real footage" unless the script says the video shows real footage."""


def _font(size, name="Anton-Regular.ttf"):
    return ImageFont.truetype(os.path.join(FONTS, name), size)


def plan_cover(cfg, text, title=""):
    """The words + stickers for one video (English). Falls back to the title if Gemini is unavailable."""
    from .writer import gemini_json
    spec = None
    try:
        spec = gemini_json(cfg, PLAN_PROMPT.format(text=f"{title}\n{text}"[:4000]), temperature=0.8, paid_backup=True)
    except Exception as e:
        log(f"  cover words: Gemini failed ({str(e)[:100]})")
    if not spec or not isinstance(spec.get("lines"), list) or len(spec["lines"]) < 2:
        words = [w for w in str(title).upper().replace(":", " ").split() if w not in ("THE", "A", "AN")]
        spec = {"lines": [" ".join(words[:2]), " ".join(words[2:4]) or "?!", " ".join(words[4:6])], "bar_line": 1,
                "color": "yellow", "emoji": "😱", "stickers": []}
    spec["lines"] = [str(x).upper().strip()[:22] for x in spec["lines"][:3] if str(x).strip()]
    seen, st = set(), []
    for s in spec.get("stickers") or []:
        k = str(s.get("kind", "")).lower()
        if k in ("stopwatch", "bubble", "tag", "stamp", "burst", "hearts", "bolts") and k not in seen:
            seen.add(k)
            t = str(s.get("text", "")).strip()[:26]
            st.append({"kind": k, "text": t if k == "stopwatch" else t.upper()})
    spec["stickers"] = st[:4]
    return spec


# ---------------------------------------------------------------- drawing helpers
def _pop(img):
    img = ImageEnhance.Brightness(img).enhance(1.14)
    img = ImageEnhance.Contrast(img).enhance(1.25)
    img = ImageEnhance.Color(img).enhance(1.45)
    return img.filter(ImageFilter.UnsharpMask(radius=3, percent=110, threshold=2))


def _emoji(ch, size):
    try:
        f = ImageFont.truetype(os.path.join(FONTS, "NotoColorEmoji.ttf"), 109)
        im = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
        ImageDraw.Draw(im).text((80, 80), ch, font=f, embedded_color=True, anchor="mm")
        bb = im.getbbox()
        if not bb:
            return None
        im = im.crop(bb)
        return im.resize((size, int(size * im.height / im.width)), Image.LANCZOS)
    except Exception:
        return None


def _paste(base, st, xy, blur=12, k=.6):
    sh = Image.new("RGBA", st.size, (0, 0, 0, 0))
    sh.putalpha(st.getchannel("A").filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(v * k)))
    base.alpha_composite(sh, (int(xy[0]) + 12, int(xy[1]) + 16))
    base.alpha_composite(st, (int(xy[0]), int(xy[1])))


def _fit_font(text, size, max_w, min_size=70):
    f = _font(size)
    while f.getlength(text) > max_w and size > min_size:
        size -= 8
        f = _font(size)
    return f


def _stacked(base, lines, bar_line, bar, top_y=140):
    sizes = [175, 205, 220]
    y = top_y
    for i, text in enumerate(lines):
        is_bar = i == bar_line
        f = _fit_font(text, sizes[i] if i < 3 else 170, 860 if is_bar else 920)
        size = f.size
        tw = f.getlength(text)
        lay = Image.new("RGBA", base.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        if is_bar:
            ink = BLK if bar not in (RED,) else WHITE
            d.rounded_rectangle([(W - tw) / 2 - 36, y - 4, (W + tw) / 2 + 36, y + size * 1.32], radius=28,
                                fill=bar + (255,), outline=(0, 0, 0, 255), width=8)
            d.text((W / 2, y + size * 0.04), text, font=f, fill=ink + (255,), anchor="ma")
        else:
            fill = YEL if i == len(lines) - 1 and bar != YEL else WHITE
            d.text((W / 2, y), text, font=f, fill=fill + (255,), anchor="ma", stroke_width=max(10, size // 13),
                   stroke_fill=(0, 0, 0, 255))
        sh = Image.new("RGBA", base.size, (0, 0, 0, 0))
        sh.putalpha(lay.getchannel("A").filter(ImageFilter.GaussianBlur(10)).point(lambda v: int(v * .75)))
        base.alpha_composite(sh, (10, 16))
        if is_bar:
            lay = lay.rotate(-3, resample=Image.BICUBIC, center=(W / 2, y + size / 2))
        base.alpha_composite(lay)
        y += int(size * (1.42 if is_bar else 1.2))
    return y


def _burst(text, size, fill, rot=-12, spikes=16):
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c, R, r = size / 2, size / 2 - 8, size / 2 * .72
    pts = [(c + (R if i % 2 == 0 else r) * math.cos(math.pi * i / spikes),
            c + (R if i % 2 == 0 else r) * math.sin(math.pi * i / spikes)) for i in range(spikes * 2)]
    d.polygon(pts, fill=fill + (255,), outline=(0, 0, 0, 255), width=9)
    f = _fit_font(text, int(size * .3), size * .62, 30)
    d.text((c, c - f.size * .58), text, font=f, fill=BLK + (255,), anchor="ma")
    return im.rotate(rot, expand=True, resample=Image.BICUBIC)


def _stamp(text, color=RED, w=500, rot=-6):
    f = _font(96)
    tw = int(f.getlength(text)) + 70
    im = Image.new("RGBA", (tw, 150), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([6, 6, tw - 7, 143], radius=18, outline=color + (255,), width=12, fill=(255, 255, 255, 235))
    d.text((tw / 2, 22), text, font=f, fill=color + (255,), anchor="ma")
    w = min(w, tw)
    im = im.resize((w, int(150 * w / tw)), Image.LANCZOS)
    return im.rotate(rot, expand=True, resample=Image.BICUBIC)


def _tag(text, fill=YEL, w=760, rot=-3):
    f = _font(84)
    tw = int(f.getlength(text)) + 70
    im = Image.new("RGBA", (tw, 130), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([5, 5, tw - 6, 124], radius=20, fill=fill + (255,), outline=(0, 0, 0, 255), width=8)
    d.text((tw / 2, 18), text, font=f, fill=(BLK if fill != RED else WHITE) + (255,), anchor="ma")
    if tw > w:
        im = im.resize((w, int(130 * w / tw)), Image.LANCZOS)
    return im.rotate(rot, expand=True, resample=Image.BICUBIC)


def _bubble(text, w=420, tail="left"):
    f = _fit_font(text, 88, 520, 50)
    tw = max(w, int(f.getlength(text)) + 80)
    im = Image.new("RGBA", (tw + 20, 230), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([8, 8, tw, 150], radius=60, fill=WHITE + (255,), outline=(0, 0, 0, 255), width=9)
    tx = 70 if tail == "left" else tw - 110
    d.polygon([(tx, 140), (tx + 60, 140), (tx - 10 if tail == "left" else tx + 90, 222)], fill=WHITE + (255,),
              outline=(0, 0, 0, 255))
    d.rectangle([tx + 6, 132, tx + 54, 146], fill=WHITE + (255,))
    d.text(((tw + 8) / 2, 79), text, font=f, fill=BLK + (255,), anchor="mm")
    return im


def _bolt(h=220, rot=15):
    s = h / 260
    pts = [(110, 0), (20, 150), (95, 150), (60, 260), (180, 90), (105, 90), (150, 0)]
    im = Image.new("RGBA", (int(200 * s), int(270 * s)), (0, 0, 0, 0))
    ImageDraw.Draw(im).polygon([(x * s, y * s) for x, y in pts], fill=YEL + (255,), outline=(0, 0, 0, 255),
                               width=max(3, int(8 * s)))
    return im.rotate(rot, expand=True, resample=Image.BICUBIC)


def _stopwatch(text, size=260):
    im = Image.new("RGBA", (size, int(size * 1.15)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c, top = size / 2, size * .15
    d.rectangle([c - 26, 0, c + 26, top], fill=(40, 40, 40, 255), outline=(0, 0, 0, 255), width=6)
    d.ellipse([10, top, size - 10, top + size - 20], fill=WHITE + (255,), outline=(0, 0, 0, 255), width=14)
    d.ellipse([34, top + 24, size - 34, top + size - 44], outline=RED + (255,), width=10)
    f = _fit_font(text, int(size * .26), size * .62, 24)
    d.text((c, top + (size - 20) / 2), text, font=f, fill=RED + (255,), anchor="mm")
    return im.rotate(-10, expand=True, resample=Image.BICUBIC)


def _heart(size=140):
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    pts = []
    for i in range(120):
        t = 2 * math.pi * i / 120
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((size / 2 + x * size / 36, size / 2 - y * size / 36 + 6))
    ImageDraw.Draw(im).polygon(pts, fill=RED + (255,), outline=(0, 0, 0, 255), width=7)
    return im


# ---------------------------------------------------------------- the cover
def render(frame, spec, out_path=None, seed=0):
    """frame: PIL image (any size). spec: from plan_cover(). Returns the 1080x1920 RGB cover."""
    rng = random.Random(seed)
    color = COLORS.get(str(spec.get("color", "yellow")).lower(), YEL)
    tint = TINTS.get(str(spec.get("color", "yellow")).lower(), TINTS["yellow"])
    base = _pop(ImageOps.fit(frame.convert("RGB"), (W, H), Image.LANCZOS, centering=(0.5, 0.45)))
    zoom = 1.08
    big = base.resize((int(W * zoom), int(H * zoom)), Image.LANCZOS)
    img = Image.new("RGBA", (W, H))
    img.paste(big, (-(big.width - W) // 2, -(big.height - H) // 2 + 60))
    # colour wash at the edges + dark band behind the words
    edge = Image.new("L", (W, H), 0)
    ImageDraw.Draw(edge).ellipse([-200, 200, W + 200, H + 300], fill=255)
    edge = edge.filter(ImageFilter.GaussianBlur(180)).point(lambda v: int((255 - v) * .45))
    wash = Image.new("RGBA", (W, H), tint + (255,))
    wash.putalpha(edge)
    img.alpha_composite(wash)
    band = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(band)
    for y in range(840):
        d.line([(0, y), (W, y)], fill=int(195 * (1 - y / 840) ** 1.3))
    dark = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    dark.putalpha(band)
    img.alpha_composite(dark)
    lines = spec["lines"] or ["?!"]
    bar_line = int(spec.get("bar_line", 1)) if str(spec.get("bar_line", 1)).isdigit() else 1
    bottom = _stacked(img, lines, min(bar_line, len(lines) - 1), color)
    y0 = max(bottom + 30, 900)
    # stickers in fixed slots that keep the middle (the animal) clear
    left_used = False
    for s in spec.get("stickers") or []:
        k, t = s["kind"], s.get("text", "")
        try:
            if k == "bubble" and t:
                _paste(img, _bubble(t), (40, y0 + 40))
                left_used = True
            elif k == "stopwatch" and t:
                _paste(img, _stopwatch(t), (790, y0 + 20))
            elif k == "burst" and t:
                _paste(img, _burst(t, 290, color if color != YEL else YEL, rot=rng.choice([-14, 12])), (770, y0 + 40))
            elif k == "bolts":
                _paste(img, _bolt(200, 20), (620, y0 + 190))
                _paste(img, _bolt(150, -25), (960, y0 + 330))
            elif k == "hearts":
                for (sz, x, yy) in ((150, 60, 0), (130, 110, 160), (110, 40, 290)):
                    _paste(img, _heart(sz), (x, y0 + yy))
                left_used = True
            elif k == "tag" and t:
                tg = _tag(t, color if color not in (WHITE,) else YEL, w=860)
                _paste(img, tg, ((W - tg.width) // 2, 1440))
            elif k == "stamp" and t:
                stp = _stamp(t, RED if color != RED else (20, 20, 20), w=520)
                _paste(img, stp, ((W - stp.width) // 2 + 60, 1620))
        except Exception as e:
            log(f"  cover sticker '{k}' skipped ({str(e)[:80]})")
    em = _emoji(str(spec.get("emoji") or "😱")[:2], 250) or _emoji("😱", 250)
    if em:
        em = em.rotate(12, expand=True, resample=Image.BICUBIC)
        hearts = any(s["kind"] == "hearts" for s in spec.get("stickers") or [])
        _paste(img, em, (800, y0 + 330) if hearts else (50, y0 + 330))
    out = img.convert("RGB")
    if out_path:
        out.save(out_path, quality=92)
    return out


def make(cfg, frame, text, title="", out_path=None, seed=0):
    """One call: words from Gemini (English) + the drawing. Returns the PIL cover, or None on failure."""
    try:
        spec = plan_cover(cfg, text, title)
        log(f"  cover: {' / '.join(spec['lines'])} + {', '.join(s['kind'] for s in spec['stickers']) or 'no stickers'}")
        return render(frame, spec, out_path, seed)
    except Exception as e:
        log(f"  new cover failed ({str(e)[:150]})")
        return None
