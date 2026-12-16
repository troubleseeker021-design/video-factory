"""Real wildlife sound (owner, Dec 15): a quiet nature bed (forest, reef, savanna...) under the whole video plus real
animal sounds on the lines that talk about them - free CC0 sounds from Freesound (FREESOUND_API_KEY).
If Freesound has nothing or is down, the video is simply made without them (never fails because of sound)."""
import os
import subprocess
import urllib.parse

from .common import ffmpeg_exe, log

SR = 44100

# regular Shorts: which bed fits the title (first match wins); space / history topics get none
BEDS = [
    (("ocean", "sea ", "reef", "fish", "shark", "whale", "octopus", "jellyfish", "eel", "coral", "dolphin", "squid",
      "underwater", "deep sea"), "underwater ambience"),
    (("rainforest", "jungle", "amazon", "monkey", "frog", "parrot", "jaguar", "tiger", "snake", "chameleon"),
     "rainforest ambience"),
    (("desert", "sahara", "camel", "scorpion", "dune", "thar"), "desert wind ambience"),
    (("savanna", "lion", "elephant", "giraffe", "zebra", "hyena", "africa"), "savanna ambience"),
    (("arctic", "antarctic", "penguin", "polar", "ice", "glacier", "snow"), "arctic wind ambience"),
    (("river", "lake", "crocodile", "hippo", "swamp", "wetland"), "river swamp ambience"),
    (("forest", "tree", "bird", "owl", "woodpecker", "bear", "wolf", "deer", "fox", "insect", "bee", "ant ",
      "spider", "butterfly", "mushroom", "fungus", "plant", "animal"), "forest birds ambience"),
    (("volcano", "lava"), "volcano rumble"),
    (("rain", "storm", "thunder", "lightning"), "rain thunder ambience"),
]


GENERIC = {"ambience", "ambient", "sound", "sounds", "sfx", "background", "atmosphere", "noise", "the", "a", "of", "and"}
BANNED = ("starship", "spaceship", "space ship", "sci-fi", "scifi", "laser", "robot", "engine", "car ", "gun", "weapon",
          "explosion", "explode", "crash", "game", "ui ", "glitch", "synth", "alarm", "siren", "horror", "scream", "zombie",
          "monster", "alien", "music", "song", "voice", "speech", "talking", "traffic", "city", "machine", "electronic",
          # Dec 16: "Metal gate opening and closing" came back for "heavy thud impact" - no man-made objects at all
          "metal", "gate", "door", "glass", "plastic", "kitchen", "truck", "train", "keys", "furniture", "hammer",
          "box", "office", "chair", "table", "bottle", "cup", "drawer", "lock", "shop", "factory", "vehicle",
          # Dec 16: "FloorBang" and "Chip Eating" (a person eating crisps) were picked for a giraffe fight / browsing
          "floor", "chip", "crisp", "snack", "popcorn", "apple", "carrot", "human", "person", "man ", "woman", "girl",
          "boy", "kid", "foley", "studio", "indoor", "house", "room", "bang", "punch", "slap", "fist", "body hit")


def bed_for(text):
    t = f" {str(text).lower()} "
    for keys, q in BEDS:
        if any(k in t for k in keys):
            return q
    return None


def find(query, dmin=1, dmax=600, used=None, context=None):
    """A CC0 sound from Freesound; returns a local mp3 path or None. With context (what the video shows at that
    moment), an AI listener-by-description picks the sound that really fits, or none (owner, Dec 16)."""
    from . import media
    key = os.environ.get("FREESOUND_API_KEY", "").strip()
    if not key or not query:
        return None
    used = used if used is not None else set()
    qs = urllib.parse.urlencode({"query": str(query)[:60], "token": key, "page_size": 12, "sort": "rating_desc",
                                 "filter": f'license:"Creative Commons 0" duration:[{dmin} TO {dmax}]',
                                 "fields": "id,name,tags,description,previews,duration"})
    try:
        res = media._get_json(f"https://freesound.org/apiv2/search/text/?{qs}").get("results", [])
    except Exception as e:
        log(f"  freesound search failed for '{query}': {str(e)[:100]}")
        return None
    want = [w for w in str(query).lower().split() if w not in GENERIC]
    ok = []
    for r in res[:12]:
        url = (r.get("previews") or {}).get("preview-hq-mp3")
        if not url or r.get("id") in used:
            continue
        text = (str(r.get("name", "")) + " " + " ".join(r.get("tags") or [])).lower()
        # Dec 15: "savanna ambience" returned a sound called "Crashing Starship" - the sound must be about what we asked
        if any(b in text and b not in str(query).lower() for b in BANNED):
            continue
        if want and not any(w in text or w.rstrip("s") in text for w in want):
            continue
        ok.append(r)
    if context and ok:
        k = _judge(query, context, ok)
        if k is None:
            ok = ok[:1]
        elif k < 0:
            log(f"  sound: nothing fits '{query}' for this moment - left silent")
            return None
        else:
            ok = [ok[k]]
    for r in ok:
        url = (r.get("previews") or {}).get("preview-hq-mp3")
        try:
            path = media._download(url, ".mp3")
        except Exception:
            continue
        used.add(r.get("id"))
        log(f"  sound: '{r.get('name', '')[:50]}' for '{query}'")
        return path
    return None


def _judge(query, context, cands):
    """Reads the candidates' names, tags and descriptions and picks the one that sounds like what we SEE.
    Returns an index, -1 for 'none fits', or None when the judge is unavailable (about $0.002 a call)."""
    try:
        from .common import load_config
        from .writer import gemini_json
        rows = "\n".join(f"{i}. {r.get('name', '')} | tags: {', '.join((r.get('tags') or [])[:12])} | "
                         f"{str(r.get('description', ''))[:220]}" for i, r in enumerate(cands[:8]))
        ans = gemini_json(load_config(), (
            "You choose a REAL sound effect for a wildlife documentary Short.\n"
            f"What is on screen / said at that moment: \"{context}\"\nWe searched for: \"{query}\"\n"
            f"Candidates (from Freesound):\n{rows}\n"
            "Pick the ONE that was RECORDED OUTDOORS from real animals or nature and sounds like what the viewer sees at "
            "that moment (a real animal call, hooves on ground, wind in grass, leaves rustling, birds). Reject anything "
            "recorded indoors or made by people: foley, studio hits, floors, objects, food or snacks being eaten, man-made "
            "things (metal, doors, vehicles, tools), cartoon, sci-fi, music, human voices, or a different animal than "
            "shown. When in doubt answer -1 - silence is better than a wrong sound. "
            'If none truly fits, answer -1. Reply JSON only: {"pick": number, "why": "few words"}'),
            temperature=0.1, paid_backup=True)
        k = int(ans["pick"])
        return k if -1 <= k < len(cands[:8]) else None
    except Exception as e:
        log(f"  sound judge unavailable ({str(e)[:80]}) - using the best-matching name")
        return None


def _load(path):
    import numpy as np
    p = subprocess.run([ffmpeg_exe(), "-loglevel", "error", "-i", path, "-f", "s16le", "-ac", "2", "-ar", str(SR), "-"],
                       capture_output=True, timeout=300)
    return np.frombuffer(p.stdout, dtype=np.int16).reshape(-1, 2).astype(np.float32) / 32768.0


def track(total, bed_query, cues, path, bed_gain=0.3, cue_gain=0.65, cue_max=4.0, bed_context=None):
    """bed_query: nature bed under everything (looped, faded in/out). cues: [(time_s, search words)] - real animal
    sounds placed on those moments (max 4 s each, faded). Writes a wav and returns it, or None when nothing found."""
    import numpy as np
    import wave
    n = int((total + 0.5) * SR)
    out = np.zeros((n, 2), dtype=np.float32)
    got, used = 0, set()
    if bed_query:
        p = None
        for q in dict.fromkeys([bed_query, " ".join(str(bed_query).split()[:1]) + " ambience", "nature ambience",
                                "wind birds ambience"]):  # Dec 15: "savanna ambience" found nothing - no bed at all
            p = find(q, 15, 600, used, context=bed_context)
            if p:
                break
        if p:
            a = _load(p)
            if len(a) > SR:
                reps = int(np.ceil(n / len(a)))
                a = np.tile(a, (reps, 1))[:n]
                f = np.ones(n, dtype=np.float32)
                k, k2 = min(int(0.3 * SR), n // 4), min(int(0.2 * SR), n // 4)  # short fades: the loop stays seamless
                f[:k], f[-k2:] = np.linspace(0.3, 1, k), np.linspace(1, 0.3, k2)
                peak = float(np.abs(a).max()) or 1.0
                out += a / peak * bed_gain * f[:, None]
                got += 1
    for cue in cues:
        t, q = cue[0], cue[1]
        p = find(q, 0.5, 30, used, context=cue[2] if len(cue) > 2 else None)
        if not p:
            continue
        a = _load(p)[: int(cue_max * SR)]
        if len(a) < SR // 10:
            continue
        k = min(int(0.4 * SR), len(a) // 3)
        f = np.ones(len(a), dtype=np.float32)
        f[:int(0.03 * SR)] = np.linspace(0, 1, int(0.03 * SR))
        f[-k:] = np.linspace(1, 0, k)
        peak = float(np.abs(a).max()) or 1.0
        i = int(max(0.0, t) * SR)
        m = min(len(a), n - i)
        if m > 0:
            out[i:i + m] += (a[:m] / peak) * cue_gain * f[:m, None]
            got += 1
    if not got:
        return None
    peak = float(np.abs(out).max())
    if peak > 0.9:
        out *= 0.9 / peak
    pcm = (out * 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return path
