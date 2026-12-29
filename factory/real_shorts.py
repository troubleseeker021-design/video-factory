"""Realistic wildlife Shorts - the test month (owner's yes, Dec 15). Same look as the Moray eel reel that got
10x the usual Instagram plays: real footage (Pexels + Pixabay, free) + at most 2 AI X-ray shots of what no camera
can film, Charon voice, our captions / label chips / Deep Boom / whooshes / Soft Shimmer.

  Sun / Tue / Thu 13:15  real_make   writes + fact-checks the script, picks the clips, makes the X-ray shots,
                                     cuts the video and puts it on the 'real-shorts' branch for checking (NOT posted)
  (Claude checks every frame + every fact, then)  real_ok:<slug>  or  real_no:<slug>
  Mon / Wed / Fri 16:30  posts the oldest APPROVED video on YouTube + Instagram (never an unchecked one)

Money: every fal.ai call is checked against a hard cap per video (config real_cap_usd, default $2.00)."""
import base64
import datetime as dt
import json
import os
import random
import re
import shutil
import subprocess
import tempfile
import time
import urllib.parse

import requests

from . import eel_real as E
from .anim_sample import _caption, _chip, _fal, _get, _probe_dur
from .common import DATA, ffmpeg_exe, load_config, log, read_json, write_json

BRANCH = "real-shorts"
OUT = os.path.join(DATA, "real_shorts")
TOPICS = os.path.join(DATA, "real_topics.json")
W, H, FPS = 1080, 1920, 30
PRICES = {"fal-ai/nano-banana-pro": 0.15, "fal-ai/nano-banana": 0.0398,
          "fal-ai/kling-video/v3/pro/image-to-video": 0.112 * 5}
COLORS = [(235, 64, 52), (255, 196, 0), (64, 156, 255), (60, 200, 90), (255, 140, 0)]

PLAN_PROMPT = """You write a 45-55 second vertical wildlife Short for the YouTube channel "Hidden Facts HQ" about:
TOPIC: {topic}
Use ONLY facts stated in these Wikipedia articles (they are the fact-check source - anything else is cut):
{src}

Style: realistic nature documentary that is gripping AND fun, like a funny friend telling an amazing story - adults
watch it, but a 12-year-old must understand every word. SIMPLE everyday words only: NO medical or science words
(no "vertebrae", "arteries", "carotid", "vascular", "anastomosis", "cervical"...) - say "neck bones", "blood pipes",
"the pipes that feed the brain" instead. Never invent numbers. Never use "largest / only / most of any animal"
unless the source says exactly that. Short punchy sentences. What works best on Shorts/Reels (Dec 2026 research) - follow it exactly:
- Line 1 starts MID-ACTION with the single most shocking fact, 5-12 words. No "Did you know", no greeting, no intro.
- Line 2 opens a question in the viewer's head that is answered only near the end (an open loop) - never answer it early.
- ONE story arc (problem -> hidden secret -> reveal -> consequence), NOT a list of separate facts.
- The big reveal (the hidden body part / behaviour) comes in the second half, close to the end.
- PERFECT WORD LOOP: the LAST line is the unfinished first half of a sentence whose second half is line 1, so on replay
  the narration runs on as ONE grammatical sentence (owner, Dec 16). Test it: read the last line and then line 1 as
  one sentence - it must make sense. The last line ends with a comma, never a full stop, "..." or a question.
  E.g. last line "And that is exactly why, when two big rivals meet," -> replay -> line 1 "A giant male giraffe slams
  his massive neck into a rival." / last "That is why, every single day," -> "This bird slams its head into wood...".
  Never a new thought that starts over.
- The question for the comments and a "send this to someone who..." line go in the caption, not in the narration.
- EASY ENGLISH: every sentence is something you would say out loud to a friend - short everyday words, "you" and
  "your", no textbook phrases ("browse", "terrestrial", "evolutionary", "lineage" -> "eat", "on land", "over time",
  "family").
- FUN SLANG: say it like a cool friend - "the ladies" instead of "females", "the big guys" / "the boys" instead of
  "males", "bestie", "no cap", "built different", "absolute unit" (at most 3 slang words per video, always clear).
- FUN in every video: at least 3 witty, playful everyday comparisons (e.g. "a built-in seatbelt for its brain",
  "like a garden hose that never kinks") and talk TO the viewer ("try it - your neck stops at about a quarter turn"),
  never silly or babyish.

Return JSON:
{{"title": "max 70 characters, curiosity title, no hashtags",
  "hook_text": "3-6 word on-screen text for the first 2 seconds (most people start with the sound OFF), UPPERCASE,
                ending with ONE fitting emoji (the emoji is used ONLY on the thumbnail), e.g. \"20 HEADBUTTS A SECOND 🤯\"",
  "lines": ["10 or 11 narration lines, 135-150 words in total, each line 6-20 words"],
  "labels": ["one 1-4 word UPPERCASE label per line (a number, a fact, a body part), or \\"\\" for none"],
  "shots": [one per line: {{"type": "real", "search": ["3 stock-footage searches, most specific first, each must
              contain the animal's common name AND the exact action the line describes, e.g. for 'males fight
              with their necks' -> \\"giraffes fighting necks\\", \\"giraffe necking\\", \\"giraffes fighting\\""]}}
            or, for AT MOST 2 lines that show anatomy INSIDE the body no camera can film:
            {{"type": "xray", "subject": "what the X-ray shows, naming the animal, e.g. side view of a woodpecker's
              skull with its long tongue wrapping around the back of the skull", "motion": "one gentle movement of that inner part"}}
            or, for a line about a NAMED thing no camera can film today - an extinct ancestor or fossil (e.g.
            Samotherium), a scientist, a famous discovery or place:
            {{"type": "wiki", "title": "the exact English Wikipedia article title, e.g. Samotherium"}}],
  "sounds": ["one per line: a REAL animal or nature sound that fits the line, 2-4 search words (e.g. \"woodpecker
              drumming\", \"wings flapping\", \"crocodile hiss\"), or \"\" for none - at most 7 lines with a sound (a real sound of what we SEE: fighting thuds, chewing, calls,
              hooves, wings, splashes). Describe what it SOUNDS like in nature (\"giraffe necks thudding\", \"animal
              chewing leaves\", \"hooves on dry ground\"), never a studio word like \"impact\" or \"SFX\""],
  "ambience": "2-4 words for the quiet nature background under the whole video, e.g. \"forest birds ambience\",
               \"underwater ambience\", \"savanna ambience\"",
  "wiki": ["the exact Wikipedia article titles you used"],
  "caption": "the key fact in 1 sentence IN YOUR OWN WORDS (never copy a sentence from the articles), a question for the comments, 'Send this to someone who ...', then 6 hashtags"}}
Every line needs a picture that PROVES what the voice says at that moment (the fight when it talks about fighting,
eating from tall trees when it talks about eating, a sharp head turn when it talks about sharp turns, mating /
courtship when it talks about mating or the ladies, the ancestor's fossil when it names the ancestor). The searches for
such a line name that exact action (e.g. "giraffes mating", "giraffe courtship", "owl turning head fast"). If a line talks about PEOPLE or ANOTHER animal (a comparison), show THAT, not the
main animal: {{"type": "wiki", "title": "Cervical vertebrae"}} for the human neck, or {{"type": "real", "animal":
"the other animal or person", "search": [...]}}. An X-ray shows ONLY the main animal's own body.
Rules: lines, labels and shots have the SAME length. The first and last shots are "real". Never invent numbers."""

VISION_PROMPT = """These are stills from {n} stock videos, labelled #0..#{last} (some videos have 2-3 stills).
The narration line over this shot is: "{line}"
The shot must clearly show a REAL {animal} (not a drawing, not a toy, not another animal, no people, no text).
If the line describes something the animal DOES (fighting, eating from tall trees, hunting, running, drinking...),
the picked video MUST show exactly that action - the owner wants the picture to prove what the voice says.
If the line is general, any clear, beautiful shot of the {animal} is fine.
Pick the ONE best video for this line, or -1 if none clearly shows a real {animal} (doing that action, when there is one).
The video will be cropped to a tall vertical frame: say where the animal is across the picture (0 = left edge,
0.5 = middle, 1 = right edge). Return JSON: {{"pick": number, "x": number, "why": "few words"}}"""


# ------------------------------------------------------------------ helpers
def _cfg_key(cfg):
    return (cfg.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY", "")).strip()


def _vision(cfg, prompt, images):
    """Gemini looking at pictures (free tier). images = list of (label, jpeg bytes)."""
    from .writer import _models
    key = _cfg_key(cfg)
    parts = [{"text": prompt}]
    for label, data in images:
        parts += [{"text": label}, {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(data).decode()}}]
    body = {"contents": [{"parts": parts}], "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"}}
    for attempt in range(2):  # Dec 15: the free tier is often busy - wait and try once more
        for model in _models(key)[:3]:
            try:
                r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                                  headers={"x-goog-api-key": key}, json=body, timeout=90)
                j = r.json()
                if "candidates" not in j:
                    log(f"  Gemini vision ({model}): {r.status_code} {str(j.get('error', j.get('promptFeedback', '')))[:140]}")
                    continue
                txt = j["candidates"][0]["content"]["parts"][0]["text"].strip()
                return json.loads(txt.removeprefix("```json").removesuffix("```").strip())
            except Exception as e:
                log(f"  Gemini vision ({model}) failed: {type(e).__name__} {str(e)[:100]}")
        time.sleep(25)
    return None


def _git(args, **kw):
    return subprocess.run(["git", *args], capture_output=True, text=True, **kw)


def _pull():
    shutil.rmtree(OUT, ignore_errors=True)
    hdr, url = E._git_auth()
    auth = ["-c", f"http.https://github.com/.extraheader={hdr}"] if hdr else []
    if _git([*auth, "clone", "-q", "--depth", "1", "-b", BRANCH, url, OUT]).returncode != 0:
        os.makedirs(OUT, exist_ok=True)
        _git(["-C", OUT, "init", "-q", "-b", BRANCH], check=True)
    return read_json(os.path.join(OUT, "index.json"), {"videos": {}})


def _push(idx, msg):
    write_json(os.path.join(OUT, "index.json"), idx)
    hdr, url = E._git_auth()
    g = ["-C", OUT]
    _git([*g, "config", "user.name", "video-factory-bot"], check=True)
    _git([*g, "config", "user.email", "factory-bot@users.noreply.github.com"], check=True)
    if hdr:
        _git([*g, "config", "http.https://github.com/.extraheader", hdr], check=True)
    _git([*g, "add", "-A"], check=True)
    _git([*g, "commit", "-q", "-m", msg])
    r = _git([*g, "push", "-q", url, f"{BRANCH}:{BRANCH}"], timeout=600)
    if r.returncode != 0:
        raise RuntimeError(f"could not save to the '{BRANCH}' branch: {r.stderr[-300:]}")
    log(f"  saved to the '{BRANCH}' branch: {msg}")


class Wallet:
    """Hard cap per video: refuses BEFORE a paid call that would go over (nothing is charged then)."""

    def __init__(self, cap, rec):
        self.cap, self.rec = cap, rec
        rec.setdefault("spent_usd", 0.0)

    def can(self, ep):
        return self.rec["spent_usd"] + PRICES[ep] <= self.cap + 1e-9

    def pay(self, ep, what):
        if not self.can(ep):
            raise RuntimeError(f"cap: {what} would pass the ${self.cap:.2f} limit for this video - skipped, nothing charged")
        return PRICES[ep]

    def charged(self, ep, what):
        self.rec["spent_usd"] = round(self.rec["spent_usd"] + PRICES[ep], 4)
        log(f"  {what}: ${PRICES[ep]:.2f} (this video ${self.rec['spent_usd']:.2f} of ${self.cap:.2f})")


# ------------------------------------------------------------------ 1. topic + script (fact-checked)
def _next_topic(idx):
    topics = read_json(TOPICS, [])
    done = {v.get("topic") for v in idx["videos"].values() if v.get("status") not in ("failed", "making", "redo")}
    for t in topics:
        if t["topic"] not in done:
            return t
    return None


def _script(cfg, t):
    from .writer import _fact_check, _wiki_text, gemini_json
    from .banned import banned
    if banned({"topic": t.get("topic"), "wiki": t.get("wiki")}):  # owner rule (26 Dec), before any Gemini call
        raise RuntimeError(f"topic {t.get('topic')!r} has a banned animal - skipped")
    src = _wiki_text(t["wiki"], limit=9000)
    if len(src) < 800:
        raise RuntimeError(f"no Wikipedia text for {t['wiki']}")
    for attempt in range(3):
        p = gemini_json(cfg, PLAN_PROMPT.format(topic=t["topic"], src=src[:26000]), temperature=0.8, paid_backup=True)
        if not isinstance(p, dict):
            log(f"  script attempt {attempt + 1}: no answer from Gemini - asking again")
            continue
        if banned(p):  # owner rule (26 Dec): no retry with the same topic - it would cost more and fail again
            raise RuntimeError("the script used a banned animal (pig / guinea pig family) - topic skipped")
        try:
            lines, labels, shots = p["lines"], p["labels"], p["shots"]
            assert 9 <= len(lines) <= 12 and len(labels) == len(lines) == len(shots)
            assert shots[0]["type"] == "real" and shots[-1]["type"] == "real"
            assert sum(s.get("type") == "xray" for s in shots) <= 2
            words = sum(len(l.split()) for l in lines)
            assert 110 <= words <= 165, f"{words} words"
        except Exception as e:
            log(f"  script attempt {attempt + 1} not usable ({type(e).__name__} {str(e)[:80]}) - asking again")
            continue
        # the factory's independent fact-check (corrects or cuts any line Wikipedia does not support)
        s = {"hook": lines[0], "body": lines[1:-1], "cta": lines[-1], "title": p["title"],
             "wiki": list(dict.fromkeys([*t["wiki"], *(p.get("wiki") or [])]))[:3], "labels": labels, "visuals": shots}
        emj = p.get("emojis")
        if isinstance(emj, list) and len(emj) == len(lines):
            s["emojis"] = [str(x or "").strip()[:8] for x in emj]  # trimmed with its line by the fact-check
        snd = p.get("sounds")
        if isinstance(snd, list) and len(snd) == len(lines):
            s["art"] = [str(x or "") for x in snd]  # 'art' = a per-line list the fact-check trims together with its line
        hook_raw = str(p.get("hook_text") or "")
        cap = str(p.get("caption") or "")
        fact1 = re.split(r"(?<=[.!?])\s", cap.strip(), maxsplit=1)[0] if cap.strip() else ""
        s["extra"] = [re.sub(EMOJI_RE, "", hook_raw).strip(), fact1]  # Dec 15: "10 FOOT NECKS" slipped through unchecked
        if not _fact_check(cfg, s, paid_backup=True, src_limit=20000) or not s.get("fact_checked"):
            log("  fact-check rejected this script (or could not run) - asking again")
            continue
        emo = re.findall(EMOJI_RE, hook_raw)
        hook_text = (s["extra"][0] + (" " + emo[0] if emo else "")).strip()
        if fact1 and s["extra"][1] != fact1:
            cap = cap.replace(fact1, s["extra"][1], 1)
        from .caption_guard import own_words
        cap = own_words(cfg, cap, src, s["title"])   # owner, 26 Dec: our own caption, never copied from Wikipedia
        lines = [s["hook"], *s["body"], s["cta"]]
        _named_to_wiki(lines, s["visuals"], t.get("animal", ""))
        if s["visuals"][0]["type"] != "real" or s["visuals"][-1]["type"] != "real":
            continue
        return {"title": s["title"], "hook_text": hook_text.upper()[:48],
                "lines": lines, "labels": s["labels"], "shots": s["visuals"],
                "caption": cap, "wiki": s["wiki"], "fact_checked": bool(s.get("fact_checked")),
                "sounds": s.get("art") or [""] * len(lines), "emojis": s.get("emojis") or [""] * len(lines), "ambience": str(p.get("ambience") or "")[:40]}
    raise RuntimeError("could not get a fact-checked script in 3 tries")


GENUS_RE = r"\b([A-Z][a-z]{3,}(?:therium|ceras|cyon|don|saurus|ops|ia|us|um|ix|yx|is))\b"
NOT_NAMES = {"Africa", "Asia", "India", "Australia", "America", "Antarctica", "Arabia", "Russia", "Indonesia", "Malaysia",
             "Tanzania", "Kenya", "Namibia", "Zambia", "Ethiopia", "Somalia", "Nigeria", "Liberia", "Siberia", "Patagonia",
             "California", "Tasmania", "Bolivia", "Colombia", "Scandinavia", "Mongolia", "Georgia", "Croatia", "Austria",
             "Octopus", "Virus", "Genus", "Bonus", "Focus", "Status", "Plus", "Thus", "Previous", "Famous", "Serious",
             "Hippopotamus", "Platypus", "Nautilus", "Walrus", "Cactus", "Eucalyptus", "Acacia", "Fungus", "Hibiscus",
             "Asparagus", "Narcissus", "Uranus", "Venus", "Mercury", "Jupiter", "Sirius", "Ursus", "Magnolia", "Begonia",
             "Gardenia", "Dahlia", "Fuchsia", "Wisteria", "Bacteria", "Algae", "Sometimes", "Previously", "Tremendous"}
PLACE_WORDS = {"in", "into", "to", "from", "across", "through", "at", "of", "near", "around", "over"}


def _named_to_wiki(lines, shots, animal=""):
    """Dec 15: the script named the ancestor Bohlinia but showed a modern giraffe - every named extinct animal
    (a genus name like Samotherium, Bohlinia, Climacoceras) gets its real Wikipedia picture instead."""
    have = {str(s.get("title", "")).lower() for s in shots if s.get("type") == "wiki"}
    for i, (ln, sh) in enumerate(zip(lines, shots)):
        if i in (0, len(lines) - 1) or sh.get("type") != "real":
            continue
        for mt in re.finditer(GENUS_RE, ln):
            m = mt.group(1)
            before = ln[:mt.start()].split()
            if before and before[-1].lower().strip(",") in PLACE_WORDS:  # "into Africa", "in Tanzania" are places
                continue
            if animal and (m.lower() in animal.lower() or animal.lower().split()[-1] in m.lower()):
                continue
            if m not in NOT_NAMES and m.lower() not in have:
                shots[i] = {"type": "wiki", "title": m, "search": sh.get("search", [])}
                have.add(m.lower())
                log(f"  shot {i}: names '{m}' - will show its Wikipedia picture")
                break


# ------------------------------------------------------------------ 2. real footage (free) picked by Gemini vision
def _thumbs(c):
    out = []
    for u in c["thumbs"][:1]:  # one small still per clip keeps the request light (Dec 15: 30 big stills failed)
        try:
            r = requests.get(u, timeout=30)
            if r.ok and len(r.content) > 2000:
                from PIL import Image
                import io
                im = Image.open(io.BytesIO(r.content)).convert("RGB")
                im.thumbnail((384, 384))
                b = io.BytesIO()
                im.save(b, "JPEG", quality=80)
                out.append(b.getvalue())
        except Exception:
            pass
    return out


MIN_SHARP = 1080  # owner, Dec 22: good quality clips only - never 720p footage blown up to fill the screen


def _sharp(w, h):
    """Real pixels in the height of the 9:16 window we cut from a clip: 1920 = full sharpness on a 1080x1920 Short.
    A 1280x720 landscape clip gives only 720 (blown up 2.7x = blurry); a 4K one gives 2160."""
    return min(int(h or 0), int((w or 0) * 16 / 9))


def _best_file(files):
    """The sharpest version of a clip (enough for a full-sharp crop, then the smallest such file)."""
    ok = [f for f in files if _sharp(f.get("width"), f.get("height")) >= MIN_SHARP]
    if not ok:
        return None
    return min(ok, key=lambda f: (-min(_sharp(f.get("width"), f.get("height")), 1920),
                                  _sharp(f.get("width"), f.get("height"))))


def _search(q):
    out = []
    key = os.environ.get("PEXELS_API_KEY", "").strip()
    if key:
        try:
            vids = requests.get("https://api.pexels.com/videos/search?" + urllib.parse.urlencode({"query": q, "per_page": 10}),
                                headers={"Authorization": key}, timeout=30).json().get("videos", [])
        except Exception:
            vids = []
        for v in vids:
            f = _best_file([f for f in v.get("video_files", []) if f.get("link")])
            if f and (v.get("duration") or 0) >= 4:
                pics = [p["picture"] for p in (v.get("video_pictures") or [])][::4][:3] or [v.get("image")]
                out.append({"id": f"px{v['id']}", "url": f["link"], "dur": v.get("duration"), "thumbs": pics, "q": q,
                            "sharp": _sharp(f.get("width"), f.get("height")),
                            "text": str(v.get("url", "")).replace("-", " ").lower()})
    key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if key:
        try:
            hits = requests.get("https://pixabay.com/api/videos/?" + urllib.parse.urlencode(
                {"key": key, "q": q[:90], "per_page": 15, "safesearch": "true"}), timeout=30).json().get("hits", [])
        except Exception:
            hits = []
        for h in hits:
            vs = h.get("videos") or {}
            # Dec 22 (owner): the sharpest size first - "large" is often 4K/2.5K; 1080p landscape is cut to a
            # 607x1080 strip, so it only counts when nothing sharper exists; 720p is never used
            v = _best_file([x for x in (vs.get("large"), vs.get("medium")) if x and x.get("url")
                            and (x.get("size") or 0) < 200 * (1 << 20)])
            if v and (h.get("duration") or 0) >= 4:
                out.append({"id": f"pb{h['id']}", "url": v["url"], "dur": h.get("duration"), "q": q,
                            "text": str(h.get("tags", "")).lower(), "sharp": _sharp(v.get("width"), v.get("height")),
                            "thumbs": [x for x in [v.get("thumbnail"), (vs.get("medium") or {}).get("thumbnail")] if x]})
    return out


def _fal_vision(prompt, urls, wallet=None):
    """Picks the clip by LOOKING at it (Dec 15: Gemini's free tier ran out of quota, so this goes through fal.ai -
    Gemini Flash via OpenRouter, about $0.001 a shot). Returns the parsed JSON answer or None."""
    # Dec 15: 2.5 Flash is retired on fal.ai, and 3.8 Flash insists on "reasoning" - 3.8 with reasoning, one retry
    for model, reason in (("google/gemini-3.8-flash", True), ("google/gemini-3.8-flash", True)):
        try:
            res = _fal("openrouter/router/vision", {"prompt": prompt + "\nAnswer with the JSON only.", "model": model,
                                                    "image_urls": urls, "temperature": 0.1, "max_tokens": 1200,
                                                    "reasoning": reason}, timeout=300)
            cost = float((res.get("usage") or {}).get("cost") or 0.0)
            if wallet is not None:
                wallet.rec["spent_usd"] = round(wallet.rec.get("spent_usd", 0.0) + cost, 4)
            txt = str(res.get("output", ""))
            j = txt.rfind("}")
            i = txt.rfind("{", 0, j)
            if 0 <= i < j:
                return json.loads(txt[i:j + 1])
            log(f"  fal vision ({model}) gave no JSON: {txt[:120]}")
        except Exception as e:
            log(f"  fal vision ({model}) failed: {str(e)[:160]}")
    return None


def _pick_real(cfg, animal, line, queries, used, wallet=None, free_first=False, gemini_ok=True):
    cands, seen = [], set()
    for q in queries:
        for c in _search(q):
            if c["id"] not in used and c["id"] not in seen:
                seen.add(c["id"])
                cands.append(c)
        if len(cands) >= 14:
            break
    # only clips whose stock title / tags actually name the animal (Dec 15: a ruler, horse fur and empty trees got in)
    word = animal.lower().split()[-1]
    tagged = [c for c in cands if word in c.get("text", "") or word.rstrip("s") in c.get("text", "")]
    cands = sorted(tagged or cands, key=lambda c: -c.get("sharp", 0))[:8]  # sharpest clips are shown first (Dec 22)
    if not cands:
        return None
    cands = [c for c in cands if c.get("thumbs")]
    urls = [c["thumbs"][0] for c in cands]
    if not cands:
        return None
    VP = VISION_PROMPT  # a comparison line about people may show people
    if animal.lower() in ("person", "people", "human", "man", "woman", "humans"):
        VP = VISION_PROMPT.replace(", no people", "").replace("not another animal", "not an animal")
    ans = None
    if free_first:  # regular Shorts (Dec 16): the free Gemini vision first, fal.ai (~$0.001) only if it is busy
        imgs = [(f"#{i}", b) for i, c in enumerate(cands) for b in _thumbs(c)]
        ans = _vision(cfg, VP.format(n=len(cands), last=len(cands) - 1, line=line, animal=animal), imgs) if imgs else None
    if ans is None:
        ans = _fal_vision(VP.format(n=len(cands), last=len(cands) - 1, line=line, animal=animal) +
                          "\nThe images are given in order: the first is #0, the second #1, and so on.", urls, wallet)
    if ans is None and not free_first and gemini_ok:
        imgs = [(f"#{i}", b) for i, c in enumerate(cands) for b in _thumbs(c)]
        ans = _vision(cfg, VP.format(n=len(cands), last=len(cands) - 1, line=line, animal=animal), imgs) \
            if imgs else None
    if ans is None:  # nothing could look: only a clip whose tags name the animal, never a random one
        if not tagged:
            return None
        c = tagged[0]
        c["fx"], c["why"] = 0.5, "tags name the animal (vision unavailable)"
        return c
    try:
        k = int(ans["pick"])
        if 0 <= k < len(cands):
            c = cands[k]
            c["fx"] = min(1.0, max(0.0, float(ans.get("x", 0.5))))
            c["why"] = str(ans.get("why", ""))[:80]
            return c
    except Exception:
        pass
    return None


# ------------------------------------------------------------------ 3. AI X-ray shots (paid, capped)
XSTYLE = ("Scientific X-ray and 3D blueprint visualisation in the style of a high-end wildlife documentary: a deep "
          "navy-black background with a faint cyan technical grid, the anatomically correct animal rendered as "
          "translucent glowing cyan skin and wireframe, bones visible in pale white-blue, the key inner part glowing "
          "bright orange. Realistic proportions, dramatic, NOT a cartoon, no cartoon face. Vertical 9:16 composition "
          "with the subject in the middle of the frame. No text, no letters, no numbers, no labels, no arrows, no watermark")
XNEG = ("cartoon, cute, smile, text, letters, numbers, watermark, logo, extra heads, extra eyes, deformed, melting, "
        "morphing, body changing shape, extra animals, blur")


def _xray(wallet, subject, motion, folder, i, animal=""):
    ep = "fal-ai/nano-banana-pro"
    body = (f" Show ONLY the {animal}'s own body with its true shape and skeleton (a bird has a beak, wings, a bird "
            f"skeleton and a feathered body outline) - NO human body parts, no human shoulders, collarbones, ribcage "
            f"or torso.") if animal else ""
    img = None
    for attempt in range(2):  # Dec 15: an owl X-ray came out with human shoulders and ribcage - checked now
        wallet.pay(ep, f"X-ray picture {i}")
        res = _fal(ep, {"prompt": f"{subject}.{body} {XSTYLE}",
                        "aspect_ratio": "9:16", "num_images": 1, "output_format": "png", "resolution": "1K"})
        wallet.charged(ep, f"X-ray picture {i}")
        img = res["images"][0]["url"]
        if not animal:
            break
        ans = _fal_vision(f"Is this an X-ray picture of a {animal}'s body ONLY, with no human body parts (no human "
                          f"shoulders, collarbones, ribcage, human skull or torso)? Return JSON: "
                          f"{{\"ok\": true or false, \"why\": \"few words\"}}", [img], wallet)
        if not ans or ans.get("ok") is not False:
            break
        log(f"  X-ray {i} rejected by the check ({str(ans.get('why'))[:60]}) - drawing it again")
        if attempt == 1 or not wallet.can(ep):
            raise RuntimeError("X-ray picture still wrong after 2 tries")
    png = _get(img, os.path.join(folder, f"x{i}.png"))
    ep = "fal-ai/kling-video/v3/pro/image-to-video"
    if not wallet.can(ep):
        log(f"  X-ray {i}: no money left for motion under the cap - using the still with a slow zoom")
        return png
    wallet.pay(ep, f"X-ray motion {i}")
    res = _fal(ep, {"start_image_url": img, "prompt": f"Static camera. {motion}. Everything else keeps exactly the same "
                    "shape and position. Realistic documentary X-ray visualisation, smooth subtle motion",
                    "duration": "5", "generate_audio": False, "negative_prompt": XNEG, "cfg_scale": 0.7})
    wallet.charged(ep, f"X-ray motion {i}")
    return _get(res["video"]["url"], os.path.join(folder, f"x{i}.mp4"))


def _wiki_photo(title, folder, i):
    """A free Wikimedia Commons picture of a named thing (fossil, ancestor, scientist...), saved as PNG. None if none.
    Owner, Dec 29 (P3): only a VERIFIED real photograph (or record scan) of that thing - the lead image of its own
    Wikipedia article, free licence, vision-confirmed identity. Not verified -> None (the shot uses real footage)."""
    from PIL import Image
    from . import media
    try:
        ref = media.reference_image(str(title).replace("_", " "), load_config(), kinds=("photograph", "document_scan"))
        for im in ([{"url": None, "path": ref["path"], "credit": ref["credit"]}] if ref else []):
            raw = im["path"]
            out = os.path.join(folder, f"w{i}.png")
            from PIL import ImageFilter
            pic = Image.open(raw).convert("RGBA")
            cut_out = True  # Dec 15: a blurred copy of a dark museum photo made a beige blob - always the clean dark stage
            fg = pic.copy()
            fg.thumbnail((W - 60, int(H * 0.62)))
            if cut_out:  # soft dark museum background, never a black frame with a blurred blob (Dec 15)
                from PIL import ImageDraw
                bg = Image.new("RGBA", (W, H), (18, 20, 24, 255))
                glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                ImageDraw.Draw(glow).ellipse((int(W * 0.1), int(H * 0.2), int(W * 0.9), int(H * 0.6)), fill=(70, 74, 82, 255))
                bg.alpha_composite(glow.filter(ImageFilter.GaussianBlur(160)))
            else:  # a normal photo: fitted whole on a blurred copy of itself (a fossil photo is never cropped away)
                bg = pic.convert("RGB").resize((W, H)).filter(ImageFilter.GaussianBlur(40)).convert("RGBA")
            bg.alpha_composite(fg, ((W - fg.width) // 2, int(H * 0.40) - fg.height // 2))
            bg.convert("RGB").save(out)
            log(f"  shot {i}: Wikipedia picture of '{title}' ({im.get('credit', '')[:60]})")
            return out
    except Exception as e:
        log(f"  Wikipedia picture of '{title}' failed: {str(e)[:120]}")
    return None


def _ai_still(wallet, animal, line, folder, i):
    """No real clip found: one realistic photo-style AI still ($0.04) with a slow zoom."""
    ep = "fal-ai/nano-banana"
    wallet.pay(ep, f"AI still {i}")
    human = animal.lower() in ("person", "people", "human", "man", "woman", "humans")
    prompt = (f"Documentary photograph of a real person showing: {line}. Photorealistic, natural light, vertical 9:16, "
              "no text, no animals, no famous person") if human else \
        (f"Award-winning wildlife documentary photograph of a real {animal}: {line}. Natural habitat, photorealistic, "
         "sharp focus, dramatic natural light, vertical 9:16, no text, no people, nothing explicit")
    res = _fal(ep, {"prompt": prompt,
                    "aspect_ratio": "9:16", "num_images": 1, "output_format": "png"})
    wallet.charged(ep, f"AI still {i}")
    return _get(res["images"][0]["url"], os.path.join(folder, f"s{i}.png"))


# ------------------------------------------------------------------ 3b. Hindi version (free: same pictures)
HI_PROMPT = """Translate this wildlife Short line by line for the Hindi YouTube channel "Kya Sach Hai?".
Natural, exciting everyday spoken Hindi (no heavy Sanskrit words; common English words like "scientists" are fine),
a gripping storyteller who is FUN - playful desi comparisons and fun desi slang are welcome ("yeh toh nature ka
jugaad hai!", "bhai ne gardan se hi talwar bana li", "full swag mein"). Say "maada" / "maadaayein" for female animals
(never "female"), "nar" for males.
SIMPLE words a 12-year-old understands: no medical or science words (say "gardan ki haddiyan", "khoon ki nasein",
not difficult terms). Keep EVERY fact and number exactly, add nothing new.
EXACTLY {n} lines, same order, each Hindi line means its English line (the pictures change line by line).
PERFECT WORD LOOP: the English last line runs on into the English first line as one sentence when the video replays.
Keep that in Hindi: the LAST Hindi line is the unfinished first half - ONLY the translation of the English last line,
nothing added (it ends with "ki" or a comma) - and the FIRST Hindi line, ONLY the translation of English line 1,
completes it as one natural Hindi sentence (so it does not start with "Toh" or "Aur").
Return ONLY JSON:
{{"title": "catchy YouTube title in Hinglish (Hindi in Roman letters), under 70 characters",
  "caption": "2 sentences in Hinglish (Roman letters) with the key fact and a question, then 6 hashtags",
  "lines": ["{n} Hindi lines in Devanagari"],
  "roman": ["the same {n} lines written in Roman letters (Hinglish), for on-screen captions"],
  "labels": ["{n} labels TRANSLATED into Hinglish (Hindi words in Roman letters, NOT English), 1-4 words, UPPERCASE,
              e.g. NECK COMBAT -> GARDAN KI JUNG, ANCIENT ANCESTOR -> PURANA PURVAJ; numbers stay; \"\" where empty"],
  "hook_text": "the on-screen hook TRANSLATED into Hinglish (Hindi words in Roman letters, NOT English), 3-6 words,
                UPPERCASE, same facts and numbers, ending with ONE fitting emoji"}}
TITLE: {title}
ON-SCREEN HOOK: {hook}
LINES:
{lines}
LABELS: {labels}"""


def _hindi(cfg, plan):
    from .writer import gemini_json
    n = len(plan["lines"])
    for attempt in range(3):
        t = gemini_json(cfg, HI_PROMPT.format(n=n, title=plan["title"], labels=json.dumps(plan["labels"]),
                                              hook=plan.get("hook_text", ""),
                                              lines="\n".join(f"{i + 1}. {x}" for i, x in enumerate(plan["lines"]))),
                        temperature=0.5, paid_backup=True)
        try:
            assert len(t["lines"]) == len(t["roman"]) == len(t["labels"]) == n and t["title"] and t["caption"]
            same = [a for a, b in zip(t["labels"], plan["labels"]) if a and b and a.strip().upper() == b.strip().upper()
                    and re.search("[A-Z]{3}", a.upper())]
            hk = re.sub(EMOJI_RE, "", str(t.get("hook_text", ""))).strip().upper()
            assert hk and hk != re.sub(EMOJI_RE, "", plan.get("hook_text", "")).strip().upper(), "hook left in English"
            t["lines"] = [x if x.strip()[-1:] in ".!?,\u0964" else x.strip() + "\u0964" for x in map(str, t["lines"])]  # "," = loop line
            t = _hindi_check(cfg, plan, t)  # Dec 16 (owner): no paid re-cuts for a wrong Hindi line - check before the cut
            return t
        except Exception as e:
            log(f"  Hindi translation attempt {attempt + 1} not usable ({type(e).__name__}) - asking again")
    return None


HI_CHECK = """You check a Hindi translation of a YouTube Short before it is voiced. Mistakes cost money, so be strict.
English lines (the truth):
{en}
Hindi lines (Devanagari | Roman):
{hi}
Rules:
1. Each Hindi line says what ITS English line says - nothing missing, nothing added, nothing taken from another line or
   from another animal/topic. Numbers and facts exactly as in English.
2. The video loops: the LAST Hindi line is the unfinished first half of a sentence and the FIRST Hindi line finishes it.
   Read "<last Hindi line> <first Hindi line>" aloud - it must be ONE natural Hindi sentence that means
   "<last English line> <first English line>". The last line ends with "ki"/"कि" or a comma; the first line does not
   start with "Toh" or "Aur".
3. Natural, simple spoken Hindi (Hinglish words are fine); Roman = the same words as the Devanagari.
Return ONLY JSON: {{"ok": true/false, "problems": "short list, empty if ok",
 "fixes": [{{"i": line number starting at 0, "dev": "corrected Devanagari", "roman": "corrected Roman"}}]}}
Give a fix for EVERY line that breaks a rule (only those lines)."""


def _hi_loop_ok(t):
    last, first = t["roman"][-1].strip().lower(), t["roman"][0].strip().lower()
    return (last.endswith(",") or last.rstrip(" ,").endswith(" ki")) and not re.match(r"^(toh|to|aur)\b", first)


def _hindi_check(cfg, plan, t):
    """A second, strict look at the Hindi lines (a text call - about a tenth of a cent) BEFORE anything is voiced or cut.
    Wrong lines are corrected in place; if it still is not right, _hindi asks for a new translation."""
    from .writer import gemini_json
    n = len(t["lines"])
    for _ in range(2):
        try:
            r = gemini_json(cfg, HI_CHECK.format(
                en="\n".join(f"{i}. {x}" for i, x in enumerate(plan["lines"])),
                hi="\n".join(f"{i}. {a} | {b}" for i, (a, b) in enumerate(zip(t["lines"], t["roman"])))),
                temperature=0.1, paid_backup=True)
        except Exception as e:
            log(f"  Hindi check could not run ({type(e).__name__}) - asking again")
            continue
        fixed = 0
        for f in r.get("fixes") or []:
            try:
                i = int(f["i"])
                if 0 <= i < n and str(f.get("dev", "")).strip() and str(f.get("roman", "")).strip():
                    t["lines"][i], t["roman"][i] = str(f["dev"]).strip(), str(f["roman"]).strip()
                    fixed += 1
            except Exception:
                pass
        if fixed:
            log(f"  Hindi check fixed {fixed} line(s): {str(r.get('problems', ''))[:200]}")
        if r.get("ok") is True and not fixed and _hi_loop_ok(t):
            log("  Hindi check: all lines match, loop sentence OK")
            return t
    if not _hi_loop_ok(t):
        raise ValueError("Hindi loop line still wrong after the check")
    log("  Hindi check: corrections applied")
    return t


# ------------------------------------------------------------------ 4. the cut (free)
def _render(cfg, plan, src, folder, hi=None):
    """hi = the Hindi version for Kya Sach Hai? (same pictures): {"lines": Devanagari, "roman": Hinglish captions,
    "labels": [...]} - spoken by Kore (the Hindi Shorts voice), captions in Roman Hinglish like our Hindi Shorts."""
    from . import music, sfx, voice
    lines, work = (hi["lines"] if hi else plan["lines"]), tempfile.mkdtemp(prefix="real_")
    wav = None
    try:
        if hi:
            wav, vdur, words = voice.gemini_narrate(lines, cfg, work, cfg.get("hindi_gemini_voice", "Kore"),
                                                    lang="Hindi", tempo=cfg.get("hindi_gemini_tempo", 1.0))
        else:
            wav, vdur, words = voice.gemini_narrate(lines, cfg, work, cfg.get("english_gemini_voice", "Charon"),
                                                    lang="English", tempo=cfg.get("english_gemini_tempo", 1.0))
    except Exception as e:
        log(f"  Gemini voice failed ({str(e)[:120]}) - using the Microsoft voice")
    if wav is None:
        wav, vdur, words = voice.narrate(" ".join(lines), cfg, work,
                                         voices=["hi-IN-SwaraNeural", "hi-IN-MadhurNeural"] if hi else None)
    wav, vdur = _trim_voice(wav, vdur, work)  # Dec 16: a "chirp" (TTS breath/click bursts) right after the last word
    counts = [len(l.split()) for l in lines]
    if len(words) != sum(counts):
        allw = [w for l in lines for w in l.split()]
        tot = sum(len(w) + 1 for w in allw)
        t, words = 0.05, []
        for w in allw:
            dd = (vdur - 0.1) * (len(w) + 1) / tot
            words.append({"word": w, "start": t, "end": t + dd})
            t += dd
    # Dec 16 (owner): the last line runs straight on into the first line on replay, like one sentence - so only a
    # short breath at each end (0.25 s + 0.3 s) instead of a 1.6 s gap
    lead, tail = 0.25, 0.3
    room = 58.0 - lead - tail
    if vdur > room:
        f = vdur / room
        if f > 1.12:
            raise RuntimeError(f"voice is {vdur:.1f}s - too long for Instagram's limit")
        fast = os.path.join(work, "voice_fast.wav")
        subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", wav, "-af", f"atempo={f:.4f}", fast], check=True)
        wav, vdur = fast, vdur / f
        words = [{**w, "start": w["start"] / f, "end": w["end"] / f} for w in words]
    total = lead + vdur + tail  # short tail: the voice loops straight back into the hook line
    lstart, k = [], 0
    for c in counts:
        lstart.append(0.0 if not k else lead + words[k]["start"] - 0.05)
        k += c
    lend = lstart[1:] + [total]
    moves = ["in_fast", "out", "in", "pan", "in", "out", "in", "pan", "in", "out", "in_slow", "in"]
    shots = []  # (source, start time, length, camera move)
    for i, (a, b) in enumerate(zip(lstart, lend)):
        kind = "still" if src[i]["kind"] == "xray_mp4" or src[i].get("share") else (moves[i % len(moves)] if i < len(lines) - 1 else "out")
        if i == 0:
            kind = "in_fast"
        alt = src[i].get("alt")
        if alt and alt.get("path") and b - a >= 2.6 and 0 < i < len(lines) - 1:  # 2 clips on a long line (owner, Dec 15)
            h = (b - a) / 2
            shots += [(src[i], a, h, kind), (alt, a + h, b - a - h, moves[(i + 3) % len(moves)])]
        else:
            shots.append((src[i], a, b - a, kind))
    # Dec 22: one AI clip (e.g. the Omni catch) shared by several lines plays ONCE straight through across them -
    # each line takes the next piece of the clip (slowed a little if the lines are longer than the clip)
    groups, sh_start, sh_slow = {}, {}, {}
    for j, (s_, a, d, kind) in enumerate(shots):
        if s_.get("share"):
            groups.setdefault(s_["share"], []).append(j)
    for js in groups.values():
        a0 = shots[js[0]][1]
        span = shots[js[-1]][1] + shots[js[-1]][2] - a0
        sp = max(1.0, span / (_probe_dur(shots[js[0]][0]["path"]) or span))
        for j in js:
            sh_start[j], sh_slow[j] = (shots[j][1] - a0) / sp, sp
    XF, parts, trans = 0.45, [], []
    for j, (s_, a, d, kind) in enumerate(shots):
        nxt = j + 1 < len(shots)
        isx = s_["kind"].startswith("xray")
        to_x = nxt and not isx and shots[j + 1][0]["kind"].startswith("xray")
        from_x = j > 0 and not isx and shots[j - 1][0]["kind"].startswith("xray")
        dis = nxt and (isx != shots[j + 1][0]["kind"].startswith("xray"))
        tr = (XF if dis else 0.04) if nxt else 0.0
        trans.append(tr)
        if to_x:
            kind = "punch"  # the camera dives into the animal ... and the picture turns into an X-ray scan
        p = os.path.join(work, f"s{j}.mp4")
        # +0.1 s spare: each part is rounded to whole frames, and a part even 1 frame shorter than its cut point
        # makes ffmpeg's xfade stop the whole film there
        E._fit(s_["path"], sh_start.get(j, s_.get("start", 0.0)), d + tr + 0.1, kind, p, xray=isx, fx=s_.get("fx", 0.5),
               slow_min=sh_slow.get(j, 1.0))
        if to_x or from_x:
            try:
                _scan(p, d + tr + 0.1, at_end=to_x, work=work)
            except Exception as ex:
                log(f"  X-ray scan effect skipped ({str(ex)[:100]})")
        parts.append(p)
    inputs, fc, cur, off = [], [], "[0:v]", 0.0
    for p in parts:
        inputs += ["-i", p]
    for j in range(1, len(parts)):
        off += shots[j - 1][2]
        fc.append(f"{cur}[{j}:v]xfade=transition=fade:duration={trans[j - 1]}:offset={off:.3f}[j{j}]")
        cur = f"[j{j}]"
    film = os.path.join(work, "film.mp4")
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(fc), "-map", cur,
                    "-t", f"{total:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p",
                    film], check=True, timeout=1800)
    over = []
    # perfect loop (owner, Dec 15): the last half second melts into the very first frame, so the replay has no jump
    lf = os.path.join(work, "loopframe.png")
    try:
        subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", film, "-frames:v", "1", lf], check=True, timeout=120)
        over.append((lf, total - 0.4, total + 0.1))
    except Exception as ex:
        log(f"  loop frame skipped ({ex})")
    # captions: English = the spoken words; Hindi = the Roman Hinglish line spread over the time its Hindi line is spoken
    if hi:
        cwords, ccounts, k = [], [], 0
        for c, rline in zip(counts, hi["roman"]):
            grp = words[k:k + c] or [{"start": 0.0, "end": 0.5}]
            t0, t1 = grp[0]["start"], max(grp[-1]["end"], grp[0]["start"] + 0.5)
            rw = rline.split() or ["..."]
            tot, t = sum(len(w) + 1 for w in rw), t0
            for w in rw:
                dd = (t1 - t0) * (len(w) + 1) / tot
                cwords.append({"word": w, "start": t, "end": t + dd})
                t += dd
            ccounts.append(len(rw))
            k += c
    else:
        cwords, ccounts = words, counts
    hook = (hi.get("hook_text") if hi else plan.get("hook_text")) or ""
    if hook.strip():  # big on-screen hook for the first 2 s (most viewers start with the sound off)
        p = os.path.join(work, "chip_hook.png")
        _hook_img(re.sub(EMOJI_RE, "", hook).strip().upper(), p)  # no emoji in the video (owner, Dec 15)
        over.append((p, 0.0, min(2.3, lend[0])))
    # Dec 15 (owner): no label words at the top of the picture any more - only the hook and the captions
    pops = []  # Dec 15 (owner): emojis only on the thumbnail, never inside the video
    nxt = [cwords[i + 1]["start"] if i + 1 < len(cwords) else 1e9 for i in range(len(cwords))]
    k = 0
    for c in ccounts:
        group = cwords[k:k + c]
        for g in range(0, len(group), 3):
            chunk = group[g:g + 3]
            for j, w in enumerate(chunk):
                p = os.path.join(work, f"cap{k + g + j}.png")
                _caption([x["word"] for x in chunk], j, p)
                end = chunk[j + 1]["start"] if j + 1 < len(chunk) else min(w["end"] + 0.15, nxt[k + g + j])
                over.append((p, lead + w["start"], lead + max(end, w["start"] + 0.12)))
        k += c
    xi = [i for i in range(len(lines)) if src[i]["kind"].startswith("xray")]
    # Dec 16 (owner): no sting at 0.0 - on a replay it sounded like a camera shutter at the loop point
    ev = [(a - 0.12, "whoosh", 0.4) for _, a, _, _ in shots[1:-1]]
    if xi:
        ev += [(lstart[xi[0]] + 0.1, "impact", 0.7)]
        if xi[0] > 0:
            ev += [(lstart[xi[0]] - 0.9, "riser", 0.5)]
    ev += [(a, "pop", 0.5) for a in pops]
    # no closing chime (Dec 15, owner): the end flows straight back into the start, like one continuous video
    fx = sfx.build_track(ev, total, os.path.join(work, "sfx.wav"))
    # real wildlife sound: a quiet habitat bed + the animal's own sounds on the lines that talk about them
    nat = None
    try:
        from . import ambience
        snd = plan.get("sounds") or []
        cues = [(lstart[i] + 0.25, q, plan["lines"][i]) for i, q in enumerate(snd[:len(lines) - 1]) if q][:7]
        bed = plan.get("ambience") or ambience.bed_for(plan.get("title", ""))
        nat = ambience.track(total, bed, cues, os.path.join(work, "nature.wav"),
                             bed_context=f"quiet natural background for the whole video: {plan.get('title', '')}")
    except Exception as e:
        log(f"  wildlife sound skipped ({str(e)[:120]})")
    mus = music.pick_music(total, random.randint(1, 99), work)
    if hook.strip():  # the thumbnail / cover (owner, Dec 22: the new English click-pull cover on BOTH channels)
        en_cover = os.path.join(folder, "cover.jpg")
        try:
            if hi and os.path.exists(en_cover):  # Hindi uses the SAME English cover
                shutil.copy(en_cover, os.path.join(folder, "cover_hi.jpg"))
            else:
                from PIL import Image
                from . import cover_art
                fr = os.path.join(work, "cover_src.png")
                at = min(1.0, lend[0] / 2)
                subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-ss", f"{at:.2f}", "-i", film, "-frames:v",
                                "1", fr], check=True, timeout=120)
                out = os.path.join(folder, "cover_hi.jpg" if hi else "cover.jpg")
                if cover_art.make(cfg, Image.open(fr), "\n".join(plan["lines"]), plan.get("title", ""), out) is None:
                    _cover(film, hook.strip().upper(), at, out, work)  # safety net only
        except Exception as ex:
            log(f"  cover picture skipped ({str(ex)[:120]})")
    cur_film = film
    for bi in range(0, len(over), 24):
        batch = over[bi:bi + 24]
        args = ["-i", cur_film]
        for p, a, b in batch:
            args += ["-loop", "1", "-framerate", str(FPS), "-t", f"{max(0.05, b - a):.3f}", "-i", p]
        fc, cur = [], "[0:v]"
        for n, (p, a, b) in enumerate(batch, 1):
            fade = (["fade=t=in:st=0:d=0.25:alpha=1", f"fade=t=out:st={max(0.0, b - a - 0.25):.2f}:d=0.25:alpha=1"]
                    if "chip" in p else ["fade=t=in:st=0:d=0.35:alpha=1"] if "loopframe" in p else [])
            fc.append(f"[{n}:v]" + ",".join(["format=rgba", *fade, f"setpts=PTS-STARTPTS+{a:.3f}/TB"]) + f"[o{n}]")
            fc.append(f"{cur}[o{n}]overlay=0:0:eof_action=pass[v{n}]")
            cur = f"[v{n}]"
        nf = os.path.join(work, f"ov{bi}.mp4")
        subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", *args, "-filter_complex", ";".join(fc), "-map", cur,
                        "-t", f"{total:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p",
                        "-r", str(FPS), nf], check=True, timeout=1800)
        cur_film = nf
    edge = f",afade=t=in:d=0.06,afade=t=out:st={total - 0.12:.3f}:d=0.12"  # no click where the loop joins
    # Dec 16: the voice ends ~1 s before the video, and a sidechain stops when its key stops - music + wild sound were
    # chopped off mid-loudness there ("shudder" at the loop) and the last second was dead silent. apad = keep going.
    fc = [f"[1:a]adelay={int(lead * 1000)}|{int(lead * 1000)},loudnorm=I=-14:TP=-1.5,apad=whole_dur={total + 0.5:.3f},"
          "asplit=3[vo][key][key2]",
          f"[2:a]volume=0.10,afade=t=out:st={total - 0.25:.2f}:d=0.25[mu]",
          "[mu][key]sidechaincompress=threshold=0.02:ratio=8:attack=15:release=400[mud]"]
    if nat:  # nature sound dips a little under the voice so every word stays clear
        # Dec 16 (owner): the wild sound comes UP in every pause of the narrator and dips under the words
        fc += ["[4:a]volume=1.7[na]", "[na][key2]sidechaincompress=threshold=0.02:ratio=6:attack=10:release=180[nad]",
               "[vo][mud][3:a][nad]amix=inputs=4:duration=longest:normalize=0,alimiter=limit=0.95" + edge + "[a]"]
    else:
        fc += ["[key2]anullsink", "[vo][mud][3:a]amix=inputs=3:duration=longest:normalize=0,alimiter=limit=0.95" + edge + "[a]"]
    out = os.path.join(folder, "video_hi.mp4" if hi else "video.mp4")
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", cur_film, "-i", wav, "-i", mus, "-i", fx,
                    *(["-i", nat] if nat else []), "-filter_complex", ";".join(fc), "-map", "0:v", "-map", "[a]", "-t", f"{total:.2f}",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p", "-r", str(FPS),
                    "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", out], check=True, timeout=1800)
    got = _video_dur(out)
    if got < total - 1.0:
        raise RuntimeError(f"the cut came out {got:.1f}s instead of {total:.1f}s - not saved")
    shutil.rmtree(work, ignore_errors=True)
    return total


ANIMAL_EMOJI = {"giraffe": "🦒", "owl": "🦉", "woodpecker": "🐦", "octopus": "🐙", "shark": "🦈", "crocodile": "🐊",
                "snake": "🐍", "hummingbird": "🐦", "jellyfish": "🪼", "seahorse": "🐠", "cuttlefish": "🦑", "frog": "🐸",
                "elephant": "🐘", "chameleon": "🦎", "eel": "🐍", "bird": "🐦", "brain": "🧠", "heart": "❤️",
                "blood": "🩸", "bone": "🦴", "eye": "👁️", "fight": "💥", "attack": "💥", "poison": "☠️", "venom": "☠️"}
EMOJI_RE = "[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF][\uFE0F\u200D\U0001F000-\U0001FAFF]*"


def _sticker(e, path):
    """A 3D emoji sticker on the right side, above the captions (like our regular Shorts)."""
    from PIL import Image
    from . import emoji as EMO
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    em = EMO.image(e, 230)
    if em is None:
        return None
    img.alpha_composite(em, (W - em.width - 70, int(H * 0.56) - em.height))
    img.save(path)
    return path


def _hook_img(text, path):
    """2-line hook text in the middle of the frame: white Anton with a thick black outline, last word yellow."""
    from PIL import Image, ImageDraw, ImageFont
    from .common import FONTS
    import re
    from . import emoji as EMO
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    emo = re.findall(EMOJI_RE, text)
    text = re.sub(EMOJI_RE, "", text).strip()
    words = text.split()
    half = max(1, (len(words) + 1) // 2)
    rows = [" ".join(words[:half]), " ".join(words[half:])] if len(words) > 2 else [text]
    size = 132
    f = ImageFont.truetype(os.path.join(FONTS, "Anton-Regular.ttf"), size)
    while max(d.textlength(r, font=f) for r in rows) > W - 120 and size > 70:
        size -= 6
        f = ImageFont.truetype(os.path.join(FONTS, "Anton-Regular.ttf"), size)
    y = int(H * 0.36) - (len(rows) * size) // 2
    for ri, r in enumerate(rows):
        x = (W - d.textlength(r, font=f)) / 2
        for wi, w in enumerate(r.split()):
            last = ri == len(rows) - 1 and wi == len(r.split()) - 1
            d.text((x, y), w, font=f, fill=(255, 214, 0, 255) if last else (255, 255, 255, 255),
                   stroke_width=12, stroke_fill=(0, 0, 0, 255))
            x += d.textlength(w + " ", font=f)
        y += int(size * 1.12)
    if emo:  # the emoji sits under the words, big
        try:
            e = EMO.image(emo[0], int(size * 1.3))
            if e is not None:
                img.alpha_composite(e, ((W - e.width) // 2, y + 10))
        except Exception as ex:
            log(f"  hook emoji skipped ({ex})")
    img.save(path)


def _scan(part, d, at_end, work, S=0.85):
    """X-ray scanner look (owner, Dec 15): the real clip's last S seconds turn into a glowing cyan X-ray outline before
    the X-ray shot - or, after the X-ray, the next real clip starts as that outline and comes back to normal."""
    tmp = os.path.join(work, "scan_tmp.mp4")
    fade = f"fade=t=in:st={max(0.0, d - S):.3f}:d={S}:alpha=1" if at_end else f"fade=t=out:st=0:d={S}:alpha=1"
    fc = ("[0:v]split[a][b];[b]hue=s=0,negate,eq=contrast=1.6:brightness=-0.22,"  # an X-ray film look: negative, cyan
          "colorchannelmixer=rr=0.25:gg=0.85:bb=1.0,format=rgba," + fade + "[e];[a][e]overlay=0:0:format=auto[v]")
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", part, "-filter_complex", fc, "-map", "[v]",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p", "-r", str(FPS), tmp],
                   check=True, timeout=600)
    shutil.move(tmp, part)


ACTIONS = [(("fight", "slam", "necking", "combat", "battle", "rival", "collide", "headbutt"), "fighting"),
           (("eat", "browse", "browsing", "leaves", "feed", "chew", "food"), "eating"),
           (("mate", "mating", "ladies", "courtship", "female", "romance"), "courtship"),
           (("drink", "water hole", "thirst"), "drinking"), (("run", "sprint", "gallop", "speed"), "running"),
           (("hunt", "prey", "attack", "catch"), "hunting"), (("turn", "rotate", "swivel", "look around"), "turning head"),
           (("fly", "flight", "wings"), "flying"), (("swim", "dive"), "swimming"), (("baby", "calf", "chick", "young"), "baby")]


def _action_queries(line, who):
    """Stock searches for the exact action the line talks about (Dec 15: fights and eating were missing)."""
    low = f" {line.lower()} "
    return [f"{who} {verb}" for keys, verb in ACTIONS if any(k in low for k in keys)][:2]


def _trim_voice(wav, vdur, work):
    """Cuts whatever the voice engine leaves after the last real word (Dec 16: 3 short loud breath/click bursts at
    5-6 kHz came after "...in battle" and sounded like a chirp at the loop). The last stretch of speech that lasts
    at least 0.2 s is kept, with a 40 ms fade; returns (wav, duration)."""
    import numpy as np
    try:
        sr = 24000
        p = subprocess.run([ffmpeg_exe(), "-v", "error", "-i", wav, "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
                           capture_output=True, timeout=120)
        a = np.frombuffer(p.stdout, np.int16).astype(np.float32) / 32768.0
        if len(a) < sr:
            return wav, vdur
        hop = int(0.01 * sr)
        rms = np.array([np.sqrt(np.mean(a[i:i + hop] ** 2)) for i in range(0, len(a) - hop, hop)])
        loud = rms > max(0.003, float(np.percentile(rms, 90)) * 0.06)  # about -25 dB under the voice
        end, i = None, len(loud) - 1
        while i >= 0:  # walk back over the tail: skip blips shorter than 0.2 s
            if loud[i]:
                j = i
                while j >= 0 and loud[j]:
                    j -= 1
                if (i - j) * 0.01 >= 0.2:
                    end = i + 1
                    break
                i = j
            i -= 1
        if end is None or (len(loud) - end) * 0.01 < 0.015:
            return wav, vdur
        # cut right where the last word goes quiet (Dec 16: a 50 ms safety margin still let one 40 ms chirp through)
        cut = min(len(a), end * hop + int(0.01 * sr)) / sr
        out = os.path.join(work, "voice_trim.wav")
        subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", wav, "-t", f"{cut:.3f}", "-af",
                        f"afade=t=out:st={max(0.0, cut - 0.03):.3f}:d=0.03", out], check=True, timeout=120)
        log(f"  voice: cut {vdur - cut:.2f}s of noise after the last word")
        return out, cut
    except Exception as e:
        log(f"  voice trim skipped ({str(e)[:80]})")
        return wav, vdur


def _cover(film, hook, at, out, work):
    """Thumbnail: one frame of the opening shot with the big hook and its emoji (emojis live only here)."""
    from PIL import Image
    fr = os.path.join(work, "cover_frame.png")
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-ss", f"{at:.2f}", "-i", film, "-frames:v", "1", fr],
                   check=True, timeout=120)
    hk = os.path.join(work, "cover_hook.png")
    _hook_img(hook, hk)
    im = Image.open(fr).convert("RGBA").resize((W, H))
    im.alpha_composite(Image.open(hk).convert("RGBA"))
    im.convert("RGB").save(out, quality=92)
    return out


def _video_dur(path):
    """Length of the PICTURE track (the file's own length also counts the sound, so it can hide a short picture)."""
    import re
    p = subprocess.run([ffmpeg_exe(), "-i", path, "-map", "0:v:0", "-c", "copy", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=300)
    t = re.findall(r"time=(\d+):(\d+):([\d.]+)", p.stderr)
    return int(t[-1][0]) * 3600 + int(t[-1][1]) * 60 + float(t[-1][2]) if t else 0.0


def make(notify=None):
    cfg = load_config()
    idx = _pull()
    t = _next_topic(idx)
    if not t:
        if notify:
            notify("🎬 Realistic Shorts: the topic list is used up - Claude needs to add more topics.")
        log("Realistic Shorts: no topics left")
        return None
    slug = dt.datetime.now().strftime("%m%d-") + "".join(ch for ch in t["topic"].lower() if ch.isalnum() or ch == " ") \
        .strip().replace(" ", "-")[:40]
    folder = os.path.join(OUT, slug)
    shutil.rmtree(folder, ignore_errors=True)  # a remake on the same day never mixes in the old pictures
    os.makedirs(folder, exist_ok=True)
    rec = {"topic": t["topic"], "status": "making", "made": time.strftime("%Y-%m-%d %H:%M")}
    idx["videos"][slug] = rec
    wallet = Wallet(float(cfg.get("real_cap_usd", 2.0)), rec)
    try:
        plan = _script(cfg, t)
        log(f"Realistic Short: '{plan['title']}' ({len(plan['lines'])} lines, fact-checked={plan['fact_checked']})")
        src, used = [], set()
        for i, (line, shot) in enumerate(zip(plan["lines"], plan["shots"])):
            if shot.get("type") == "xray":
                try:
                    p = _xray(wallet, shot.get("subject", line), shot.get("motion", "the inner part glows and moves gently"),
                              folder, i, t["animal"])
                    src.append({"kind": "xray_mp4" if p.endswith(".mp4") else "xray_png", "path": p})
                    continue
                except Exception as e:
                    log(f"  X-ray shot {i} skipped ({str(e)[:120]}) - using real footage instead")
                    shot = {"type": "real", "search": [t["animal"]]}
            if shot.get("type") == "wiki" and shot.get("title"):
                p = _wiki_photo(shot["title"], folder, i)
                if p:
                    src.append({"kind": "photo", "path": p, "title": shot["title"], "ref_verified": True})
                    continue
            who = str(shot.get("animal") or t["animal"])  # a comparison line shows the other animal / people
            qs = list(dict.fromkeys([*_action_queries(line, who), *shot.get("search", []), who]))
            c = _pick_real(cfg, who, line, qs, used, wallet)
            if c:
                used.add(c["id"])
                src.append(_real_src(c, slug, i))
                log(f"  shot {i}: {c['id']} ({c['why']}), crop at {c['fx']:.2f}")
                if len(line.split()) >= 9 and 0 < i < len(plan["lines"]) - 1:  # a long line gets a 2nd clip
                    c2 = _pick_real(cfg, who, line, qs, used, wallet)
                    if c2:
                        used.add(c2["id"])
                        src[-1]["alt"] = _real_src(c2, slug, f"{i}b")
                        log(f"  shot {i}b: {c2['id']} ({c2['why']})")
            else:
                p = _ai_still(wallet, who, line, folder, i)
                src.append({"kind": "ai_still", "path": p})
                log(f"  shot {i}: no real clip of the {t['animal']} - AI photo still")
        if len(src) > 2 and not src[0]["kind"].startswith("xray"):
            src[-1] = dict(src[0], loop=True)  # the last shot is the opening clip again: the replay joins smoothly
        total = _render(cfg, plan, src, folder)
        tags = [w.strip("#") for w in plan["caption"].split() if w.startswith("#")]
        rec.update({"status": "review", "title": plan["title"], "duration_s": round(total, 1), "plan": plan,
                    "shots": [_shot_rec(s) for s in src], "tags": tags})
        write_json(os.path.join(folder, "plan.json"), rec)
        _push(idx, f"Realistic Short ready for checking: {plan['title']} (${rec['spent_usd']:.2f})")  # saved before Hindi
        # the Hindi version for Kya Sach Hai? - same pictures, Hindi voice + Hinglish captions (costs nothing extra)
        if cfg.get("real_shorts_hindi", True):
            try:
                hi = _hindi(cfg, plan)
                if hi:
                    hi_total = _render(cfg, plan, src, folder, hi=hi)
                    hslug = slug + "-hi"
                    idx["videos"][hslug] = {"topic": t["topic"] + " (Hindi)", "channel": "hi", "status": "review",
                                            "made": rec["made"], "title": hi["title"], "duration_s": round(hi_total, 1),
                                            "folder": slug, "file": "video_hi.mp4", "spent_usd": 0.0,
                                            "plan": {"caption": hi["caption"], "lines": hi["lines"], "roman": hi["roman"],
                                                     "labels": hi["labels"], "hook_text": hi.get("hook_text", "")},
                                            "tags": [w.strip("#") for w in hi["caption"].split() if w.startswith("#")]}
                    log(f"  Hindi version made: {hi['title']} ({hi_total:.0f}s)")
            except Exception as e:
                log(f"  Hindi version failed ({str(e)[:160]}) - the English one is still fine")
        write_json(os.path.join(folder, "plan.json"), rec)
        for s in src:  # the big real clips are not kept (only our cut, the X-rays and stills go on the branch)
            if s["kind"] == "real":
                try:
                    os.remove(s["path"])
                except OSError:
                    pass
        _push(idx, f"Hindi version saved: {plan['title']}")
        if notify:
            notify(f"🎬 New realistic Short made (not posted): {plan['title']}\n{total:.0f}s, fal.ai ${rec['spent_usd']:.2f}. "
                   "Claude checks every frame and fact before it posts.")
        return slug
    except Exception as e:
        rec.update({"status": "failed", "error": str(e)[:300]})
        try:
            _push(idx, f"Realistic Short failed: {t['topic']}")
        except Exception:
            pass
        raise


def _real_src(c, slug, i):
    path = _get(c["url"], os.path.join(tempfile.gettempdir(), f"real_{slug}_{i}.mp4"))
    start, dur = 0.0, _probe_dur(path) or 0
    if dur > 12:
        start = round(random.uniform(1.0, min(dur - 8, 6.0)), 1)
    return {"kind": "real", "path": path, "fx": c["fx"], "start": start, "id": c["id"], "why": c["why"]}


def _shot_rec(s):
    """A shot as saved in index.json (no local paths)."""
    out = {k: v for k, v in s.items() if k not in ("path", "alt")}
    if s.get("alt"):
        out["alt"] = {k: v for k, v in s["alt"].items() if k != "path"}
    return out


def _clip_url(cid):
    """Download link of a stock clip we used before, from its id (pb123 = Pixabay, px123 = Pexels)."""
    if cid.startswith("pb"):
        key = os.environ.get("PIXABAY_API_KEY", "").strip()
        h = requests.get("https://pixabay.com/api/videos/?" + urllib.parse.urlencode({"key": key, "id": cid[2:]}),
                         timeout=30).json()["hits"][0]["videos"]
        f = _best_file([x for x in (h.get("large"), h.get("medium")) if x and x.get("url")])
        return (f or h.get("medium") or h.get("large"))["url"]
    key = os.environ.get("PEXELS_API_KEY", "").strip()
    v = requests.get(f"https://api.pexels.com/videos/videos/{cid[2:]}", headers={"Authorization": key}, timeout=30).json()
    files = [f for f in v.get("video_files", []) if f.get("link") and (f.get("height") or 0) >= 720]
    f = _best_file(files)
    return (f or min(files, key=lambda f: abs(max(f["height"], f["width"]) - 1920)))["link"]


def rehindi(slug, hook):
    """Cuts the Hindi version again with a new on-screen hook (same pictures, same Hindi lines). Free."""
    cfg = load_config()
    idx = _pull()
    en, hrec = idx["videos"][slug], idx["videos"].get(slug + "-hi")
    if not hrec:
        raise SystemExit(f"{slug} has no Hindi version")
    folder = os.path.join(OUT, slug)
    src, tmp = [], tempfile.mkdtemp(prefix="rehi_")
    for i, sh in enumerate(en["shots"]):
        k = sh["kind"]
        if k == "real":
            p = _get(_clip_url(sh["id"]), os.path.join(tmp, f"{sh['id']}.mp4"))
            src.append({**sh, "path": p})
        else:
            name = {"xray_mp4": f"x{i}.mp4", "xray_png": f"x{i}.png", "ai_still": f"s{i}.png"}[k]
            src.append({**sh, "path": os.path.join(folder, name)})
    hi = {"lines": hrec["plan"]["lines"], "roman": hrec["plan"]["roman"],
          "labels": hrec["plan"].get("labels") or [""] * len(hrec["plan"]["lines"]), "hook_text": hook.upper()}
    total = _render(cfg, en["plan"], src, folder, hi=hi)
    hrec.update({"status": "review", "duration_s": round(total, 1), "hook_text": hook.upper(),
                 "redone": time.strftime("%Y-%m-%d %H:%M")})
    shutil.rmtree(tmp, ignore_errors=True)
    _push(idx, f"Hindi version cut again with the hook '{hook}'")
    log(f"Hindi version re-cut ({total:.0f}s) with hook: {hook}")


def recut(slug, hi_hook=None, wiki=None):
    """Picks the real clips again (with the clip checker: the action the voice describes must be on screen) and cuts
    the English + Hindi versions again. X-ray shots and AI pictures are kept, so it costs only ~$0.02."""
    cfg = load_config()
    idx = _pull()
    en, hrec = idx["videos"][slug], idx["videos"].get(slug + "-hi")
    plan, folder = en["plan"], os.path.join(OUT, slug)
    animal = next((t["animal"] for t in read_json(TOPICS, []) if t["topic"] == en["topic"]), en["topic"].split()[0].lower())
    wallet = Wallet(float(cfg.get("real_cap_usd", 2.0)) + 0.5, en)
    src, used, tmp = [], set(), tempfile.mkdtemp(prefix="recut_")
    wiki = wiki or {}
    for i, (line, sh) in enumerate(zip(plan["lines"], en["shots"])):
        if i in wiki:  # the owner asked for the real picture of a named thing here (e.g. the ancestor's fossil)
            p = _wiki_photo(wiki[i], folder, i)
            if p:
                src.append({"kind": "photo", "path": p, "title": wiki[i], "ref_verified": True})
                continue
        if sh["kind"] == "photo":  # P3: a cached Wikipedia picture is re-verified, never reused as it is
            p = _wiki_photo(sh["title"], folder, i) if sh.get("title") else None
            if p:
                src.append({**sh, "path": p, "ref_verified": True})
                continue
            sh = {**sh, "kind": "real"}  # not verified: this shot gets real footage instead (below)
        if sh["kind"] not in ("real", "ai_still"):  # X-rays stay
            name = {"xray_mp4": f"x{i}.mp4", "xray_png": f"x{i}.png", "photo": f"w{i}.png"}[sh["kind"]]
            src.append({**sh, "path": os.path.join(folder, name)})
            continue
        q = (plan["shots"][i].get("search") if i < len(plan["shots"]) else None) or [animal]
        c = _pick_real(cfg, animal, line, [*q, animal], used, wallet)
        if c:
            used.add(c["id"])
            p = _get(c["url"], os.path.join(tmp, f"{c['id']}.mp4"))
            src.append({"kind": "real", "path": p, "fx": c["fx"], "start": 0.0, "id": c["id"], "why": c["why"]})
            log(f"  shot {i}: {c['id']} ({c['why']})")
        else:
            p = _ai_still(wallet, animal, line, folder, i)
            src.append({"kind": "ai_still", "path": p})
            log(f"  shot {i}: no real clip shows it - AI photo")
    if len(src) > 2 and not src[0]["kind"].startswith("xray"):
        src[-1] = dict(src[0], loop=True)
    total = _render(cfg, plan, src, folder)
    en.update({"status": "review", "duration_s": round(total, 1), "redone": time.strftime("%Y-%m-%d %H:%M"),
               "shots": [{k: v for k, v in x.items() if k != "path"} for x in src]})
    _push(idx, f"Re-cut with matching clips: {en.get('title', slug)}")
    if hrec:
        hi = {"lines": hrec["plan"]["lines"], "roman": hrec["plan"]["roman"],
              "labels": hrec["plan"].get("labels") or [""] * len(hrec["plan"]["lines"]),
              "hook_text": (hi_hook or hrec.get("hook_text") or hrec["plan"].get("hook_text") or "").upper()}
        ht = _render(cfg, plan, src, folder, hi=hi)
        hrec.update({"status": "review", "duration_s": round(ht, 1), "hook_text": hi["hook_text"],
                     "redone": time.strftime("%Y-%m-%d %H:%M")})
        _push(idx, f"Hindi re-cut too: {hrec.get('title', slug)}")
    shutil.rmtree(tmp, ignore_errors=True)
    log(f"Re-cut done: {slug} (${en.get('spent_usd', 0):.2f} in total)")


def _omni_shots(idx, en, slug, folder, om, keep, src):
    """Owner, Dec 22: ONE Google Omni clip (AI Studio key) animates the catch, starting from our own picture so the
    same chameleon and the same beetle stay in every shot; the clip plays straight through across om["lines"].
    Paid ONCE only: the 'paying' mark is saved to the branch before Google is paid, and a clip that failed is never
    made again (owner's rule) - those lines then show the starting picture with a slow zoom (Option B fallback)."""
    from PIL import Image
    from . import omni_skits as O
    rows = [keep.index(int(k)) for k in om["lines"] if int(k) in keep]
    still = os.path.join(folder, om["from"])
    if not rows or not os.path.exists(still):
        log("  Omni clip skipped (its lines or its starting picture are gone)")
        return src
    clip = os.path.join(folder, om.get("file", "o5.mp4"))
    rec = en.setdefault("omni_clip", {})
    if not os.path.exists(clip):
        if rec.get("status"):
            log(f"  Omni clip was already tried once ({rec['status']}) - never made again, the still is used")
            clip = None
        else:
            rec.update(status="paying", at=time.strftime("%Y-%m-%d %H:%M"), est_inr=om.get("est_inr"))
            _push(idx, f"Omni clip for {slug}: paying once")  # saved BEFORE paying: a crash can never pay twice
            try:
                jpg = os.path.join(tempfile.mkdtemp(prefix="omni_"), "start.jpg")
                Image.open(still).convert("RGB").save(jpg, quality=92)
                model = om.get("model") or O._video_model()
                O._clip(model, om["prompt"], clip, start_frame=jpg)
                dur = _probe_dur(clip) or 0
                if dur < 3:
                    raise RuntimeError(f"clip is only {dur:.1f}s")
                rec.update(status="done", model=model, duration_s=round(dur, 1))
                log(f"  Omni catch clip made with {model}: {dur:.1f}s (about Rs {om.get('est_inr')})")
            except Exception as e:
                rec.update(status="failed", why=str(e)[:300])
                log(f"  Omni clip FAILED ({str(e)[:200]}) - not made again; the still is used")
                if os.path.exists(clip):
                    os.remove(clip)
                clip = None
            _push(idx, f"Omni clip for {slug}: {rec['status']}")
    for j in rows:
        src[j] = ({"kind": "ai_mp4", "path": clip, "file": os.path.basename(clip), "share": "omni", "fx": 0.5}
                  if clip else {"kind": "ai_still", "path": still, "file": om["from"]})
    return src


def fix(slug, more=True):
    """Checks a made Short again with the newest, stricter fact-check (spoken lines, on-screen hook, caption) and
    cuts both versions again with the SAME pictures - wrong lines are corrected, named ancestors get their
    Wikipedia picture, Hindi is translated again. Costs about $0.02 (no new X-rays or AI pictures)."""
    from .writer import _fact_check
    cfg = load_config()
    idx = _pull()
    en, hrec = idx["videos"][slug], idx["videos"].get(slug + "-hi")
    plan, folder = dict(en["plan"]), os.path.join(OUT, slug)
    lines = list(plan["lines"])
    cap = str(plan.get("caption") or "")
    hook_raw = str(plan.get("hook_text") or "")
    # Claude's line-by-line corrections after checking Wikipedia by hand (data/real_fixes.json): the automatic
    # checker missed "Bohlinia brought long necks into Africa" twice (Dec 15) - a hand check always has the last word
    man = read_json(os.path.join(DATA, "real_fixes.json"), {}).get(slug, {})
    for k, v in (man.get("lines") or {}).items():
        if 0 <= int(k) < len(lines):
            log(f"  hand correction, line {k}: '{lines[int(k)][:60]}' -> '{v[:60]}'")
            lines[int(k)] = v
    if man.get("caption"):
        cap = man["caption"]
    if man.get("hook_text"):
        hook_raw = man["hook_text"]
    fact1 = re.split(r"(?<=[.!?])\s", cap.strip(), maxsplit=1)[0] if cap.strip() else ""
    shots_plan = [dict(x) for x in plan["shots"]]
    s = {"hook": lines[0], "body": lines[1:-1], "cta": lines[-1], "title": en.get("title") or plan["title"],
         "wiki": plan.get("wiki") or [], "labels": list(plan["labels"]), "visuals": shots_plan,
         "art": list(plan.get("sounds") or [""] * len(lines)), "facts": list(range(len(lines)))}
    # Dec 16: texts Claude checked by hand are final - the automatic checker answers differently each run and once
    # threw out "SLAMMING 7.9 FOOT LONG NECKS" (Wikipedia: necks up to 7.9 ft) and with it the whole re-cut
    hook_clean = re.sub(EMOJI_RE, "", hook_raw).strip()
    check_hook, check_cap = not man.get("hook_text"), not man.get("caption")
    s["extra"] = [x for x, c in ((hook_clean, check_hook), (fact1, check_cap)) if c]
    if not _fact_check(cfg, s, paid_backup=True, src_limit=20000) or not s.get("fact_checked"):
        raise SystemExit("the stricter fact-check could not save this video - remake it instead")
    ex = list(s["extra"])
    hook_new = ex.pop(0) if check_hook else hook_clean
    fact_new = ex.pop(0) if check_cap else fact1
    keep = s["facts"]  # which of the old lines (and so which pictures) survived
    new_lines = [s["hook"], *s["body"], s["cta"]]
    for k, v in (man.get("lines") or {}).items():  # Dec 16: lines Claude checked by hand are final - the automatic
        if int(k) in keep:                          # checker had turned the loop line into a full sentence
            j = keep.index(int(k))
            if new_lines[j] != v:
                log(f"  hand line {k} kept as written (the checker wanted: '{new_lines[j][:60]}')")
                new_lines[j] = v
    emo = re.findall(EMOJI_RE, hook_raw)
    for k, v in (man.get("sounds") or {}).items():  # hand-chosen nature sounds per line ("" = silence)
        if 0 <= int(k) < len(s["art"]):
            s["art"][int(k)] = v
    if man.get("ambience"):
        plan["ambience"] = man["ambience"]
    plan.update({"lines": new_lines, "labels": s["labels"], "sounds": s["art"], "shots": s["visuals"],
                 "hook_text": (hook_new + (" " + emo[0] if emo else "")).upper(),
                 "caption": cap.replace(fact1, fact_new, 1) if fact1 else cap, "fact_checked": True})
    en["title"] = plan["title"] = man.get("title") or s["title"]
    tmp = tempfile.mkdtemp(prefix="fix_")
    old = en["shots"]
    src = []
    for i in keep:
        sh = old[i]
        if sh["kind"] == "real":
            x = {**sh, "path": _get(_clip_url(sh["id"]), os.path.join(tmp, f"{sh['id']}_{i}.mp4"))}
            if sh.get("alt"):
                x["alt"] = {**sh["alt"], "path": _get(_clip_url(sh["alt"]["id"]), os.path.join(tmp, f"{sh['alt']['id']}_b.mp4"))}
            src.append(x)
        elif sh["kind"] == "photo" and sh.get("title") and _wiki_photo(sh["title"], folder, i):  # newest background
            src.append({**sh, "path": os.path.join(folder, f"w{i}.png")})
        elif sh["kind"] == "photo":  # P3: an unverified cached Wikipedia picture is never reused - hold the recut
            raise RuntimeError(f"shot {i}: the Wikipedia picture of '{sh.get('title')}' could not be verified - "
                               "recut stopped (no unverified reference picture is reused)")
        else:
            name = sh.get("file") or {"xray_mp4": f"x{i}.mp4", "xray_png": f"x{i}.png", "ai_still": f"s{i}.png",
                                      "photo": f"w{i}.png"}[sh["kind"]]
            src.append({**sh, "path": os.path.join(folder, name)})
    animal = next((t["animal"] for t in read_json(TOPICS, []) if t["topic"] == en["topic"]), "")
    for j, (ln, sh) in enumerate(zip(new_lines, src)):
        if 0 < j < len(new_lines) - 1 and sh["kind"] in ("real", "ai_still"):
            for mt in re.finditer(GENUS_RE, ln):
                m = mt.group(1)
                before = ln[:mt.start()].split()
                if m in NOT_NAMES or (before and before[-1].lower().strip(",") in PLACE_WORDS) or \
                        (animal and animal.lower().split()[-1] in m.lower()):
                    continue
                p = _wiki_photo(m, folder, j)
                if p:
                    src[j] = {"kind": "photo", "path": p, "title": m, "ref_verified": True}
                    break
    if man.get("omni"):  # owner, Dec 22: animate the catch with ONE Google Omni clip (AI Studio)
        src = _omni_shots(idx, en, slug, folder, man["omni"], keep, src)
    for k, v in (man.get("shots") or {}).items():  # hand choice: e.g. {"1": "use_alt"} = show only the better 2nd clip
        k = int(k)
        if v == "use_alt" and 0 <= k < len(src) and src[k].get("alt"):
            src[k] = {x: y for x, y in src[k]["alt"].items()}
            log(f"  hand correction, shot {k}: only the second clip")
        elif isinstance(v, dict) and v.get("file") and not v.get("search") and 0 <= k < len(src) - 1 and \
                os.path.exists(os.path.join(folder, v["file"])):  # Dec 22: a named picture of this video, by hand
            src[k] = {"kind": "ai_still", "path": os.path.join(folder, v["file"]), "file": v["file"]}
            log(f"  hand correction, shot {k}: picture {v['file']}")
        elif isinstance(v, dict) and v.get("search") and 0 < k < len(src) - 1:  # a new clip of a described view
            w = Wallet(float(cfg.get("real_cap_usd", 2.0)) + 0.5, en)
            taken = {x.get("id") for x in src if x.get("id")} | {x["alt"]["id"] for x in src if x.get("alt")}
            c = _pick_real(cfg, animal, f"{new_lines[k]} (the shot must be: {v.get('hint', '')})", v["search"], taken, w)
            if c:
                src[k] = _real_src(c, slug, k)
                log(f"  hand correction, shot {k}: new clip {c['id']} ({c['why']})")
            elif v.get("fallback_file") and os.path.exists(os.path.join(folder, v["fallback_file"])):
                # Dec 22: no fitting real clip - a named picture of this video instead (never keep a wrong picture)
                src[k] = {"kind": "ai_still", "path": os.path.join(folder, v["fallback_file"]), "file": v["fallback_file"]}
                log(f"  hand correction, shot {k}: no fitting clip - picture {v['fallback_file']} instead")
    if more:  # owner, Dec 15: more real clips - fights, eating - and real footage instead of AI pictures when it exists
        wallet = Wallet(float(cfg.get("real_cap_usd", 2.0)) + 0.5, en)
        used = {x.get("id") for x in src if x.get("id")} | {x["alt"]["id"] for x in src if x.get("alt")}
        for j, (ln, sh) in enumerate(zip(new_lines, src)):
            if not 0 < j < len(new_lines) - 1 or sh["kind"] not in ("real", "ai_still") or sh.get("alt") or \
                    str(j) in (man.get("shots") or {}):
                continue
            qs = list(dict.fromkeys([*_action_queries(ln, animal), *(plan["shots"][j].get("search") or []), animal]))
            if sh["kind"] == "ai_still":
                c = _pick_real(cfg, animal, ln, qs, used, wallet)
                if c:
                    used.add(c["id"])
                    src[j] = sh = _real_src(c, slug, j)
                    log(f"  shot {j}: a real clip now instead of the AI picture: {c['id']} ({c['why']})")
            if sh["kind"] == "real" and len(ln.split()) >= 9:
                c2 = _pick_real(cfg, animal, ln, qs, used, wallet)
                if c2:
                    used.add(c2["id"])
                    sh["alt"] = _real_src(c2, slug, f"{j}b")
                    log(f"  shot {j}b: {c2['id']} ({c2['why']})")
    if len(src) > 2 and not src[0]["kind"].startswith("xray"):
        src[-1] = dict(src[0], loop=True)
    total = _render(cfg, plan, src, folder)
    en.update({"status": "review", "plan": plan, "duration_s": round(total, 1), "redone": time.strftime("%Y-%m-%d %H:%M"),
               "shots": [_shot_rec(x) for x in src]})
    write_json(os.path.join(folder, "plan.json"), en)
    _push(idx, f"Checked again and re-cut: {plan['title']}")
    if hrec:
        hi = _hindi(cfg, plan)
        for k, v in (man.get("hi_lines") or {}).items():  # Claude's hand-checked Hindi lines (Devanagari + Roman)
            if hi and 0 <= int(k) < len(hi["lines"]) and v.get("dev") and v.get("roman"):
                hi["lines"][int(k)], hi["roman"][int(k)] = v["dev"], v["roman"]
                log(f"  hand Hindi line {k}: {v['roman'][:60]}")
        if hi:
            ht = _render(cfg, plan, src, folder, hi=hi)
            hrec.update({"status": "review", "title": hi["title"], "duration_s": round(ht, 1),
                         "redone": time.strftime("%Y-%m-%d %H:%M"),
                         "plan": {"caption": hi["caption"], "lines": hi["lines"], "roman": hi["roman"],
                                  "labels": hi["labels"], "hook_text": hi.get("hook_text", "")},
                         "tags": [w.strip("#") for w in hi["caption"].split() if w.startswith("#")]})
            _push(idx, f"Hindi re-cut too: {hi['title']}")
    shutil.rmtree(tmp, ignore_errors=True)
    log(f"Fixed and re-cut: {slug}")


def redo(slug):
    """The owner wants this Short made again with the newest rules: both versions are set aside, then made fresh."""
    idx = _pull()
    if slug not in idx["videos"]:
        raise SystemExit(f"no realistic Short called {slug}")
    for k in (slug, slug + "-hi"):
        if k in idx["videos"] and idx["videos"][k].get("status") != "posted":
            idx["videos"][k]["status"] = "redo"
    _push(idx, f"Set aside to remake: {slug}")
    topics = read_json(TOPICS, [])
    t = idx["videos"][slug].get("topic")
    if t in [x["topic"] for x in topics]:  # make that topic first
        write_json(TOPICS, [x for x in topics if x["topic"] == t] + [x for x in topics if x["topic"] != t])
    return make()


def decide(slug, ok, note=""):
    idx = _pull()
    rec = idx["videos"].get(slug)
    if not rec:
        raise SystemExit(f"no realistic Short called {slug}")
    if rec.get("status") not in ("review", "approved", "rejected"):
        raise SystemExit(f"{slug} is '{rec.get('status')}' - it cannot be approved now")
    rec["status"], rec["checked"] = ("approved" if ok else "rejected"), time.strftime("%Y-%m-%d %H:%M")
    if note:
        rec["note"] = note[:300]
    _push(idx, f"{'Approved' if ok else 'Rejected'} after checking: {rec.get('title', slug)}")


REAL_PLAYLIST = "Real Wildlife Secrets"  # owner, Dec 23: every realistic Short goes into this playlist (both channels)


def _post_item(rec):
    if rec.get("channel") == "hi":
        cap = rec["plan"]["caption"].strip()
        tags = rec.get("tags") or ["kyasachhai", "animalfacts", "hindi", "shorts"]
        return {"channel": "hi", "post": {
            "title": rec["title"],
            "youtube": {"title": f"{rec['title']} #shorts"[:100], "description": cap + ("" if "#shorts" in cap.lower() else " #shorts"),
                        "tags": tags[:15]},
            "instagram": cap, "facebook": cap, "tiktok": cap,
            "series": REAL_PLAYLIST}}
    title = rec["title"]
    tags = rec.get("tags") or ["animalfacts", "wildlife", "naturefacts", "hiddenfacts", "shorts"]
    caption = rec["plan"]["caption"].strip()
    desc = caption + ("" if "#shorts" in caption.lower() else " #shorts")
    return {"channel": "en", "post": {
        "title": title,
        "youtube": {"title": f"{title} #shorts"[:100], "description": desc, "tags": tags[:15]},
        "instagram": caption, "facebook": caption, "tiktok": caption,
        "series": REAL_PLAYLIST}}


def post_due(cfg, st, publish, notify=None):
    """Posts the oldest APPROVED realistic Short of each channel at its slot. Unchecked videos are never posted.
    English: Mon/Wed/Fri 4:30 PM Alberta. Hindi (Kya Sach Hai?): Mon/Wed/Fri 7:00 PM India time."""
    from zoneinfo import ZoneInfo
    if not st.get("real_hist_backfill"):  # Dec 16: once - realistic posts made before this fix join the history too
        st["real_hist_backfill"] = True
        try:
            for slug, rec in _pull()["videos"].items():
                if rec.get("status") == "posted" and rec.get("results"):
                    _to_history(st, rec)
        except Exception as e:
            log(f"  (realistic history backfill skipped: {str(e)[:120]})")
        write_json(os.path.join(DATA, "cloud_state.json"), st)  # the caller re-reads the state file afterwards
    for ch, default in (("en", {"days": [0, 2, 4], "time": "16:30", "tz": cfg.get("timezone", "America/Edmonton")}),
                        ("hi", {"days": [0, 2, 4], "time": "19:00", "tz": "Asia/Kolkata"})):
        sch = cfg.get("real_post" if ch == "en" else "real_post_hi", default)
        now = dt.datetime.now(ZoneInfo(sch.get("tz", default["tz"])))
        h, m = map(int, sch["time"].split(":"))
        slot = now.replace(hour=h, minute=m, second=0, microsecond=0)
        key = f"{ch} " + slot.strftime("%Y-%m-%d %H:%M")
        if now.weekday() not in sch["days"] or not slot <= now <= slot + dt.timedelta(hours=3) \
                or key in st.get("real_posted_slots", []):
            continue
        st["real_posted_slots"] = [*st.get("real_posted_slots", [])[-20:], key]
        if _post_one(ch, publish, notify, st):
            return True
    return False


def _to_history(st, rec):
    """Dec 16: realistic posts go into the factory's history too, so a refused Instagram upload is retried
    automatically (the Hindi giraffe got Meta's 'ProcessingFailedError') and the daily stats include them."""
    key = "history_hi" if rec.get("channel") == "hi" else "history"
    if any(h.get("title") == rec.get("title") and h.get("theme") == "realistic" for h in st.get(key, [])):
        return
    item = _post_item(rec)
    st.setdefault(key, []).append({
        "title": rec.get("title"), "status": "auto-posted", "links": rec.get("results") or {},
        "created": (rec.get("posted") or time.strftime("%Y-%m-%d %H:%M")).replace(" ", "T") + ":00",
        "theme": "realistic", "hook": rec.get("hook_text", ""), "series": "", "hook_style": "", "visual_mode": "real",
        "file_id": None, "youtube": item["post"]["youtube"], "instagram": item["post"]["instagram"],
        "channel": rec.get("channel", "en")})


def _ig_by_hand(rec, video):
    """Owner, Dec 22: Instagram refused a realistic Short (the giraffe and woodpecker never reached Instagram) -
    send an Instagram-ready copy (normal speed, small file) + the caption to Telegram for a 30-second post from
    the phone, as regular videos already do. The factory never retries it, so there is no double post."""
    from . import telegram as tg
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not chat:
        return
    acct = "@kya_sach_hai.facts" if rec.get("channel") == "hi" else "@hiddenfacts.hq"
    try:
        out = os.path.join(tempfile.mkdtemp(prefix="igh_"), "reel.mp4")
        subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", video, "-vf", "scale=1080:1920,fps=30",
                        "-c:v", "libx264", "-preset", "medium", "-profile:v", "main", "-pix_fmt", "yuv420p", "-crf", "22",
                        "-maxrate", "4000k", "-bufsize", "8000k", "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
                        "-movflags", "+faststart", out], check=True, timeout=600)
        tg.send_video(chat, out, f"📲 POST THIS ON INSTAGRAM ({acct})\nInstagram refused the automatic upload of "
                                 f"'{rec.get('title')}'. Save this video, open Instagram > + > Reel, and paste the "
                                 f"caption from the next message.")
        tg.send_message(chat, _post_item(rec)["post"]["instagram"])
        rec["ig_manual"] = True
        log(f"  Instagram refused it - video + caption sent to Telegram for posting by hand ({acct})")
    except Exception as e:
        log(f"  (could not send the video for posting by hand: {str(e)[:150]})")


def _post_one(ch, publish, notify, st=None):
    idx = _pull()
    ready = sorted((s for s, v in idx["videos"].items() if v.get("status") == "approved" and v.get("channel", "en") == ch),
                   key=lambda s: idx["videos"][s].get("made", ""))
    if not ready:
        log("Realistic Short slot: nothing approved to post")
        return False
    slug = ready[0]
    rec = idx["videos"][slug]
    results = publish(_post_item(rec), os.path.join(OUT, rec.get("folder", slug), rec.get("file", "video.mp4")))
    rec["status"], rec["posted"], rec["results"] = "posted", time.strftime("%Y-%m-%d %H:%M"), results
    if str(results.get("Instagram", "")).startswith("FAILED"):
        _ig_by_hand(rec, os.path.join(OUT, rec.get("folder", slug), rec.get("file", "video.mp4")))
    _push(idx, f"Posted: {rec['title']}")
    if st is not None:
        _to_history(st, rec)
    if notify:
        notify(f"🚀 Realistic Short posted: {rec['title']}\n" + "\n".join(f"{k}: {v}" for k, v in results.items()))
    return True


def make_due(cfg, st):
    from zoneinfo import ZoneInfo
    sch = cfg.get("real_make", {"days": [6, 1, 3], "time": "13:15"})
    now = dt.datetime.now(ZoneInfo(cfg.get("timezone", "America/Edmonton")))
    h, m = map(int, sch["time"].split(":"))
    slot = now.replace(hour=h, minute=m, second=0, microsecond=0)
    key = slot.strftime("%Y-%m-%d %H:%M")
    if cfg.get("real_shorts", False) and now.weekday() in sch["days"] and slot <= now <= slot + dt.timedelta(hours=3) \
            and st.get("last_real_make") != key:
        st["last_real_make"] = key
        return True
    return False
