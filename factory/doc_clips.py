"""Documentary -> Shorts (Nov 30, owner's OK - YouTube Studio's "Ideas for you" suggestion).
After each documentary is uploaded, its two strongest 18-35 s moments are cut into vertical Shorts:
a blurred backdrop, the film in the middle (with its own subtitles), a big headline on top and a
"full documentary on our channel" line at the bottom. They wait in the queue and post on Monday and
Wednesday at 1:15 PM (Edmonton time), between the normal Shorts, and point viewers to the documentary."""
import datetime as dt
import hashlib
import os
import re
import subprocess

from PIL import Image, ImageDraw, ImageFont

from .common import FONTS, ffmpeg_exe, log

WOW = re.compile(r"\d|\b(only|never|largest|biggest|smallest|fastest|deepest|oldest|longest|times|million|billion|"
                 r"impossible|nobody|no one|first|last)\b", re.I)
POST_DAYS = ((0, 13, 15), (2, 13, 15))  # (weekday, hour, minute) local: Monday and Wednesday 1:15 PM


def choose(parts, total, k=2, lo=18.0, hi=35.0):
    """parts: [{'text', 'start', 'end'}] (seconds in the film). Returns up to k (start, end, text) windows of
    whole paragraphs, 18-35 s long. The cold open (written to be the most jaw-dropping) comes first, the rest are
    ranked by surprising numbers and superlatives; the closing card is never used."""
    wins = []
    for i in range(len(parts)):
        for j in range(i, len(parts)):
            d = parts[j]["end"] - parts[i]["start"]
            if d > hi:
                break
            if d >= lo:
                wins.append((i, j, len(WOW.findall(" ".join(p["text"] for p in parts[i:j + 1])))))
                break
    picked = [w for w in wins if w[0] == 0][:1]
    for w in sorted(wins, key=lambda w: (-w[2], w[0])):
        if len(picked) >= k:
            break
        if parts[w[1]]["end"] < total - 10 and all(w[1] < p[0] or w[0] > p[1] for p in picked):
            picked.append(w)
    picked.sort()
    return [(max(0.0, parts[i]["start"] - 0.2), parts[j]["end"] + 0.5, " ".join(p["text"] for p in parts[i:j + 1]))
            for i, j, _ in picked]


def _font(name, size, var=None):
    f = ImageFont.truetype(os.path.join(FONTS, name), size)
    if var:
        try:
            f.set_variation_by_name(var)
        except Exception:
            pass
    return f


def _overlay(headline, path):
    """Transparent 1080x1920 layer: big headline above the film, 'full documentary' line below it."""
    img = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = _font("Anton-Regular.ttf", 96)
    lines, cur = [], ""
    for w in headline.upper().split():
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) <= 960:
            cur = t
        else:
            lines.append(cur)
            cur = w
    lines = [x for x in [*lines, cur] if x][:3]
    y = 380 - 56 * len(lines)
    for i, line in enumerate(lines):
        col = (255, 214, 10) if i == len(lines) - 1 and len(lines) > 1 else (255, 255, 255)
        d.text((540, y), line, font=f, fill=col, anchor="ma", stroke_width=6, stroke_fill=(0, 0, 0))
        y += 112
    f2 = _font("Montserrat-Variable.ttf", 44, "Bold")
    msg = "Full documentary on our channel"
    tw = d.textlength(msg, font=f2)
    x0, y0 = 540 - tw / 2 - 70, 1330
    d.rounded_rectangle([x0, y0, 540 + tw / 2 + 30, y0 + 84], radius=42, fill=(0, 0, 0, 170))
    d.polygon([(x0 + 26, y0 + 24), (x0 + 26, y0 + 60), (x0 + 56, y0 + 42)], fill=(255, 40, 40))
    d.text((x0 + 70, y0 + 42), msg, font=f2, fill=(255, 255, 255), anchor="lm")
    img.save(path)


def render(film, start, end, headline, out):
    dur = end - start
    ov = out + ".png"
    _overlay(headline, ov)
    fc = ("[0:v]split[a][b];[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
          "gblur=sigma=28,eq=brightness=-0.12[bg];[b]scale=1080:-2[fg];[bg][fg]overlay=0:(H-h)/2[v0];"
          f"[v0][1:v]overlay=0:0,fps=30,format=yuv420p[v];"
          f"[0:a]afade=t=in:d=0.3,afade=t=out:st={max(0.0, dur - 0.8):.2f}:d=0.8[a]")
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-ss", f"{start:.2f}", "-t", f"{dur:.2f}", "-i", film,
                    "-loop", "1", "-i", ov, "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{dur:.2f}",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-maxrate", "4M", "-bufsize", "8M",
                    "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out], check=True, timeout=900)
    os.remove(ov)
    return out


def _words(cfg, doc_title, texts):
    """One Gemini call for titles, headlines and captions; plain fallbacks if Gemini is busy."""
    from .writer import gemini_json
    res = None
    try:
        res = gemini_json(cfg, (
            f'Short vertical clips are cut from our documentary "{doc_title}". For EACH clip text below write a '
            'YouTube Shorts "title" (under 60 characters, names the subject and its most surprising fact), a '
            '"headline" for the screen (3 to 6 words, the fact itself) and a "caption" (1-2 sentences, 1 emoji). '
            'Use ONLY facts stated in the clip text. Reply JSON only: {"clips":[{"title":"","headline":"","caption":""}]}\n\n'
            + "\n\n".join(f"CLIP {i + 1}: {t}" for i, t in enumerate(texts))), temperature=0.7)
    except Exception as e:
        log(f"  (clip titles: Gemini failed {str(e)[:80]})")
    rows = res.get("clips") if isinstance(res, dict) else None
    out = []
    for i, t in enumerate(texts):
        r = rows[i] if isinstance(rows, list) and i < len(rows) and isinstance(rows[i], dict) else {}
        first = re.split(r"(?<=[.!?])\s+", t.strip())[0]
        out.append({"title": str(r.get("title") or doc_title)[:70],
                    "headline": str(r.get("headline") or " ".join(first.split()[:6])),
                    "caption": str(r.get("caption") or first)[:300]})
    return out


def _post_times(cfg, now_utc=None):
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(cfg.get("timezone", "America/Edmonton"))
    now = (now_utc or dt.datetime.now(dt.timezone.utc)).astimezone(tz)
    times = []
    for wd, h, m in POST_DAYS:
        days = (wd - now.weekday()) % 7
        t = (now + dt.timedelta(days=days)).replace(hour=h, minute=m, second=0, microsecond=0)
        if t <= now:
            t += dt.timedelta(days=7)
        times.append(t.astimezone(dt.timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds"))
    return sorted(times)


def queue(film, post, url, cfg, st, chat):
    """Cut, send to Telegram (that is where queued videos live) and queue the clips for posting."""
    from . import telegram as tg
    parts, total = post.get("_clip_parts") or [], post.get("_total") or 0
    wins = choose(parts, total)
    if not wins:
        log("  documentary clips: no 18-35 s moment found")
        return 0
    doc_title = post["youtube"]["title"]
    words = _words(cfg, doc_title, [w[2] for w in wins])
    times = _post_times(cfg)
    n = 0
    for k, ((s, e, text), wd) in enumerate(zip(wins, words)):
        out = os.path.join(os.path.dirname(film), f"doc_clip_{k + 1}.mp4")
        try:
            render(film, s, e, wd["headline"], out)
        except Exception as ex:
            log(f"  documentary clip {k + 1} failed: {str(ex)[:200]}")
            continue
        p = {"title": wd["title"], "created": dt.datetime.utcnow().isoformat(timespec="seconds"),
             "theme": "doc_clip", "hook": wd["headline"], "series": "Documentary clip", "question": "",
             "needs_check": False, "doubts": [], "format": "doc_clip", "hook_style": "doc_clip",
             "youtube": {"title": f"{wd['title'][:88]} #shorts",
                         "description": f"{wd['caption']}\n\nWatch the full documentary: {url}\n\n#shorts #documentary #facts",
                         "tags": ["shorts", "documentary", "facts", "nature", "science"]},
             "instagram": f"{wd['title']}\n\n{wd['caption']}\n\nThe full documentary is on our YouTube channel.\n\n#facts #documentary #nature",
             "facebook": f"{wd['title']}\n\n{wd['caption']}\n\nWatch the full documentary: {url}",
             "tiktok": f"{wd['caption']} #facts #documentary",
             "script": text[:500], "status": "review", "doc_url": url}
        when = times[min(k, len(times) - 1)]
        msg = tg.send_video(chat, out, f"🎞️ Documentary clip {k + 1}: {wd['title']}\n\nQueued: posts {when[:16]} UTC "
                                       f"to YouTube, Facebook and Instagram.\nFrom: {doc_title}")
        key = "dc" + hashlib.md5(f"{url}{k}".encode()).hexdigest()[:8]
        st.setdefault("pending", {})[key] = {"vid": key, "post": p, "file_id": msg["video"]["file_id"], "channel": "en",
                                             "created": p["created"], "doc_clip": True, "post_after": when}
        os.remove(out)
        n += 1
        log(f"  documentary clip {k + 1}: {e - s:.0f}s '{wd['title']}' queued for {when} UTC")
    return n


def due(st, now_utc=None):
    """Key of a queued documentary clip whose time has come (oldest first), or None."""
    now = (now_utc or dt.datetime.utcnow()).isoformat(timespec="seconds")
    keys = sorted((k for k, v in (st.get("pending") or {}).items() if v.get("doc_clip") and v.get("post_after", "9") <= now),
                  key=lambda k: st["pending"][k]["post_after"])
    return keys[0] if keys else None
