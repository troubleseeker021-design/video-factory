"""Agent 1 - The Writer.
Gets a script for the next video: from Google Gemini (free key) if configured,
otherwise from the built-in script bank in data/script_bank.json.

Originality rules (so the channel never feels mass-produced):
  - every video belongs to a numbered series; never two videos in a row from the same series
  - one "Unreal Places" episode about every third video (hand-written Ep 1-10 first)
  - formats rotate: standard fact story, "Real or fake?" quiz, "Myth vs truth", mini countdown
  - a recurring catchphrase closes most videos
  - a hook is never reused within 30 days
  - Gemini rates its own confidence; anything not "high" waits for the owner's approval"""
import datetime as dt
import json
import os
import random
import re
import urllib.parse
import urllib.request

from .common import DATA, log, read_json, write_json

BANK = os.path.join(DATA, "script_bank.json")
USED = os.path.join(DATA, "used_scripts.json")
QUESTIONS_FILE = os.path.join(DATA, "viewer_questions.json")
TOPIC_QUEUE = os.path.join(DATA, "topic_queue.json")
HI_TOPIC_QUEUE = os.path.join(DATA, "hi_topic_queue.json")  # Dec 10: topics just for the extra Kya Sach Hai? videos  # owner/Claude-requested topics (e.g. fresh science news), used first
# Every video belongs to a numbered series - gives viewers a reason to follow and binge.
SERIES = {"space": "Space Secrets", "ocean": "Ocean Secrets", "nature": "Earth Secrets",  # "Secrets" family (Dec 1)
          "history": "Lost History", "body": "Body Facts", "science": "Science Shocks",
          "animals": "Animal Secrets", "places": "Unreal Places", "tech": "How It Works",
          "mind": "Mind Games", "dark": "Dark History", "money": "Money Secrets", "love": "Attraction Science",
          "whatif": "What If?", "survival": "Survival Science", "food": "Food Secrets"}
GROWNUP = ("mind", "dark", "money", "love")  # gripping grown-up topics, mixed in about every other video
HOOKY = ("whatif", "survival", "food")  # proven Shorts formats, used for about half of the remaining videos
QUESTIONS = ["Did you already know this?", "Which part surprised you most?",
             "Would you want to see this in person?", "What should we cover next?"]
CATCHPHRASE = "And that's the part nobody talks about."
GEMINI_MODELS = ["gemini-flash-latest", "gemini-2.5-flash", "gemini-flash-lite-latest"]
FORMATS = {
    "standard": "FORMAT: a standard fact story about ONE jaw-dropping subject.",
    "myth": ('FORMAT: "Myth vs truth". The hook states a popular belief most people think is true, '
             "the body shows why it is wrong and what is actually true, with the evidence."),
    # Dec 8 test for Kya Sach Hai? (inspired by big Hindi wildlife-story reels): a 60-100 s animal drama
    "story": ("FORMAT: ANIMAL STORY - a mini wildlife drama of 45 to 55 seconds, it MUST fit Instagram's 1-minute limit "
              "(this OVERRIDES the length and hook "
              "rules above). Pick ONE real, well-documented animal behaviour with built-in suspense: a hunt, an escape, "
              "a courtship challenge, a fight between rivals, a mother protecting her young, or a clever survival trick. "
              "The hook (max 14 words) names the animals and asks the big question the story answers, e.g. \"Will this "
              "tiny lizard escape the desert's deadliest hunter?\". The body is 8 to 11 short, punchy sentences told like a nature "
              "documentary scene in the present tense, and it still covers the WHOLE story: set the scene, raise the "
              "stakes, a first attempt, a twist, the climax, then the true, surprising outcome and the real science "
              "behind it - say each beat in one tight sentence, no filler. Put a mini cliffhanger every "
              "3 lines (\"But she is not done yet.\") and one cheeky, true joke. Describe how this behaviour really "
              "happens in nature, never an invented individual event or fake names. Total spoken length 110 to 135 words (counted with the hook and the last line)."),
}
# Proven Shorts hook styles (studied from top creators + our own Studio numbers). One is picked per video,
# never the same twice in a row, and saved with the video so the weekly numbers show which style wins.
HOOK_STYLES = {
    "bold_fact": ('Name the subject and state its most impossible-sounding fact as plain truth. '
                  'e.g. "These trees swallow solid gold straight out of the ground."'),
    "never_seen": ('Tell viewers they have never seen this, then name the subject and the fact. '
                   'e.g. "You\'ve never seen a fish that fights with snot."'),
    "you_body": ('Put the VIEWER inside the fact, using "you" or "your". '
                 'e.g. "Your brain deletes a tenth of everything you see."'),
    "secret": ('Reveal something hidden that someone keeps quiet, naming who and what. '
               'e.g. "Casinos hide every clock so you lose track of time."'),
    "contradiction": ('State something everyone believes, then flip it in the same breath. '
                      'e.g. "Goldfish don\'t have three-second memories. They remember for months."'),
    "danger_warning": ('Warn the viewer about one real, harmless-looking creature, plant or place, naming it and its danger. '
                       'e.g. "Never pick up this pretty little cone snail." (fear + curiosity: the pattern of this '
                       'week\'s viral nature Shorts; replaces spec_paradox, our weakest style at ~33% viewed)'),
    "daily_habit": ('Start from something the viewer does every day, then reveal the hidden danger or secret. '
                    'e.g. "That crust in your eyes every morning is a bacteria graveyard."'),
}


PLACES_FORMAT = ("FORMAT: \"Unreal Places\": exactly 3 real places on Earth that look fake, one surprising fact "
                 "each. The HOOK must state the single most shocking place concretely (e.g. \"There's a lake in Australia "
                 "that is naturally bubblegum pink.\"), never a vague line like \"These look fake.\". Say \"Number one\", \"Number two\", \"Number three\". "
                 "The \"cta\" is exactly \"So, which one of these would you visit?\" (no names, no numbers) and "
                 "\"question\" is the same question. Name places simply (\"Lonar Lake in India\"), never "
                 "hard-to-pronounce regional or state names. \"labels\" must hold the place name and "
                 "country (e.g. \"LAKE HILLIER, AUSTRALIA\") on the line where each place is introduced.")

PROMPT = """You write viral, 100% factually accurate YouTube Shorts / Reels scripts for a curiosity
channel. Niche: {niche}
Pick a TRULY little-known, jaw-dropping topic most people have never heard of (not the usual
"octopus has 3 hearts" style facts). It must NOT repeat any of these past topics, and never pick the same main SUBJECT (the same animal, plant, place,
object or natural phenomenon) as any of them, even with different wording: {recent}
{format}
{theme_rule}
Never reuse or closely copy any of these recent hooks: {hooks}

Structure (proven by this week's viral shorts):
STYLE = viral 3D-explainer reels: explain HOW something works, step by step, like a mini documentary - and make it
FUN to watch (owner's wish, Dec 8): a playful, witty storyteller full of wonder, never a lecture.
- "hook": the first line, max 10 words (it must be spoken in under 3 seconds). It must NAME the subject and state the one impossible-sounding
  fact concretely, so it makes sense with the sound off. Our best hooks: "These trees swallow solid gold
  particles straight from the ground." / "The loneliest whale sings at a pitch no other whale can hear."
  Our worst hooks (most people swiped away): "These look fake." / "Water shouldn't do this." /
  "Nature built these, not people." / "Real or fake? ..." - vague, no subject, no fact. Never write hooks
  like those. Never start with "Did you know", "In this video", "Real or fake" or "Number three".
- "body": 3 to 5 short sentences (under 14 words each) forming a cause-and-effect chain: "They did X.
  Then Y. So Z. And when..., ...". Simple everyday metaphors ("your body is made of tiny bags of water").
  Concrete numbers. A twist near the end ("But a little frog in Alaska freezes like this every winter...").
  Write it the way a person TALKS when explaining to a friend, not like an article being read out:
  speak to "you", use spoken connectors ("Now here's the thing.", "So what happens?", "And this is the
  crazy part.", "Think of it like..."), mix very short punchy sentences with medium ones, use contractions
  (it's, they're, you'd). At most one exclamation mark, no "..." pauses, no questions asking viewers to comment.
- Make it FUNNY: include ONE clever joke or cheeky aside that is still 100% true - a funny nickname for the
  animal or thing ("nature's tiny vampire"), a ridiculous-but-true comparison ("basically a living Swiss Army
  knife", "faster than you can say oops"), or a playful reaction ("Yes, really."). Kind, family-friendly, never
  silly enough to break the wonder; the fact still comes first.
  Only verified facts; hedge with "scientists think" when not certain. No medical/financial advice.
- Pay off fast: the hook IS the fact, and the 1st body sentence already explains it; save one extra twist for the end.
  Cut every word that does not add a new fact. No warm-up, no "imagine", no "let me explain".
- OPEN LOOP (Dec 9 study of viral nature Shorts): the 2nd body sentence must promise a bigger surprise still to
  come ("But that's not even the strangest part.", "And the scariest bit comes last."), and the last body line or
  "cta" must deliver it. Pack one concrete number into most sentences (sizes, speeds, ages, depths).
- "cta": one short, satisfying final line that wraps up the story (a last surprising detail or a punchy
  conclusion). No "follow", no "comment" - that part is added automatically after it.
- Total spoken length 55 to 75 words (about 20 to 28 seconds). Shorts of 11-30 seconds get the most views;
  every extra second loses viewers.
- "title": catchy, under 60 characters, no hashtags.
- "caption": 1-2 sentence social caption with 1 emoji, written in our own words (never copy or closely
  paraphrase a sentence from a source) and phrased differently every time - no stock openers or endings.
- "hashtags": 6 relevant hashtags starting with #, chosen for THIS video (its subject, place, behaviour),
  ordered from the most searched topic tag (like #animals, #ocean, #space) to the most specific.
  Never generic trend-bait tags (#fyp, #viral, #trending, #foryou) and never the same set as a stock template.
- "keywords": 3 simple stock-footage search terms (e.g. "ocean", "octopus underwater").
- "theme": one of space, ocean, nature, history, body, science, animals, places, tech, mind, dark, money, love,
  whatif, survival, food
  ("tech" = HOW a machine / aircraft / vehicle / weapon / engine / building really works inside;
  "mind" = psychology: how the brain gets tricked, persuasion, manipulation tactics, body language, habits;
  "dark" = dark history: disasters, cults, famous heists, cold cases, prison escapes, cover-ups;
  "money" = how casinos, supermarkets, airlines, scams and big brands quietly make you spend;
  "love" = the science of attraction and relationships for women AND men: what people notice first, the
  body-language signs someone likes you, why we fall for certain people, the psychology of first dates and
  why couples fight - backed by studies, never stereotypes, never sexual, never "how to manipulate" anyone;
  "whatif" = science what-if scenarios told step by step ("What if the Moon disappeared tonight?");
  "survival" = what really happens to your body in extreme situations and what actually keeps people alive
  (only well-established safety facts);
  "food" = how everyday foods are really made, food origins and food-industry secrets).
- "wiki": 2 or 3 exact English Wikipedia article titles about the subject(s) (used to find real photos).
- "animal": the creature's plain common English name, 1-2 words, as stock-footage sites tag it (e.g. "moray eel",
  "jellyfish", "isopod"); "" if the subject is not an animal.
- "visuals": one short stock-footage search phrase for EACH spoken line (hook, each body sentence, cta), same order.
- "emojis": one fitting emoji for EACH spoken line, same order.
- "art": for EACH spoken line, a vivid description of ONE 3D-animation shot that shows exactly what the
  line says (subject, action, camera angle, setting; e.g. "tweezers pulling an antenna off a moth and
  placing it on a green circuit board, macro close-up"). No text in the picture. Same order.
  The FIRST shot (the hook) decides if people stop scrolling (Dec 16: 81% swipe away in the first seconds):
  make it the most dramatic, scariest moment of the whole story - an extreme close-up of the creature IN ACTION
  (jaws open, striking, latching on, eyes staring into the camera), never a calm wide or establishing shot.
  "visuals"[0] likewise: the creature's most dramatic action, close-up.
- "facts": for EACH spoken line, a tiny on-screen fact box with a concrete number or spec, max 5 words
  (e.g. "Core: about 1,277 °C", "Turret turns 110° each way", "Top speed: 3,500 km/h"), or "" when the
  line has no hard fact. Use it on about half of the lines. Same order.
- "labels": for EACH spoken line, a short on-screen label in CAPS (a place, person or thing name, max 4 words)
  or "" when the line needs none. Same order.
- "thumb": 2 to 4 shocking words for the thumbnail in CAPS that make people stop scrolling,
  e.g. "IT BREATHES OXYGEN?!" or "NOBODY SURVIVED THIS". Never just repeat the title.
- "question": one interesting question shown at the end of the video so viewers comment. Make it a
  BINARY choice about THIS topic that people can answer with one word, like a poll (this gets the most
  comments): e.g. "Would you swim in this lake?", "Fingers or water - how did you clean it today?",
  "Genius or crazy?", "Which would scare you more?". Vary the form every time (do not end every question
  with "yes or no"). Max 12 words, no hashtags, no emojis.
- "confidence": "high" only if EVERY fact is well documented; otherwise "medium" or "low".
- "doubts": the facts you are not fully sure about (empty list if none).
{viewer}{insights}
Reply with JSON only:
{{"title":"","hook":"","body":["",""],"cta":"","caption":"","hashtags":[],"keywords":[],"theme":"","wiki":[],"animal":"","visuals":[],"emojis":[],"art":[],"facts":[],"labels":[],"thumb":"","question":"","confidence":"high","doubts":[]}}"""


from .banned import banned  # shared banned-animal rule (owner, 26 Dec)

def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:50]


def gemini_json(cfg, prompt, temperature=1.0, paid_backup=False):
    """Ask Gemini for a JSON answer (tries several free models). Returns dict or None.
    paid_backup=True: when Google's free quota is used up, ask the same Gemini model through fal.ai instead
    (about $0.005 a call - used only by the realistic Shorts, which must never stop for a free quota)."""
    key = cfg.get("gemini_api_key", "").strip()
    if not key:
        return _fal_json(prompt, temperature) if paid_backup else None
    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": temperature, "responseMimeType": "application/json"},
    }).encode()
    import time
    for attempt in range(2):
        for model in _models(key):
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
            try:
                req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=180) as r:
                    resp = json.loads(r.read())
                text = resp["candidates"][0]["content"]["parts"][0]["text"]
                text = text.strip().removeprefix("```json").removesuffix("```").strip()
                out = json.loads(text)
                out["_model"] = model
                return out
            except Exception as e:  # timeouts, busy (503), retired model (404) -> try the next one
                log(f"Gemini ({model}) failed: {e}")
        if paid_backup:  # Dec 15: the free quota ran out mid-day and a realistic Short failed - no waiting
            break
        time.sleep(20)  # Google busy? wait a moment and go round once more
    return _fal_json(prompt, temperature) if paid_backup else None


def _fal_json(prompt, temperature):
    """The same Gemini Flash, paid through fal.ai's OpenRouter (FAL_KEY). Returns dict or None."""
    import os
    if not os.environ.get("FAL_KEY"):
        return None
    from .anim_sample import _fal
    for model in ("google/gemini-3.8-flash", "google/gemini-3.8-flash"):  # one retry: OpenRouter is sometimes busy
        try:
            res = _fal("openrouter/router", {"prompt": prompt + "\n\nReply with the JSON only, no other text.",
                                             "model": model, "temperature": temperature, "reasoning": True,
                                             "max_tokens": 16000}, timeout=600)
            txt = str(res.get("output", "")).strip().removeprefix("```json").removesuffix("```").strip()
            i, j = txt.find("{"), txt.rfind("}")
            out = json.loads(txt[i:j + 1])
            out["_model"] = "fal:" + model
            log(f"Gemini via fal.ai ({model}) answered (${float((res.get('usage') or {}).get('cost') or 0):.4f})")
            return out
        except Exception as e:
            log(f"Gemini via fal.ai ({model}) failed: {str(e)[:200]}")
    return None


_MODELS = None


def _models(key):
    """Google retires model names over time, so ask which "flash" models this key can use right now."""
    global _MODELS
    if _MODELS is None:
        found = []
        try:
            with urllib.request.urlopen(f"https://generativelanguage.googleapis.com/v1beta/models?key={key}&pageSize=200",
                                        timeout=30) as r:
                for m in json.loads(r.read()).get("models", []):
                    name = m.get("name", "").split("/")[-1]
                    if ("flash" in name and "generateContent" in m.get("supportedGenerationMethods", [])
                            and not any(x in name for x in ("image", "tts", "audio", "live", "thinking", "exp"))):
                        found.append(name)
        except Exception as e:
            log(f"Gemini model list failed: {e}")
        # newest first: stable "-latest" aliases, then highest version numbers, "lite" last
        found.sort(key=lambda n: ("lite" in n, "latest" not in n, "preview" in n, [-int(x) for x in re.findall(r"\d+", n)]))
        _MODELS = list(dict.fromkeys([*found[:4], *GEMINI_MODELS]))
        log(f"Gemini models to try: {', '.join(_MODELS)}")
    return _MODELS


def _norm_hook(h):
    return " ".join(re.findall(r"[a-z0-9']+", (h or "").lower())[:6])


# words that say nothing about WHAT a video is about (ignored when checking for repeat topics)
_GENERIC = set("""the that this with from into your you are was were what when where which while about after again
also always animal animals another because before being both could does doing every first have just know like
made make makes many more most much never only other over real really same secret secrets hidden some such than them
then there these they thing things those through under very world worlds why how who will would ever actually
truth true fact facts strange weird weirdest mystery mysteries science inside earth planet people human humans body
here away until without""".split())


def _keywords(title):
    out = set()
    for w in re.findall(r"[a-z]+", (title or "").lower()):
        if len(w) < 4 or w in _GENERIC:
            continue
        for suf in ("ing", "es", "s"):
            if w.endswith(suf) and len(w) - len(suf) >= 4:
                w = w[: -len(suf)]
                break
        out.add(w)
    return out


def _too_close(title, used_titles):
    """The old title this new one basically repeats (2+ shared subject words), or None."""
    k = _keywords(title)
    for t in used_titles:
        if len(k & _keywords(t)) >= 2:
            return t
    return None


def _plan(used):
    """Decide series/format for the next video from what was made before."""
    last_theme = used[-1].get("theme") if used else None
    last_format = used[-1].get("format") if used else None
    since_places = next((i for i, u in enumerate(reversed(used)) if u.get("theme") == "places"), len(used))
    want_places = False  # Unreal Places paused: our worst series on YouTube (6-24% stayed to watch, Nov 16 data)
    since_tech = next((i for i, u in enumerate(reversed(used)) if u.get("theme") == "tech"), len(used))
    _plan.want_tech = False  # Nov 27 niche lock: only animals, ocean, nature, space (machines held 11-19%)
    since_grown = next((i for i, u in enumerate(reversed(used)) if u.get("theme") in GROWNUP), len(used))
    _plan.want_grownup = False  # Nov 27 niche lock: Mind/Dark/Love got 0-30 views (Nov 25 data)
    fmt = "places" if want_places else random.choice(["standard", "standard", "standard", "myth"])  # one-subject stories hold viewers best
    return want_places, fmt, last_theme


# ---- Track A, Week 1 (owner, Dec 29): experiment X3-9 "show every line" ----
# BOTH arms always get the accuracy rules (accuracy is mandatory, never the variable). Only the TEST arm gets the
# show-every-line rules. Arms alternate per video so each day and each posting slot get both arms equally:
# arm = test when (day number + this video's number today) is even. English fact Shorts from the writer only
# (not the script bank, not Hindi-only, not animal stories, not places). Stops by itself after X39_MAX per arm.
ACCURACY_RULES = """
- ACCURACY OF PICTURES (always): planets, anatomy and maps must be described exactly as they really are (e.g. Venus is a
  smooth pale cloud-covered ball with no continents; an octopus has no bones). Never show an Earth-like planet for
  another planet, a different species for the named animal, or a different place for the named place."""
SHOW_RULES = """
- SHOW EVERY LINE (experiment): each "art" and "visuals" entry must show exactly what its own line SAYS happens, with
  the subject visible and doing it. The second shot must continue the hook's action, so the viewer sees the promise
  being kept. If a line explains something nobody can film (heat, a process inside a body, a number), describe a
  simple labelled diagram shot instead (e.g. "clean labelled cutaway diagram of the claw, arrow to the bubble, label
  4,700 degrees"). Never a generic landscape, never a calm establishing shot, never a different animal or object."""
X39_ID, X39_START, X39_MAX = "X3-9", "2026-12-30", 12


def _x39_arm(cfg, used, want_places, fmt):
    """'test' / 'control' for experiment X3-9, or None when this video is not part of it."""
    if (cfg.get("x39") is False or cfg.get("_hindi_only") or cfg.get("_story") or want_places or fmt == "story"
            or dt.date.today().isoformat() < X39_START):
        return None
    done = [u for u in used if (u.get("exp") or {}).get("id") == X39_ID]
    if sum(1 for u in done if u["exp"]["arm"] == "test") >= X39_MAX and \
            sum(1 for u in done if u["exp"]["arm"] == "control") >= X39_MAX:
        return None  # experiment complete: both arms full
    today = dt.date.today().isoformat()
    n_today = sum(1 for u in used if u.get("date") == today and (u.get("exp") or {}).get("id") == X39_ID)
    arm = "test" if (dt.date.today().toordinal() + n_today) % 2 == 0 else "control"
    if sum(1 for u in done if u["exp"]["arm"] == arm) >= X39_MAX:
        arm = "control" if arm == "test" else "test"
    return arm


def _gemini(cfg, used, want_places, fmt, last_theme):
    recent_titles = [u["title"] for u in used][-120:]
    cutoff = (dt.date.today() - dt.timedelta(days=30)).isoformat()
    hooks = [u["hook"] for u in used if u.get("hook") and u.get("date", "") >= cutoff][-60:]
    if want_places:
        theme_rule = 'The "theme" MUST be "places".'
    elif getattr(_plan, "want_tech", False):
        theme_rule = ('The "theme" MUST be "tech": explain how one impressive machine, aircraft, vehicle, weapon '
                      'system, engine or structure works inside, step by step (series "How It Works").')
    elif getattr(_plan, "want_grownup", False):
        theme_rule = ('The "theme" MUST be one of "mind", "dark", "money" or "love" (pick the one with the most gripping '
                      'topic). Make it something ADULTS would stop scrolling for: the hidden psychology, the shocking '
                      'true story, the trick being played on them. Keep it factual and respectful: no gore, no sexual '
                      'content, no graphic violence, no naming private people, nothing that teaches crime or scams - '
                      'explain how they work so viewers can spot them.')
    elif False:  # Nov 27 niche lock: What If / Survival / Food paused for the 90-day test
        theme_rule = ('The "theme" MUST be one of "whatif", "survival" or "food" (pick the most gripping topic, '
                      'and not "' + str(last_theme) + '").')
    else:  # Dec 16 data (owner OK'd): creepy animals win (tongue parasite 932, submarine shark 393, invisible animal 265,
        # face-pore mites 195), space/plants/places flop (Saturn 7, coldest place 4, singing dunes 4, storm 0)
        theme_rule = ('The "theme" MUST be "animals" or "ocean"'
                      + (f' (prefer the other one than "{last_theme}")' if last_theme in ("animals", "ocean") else '')
                      + '. Pick ONE real creature that is CREEPY, DANGEROUS or GROSS in a fascinating way: a parasite, '
                      'a predator\'s hunting trick, venom, a deep-sea monster, a bizarre body weapon, a creature living on '
                      'or inside people (like "The Parasite That Replaced a Fish\'s Tongue", "The Tiny Shark That Bites '
                      'Submarines", "The Mites Living in Your Face"). Never space, planets, weather, plants, rocks or '
                      'places. Never a list of several things.')
    if fmt == "story":  # animal drama for the Hindi channel test (Dec 8)
        theme_rule = ('The "theme" MUST be "animals". Pick an animal story with real suspense that Indian viewers would '
                      'love (an Indian animal about 1 time in 2: tiger, leopard, king cobra, mongoose, monitor lizard, '
                      'crocodile, elephant, langur, peacock, eagle).')
    viewer = ""
    vq = read_json(QUESTIONS_FILE, [])
    if vq and random.random() < 0.35 and not want_places:
        q = random.choice(vq[-15:])
        viewer = f'\nA viewer asked: "{q["text"][:160]}". If it makes a great, verifiable video, answer it.\n'
    if not want_places and random.random() < cfg.get("india_topic_chance", 0.5):  # Nov 30: feeds Kya Sach Hai? (1 in 2 since Dec 9: India topics won both channels)
        theme_rule += (' This time pick a subject Indian viewers know or can relate to: an animal, plant, place or '
                       'natural wonder found in India (or one famous there), still explained for a global audience.')
    done = {u.get("requested") for u in used if u.get("requested")}
    tq = [t for t in read_json(HI_TOPIC_QUEUE if cfg.get("_hindi_only") else TOPIC_QUEUE, []) if isinstance(t, dict) and t.get("topic") and t["topic"] not in done]
    _gemini.requested = None
    if cfg.get("_want_footage") and fmt != "story":  # Dec 16: a real-footage Short needs an animal stock sites have filmed
        theme_rule += (' This video uses REAL wildlife footage, so pick a creepy creature that is COMMONLY FILMED and easy '
                       'to find in stock video (e.g. shark, moray eel, octopus, jellyfish, snake, spider, scorpion, '
                       'crocodile, piranha, praying mantis, wasp, leech, vulture, hyena, komodo dragon) - never a rare '
                       'species, and give "animal" as its plain common name.')
    if tq and not want_places and fmt != "story" and not cfg.get("_want_footage"):
        _gemini.requested = tq[0]["topic"]
        viewer = (f'\nTHIS VIDEO MUST BE ABOUT: {tq[0]["topic"]}. {tq[0].get("why", "")}\n')
        theme_rule = 'The "theme" MUST be whichever of "animals", "ocean", "nature" or "space" fits this topic best.'
        log(f"  requested topic: {tq[0]['topic'][:80]}")
    last_style = next((u.get("hook_style") for u in reversed(used) if u.get("hook_style")), None)
    style = random.choice([k for k in HOOK_STYLES if k != last_style])
    if not want_places:
        theme_rule += (f'\nHOOK STYLE for this video ("{style}"): {HOOK_STYLES[style]} '
                       '(If the theme is "whatif", a concrete "What if..." hook is fine instead.)')
    _gemini.style = style
    prompt = PROMPT.format(niche=cfg.get("niche", "facts"), recent="; ".join(recent_titles) or "none",
                           format=PLACES_FORMAT if want_places else FORMATS[fmt], theme_rule=theme_rule,
                           hooks="; ".join(hooks) or "none", viewer=viewer, insights=cfg.get("_insights", ""))
    prompt += ACCURACY_RULES
    _gemini.arm = _x39_arm(cfg, used, want_places, fmt)
    if _gemini.arm == "test":
        prompt += SHOW_RULES
    if fmt == "story":
        prompt = prompt.replace("- Total spoken length 55 to 75 words", "- (ANIMAL STORY: total spoken length 110 to 135 words, 45-55 seconds - ignore 55 to 75 words")
    recent_hooks = {_norm_hook(h) for h in hooks}
    for attempt in range(3):
        s = gemini_json(cfg, prompt)
        if not s or not s.get("hook") or not s.get("body"):
            continue
        old = _too_close(s.get("title", ""), [u.get("title", "") for u in used])
        if old:
            log(f"  topic too close to an old video ('{old}') - " + ("asking again" if attempt == 0 else "using the script bank"))
            continue
        if _norm_hook(s["hook"]) in recent_hooks and attempt == 0:
            log("  hook was too similar to a recent one - asking again")
            continue
        if (not want_places and not getattr(_plan, "want_tech", False) and not getattr(_plan, "want_grownup", False)
                and not _gemini.requested and fmt != "story" and s.get("theme") in (last_theme, "places") and attempt == 0):
            log("  same series as last video - asking again")
            continue
        if not _fact_check(cfg, s):
            continue
        s["source"] = f"gemini:{s.pop('_model', '')}"
        if _gemini.requested:  # remembered in used_scripts.json, so each requested topic is made once
            s["requested"] = _gemini.requested
        s["hook_style"] = "places" if want_places else style
        if _gemini.arm:
            s["exp"] = {"id": X39_ID, "arm": _gemini.arm}
            log(f"  experiment {X39_ID}: {_gemini.arm} arm")
        return s
    return None


FACT_PROMPT = """You are a strict fact-checker for a science facts channel. Below are SOURCE extracts from
Wikipedia and the numbered LINES of a short video script. For EACH line decide whether every factual claim in it
(numbers, names, dates, superlatives like "only", "first", "largest", "never", and cause and effect) is supported
by the SOURCE, or is basic, uncontroversial knowledge any encyclopedia would confirm. Connecting phrases
("Here's the crazy part"), questions and harmless comparisons count as supported. Be strict with numbers and
superlatives: a number that differs from the source, or an exaggeration, is NOT supported. A claim the source makes
about a DIFFERENT animal, ancestor, person or place (e.g. the source says a descendant did it, not this one) is NOT
supported. Short on-screen texts (e.g. "10 FOOT NECKS") are checked the same way - every number must match the source.
The LAST line is the video TITLE: check it the same way.
For every line that is NOT supported, also write "fix": the same line rewritten so it IS fully supported by the
SOURCE - keep the same subject, the same short punchy spoken style and about the same length, correct the number
or tone down the exaggeration (e.g. "every fig has a dead wasp inside" -> "many wild figs hide a dead wasp inside").
Use "fix": "" only when the line cannot be saved.
Reply JSON only, one entry per line with the same numbering:
{{"lines":[{{"i":0,"ok":true,"why":"","fix":""}}]}}

SOURCE:
{src}

LINES:
{lines}"""


def _wiki_text(titles, limit=12000):
    """Plain text of up to 3 English Wikipedia articles (the independent source for the fact-check)."""
    out = []
    for t in titles[:3]:
        q = urllib.parse.urlencode({"action": "query", "format": "json", "formatversion": "2", "redirects": "1",
                                    "prop": "extracts", "explaintext": "1", "titles": t})
        try:
            req = urllib.request.Request(f"https://en.wikipedia.org/w/api.php?{q}", headers={
                "User-Agent": "FacelessVideoFactory/2.0 (personal hobby project; python urllib)"})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.loads(r.read())
            for p in data.get("query", {}).get("pages", []):
                txt = (p.get("extract") or "").strip()
                if txt:
                    out.append(f"== {p.get('title')} ==\n{txt[:limit]}")
        except Exception as e:
            log(f"  fact-check: could not read Wikipedia '{t}': {e}")
    return "\n\n".join(out)


def _fact_check(cfg, s, paid_backup=False, src_limit=12000):
    """Independent check (Nov 27): every spoken claim AND the title must be backed by the Wikipedia articles the
    script names. Unsupported lines are corrected by the checker (Nov 30: rejecting whole topics drained the backup
    bank); a line that cannot be corrected is cut, and an uncorrectable hook, ending or title rejects the topic."""
    src = _wiki_text([str(t) for t in (s.get("wiki") or []) if t], limit=src_limit)
    if len(src) < 500:
        log("  fact-check: no Wikipedia source found for this topic - trying another topic")
        return False
    extra = [str(x) for x in (s.get("extra") or [])]  # on-screen texts (e.g. the realistic Shorts' hook), checked too
    lines = [s["hook"], *s["body"], s["cta"], s.get("title", "")]
    n = len(lines)  # spoken lines are 0..n-2, the title is n-1
    allx = [*lines[:-1], *extra, lines[-1]]  # the title stays LAST (the prompt says so)
    res = gemini_json(cfg, FACT_PROMPT.format(src=src[:max(30000, src_limit * 3)],
                                              lines="\n".join(f"{i}. {x}" for i, x in enumerate(allx))),
                      temperature=0.1, paid_backup=paid_backup)
    rows = res.get("lines") if isinstance(res, dict) else None
    if extra and isinstance(rows, list):  # map the checker's numbers back: extras sit between the ending and the title
        ne, keep = len(extra), []
        for x in rows:
            try:
                i = int(x.get("i"))
            except (TypeError, ValueError, AttributeError):
                continue
            if n - 1 <= i < n - 1 + ne:
                k = i - (n - 1)
                if x.get("ok") is False:
                    fix = str(x.get("fix") or "").strip()
                    if not fix:
                        log(f"  fact-check: on-screen text '{extra[k]}' not supported ({x.get('why', '')}) - rejected")
                        return False
                    log(f"  fact-check: corrected on-screen text '{extra[k]}' -> '{fix}'")
                    s["extra"][k] = fix
                continue
            keep.append(dict(x, i=n - 1 if i == n - 1 + ne else i))
        res = {"lines": keep}
    rows = res.get("lines") if isinstance(res, dict) else None
    if not isinstance(rows, list):
        log("  fact-check: the checker did not answer - the video will wait for the owner's approval")
        s["confidence"] = "medium"
        s["doubts"] = [*(s.get("doubts") or []), "automatic fact-check could not run"]
        return True
    bad = {}
    for x in rows:
        try:
            if isinstance(x, dict) and x.get("ok") is False:
                bad[int(x.get("i"))] = (str(x.get("why", ""))[:120], str(x.get("fix") or "").strip())
        except (TypeError, ValueError):
            pass
    fixed, drop = 0, []
    for i, (why, fix) in sorted(bad.items()):
        if not 0 <= i < n:
            continue
        if fix:
            log(f"  fact-check: corrected '{lines[i][:70]}' -> '{fix[:70]}' ({why})")
            if i == 0:
                s["hook"] = fix
            elif i == n - 2:
                s["cta"] = fix
            elif i == n - 1:
                s["title"] = fix
            else:
                s["body"][i - 1] = fix
            fixed += 1
        elif i in (0, n - 2, n - 1):
            log(f"  fact-check: {'hook' if i == 0 else 'ending' if i == n - 2 else 'title'} not supported ({why}) - trying another topic")
            return False
        else:
            drop.append(i)
    if len(s["body"]) - len(drop) < 3:
        log(f"  fact-check: {len(drop)} unsupported lines - trying another topic")
        return False
    per_line = [k for k in ("emojis", "visuals", "labels", "art", "facts") if isinstance(s.get(k), list) and len(s[k]) == n - 1]
    for i in reversed(drop):
        log(f"  fact-check: cut an unsupported line: {lines[i][:80]} ({bad[i][0]})")
        del s["body"][i - 1]
        for k in per_line:
            del s[k][i]
    s["fact_checked"] = True
    log(f"  fact-check passed ({n - len(bad)} of {n} lines confirmed, {fixed} corrected, {len(drop)} cut)")
    return True


def next_script(cfg):
    used = read_json(USED, [])
    used_ids = {u["id"] for u in used}
    want_places, fmt, last_theme = _plan(used)
    if cfg.get("_story"):  # Hindi animal-story test: never a bank script or a places episode
        want_places, fmt = False, "story"
    bank = read_json(BANK, [])

    script = None
    if want_places:  # hand-written Unreal Places episodes go first, in order
        queued = [s for s in bank if s.get("theme") == "places" and s["id"] not in used_ids]
        if queued:
            script = dict(sorted(queued, key=lambda s: s.get("episode", 99))[0])
            script["source"] = "bank:unreal-places"
    if script is None:
        script = _gemini(cfg, used, want_places, fmt, last_theme)
    if script is not None and banned(script):  # owner rule (26 Dec): never a pig / guinea pig video
        log(f"Script '{script.get('title')}' has a banned animal - dropped, using the bank instead")
        script = None
    if script is None:
        bank = [s for s in bank if not banned(s)]
        fresh = [s for s in bank if s["id"] not in used_ids and s.get("theme") != last_theme
                 and (s.get("theme") == "places") == want_places]
        fresh = ([s for s in fresh if s.get("theme") in ("animals", "ocean")]  # Dec 16: creepy animals win
                 or [s for s in fresh if s.get("theme") in ("nature", "animals", "ocean", "space")] or fresh)  # niche lock
        used_titles = [u.get("title", "") for u in used]
        fresh = [s for s in fresh if not _too_close(s.get("title", ""), used_titles)] or fresh  # no repeat of a Gemini topic
        seen = {t.strip().lower() for t in used_titles}  # Dec 2: "Rains Glass Sideways" was made twice on Nov 28
        fresh = ([s for s in fresh if s.get("title", "").strip().lower() not in seen]
                 or [s for s in bank if s["id"] not in used_ids and s.get("title", "").strip().lower() not in seen]
                 or fresh)  # never re-make a title we already posted
        fresh = fresh or [s for s in bank if s["id"] not in used_ids] or bank
        if not [s for s in bank if s["id"] not in used_ids]:
            log("Script bank is used up - starting over. Add a free Gemini key for unlimited new scripts.")
        script = dict(random.choice(fresh))
        script["source"] = "bank"

    script.setdefault("id", _slug(script["title"]))
    if script["id"] in used_ids and not script["source"].startswith("bank"):
        script["id"] += f"-{random.randint(100, 999)}"
    theme = script.get("theme") if script.get("theme") in SERIES else "science"
    script["theme"] = theme
    script["format"] = "places" if theme == "places" else fmt
    number = 1 + sum(1 for u in used if u.get("theme") == theme)
    script["series"] = SERIES[theme]
    script["series_tag"] = f"{SERIES[theme]} Ep {number}" if theme == "places" else f"{SERIES[theme]} #{number}"
    if not script.get("question"):
        script["question"] = random.choice(QUESTIONS)
    # recurring catchphrase on most videos (before the looping last line)
    if theme != "places" and random.random() < cfg.get("catchphrase_chance", 0) and CATCHPHRASE not in script["body"]:
        n = len(script["body"]) + 1  # per-line lists are [hook, *body, cta]; insert before the cta
        script["body"] = [*script["body"], CATCHPHRASE]
        for k, filler in (("emojis", "🤫"), ("visuals", ""), ("labels", ""), ("art", ""), ("facts", "")):
            if script.get(k):
                script[k] = [*script[k][:n], filler, *script[k][n:]]
    _trim(script)
    # "Which one: 1, 2 or 3?" sounds unclear - ask it as a plain question (no names, no numbers)
    if re.search(r"1, 2,? or 3", script.get("cta", "")):
        script["cta"] = "So, which one of these would you visit?"
        script["question"] = "Which one of these would you visit?"
    # the English voice stumbles over Indian state names - keep the pace by just saying "India"
    for k in ("hook", "cta"):
        script[k] = _easy_names(script.get(k, ""))
    script["body"] = [_easy_names(b) for b in script.get("body", [])]
    if cfg.get("spoken_outro", True):  # the narrator asks the question and asks for a like + follow
        if script.get("cta", "").strip().endswith("?"):  # the last line already IS the question
            script["question"] = script["question"] if not re.search(r"1, 2,? or 3", script["question"]) \
                else script["cta"]
            script["q_in_cta"] = True
            script["outro"] = ""
        else:
            q = script["question"].strip().rstrip(".")
            q = q if q.endswith("?") else q + "?"
            script["outro"] = q  # just the question: a short ending keeps people to the end (and comments)
    conf = str(script.get("confidence", "high")).lower()
    script["needs_check"] = conf != "high" or bool(script.get("doubts"))
    used.append({"id": script["id"], "title": script["title"], "theme": theme, "format": script["format"],
                 **({"requested": script["requested"]} if script.get("requested") else {}),
                 "hook_style": script.get("hook_style", ""),
                 "hook": script.get("hook", ""), "date": dt.date.today().isoformat(),
                 **({"exp": script["exp"]} if script.get("exp") else {})})
    write_json(USED, used)
    return script


MAX_WORDS = 85  # ~28 s of voice: Shorts of 11-30 s get the most views (Nov 2026 study of 108k Shorts)


def _trim(script):
    """Keep the video short: drop middle body lines (and their per-line extras) until it fits."""
    if script.get("theme") == "places" or script.get("format") == "story":
        return
    def words():
        return sum(len(x.split()) for x in [script["hook"], *script["body"], script["cta"]])
    while words() > MAX_WORDS and len(script["body"]) > 3:
        k = len(script["body"]) // 2  # keep the opening chain and the twist near the end
        script["body"] = script["body"][:k] + script["body"][k + 1:]
        for key in ("emojis", "visuals", "labels", "art", "facts"):
            lst = script.get(key)
            if isinstance(lst, list) and len(lst) > k + 1:
                script[key] = lst[:k + 1] + lst[k + 2:]
        log(f"  trimmed a line to keep the video short ({words()} words)")


HARD_NAMES = ("Andhra Pradesh|Arunachal Pradesh|Assam|Bihar|Chhattisgarh|Goa|Gujarat|Haryana|Himachal Pradesh|"
              "Jharkhand|Karnataka|Kerala|Madhya Pradesh|Maharashtra|Manipur|Meghalaya|Mizoram|Nagaland|Odisha|"
              "Punjab|Rajasthan|Sikkim|Tamil Nadu|Telangana|Tripura|Uttar Pradesh|Uttarakhand|West Bengal|"
              "Ladakh|Jammu and Kashmir|Andaman and Nicobar Islands")


def _easy_names(text):
    """'Lonar Lake in Maharashtra' -> 'Lonar Lake in India' (only for the English voice; labels keep the state)."""
    t = re.sub(rf"\b(in|from|of) ({HARD_NAMES})\b(, India)?", r"\1 India", text)
    return re.sub(r"\bin India,? India\b", "in India", t)


def spoken_text(script):
    return " ".join([script["hook"], *script["body"], script["cta"], *([script["outro"]] if script.get("outro") else [])])
