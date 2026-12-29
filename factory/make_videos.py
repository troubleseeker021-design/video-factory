"""The Factory Manager - runs every agent in order and drops finished videos
into output/review for your approval.

Usage:  python -m factory.make_videos [--count 3] [--no-voice]"""
import argparse
import datetime as dt
import os
import random
import shutil
import traceback

from .common import REVIEW, load_config, log, write_json
from . import writer, voice, music, media, render, thumbnail
from .diary import note


def _ig_tags(script, extra="#facts"):
    """Only 3 hashtags on Instagram (limit is 5): the 2 most popular topic tags + our brand tag (owner, 26 Dec)."""
    from .caption_guard import BRAND
    extra = BRAND["hi" if script.get("lang") == "hi" else "en"]
    seen, out = set(), []
    for h in script.get("hashtags", []):
        h = "#" + str(h).lstrip("#").strip()
        if len(h) > 1 and h.lower() not in seen and h.lower() != extra:
            seen.add(h.lower()); out.append(h)
    return " ".join(out[:2] + [extra])


def _own_caption(script, cfg):
    """Owner, 26 Dec: the caption in our own words, never copied from the Wikipedia articles behind the facts."""
    cap = script.get("caption", "")
    try:
        from .caption_guard import own_words
        src = writer._wiki_text(script.get("wiki") or [], limit=12000) if script.get("wiki") else ""
        return own_words(cfg, cap, src, script.get("title", ""), "hi" if script.get("lang") == "hi" else "en")
    except Exception as e:
        log(f"  (own-caption check skipped: {str(e)[:80]})")
        return cap


def build_post_pack(script, cfg):
    script["caption"] = _own_caption(script, cfg)
    try:  # owner, 26 Dec: our own hashtag set - the video's subject + topic tags + brand tag, no trend-bait copies
        from .caption_guard import own_tags
        script["hashtags"] = own_tags(script.get("hashtags", []), script.get("animal") or (script.get("keywords") or [""])[0],
                                      "hi" if script.get("lang") == "hi" else "en")
    except Exception as e:
        log(f"  (own-hashtags step skipped: {str(e)[:80]})")
    tags = " ".join(script.get("hashtags", []))
    credits = ("\n\nImage credits:\n" + "\n".join(script["_credits"])) if script.get("_credits") else ""
    series = script.get("series_tag", "")
    q = script.get("question", "")
    ask = f"\n\n👇 {q}" if q else ""
    yt_title = script["title"]
    if series and len(yt_title) + len(series) + 3 <= 90:
        yt_title = f"{yt_title} | {series}"
    return {
        "title": script["title"],
        "created": dt.datetime.now().isoformat(timespec="seconds"),
        "source": script.get("source"),
        "theme": script.get("theme", ""),
        "hook": script.get("hook", ""),
        "series": series,
        "question": q,
        "needs_check": bool(script.get("needs_check")),
        "doubts": script.get("doubts") or [],
        "format": script.get("format", ""),
        "hook_style": script.get("hook_style", ""),
        "visual_mode": script.get("visual_mode", "ai"),
        "youtube": {
            "title": (yt_title[:90] + " #shorts"),
            "description": f"{script['caption']}{ask}\n\n{tags} #shorts" + credits,
            "tags": [h.lstrip("#") for h in script.get("hashtags", [])] + ["shorts", "facts"],
        },
        "tiktok": f"{script['caption']} {tags}",
        # Instagram allows max 5 hashtags (Dec 2025); we use 3. Searchable title first: IG search reads captions.
        "instagram": f"{script['title']}\n\n{script['caption']}{ask}\n\n{_ig_tags(script)}",
        "facebook": (f"{series} 🔎 " if series else "") + f"{script['caption']}{ask}\n\n{tags}",
        "script": writer.spoken_text(script),
        "status": "review",
    }


def _has_footage(script):
    """Free check before choosing real footage: do the stock sites have at least 4 clips tagged with this animal?
    (Dec 16: the botfly sample found 0 of 12 - rare creepy creatures often have no stock footage at all.)"""
    from . import real_shorts
    animal = str(script.get("animal") or (script.get("keywords") or [""])[0]).strip().lower()
    if not animal:
        return False
    words = [w.rstrip("s") for w in animal.replace("-", " ").split() if len(w) > 2]
    word = " ".join(words)
    try:  # Dec 16: EVERY word of the name must be in the clip's tags ("bobbit worm" matched 15 plain earthworm clips)
        n = sum(1 for c in real_shorts._search(animal) if all(w in c.get("text", "") for w in words))
    except Exception:
        n = 0
    log(f"  real footage check: {n} stock clips tagged '{word}'" + ("" if n >= 4 else " - too few, AI pictures"))
    return n >= 4


def make_one(cfg, no_voice=False):
    want_real = random.random() < float(cfg.get("real_clips_chance", 0))
    script = writer.next_script(dict(cfg, _want_footage=True) if want_real else cfg)
    if want_real and script.get("theme") in ("animals", "ocean"):
        if _has_footage(script):  # Dec 16 test: real footage instead of AI pictures (see media._real_clips)
            script["visual_mode"] = "real"
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    vid_id = f"{stamp}-{script['id']}"[:70]
    work = os.path.join(REVIEW, vid_id)
    os.makedirs(work, exist_ok=True)
    log(f"Making: {script['title']}  [{script.get('source')}]")
    note("writer", f"Found a great topic: \"{script['title']}\"", hook=script.get("hook"))
    seed = random.randint(0, 10_000_000)
    text = writer.spoken_text(script)
    try:
        if no_voice:
            words, duration = voice.estimate_timings(text)
            wav = None
        else:
            wav = None
            gem = cfg.get("english_gemini_voice", "Charon")  # owner's pick from the Nov 27 voice audition (#5); "" = Microsoft
            if gem:
                try:
                    lines = [script["hook"], *script["body"], script["cta"], *([script["outro"]] if script.get("outro") else [])]
                    wav, vdur, words = voice.gemini_narrate(lines, cfg, work, gem, lang="English",
                                                            tempo=cfg.get("english_gemini_tempo", 1.0))  # natural speed (1.2x was too fast to follow, Nov 27)
                except Exception as e:
                    log(f"  Gemini voice failed ({str(e)[:160]}) - using the Microsoft voice instead")
                    wav = None
            if wav is None:
                wav, vdur, words = voice.narrate(text, cfg, work)
            duration = vdur + 0.8
            limit = cfg.get("max_short_seconds", 40)
            if duration > limit and script.get("theme") != "places":  # quality gate: long Shorts lose viewers
                script["needs_check"] = True
                script["doubts"] = [*(script.get("doubts") or []), f"this Short is {duration:.0f} s long (target 20-30 s)"]
            note("narrator", f"Recorded the voice-over: {len(words)} words, {vdur:.0f} seconds")
        mus = music.pick_music(duration, seed, work)
        note("composer", "Composed an original music track for it")
        scenes = render.plan_scenes(script, words, duration, random.Random(seed))
        media.plan(script, scenes, cfg, seed)
        srcs = [sc["media"].get("credit", "") for sc in scenes if sc.get("media")]
        clips = sum(1 for sc in scenes if sc.get("media") and sc["media"]["type"] == "clip")
        note("researcher", f"Found {len(srcs) - clips} photos and {clips} video clips "
                           f"({', '.join(sorted({c.split(' · ')[-1].replace('Video: ', '') for c in srcs if c})) or 'own graphics'})")
        note("sound", "Prepared whooshes, pops, ticks and a bell")
        thumb = None
        try:
            thumb = thumbnail.make(script, scenes, cfg, seed, os.path.join(work, "cover.jpg"))
            note("editor", f"Designed a scroll-stopping thumbnail: \"{thumbnail.thumb_words(script)}\"")
        except Exception as e:
            log(f"  thumbnail failed (video still fine): {e}")
        note("editor", f"Editing {len(scenes)} scenes with captions and 3D graphics...")
        render.render(script, scenes, words, duration, wav, mus, os.path.join(work, "video.mp4"), cfg, seed,
                      cover_path=None if thumb else os.path.join(work, "cover.jpg"), workdir=work,
                      thumb=thumb if cfg.get("cover_frame", False) else None)  # no frozen cover frame: the Short starts moving at once (cover.jpg is still the YouTube thumbnail)
        note("editor", f"Finished! {duration:.0f}-second video rendered", kind="done")
        credits = sorted({sc["media"]["credit"] for sc in scenes if sc.get("media") and sc["media"].get("credit")})
        credits += sorted({sc["media"]["inset"]["attribution"] for sc in scenes  # P3: full attribution (CC BY etc.)
                           if sc.get("media") and (sc["media"].get("inset") or {}).get("attribution")})
        script["_credits"] = credits
        write_json(os.path.join(work, "post.json"), build_post_pack(script, cfg))
        # remember the script + visuals so the Hindi channel can remake this video
        keep = {k: v for k, v in script.items() if not k.startswith("_") or k == "_credits"}
        write_json(os.path.join(work, "plan.json"), {"script": keep, "media": [sc["media"] for sc in scenes if sc.get("media")]})
        for tmp in ("voice.mp3", "voice.wav", "music.wav", "sfx.wav"):
            p = os.path.join(work, tmp)
            if os.path.exists(p):
                os.remove(p)
        return vid_id
    except Exception:
        log("  FAILED:\n" + traceback.format_exc())
        note("editor", "Something broke while making this one - starting over", kind="error")
        shutil.rmtree(work, ignore_errors=True)
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=None)
    ap.add_argument("--no-voice", action="store_true", help="captions + music only")
    a = ap.parse_args()
    cfg = load_config()
    count = a.count or int(cfg.get("videos_per_run", 3))
    log(f"=== Factory run: {count} video(s) ===")
    done = [v for v in (make_one(cfg, a.no_voice) for _ in range(count)) if v]
    log(f"=== Done: {len(done)}/{count} videos waiting in output/review. Open REVIEW.bat to approve. ===")


if __name__ == "__main__":
    main()
