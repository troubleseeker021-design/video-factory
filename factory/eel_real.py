"""Realistic Moray eel Short (owner approved the script, Dec 14): real wildlife footage + X-ray / 3D blueprint
shots of the hidden second jaw. Made in checked steps so no money is wasted:

  eel_find                 FREE. Finds real moray footage on Pexels + Pixabay for every real shot and pushes
                           preview strips to the 'eel-real' branch so Claude can pick the best clip for each shot.
  eel_pics                 The 4 X-ray pictures (about $0.38 on fal.ai). eel_pics_3 = make only picture 3 again.
  eel_moves                Gentle motion for X-ray pictures 2, 3 and 4 (Kling 3 Pro, about $1.68).
                           eel_moves_4 = make only that motion again.
  eel_build:1=2,2=0@1.5    FREE. Cuts the video: shot 1 uses candidate 2, shot 2 uses candidate 0 from 1.5 s, ...

Every fal.ai call is checked against a hard spending cap kept on the branch (CAP below). It NEVER posts anything."""
import json
import os
import random
import shutil
import subprocess
import tempfile
import time
import urllib.parse

import requests

from .anim_sample import _caption, _chip, _fal, _get, _probe_dur
from .common import DATA, ROOT, ffmpeg_exe, load_config, log

OUT = os.path.join(DATA, "eel_real")
BRANCH = "eel-real"
W, H, FPS = 1080, 1920, 30
CAP = 2.30  # US dollars on fal.ai for this whole video, all steps together (owner has $2.85 left)
PRICES = {"fal-ai/nano-banana-pro": 0.15, "fal-ai/nano-banana/edit": 0.0398,
          "fal-ai/kling-video/v3/pro/image-to-video": 0.112 * 5}

# ------------------------------------------------------------------ the approved script (facts checked Dec 14:
# UC Davis / Nature 2007, National Geographic 2009 + 2013, Wikipedia giant moray, PADI)
LINES = [
    "This fish hides a second mouth inside its throat.",
    "Meet the moray eel. Over two hundred species, the biggest longer than three metres.",
    "That gaping mouth is not a threat. It is breathing, pumping water over its gills.",
    "Its eyesight is poor, so it hunts mostly by smell.",
    "But it has a problem. Most fish suck their prey in. A moray's head is too narrow to make suction.",
    "So it carries a backup. Behind its skull sits a second set of jaws, armed with curved teeth.",
    "The front jaws bite. Then the throat jaws launch forward, grab the prey, and drag it down.",
    "Scientists filmed it in 2007 with high-speed cameras and X-rays. Just like the monster in Alien.",
    "And some morays hunt in teams with groupers, which shake their bodies to call the eel.",
    "Its bite is painful and can easily get infected.",
    "Would you put your hand near that mouth?",
]
LABELS = [("HIDDEN SECOND MOUTH", (235, 64, 52)), ("200+ SPECIES  ·  UP TO 3 M", (255, 196, 0)),
          ("IT'S BREATHING", (64, 156, 255)), ("HUNTS BY SMELL", (60, 200, 90)), ("NO SUCTION", (235, 64, 52)), ("JAW 2", (255, 140, 0)),
          ("BITE  →  GRAB  →  DRAG", (60, 200, 90)), ("FILMED BY X-RAY  ·  2007", (255, 196, 0)),
          ("HUNTING PARTNERS", (64, 156, 255)), ("PAINFUL BITE", (235, 64, 52)), None]

# real shots: id -> search words (most specific first)
REAL = {
    "r1": ["moray eel open mouth", "moray eel close up", "moray eel"],
    "r2": ["moray eel swimming", "giant moray eel", "moray eel reef"],
    "r3": ["moray eel hole", "moray eel coral", "moray eel"],
    "r35": ["moray eel swimming night", "moray eel hunting", "moray eel"],
    "r4": ["moray eel head", "moray eel close up", "moray eel"],
    "r7": ["moray eel teeth", "moray eel mouth", "moray eel close up"],
    "r8": ["grouper moray", "grouper fish reef", "grouper"],
    "r85": ["moray eel bite", "moray eel mouth open", "moray eel"],
    "r9": ["moray eel face", "moray eel looking", "moray eel close up"],
}

XSTYLE = ("Scientific X-ray and 3D blueprint visualisation in the style of a high-end wildlife documentary: a deep "
          "navy-black background with a faint cyan technical grid, the anatomically realistic head of a real moray eel "
          "(Gymnothorax) rendered as translucent glowing cyan skin and wireframe, skull bones visible in pale "
          "white-blue. Realistic proportions, menacing and dramatic, NOT a cartoon, no cartoon face, no smile, "
          "no eyebrows. Vertical 9:16 composition with the head in the middle of the frame. No text, no letters, "
          "no numbers, no labels, no arrows, no watermark")
JAW2 = ("a SECOND, smaller set of jaws with sharp backward-curved teeth, glowing bright orange, sitting in the "
        "throat BEHIND the back of the skull, clearly separate from the main front jaws")
XPICS = {
    "x1": {"ep": "fal-ai/nano-banana-pro",
           "prompt": "Top-down view looking straight down on the head of a moray eel: the skull is very long and "
                     "NARROW, the head barely wider than the body behind it. " + XSTYLE},
    "x2": {"ep": "fal-ai/nano-banana-pro",
           "prompt": f"Exact side view (profile, facing right) of a moray eel's head and the front of its body, mouth "
                     f"closed. Inside, {JAW2}. " + XSTYLE},
    "x3": {"ep": "fal-ai/nano-banana/edit", "ref": "x2",
           "prompt": "Keep EXACTLY the same image: same eel, same side view, same position, same colours, same "
                     "background and style. Change only this: the main front jaws are now open and hold a small "
                     "silver fish (also shown as a semi-transparent X-ray) between the front teeth. The orange second "
                     "jaw is still resting behind the back of the skull."},
    "x4": {"ep": "fal-ai/nano-banana/edit", "ref": "x3",
           "prompt": "Keep EXACTLY the same image: same eel, same side view, same position, same colours, same "
                     "background and style. Change only this: the orange second jaw has moved forward INSIDE the head "
                     "to just behind the front teeth and its curved teeth hook the fish's tail, pulling the fish back "
                     "toward the throat. The orange jaw stays inside the head and does NOT stick out of the mouth."},
}
XMOVES = {
    "x2": "Static side view. Very slow camera push-in. The orange second jaw behind the skull pulses with light and "
          "twitches slightly. The eel does not move; its head keeps exactly the same shape and position",
    "x3": "Static side view. The small silver fish wriggles a little between the front teeth. The orange second jaw "
          "behind the skull glows brighter. The eel's head keeps exactly the same shape and position",
    "x4": "Static side view. The orange second jaw slowly pulls the silver fish backward toward the throat, a short "
          "distance, staying inside the head. The eel's head keeps exactly the same shape and position",
}
NEG = ("cartoon, cute, smile, eyebrows, face expression, text, letters, numbers, watermark, logo, extra heads, extra "
       "eyes, deformed, melting, morphing, body changing shape, jaw sticking out of the mouth, extra fish, blur")

# the film: per line, the shots shown (picture id, share of the line, camera move); X-ray shots dissolve
FILM = [
    [("r1", 1.0, "in_fast")],
    [("r2", 1.0, "out")],
    [("r3", 1.0, "in")],
    [("r35", 1.0, "pan")],
    [("r4", 0.45, "in"), ("x1", 0.55, "out")],
    [("x2", 1.0, "still")],
    [("x3", 0.45, "still"), ("x4", 0.55, "still")],
    [("r7", 1.0, "in")],
    [("r8", 1.0, "pan")],
    [("r85", 1.0, "in_fast")],
    [("r9", 1.0, "in_slow")],
]
MOVED = ("x2", "x3", "x4")
# side-view X-rays: the AI drew a small pectoral fin at the left edge, but morays have no pectoral fins,
# so these shots are cropped from ~20 % across (same 9:16 shape) to keep the fin out (the jaw starts at 21-25 %)
XCROP = {"x2": 0.185, "x3": 0.198, "x4": 0.2}


# ------------------------------------------------------------------ branch store (keeps every step's results)
def _git_auth():
    hdr = subprocess.run(["git", "-C", ROOT, "config", "--get", "http.https://github.com/.extraheader"],
                         capture_output=True, text=True).stdout.strip()
    url = subprocess.run(["git", "-C", ROOT, "remote", "get-url", "origin"], capture_output=True, text=True).stdout.strip()
    return hdr, url


def _pull():
    shutil.rmtree(OUT, ignore_errors=True)
    hdr, url = _git_auth()
    cmd = ["git"] + (["-c", f"http.https://github.com/.extraheader={hdr}"] if hdr else []) + \
          ["clone", "-q", "--depth", "1", "-b", BRANCH, url, OUT]
    if subprocess.run(cmd, capture_output=True).returncode != 0:
        os.makedirs(OUT, exist_ok=True)
        subprocess.run(["git", "-C", OUT, "init", "-q", "-b", BRANCH], check=True)
    st = _load()
    st.setdefault("spent_usd", 0.0)
    st.setdefault("log", [])
    return st


def _load():
    try:
        with open(os.path.join(OUT, "state.json")) as f:
            return json.load(f)
    except Exception:
        return {}


def _save(st, msg):
    with open(os.path.join(OUT, "state.json"), "w") as f:
        json.dump(st, f, indent=1)
    hdr, url = _git_auth()
    g = ["git", "-C", OUT]
    subprocess.run(g + ["config", "user.name", "video-factory-bot"], check=True)
    subprocess.run(g + ["config", "user.email", "factory-bot@users.noreply.github.com"], check=True)
    if hdr:
        subprocess.run(g + ["config", "http.https://github.com/.extraheader", hdr], check=True)
    subprocess.run(g + ["add", "-A"], check=True)
    subprocess.run(g + ["commit", "-q", "-m", msg], check=False)
    subprocess.run(g + ["push", "-q", url, f"{BRANCH}:{BRANCH}"], check=True, timeout=600)
    log(f"  saved to the '{BRANCH}' branch: {msg}")


def _pay(st, ep, what):
    """Refuses (before any call) when this would take the video past the spending cap."""
    price = PRICES[ep]
    if st["spent_usd"] + price > CAP + 1e-9:
        raise RuntimeError(f"STOPPED: {what} would cost ${price:.2f} and take the total past the ${CAP:.2f} cap "
                           f"(already spent ${st['spent_usd']:.2f}). Nothing was charged.")
    return price


def _charged(st, price, what):
    st["spent_usd"] = round(st["spent_usd"] + price, 4)
    st["log"].append(f"{time.strftime('%Y-%m-%d %H:%M')} {what} ${price:.2f}")
    log(f"  {what}: ${price:.2f} (total for this video ${st['spent_usd']:.2f} of ${CAP:.2f})")


# ------------------------------------------------------------------ step 1: real footage (free)
def _pexels(q):
    key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not key:
        return []
    qs = urllib.parse.urlencode({"query": q, "per_page": 15})
    try:
        vids = requests.get(f"https://api.pexels.com/videos/search?{qs}", headers={"Authorization": key},
                            timeout=30).json().get("videos", [])
    except Exception as e:
        log(f"  pexels search failed for '{q}': {str(e)[:100]}")
        return []
    out = []
    for v in vids:
        files = [f for f in v.get("video_files", []) if f.get("link") and (f.get("height") or 0) >= 720]
        if not files:
            continue
        portrait = [f for f in files if f["height"] > f["width"]]
        f = min(portrait or files, key=lambda f: abs(max(f["height"], f["width"]) - 1920))
        out.append({"id": f"px{v['id']}", "url": f["link"], "w": f["width"], "h": f["height"],
                    "dur": v.get("duration") or 0, "page": v.get("url", ""), "q": q})
    return out


def _pixabay(q):
    key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not key:
        return []
    qs = urllib.parse.urlencode({"key": key, "q": q[:90], "per_page": 20, "safesearch": "true"})
    try:
        hits = requests.get(f"https://pixabay.com/api/videos/?{qs}", timeout=30).json().get("hits", [])
    except Exception as e:
        log(f"  pixabay search failed for '{q}': {str(e)[:100]}")
        return []
    out = []
    for h in hits:
        vids = h.get("videos") or {}
        for size in ("large", "medium"):
            v = vids.get(size) or {}
            if v.get("url") and (v.get("height") or 0) >= 720 and (v.get("size") or 0) < 90 * (1 << 20):
                out.append({"id": f"pb{h['id']}", "url": v["url"], "w": v["width"], "h": v["height"],
                            "dur": h.get("duration") or 0, "page": h.get("pageURL", ""), "q": q})
                break
    return out


def _strip(src, dur, path):
    """6 frames across the clip, side by side, so Claude can judge it without downloading the whole file."""
    d = max(1.0, dur or _probe_dur(src) or 6)
    sel = "+".join(f"eq(n\\,{int(d * FPS * k / 7)})" for k in range(1, 7))
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", src, "-vf",
                    f"fps={FPS},select='{sel}',scale=-2:300,tile=6x1", "-frames:v", "1", "-q:v", "4", path],
                   check=False, timeout=300)


def find():
    st = _pull()
    seen, cands = set(), {}
    os.makedirs(os.path.join(OUT, "cands"), exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="eelf_")
    for shot, queries in REAL.items():
        found = []
        for q in queries:
            for c in _pexels(q) + _pixabay(q):
                if c["id"] in seen or c["dur"] < 3:
                    continue
                seen.add(c["id"])
                found.append(c)
            if len(found) >= 8:
                break
        found = found[:8]
        keep = []
        for k, c in enumerate(found):
            src = os.path.join(tmp, f"{shot}_{k}.mp4")
            try:
                _get(c["url"], src)
            except Exception as e:
                log(f"  {shot} candidate {k} download failed: {str(e)[:80]}")
                continue
            c["dur"] = round(_probe_dur(src) or c["dur"], 2)
            _strip(src, c["dur"], os.path.join(OUT, "cands", f"{shot}_{len(keep)}.jpg"))
            os.remove(src)
            keep.append(c)
        cands[shot] = keep
        log(f"  {shot}: {len(keep)} real clips found ({', '.join(c['id'] for c in keep)})")
    shutil.rmtree(tmp, ignore_errors=True)
    st["cands"] = cands
    _save(st, "real footage candidates (free)")


# ------------------------------------------------------------------ step 2 + 3: X-ray pictures and motion
def pics(only=None):
    st = _pull()
    st.setdefault("pics", {})
    os.makedirs(os.path.join(OUT, "xray"), exist_ok=True)
    for pid, p in XPICS.items():
        if only and pid not in only:
            continue
        if not only and st["pics"].get(pid):
            continue
        body = {"prompt": p["prompt"], "aspect_ratio": "9:16", "num_images": 1, "output_format": "png"}
        if p.get("ref"):
            ref = st["pics"].get(p["ref"])
            if not ref:
                raise RuntimeError(f"{pid} needs picture {p['ref']} first")
            body["image_urls"] = [ref]
        else:
            body["resolution"] = "1K"
        price = _pay(st, p["ep"], f"picture {pid}")
        res = _fal(p["ep"], body)
        _charged(st, price, f"picture {pid}")
        st["pics"][pid] = res["images"][0]["url"]
        _get(st["pics"][pid], os.path.join(OUT, "xray", f"{pid}.png"))
        _save(st, f"X-ray picture {pid}")  # saved after every paid step, so nothing paid is ever lost


def moves(only=None):
    st = _pull()
    st.setdefault("moves", {})
    ep = "fal-ai/kling-video/v3/pro/image-to-video"
    for pid in MOVED:
        if only and pid not in only:
            continue
        if not only and st["moves"].get(pid):
            continue
        img = st.get("pics", {}).get(pid)
        if not img:
            raise RuntimeError(f"picture {pid} is missing - run eel_pics first")
        price = _pay(st, ep, f"motion {pid}")
        res = _fal(ep, {"start_image_url": img, "prompt": XMOVES[pid] + ". Realistic documentary X-ray visualisation, "
                        "smooth subtle motion", "duration": "5", "generate_audio": False, "negative_prompt": NEG,
                        "cfg_scale": 0.7})
        _charged(st, price, f"motion {pid}")
        st["moves"][pid] = res["video"]["url"]
        _get(st["moves"][pid], os.path.join(OUT, "xray", f"{pid}.mp4"))
        _save(st, f"X-ray motion {pid}")


# ------------------------------------------------------------------ step 4: the film (free)
def _move_filter(kind, d):
    """Camera move on a 1080x1920 shot: slow zoom in / out / fast punch-in / sideways pan."""
    n = max(1, int(round(d * FPS)))
    z = {"in": f"1.0+0.12*on/{n}", "in_slow": f"1.0+0.07*on/{n}", "in_fast": f"1.0+0.22*min(on/{n}*2.5\\,1)",
         "out": f"1.14-0.14*on/{n}", "punch": f"1.0+0.45*pow(on/{n}\\,2)", "hold": "1.03", "pan": "1.12", "still": "1.0"}.get(kind, "1.0")
    x = f"(iw-iw/zoom)*on/{n}" if kind == "pan" else "(iw-iw/zoom)/2"
    # zoom on a 1.5x-sized frame: smooth enough (no visible jitter) and about 2x faster than 2x (Dec 15)
    return (f"scale={W * 3 // 2}:{H * 3 // 2}:flags=bicubic,zoompan=z='{z}':x='{x}':y='(ih-ih/zoom)/2':d=1:s={W}x{H}:fps={FPS},"
            f"setsar=1")


def _fit(src, start, d, kind, out, xray=False, fx=0.5, pre=0.0, slow_min=1.0):
    cdur = _probe_dur(src) or d
    avail = max(0.5, cdur - start)
    slow = min(1.6, max(1.0, slow_min, d / avail))  # real clip a bit short: slow it; slow_min = one AI clip spread over several lines (Dec 22)
    grade = "eq=contrast=1.12:saturation=0.92:brightness=-0.03,vignette=PI/4.5" if not xray else "eq=contrast=1.05"
    # fx = where the vertical crop sits across a wide clip (0 = left edge, 0.5 = middle, 1 = right edge)
    pc = f"crop=iw*{1 - pre:.3f}:ih*{1 - pre:.3f}:iw*{pre:.3f}:ih*{pre / 2:.3f}," if pre else ""
    vf = (f"setpts={slow:.4f}*(PTS-STARTPTS),{pc}scale={W}:{H}:force_original_aspect_ratio=increase,"
          f"crop={W}:{H}:(iw-{W})*{fx:.3f}:(ih-{H})/2,"
          f"fps={FPS},{grade},tpad=stop_mode=clone:stop_duration={d + 1:.2f},trim=duration={d:.3f},"
          f"setpts=PTS-STARTPTS,{_move_filter(kind, d)},format=yuv420p")
    args = ["-ss", f"{start:.2f}"] if start > 0 else []
    if src.endswith(".png"):
        args = ["-loop", "1", "-t", f"{d + 0.5:.2f}"]
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", *args, "-i", src, "-an", "-vf", vf, "-t", f"{d:.3f}",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-r", str(FPS), out], check=True, timeout=900)


def build(picks):
    from . import music, sfx, voice
    cfg = load_config()
    st = _pull()
    work = tempfile.mkdtemp(prefix="eelb_")
    # 1. sources for every shot
    src = {}
    for shot in REAL:
        if shot not in picks:
            raise RuntimeError(f"no clip picked for {shot}")
        pool, k, start, fx = picks[shot]
        c = st["cands"][pool][k]
        src[shot] = (_get(c["url"], os.path.join(work, f"{shot}.mp4")), start, fx)
    for pid in XPICS:
        mv = os.path.join(OUT, "xray", f"{pid}.mp4")
        src[pid] = (mv if (pid in MOVED and os.path.exists(mv)) else os.path.join(OUT, "xray", f"{pid}.png"), 0.0, 0.5)
        if not os.path.exists(src[pid][0]):
            raise RuntimeError(f"X-ray {pid} is missing")
    # 2. voice (Charon, the English channel voice) + where each line starts
    wav = None
    try:
        wav, vdur, words = voice.gemini_narrate(LINES, cfg, work, cfg.get("english_gemini_voice", "Charon"),
                                                lang="English", tempo=cfg.get("english_gemini_tempo", 1.0))
    except Exception as e:
        log(f"  Gemini voice failed ({str(e)[:120]}) - using the Microsoft voice")
    if wav is None:
        wav, vdur, words = voice.narrate(" ".join(LINES), cfg, work)
    counts = [len(l.split()) for l in LINES]
    if len(words) != sum(counts):
        allw = [w for l in LINES for w in l.split()]
        tot = sum(len(w) + 1 for w in allw)
        t, words = 0.05, []
        for w in allw:
            dd = (vdur - 0.1) * (len(w) + 1) / tot
            words.append({"word": w, "start": t, "end": t + dd})
            t += dd
    lead = 0.6
    room = 58.0 - lead - 1.8  # Instagram refuses Reels over ~60 s: keep the whole video at 58 s or less
    if vdur > room:
        f = vdur / room
        if f > 1.12:
            raise RuntimeError(f"voice is {vdur:.1f}s - too long for a 58 s video even when sped up")
        fast = os.path.join(work, "voice_fast.wav")
        subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", wav, "-af", f"atempo={f:.4f}", fast], check=True)
        wav, vdur = fast, vdur / f
        words = [{**w, "start": w["start"] / f, "end": w["end"] / f} for w in words]
        log(f"  voice sped up x{f:.3f} to fit 58 s")
    total = lead + vdur + 1.8
    lstart, k = [], 0
    for c in counts:
        lstart.append(0.0 if not k else lead + words[k]["start"] - 0.05)
        k += c
    lend = lstart[1:] + [total]
    # 3. shots with their camera moves; X-ray <-> real changes dissolve, the rest are hard cuts
    shots = []
    for (a, b), row in zip(zip(lstart, lend), FILM):
        t = a
        for i, (pid, share, kind) in enumerate(row):
            d = (b - a) * share if i < len(row) - 1 else b - t
            shots.append((pid, t, d, kind))
            t += d
    XF = 0.45
    parts, trans = [], []
    for i, (pid, a, d, kind) in enumerate(shots):
        nxt = shots[i + 1][0] if i + 1 < len(shots) else None
        dis = nxt is not None and (pid[0] != nxt[0] or (pid[0] == "x" and nxt[0] == "x"))
        tr = (XF if dis else 0.04) if nxt is not None else 0.0
        trans.append(tr)
        p = os.path.join(work, f"s{i}.mp4")
        _fit(src[pid][0], src[pid][1], d + tr, kind, p, xray=pid[0] == "x", fx=src[pid][2], pre=XCROP.get(pid, 0.0))
        parts.append(p)
    # join: xfade where a dissolve is wanted, a plain cut otherwise
    inputs, fc, cur, off = [], [], "[0:v]", 0.0
    for i, p in enumerate(parts):
        inputs += ["-i", p]
    for i in range(1, len(parts)):
        off += shots[i - 1][2]
        fc.append(f"{cur}[{i}:v]xfade=transition=fade:duration={trans[i - 1]}:offset={off:.3f}[j{i}]")
        cur = f"[j{i}]"
    film = os.path.join(work, "film.mp4")
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(fc), "-map", cur,
                    "-t", f"{total:.3f}", "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p",
                    film], check=True, timeout=1800)
    # 4. label chips + word-by-word captions (never two at once)
    over = []
    for i, lab in enumerate(LABELS):
        if lab:
            p = os.path.join(work, f"chip{i}.png")
            _chip(lab[0], lab[1], p)
            over.append((p, lstart[i] + 0.35, lstart[i] + min(lend[i] - lstart[i], 3.6) - 0.1))
    nxt = [words[i + 1]["start"] if i + 1 < len(words) else 1e9 for i in range(len(words))]
    k = 0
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
    # 5. sound: Deep Boom, whoosh on cuts, impact on the jaw reveal, riser into the strike, Soft Shimmer end
    ev = [(0.0, "brand", 0.8)] + [(a - 0.12, "whoosh", 0.4) for _, a, _, _ in shots[1:]]
    ev += [(lstart[5] + 0.1, "impact", 0.7), (lstart[6] - 0.9, "riser", 0.5), (total - 1.5, "soft_shimmer", 0.7)]
    fx = sfx.build_track(ev, total, os.path.join(work, "sfx.wav"))
    mus = music.pick_music(total, 13, work)
    # overlays go on in small batches (one ffmpeg with ~170 pictures runs out of memory)
    cur_film = film
    for bi in range(0, len(over), 24):
        batch = over[bi:bi + 24]
        args = ["-i", cur_film]
        for p, a, b in batch:
            args += ["-loop", "1", "-framerate", str(FPS), "-t", f"{max(0.2, b - a):.2f}", "-i", p]
        fc, cur = [], "[0:v]"
        for n, (p, a, b) in enumerate(batch, 1):
            fade = (["fade=t=in:st=0:d=0.25:alpha=1", f"fade=t=out:st={max(0.0, b - a - 0.25):.2f}:d=0.25:alpha=1"]
                    if "chip" in p else [])
            fc.append(f"[{n}:v]" + ",".join(["format=rgba", *fade, f"setpts=PTS-STARTPTS+{a:.3f}/TB"]) + f"[o{n}]")
            fc.append(f"{cur}[o{n}]overlay=0:0:eof_action=pass[v{n}]")
            cur = f"[v{n}]"
        nxt_film = os.path.join(work, f"ov{bi}.mp4")
        subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", *args, "-filter_complex", ";".join(fc),
                        "-map", cur, "-t", f"{total:.3f}", "-c:v", "libx264", "-preset", "medium", "-crf", "14",
                        "-pix_fmt", "yuv420p", "-r", str(FPS), nxt_film], check=True, timeout=1800)
        cur_film = nxt_film
    fc = [f"[1:a]adelay={int(lead * 1000)}|{int(lead * 1000)},loudnorm=I=-14:TP=-1.5,asplit=2[vo][key]",
          f"[2:a]volume=0.10,afade=t=out:st={total - 2:.2f}:d=2[mu]",
          "[mu][key]sidechaincompress=threshold=0.02:ratio=8:attack=15:release=400[mud]",
          "[vo][mud][3:a]amix=inputs=3:duration=longest:normalize=0,alimiter=limit=0.95[a]"]
    out = os.path.join(OUT, "eel.mp4")
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", cur_film, "-i", wav, "-i", mus, "-i", fx,
                    "-filter_complex", ";".join(fc), "-map", "0:v", "-map", "[a]", "-t", f"{total:.2f}",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p", "-r", str(FPS),
                    "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out], check=True, timeout=1800)
    shutil.rmtree(work, ignore_errors=True)
    st["built"] = {"made": time.strftime("%Y-%m-%d %H:%M:%S"), "duration_s": round(total, 1), "picks": picks,
                   "shots": [[p, round(a, 2), round(d, 2), kd] for p, a, d, kd in shots]}
    _save(st, f"film cut ({total:.1f}s, free)")
    log(f"Moray eel video ready: {total:.1f}s (not posted)")


def _parse_picks(arg):
    """'1=r8.2@1.5^0.3,2=0' -> shot r1 uses candidate 2 of shot r8's list from 1.5 s, crop at 30 % across;
    shot r2 uses its own candidate 0 (start 0 s, crop in the middle)."""
    out = {}
    for part in filter(None, arg.split(",")):
        shot, val = part.split("=")
        shot = f"r{shot.strip().lstrip('r')}"
        val, _, fx = val.partition("^")
        val, _, start = val.partition("@")
        pool, _, k = val.rpartition(".")
        out[shot] = (pool or shot, int(k), float(start or 0), float(fx or 0.5))
    return out


def run(task):
    nums = [f"x{n}" for n in task.split(":")[0].split("_")[2:] if n.isdigit()]
    if task == "eel_find":
        find()
    elif task.startswith("eel_pics"):
        pics(nums or None)
    elif task.startswith("eel_moves"):
        moves(nums or None)
    elif task.startswith("eel_build"):
        build(_parse_picks(task.partition(":")[2]))
    else:
        raise SystemExit(f"unknown task {task}")
