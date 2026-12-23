"""Animated-explainer SAMPLE (owner, Dec 13): the top-tier 3D look, made with fal.ai
(Nano Banana Pro + Nano Banana edit for the same character in every scene, Kling 3 Pro for the motion).

Run workflow > task:
  anim_sample        make everything fresh (about $3.10 on fal.ai)
  anim_redo_3        make scene 3 again (picture + motion), reuse the rest
  anim_revid_3       make only the motion of scene 3 again
  anim_reassemble    re-cut the video from the scenes already made (free)

It NEVER posts anything. The finished sample and every scene are pushed to the 'anim-sample' branch,
so Claude can check every frame before the owner sees it. FAL_KEY comes from GitHub Secrets."""
import json
import os
import shutil
import subprocess
import tempfile
import time

import requests

from .common import DATA, FONTS, ROOT, ffmpeg_exe, load_config, log

OUT = os.path.join(DATA, "anim_sample")
BRANCH = "anim-sample"
RAW = f"https://raw.githubusercontent.com/troubleseeker021-design/video-factory/{BRANCH}"
W, H, FPS = 1080, 1920, 30

STYLE = ("high-end 3D animated feature film still, soft global illumination, gentle rim light, subsurface "
         "scattering, rich saturated colours, shallow depth of field, clean cinematic composition, vertical 9:16 "
         "frame with the subject in the upper-middle, no text, no letters, no logos, no watermark")
CHAR = ("a cute ORIGINAL moray eel character: emerald-green smooth skin with small soft yellow spots, big "
        "expressive amber eyes, a rounded friendly face and a toothy but friendly grin")
SAME = ("Keep EXACTLY the same moray eel character, colours, eyes, face and 3D animated film style as the "
        "reference image. ")
NEG = ("blur, distort, low quality, text, letters, watermark, logo, extra eyes, extra heads, deformed, melting, "
       "clownfish, orange fish, fish with a face, body changing shape, fins, fish tail, dorsal fin, eel turning "
       "into a fish, extra animals, fish flying out of the mouth")

# one line of narration per scene; the picture changes when its line starts
SCENES = [
    {"line": "This eel is hiding a second mouth... inside its throat.",
     "img": f"{CHAR}, peeking out of a colourful coral reef cave with its mouth slightly open, turquoise water, "
            "god rays from above, tiny bubbles",
     "move": "The eel slowly leans out of the coral cave toward the camera, opens its mouth with a curious grin, "
             "gentle swaying, bubbles rising, slow cinematic push-in",
     "label": "SECRET SECOND JAW", "color": (255, 196, 0)},
    {"line": "Most fish slurp their food in, but a moray's head is too skinny to slurp.",
     "img": "The same eel beside a small plain silver sardine-like fish with realistic fish eyes and no cartoon face, the eel's narrow head shown in clear side profile, "
            "the eel puzzled and squinting at the fish, coral reef background",
     "move": "Static camera. The eel stays in the same place and pose; it purses its lips and tries to suck, a few "
             "tiny bubbles, but the small silver fish just hovers in front of its mouth and does not get closer; the "
             "eel frowns, puzzled. The eel's head and body keep exactly the same shape and size",
     "label": "TOO NARROW TO SLURP", "color": (235, 64, 52)},
    {"line": "So it keeps a backup jaw tucked deep in its throat.",
     "img": "Side-view educational cutaway of the same eel's head and throat: the skin of the throat is softly "
            "translucent glowing blue, and BEHIND the front teeth, deep inside the throat, a second smaller set of "
            "glowing golden jaws with tiny teeth is clearly visible; the eyes stay normal; dark blue water, magical "
            "but clear",
     "move": "Very slow push-in, the eel stays still with exactly the same shape: a smooth eel with no fins and no "
             "tail fin. Only the hidden golden second jaw inside the translucent throat glows brighter and twitches "
             "twice, soft sparkles",
     "label": "JAW 2: HIDDEN IN THE THROAT", "color": (255, 196, 0)},
    {"line": "It bites with jaw number one, then jaw number two shoots forward and grabs the fish.",
     "img": "Side view of the same eel with its mouth wide open holding a small plain silver sardine-like fish with realistic fish eyes and no cartoon face in its front teeth, and the "
            "second glowing golden inner jaw has shot forward out of its throat into the open mouth and clamps onto "
            "the fish, dynamic action, water motion",
     "move": "The glowing golden inner jaw yanks the silver fish backward, deeper into the eel's mouth and down its "
             "throat until the fish is gone inside; the fish never leaves the mouth; then the mouth closes with a "
             "satisfied gulp. The eel keeps exactly the same shape",
     "label": "JAW 1 BITES  +  JAW 2 GRABS", "color": (60, 200, 90)},
    {"line": "And drags it straight down. A built-in conveyor belt! Would you want a backup jaw?",
     "img": "The same eel with a satisfied happy smile and closed contented eyes, cheeks slightly puffed after "
            "swallowing, tiny bubbles, warm golden light, coral reef",
     "move": "Only the eel, no other fish or animals appear. The eel smiles happily, gives a playful wink to the "
             "camera and bobs gently in place, bubbles float up; its head and body keep exactly the same shape",
     "label": "DISCOVERED IN 2007", "color": (64, 156, 255)},
]
PRICES = {"fal-ai/nano-banana-pro": 0.15, "fal-ai/nano-banana/edit": 0.0398,
          "fal-ai/kling-video/v3/pro/image-to-video": 0.112 * 5}


# ------------------------------------------------------------------ fal.ai
def _fal(endpoint, body, timeout=1200):
    """Every fal.ai request in the factory goes through here (owner, Dec 23). The shared fal guard
    (factory/fal_guard.py) refuses to send anything when fal.ai is halted, a workflow is over its monthly limit or
    the guard's records are unreadable, and logs every request in the spending ledger."""
    from . import fal_guard
    try:
        rid = fal_guard.check(endpoint, body)    # reserves the maximum cost, or raises BEFORE anything is sent
    except Exception as e:
        try:
            fal_guard.record(None, endpoint, body, "blocked", err=e)
        except Exception:
            pass
        raise
    try:
        out = _fal_request(endpoint, body, timeout)
    except Exception as e:
        fal_guard.record(rid, endpoint, body, fal_guard.classify(e), err=e)
        raise
    try:
        fal_guard.record(rid, endpoint, body, "ok", out=out)
    except fal_guard.GuardError as e:            # already paid: keep the result, block the rest of the run
        log(f"fal guard: {e}")
    return out


def _fal_request(endpoint, body, timeout=1200):
    """Only ever called by _fal above - never call this directly (the guard would be bypassed)."""
    key = os.environ.get("FAL_KEY", "").strip()
    if not key:
        raise RuntimeError("FAL_KEY secret is missing - add it in GitHub > Settings > Secrets > Actions")
    hdr = {"Authorization": f"Key {key}", "Content-Type": "application/json"}
    try:
        r = requests.post(f"https://queue.fal.run/{endpoint}", headers=hdr, json=body, timeout=60)
    except requests.exceptions.Timeout as e:     # fal may or may not have queued it
        raise RuntimeError(f"fal.ai submission timeout {endpoint}: {str(e)[:200]}")
    except requests.exceptions.RequestException as e:
        raise RuntimeError(f"fal.ai submission error {endpoint}: {str(e)[:200]}")
    if r.status_code >= 400:
        raise RuntimeError(f"fal.ai refused {endpoint}: {r.status_code} {r.text[:300]}")
    job = r.json()
    t0 = time.time()
    while True:
        s = requests.get(job["status_url"], headers=hdr, timeout=30).json()
        if s.get("status") == "COMPLETED":
            break
        if s.get("error"):
            raise RuntimeError(f"fal.ai {endpoint} failed: {str(s.get('error'))[:300]}")
        if time.time() - t0 > timeout:
            raise TimeoutError(f"fal.ai {endpoint} took too long")
        time.sleep(6)
    res = requests.get(job["response_url"], headers=hdr, timeout=60)
    out = res.json()
    if res.status_code >= 400 or not isinstance(out, dict) or "detail" in out:
        raise RuntimeError(f"fal.ai {endpoint} result error: {str(out)[:300]}")
    return out


def _get(url, path):
    with requests.get(url, stream=True, timeout=300) as r:
        r.raise_for_status()
        with open(path, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    return path


# ------------------------------------------------------------------ overlays
def _font(name, size):
    from PIL import ImageFont
    return ImageFont.truetype(os.path.join(FONTS, name), size)


def _chip(text, color, path):
    """Big rounded label chip near the top, like the explainer reels (colour = meaning)."""
    from PIL import Image, ImageDraw, ImageFilter
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    f = _font("Anton-Regular.ttf", 74)
    d = ImageDraw.Draw(img)
    tw = d.textlength(text, font=f)
    x0, y0 = (W - tw) / 2 - 40, 300
    x1, y1 = (W + tw) / 2 + 40, 300 + 118
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([x0 + 6, y0 + 10, x1 + 6, y1 + 10], radius=34, fill=(0, 0, 0, 150))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(10)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([x0, y0, x1, y1], radius=34, fill=color + (245,))
    dark = sum(color) > 450
    d.text((W / 2, (y0 + y1) / 2), text, font=f, anchor="mm", fill=(20, 20, 20, 255) if dark else (255, 255, 255, 255))
    img.save(path)


def _caption(words, hi, path):
    """2-4 word caption in the lower third, the spoken word in yellow (our usual caption style)."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    txt = [w.upper() for w in words]
    size = 92
    while True:  # Dec 16: a long word (e.g. CROSS-CONNECTION) shrinks the line so it never runs off the screen
        f = _font("Anton-Regular.ttf", size)
        space = d.textlength(" ", font=f)
        widths = [d.textlength(w, font=f) for w in txt]
        if sum(widths) + space * (len(txt) - 1) <= W - 90 or size <= 50:
            break
        size -= 4
    x = (W - (sum(widths) + space * (len(txt) - 1))) / 2
    y = int(H * 0.70)
    for i, (w, wd) in enumerate(zip(txt, widths)):
        d.text((x, y), w, font=f, fill=(255, 214, 0, 255) if i == hi else (255, 255, 255, 255),
               stroke_width=9, stroke_fill=(0, 0, 0, 255))
        x += wd + space
    img.save(path)


# ------------------------------------------------------------------ build
def _prev_meta():
    try:
        r = requests.get(f"{RAW}/meta.json?x={int(time.time())}", timeout=30)
        return r.json() if r.status_code == 200 else {}
    except Exception:
        return {}


def run(redo=None, revid=None, reassemble=False):
    """redo/revid: lists of scene numbers (1-based) to make again; the others are reused from the last run."""
    cfg = load_config()
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT, exist_ok=True)
    prev = _prev_meta() if (redo or revid or reassemble) else {}
    old = {s["n"]: s for s in prev.get("scenes", [])}
    cost, scenes = 0.0, []
    hero_url = old.get(1, {}).get("image_url")
    for i, sc in enumerate(SCENES, 1):
        o = old.get(i, {})
        new_img = not o.get("image_url") or (redo and i in redo)
        new_vid = new_img or not o.get("video_url") or (revid and i in revid)
        if reassemble and o.get("image_url") and o.get("video_url"):
            new_img = new_vid = False
        img_url, vid_url = o.get("image_url"), o.get("video_url")
        if new_img:
            if i == 1:
                ep = "fal-ai/nano-banana-pro"
                res = _fal(ep, {"prompt": f"{sc['img']}. {STYLE}", "aspect_ratio": "9:16", "num_images": 1,
                                "resolution": "1K", "output_format": "png"})
            else:
                ep = "fal-ai/nano-banana/edit"
                res = _fal(ep, {"prompt": f"{SAME}{sc['img']}. {STYLE}", "image_urls": [hero_url],
                                "aspect_ratio": "9:16", "num_images": 1, "output_format": "png"})
            img_url = res["images"][0]["url"]
            cost += PRICES[ep]
            log(f"  scene {i}: picture made ({ep})")
        if i == 1:
            hero_url = img_url
        if new_vid:
            ep = "fal-ai/kling-video/v3/pro/image-to-video"
            res = _fal(ep, {"start_image_url": img_url, "prompt": f"{sc['move']}. 3D animated feature film style, "
                            "smooth natural motion, same character throughout", "duration": "5",
                            "generate_audio": False, "negative_prompt": NEG, "cfg_scale": 0.7})
            vid_url = res["video"]["url"]
            cost += PRICES[ep]
            log(f"  scene {i}: motion made (Kling 3 Pro)")
        _get(img_url, os.path.join(OUT, f"scene{i}.png"))
        _get(vid_url, os.path.join(OUT, f"clip{i}.mp4"))
        scenes.append({"n": i, "image_url": img_url, "video_url": vid_url, "label": sc["label"]})
    path, total = assemble(cfg)
    meta = {"made": time.strftime("%Y-%m-%d %H:%M:%S"), "spent_this_run_usd": round(cost, 2),
            "duration_s": round(total, 1), "scenes": scenes}
    with open(os.path.join(OUT, "meta.json"), "w") as f:
        json.dump(meta, f, indent=1)
    log(f"Animated sample ready: {total:.1f}s, this run cost about ${cost:.2f} on fal.ai")
    _push()
    return path


def assemble(cfg):
    from . import music, sfx, voice
    work = tempfile.mkdtemp(prefix="anim_")
    lines = [s["line"] for s in SCENES]
    wav = None
    try:
        wav, vdur, words = voice.gemini_narrate(lines, cfg, work, cfg.get("english_gemini_voice", "Charon"),
                                                lang="English", tempo=cfg.get("english_gemini_tempo", 1.0))
    except Exception as e:
        log(f"  Gemini voice failed ({str(e)[:120]}) - using the Microsoft voice")
    if wav is None:
        wav, vdur, words = voice.narrate(" ".join(lines), cfg, work)
    lead = 0.7  # the Deep Boom sting plays first
    if len(words) != sum(len(l.split()) for l in lines):  # e.g. the Microsoft voice splits words its own way
        allw = [w for l in lines for w in l.split()]
        tot = sum(len(w) + 1 for w in allw)
        t, words = 0.05, []
        for w in allw:
            d = (vdur - 0.1) * (len(w) + 1) / tot
            words.append({"word": w, "start": t, "end": t + d})
            t += d
    # which line each word belongs to -> scene start times
    counts = [len(l.split()) for l in lines]
    starts, k = [], 0
    for c in counts:
        starts.append(lead + (words[k]["start"] if k < len(words) else 0.0) if k else 0.0)
        k += c
    total = lead + vdur + 1.6
    durs = [b - a for a, b in zip(starts, starts[1:] + [total])]
    # 1. each clip fitted to its scene: 1080x1920, 30 fps, slowed a little or held on its last frame if needed
    parts = []
    for i, d in enumerate(durs, 1):
        src = os.path.join(OUT, f"clip{i}.mp4")
        cdur = _probe_dur(src) or 5.0
        slow = min(1.25, max(1.0, d / cdur))  # stretch up to 25% (smooth), then hold the last frame
        out = os.path.join(work, f"p{i}.mp4")
        vf = (f"setpts={slow:.4f}*PTS,scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS},"
              f"tpad=stop_mode=clone:stop_duration={max(0.0, d - cdur * slow) + 0.5:.2f},trim=duration={d:.3f},"
              "setpts=PTS-STARTPTS")
        subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", src, "-an", "-vf", vf, "-c:v", "libx264",
                        "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", out], check=True, timeout=600)
        parts.append(out)
    lst = os.path.join(work, "list.txt")
    with open(lst, "w") as f:
        f.writelines(f"file '{p}'\n" for p in parts)
    film = os.path.join(work, "film.mp4")
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
                    film], check=True)
    # 2. overlays: one label chip per scene + word-by-word captions
    over = []
    for i, (sc, a, d) in enumerate(zip(SCENES, starts, durs), 1):
        p = os.path.join(work, f"chip{i}.png")
        _chip(sc["label"], sc["color"], p)
        over.append((p, a + 0.35, a + min(d, 3.4) - 0.1))
    k = 0
    nxt = [words[i + 1]["start"] if i + 1 < len(words) else 1e9 for i in range(len(words))]
    for c in counts:
        group = words[k:k + c]
        for g in range(0, len(group), 3):
            chunk = group[g:g + 3]
            for j, w in enumerate(chunk):
                p = os.path.join(work, f"cap{k + g + j}.png")
                _caption([x["word"] for x in chunk], j, p)
                end = chunk[j + 1]["start"] if j + 1 < len(chunk) else min(w["end"] + 0.15, nxt[k + g + j])
                over.append((p, lead + w["start"], lead + max(end, w["start"] + 0.12)))
        k += c
    # 3. sound: Deep Boom, a whoosh on every cut, Soft Shimmer at the end, music under the voice
    ev = [(0.0, "brand", 0.8)] + [(a - 0.12, "whoosh", 0.45) for a in starts[1:]] + \
         [(total - 1.5, "soft_shimmer", 0.7)]
    fx = sfx.build_track(ev, total, os.path.join(work, "sfx.wav"))
    mus = music.pick_music(total, 7, work)
    args = ["-i", film]
    for p, a, b in over:
        args += ["-loop", "1", "-framerate", str(FPS), "-t", f"{max(0.2, b - a):.2f}", "-i", p]
    args += ["-i", wav, "-i", mus, "-i", fx]
    fc, cur = [], "[0:v]"
    for n, (p, a, b) in enumerate(over, 1):
        fade = (["fade=t=in:st=0:d=0.25:alpha=1", f"fade=t=out:st={max(0.0, b - a - 0.25):.2f}:d=0.25:alpha=1"]
                if "chip" in p else [])
        fc.append(f"[{n}:v]" + ",".join(["format=rgba", *fade, f"setpts=PTS-STARTPTS+{a:.3f}/TB"]) + f"[o{n}]")
        fc.append(f"{cur}[o{n}]overlay=0:0:eof_action=pass[v{n}]")
        cur = f"[v{n}]"
    vi = len(over) + 1
    fc.append(f"[{vi}:a]adelay={int(lead * 1000)}|{int(lead * 1000)},loudnorm=I=-14:TP=-1.5,asplit=2[vo][key]")
    fc.append(f"[{vi + 1}:a]volume=0.10,afade=t=out:st={total - 2:.2f}:d=2[mu]")
    fc.append("[mu][key]sidechaincompress=threshold=0.02:ratio=8:attack=15:release=400[mud]")
    fc.append(f"[vo][mud][{vi + 2}:a]amix=inputs=3:duration=longest:normalize=0,alimiter=limit=0.95[a]")
    out = os.path.join(OUT, "sample.mp4")
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", *args, "-filter_complex", ";".join(fc),
                    "-map", cur, "-map", "[a]", "-t", f"{total:.2f}", "-c:v", "libx264", "-preset", "medium",
                    "-crf", "19", "-pix_fmt", "yuv420p", "-r", str(FPS), "-c:a", "aac", "-b:a", "192k",
                    "-movflags", "+faststart", out], check=True, timeout=1200)
    shutil.rmtree(work, ignore_errors=True)
    return out, total


def _probe_dur(path):
    import re
    p = subprocess.run([ffmpeg_exe(), "-i", path], capture_output=True, text=True)
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", p.stderr)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0


def _push():
    """Puts the sample on the 'anim-sample' branch (main is never touched)."""
    tmp = tempfile.mkdtemp(prefix="animpush_")
    for f in os.listdir(OUT):
        shutil.copy(os.path.join(OUT, f), tmp)
    hdr = subprocess.run(["git", "-C", ROOT, "config", "--get", "http.https://github.com/.extraheader"],
                         capture_output=True, text=True).stdout.strip()
    url = subprocess.run(["git", "-C", ROOT, "remote", "get-url", "origin"], capture_output=True, text=True).stdout.strip()
    g = ["git", "-C", tmp]
    subprocess.run(g + ["init", "-q", "-b", BRANCH], check=True)
    subprocess.run(g + ["config", "user.name", "video-factory-bot"], check=True)
    subprocess.run(g + ["config", "user.email", "factory-bot@users.noreply.github.com"], check=True)
    if hdr:
        subprocess.run(g + ["config", "http.https://github.com/.extraheader", hdr], check=True)
    subprocess.run(g + ["add", "-A"], check=True)
    subprocess.run(g + ["commit", "-q", "-m", "Animated explainer sample (not posted)"], check=True)
    subprocess.run(g + ["push", "-q", "-f", url, f"{BRANCH}:{BRANCH}"], check=True, timeout=300)
    log(f"  sample pushed to the '{BRANCH}' branch")
