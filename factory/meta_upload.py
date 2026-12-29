"""Agent 9 - The Publisher (Instagram Reels + Facebook Page Reels) via the official Meta Graph API.
Needs: META_PAGE_ID, META_PAGE_TOKEN (long-lived Page token) and IG_USER_ID
(see CLOUD SETUP GUIDE.txt, part 5 - META_SETUP.bat prints all three for you)."""
import json
import os
import time

import requests

from .common import log

VER = os.environ.get("META_GRAPH_VERSION", "v24.0")
G = f"https://graph.facebook.com/{VER}"


def _check(r):
    try:
        data = r.json()
    except ValueError:
        r.raise_for_status()
        return {}
    if r.status_code >= 400 or "error" in data:
        raise RuntimeError(f"Meta API error: {data.get('error', data)}")
    return data


# Owner, Dec 29 (account protection): classify Meta errors. Only technical problems are retried, and only with a
# technical fix (re-encode, safe audio). Policy/duplicate/auth/permission errors stop at once; rate limits stop this run.
AUTH_CODES = {102, 190, 458, 459, 460, 463, 464, 467, 492}
RATE_CODES = {4, 17, 32, 341, 613, 80001, 80002, 80003, 80004, 80005, 80006, 80008, 80014}
POLICY_WORDS = ("spam", "restrict", "community standard", "violat", "blocked", "suspend", "disabled", "duplicate",
                "not allowed", "integrity", "checkpoint", "confirm you", "unusual activity")


def classify_error(err):
    """'auth' | 'permission' | 'rate_limit' | 'policy' | 'processing' | 'processing_final' | 'transient' | 'unknown'.
    Retryable: 'processing' (technical fix only), 'transient', 'unknown'. Never retried: auth, permission, policy,
    rate_limit (stop calling for this run, as Meta's rate-limit guide asks) and processing_final (Meta: retriable false)."""
    import re as _re
    t = str(err).lower()
    for kind in ("policy", "auth", "permission", "rate_limit", "processing_final"):  # already classified (StopInstagram message)
        if t.startswith(kind + ":") or t.startswith("failed: " + kind + ":"):
            return kind
    if "'retriable': false" in t or '"retriable": false' in t or "'is_transient': false" in t:
        # Meta's explicit "not retriable" wins over every other reading (policy/auth/permission are final anyway)
        if any(w in t for w in POLICY_WORDS):
            return "policy"
        return "processing_final"
    codes = {int(c) for c in _re.findall(r"['\"]?(?:code|error_subcode)['\"]?\s*[:=]\s*(\d+)", t)}
    if any(w in t for w in POLICY_WORDS) or 368 in codes or 506 in codes:
        return "policy"
    if codes & AUTH_CODES or "oauthexception" in t and ("token" in t or "session" in t):
        return "auth"
    if 10 in codes or any(200 <= c <= 299 for c in codes) or "permission" in t:
        return "permission"
    if codes & RATE_CODES or "too many calls" in t or "rate limit" in t or "request limit" in t:
        return "rate_limit"
    if "2207076" in t or "processingfailederror" in t or "processing failed" in t:
        # Meta's own "retriable": false means the same request must not be sent again
        return "processing_final" if ("'retriable': false" in t or '"retriable": false' in t) else "processing"
    if codes & {1, 2} or any(w in t for w in ("timed out", "timeout", "connection", "internal server error",
                                              "service unavailable", "bad gateway", "temporarily unavailable")):
        return "transient"
    return "unknown"


FINAL = ("policy", "auth", "permission", "rate_limit", "processing_final")


class StopInstagram(RuntimeError):
    """Raised when an Instagram error must not be retried (policy, duplicate, auth, permission, rate limit)."""


def _stop_if_final(e):
    kind = classify_error(e)
    if kind in FINAL:
        log(f"  Instagram: '{kind}' error - no further attempts for this reel: {str(e)[:160]}")
        raise StopInstagram(f"{kind}: {str(e)[:300]}") from e
    return kind


TRIAL = True  # Instagram "trial reels" (owner, Dec 10): tried again; on error code 10 it falls back to a normal reel
WANT_TRIAL = False  # set per video by the publisher: only videos marked "ig_trial" go out as trial reels
COVER_URL = None  # owner, Dec 22: public link of our click-pull cover - Instagram shows it as the Reel's cover
COVER_PATH = None  # the cover picture itself (owner: NEVER fall back to the plain first frame - try other ways)


def _create(ig_user_id, data):
    """Create the Reel container - as a trial reel when allowed, otherwise a normal reel."""
    global TRIAL
    if TRIAL and WANT_TRIAL:
        try:
            trial = dict(data, trial_params=json.dumps({"graduation_strategy": "SS_PERFORMANCE"}))
            trial.pop("share_to_feed", None)
            return _check(requests.post(f"{G}/{ig_user_id}/media", data=trial, timeout=60))
        except Exception as e:
            log(f"  trial reel not accepted ({str(e)[:120]}) - posting as a normal reel")
            TRIAL = False
    return _check(requests.post(f"{G}/{ig_user_id}/media", data=data, timeout=60))


def find_existing(ig_user_id, token, caption, limit=15):
    """Owner, Dec 29: the permalink of a recent post on this account with the same caption start, or None.
    Read-only check used before any retry, so an upload that really went through is never posted twice."""
    key = " ".join(str(caption or "").split())[:60].lower()
    if not key:
        return None
    try:
        d = _check(requests.get(f"{G}/{ig_user_id}/media", params={
            "fields": "id,permalink,caption,timestamp", "limit": str(limit), "access_token": token}, timeout=30))
    except Exception as e:
        log(f"  (could not check existing Instagram posts: {str(e)[:120]})")
        raise StopInstagram(f"unknown: could not verify whether the reel already exists - not retrying ({str(e)[:120]})")
    for m in d.get("data", []):
        if " ".join(str(m.get("caption") or "").split())[:60].lower() == key:
            return m.get("permalink") or f"instagram media {m.get('id')}"
    return None


def _publish_checked(cid, ig_user_id, token, caption=""):
    """media_publish, but an unclear failure (timeout, connection, unknown) is checked first: if the container
    was in fact PUBLISHED, return that post instead of letting a retry post it a second time."""
    try:
        pub = _check(requests.post(f"{G}/{ig_user_id}/media_publish", data={"creation_id": cid, "access_token": token}, timeout=60))
    except Exception as e:
        if classify_error(e) in FINAL:
            raise
        log(f"  Instagram publish unclear ({str(e)[:120]}) - checking whether it went through")
        st = {}
        for wait in (0, 10):  # look twice: a slow publish may still be finishing
            time.sleep(wait)
            try:
                st = _check(requests.get(f"{G}/{cid}", params={"fields": "status_code", "access_token": token}, timeout=30))
            except Exception:
                st = {}
            if st.get("status_code") == "PUBLISHED":
                break
        if st.get("status_code") == "PUBLISHED" or (not st and find_existing(ig_user_id, token, caption)):
            url = find_existing(ig_user_id, token, caption) or f"instagram container {cid} (published)"
            log(f"  it had been published after all: {url}")
            return url
        if not st:  # cannot tell: stop instead of risking a duplicate
            raise StopInstagram(f"unknown: publish result could not be verified - not retrying ({str(e)[:120]})")
        raise
    link = _check(requests.get(f"{G}/{pub['id']}", params={"fields": "permalink", "access_token": token}, timeout=30))
    url = link.get("permalink", f"instagram media {pub['id']}")
    log(f"  posted to Instagram: {url}")
    return url


def _plain(caption):
    """Diagnostic variant: first sentence only - no hashtags, emojis or line breaks."""
    import re
    first = re.split(r"\n", caption.strip())[0]
    first = re.sub(r"#\w+", "", first)
    first = re.sub(r"[^\w\s.,!?'’:;()\-]", "", first)
    return re.sub(r"\s{2,}", " ", first).strip()[:150] or "New video"


def _instagram_once(video_path, caption, ig_user_id, token, plain=False):
    size = os.path.getsize(video_path)
    data = {"media_type": "REELS", "upload_type": "resumable", "caption": caption[:2200], "thumb_offset": "0",
            "share_to_feed": "true", "is_ai_generated": "true", "access_token": token}  # AI info label (owner, Dec 22)
    if COVER_URL:  # our designed cover instead of the first frame (kept on the plain try too)
        data.pop("thumb_offset", None)
        data["cover_url"] = COVER_URL
    if plain:  # simple caption (the cover stays)
        data["caption"] = _plain(caption)
    c = _create(ig_user_id, data)
    cid = c["id"]
    with open(video_path, "rb") as f:
        _check(requests.post(f"https://rupload.facebook.com/ig-api-upload/{VER}/{cid}", data=f, timeout=600, headers={
            "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size)}))
    for _ in range(60):  # wait for Instagram to process (up to ~5 min)
        st = _check(requests.get(f"{G}/{cid}", params={"fields": "status_code,status", "access_token": token}, timeout=30))
        if st.get("status_code") == "FINISHED":
            break
        if st.get("status_code") == "ERROR":
            raise RuntimeError(f"Instagram processing failed: {st.get('status')}")
        time.sleep(5)
    return _publish_checked(cid, ig_user_id, token, caption)


AI_LABEL_MISSING = []  # Facebook reels published without the AI label (field refused) - also logged in the run log


def facebook_reel(video_path, description, page_id, token, cover=None):
    size = os.path.getsize(video_path)
    start = _check(requests.post(f"{G}/{page_id}/video_reels", data={"upload_phase": "start", "access_token": token}, timeout=60))
    vid = start["video_id"]
    with open(video_path, "rb") as f:
        _check(requests.post(f"https://rupload.facebook.com/video-upload/{VER}/{vid}", data=f, timeout=600, headers={
            "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size)}))
    finish = {"upload_phase": "finish", "video_id": vid, "video_state": "PUBLISHED",
              "description": description[:2200], "access_token": token,
              # owner, Dec 29: AI self-disclosure (documented field of POST /{page-id}/video_reels: "Set to true to
              # disclose that the reel was created or edited using AI"). Every factory reel uses AI visuals and/or
              # an AI (text-to-speech) narrator, so it is always true here.
              "is_ai_generated": "true"}
    try:
        _check(requests.post(f"{G}/{page_id}/video_reels", data=finish, timeout=60))
    except Exception as e:
        if "is_ai_generated" not in str(e):
            raise
        # this Graph API version refuses the field: publish without it, say so loudly (never silently drop it)
        log(f"  Facebook refused is_ai_generated on {VER} ({str(e)[:160]}) - published WITHOUT the AI label")
        AI_LABEL_MISSING.append(vid)
        finish.pop("is_ai_generated")
        _check(requests.post(f"{G}/{page_id}/video_reels", data=finish, timeout=60))
    if cover and os.path.exists(cover):
        try:  # custom cover image for the reel
            with open(cover, "rb") as f:
                _check(requests.post(f"{G}/{vid}/thumbnails", data={"is_preferred": "true", "access_token": token},
                                     files={"source": ("cover.jpg", f, "image/jpeg")}, timeout=60))
        except Exception as e:
            log(f"  (Facebook cover skipped: {str(e)[:120]})")
    url = f"https://www.facebook.com/reel/{vid}"
    log(f"  posted to Facebook: {url}")
    return url


def _wait_and_publish(cid, ig_user_id, token, caption=""):
    for _ in range(60):
        st = _check(requests.get(f"{G}/{cid}", params={"fields": "status_code,status", "access_token": token}, timeout=30))
        if st.get("status_code") == "FINISHED":
            break
        if st.get("status_code") == "ERROR":
            raise RuntimeError(f"Instagram processing failed: {st.get('status')}")
        time.sleep(5)
    return _publish_checked(cid, ig_user_id, token, caption)


def instagram_reencoded(video_url, caption, ig_user_id, token):
    """Retry path: download the video, re-encode it to Instagram's safest settings (H.264 Main, 30 fps
    constant, 5 Mbps, AAC 44.1 kHz) and upload the file directly as a normal reel (no trial)."""
    import subprocess
    import tempfile
    from .common import ffmpeg_exe
    global TRIAL
    d = tempfile.mkdtemp(prefix="igfix_")
    src, out = os.path.join(d, "in.mp4"), os.path.join(d, "out.mp4")
    with requests.get(video_url, stream=True, timeout=120) as r:
        r.raise_for_status()
        with open(src, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", src,
                    "-vf", "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,fps=30",
                    "-c:v", "libx264", "-profile:v", "main", "-level", "4.0", "-pix_fmt", "yuv420p",
                    "-b:v", "5M", "-maxrate", "5M", "-bufsize", "10M", "-g", "60", "-r", "30",
                    "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2", "-movflags", "+faststart", out],
                   check=True, timeout=600)
    trial, TRIAL = TRIAL, False
    try:
        return _instagram_once(_fit_for_instagram(out), caption, ig_user_id, token, plain=True)
    finally:
        TRIAL = trial


def facebook_video_source(fb_url, token):
    """The public MP4 link of a video already posted to the Facebook Page (Meta's own CDN)."""
    vid = fb_url.rstrip("/").split("/")[-1]
    for _ in range(36):  # Facebook needs a little time to process the reel
        d = requests.get(f"{G}/{vid}", params={"fields": "source", "access_token": token}, timeout=30).json()
        if d.get("source"):
            return d["source"]
        time.sleep(5)
    raise RuntimeError("Facebook video link not ready")


def _instagram_from_url(video_url, caption, ig_user_id, token):
    c = _create(ig_user_id, {
        "media_type": "REELS", "video_url": video_url, "caption": caption[:2200], "thumb_offset": "0",
        "share_to_feed": "true", "is_ai_generated": "true", "access_token": token,
        **({"cover_url": COVER_URL} if COVER_URL else {})})
    return _wait_and_publish(c["id"], ig_user_id, token, caption)


IG_MAX_S = 45.0  # Instagram keeps rejecting many of our reels (ProcessingFailedError / 2207076)


def _duration(path):
    import re
    import subprocess
    from .common import ffmpeg_exe
    p = subprocess.run([ffmpeg_exe(), "-i", path], capture_output=True, text=True)
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", p.stderr)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0


def _fit_for_instagram(path):
    """Instagram copy only: ALWAYS re-encode to a small, plain file (H.264 Main, constant 30 fps, ~1.5 Mbps,
    AAC 128k), and if the video is long, play it a little faster (max 1.3x) so it fits ~45 s.
    YouTube/Facebook keep the original. (Experiment: our big files keep failing with 2207076.)"""
    import subprocess
    from .common import ffmpeg_exe
    dur = _duration(path)
    f = min(1.35, dur / IG_MAX_S) if dur and dur > IG_MAX_S + 1 else 1.0
    out = os.path.splitext(path)[0] + "_ig.mp4"
    cap = 58.0  # Dec 14: every refused Hindi story was over 60 s on Instagram - keep the Instagram copy under a minute
    end = min(dur / f, cap) if dur else 0
    trim = bool(dur) and dur / f > cap
    vf = (f"setpts=PTS/{f:.4f}," if f > 1 else "") + "scale=1080:1920,fps=30" + \
         (f",fade=t=out:st={end - 1:.2f}:d=1" if trim else "")
    af = ["-af", ",".join(([f"atempo={f:.4f}"] if f > 1 else []) + ([f"afade=t=out:st={end - 1:.2f}:d=1"] if trim else []))] \
        if (f > 1 or trim) else []
    if trim:
        af += ["-t", f"{end:.2f}"]
        log(f"  Instagram copy trimmed to {end:.0f}s (was {dur / f:.0f}s after speed-up)")
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", path, "-vf", vf, *af,
                    "-c:v", "libx264", "-preset", "medium", "-profile:v", "main", "-level", "4.0", "-pix_fmt", "yuv420p",
                    "-crf", "24", "-maxrate", "1500k", "-bufsize", "3000k", "-g", "60", "-r", "30",
                    "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2", "-movflags", "+faststart", out],
                   check=True, timeout=600)
    mb = os.path.getsize(out) / 1e6
    log(f"  Instagram copy: {dur:.0f}s -> {_duration(out):.0f}s, {mb:.1f} MB" + (f" (played {f:.2f}x faster)" if f > 1 else ""))
    return out


def _fb_cover_url(cover, token):
    """The cover as an unpublished photo on the Facebook Page - Meta's own servers (fbcdn) always reach Instagram."""
    page = os.environ.get("META_PAGE_ID", "").strip()
    with open(cover, "rb") as f:
        ph = _check(requests.post(f"{G}/{page}/photos", data={"published": "false", "access_token": token},
                                  files={"source": ("cover.jpg", f, "image/jpeg")}, timeout=120))
    imgs = _check(requests.get(f"{G}/{ph['id']}", params={"fields": "images", "access_token": token}, timeout=30))
    return max(imgs.get("images") or [{}], key=lambda i: i.get("width", 0)).get("source")


def _burn_cover(video_path, cover):
    """Last way: the cover becomes the Reel's first 0.2 s, and Instagram's cover is that first frame."""
    import subprocess
    from .common import ffmpeg_exe
    out = os.path.splitext(video_path)[0] + "_cov.mp4"
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", video_path, "-loop", "1", "-t", "0.2", "-i", cover,
                    "-filter_complex",
                    "[1:v]scale=1080:1920,fps=30,format=yuv420p,setsar=1[c];[0:v]scale=1080:1920,fps=30,format=yuv420p,"
                    "setsar=1[v];[c][v]concat=n=2:v=1:a=0[vv];[0:a]adelay=200|200[aa]",
                    "-map", "[vv]", "-map", "[aa]", "-c:v", "libx264", "-preset", "medium", "-profile:v", "main",
                    "-level", "4.0", "-pix_fmt", "yuv420p", "-crf", "23", "-maxrate", "1800k", "-bufsize", "3600k",
                    "-g", "60", "-r", "30", "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
                    "-movflags", "+faststart", out], check=True, timeout=600)
    return out


def _instagram_with_cover(video_path, caption, ig_user_id, token, fallback_url=None):
    """Owner, Dec 22: our designed cover on EVERY Reel - never the plain first frame. Different ways in turn:
    our link (GitHub), a second link (jsDelivr CDN), Meta's own photo server, the Facebook copy of the video with
    the cover, and finally the cover burned in as the first frame."""
    global COVER_URL
    first = COVER_URL
    tries = []
    if first:
        tries.append(("GitHub link", first, False))
        if "raw.githubusercontent.com/" in first:
            repo_path = first.split("raw.githubusercontent.com/", 1)[1]  # owner/repo/branch/file
            o, r, b, f = repo_path.split("/", 3)
            tries.append(("jsDelivr link", f"https://cdn.jsdelivr.net/gh/{o}/{r}@{b}/{f}", True))
    tries.append(("Meta photo server", "fb", False))
    last, fb_url = None, None
    for how, link, plain in tries:
        try:
            if link == "fb":
                fb_url = link = _fb_cover_url(COVER_PATH, token)
            COVER_URL = link
            url = _instagram_once(video_path, caption, ig_user_id, token, plain=plain)
            log(f"  Instagram posted with our cover ({how})")
            return url
        except Exception as e:
            last = e
            log(f"  Instagram with cover via {how} failed: {str(e)[:160]}")
            _stop_if_final(e)
            time.sleep(15)
    if fallback_url:
        try:
            COVER_URL = fb_url or first
            src = fallback_url() if callable(fallback_url) else fallback_url
            url = _instagram_from_url(src, caption, ig_user_id, token)
            log("  Instagram posted with our cover (Facebook copy of the video)")
            return url
        except Exception as e:
            last = e
            log(f"  Instagram via Facebook copy (with cover) failed: {str(e)[:160]}")
            _stop_if_final(e)
    COVER_URL = None  # the cover is now the first frame itself
    for how, make in (("cover burned in as first frame", lambda: _burn_cover(video_path, COVER_PATH)),):
        try:
            url = _instagram_once(make(), caption, ig_user_id, token)
            log(f"  Instagram posted with our cover ({how})")
            return url
        except Exception as e:
            last = e
            log(f"  Instagram {how} failed: {str(e)[:160]}")
            _stop_if_final(e)
    COVER_URL = first
    raise last


def instagram_reel(video_path, caption, ig_user_id, token, tries=2, fallback_url=None):
    """Upload a Reel. Instagram's direct upload sometimes fails with "ProcessingFailedError";
    then we hand Instagram the same video from Facebook's servers instead (fallback_url)."""
    last = None
    try:
        video_path = _fit_for_instagram(video_path)
    except Exception as e:
        log(f"  (could not shorten the Instagram copy: {str(e)[:120]})")
    if COVER_PATH and os.path.exists(COVER_PATH):  # owner: our cover always - never the old first-frame way
        return _instagram_with_cover(video_path, caption, ig_user_id, token, fallback_url)
    for i in range(tries):
        plain = i == tries - 1  # last try: plain caption + no cover offset (tells us if those are the cause)
        try:
            url = _instagram_once(video_path, caption, ig_user_id, token, plain=plain)
            log(f"  Instagram worked with the {'PLAIN caption, no cover offset' if plain else 'normal settings'}")
            return url
        except Exception as e:
            last = e
            log(f"  Instagram direct upload {i + 1}/{tries}{' (plain caption)' if plain else ''} failed: {str(e)[:160]}")
            _stop_if_final(e)
            time.sleep(15)
    if fallback_url:
        try:
            url = fallback_url() if callable(fallback_url) else fallback_url
            log("  trying Instagram via the Facebook copy of the video")
            return _instagram_from_url(url, caption, ig_user_id, token)
        except Exception as e:
            log(f"  Instagram via Facebook copy failed: {str(e)[:160]}")
            last = e
            _stop_if_final(e)
    # owner, Dec 29: no "changed copy" (zoom/colour/speed) re-upload - that would dodge Instagram's duplicate checks
    raise last


def probe(video_path, ig_user_id, token):
    """Owner, Dec 22: find out WHY Instagram refuses a video - WITHOUT POSTING ANYTHING. Each test copy is uploaded
    as an unpublished Reel container (never media_publish: nobody sees it, Instagram drops it after 24 h) and we
    only read whether Instagram accepts it. Returns [(test, result)]."""
    import subprocess
    import tempfile
    from .common import ffmpeg_exe
    global TRIAL
    d = tempfile.mkdtemp(prefix="igprobe_")
    src = os.path.join(d, "src.mp4")
    import shutil
    shutil.copy(video_path, src)
    base = _fit_for_instagram(src)  # exactly the copy the publisher uploads (and Instagram refused)
    dur = _duration(base)
    enc = ["-c:v", "libx264", "-preset", "medium", "-profile:v", "main", "-level", "4.0", "-pix_fmt", "yuv420p",
           "-crf", "24", "-maxrate", "1500k", "-bufsize", "3000k", "-g", "60", "-r", "30",
           "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2", "-movflags", "+faststart"]

    def ff(name, args):
        out = os.path.join(d, name + ".mp4")
        subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", *args, *enc, out], check=True, timeout=600)
        return out

    tests = [("1 normal Instagram copy", lambda: base),
             ("2 pictures only (silent sound)", lambda: ff("pics", ["-i", base, "-f", "lavfi", "-i",
                                                                     "anullsrc=r=44100:cl=stereo", "-map", "0:v",
                                                                     "-map", "1:a", "-shortest"])),
             ("3 sound only (black picture)", lambda: ff("sound", ["-f", "lavfi", "-i", "color=c=black:s=1080x1920:r=30",
                                                                    "-i", base, "-map", "0:v", "-map", "1:a",
                                                                    "-shortest"])),
             ("4 first half", lambda: ff("first", ["-i", base, "-t", f"{dur / 2:.2f}"])),
             ("5 second half", lambda: ff("second", ["-ss", f"{dur / 2:.2f}", "-i", base])),
             ("6 full length, normal speed", lambda: ff("full", ["-i", src, "-vf", "scale=1080:1920,fps=30"]))]
    trial, TRIAL = TRIAL, False
    res = []
    try:
        for name, make in tests:
            try:
                path = make()
                c = _create(ig_user_id, {"media_type": "REELS", "upload_type": "resumable", "caption": "test",
                                         "share_to_feed": "false", "access_token": token})
                with open(path, "rb") as f:
                    _check(requests.post(f"https://rupload.facebook.com/ig-api-upload/{VER}/{c['id']}", data=f,
                                         timeout=600, headers={"Authorization": f"OAuth {token}", "offset": "0",
                                                               "file_size": str(os.path.getsize(path))}))
                verdict = "no answer after 3 min"
                for _ in range(36):
                    st = _check(requests.get(f"{G}/{c['id']}", params={"fields": "status_code,status",
                                                                      "access_token": token}, timeout=30))
                    if st.get("status_code") == "FINISHED":
                        verdict = "ACCEPTED"
                        break
                    if st.get("status_code") == "ERROR":
                        verdict = f"REFUSED while processing ({str(st.get('status'))[:90]})"
                        break
                    time.sleep(5)
            except Exception as e:
                verdict = f"REFUSED at upload ({str(e)[:90]})"
            log(f"  Instagram test {name}: {verdict}")  # nothing is ever published by this test
            res.append((name, verdict))
            time.sleep(10)
    finally:
        TRIAL = trial
    return res


# _ig_variant (5% zoom / colour / 2% speed "changed copy") removed by owner decision, Dec 29 (account protection).
