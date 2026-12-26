"""Our own captions (owner rule, 26 Dec 2026): post captions are written in OUR words, never copied from the
source text they are based on (Wikipedia extracts, documentary clip text).

copy_score() compares a caption with its source. If the caption reuses a run of 6+ words, or 35%+ of its 4-word
chunks appear in the source, own_words() asks Gemini ONCE (free tier, no paid backup) to rewrite it and checks
again. It never blocks a video: the last resort is a short caption built from our own title. Hashtags are kept."""
import re
from difflib import SequenceMatcher

from .common import log

RUN = 6        # this many consecutive words shared with the source = copied
SHARE = 0.35   # or this share of the caption's 4-word chunks found in the source


def _words(text):
    return re.findall(r"[a-z0-9']+", str(text).lower())


def copy_score(caption, source):
    """(longest shared run of words, share of 4-word chunks found in the source). Hashtags are ignored."""
    c = _words(re.sub(r"#\w+", " ", caption or ""))
    s = _words(source or "")
    if len(c) < 4 or not s:
        return 0, 0.0
    src4 = {tuple(s[i:i + 4]) for i in range(len(s) - 3)}
    grams = [tuple(c[i:i + 4]) for i in range(len(c) - 3)]
    share = sum(g in src4 for g in grams) / len(grams)
    run = SequenceMatcher(None, c, s, autojunk=False).find_longest_match(0, len(c), 0, len(s)).size
    return run, round(share, 2)


def is_copied(caption, source):
    run, share = copy_score(caption, source)
    return run >= RUN or share >= SHARE


def own_words(cfg, caption, source, title="", lang="en"):
    """The caption in our own words (unchanged when it already is)."""
    if not caption or not source or not is_copied(caption, source):
        return caption
    run, share = copy_score(caption, source)
    log(f"  caption reuses source wording ({run} words in a row, {share:.0%} shared) - rewriting it in our own words")
    tags = " ".join(re.findall(r"#\w+", caption))
    body = re.sub(r"\s*#\w+", "", caption).strip()
    new = ""
    try:
        from .writer import gemini_json
        r = gemini_json(cfg, (
            "Rewrite this social-media caption completely in your own words for our channel. Keep the same facts, "
            "questions and emojis, change the sentence structure, and do NOT reuse any 4 words in a row from the SOURCE. "
            + ("Write in Hindi using Roman letters (Hinglish). " if lang == "hi" else "")
            + 'Reply JSON only: {"caption": ""}\n\nCAPTION:\n' + body + "\n\nSOURCE:\n" + str(source)[:6000]),
            temperature=0.9)
        new = str((r or {}).get("caption") or "").strip() if isinstance(r, dict) else ""
    except Exception as e:
        log(f"  (caption rewrite failed: {str(e)[:80]})")
    if new and not is_copied(new, source):
        return (new + ("\n\n" + tags if tags else "")).strip()
    log("  caption still too close to the source - using a caption built from our own title")
    fb = (str(title).strip() or body.split(".")[0]).strip()
    return (fb + ("\n\n" + tags if tags else "")).strip()


# ---- our own hashtags (owner, 26 Dec 2026) ---------------------------------------------------------------
# Trend-bait tags that every channel copies onto every video say nothing about OUR video; they are dropped.
GENERIC = {"fyp", "foryou", "foryoupage", "fy", "viral", "viralvideo", "viralshorts", "trending", "trend",
           "explore", "explorepage", "reels", "reelsinstagram", "instagood", "tiktok", "xyzbca",
           "shorts", "short", "ytshorts", "youtubeshorts"}  # #shorts is added once, by the YouTube post itself
BRAND = {"en": "#HiddenFactsHQ", "hi": "#KyaSachHai"}


def _tag(text):
    """'purple frog' -> '#PurpleFrog' (letters and digits only)."""
    words = re.findall(r"[A-Za-z0-9]+", str(text or ""))
    return "#" + "".join(w[:1].upper() + w[1:] for w in words) if words else ""


def own_tags(tags, subject="", lang="en", n=6):
    """Our own hashtag set for THIS video: its subject tag, the writer's topic tags (most searched first), no copied
    trend-bait tags, no duplicates, and our channel's brand tag. Returns at most n tags."""
    out, seen = [], set()

    def add(t):
        t = "#" + re.sub(r"[^\w]", "", str(t).lstrip("#"))
        k = t[1:].lower()
        if len(k) >= 2 and k not in seen and k not in GENERIC:
            seen.add(k); out.append(t)
    for t in tags or []:
        add(t)
    subj = _tag(subject)
    if subj and subj[1:].lower() not in seen:
        out.insert(min(2, len(out)), subj); seen.add(subj[1:].lower())   # the video's own subject near the front
    brand = BRAND.get(lang, BRAND["en"])
    out = [t for t in out if t[1:].lower() != brand[1:].lower()][:max(n - 1, 1)]
    return out + [brand]
