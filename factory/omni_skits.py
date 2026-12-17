"""Funny talking-animal skits (mostly pets, every kind) made fully automatically with Google's Gemini Omni Flash video model (owner, Dec 17).

MOE paid Rs 3,000 of Gemini API prepay credit (India, INR, auto-reload OFF) and saved its key as VEO_API_KEY.
Veo 3.1 Lite was shut down on the Gemini API (Oct 22, 2026), so this uses Omni Flash, which makes 3-10 s clips
with sound and lip-synced dialogue.

One skit = a funny script (3 beats) -> 3 clips of 10 s, 9:16, 720p. Beat 2 and 3 start from the last frame of the
previous clip so the same animals stay on screen -> joined (even loudness) -> sent to MOE on Telegram.
NOTHING is posted anywhere. All money is shown in rupees.

Safety: at most 1 skit per run, stops before a skit that would cost more than Rs 300, keeps a running total of the
credit used and warns on Telegram when the estimate of what is left drops below Rs 500.

Run workflow > task: comedy_omni"""
import base64
import datetime as _dt
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.request

from . import telegram as tg
from .common import DATA, ffmpeg_exe, load_config, log, read_json, write_json

API = "https://generativelanguage.googleapis.com/v1beta"
STATE_PATH = os.path.join(DATA, "cloud_state.json")
CREDIT_INR = 3000          # MOE's prepay, Dec 16 2026 (expires Dec 16 2027)
INR_PER_S = 9.5            # careful estimate: ~$0.10/s at 720p x ~Rs 93 per $ (real price checked in the log)
MAX_SKIT_INR = 300         # 3 clips, never a re-made clip (owner, Dec 17: a remake costs more than it saves)
WARN_LEFT_INR = 500
BEATS, CLIP_S = 3, 10

SCRIPT_PROMPT = """You are the head writer of a hugely popular short-video comedy channel about ANIMALS - mostly pets
of every kind, age and size (dogs, cats, puppies, kittens, senior pets, hamsters, guinea pigs, rabbits, parrots,
budgies, goldfish, tortoises, ferrets, goats, pigs, ducks, chickens, horses, donkeys, cows, alpacas... and sometimes
a wild animal). The audience is everyone from kids to grandparents: simple enough for a child to follow, clever
enough to make adults laugh out loud. Write ONE original 30-second video that is EXTREMELY funny and very interesting:
big physical comedy, ridiculous moves, perfect comic timing, expressive faces, and an ending people replay and send
to friends. Every video is new - never copy a known video, meme, cartoon or film.

THIS VIDEO'S KIND: {mode}

LANGUAGE: everything spoken is in natural HINGLISH - the everyday Hindi-English mix people speak in Indian homes and
cities, with Indian accents and desi expressions (yaar, bhai, arre, accha, chalo, kya scene hai), written in Roman
letters. Short, punchy, quotable lines that sound like real people, never formal or bookish Hindi. Title and caption
also in Hinglish; hashtags may mix Hindi and English.

The animals behave like people, with the whole range of human behaviour and feelings: pride, jealousy, panic,
showing off, love, friendship, rivalry, embarrassment, stubbornness, sneaky plans, kindness, missing someone,
a happy reunion. Explore every kind of relationship: a pet and its owner, two very different animals (dog and
parrot, cat and goldfish, goat and duck), animal family (parent and baby, grandparent, siblings), best friends,
rivals, neighbours, strangers who meet.
They GRAB and USE real objects in a funny way: a phone, a frying pan, a remote, sunglasses, a shopping trolley, an
umbrella, a toothbrush, a laptop, a skateboard, a garden hose, a vacuum cleaner, a map, a birthday cake...
Set it in a REAL-WORLD place - outdoors or indoors - and vary it every time: kitchen, bathroom, living room, car,
supermarket, park, beach, farm, garden, snowy street, café, vet clinic, school, train station, playground,
swimming pool, market, campsite, rooftop...

Formats (pick ONE, rotate, don't repeat the recent ones) and make it your own:
security-camera "caught in the act" | deadpan nature-documentary narrator watching a pet at home | a pet doing a
human job (receptionist, chef, mechanic, lifeguard, taxi driver, teacher, dentist) | live news report from the
backyard | cooking show gone wrong | sports commentary of a silly pet contest | selfie vlog | courtroom or detective
interrogation | job interview | therapy session | heist plan | gym coach | talent show | customer-service phone call |
tiny pet acting like a huge boss / huge pet acting like a scared baby | two very different animals forced to team up |
a day out (shopping, beach trip, road trip, picnic) | a big family moment (birthday, new baby, first day at school).
Recent skits to avoid repeating (titles, animals, formats): {recent}
Recurring stars viewers already know - you MAY bring ONE or two back (about 1 video in 3), otherwise invent a new
cast. A returning star keeps EXACTLY its name, look, personality and voice (copy them word for word):
{stars}

Comedy rules (from what works best in short-form video):
- Beat 1 (10 s) HOOK: the very first second already shows something absurd happening mid-action - no slow setup.
- Beat 2 (10 s) ESCALATION: the plan goes wrong with big physical comedy (slipping, crashing, getting stuck, a chase,
  a ridiculous dance or move), the stakes get sillier.
- Beat 3 (10 s) PAYOFF: a twist punchline (or, for a heartfelt story, a warm surprise that still makes people smile), ending on a frozen reaction face or a background reveal,
  and the last moment links back to the first second so the video loops naturally.
- ONE clear joke per beat, few but big actions. At most 2 short spoken lines per beat, at most 14 words per beat.
  Use dialogue only where it makes the joke funnier; let the visuals carry the rest.
- VOICES: every character in a video has a clearly DIFFERENT voice from the others (different age, gender, pitch,
  speed and accent), so viewers can tell who is talking with their eyes closed. Each voice fits that character's
  PERSONALITY (a bossy cat sounds bossy, a shy puppy sounds shy, a lazy tortoise sounds slow and sleepy).
- Voices make it funnier when they clash with the look (a huge dog with a tiny squeaky voice, a hamster with a deep
  dramatic villain voice). Describe every voice ONLY by age, gender, pitch, speed, a neutral Indian English/Hindi
  accent and a delivery (deadpan, panicked, smug, whispery, overdramatic) - e.g. "high squeaky little-girl voice,
  very fast, excited". Never name a region, caste, religion or community, a state accent, or any real actor,
  singer or famous person (Google's video model blocks those).
- 1-3 animals at most, always described the SAME way, and they are the stars. When the story needs an owner or
  other person, show them only from behind, as hands, feet or out of focus - never a clear human face.
- Keep every action gentle and safe: no animal is hurt, scared, trapped, starving, in danger, eating something
  harmful (chocolate, onions, grapes, alcohol, medicine), or near fire, knives, cars on a road or deep water.
  Slapstick is silly, never painful. No diets/body shaming, no adult jokes.
- Real-looking animals and places (photoreal, like a phone video), natural light, one location per video.
- Nothing that asks people to like, follow, subscribe or watch more - the skit itself must make them want more.
- SOUND AND PICTURE, TOP TO BOTTOM: every object makes its own real sound when touched; every movement has its
  sound (paws on tiles, claws on wood, splashes, crunches); the place has its own background sound; the background
  is full of real details that fit the place; light and weather stay the same across beats.
- {safe}

Return JSON:
{{"title": "short catchy title", "format": "...", "story_source": "original, or the public-domain tale it retells",
  "animals": ["dog", ...],
  "cast": [{{"name": "Biscuit", "look": "exact appearance: species, breed, size, age, colours, one special detail",
            "personality": "2-4 words, e.g. bossy, dramatic show-off",
            "voice": "full voice description that fits the personality: age, gender, pitch, speed, Indian accent,
                      delivery - clearly different from every other character"}}],
  "room": "the one location, same in all beats", "camera": "how it is filmed, same in all beats",
  "ambience": "the background sound of this place, all beats (e.g. busy supermarket murmur and trolley wheels)",
  "beats": [{{"action": "what happens in this 10 s shot: the moves, expressions, which objects they grab and use",
             "background": "what is visible behind them that fits the place (shelves, waves, traffic, other animals)",
             "sounds": "every sound in this shot: paws/footsteps, each object's own sound (pan clang, phone buzz,
                        crunch, splash, zipper, squeak), the reactions (gasp, yelp, purr, bark) and comic hits",
             "lines": [{{"who": "Biscuit or Narrator", "text": "..."}}]}}, ...3 beats],
  "caption": "one funny Hinglish line for the post", "hashtags": ["#funnyanimals", "..."]}}"""
SAFE = ("Family-friendly for kids and adults. Original characters only - never a known cartoon, film, brand, song or celebrity. "
        "No weapons, smoking, alcohol, gore, real danger to animals or bullying. No text, logos or watermarks.")
# what kind of video each run makes - comedy most of the time, with stories for variety (owner, Dec 17)
MODES = [
    (40, "PURE COMEDY SKIT - one funny everyday situation with a twist nobody expects. Pick ONE format below."),
    (20, "FUNNY STORY WITH HEART - a short story about a relationship (pet and owner, two different animals, an "
         "animal family, rivals who become friends) that is very funny but ends with a warm or touching moment. "
         "You may use a format below."),
    (20, "FAMOUS STORY RETOLD WITH ANIMALS - retell a well-known OLD, PUBLIC-DOMAIN story with real-looking pets in "
         "today's real world, a modern funny twist and its lesson shown, not preached. Rotate between: INDIAN - "
         "Panchatantra, Jataka tales, Hitopadesha, Akbar-Birbal, Tenali Raman, Vikram-Betal, Sheikh Chilli, folk tales "
         "from every Indian state; ENGLISH - Aesop's fables, Mother Goose, Kipling's Just So Stories and Jungle Book, "
         "Alice in Wonderland, Robin Hood, the Three Little Pigs; WORLD - Grimm and Andersen fairy tales, Arabian "
         "Nights, Anansi and other African tales, Chinese, Japanese, Persian and Greek fables. Many famous films and "
         "cartoons are based on these tales: use the OLD story only - never a studio's character names, character "
         "designs, costumes, songs, catchphrases or scenes invented for a film. Never gods, saints or religious "
         "figures, and nothing that mocks any religion, region, language or community."),
    (10, "OUR OWN NEW STORY - invent a brand-new mini story with a strong idea, a surprising middle and a satisfying "
         "end, as good as a classic fable but completely original (it can start a recurring star)."),
    (10, "MOVIE-GENRE PARODY - pets acting out a whole film GENRE, Indian or English, with original characters and a "
         "funny twist: heist, spy mission, superhero origin, space launch, disaster movie, sports underdog, family "
         "wedding drama, courtroom drama, detective mystery, road trip, cooking competition, talent show final, "
         "village vs city. Modern films and books may only inspire the GENRE - never copy a specific film or book, "
         "its plot, characters, names, music, dialogues or famous lines."),
]
NARRATOR = ("Narrator (off-screen, never seen): calm, deep, deadpan Indian documentary voice speaking Hinglish, not "
            "imitating any real person")


def _key():
    k = os.environ.get("VEO_API_KEY", "").strip()
    if not k:
        raise RuntimeError("VEO_API_KEY is missing from GitHub Secrets / the workflow")
    return k


def _req(path, body=None, timeout=600):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{API}/{path}", data=data, method="POST" if data else "GET",
                                 headers={"Content-Type": "application/json", "x-goog-api-key": _key()})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:  # Google's error text says why (quota, billing, bad field...)
        raise RuntimeError(f"HTTP {e.code} on {path.split('?')[0]}: {e.read()[:400].decode('utf-8', 'replace')}")


def _video_model():
    """Ask Google which Omni video model this key can use, newest version first."""
    names = []
    tok = ""
    for _ in range(5):
        res = _req("models?pageSize=200" + (f"&pageToken={tok}" if tok else ""), timeout=60)
        names += [m.get("name", "").split("/")[-1] for m in res.get("models", [])]
        tok = res.get("nextPageToken")
        if not tok:
            break
    omni = [n for n in names if "omni" in n]
    log(f"Omni models on this key: {', '.join(omni) or 'none'}")
    if not omni:
        raise RuntimeError(f"no Omni video model on this key (models: {', '.join(names)[:300]})")
    omni.sort(key=lambda n: ("preview" in n, [-int(x) for x in re.findall(r"\d+", n)]))
    return omni[0]


def _find_video(obj):
    """The answer holds the clip somewhere as {mime_type: video/mp4, data: base64} (or a Files API uri)."""
    if isinstance(obj, dict):
        mt = str(obj.get("mime_type") or obj.get("mimeType") or "")
        if mt.startswith("video/") and (obj.get("data") or obj.get("uri")):
            return obj
        for v in obj.values():
            f = _find_video(v)
            if f:
                return f
    elif isinstance(obj, list):
        for v in obj:
            f = _find_video(v)
            if f:
                return f
    return None


def _shape(obj, depth=0):
    """A short outline of an answer without the big base64 blobs (for the log when something is missing)."""
    if depth > 4:
        return "..."
    if isinstance(obj, dict):
        return {k: (f"<{len(v)} chars>" if isinstance(v, str) and len(v) > 200 else _shape(v, depth + 1))
                for k, v in obj.items()}
    if isinstance(obj, list):
        return [_shape(v, depth + 1) for v in obj[:3]]
    return obj


def _clip(model, prompt, out, start_frame=None):
    inp = prompt
    if start_frame:
        with open(start_frame, "rb") as f:
            img = base64.b64encode(f.read()).decode()
        inp = [{"type": "image", "data": img, "mime_type": "image/jpeg"}, {"type": "text", "text": prompt}]
    res = _req("interactions", {"model": model, "input": inp,
                                "response_format": {"type": "video", "aspect_ratio": "9:16", "resolution": "720p"}})
    vid = _find_video(res)
    if not vid:
        raise RuntimeError(f"no video in Google's answer: {json.dumps(_shape(res))[:500]}")
    if vid.get("data"):
        with open(out, "wb") as f:
            f.write(base64.b64decode(vid["data"]))
    else:  # delivered as a file to download
        uri = vid["uri"]
        url = uri if uri.startswith("http") else f"{API}/{uri}:download?alt=media"
        req = urllib.request.Request(url, headers={"x-goog-api-key": _key()})
        with urllib.request.urlopen(req, timeout=300) as r, open(out, "wb") as f:
            shutil.copyfileobj(r, f)
    usage = res.get("usage") or res.get("usageMetadata") or {}
    if usage:
        log(f"  Google usage for this clip: {json.dumps(usage)[:300]}")
    return out


REVIEW = """You are the strict quality checker of a funny animal video channel. Watch AND listen to this 10-second
vertical clip. It was made from this description:
{prompt}
Check everything, top to bottom, left to right: the right animals (species, colours, count) and they look the same
as described; no extra or missing legs, heads, tails or melted faces; objects used as described; background fits the
place; any written text, subtitles, logos or watermarks on screen; the dialogue is spoken (if any) with matching
mouth movement; sound effects match the actions and objects; no silence where something should be heard;
nothing scary or unsafe for kids; and is it actually funny/interesting.
Return JSON: {{"score": 1-10, "fatal": true/false, "problems": ["short..."]}}
fatal = true ONLY for a fault that ruins the clip: wrong or missing animal, badly deformed body, text/logo/
watermark on screen, no sound at all, or unsafe content."""


def _review(path, prompt):
    """Gemini watches and listens to the clip (costs well under Rs 1). Never blocks the skit if the check fails."""
    from .writer import _models
    with open(path, "rb") as f:
        vid = base64.b64encode(f.read()).decode()
    body = {"contents": [{"parts": [{"inline_data": {"mime_type": "video/mp4", "data": vid}},
                                    {"text": REVIEW.format(prompt=prompt)}]}],
            "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"}}
    for m in _models(_key())[:3]:
        try:
            res = _req(f"models/{m}:generateContent", body, timeout=180)
            txt = res["candidates"][0]["content"]["parts"][0]["text"].strip().removeprefix("```json").removesuffix("```")
            out = json.loads(txt)
            return {"score": int(out.get("score", 0)), "fatal": bool(out.get("fatal")),
                    "problems": [str(x) for x in (out.get("problems") or [])][:4]}
        except Exception as e:
            log(f"  check with {m} failed: {str(e)[:150]}")
    return {"score": 0, "fatal": False, "problems": ["(the automatic check could not run)"]}


def _has_sound(path):
    r = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", path, "-af", "volumedetect", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    m = re.search(r"mean_volume: (-?[\d.]+) dB", r)
    return bool(m) and float(m.group(1)) > -55


def _dur(path):
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)",
                  subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", path], capture_output=True, text=True).stderr)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0


def _last_frame(path, out):
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-sseof", "-0.15", "-i", path, "-frames:v", "1",
                    "-q:v", "2", out], check=True, timeout=120)
    return out


def _beat_prompt(sk, i):
    b = sk["beats"][i]
    cast = " ".join(f'{c["name"]} ({c.get("personality", "")}): {c["look"]} Voice: {c["voice"]}.'
                    for c in sk.get("cast", []))
    if any(ln.get("who") == "Narrator" for bb in sk["beats"] for ln in bb.get("lines", [])):
        cast += " " + NARRATOR + "."
    # no quotation marks around the lines - they make some video models draw subtitles
    said = " ".join(f'{ln["who"]} says: {ln["text"].strip(chr(34))}' for ln in b.get("lines", [])[:2])
    cont = ("This shot continues directly from the given first frame: same animals, same place, same light. "
            if i else "The very first second already shows the funny action happening. ")
    return (f"{cont}Photoreal vertical 9:16 phone video, 10 seconds, one continuous shot. Characters: {cast} "
            f"Location: {sk['room']} Camera: {sk.get('camera', 'handheld phone at eye level')}. "
            f"Action: {b['action']} " + (f"Dialogue in natural Hinglish (Hindi-English mix) with Indian accents, clear lip-sync, in the voices "
               f"described: {said} " if said else "")
            + f"Sound design: background sound of the place: {sk.get('ambience', 'natural room tone')}; "
            f"sounds in this shot: {b.get('sounds', 'natural sound effects that match every action and object')}. "
            "Every object makes its own real sound, every movement is heard, no background music. "
            f"Background details: {b.get('background', 'real details that fit the location')}. "
            "No text, no subtitles, no captions, no logos, no watermark. Family-friendly.")


def make_skit(cfg, spent):
    from .writer import gemini_json
    est = BEATS * CLIP_S * INR_PER_S
    if est > MAX_SKIT_INR:
        raise RuntimeError(f"a skit would cost about Rs {est:.0f}, above the Rs {MAX_SKIT_INR} limit")
    if spent + est > CREDIT_INR:
        raise RuntimeError(f"not enough credit left (used about Rs {spent:.0f} of Rs {CREDIT_INR})")
    st = read_json(STATE_PATH, {})
    done = st.get("omni_skits", [])[-15:]
    recent = [f'{s.get("title")} ({s.get("format")}; {s.get("story_source") or "original"}; '
              f'{", ".join(s.get("animals") or [])})' for s in done]
    reg = st.get("omni_stars", {})
    stars = [f'{c["name"]}: {c["look"]} Personality: {c.get("personality", "")}. Voice: {c["voice"]}'
             for c in list(reg.values())[-10:]]
    cfg2 = dict(cfg, gemini_api_key=_key())  # the paid key: script writing never waits for the free quota
    import random
    mode = random.choices([m for _, m in MODES], weights=[w for w, _ in MODES])[0]
    sk = gemini_json(cfg2, SCRIPT_PROMPT.format(mode=mode, recent=recent or "none", stars="\n".join(stars) or "none yet", safe=SAFE), temperature=1.0,
                     paid_backup=True)
    if not sk or len(sk.get("beats") or []) < BEATS or not sk.get("cast"):
        raise RuntimeError(f"no usable script ({str(sk)[:150]})")
    for c in sk["cast"]:  # a returning star always gets its saved look and voice, word for word
        old = reg.get(c.get("name", "").strip().lower())
        if old:
            c.update(look=old["look"], voice=old["voice"], personality=old.get("personality", ""))
    log(f"Omni skit: {sk.get('title')} - cast: " + "; ".join(f'{c["name"]} ({c.get("voice", "")[:60]})'
                                                            for c in sk["cast"]))
    model = _video_model()
    log(f"  video model: {model}")
    log(f"  prompt for part 1: {_beat_prompt(sk, 0)[:1500]}")
    work = tempfile.mkdtemp(prefix="omni_")
    try:
        parts, frame, clips, notes = [], None, 0, []
        for i in range(BEATS):
            prompt = _beat_prompt(sk, i)
            p = _clip(model, prompt, os.path.join(work, f"c{i}.mp4"), frame)
            clips += 1
            d = _dur(p)
            if d < 2:
                raise RuntimeError(f"beat {i + 1} came back empty")
            rv = _review(p, prompt)  # check and report only - a faulty clip is never made again
            if not _has_sound(p):
                rv["fatal"], rv["problems"] = True, ["no sound at all"] + rv["problems"]
            log(f"  beat {i + 1}: {d:.1f}s, check {rv['score']}/10 {'FAULT ' if rv['fatal'] else ''}"
                f"{'; '.join(rv['problems'])[:200]}")
            notes.append(f"part {i + 1}: {rv['score']}/10" + (f" ({'; '.join(rv['problems'])[:120]})"
                                                               if rv["problems"] else ""))
            from .skits import _norm
            n = os.path.join(work, f"n{i}.mp4")
            _norm(p, n)
            parts.append(n)
            frame = _last_frame(p, os.path.join(work, f"f{i}.jpg"))
        from .skits import _join
        out = os.path.join(work, "skit.mp4")
        total = _join(parts, out)
        cost = round(clips * CLIP_S * INR_PER_S)
        sk["_notes"] = notes
        keep = os.path.join(tempfile.gettempdir(), "omni_skit.mp4")
        shutil.copy(out, keep)
        return sk, keep, total, cost, model
    finally:
        shutil.rmtree(work, ignore_errors=True)


def run(task="comedy_omni"):
    cfg = load_config()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    st = read_json(STATE_PATH, {})
    spent = sum(s.get("cost_inr", 0) for s in st.get("omni_skits", []))
    try:
        sk, path, total, cost, model = make_skit(cfg, spent)
    except Exception as e:
        log(f"Omni skit failed: {str(e)[:500]}")
        if "safety" in str(e) or "filtered" in str(e):
            e = RuntimeError("Google's safety filter blocked a clip, so no video was made. The factory did not "
                             "try again.")
        if chat:
            tg.send_message(chat, f"⚠️ The animal skit test didn't work: {str(e)[:300]}\nNo video was posted.")
        return
    spent += cost
    left = CREDIT_INR - spent
    st = read_json(STATE_PATH, {})  # read again: the tick may have saved meanwhile
    st.setdefault("omni_skits", []).append({"title": sk.get("title"), "format": sk.get("format"),
                                            "story_source": sk.get("story_source"), "animals": sk.get("animals"),
                                            "cast": sk.get("cast"), "cost_inr": cost, "model": model,
                                            "secs": round(total, 1), "date": _dt.date.today().isoformat()})
    reg = st.setdefault("omni_stars", {})
    for c in sk.get("cast", []):  # remember every character, so its look and voice match next time
        k = c.get("name", "").strip().lower()
        if k and k != "narrator" and k not in reg:
            reg[k] = {"name": c["name"], "look": c["look"], "voice": c["voice"],
                      "personality": c.get("personality", ""), "first": _dt.date.today().isoformat()}
    write_json(STATE_PATH, st)
    log(f"Omni skit done: {total:.1f}s, about Rs {cost}, credit left about Rs {left:.0f}")
    if chat:
        lines = "\n".join(f'{ln["who"]}: {ln["text"]}' for b in sk["beats"] for ln in b.get("lines", []))
        tg.send_video(chat, path, (f"🐾 TEST skit: {sk.get('title')}\n({total:.0f} s, about ₹{cost}, "
                                   f"credit left about ₹{left:.0f})\n\n{lines}\n\nAuto-check: " + "; ".join(sk.get("_notes", []))
                                   + "\n\nNot posted anywhere.")[:1000])
        if left < WARN_LEFT_INR:
            tg.send_message(chat, f"💳 Google video credit is getting low: about ₹{left:.0f} left of ₹{CREDIT_INR}. "
                                  "Nothing is charged automatically - add more at aistudio.google.com/billing "
                                  "only if you want more skits.")
