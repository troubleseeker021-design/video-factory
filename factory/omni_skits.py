"""Funny talking-animal skits (mostly pets, every kind) in Hinglish, made with Google's Gemini Omni Flash video model.

Owner, Dec 17: MOE paid Rs 3,000 of Gemini API prepay credit (India, INR, auto-reload OFF), key = VEO_API_KEY.
The first test (a cat-and-pug "heist") broke: a third paw, floating objects, things appearing from nowhere and no
story. So now:
  1. task comedy_omni        -> writes a script, a second AI "story editor" checks it for logic, real animal
                                behaviour and fun and rewrites it (under Rs 1), then sends it to MOE on Telegram
                                with [Make video] [New script] [Stop] buttons. NO video money is spent here.
  2. MOE taps Make video     -> the Telegram poll starts task comedy_omni_make:<id> (about Rs 285, 3 clips of 10 s,
                                9:16, 720p; parts 2-3 start from the last frame of the part before).
     MOE taps New script     -> a new script is written (free), Stop -> nothing happens.
The finished skit goes to Telegram only - nothing is posted anywhere. A faulty clip is reported, never re-made.
All money is shown in rupees; stops below Rs 300 of credit left; warns under Rs 500."""
import base64
import datetime as _dt
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.request

import requests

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
of every kind, age and size (dogs, cats, puppies, kittens, senior pets, hamsters, rabbits, parrots,
budgies, goldfish, tortoises, ferrets, goats, ducks, chickens, horses, donkeys, cows, alpacas... and sometimes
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
REAL ANIMAL BEHAVIOUR - the most important rule. The ONLY magic is that the animals TALK (and think out loud).
Everything they DO is exactly what a real animal of that kind can do and is often filmed doing: walk, run, jump,
climb, sit, lie down, roll over, stretch, sniff, lick, paw at things, push or knock things off a table, carry a
small thing in the mouth (never while speaking), chew, dig, hide, peek, get stuck in a box or basket, chase, pounce,
zoomies, tail wag, head tilt, slow blink, dramatic flop, side-eye, guilty face, freeze, sneeze, yawn.
They MAY also hold or hug an object with BOTH front paws, stand or sit up on their hind legs, lean, reach, balance
or push from any angle - as long as it is physically practical for that animal's body and the object is a size and
weight it could really manage (a remote, a ball, a slipper, a toy, a biscuit, a small phone). Always exactly two
front paws and two back legs, no extra limbs. Never fine human skills: typing, cutting, cooking, writing, driving,
buttoning clothes. No costumes, no gliding without moving legs. Objects only move when an animal visibly touches
them, and they fall and roll with real gravity. At most ONE object matters in each beat.
They interact with real everyday things the way real pets do: a cardboard box, a laundry basket, a cushion, a
cucumber, a glass of water on a table, a ball of wool, a slipper, a phone buzzing on the sofa, a vacuum cleaner
switched on by an off-screen person, a mirror, a fish tank, a pile of leaves, a puddle, a garden hose already spraying.
Set it in a REAL-WORLD place - outdoors or indoors - and vary it every time: kitchen, bathroom, living room, car,
supermarket, park, beach, farm, garden, snowy street, café, vet clinic, school, train station, playground,
swimming pool, market, campsite, rooftop...

Formats (pick ONE, rotate, don't repeat the recent ones) and make it your own - the format comes from the TALKING
(their voices, a narrator, the framing), while the bodies always behave like real animals:
security-camera "caught in the act" | deadpan nature-documentary narrator watching a pet at home | a pet doing a
human job, told only through talk while it behaves like a real pet (a "receptionist" cat guarding the door, a
"lifeguard" dog watching a paddling pool) | live news report from the
backyard | cooking show gone wrong | sports commentary of a silly pet contest | selfie vlog | courtroom or detective
interrogation | job interview | therapy session | heist plan | gym coach | talent show | customer-service phone call |
tiny pet acting like a huge boss / huge pet acting like a scared baby | two very different animals forced to team up |
a day out (shopping, beach trip, road trip, picnic) | a big family moment (birthday, new baby, first day at school).
Recent skits to avoid repeating (titles, animals, formats): {recent}
Recent scripts (made or not): {previous}
Never reuse the same main animal pair, the same famous tale or the same format as any of the last 5 scripts.
Recurring stars viewers already know - you MAY bring ONE or two back (about 1 video in 3), otherwise invent a new
cast. A returning star keeps EXACTLY its name, look, personality and voice (copy them word for word):
{stars}

STORY CHAIN - nothing may appear from nowhere:
- Everything that matters later (every animal, object, person's legs, door, food) is ALREADY VISIBLE or clearly
  heard in beat 1. No new characters, objects or events can arrive in beats 2-3 unless beat 1 set them up.
- Every beat happens BECAUSE of the beat before (cause -> effect). Write that cause in "because".
- One location, one continuous little story with a beginning, middle and end that a child can retell.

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
            "signature": "one signature behaviour or catchphrase habit viewers will remember",
            "voice": "full voice description that fits the personality: age, gender, pitch, speed, Indian accent,
                      delivery - clearly different from every other character"}}],
  "room": "the one location, same in all beats", "camera": "how it is filmed, same in all beats",
  "ambience": "the background sound of this place, all beats (e.g. busy supermarket murmur and trolley wheels)",
  "setup": "everything visible in beat 1 that the story uses later",
  "beats": [{{"because": "why this beat happens (beat 1: the starting situation)",
             "action": "what happens in this 10 s shot: real animal moves and expressions, the ONE object involved",
             "background": "what is visible behind them that fits the place (shelves, waves, traffic, other animals)",
             "sounds": "every sound in this shot: paws/footsteps, each object's own sound (pan clang, phone buzz,
                        crunch, splash, zipper, squeak), the reactions (gasp, yelp, purr, bark) and comic hits",
             "lines": [{{"who": "Biscuit or Narrator", "text": "..."}}]}}, ...3 beats],
  "caption": "one funny Hinglish line for the post", "hashtags": ["#funnyanimals", "..."]}}"""
SAFE = ("NEVER pigs, piglets, hogs, boars or guinea pigs - not as characters, background, food, toys, pictures or words "
        "(owner's rule). Family-friendly for kids and adults. Original characters only - never a known cartoon, film, brand, song or celebrity. "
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
         "Alice in Wonderland, Robin Hood, Goldilocks and the Three Bears; WORLD - Grimm and Andersen fairy tales, Arabian "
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


EDITOR = """Act as an elite short-form comedy scriptwriter, viral content strategist, behavioural psychology expert
and cinematic AI video director (owner's framework, Dec 17). Do not just correct the script - actively improve the
concept, comedic timing, visual storytelling, character personalities, retention and shareability, then return the
strongest production-ready version. Video money is only spent on scripts you pass.

THE SCRIPT:
{script}

CHARACTER BIBLE (permanent - a returning character keeps EXACTLY these attributes; never give a new character a
name that is already in the bible):
{bible}

PREVIOUS SCRIPTS (do not recycle their conflicts, jokes, lines, character dynamics or endings):
{previous}

MUST STAY TRUE: 30 seconds = three interconnected parts of 10 s; natural spontaneous Hinglish/Hindi in Roman letters;
absurd, unpredictable, expressive, relatable, family-friendly; the same look, personality, voice, place and body
proportions in all three parts; dialogue and actions must really fit inside each 10 s with room for reactions and
comic pauses; no overlapping dialogue.

IMPROVE:
- Hook: the first second is an unexpected, dramatic or hilarious situation that is understandable WITHOUT sound.
- Character contrast: opposite personalities, unexpected voice pitches, reversed strength/courage (a huge dog acting
  like a scared baby, a tiny kitten acting like a fearless commander), exaggerated but believable faces, dramatic
  reactions to ordinary household things; personalities people would recognise in future episodes.
- Dialogue: short, punchy, memorable, never generic or predictable; sarcastic remarks, dramatic reactions, clever
  comebacks; every line moves the story or strengthens the joke.
- Retention: part 1 instant funny conflict; part 2 it gets unexpectedly worse with stronger physical comedy;
  part 3 satisfying payoff plus a twist that flips expectations; a new comic development every 3-5 seconds
  without feeling rushed. Unpredictable ending, a memorable final reaction, connect the end to the start for replays
  only when it makes it funnier - never force a twist.
- AI-video ready: for every part give positions and movements, expressions, camera angle/movement, environment,
  sound effects, delivery/emotion, continuity and the second at which the key action happens.

HARD RULES (fix any break):
1. Bodies stay practical: holding with both front paws or standing on hind legs is fine if that animal could manage
   it and the object suits its size; never fine human skills (typing, cutting, cooking, writing, driving), one-paw
   grips on big objects, costumes, gliding without walking; always exactly two front paws and two back legs.
2. Objects move only when visibly touched; at most ONE object matters in a part.
3. Nothing in part 2 or 3 (animal, object, person, door, food, sound) that part 1 did not set up.
4. Each part happens BECAUSE of the one before; a child can retell the story.
5. No talking while carrying something in the mouth. At most 14 spoken words per part.
6. Voices described only by age, gender, pitch, speed, neutral Indian accent and delivery - no region, community or
   famous person; no two characters sound alike.
7. Nothing unsafe for an animal, no body/diet jokes, no clear human face, no known film/cartoon character.
8. ANY pig, piglet, hog, boar or guinea pig anywhere (character, background, food, toy, picture or word) - banned.

ANTI-INFLATION QUALITY CONTROL (owner's protocol - do an independent, critical review):
- Rule compliance is NOT entertainment. Never give a high score because the format or rules are met.
- Judge whether it is genuinely funny, surprising, memorable and worth sending to a friend.
- Push unexpected contrasts: voice pitch, physical size, confidence, behaviour, emotional reactions.
- Every physical action has a clear cause and effect; no object, character or condition changes unexplained.
- Check every Hindi line for natural grammar, cultural authenticity, flow and punch; replace generic lines with
  distinctive, character-specific punchlines.
- Internally write at least 3 alternative hooks and 3 alternative punchlines; keep the strongest combination
  (entertainment, originality, production feasibility) and list them.
- Check that it is still entertaining with NO sound and NO dialogue.
- Score THREE separate groups, honestly:
  creative (1-10 each): concept_originality, first_second_hook, character_contrast, dialogue, comic_timing,
    unpredictability, ending_punchline, replay, shareability, funny_without_sound
  compliance: pass/fail for each hard rule 1-8
  ai_feasibility (1-10): how likely the video model renders it with no glitches
AUDIENCE EXPECTATION AND COMEDY INTELLIGENCE (owner's protocol):
- Predict what an average viewer expects to happen after the first five seconds, and decide whether the ending
  merely confirms it. Write 3 alternative endings that intelligently subvert that expectation and keep the best -
  but preserve a natural, coherent story; never force an unnecessary twist.
- Every character must contribute meaningfully to the comedy - cut or rewrite any passenger.
- Props, prizes and conflicts used in the payoff are clearly established before it.
- Check spatial continuity, travel distance, elapsed time and physical causality between and inside parts.
- Genuinely funny dialogue only - no advertising slogans, generic catchphrases or forced wordplay.
- Would a viewer repeat the final joke to someone else? If not, it is not memorable enough.
- Adapting a familiar fable, meme or story: do not just modernise the setting - reinvent its comic OUTCOME while
  keeping enough familiarity to recognise it. The audience recognises the setup but is never certain of the payoff.
- Describe, never praise: no exaggerated adjectives to justify your own ratings.
- If the ending confirms the expected outcome, or a character does nothing funny, the verdict is "needs_work".
- The goal is not a 9.5 rating but a script that truly deserves it. Most first drafts are 5-7. Never claim
  guaranteed virality. "approve" only if every creative score is honestly 8 or more and every rule passes.

Return JSON with the SAME script format plus extra fields per part:
{{"verdict": "approve" or "needs_work", "problems_found": ["hard-rule breaks you fixed"],
  "improvements": ["what you made better"],
  "alternatives": {{"hooks": ["3 options"], "punchlines": ["3 options"], "endings": ["3 subverting endings"],
                   "chosen": "which and why"}},
  "expectation": {{"viewer_expects": "what people expect after 5 s", "ending_subverts": true/false,
                  "repeatable_joke": "the one line/moment people would retell, or empty if none"}},
  "scores": {{"creative": {{"concept_originality": 0, ...all 10}}, "compliance": {{"rule1": "pass", ...}},
             "ai_feasibility": 0}},
  "weaknesses": ["creative weaknesses"], "continuity_errors": ["..."], "production_risks": ["..."],
  "originality_concerns": ["..."], "hook_captions": ["5 curiosity captions in Hinglish"],
  "script": {{...the full improved script; each part may also have "camera": "...", "timing": "0-3 s ..., 3-7 s ...",
             "expressions": "..."}}}}"""


SIMULATOR = """Audience Simulation and Surprise Protection Protocol (owner's, Dec 17).
Act as a skeptical, impatient short-form video viewer - NOT the script's creator. You have no emotional attachment
to this script and no obligation to approve it. Earlier editors approving it means nothing to you.

ASSIGNED CATEGORY: {mode}
THE SCRIPT:
{script}

Simulate watching it at 0, 1, 3, 5, 10, 15, 20, 25 and 30 seconds. At EVERY checkpoint state: what the viewer
understands; what they expect next; their reason to keep watching; whether the comedy has become predictable;
whether the final twist was revealed too early; whether this moment is entertaining or merely connects two scenes;
and the scroll-away risk (low / medium / high - qualitative, never invented statistics).

Mandatory checks:
1. The final surprise is protected until its intended reveal.
2. The opening shows the conflict visually and immediately.
3. The script really matches its assigned category.
4. No unnecessary physical actions crowding a 10-second part.
5. The final punchline adds NEW comic value instead of explaining a joke already visible.
6. Clever storytelling is not the same as laugh-out-loud comedy - judge the laughs.
7. Realistic timing for dialogue, action, reaction and pauses.
8. Creative weaknesses kept separate from technical production risks.
If you find a significant weakness (any high scroll-away risk, an early reveal, a punchline that only explains, a
crowded part, wrong category), REVISE the relevant part(s) yourself, keeping every hard rule of the script (real
animal behaviour, nothing from nowhere, max 14 words per part, Hinglish, no pigs or guinea pigs) and the same JSON
format.
The goal is not to impress another AI editor - it is to entertain a real human who can scroll away at any second.

Return JSON (complete - all 9 checkpoints, never truncated):
{{"checkpoints": [{{"t": 0, "understands": "...", "expects": "...", "reason_to_stay": "...", "predictable": false,
                   "twist_revealed": false, "entertaining_or_connecting": "entertaining", "scroll_risk": "low"}},
                  ... t = 1, 3, 5, 10, 15, 20, 25, 30],
  "checks": {{"surprise_protected": true, "visual_conflict_at_start": true, "matches_category": true,
             "no_crowding": true, "punchline_adds_value": true, "genuinely_laugh_out_loud": true,
             "timing_realistic": true}},
  "creative_weaknesses": ["..."], "production_risks": ["..."],
  "verdict": "approve" or "revised" or "reject",
  "changes": ["what you changed and why"],
  "script": {{...the final script, revised or unchanged...}}}}"""


REVIEW = """You are the strict quality checker of a funny animal video channel. Watch AND listen to this 10-second
vertical clip. It was made from this description:
{prompt}
Check everything, top to bottom, left to right: the right animals (species, colours, count) and they look the same
as described; no extra or missing legs, heads, tails or melted faces; objects used as described; background fits the
place; any written text, subtitles, logos or watermarks on screen; the dialogue is spoken (if any) with matching
mouth movement; sound effects match the actions and objects; no silence where something should be heard;
nothing scary or unsafe for kids; and is it actually funny/interesting.
Return JSON: {{"score": 1-10, "fatal": true/false, "problems": ["short..."]}}
fatal = true for a fault that ruins the clip: wrong or missing animal; an extra or missing leg, paw, head or tail;
a melted or deformed body; an object floating or moving with nothing touching it; something appearing out of
nowhere; an animal gliding without moving its legs; text/logo/watermark on screen; no sound; unsafe content."""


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
    cont = (f"This shot continues directly from the given first frame: same animals, same place, same light. "
            f"What just happened: {sk['beats'][i - 1]['action']} Now, because of that: "
            if i else "The very first second already shows the funny action happening. ")
    return (f"{cont}Photoreal vertical 9:16 phone video, 10 seconds, one continuous shot. Characters: {cast} "
            f"Location: {sk['room']} Camera: {b.get('camera') or sk.get('camera', 'handheld phone at eye level')}. "
            + (f"Timing: {b['timing']} " if b.get("timing") else "")
            + (f"Expressions: {b['expressions']} " if b.get("expressions") else "") +
            f"Action: {b['action']} The animals move like real animals with natural anatomy (exactly two front paws, "
            f"two back legs, one head, one tail); when holding something they use both front paws; real weight and "
            f"gravity; objects move only when touched. " + (f"Dialogue in natural Hinglish (Hindi-English mix) with Indian accents, clear lip-sync, in the voices "
               f"described: {said} " if said else "")
            + f"Sound design: background sound of the place: {sk.get('ambience', 'natural room tone')}; "
            f"sounds in this shot: {b.get('sounds', 'natural sound effects that match every action and object')}. "
            "Every object makes its own real sound, every movement is heard, no background music. "
            f"Background details: {b.get('background', 'real details that fit the location')}. "
            "No text, no subtitles, no captions, no logos, no watermark. Family-friendly.")


def write_script(cfg, st):
    from .writer import gemini_json
    done = st.get("omni_skits", [])[-15:]
    recent = [f'{s.get("title")} ({s.get("format")}; {s.get("story_source") or "original"}; '
              f'{", ".join(s.get("animals") or [])})' for s in done]
    reg = st.get("omni_stars", {})
    stars = [f'{c["name"]}: {c["look"]} Personality: {c.get("personality", "")}. Voice: {c["voice"]}.'
             + (f' Signature: {c["signature"]}' if c.get("signature") else "") for c in list(reg.values())[-20:]]
    previous = "\n".join(  # every script written so far (made or not), so nothing gets recycled
        f'- {b["sk"].get("title")}: ' + " / ".join(x.get("action", "")[:90] for x in b["sk"].get("beats", [])[:3]) +
        " | lines: " + " ".join(ln.get("text", "") for x in b["sk"].get("beats", []) for ln in x.get("lines", []))[:160]
        for b in list(st.get("omni_scripts", {}).values())[-10:])
    cfg2 = dict(cfg, gemini_api_key=_key())  # the paid key: script writing never waits for the free quota
    import random
    mode = random.choices([m for _, m in MODES], weights=[w for w, _ in MODES])[0]
    sk = gemini_json(cfg2, SCRIPT_PROMPT.format(mode=mode, recent=recent or "none", previous=previous or "none",
                                                stars="\n".join(stars) or "none yet", safe=SAFE),
                     temperature=1.0, paid_backup=True)
    if not sk or len(sk.get("beats") or []) < BEATS or not sk.get("cast"):
        raise RuntimeError(f"no usable script ({str(sk)[:150]})")
    if banned(sk):  # owner rule, enforced in code (the prompt ban alone let a guinea pig through on Dec 17)
        raise RuntimeError("script used a banned animal (pig / guinea pig family) - not sent")
    fixes, review = [], {}
    for rnd in range(2):  # the story editor improves, scores and rewrites (twice at most, under Rs 1 in all)
        ed = gemini_json(cfg2, EDITOR.format(script=json.dumps({k: v for k, v in sk.items() if not k.startswith("_")},
                                                               ensure_ascii=False),
                                             bible="\n".join(stars) or "empty", previous=previous or "none"),
                         temperature=0.5, paid_backup=True) or {}
        new, probs = ed.get("script") or {}, [str(x) for x in ed.get("problems_found") or []]
        sc = ed.get("scores") or {}
        creative = {k: v for k, v in (sc.get("creative") or {}).items() if isinstance(v, (int, float))}
        failed = [k for k, v in (sc.get("compliance") or {}).items() if str(v).lower() != "pass"]
        scores = creative
        log(f"  story editor round {rnd + 1}: {len(probs)} rule fix(es) - {'; '.join(probs)[:300]} | scores "
            f"{json.dumps(scores)[:400]}")
        if len(new.get("beats") or []) >= BEATS and new.get("cast"):
            sk = new
            review = {k: ed.get(k) for k in ("verdict", "scores", "improvements", "alternatives", "expectation",
                                             "weaknesses",
                                             "continuity_errors", "production_risks", "originality_concerns",
                                             "hook_captions")}
        fixes += probs
        if str(ed.get("verdict")).lower() == "approve" and not failed and creative and min(creative.values()) >= 8:
            break
    sim = {}
    for rnd in range(3):  # the impatient-viewer simulation (owner's protocol); a truncated report is re-run
        res = gemini_json(cfg2, SIMULATOR.format(mode=mode, script=json.dumps(
            {k: v for k, v in sk.items() if not k.startswith("_")}, ensure_ascii=False)),
            temperature=0.4, paid_backup=True) or {}
        cps = res.get("checkpoints") or []
        if len(cps) < 9 or not res.get("checks"):
            log(f"  viewer simulation {rnd + 1}: incomplete report ({len(cps)} checkpoints) - running it again")
            continue
        sim = res
        new = res.get("script") or {}
        log(f"  viewer simulation {rnd + 1}: {res.get('verdict')} | risks "
            f"{' '.join(str(c.get('scroll_risk', '?'))[:1] for c in cps)} | {'; '.join(res.get('changes') or [])[:300]}")
        if res.get("verdict") == "revised" and len(new.get("beats") or []) >= BEATS and new.get("cast"):
            sk = new
            continue  # simulate the revised version once more
        break
    for c in sk["cast"]:  # a returning star always gets its saved look and voice, word for word
        old = reg.get(c.get("name", "").strip().lower())
        if old:
            c.update(look=old["look"], voice=old["voice"], personality=old.get("personality", ""),
                     signature=old.get("signature", c.get("signature", "")))
    sk["_editor_fixes"] = len(fixes)
    sk["_review"] = review
    sk["_sim"] = {k: sim.get(k) for k in ("checkpoints", "checks", "creative_weaknesses", "production_risks",
                                          "verdict", "changes")} if sim else {}
    return sk


def make_video(sk, spent):
    est = BEATS * CLIP_S * INR_PER_S
    if est > MAX_SKIT_INR:
        raise RuntimeError(f"a skit would cost about Rs {est:.0f}, above the Rs {MAX_SKIT_INR} limit")
    if spent + est > CREDIT_INR:
        raise RuntimeError(f"not enough credit left (used about Rs {spent:.0f} of Rs {CREDIT_INR})")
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
            notes.append(f"part {i + 1}: {rv['score']}/10" + (" ⚠️" if rv["fatal"] else "") +
                         (f" ({'; '.join(rv['problems'])[:120]})" if rv["problems"] else ""))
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
        return keep, total, cost, model
    finally:
        shutil.rmtree(work, ignore_errors=True)


def script_text(sk):
    cast = "\n".join(f'• {c["name"]} - {c["look"]}\n   {c.get("personality", "")} | voice: {c["voice"]}'
                     for c in sk["cast"])
    beats = []
    for i, b in enumerate(sk["beats"][:BEATS], 1):
        said = "\n".join(f'   🗣 {ln["who"]}: {ln["text"]}' for ln in b.get("lines", []))
        beats.append(f"PART {i} (10 s): {b['action']}" + (f"\n{said}" if said else ""))
    return (f"🎬 NEW SCRIPT: {sk.get('title')}\n({sk.get('format')}; {sk.get('story_source') or 'original'})\n"
            f"📍 {sk.get('room')}\n\n{cast}\n\n" + "\n\n".join(beats) +
            f"\n\n✍️ Story editor fixed {sk.get('_editor_fixes', 0)} rule problem(s) before you saw it." + _review_text(sk))


def _review_text(sk):
    rv = sk.get("_review") or {}
    sc = rv.get("scores") or {}
    cr = {k: v for k, v in (sc.get("creative") or {}).items() if isinstance(v, (int, float))}
    out = ""
    if cr:
        low = [f"{k.replace('_', ' ')} {v}" for k, v in sorted(cr.items(), key=lambda kv: kv[1])[:3]]
        out += f"\n📊 Creative {sum(cr.values()) / len(cr):.1f}/10 (lowest: {', '.join(low)})"
    comp = sc.get("compliance") or {}
    if comp:
        bad = [k for k, v in comp.items() if str(v).lower() != "pass"]
        out += f"\n✅ Rules: {len(comp) - len(bad)}/{len(comp)} pass" + (f" (failed: {', '.join(bad)})" if bad else "")
    if isinstance(sc.get("ai_feasibility"), (int, float)):
        out += f"\n🤖 AI video feasibility: {sc['ai_feasibility']}/10"
    out += f"\n🧑‍⚖️ Editor verdict: {rv.get('verdict', '?')}"
    ex = rv.get("expectation") or {}
    if ex.get("viewer_expects"):
        out += (f"\n🔮 Viewers expect: {str(ex['viewer_expects'])[:150]} → ending "
                f"{'SURPRISES them' if ex.get('ending_subverts') else 'just confirms it'}")
    if ex.get("repeatable_joke"):
        out += f"\n🗣 Joke people would retell: {str(ex['repeatable_joke'])[:150]}"
    alt = rv.get("alternatives") or {}
    if alt.get("chosen"):
        out += f"\n🎯 Chosen hook/punchline: {str(alt['chosen'])[:200]}"
    for key, label in (("weaknesses", "Creative weaknesses"), ("continuity_errors", "Continuity"),
                       ("production_risks", "Production risks"), ("originality_concerns", "Originality")):
        if rv.get(key):
            out += f"\n⚠️ {label}: " + "; ".join(str(x) for x in rv[key][:2])[:250]
    sim = sk.get("_sim") or {}
    if sim.get("checkpoints"):
        icon = {"l": "🟢", "m": "🟡", "h": "🔴"}
        out += "\n\n👀 Impatient-viewer test (scroll-away risk): " + " ".join(
            f"{c.get('t')}s{icon.get(str(c.get('scroll_risk', '?'))[:1].lower(), '⚪')}" for c in sim["checkpoints"][:9])
        bad = [k.replace("_", " ") for k, v in (sim.get("checks") or {}).items() if v is False]
        out += f"\n   verdict: {sim.get('verdict')}" + (f" | failed: {', '.join(bad)}" if bad else " | all checks passed")
        if sim.get("changes"):
            out += "\n   changed: " + "; ".join(str(x) for x in sim["changes"][:2])[:200]
        if sim.get("creative_weaknesses"):
            out += "\n   viewer's complaint: " + "; ".join(str(x) for x in sim["creative_weaknesses"][:2])[:200]
    if rv.get("hook_captions"):
        out += "\n\n💬 Caption ideas:\n" + "\n".join(f"• {c}" for c in rv["hook_captions"][:5])
    return out


def _dispatch(task):
    repo, token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN")
    r = requests.post(f"https://api.github.com/repos/{repo}/actions/workflows/factory.yml/dispatches",
                      headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
                      json={"ref": os.environ.get("GITHUB_REF_NAME", "main"), "inputs": {"task": task}}, timeout=30)
    return r.status_code in (200, 204)


BANNED_RE = re.compile(r"\b(guinea[\s-]*pigs?|pigs?|piglets?|hogs?|boars?|swine|suar)\b", re.I)


def banned(sk):
    """Owner rule: no pigs, piglets, hogs, boars or guinea pigs anywhere in a skit (cast, animals, lines, actions)."""
    return bool(BANNED_RE.search(json.dumps(sk, ensure_ascii=False)))


def reject_banned(st):
    """Hard guard (owner, 26 Dec): any waiting script with a banned animal is rejected, never made."""
    out = []
    for sid, box in (st.get("omni_scripts") or {}).items():
        if box.get("status") == "waiting" and banned(box.get("sk") or {}):
            box["status"] = "rejected (banned animal)"
            out.append(sid)
    return out


def on_button(st, action, sid, chat):
    """Called by the Telegram poll for the script buttons (sa = make video, sn = new script, sx = stop)."""
    box = st.setdefault("omni_scripts", {}).get(sid)
    if box and box.get("status") == "waiting" and banned(box.get("sk") or {}):
        box["status"] = "rejected (banned animal)"
        tg.send_message(chat, "🚫 This script has a banned animal (pig / guinea pig family) - rejected, nothing made.")
        return
    if not box or box.get("status") != "waiting":
        tg.send_message(chat, "That script was already handled.")
        return
    if action == "sa":
        box["status"] = "approved"
        ok = _dispatch(f"comedy_omni_make:{sid}")
        tg.send_message(chat, f"🎥 Making '{box['sk'].get('title')}' (about ₹{round(BEATS * CLIP_S * INR_PER_S)}). "
                              "It arrives here in about 5 minutes." if ok else
                        "⚠️ Couldn't start the video maker - try again in a minute.")
    elif action == "sn":
        box["status"] = "replaced"
        ok = _dispatch("comedy_omni")
        tg.send_message(chat, "✍️ Writing a new script (free)..." if ok else "⚠️ Couldn't start - try again later.")
    else:
        box["status"] = "stopped"
        tg.send_message(chat, "🛑 OK, no video. Nothing was spent.")


def run(task="comedy_omni"):
    cfg = load_config()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    st = read_json(STATE_PATH, {})
    gone = reject_banned(st)
    if gone:
        write_json(STATE_PATH, st)
        log(f"Omni: rejected waiting script(s) with a banned animal: {', '.join(gone)}")
    if task == "comedy_omni":  # step 1: a checked script for MOE to approve - no video money
        try:
            sk = write_script(cfg, st)
        except Exception as e:
            log(f"Omni script failed: {str(e)[:500]}")
            if chat:
                tg.send_message(chat, f"⚠️ Couldn't write a skit script this time: {str(e)[:200]}")
            return
        sid = format(int(time.time()) % 10 ** 8, "x")
        st = read_json(STATE_PATH, {})
        boxes = st.setdefault("omni_scripts", {})
        boxes[sid] = {"sk": sk, "status": "waiting", "date": _dt.date.today().isoformat()}
        for k in list(boxes)[:-10]:  # keep the last 10 scripts only
            boxes.pop(k)
        write_json(STATE_PATH, st)
        if cfg.get("omni_auto_approve"):  # later, once MOE trusts the scripts: no approval step
            boxes[sid]["status"] = "approved"
            write_json(STATE_PATH, st)
            log(f"Omni script {sid}: {sk.get('title')} - auto-approved, making the video")
            return run(f"comedy_omni_make:{sid}")
        log(f"Omni script {sid}: {sk.get('title')} - sent to Telegram for approval")
        if chat:
            tg.send_message(chat, script_text(sk), buttons=[
                [{"text": f"✅ Make video (~₹{round(BEATS * CLIP_S * INR_PER_S)})", "callback_data": f"sa:{sid}"}],
                [{"text": "🔄 New script (free)", "callback_data": f"sn:{sid}"},
                 {"text": "🛑 Stop", "callback_data": f"sx:{sid}"}]])
        return
    # step 2: comedy_omni_make:<id> - only for a script MOE approved
    sid = task.partition(":")[2]
    box = st.get("omni_scripts", {}).get(sid)
    if not box or box.get("status") != "approved":
        log(f"Omni make: script {sid!r} not found or not approved - nothing made")
        return
    if banned(box.get("sk") or {}):
        box["status"] = "rejected (banned animal)"
        write_json(STATE_PATH, st)
        log(f"Omni make: script {sid!r} has a banned animal - rejected, nothing made")
        return
    sk = box["sk"]
    spent = sum(s.get("cost_inr", 0) for s in st.get("omni_skits", []))
    try:
        path, total, cost, model = make_video(sk, spent)
    except Exception as e:
        log(f"Omni skit failed: {str(e)[:500]}")
        if "safety" in str(e) or "filtered" in str(e):
            e = RuntimeError("Google's safety filter blocked a clip, so no video was made. The factory did not "
                             "try again.")
        st = read_json(STATE_PATH, {})
        st.get("omni_scripts", {}).get(sid, {})["status"] = "failed"
        write_json(STATE_PATH, st)
        if chat:
            tg.send_message(chat, f"⚠️ The animal skit didn't work: {str(e)[:300]}\nNo video was posted.")
        return
    spent += cost
    left = CREDIT_INR - spent
    st = read_json(STATE_PATH, {})  # read again: the tick may have saved meanwhile
    st.get("omni_scripts", {}).get(sid, {})["status"] = "made"
    st.setdefault("omni_skits", []).append({"title": sk.get("title"), "format": sk.get("format"),
                                            "story_source": sk.get("story_source"), "animals": sk.get("animals"),
                                            "cast": sk.get("cast"), "cost_inr": cost, "model": model,
                                            "secs": round(total, 1), "date": _dt.date.today().isoformat()})
    reg = st.setdefault("omni_stars", {})
    for c in sk.get("cast", []):  # remember every character, so its look and voice match next time
        k = c.get("name", "").strip().lower()
        if k and k != "narrator" and k not in reg:
            reg[k] = {"name": c["name"], "look": c["look"], "voice": c["voice"],
                      "personality": c.get("personality", ""), "signature": c.get("signature", ""),
                      "first": _dt.date.today().isoformat()}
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
