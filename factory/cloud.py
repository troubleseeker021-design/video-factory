"""The 24/7 Cloud Manager (runs on GitHub Actions, free).

  python -m factory.cloud make   -> makes new videos and sends each one to your Telegram
                                    with [Approve & post] / [Reject] buttons
  python -m factory.cloud poll   -> reads your taps in Telegram; approved videos are
                                    uploaded to YouTube, Instagram and Facebook

Telegram commands you can send the bot: /make  /status  /help"""
import datetime as dt
import hashlib
import json
import os
import shutil
import sys
import traceback

import requests

from . import telegram as tg
from . import diary
from .diary import note
from .common import DATA, REVIEW, load_config, log, read_json, write_json
from . import hindi

STATE_PATH = os.path.join(DATA, "cloud_state.json")
CHAT = os.environ.get("TELEGRAM_CHAT_ID", "").strip()


def _state():
    return read_json(STATE_PATH, {"offset": 0, "pending": {}, "history": []})


def _short(vid):
    return hashlib.sha1(vid.encode()).hexdigest()[:10]


def _platforms():
    p = []
    if os.environ.get("YOUTUBE_TOKEN_JSON", "").strip():
        p.append("YouTube")
    if os.environ.get("IG_USER_ID", "").strip() and os.environ.get("META_PAGE_TOKEN", "").strip():
        p.append("Instagram")
    if os.environ.get("META_PAGE_ID", "").strip() and os.environ.get("META_PAGE_TOKEN", "").strip():
        p.append("Facebook")
    return p


def _ig_paused(channel):
    """Owner switch (config "ig_paused"): no Instagram uploads or retries for these channels."""
    return channel in (load_config().get("ig_paused") or [])


# ------------------------------------------------------------------ make
def make():
    if not CHAT:
        sys.exit("TELEGRAM_CHAT_ID secret is missing - see CLOUD SETUP GUIDE.txt part 3.")
    from . import make_videos
    cfg = load_config()
    count = int(os.environ.get("VIDEOS_PER_RUN") or cfg.get("videos_per_run", 1))
    st = _state()
    try:
        from . import growth
        cfg["_insights"] = growth.insights(st)
    except Exception as e:
        log(f"(insights skipped: {e})")
    diary.status("working")
    note("manager", f"Team, time to make {count} new video{'s' if count > 1 else ''}.", kind="start")
    for _ in range(count):
        vid = None
        for attempt in range(2):  # one automatic second try with a different topic
            make_videos.media.PICTURE_WAIT = False
            vid = make_videos.make_one(cfg)
            if vid or make_videos.media.PICTURE_WAIT:
                break
        if not vid and make_videos.media.PICTURE_WAIT:  # Dec 16 (owner): wait rather than use off-topic pictures
            s2 = _state()
            s2["make_after"] = (dt.datetime.utcnow() + dt.timedelta(hours=2)).isoformat(timespec="minutes")
            today = dt.date.today().isoformat()
            tell = s2.get("_picture_wait_told") != today  # owner, 27 Dec: this message once a day only
            s2["_picture_wait_told"] = today
            write_json(STATE_PATH, s2)
            log("No on-topic pictures right now - this video will be made again in 2 hours.")
            if tell:
                tg.send_message(CHAT, "⏳ The free AI pictures are used up for now and no checked real footage fits, "
                                      "so videos wait (retrying every 2 hours) instead of using off-topic pictures. "
                                      "This message comes once a day.")
            continue
        if not vid:
            tg.send_message(CHAT, "⚠️ A video failed to render. Check the GitHub Actions log.")
            continue
        hid = None
        if hindi.enabled():
            if _story_due(cfg, st):  # Dec 8 test: some days Kya Sach Hai? gets a 60-100 s animal story instead
                hid = _hindi_story(cfg, st)
            if not hid:
                hid = hindi.make(vid, cfg)
        _deliver(st, vid, cfg, "en")
        if hid:
            _deliver(st, hid, cfg, "hi")
    diary.status("idle")
    note("manager", "Great work everyone. Coffee break until the next video!", kind="idle")
    diary.flush()


def _story_due(cfg, st):
    """Hindi animal-story test (owner's yes, Dec 8): on Mon/Wed/Fri the first Hindi video of the day is a story."""
    from zoneinfo import ZoneInfo
    if not cfg.get("hindi_story", True):
        return False
    now = dt.datetime.now(ZoneInfo(cfg.get("timezone", "America/Edmonton")))
    return now.weekday() in cfg.get("hindi_story_weekdays", [0, 2, 4]) and st.get("story_day") != now.strftime("%Y-%m-%d")


def _hindi_story(cfg, st):
    """Writes a 60-100 s animal drama (silent English draft for the timings and pictures), then makes the Hindi
    video from it. The English draft is never posted. Returns the Hindi video id, or None (normal Hindi then)."""
    from zoneinfo import ZoneInfo
    from . import make_videos
    st["story_day"] = dt.datetime.now(ZoneInfo(cfg.get("timezone", "America/Edmonton"))).strftime("%Y-%m-%d")
    write_json(STATE_PATH, st)
    sid = None
    try:
        sid = make_videos.make_one(dict(cfg, _story=True), no_voice=True)
        hid = hindi.make(sid, cfg) if sid else None
        if hid:
            log("Hindi animal story made (Dec 8 test)")
        return hid
    except Exception as e:
        log(f"Hindi animal story failed ({str(e)[:160]}) - making the normal Hindi video instead")
        return None
    finally:
        if sid:
            shutil.rmtree(os.path.join(REVIEW, sid), ignore_errors=True)


def make_hindi_only():
    """Dec 10 (owner: "do all"): an extra Kya Sach Hai? video. The English draft is written silently with an
    India-first topic (never posted), then made in Hindi. On story days the day's first Hindi video is a story."""
    from . import make_videos
    cfg = load_config()
    st = _state()
    try:
        from . import growth
        cfg["_insights"] = growth.insights(st)
    except Exception as e:
        log(f"(insights skipped: {e})")
    diary.status("working")
    hid = _hindi_story(cfg, st) if _story_due(cfg, st) else None
    if not hid:
        hcfg = dict(cfg, _hindi_only=True, india_topic_chance=cfg.get("hindi_india_topic_chance", 0.75))
        for attempt in range(2):
            sid = None
            try:
                sid = make_videos.make_one(hcfg, no_voice=True)
                hid = hindi.make(sid, cfg) if sid else None
                if hid and cfg.get("ig_trial_extra_hindi", True):  # Instagram trial reel (owner, Dec 10)
                    pj = os.path.join(REVIEW, hid, "post.json")
                    write_json(pj, dict(read_json(pj, {}), ig_trial=True))
            except Exception as e:
                log(f"Extra Hindi video failed ({str(e)[:160]})")
            finally:
                if sid:
                    shutil.rmtree(os.path.join(REVIEW, sid), ignore_errors=True)
            if hid:
                break
    if hid:
        _deliver(st, hid, cfg, "hi")
    else:
        tg.send_message(CHAT, "⚠️ The extra Hindi video failed to render. Check the GitHub Actions log.")
    diary.status("idle")
    diary.flush()


def _deliver(st, vid, cfg, channel="en", preview_only=False):
    """Sends a finished video to Telegram, then posts it (autopilot) or waits for a tap.
    Videos whose facts the Writer is not sure about always wait for the owner's approval."""
    d = os.path.join(REVIEW, vid)
    post = read_json(os.path.join(d, "post.json"), {})
    short = _short(vid)
    check = bool(post.get("needs_check"))
    auto = cfg.get("auto_post") and not check and not preview_only
    scheduled = auto and channel == "hi" and bool(cfg.get("hindi_post_times"))
    if scheduled:
        auto = False  # it waits in the queue for the next Hindi prime-time slot
    with channel_env(channel):
        where = ", ".join(_platforms()) or "no platforms connected yet (you'll get the captions to post manually)"
    flag = "🇮🇳 HINDI CHANNEL\n" if channel == "hi" else ""
    warn = ""
    if check:
        doubts = "\n".join(f"• {x}" for x in post.get("doubts", [])[:4]) or "• the writer was not fully sure of every fact"
        warn = f"\n\n⚠️ FACT CHECK NEEDED before posting:\n{doubts}\nPlease check, then tap Approve or Reject."
    if preview_only:
        status = "👀 Preview only (not posted)."
    elif scheduled:
        status = ("🕗 Queued: posts at the next India prime time (" +
                  " / ".join(cfg["hindi_post_times"]) + " IST) to: " + where)
    else:
        status = ("🤖 Autopilot: posting now to: " if auto else "Approve to post to: ") + where
    cap = f"{flag}🎬 {post.get('title', vid)}\n\n{post.get('script', '')[:500]}{warn}\n\n{status}"
    buttons = None if (auto or preview_only or scheduled) else [[{"text": "✅ Approve & post", "callback_data": f"ok:{short}"},
                                                     {"text": "❌ Reject", "callback_data": f"no:{short}"}]]
    try:
        msg = tg.send_video(CHAT, os.path.join(d, "video.mp4"), cap[:1000], buttons)
    except Exception as e:
        log(f"Sending to Telegram failed: {e}")
        tg.send_message(CHAT, f"⚠️ '{post.get('title', vid)}' may have arrived without working buttons "
                              "(Telegram was slow). Ignore that copy - send /make for a new one.")
        shutil.rmtree(d, ignore_errors=True)
        return
    cover_link = None
    if not preview_only and os.path.exists(os.path.join(d, "cover.jpg")):  # keep our designed cover for later posting
        try:
            cover_link = _public_cover(os.path.join(d, "cover.jpg"))
        except Exception as e:
            log(f"  (cover link skipped: {str(e)[:100]})")
    if not preview_only:
        st["pending"][short] = {"vid": vid, "post": post, "file_id": msg["video"]["file_id"], "channel": channel,
                                **({"cover_link": cover_link} if cover_link else {}),
                                "message_id": msg["message_id"], "created": dt.datetime.utcnow().isoformat(),
                                **({"scheduled": True} if scheduled else {})}
        write_json(STATE_PATH, st)
    log(f"Sent to Telegram: {post.get('title')} [{channel}]")
    diary.status("working", post.get("title", ""))
    note("manager", "Sent the Hindi version to the boss on Telegram" if channel == "hi"
         else "Sent the finished video to the boss on Telegram")
    if check:
        note("manager", "Some facts need a human check - waiting for the boss's approval", kind="error")
    if auto:
        _auto_post(st, short, os.path.join(d, "video.mp4"))
    shutil.rmtree(d, ignore_errors=True)  # the video now lives safely in your Telegram chat


HI_ENV = {"YOUTUBE_TOKEN_JSON": "YOUTUBE_TOKEN_JSON_HI", "META_PAGE_ID": "HI_META_PAGE_ID",
          "META_PAGE_TOKEN": "HI_META_PAGE_TOKEN", "IG_USER_ID": "HI_IG_USER_ID"}


class channel_env:
    """Temporarily swaps the account secrets so the same code posts to the Hindi channel."""
    def __init__(self, channel):
        self.channel, self.saved = channel, {}

    def __enter__(self):
        if self.channel == "hi":
            for k, hk in HI_ENV.items():
                self.saved[k] = os.environ.get(k)
                os.environ[k] = os.environ.get(hk, "")
            _reset_yt()
        return self

    def __exit__(self, *a):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        if self.saved:
            _reset_yt()


def _reset_yt():
    try:
        from . import youtube_upload
        youtube_upload._svc = None
        youtube_upload._creds = youtube_upload._ana = youtube_upload._playlists = None  # per-channel caches too
        if os.path.exists(youtube_upload.TOKEN):  # never let one channel use the other's sign-in
            os.remove(youtube_upload.TOKEN)
    except Exception:
        pass


def _hist(st, item):
    key = "history_hi" if item.get("channel") == "hi" else "history"
    return st.setdefault(key, [])


# ------------------------------------------------------------------ publish
def _youtube(path, post, cover=None, hi=False):
    from . import youtube_upload
    if not youtube_upload.prepare_token():
        return None
    privacy = os.environ.get("YOUTUBE_PRIVACY") or load_config().get("youtube_privacy", "public")
    url = youtube_upload.upload(path, post, privacy)
    if cover and os.path.exists(cover):
        try:
            youtube_upload.set_thumbnail(youtube_upload.video_id(url), cover)
        except Exception as e:
            log(f"  (YouTube thumbnail skipped: {str(e)[:120]})")
    q = post.get("question")
    if q:  # a question from the channel under the video gets people commenting
        try:
            youtube_upload.comment(youtube_upload.video_id(url),  # Hinglish on Kya Sach Hai? (Dec 10)
                                   f"🤔 {q} Comment mein batao 👇" if hi else f"🤔 {q} Tell us below 👇")
        except Exception as e:
            log(f"  (YouTube comment skipped: {str(e)[:120]})")
    if post.get("series") and privacy == "public":  # series playlist keeps viewers watching (Dec 3)
        import re
        series = re.sub(r"\s*(#\s*\d+|Ep\.?\s*\d+)\s*$", "", str(post["series"])).strip()  # "Ocean Secrets #12" -> "Ocean Secrets" (Dec 9 fix)
        try:
            youtube_upload.add_to_playlist(youtube_upload.video_id(url), series)
        except Exception as e:
            log(f"  (playlist skipped: {str(e)[:120]})")
    return url


def playlists():
    """Run workflow > task: playlists - puts every posted Short (both channels) into its series playlist and every
    documentary into the documentaries playlist. Safe to run again: videos already in a playlist are skipped."""
    from . import hindi, writer, youtube_upload
    st = _state()
    niche = ("nature", "animals", "ocean", "space")

    def run(key, names):
        if not youtube_upload.prepare_token():
            log(f"{key}: YouTube not signed in - skipped")
            return
        done, have = 0, {}
        for h in st.get(key, []):
            vid = youtube_upload.video_id((h.get("links") or {}).get("YouTube", ""))
            if not vid:
                continue
            title = names.get(h.get("theme"))
            if not title:
                continue
            try:
                pid = youtube_upload.playlist_id(title)
                if pid not in have:
                    have[pid] = youtube_upload.playlist_videos(pid)
                if vid not in have[pid]:
                    youtube_upload.add_to_playlist(vid, title)
                    have[pid].add(vid)
                    done += 1
            except Exception as e:
                log(f"  {h.get('title', '')[:50]}: {str(e)[:120]}")
                if "quota" in str(e).lower():
                    break
        log(f"{key}: added {done} videos to playlists")

    en = {t: writer.SERIES[t] for t in niche}
    en["documentary"] = "Hidden Facts Documentaries"
    en["realistic"] = "Real Wildlife Secrets"  # owner, Dec 23
    run("history", en)
    if hindi.enabled():
        _in_hi(lambda: run("history_hi", {**{t: hindi.HI_SERIES[t] for t in niche},
                                          "realistic": "Real Wildlife Secrets"}))


def _record(item, status, results):
    """One history line per video - the growth team reads these to learn what works."""
    p = item["post"]
    return {"title": p.get("title"), "status": status, "links": results,
            "created": p.get("created") or dt.datetime.utcnow().isoformat(timespec="seconds"),
            "theme": p.get("theme", ""), "hook": p.get("hook", ""), "series": p.get("series", ""),
            "hook_style": p.get("hook_style", ""), "visual_mode": p.get("visual_mode", ""),
            "file_id": item.get("file_id"), "youtube": p.get("youtube"), "instagram": p.get("instagram"),
            "channel": item.get("channel", "en")}


def publish(item, local_path=None):
    with channel_env(item.get("channel", "en")):
        return _publish(item, local_path)


def _ig_safe_audio(path):
    """Instagram refuses audio above 48 kHz with 'ProcessingFailedError' (Dec 16: the realistic giraffe Short had
    96 kHz sound). Re-packs only the sound at 48 kHz - the picture is copied as it is."""
    import re
    import subprocess
    from .common import ffmpeg_exe
    try:
        p = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", path], capture_output=True, text=True, timeout=60)
        m = re.search(r"Audio:.*?(\d+) Hz", p.stderr)
        if m and int(m.group(1)) > 48000:
            tmp = path + ".48k.mp4"
            subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", path, "-c:v", "copy", "-c:a", "aac",
                            "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", tmp], check=True, timeout=600)
            os.replace(tmp, path)
            log(f"  sound was {m.group(1)} Hz - changed to 48 kHz for Instagram")
    except Exception as e:
        log(f"  (sound check skipped: {str(e)[:120]})")


def _public_cover(cover):
    """Owner, Dec 22: Instagram needs a PUBLIC link to use our cover - add the picture to the repo's 'ig-covers'
    branch (kept, so older links keep working) and return its raw.githubusercontent.com link. None on failure."""
    import hashlib
    import subprocess
    import tempfile
    from . import eel_real as E
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if not cover or not os.path.exists(cover) or not repo:
        return None
    name = hashlib.sha1(open(cover, "rb").read()).hexdigest()[:16] + ".jpg"
    hdr, url = E._git_auth()
    d = tempfile.mkdtemp(prefix="igc_")
    g = lambda *a: subprocess.run(["git", "-C", d, *a], capture_output=True, text=True, timeout=180)
    g("init", "-q")
    g("config", "user.name", "video-factory-bot")
    g("config", "user.email", "factory-bot@users.noreply.github.com")
    if hdr:
        g("config", "http.https://github.com/.extraheader", hdr)
    if g("fetch", "-q", "--depth", "1", url, "ig-covers").returncode == 0:
        g("checkout", "-q", "-b", "ig-covers", "FETCH_HEAD")
    else:
        g("checkout", "-q", "--orphan", "ig-covers")
    shutil.copy(cover, os.path.join(d, name))
    g("add", name)
    g("commit", "-q", "-m", f"cover {name}")
    r = g("push", "-q", url, "ig-covers:ig-covers")
    if r.returncode != 0:
        log(f"  (cover link skipped: {r.stderr[-150:]})")
        return None
    link = f"https://raw.githubusercontent.com/{repo}/ig-covers/{name}"
    import time as _t
    for _ in range(6):  # wait until the link really serves the picture
        try:
            if requests.head(link, timeout=20).status_code == 200:
                return link
        except Exception:
            pass
        _t.sleep(5)
    return None


def _publish(item, local_path=None):
    from . import meta_upload
    path = os.path.join(REVIEW, "approved.mp4")
    if local_path and os.path.exists(local_path):
        shutil.copy(local_path, path)  # use the original file (no 20 MB Telegram download limit)
    else:
        tg.download(item["file_id"], path)
    _ig_safe_audio(path)
    post, results = item["post"], {}
    meta_upload.WANT_TRIAL = bool(post.get("ig_trial"))  # extra Hindi videos test on non-followers first
    if meta_upload.WANT_TRIAL:
        log("  Instagram: posting as a trial reel (auto-graduates if it does well)")
    cover = os.path.join(os.path.dirname(local_path), "cover.jpg") if local_path else None
    if local_path and os.path.basename(local_path) == "video_hi.mp4":  # realistic Shorts: the Hindi one has its own cover
        cover = os.path.join(os.path.dirname(local_path), "cover_hi.jpg")
    if (not cover or not os.path.exists(cover)) and item.get("cover_link"):  # owner, Dec 22: our designed cover
        try:
            cover = os.path.join(REVIEW, "cover_dl.jpg")
            with requests.get(item["cover_link"], timeout=60) as r_:
                r_.raise_for_status()
                open(cover, "wb").write(r_.content)
        except Exception as e:
            log(f"  (could not fetch the saved cover: {str(e)[:100]})")
            cover = None
    if not cover or not os.path.exists(cover):  # e.g. queued Hindi videos: the first frame IS the thumbnail
        cover = os.path.join(REVIEW, "cover_from_video.jpg")
        try:
            import subprocess
            from .common import ffmpeg_exe
            subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", path, "-frames:v", "1", "-q:v", "2", cover],
                           check=True, timeout=60)
        except Exception as e:
            log(f"  (could not take the cover from the video: {e})")
            cover = None
    meta_upload.COVER_URL = None
    meta_upload.COVER_PATH = cover if cover and os.path.exists(cover) and "cover_from_video" not in cover else None
    try:
        meta_upload.COVER_URL = _public_cover(cover)
        if meta_upload.COVER_URL:
            log("  Instagram will use our designed cover")
    except Exception as e:
        log(f"  (Instagram cover link skipped: {str(e)[:120]})")
    jobs = [
        ("YouTube", lambda: _youtube(path, post, cover, hi=item.get("channel") == "hi")),
        ("Facebook", lambda: meta_upload.facebook_reel(path, post["facebook"], os.environ["META_PAGE_ID"], os.environ["META_PAGE_TOKEN"], cover)
         if "Facebook" in _platforms() else None),
        ("Instagram", lambda: meta_upload.instagram_reel(
            path, post["instagram"], os.environ["IG_USER_ID"], os.environ["META_PAGE_TOKEN"],
            fallback_url=(lambda: meta_upload.facebook_video_source(results["Facebook"], os.environ["META_PAGE_TOKEN"]))
            if str(results.get("Facebook", "")).startswith("http") else None)
         if "Instagram" in _platforms() and not _ig_paused(item.get("channel", "en")) else None),
    ]
    note("publisher", f"Uploading \"{post.get('title', '')}\" to {', '.join(_platforms()) or 'no platforms'}...")
    for name, fn in jobs:
        try:
            url = fn()
            if url:
                results[name] = url
                note("publisher", f"Posted on {name}!", kind="done", platform=name, link=url)
        except Exception as e:
            log(f"{name} upload failed:\n{traceback.format_exc()}")
            results[name] = f"FAILED: {str(e)[:200]}"
            note("publisher", f"{name} said no this time: {str(e)[:80]}", kind="error", platform=name)
    os.remove(path)
    return results


def _dispatch_make():
    repo, token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN")
    r = requests.post(f"https://api.github.com/repos/{repo}/actions/workflows/factory.yml/dispatches",
                      headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
                      json={"ref": os.environ.get("GITHUB_REF_NAME", "main"), "inputs": {"task": "make"}}, timeout=30)
    return r.status_code in (200, 204)


HELP = ("🤖 Video Factory commands\n"
        "/make - make a new video now (arrives in ~10 min)\n"
        "/status - videos waiting for approval\n"
        "/report - how your videos are doing (views, best video, followers)\n"
        "Tap ✅ under a video to post it, ❌ to throw it away.")


def _auto_post(st, short, local_path=None):
    """Autopilot: post right away without waiting for a tap (config.json "auto_post": true)."""
    item = st["pending"].pop(short)
    try:
        results = publish(item, local_path)
    except Exception as e:
        item["approved"], item["tries"] = True, 1
        st["pending"][short] = item
        tg.send_message(CHAT, f"⏳ Autopilot couldn't post '{item['post'].get('title')}' yet ({str(e)[:120]}). Retrying in 15 min.")
        write_json(STATE_PATH, st)
        return
    lines = [f"{k}: {v}" for k, v in results.items()] or ["No platforms connected yet."]
    tg.send_message(CHAT, f"🤖 Autopilot posted: {item['post'].get('title')}\n\n" + "\n".join(lines) +
                    "\n\n📱 TikTok caption 👇")
    tg.send_message(CHAT, item["post"].get("tiktok", ""))
    rec = _record(item, "auto-posted", results)
    if _ig_manual(item, results):
        rec["ig_manual"] = True  # you post it by hand - so the factory won't retry it (no double posts)
    _hist(st, item).append(rec)
    write_json(STATE_PATH, st)


def _ig_manual(item, results):
    """Instagram refused the automatic upload: send the video + ready caption to Telegram for a 30-second
    manual post. Returns True when the message was sent."""
    if not str(results.get("Instagram", "")).startswith("FAILED") or not CHAT:
        return False
    from . import meta_upload
    if meta_upload.classify_error(results["Instagram"]) in meta_upload.FINAL:
        log("  Instagram refused for a policy/account/limit reason - no manual re-post request (owner, Dec 29)")
        return False
    acct = "@kya_sach_hai.facts" if item.get("channel") == "hi" else "@hiddenfacts.hq"
    msg = (f"📲 POST THIS ON INSTAGRAM ({acct})\nInstagram refused the automatic upload. "
            "Save this video, open Instagram > + > Reel, and paste the caption from the next message.")
    try:
        tg.call("sendVideo", chat_id=CHAT, video=item["file_id"], caption=msg[:1000], supports_streaming=True)
    except Exception as e:
        log(f"  (could not resend the video for manual Instagram posting: {str(e)[:120]})")
        tg.send_message(CHAT, msg.replace("Save this video", "Save the video from the preview above"))
    tg.send_message(CHAT, item["post"].get("instagram", ""))
    return True


def _retry_approved(st):
    """Approved videos whose posting failed earlier get another try (up to 6 tries, ~1.5 h)."""
    for short, item in list(st["pending"].items()):
        if not item.get("approved"):
            continue
        try:
            results = publish(item)
        except Exception as e:
            item["tries"] = item.get("tries", 0) + 1
            if item["tries"] >= 6:
                st["pending"].pop(short)
                tg.send_message(CHAT, f"❌ Gave up posting '{item['post'].get('title')}' after 6 tries: {str(e)[:150]}")
            write_json(STATE_PATH, st)
            continue
        st["pending"].pop(short)
        lines = [f"{k}: {v}" for k, v in results.items()] or ["No platforms connected yet."]
        tg.send_message(CHAT, f"🚀 (retry worked) {item['post'].get('title')}\n\n" + "\n".join(lines))
        _hist(st, item).append(_record(item, "posted", results))
        write_json(STATE_PATH, st)


def poll(inline_make=False):
    st = _state()
    _retry_approved(st)
    updates = tg.get_updates(st.get("offset", 0))
    for u in updates:
        st["offset"] = u["update_id"] + 1
        try:
            if "message" in u:
                chat = str(u["message"]["chat"]["id"])
                text = (u["message"].get("text") or "").strip().lower()
                if not CHAT:
                    tg.send_message(chat, f"👋 Your chat ID is: {chat}\n\nAdd it to GitHub as the secret TELEGRAM_CHAT_ID "
                                          f"(see CLOUD SETUP GUIDE part 3).")
                    continue
                if chat != CHAT:
                    continue  # ignore strangers
                from . import skits  # Dec 17: clips MOE made in YouTube Create for the comedy test
                if skits.intake(st, u["message"], CHAT):
                    continue
                if text.startswith("/make"):
                    if inline_make:  # called from tick: make it in this same run
                        st["make_now"] = True
                        ok = True
                    else:
                        ok = _dispatch_make()
                    tg.send_message(CHAT, "🏭 Making a new video... it'll arrive here in about 10 minutes." if ok
                                    else "Couldn't start the factory - check the workflow permissions (guide part 2).")
                elif text.startswith("/report"):
                    st["report_now"] = True
                    tg.send_message(CHAT, "📊 Gathering your numbers... the report arrives in about 15 minutes.")
                elif text.startswith("/status"):
                    titles = [f"• {p['post'].get('title')}" for p in st["pending"].values()]
                    tg.send_message(CHAT, f"⏳ Waiting for approval: {len(titles)}\n" + "\n".join(titles[:20]))
                else:
                    tg.send_message(CHAT, HELP)
            elif "callback_query" in u:
                cb = u["callback_query"]
                chat = str(cb["message"]["chat"]["id"])
                if chat != CHAT:
                    continue
                action, _, short = cb.get("data", "").partition(":")
                if action in ("sa", "sn", "sx"):  # Dec 17: animal-skit scripts waiting for MOE's OK
                    tg.clear_buttons(CHAT, cb["message"]["message_id"])
                    tg.answer_callback(cb["id"], "OK")
                    from . import omni_skits
                    omni_skits.on_button(st, action, short, CHAT)
                    continue
                item = st["pending"].pop(short, None)
                tg.clear_buttons(CHAT, cb["message"]["message_id"])
                if not item:
                    tg.answer_callback(cb["id"], "Already handled.")
                    continue
                if action == "no":
                    tg.answer_callback(cb["id"], "Rejected 🗑️")
                    tg.send_message(CHAT, f"🗑️ Rejected: {item['post'].get('title')}")
                    _hist(st, item).append({"title": item["post"].get("title"), "status": "rejected"})
                else:
                    tg.answer_callback(cb["id"], "Posting... 🚀")
                    try:
                        results = publish(item)
                    except Exception as e:
                        item["approved"] = True
                        item["tries"] = item.get("tries", 0) + 1
                        st["pending"][short] = item  # keep it so the next check retries
                        tg.send_message(CHAT, f"⏳ Couldn't post '{item['post'].get('title')}' yet ({str(e)[:120]}). "
                                              "I'll retry automatically in 15 minutes.")
                        log("publish failed:\n" + traceback.format_exc())
                        continue
                    lines = [f"{k}: {v}" for k, v in results.items()] or ["No platforms connected yet."]
                    manual = [p for p in ("TikTok", "YouTube", "Instagram", "Facebook")
                              if p == "TikTok" or p not in results or str(results[p]).startswith("FAILED")]
                    tg.send_message(CHAT, f"🚀 {item['post'].get('title')}\n\n" + "\n".join(lines) +
                                    f"\n\n📱 Post manually to: {', '.join(manual)}.\n"
                                    "Save the video above, then copy the caption for each app from the messages below 👇")
                    yt = item["post"].get("youtube", {})
                    captions = {"TikTok": item["post"].get("tiktok", ""),
                                "YouTube": f"{yt.get('title', '')}\n\n{yt.get('description', '')}",
                                "Instagram": item["post"].get("instagram", ""),
                                "Facebook": item["post"].get("facebook", "")}
                    for p in manual:
                        tg.send_message(CHAT, f"— {p} —\n{captions[p]}")
                    _hist(st, item).append(_record(item, "posted", results))
            st["history"] = st["history"][-300:]
            if "history_hi" in st:
                st["history_hi"] = st["history_hi"][-300:]
        finally:
            write_json(STATE_PATH, st)
    try:  # join the YouTube Create clips once all of a skit's clips are in (3 min after the last one)
        from . import skits
        if CHAT and skits.process(st, CHAT):
            pass
    except Exception:
        log(f"Skits failed:\n{traceback.format_exc()}")
    write_json(STATE_PATH, st)
    if updates:
        diary.flush()
    log(f"Processed {len(updates)} Telegram update(s). Pending approvals: {len(st['pending'])}")


# ------------------------------------------------------------------ tick
DEFAULT_TIMES = ["07:37", "11:37", "17:37"]  # Edmonton time; videos arrive ~20 min later


def _due_hindi(cfg, st, now=None):
    """The India prime-time slot (e.g. '2026-11-09 20:00') that should post a queued Hindi video now."""
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(cfg.get("hindi_timezone", "Asia/Kolkata"))
    now = now or dt.datetime.now(tz)
    due = None
    for day in (now.date() - dt.timedelta(days=1), now.date()):
        for hm in cfg.get("hindi_post_times", []):
            h, m = map(int, hm.split(":"))
            t = dt.datetime(day.year, day.month, day.day, h, m, tzinfo=tz)
            if t <= now <= t + dt.timedelta(hours=2):
                due = t.strftime("%Y-%m-%d %H:%M")
    return due if due and due != st.get("last_hi_slot") else None


def _post_queued_hindi(cfg, st):
    slot = _due_hindi(cfg, st)
    queue = sorted((k for k, v in st["pending"].items() if v.get("scheduled")),
                   key=lambda k: st["pending"][k].get("created", ""))
    if not slot or not queue:
        return
    st["last_hi_slot"] = slot  # mark first, so it never posts twice
    write_json(STATE_PATH, st)
    log(f"India prime time ({slot} IST): posting the queued Hindi video.")
    _auto_post(st, queue[0])


def _due_slot(cfg, st, now=None, times=None, last="last_slot"):
    """Return the scheduled slot (e.g. '2026-11-07 07:37') that still needs a video, or None.
    A missed slot is caught up to 3 hours late; each slot is made only once."""
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(cfg.get("timezone", "America/Edmonton"))
    now = now or dt.datetime.now(tz)
    due = None
    for day in (now.date() - dt.timedelta(days=1), now.date()):
        for hm in (times if times is not None else cfg.get("make_times", DEFAULT_TIMES)):
            h, m = map(int, hm.split(":"))
            t = dt.datetime(day.year, day.month, day.day, h, m, tzinfo=tz)
            if t <= now <= t + dt.timedelta(hours=3):
                due = t.strftime("%Y-%m-%d %H:%M")
    if due and due != st.get(last):
        return due
    return None


def tick():
    """Run every 15 minutes (by GitHub's timer and/or the backup timer):
    reads Telegram, then makes a video if one of today's slots is due."""
    poll(inline_make=True)
    cfg = load_config()
    st = _state()
    try:  # state-size monitor (owner, 26 Dec): one Telegram warning a day at 50 MB or more
        from .common import STATE_SAFE_MB, STATE_WARN_MB, state_mb
        mb, today = state_mb(STATE_PATH), dt.date.today().isoformat()
        if mb >= STATE_WARN_MB and st.get("_size_warned") != today and CHAT:
            st["_size_warned"] = today
            write_json(STATE_PATH, st)
            tg.send_message(CHAT, f"⚠️ Factory state file is {mb:.0f} MB (GitHub limit 100 MB). "
                                  + (f"Over {STATE_SAFE_MB} MB: paid AFC steps are paused. " if mb >= STATE_SAFE_MB else "")
                                  + "Posting continues. Ask Claude to run the free clean-up (afc_lab_compact).")
    except Exception:
        log(f"State size check failed:\n{traceback.format_exc()}")
    try:
        _post_queued_hindi(cfg, st)
    except Exception:
        log(f"Hindi queue failed:\n{traceback.format_exc()}")
    try:  # documentary clips wait for their Monday / Wednesday 1:15 PM slot
        from . import doc_clips
        st = _state()
        key = doc_clips.due(st)
        if key:
            log(f"Posting the queued documentary clip: {st['pending'][key]['post'].get('title')}")
            _auto_post(st, key)
    except Exception:
        log(f"Documentary clip failed:\n{traceback.format_exc()}")
    st = _state()
    slot = _due_slot(cfg, st)
    asked = st.pop("make_now", False)
    if not slot and not asked and st.get("make_after") and dt.datetime.utcnow().isoformat() >= st["make_after"]:
        st.pop("make_after")  # a video that waited for on-topic pictures (Dec 16)
        asked = True
    hslot = None if (slot or asked or not hindi.enabled()) else \
        _due_slot(cfg, st, times=cfg.get("hindi_only_times", []), last="last_hi_only_slot")
    if hslot:  # Dec 10: an extra Kya Sach Hai? video (the Hindi channel gets 3x the views per Short)
        st["last_hi_only_slot"] = hslot
        write_json(STATE_PATH, st)
        log(f"Making an extra Hindi video now (slot {hslot}).")
        make_hindi_only()
        return
    if not slot and not asked:
        try:  # realistic wildlife Shorts test month (owner, Dec 15): made Sun/Tue/Thu, posted Mon/Wed/Fri once checked
            from . import real_shorts
            say = (lambda m: tg.send_message(CHAT, m)) if CHAT else None
            if real_shorts.post_due(cfg, st, publish, say):
                write_json(STATE_PATH, st)
                return
            if real_shorts.make_due(cfg, st):
                write_json(STATE_PATH, st)
                real_shorts.make(say)
                return
        except Exception:
            log(f"Realistic Short failed:\n{traceback.format_exc()}")
            write_json(STATE_PATH, st)
        write_json(STATE_PATH, st)
        log("No video due right now.")
        _growth_jobs(cfg)
        return
    if slot:
        st["last_slot"] = slot  # mark first, so a later tick never makes a duplicate
    write_json(STATE_PATH, st)
    log(f"Making a video now ({'slot ' + slot if slot else 'asked for with /make'}).")
    make()


def clear_pending():
    """Removes videos stuck in 'waiting for approval' (Run workflow > task: clear)."""
    st = _state()
    old = st.get("pending", {})
    titles = [p.get("post", {}).get("title", p.get("vid", "?")) for p in old.values()]
    for p in old.values():
        st.setdefault("history", []).append({"title": p.get("post", {}).get("title"), "status": "cleared"})
    st["pending"] = {}
    write_json(STATE_PATH, st)
    log(f"Cleared {len(titles)} old pending video(s).")
    if CHAT:
        tg.send_message(CHAT, f"🧹 Cleared {len(titles)} old video(s) from the approval list:\n" + "\n".join(f"• {t}" for t in titles[:20]))


def repost(st=None):
    """Re-uploads recent videos whose YouTube upload failed (runs by itself every 6 hours when needed,
    or Run workflow > task: repost)."""
    from . import youtube_upload
    st = st or _state()
    done = 0
    for h in st.get("history", [])[-30:]:
        links = h.get("links") or {}
        if not str(links.get("YouTube", "")).startswith("FAILED") or not h.get("file_id"):
            continue
        title = h.get("title", "Mind-blowing fact")
        series = h.get("series", "")
        yt = h.get("youtube") or {
            "title": (f"{title} | {series}" if series and len(title) + len(series) < 88 else title)[:90] + " #shorts",
            "description": f"{h.get('hook') or title}\n\n👇 Did you already know this? Tell us below!\n\n#facts #didyouknow #science #shorts",
            "tags": ["facts", "did you know", "shorts", h.get("theme") or "science"]}
        path = os.path.join(REVIEW, "repost.mp4")
        try:
            tg.download(h["file_id"], path)
            url = _youtube(path, {"youtube": yt, "question": "Did you already know this?"})
        except Exception as e:
            log(f"Repost of '{title}' failed: {e}")
            continue
        finally:
            if os.path.exists(path):
                os.remove(path)
        if url:
            links["YouTube"] = url
            done += 1
            note("publisher", f"Re-posted '{title}' on YouTube!", kind="done", platform="YouTube", link=url)
            tg.send_message(CHAT, f"🔁 Re-posted on YouTube: {title}\n{url}")
            write_json(STATE_PATH, st)
    log(f"Repost finished: {done} video(s) uploaded to YouTube.")
    write_json(STATE_PATH, st)
    diary.flush()


def _posted_by_hand():
    """Titles the owner already posted on Instagram himself (factory/ig_posted_by_hand.json): never auto-retry them."""
    return set(read_json(os.path.join(os.path.dirname(__file__), "ig_posted_by_hand.json"), []))


def retry_instagram(st, keys=("history", "history_hi")):
    """Instagram sometimes refuses an upload (error 2207076). Once a day at the channel's watch time (English 4-8 PM
    Alberta, Hindi 7-10 PM India), try again with the copy already on the Facebook Page, up to 3 times per video."""
    from . import meta_upload
    for key, ch in (("history", "en"), ("history_hi", "hi")):
        if key not in keys:
            continue
        if _ig_paused(ch):
            continue
        for h in st.get(key, [])[-12:]:
            links = h.get("links") or {}
            if not str(links.get("Instagram", "")).startswith("FAILED") or not str(links.get("Facebook", "")).startswith("http"):
                continue
            if meta_upload.classify_error(links.get("Instagram", "")) in meta_upload.FINAL:
                continue  # owner, Dec 29: policy / duplicate / auth / permission / rate-limit errors are never retried
            if h.get("ig_manual") or h.get("title") in _posted_by_hand():  # owner posted it himself - never again
                h["ig_manual"] = True
                continue
            if h.get("ig_tries", 0) >= 3 and h.get("ig_fix"):  # one extra try with the new re-encode fix
                continue
            h["ig_tries"] = h.get("ig_tries", 0) + 1
            h["ig_fix"] = True
            with channel_env(ch):
                tok, ig = os.environ.get("META_PAGE_TOKEN", "").strip(), os.environ.get("IG_USER_ID", "").strip()
                if not tok or not ig:
                    continue
                cap = h.get("instagram") or h.get("title", "")
                try:
                    src = meta_upload.facebook_video_source(links["Facebook"], tok)
                except Exception as e:
                    log(f"Instagram retry for '{h.get('title')}': no Facebook copy ({str(e)[:120]})")
                    continue
                url = None
                try:  # owner, Dec 29: never post twice - maybe the first upload (or a hand post) went through
                    url = meta_upload.find_existing(ig, tok, cap)
                except Exception as e:
                    log(f"Instagram retry for '{h.get('title')}' skipped: {str(e)[:150]}")
                    continue
                if url:
                    log(f"Instagram retry for '{h.get('title')}': already on Instagram - recorded, nothing uploaded")
                tries = () if url else (("re-encoded upload", meta_upload.instagram_reencoded),
                                         ("Facebook copy", meta_upload._instagram_from_url))
                for how, fn in tries:
                    try:
                        url = fn(src, cap, ig, tok)
                        break
                    except Exception as e:
                        log(f"Instagram retry ({how}) for '{h.get('title')}' failed: {str(e)[:150]}")
                        kind = meta_upload.classify_error(e)
                        if kind in meta_upload.FINAL:  # never again for this reel
                            links["Instagram"] = f"FAILED: {kind}: {str(e)[:180]}"
                            break
                if not url:
                    continue
            links["Instagram"] = url
            tg.send_message(CHAT, f"🔁 Posted on Instagram (retry worked): {h.get('title')}\n{url}")
            write_json(STATE_PATH, st)


def _in_hi(fn):
    with channel_env("hi"):
        return fn()


def hindi_test():
    """Makes one English + Hindi video and sends both to Telegram as previews (nothing is posted)."""
    from . import make_videos
    cfg = load_config()
    st = _state()
    note("manager", "Making a Hindi test video for the boss.", kind="start")
    from . import writer
    used_before = read_json(writer.USED, [])
    try:
        vid = make_videos.make_one(cfg)
    finally:  # a preview must not use up a script from the queue
        write_json(writer.USED, used_before)
    if not vid:
        tg.send_message(CHAT, "⚠️ The test video failed to render.")
        return
    hid = hindi.make(vid, cfg)
    if not hid:
        tg.send_message(CHAT, "⚠️ The Hindi version failed - check the GitHub Actions log.")
    _deliver(st, vid, cfg, "en", preview_only=True)
    if hid:
        _deliver(st, hid, cfg, "hi", preview_only=True)
    diary.status("idle")
    diary.flush()


HI_PURE = ("आँख मलना हमें आम बात लगती है, लेकिन विज्ञान इसे कुछ और ही कहता है। "
           "सुबह आँखों में जो चिपचिपी चीज़ मिलती है, उसे रूम कहते हैं।")
HI_MIX = ("हमें लगता है आँख मलना नॉर्मल है, बट साइंस इसे कुछ और ही बोलती है। "
          "सुबह आँखों में जो स्टिकी चीज़ मिलती है, उसे रूम कहते हैं, और ये असल में तुम्हारी आँख की सफ़ाई है।")
HI_ROMAN = ("Humein lagta hai aankh malna normal hai, but science ise kuch aur hi bolti hai. "
            "Subah aankhon mein jo sticky cheez milti hai, use rheum kehte hain, aur ye actually tumhari aankh ki safai hai.")
VOICE_SAMPLES = [  # (label, voice, text, rate)
    ("Madhur - brighter (+15Hz), fast", "hi-IN-MadhurNeural", HI_MIX, "+18%", "+15Hz"),
    ("Madhur - brighter (+30Hz), fast", "hi-IN-MadhurNeural", HI_MIX, "+18%", "+30Hz"),
    ("Madhur - brightest (+45Hz), fast", "hi-IN-MadhurNeural", HI_MIX, "+20%", "+45Hz"),
    ("Madhur - brighter (+30Hz), very fast", "hi-IN-MadhurNeural", HI_MIX, "+26%", "+30Hz"),
    ("Swara - your favourite from last time (reference)", "hi-IN-SwaraNeural", HI_MIX, "+18%", "+0Hz"),
]


def voices():
    """Sends short voice samples to Telegram so the owner can pick the voice by ear."""
    import asyncio
    import tempfile
    from .voice import _tts
    cfg = load_config()
    tg.send_message(CHAT, "🎙️ Voice audition! Listen and tell Claude which number sounds best.")
    for n, (label, v, text, rate, *pitch) in enumerate(VOICE_SAMPLES, 1):
        mp3 = os.path.join(tempfile.gettempdir(), f"sample_{n}.mp3")
        try:
            asyncio.run(_tts(text, v, rate, pitch[0] if pitch else "+0Hz", mp3))
            tg.send_audio(CHAT, mp3, f"#{n} {label}", title=f"{n} {v}")
        except Exception as e:
            log(f"sample {v} failed: {e}")


HI_SAMPLE = ("यह मेंढक सोते समय अपना खून छुपा लेता है। जब ग्लास फ्रॉग सोता है, तो उसकी लगभग नब्बे प्रतिशत लाल "
             "कोशिकाएँ लिवर में चली जाती हैं, और उसका शरीर लगभग कांच जैसा पारदर्शी हो जाता है। है ना कमाल?")
HI_EDGE_VOICES = [("Swara, female (Microsoft Hindi)", "hi-IN-SwaraNeural"),
                  ("Madhur, male (Microsoft Hindi)", "hi-IN-MadhurNeural"),
                  ("Andrew, male (Microsoft multilingual)", "en-US-AndrewMultilingualNeural"),
                  ("Brian, male (Microsoft multilingual)", "en-US-BrianMultilingualNeural"),
                  ("Ava, female (Microsoft multilingual)", "en-US-AvaMultilingualNeural"),
                  ("Emma, female (Microsoft multilingual)", "en-US-EmmaMultilingualNeural")]
HI_GEMINI_VOICES = [("Charon, male, calm (Google Gemini)", "Charon"), ("Puck, male, upbeat (Google Gemini)", "Puck"),
                    ("Kore, female, firm (Google Gemini)", "Kore"), ("Aoede, female, warm (Google Gemini)", "Aoede")]


def _gemini_tts(text, voice_name, mp3, key, lang="Hindi"):
    """Google Gemini text-to-speech (free tier with the existing Gemini key). Returns True on success."""
    import base64
    import subprocess
    import tempfile
    from .common import ffmpeg_exe
    models = []
    try:
        r = requests.get("https://generativelanguage.googleapis.com/v1beta/models?pageSize=200", headers={"x-goog-api-key": key}, timeout=30)
        models = [m["name"].split("/")[-1] for m in r.json().get("models", []) if "tts" in m.get("name", "")]
    except Exception as e:
        log(f"Gemini model list failed: {e}")
    models = sorted(models, key=lambda n: ("pro" in n, "preview" in n)) or ["gemini-2.5-flash-preview-tts"]
    body = {"contents": [{"parts": [{"text": f"Read this aloud in {lang} like an excited, curious storyteller "
                                              "explaining an amazing fact to a friend, at a lively pace: " + text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"],
                                 "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_name}}}}}
    for model in models[:3]:
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                              headers={"x-goog-api-key": key}, json=body, timeout=120)
            data = r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]["data"]
            pcm = os.path.join(tempfile.gettempdir(), "gemini_voice.pcm")
            with open(pcm, "wb") as f:
                f.write(base64.b64decode(data))
            subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", pcm,
                            "-b:a", "128k", mp3], check=True)
            return True
        except Exception as e:
            log(f"Gemini voice {voice_name} with {model} failed: {type(e).__name__} {str(e)[:150].replace(key, '***')}")
    return False


def hindi_voices():
    """Run workflow > task: hindi_voices - the same Hindi line read by every free Hindi-capable voice, sent to
    Telegram so the owner can pick the Kya Sach Hai? voice by ear. Changes nothing by itself."""
    import asyncio
    import tempfile
    from .voice import _tts
    cfg = load_config()
    rate = cfg.get("hindi_voice_speed", "+18%")
    tg.send_message(CHAT, "🇮🇳🎙️ Hindi voice audition for Kya Sach Hai?\nSame line, different voices. Listen and tell "
                          f"Claude the number you like best. (Now in use: {cfg.get('hindi_voice', 'hi-IN-MadhurNeural')})")
    n = 0
    for label, v in HI_EDGE_VOICES:
        n += 1
        mp3 = os.path.join(tempfile.gettempdir(), f"hi_sample_{n}.mp3")
        try:
            asyncio.run(_tts(HI_SAMPLE, v, rate, "+0Hz", mp3))
            tg.send_audio(CHAT, mp3, f"#{n} {label}", title=f"{n} {v}")
        except Exception as e:
            log(f"Hindi sample {v} failed: {e}")
            tg.send_message(CHAT, f"#{n} {label}: could not be made ({str(e)[:80]})")
    key = cfg.get("gemini_api_key", "").strip()
    for label, v in HI_GEMINI_VOICES:
        n += 1
        mp3 = os.path.join(tempfile.gettempdir(), f"hi_sample_{n}.mp3")
        if key and _gemini_tts(HI_SAMPLE, v, mp3, key):
            tg.send_audio(CHAT, mp3, f"#{n} {label}", title=f"{n} Gemini {v}")
        else:
            tg.send_message(CHAT, f"#{n} {label}: not available on our free Gemini key")


EN_SAMPLE = ("This frog hides its own blood. When a glass frog falls asleep, it pulls almost ninety percent of its red "
             "blood cells into its liver, and its whole body turns nearly see-through. How cool is that?")
EN_EDGE_VOICES = [("Andrew Multilingual, male (our usual voice)", "en-US-AndrewMultilingualNeural"),
                  ("Brian Multilingual, male, relaxed (Microsoft)", "en-US-BrianMultilingualNeural"),
                  ("Andrew, male, clear (Microsoft, current backup)", "en-US-AndrewNeural"),
                  ("Ryan, male, British narrator (Microsoft)", "en-GB-RyanNeural")]
EN_GEMINI_VOICES = [("Charon, male, calm storyteller (Google Gemini)", "Charon"),
                    ("Fenrir, male, excited (Google Gemini)", "Fenrir"),
                    ("Orus, male, firm documentary (Google Gemini)", "Orus")]


def english_voices():
    """Run workflow > task: english_voices - the same English line read by the best free voices, sent to Telegram
    so the owner can pick the Hidden Facts HQ voice by ear. Changes nothing by itself."""
    import asyncio
    import tempfile
    from .voice import _tts
    cfg = load_config()
    rate = cfg.get("voice_speed", "+4%")
    tg.send_message(CHAT, "🇬🇧🎙️ English voice audition for Hidden Facts HQ\nSame line, different voices. Listen and tell "
                          "Claude the number you like best.")
    n = 0
    for label, v in EN_EDGE_VOICES:
        n += 1
        mp3 = os.path.join(tempfile.gettempdir(), f"en_sample_{n}.mp3")
        try:
            asyncio.run(_tts(EN_SAMPLE, v, rate, cfg.get("voice_pitch", "+0Hz"), mp3))
            tg.send_audio(CHAT, mp3, f"#{n} {label}", title=f"{n} {v}")
        except Exception as e:
            log(f"English sample {v} failed: {e}")
            tg.send_message(CHAT, f"#{n} {label}: could not be made right now ({str(e)[:80]})")
    key = cfg.get("gemini_api_key", "").strip()
    for label, v in EN_GEMINI_VOICES:
        n += 1
        mp3 = os.path.join(tempfile.gettempdir(), f"en_sample_{n}.mp3")
        if key and _gemini_tts(EN_SAMPLE, v, mp3, key, lang="English"):
            tg.send_audio(CHAT, mp3, f"#{n} {label}", title=f"{n} Gemini {v}")
        else:
            tg.send_message(CHAT, f"#{n} {label}: not available right now")


def check():
    """Shows which YouTube channel, Facebook Page and Instagram account each channel will post to."""
    from . import growth, youtube_upload
    lines = ["🔎 Connection check"]
    for ch, label in (("en", "🇬🇧 Hidden Facts HQ (English)"), ("hi", "🇮🇳 Kya Sach Hai? (Hindi)")):
        lines += ["", label]
        with channel_env(ch):
            try:
                youtube_upload.prepare_token() or (_ for _ in ()).throw(RuntimeError("not connected"))
                r = youtube_upload._service().channels().list(part="snippet", mine=True).execute()
                lines.append("YouTube: " + ", ".join(i["snippet"]["title"] for i in r.get("items", [])))
            except Exception as e:
                lines.append(f"YouTube: ❌ {str(e)[:120]}")
            try:
                pg = growth._meta(os.environ.get("META_PAGE_ID", "").strip() or "me", fields="name")
                lines.append(f"Facebook: {pg['name'] if pg else '❌ not connected'}")
            except Exception as e:
                lines.append(f"Facebook: ❌ {str(e)[:120]}")
            try:
                ig = os.environ.get("IG_USER_ID", "").strip()
                lines.append("Instagram: @" + growth._meta(ig, fields="username")["username"] if ig else "Instagram: ❌ not connected")
            except Exception as e:
                lines.append(f"Instagram: ❌ {str(e)[:120]}")
    msg = "\n".join(lines)
    log(msg)
    tg.send_message(CHAT, msg)


PIP = ("Pip, a tiny round fluffy white cloud with big sparkling kind eyes, rosy pink cheeks and a small happy "
       "smile, the same cute character in every picture")
KIDS_SAMPLE = {
    "title": "Pip the Little Cloud", "theme": "nature", "series_tag": "Bedtime Stories #1",
    "hook": "High above the green hills lived Pip, the smallest cloud in the whole sky.",
    "body": ["Every morning, the big clouds rained on the flowers, and the flowers smiled.",
             "But Pip never rained. Pip was scared.",
             "What if my raindrops are too tiny, Pip whispered.",
             "One hot day, a little sunflower drooped her head. She was so very thirsty.",
             "Pip looked around. The big clouds were far, far away.",
             "So Pip took a deep breath, and gave everything he had.",
             "Plip, plop, plip! Tiny drops danced down onto the sunflower.",
             "She lifted her head and smiled the biggest smile in the garden."],
    "cta": "And Pip learned that even the smallest helper can make the biggest difference.",
    "art": [f"{PIP} floating alone high above rolling green hills at sunrise, wide shot",
            f"big friendly grey rain clouds raining gently on a colourful flower meadow, flowers smiling, {PIP} watching from the side",
            f"{PIP} hiding shyly behind a rainbow, looking nervous",
            f"close-up of {PIP} looking worried, whispering, tiny sparkles around him",
            "a small cute sunflower with a sweet face drooping her head in hot sunshine, cracked dry ground, a little garden",
            f"{PIP} looking around a wide empty blue sky, the big clouds tiny and far away on the horizon",
            f"{PIP} puffing up bravely with eyes closed, taking a deep breath, determined",
            f"{PIP} raining tiny sparkling raindrops onto the little sunflower, drops bouncing, joyful",
            f"the happy sunflower standing tall with the biggest smile, {PIP} smiling above, colourful garden",
            f"{PIP} and the sunflower smiling at each other at golden sunset, warm glow, peaceful"],
    "labels": [], "emojis": [],
}


def doc_preview():
    """Run workflow > task: doc_preview - makes this week's documentary now as an UNLISTED YouTube video
    (only people with the link can watch it) and sends the link to Telegram, so you can judge it first."""
    from . import documentary, growth
    st = _state()
    items = growth.doc_candidates(st)
    cfg = load_config()
    if os.environ.get("DOC_PREVIEW_SHORT", "1") == "1":
        cfg["doc_max_parts"] = 10  # ~3-minute preview: enough to judge the style, uses far fewer AI pictures
    documentary.make_and_upload(st, CHAT, items[:8], cfg, growth._yt(), "unlisted")
    write_json(STATE_PATH, st)


def kids_sample():
    """One sample storybook video for a kids channel - sent to Telegram only, never posted."""
    import random as _r
    import tempfile
    from . import aiart, music, render, thumbnail, voice
    cfg = dict(load_config(), channel_name="")
    work = tempfile.mkdtemp(prefix="kids_")
    seed = 4242
    script = dict(KIDS_SAMPLE)
    aiart.STYLE = ("children's picture-book illustration, soft watercolour and gouache textures, cute rounded "
                   "shapes, warm pastel colours, gentle soft light, cosy and magical, high quality storybook art, "
                   "vertical 9:16 frame, the character large and centred, absolutely no text, no letters, no watermark")
    text = " ".join([script["hook"], *script["body"], script["cta"]])
    wav, vdur, words = voice.narrate(text, cfg, work, voices=["en-US-AvaMultilingualNeural", "en-US-JennyNeural"],
                                     rate="-6%", pitch="+0Hz")
    duration = vdur + 1.0
    mus = music.pick_music(duration, seed, work)
    scenes = render.plan_scenes(script, words, duration, _r.Random(seed))
    aiart.plan(script, scenes, cfg, seed, work)
    pool = [sc["media"] for sc in scenes if sc.get("media")]
    if not pool:
        tg.send_message(CHAT, "⚠️ Kids sample: the free AI picture allowance is used up for today - "
                              "it resets at 5 PM Edmonton time. Try again after that.")
        return
    for k, sc in enumerate(scenes):
        if not sc.get("media"):
            sc["media"] = dict(pool[k % len(pool)])
    thumb = thumbnail.make(dict(script, thumb="PIP THE LITTLE CLOUD"), scenes, cfg, seed, os.path.join(work, "cover.jpg"))
    out = os.path.join(work, "video.mp4")
    render.render(script, scenes, words, duration, wav, mus, out, cfg, seed, workdir=work, thumb=thumb)
    tg.send_video(CHAT, out, "🧸 KIDS CHANNEL SAMPLE (not posted)\n\nPip the Little Cloud - an original "
                             "storybook-style bedtime story. Free AI pictures + camera motion + warm narrator.")
    log("Kids sample sent to Telegram.")


def _growth_now(job):
    """Manual run from GitHub (Run workflow > task: stats / weekly / report)."""
    from . import growth
    st = _state()
    privacy = os.environ.get("YOUTUBE_PRIVACY") or load_config().get("youtube_privacy", "public")
    growth.collect_stats(st)
    if job == "weekly":
        growth.compilation(st, CHAT, privacy)
    elif job == "report":
        growth.weekly_report(st, CHAT)
    write_json(STATE_PATH, st)
    diary.flush()


def _growth_jobs(cfg):
    """Daily stats, Sunday long video and Sunday report - run in quiet ticks only."""
    from zoneinfo import ZoneInfo
    from . import growth
    now = dt.datetime.now(ZoneInfo(cfg.get("timezone", "America/Edmonton")))
    today, week = now.strftime("%Y-%m-%d"), now.strftime("%G-W%V")
    st = _state()
    jobs = []
    if st.get("stats_day") != today and now.hour >= 5:
        jobs.append(("stats_day", today, lambda: growth.collect_stats(st)))
        if hindi.enabled():
            jobs.append(("stats_day_hi", today, lambda: _in_hi(lambda: growth.collect_stats(st, key="history_hi"))))
    # Dec 16 (owner): a failed upload is tried again ONLY at the channel's watch time, never at a random hour -
    # English: 4-8 PM Alberta (our English post time, US evening); Hindi: 7-10 PM India time. Once a day each.
    en_watch = 16 <= now.hour < 20
    block = today
    if en_watch and st.get("repost_block") != block and any(str((h.get("links") or {}).get("YouTube", "")).startswith("FAILED")
                                               and h.get("file_id") for h in st.get("history", [])[-30:]):
        jobs.append(("repost_block", block, lambda: repost(st)))  # e.g. YouTube's daily upload limit
    if en_watch and st.get("ig_retry_block") != block and any(
            str((h.get("links") or {}).get("Instagram", "")).startswith("FAILED") and h.get("ig_tries", 0) < 3
            for h in st.get("history", [])[-12:]):
        jobs.append(("ig_retry_block", block, lambda: retry_instagram(st, keys=("history",))))
    from zoneinfo import ZoneInfo
    ist = dt.datetime.now(ZoneInfo("Asia/Kolkata"))  # Dec 16 (owner): Hindi Instagram retries at India's evening watch time
    if not _ig_paused("hi") and 19 <= ist.hour < 22 and st.get("ig_retry_block_hi") != ist.strftime("%Y-%m-%d") and any(
            str((h.get("links") or {}).get("Instagram", "")).startswith("FAILED") and h.get("ig_tries", 0) < 3
            for h in st.get("history_hi", [])[-12:]):
        jobs.append(("ig_retry_block_hi", ist.strftime("%Y-%m-%d"), lambda: retry_instagram(st, keys=("history_hi",))))
    if st.get("comments_day") != today and now.hour >= 17:
        jobs.append(("comments_day", today, lambda: growth.comment_digest(st, CHAT)))
    # early Sunday (after 1 AM): the free AI-picture allowance is still fresh for the documentary
    # 2026-W47 skipped: two hand-picked documentaries (waterfall + torpedo) were scheduled for this week instead
    if (now.weekday() == 6 and now.hour >= 1 and st.get("compile_week") != week and cfg.get("weekly_video", True)
            and _doc_week(week)):
        privacy = os.environ.get("YOUTUBE_PRIVACY") or cfg.get("youtube_privacy", "public")
        jobs.append(("compile_week", week, lambda: growth.compilation(st, CHAT, privacy)))
    if (st.get("hi_doc_due") and st.get("hi_doc_done") != st["hi_doc_due"] and hindi.enabled()
            and cfg.get("hindi_doc", True)):  # Dec 10: the Hindi version of the documentary, right after the English one
        privacy = os.environ.get("YOUTUBE_PRIVACY") or cfg.get("youtube_privacy", "public")
        jobs.append(("hi_doc_done", st["hi_doc_due"], lambda: _in_hi(lambda: __import__(
            "factory.documentary", fromlist=["x"]).make_hindi_and_upload(st, CHAT, cfg, growth._yt(), privacy))))
    if st.get("report_now"):
        st.pop("report_now")
        if st.get("stats_day") == today:  # numbers not fresh yet today? get them first
            jobs.append(("stats_at_report", today, lambda: growth.collect_stats(st)))
        sunday_evening = now.weekday() == 6 and now.hour >= 19
        jobs.append(("report_week" if sunday_evening else "last_report", week if sunday_evening else today,
                     lambda: growth.weekly_report(st, CHAT)))
    elif now.weekday() == 6 and now.hour >= 19 and st.get("report_week") != week:
        jobs.append(("report_week", week, lambda: growth.weekly_report(st, CHAT)))
        if hindi.enabled():
            jobs.append(("report_week_hi", week, lambda: _in_hi(lambda: growth.weekly_report(
                st, CHAT, key="history_hi", label="🇮🇳 HINDI CHANNEL · "))))
    for key, value, fn in jobs:
        st[key] = value  # mark first, so a failing job is not retried every 15 minutes
        write_json(STATE_PATH, st)
        try:
            fn()
        except Exception:
            log(f"{key} job failed:\n{traceback.format_exc()}")
        write_json(STATE_PATH, st)
    if jobs:
        diary.flush()


def _doc_week(week):
    """Documentary every Sunday again (owner's call, Dec 1). Set "doc_every_other_week": true in config.json to
    go back to even ISO weeks only."""
    if not load_config().get("doc_every_other_week", False):
        return True
    try:
        return int(week.split("-W")[1]) % 2 == 0
    except (IndexError, ValueError):
        return True


def _reserve_ai_for_doc():
    """From the daily reset of the free AI pictures (00:00 UTC = Saturday evening in Alberta) until the Sunday
    documentary is made, the Shorts use real photos and clips, so the documentary gets fresh AI pictures."""
    try:
        from zoneinfo import ZoneInfo
        from . import aiart
        week = dt.datetime.now(ZoneInfo(load_config().get("timezone", "America/Edmonton"))).strftime("%G-W%V")
        if (dt.datetime.utcnow().weekday() == 6 and _state().get("compile_week") != week
                and _doc_week(week)):
            aiart.RESERVE = True
            log("Documentary day: Shorts use real photos/clips, the free AI pictures are kept for the documentary.")
    except Exception as e:
        log(f"(AI reserve check skipped: {str(e)[:100]})")


def hindi_doc_redo():
    """Run workflow > task: hindi_doc_redo - makes this week's Hindi documentary again with the fixes (owner, Dec 13),
    as an UNLISTED video for checking first. Needs this week's documentary pictures (GitHub cache, same ISO week)."""
    from . import documentary, growth
    st, cfg = _state(), load_config()
    _in_hi(lambda: documentary.make_hindi_and_upload(st, CHAT, cfg, growth._yt(), "unlisted"))
    write_json(STATE_PATH, st)


def clip_sample():
    """Run workflow > task: clip_sample - ONE regular Short made with real footage (the Dec 16 test), NEVER posted:
    video, cover and plan go to the 'clip-sample' branch for MOE to check first."""
    import subprocess
    import tempfile
    from . import make_videos, writer
    cfg = dict(load_config(), real_clips_chance=1.0)
    used_before = read_json(writer.USED, [])
    writer.TOPIC_QUEUE = os.path.join(DATA, "_no_queue.json")  # the sample picks its own topic (queued ones are rare)
    vid = None
    for attempt in range(4):  # topics without stock footage fall back to AI pictures - try another topic
        vid = make_videos.make_one(cfg)
        if vid and read_json(os.path.join(REVIEW, vid, "post.json"), {}).get("visual_mode") == "real":
            break
        log(f"clip sample: attempt {attempt + 1} had no real footage - trying another topic")
        if vid:
            shutil.rmtree(os.path.join(REVIEW, vid), ignore_errors=True)
        vid = None
    write_json(writer.USED, used_before)  # a sample does not use up a topic
    if not vid:
        log("clip sample: no topic with enough real footage in 4 tries (see above)")
        return
    src, out = os.path.join(REVIEW, vid), tempfile.mkdtemp(prefix="clipsample_")
    for f in ("video.mp4", "cover.jpg", "plan.json", "post.json"):
        if os.path.exists(os.path.join(src, f)):
            shutil.copy(os.path.join(src, f), out)
    hdr = subprocess.run(["git", "config", "--get", "http.https://github.com/.extraheader"],
                         capture_output=True, text=True).stdout.strip()
    url = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True).stdout.strip()
    g = ["git", "-C", out]
    subprocess.run(g + ["init", "-q", "-b", "clip-sample"], check=True)
    subprocess.run(g + ["config", "user.name", "video-factory-bot"], check=True)
    subprocess.run(g + ["config", "user.email", "factory-bot@users.noreply.github.com"], check=True)
    if hdr:
        subprocess.run(g + ["config", "http.https://github.com/.extraheader", hdr], check=True)
    subprocess.run(g + ["add", "-A"], check=True)
    subprocess.run(g + ["commit", "-q", "-m", "Real-clip sample Short (not posted)"], check=True)
    subprocess.run(g + ["push", "-q", "-f", url, "clip-sample:clip-sample"], check=True, timeout=300)
    shutil.rmtree(src, ignore_errors=True)
    log("clip sample pushed to the 'clip-sample' branch (not posted)")


def anim(task):
    """Animated-explainer sample (owner, Dec 13): anim_sample | anim_redo_3_4 | anim_revid_2 | anim_reassemble.
    Never posts: the result goes to the 'anim-sample' branch for checking first."""
    from . import anim_sample
    nums = [int(x) for x in task.split("_")[2:] if x.isdigit()]
    anim_sample.run(redo=nums if task.startswith("anim_redo") else None,
                    revid=nums if task.startswith("anim_revid") else None,
                    reassemble=task == "anim_reassemble")


if __name__ == "__main__":
    if sys.argv[1].startswith(("fal_resume:", "fal_limit:", "fal_settle:")) or sys.argv[1] == "fal_report":
        __import__("factory.afc_lab", fromlist=["x"]).fal_admin(sys.argv[1])  # (owner, Dec 23)
        sys.exit(0)
    if sys.argv[1].startswith("afc_lab"):  # AFC technical tests (owner, Dec 23) - one approved step at a time
        __import__("factory.afc_lab", fromlist=["x"]).run(sys.argv[1])
        sys.exit(0)
    if sys.argv[1].startswith("comedy_"):  # comedy channel samples (owner, Dec 17) - never posted
        __import__("factory.comedy", fromlist=["x"]).run(sys.argv[1])
        sys.exit(0)
    if sys.argv[1].startswith("anim_"):
        anim(sys.argv[1])
        sys.exit(0)
    if sys.argv[1].startswith(("yt_frames:", "yt_setthumb:")):  # owner, Dec 23: new thumbnails for old videos
        # yt_frames:<id>  -> YouTube's own still frames of that video go to the 'thumb-work' branch for Claude to design
        # yt_setthumb:<id>~en|hi -> uploads thumb-work/<id>/thumb.jpg as that video's thumbnail (owner-approved)
        import subprocess
        import tempfile
        from . import eel_real as E
        from . import youtube_upload
        task, arg = sys.argv[1].split(":", 1)
        vid, _, ch = arg.partition("~")
        hdr, url = E._git_auth()
        d = tempfile.mkdtemp(prefix="tw_")
        g = lambda *a: subprocess.run(["git", "-C", d, *a], capture_output=True, text=True, timeout=180)
        g("init", "-q")
        g("config", "user.name", "video-factory-bot")
        g("config", "user.email", "factory-bot@users.noreply.github.com")
        if hdr:
            g("config", "http.https://github.com/.extraheader", hdr)
        if g("fetch", "-q", "--depth", "1", url, "thumb-work").returncode == 0:
            g("checkout", "-q", "-b", "thumb-work", "FETCH_HEAD")
        else:
            g("checkout", "-q", "--orphan", "thumb-work")
        os.makedirs(os.path.join(d, vid), exist_ok=True)
        if task == "yt_frames":
            got = []
            for n in ("maxres1", "maxres2", "maxres3", "maxresdefault", "hq1", "hq2", "hq3"):
                r = requests.get(f"https://i.ytimg.com/vi/{vid}/{n}.jpg", timeout=30)
                if r.status_code == 200 and len(r.content) > 5000:
                    open(os.path.join(d, vid, f"{n}.jpg"), "wb").write(r.content)
                    got.append(n)
            g("add", "-A")
            g("commit", "-q", "-m", f"frames of {vid}")
            r = g("push", "-q", url, "thumb-work:thumb-work")
            log(f"YouTube frames of {vid}: {', '.join(got) or 'none'} (push {'ok' if r.returncode == 0 else r.stderr[-120:]})")
        else:
            thumb = os.path.join(d, vid, "thumb.jpg")
            if not os.path.exists(thumb):
                raise SystemExit(f"no thumb-work/{vid}/thumb.jpg")
            with channel_env(ch or "en"):
                if not youtube_upload.prepare_token():
                    raise SystemExit("no YouTube sign-in for this channel")
                youtube_upload.set_thumbnail(vid, thumb)
            msg = f"🖼 New thumbnail set on YouTube ({ch or 'en'}): https://youtube.com/watch?v={vid}"
            log(msg)
            if CHAT:
                tg.send_message(CHAT, msg)
        sys.exit(0)
    if sys.argv[1] == "meta_check":  # owner, Dec 22: after renewing the Meta keys - reads only, never posts
        import datetime as _dt
        out = []
        for ch, label in (("en", "Hidden Facts HQ"), ("hi", "Kya Sach Hai?")):
            with channel_env(ch):
                tok = os.environ.get("META_PAGE_TOKEN", "").strip()
                pid, ig = os.environ.get("META_PAGE_ID", "").strip(), os.environ.get("IG_USER_ID", "").strip()
                G = "https://graph.facebook.com/v24.0"
                try:
                    pg = requests.get(f"{G}/{pid}", params={"fields": "name", "access_token": tok}, timeout=30).json()
                    igr = requests.get(f"{G}/{ig}", params={"fields": "username", "access_token": tok}, timeout=30).json()
                    dbg = requests.get(f"{G}/debug_token", params={"input_token": tok, "access_token": tok},
                                       timeout=30).json().get("data", {})
                    exp = dbg.get("expires_at")
                    exp_s = "never" if exp == 0 else (_dt.datetime.utcfromtimestamp(exp).strftime("%Y-%m-%d") if exp else "?")
                    dax = dbg.get("data_access_expires_at")
                    dax_s = _dt.datetime.utcfromtimestamp(dax).strftime("%Y-%m-%d") if dax else "?"
                    out.append(f"{label}: Facebook page = {pg.get('name') or ('ERROR ' + str(pg.get('error', {}).get('message', ''))[:80])}; "
                               f"Instagram = @{igr.get('username') or ('ERROR ' + str(igr.get('error', {}).get('message', ''))[:80])}; "
                               f"key valid = {dbg.get('is_valid')}, expires = {exp_s}, data access until = {dax_s}, "
                               f"type = {dbg.get('type')}")
                except Exception as e:
                    out.append(f"{label}: check failed ({str(e)[:120]})")
        msg = "🔑 Meta key check (nothing was posted):\n" + "\n".join(out)
        log(msg)
        if CHAT:
            tg.send_message(CHAT, msg)
        sys.exit(0)
    if sys.argv[1].startswith("yt_private:"):  # yt_private:<id>,<id>~hi - hide repeats (owner-approved, reversible)
        from . import youtube_upload
        ids, _, ch = sys.argv[1].split(":", 1)[1].partition("~")
        done = []
        with channel_env(ch or "en"):
            if not youtube_upload.prepare_token():
                raise SystemExit("no YouTube sign-in for this channel")
            for vid in [x for x in ids.split(",") if x]:
                try:
                    done.append(f"🔒 {youtube_upload.set_private(vid)} ({vid})")
                except Exception as e:
                    done.append(f"❌ {vid}: {str(e)[:120]}")
        msg = f"YouTube ({ch or 'en'}): made Private (undo any time in Studio):\n" + "\n".join(done)
        log(msg)
        if CHAT:
            tg.send_message(CHAT, msg)
        sys.exit(0)
    if sys.argv[1].startswith("ig_probe:"):  # ig_probe:<folder/file on real-shorts>~hi - uploads, NEVER publishes
        from . import meta_upload, real_shorts
        rel, _, ch = sys.argv[1].split(":", 1)[1].partition("~")
        real_shorts._pull()
        with channel_env(ch or "en"):
            res = meta_upload.probe(os.path.join(real_shorts.OUT, rel), os.environ["IG_USER_ID"],
                                    os.environ["META_PAGE_TOKEN"])
        msg = f"🔬 Instagram test of {rel} ({ch or 'en'}) - nothing was posted:\n" + \
              "\n".join(f"{k}: {v}" for k, v in res)
        log(msg)
        if CHAT:
            tg.send_message(CHAT, msg)
        sys.exit(0)
    if sys.argv[1].startswith("real_"):  # real_make | real_ok:<slug> | real_no:<slug>
        from . import real_shorts
        a = sys.argv[1]
        if a == "real_make":
            real_shorts.make((lambda m: tg.send_message(CHAT, m)) if CHAT else None)
        elif a.startswith("real_recut:"):  # real_recut:<slug>~OPTIONAL_NEW_HINDI_HOOK
            slug, _, rest = a.split(":", 1)[1].partition("~")  # real_recut:<slug>~HOOK~5=Samotherium,8=Okapi
            hook, _, wk = rest.partition("~")
            wiki = {int(k): v for k, _, v in (x.partition("=") for x in wk.split(",") if "=" in x)}
            real_shorts.recut(slug, hook.replace("_", " ") or None, wiki)
        elif a.startswith("real_fix:"):  # real_fix:<slug> = stricter fact-check + re-cut with the same pictures
            real_shorts.fix(a.split(":", 1)[1])
        elif a.startswith("real_redo:"):  # real_redo:<slug> = make that topic again with the newest rules
            real_shorts.redo(a.split(":", 1)[1])
        elif a.startswith("real_rehi:"):  # real_rehi:<slug>~NEW_HINDI_HOOK (underscores = spaces, shell-safe)
            slug, _, hook = a.split(":", 1)[1].partition("~")
            real_shorts.rehindi(slug, hook.replace("_", " "))
        else:
            real_shorts.decide(a.split(":", 1)[1], a.startswith("real_ok"))
        sys.exit(0)
    if sys.argv[1].startswith("eel_"):  # realistic Moray eel Short, made in checked steps (owner, Dec 14)
        __import__("factory.eel_real", fromlist=["x"]).run(sys.argv[1])
        sys.exit(0)
    _reserve_ai_for_doc()
    {"make": make, "poll": poll, "tick": tick, "repost": repost, "clear": clear_pending, "hindi_test": hindi_test, "voices": voices, "hindi_voices": hindi_voices, "english_voices": english_voices, "check": check, "kids_sample": kids_sample, "doc_preview": doc_preview, "hindi_make": make_hindi_only, "hindi_doc_redo": hindi_doc_redo, "clip_sample": clip_sample,
     "comments": lambda: __import__("factory.growth", fromlist=["x"]).comment_digest(_state(), CHAT), "stats": lambda: _growth_now("stats"), "playlists": playlists,
     "weekly": lambda: _growth_now("weekly"), "report": lambda: _growth_now("report")}[sys.argv[1]]()
