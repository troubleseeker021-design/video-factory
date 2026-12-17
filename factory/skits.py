"""Comedy skits from YouTube Create (owner, Dec 17): MOE makes the AI clips by hand in the YouTube Create app (free,
lip-synced) and sends them to the Telegram bot; the factory joins them into one vertical video and sends it back.

How MOE sends clips: reply to the skit's script message (or put "skit 12" in the caption) and attach the clips IN
ORDER. Clips without a skit number go into skit "test". About 3 minutes after the last clip arrives, the factory joins
them (same order), evens out the sound and sends the finished video back to Telegram. Posting to the comedy channel
is added once its accounts exist - until then nothing is posted anywhere."""
import os
import re
import shutil
import subprocess
import tempfile
import time

from . import telegram as tg
from .common import DATA, ffmpeg_exe, log

W, H, FPS = 1080, 1920, 30
OUT = os.path.join(DATA, "skits")
WAIT_S = 180  # wait this long after the last clip, so a slow album upload is complete


def _skit_id(msg):
    for txt in ((msg.get("reply_to_message") or {}).get("text") or "", msg.get("caption") or ""):
        m = re.search(r"skit\s*#?\s*(\d+)", txt, re.I)
        if m:
            return m.group(1)
    return "test"


def intake(st, msg, chat):
    """Called by the Telegram poll for every message from MOE. Returns True if it was a skit clip."""
    vid = msg.get("video") or (msg.get("document") if str((msg.get("document") or {}).get("mime_type", ""))
                                .startswith("video/") else None)
    if not vid:
        return False
    sid = _skit_id(msg)
    box = st.setdefault("skit_inbox", {}).setdefault(sid, {"clips": [], "done": False})
    if box.get("done"):  # new clips for a finished skit number start it again
        box.update(clips=[], done=False)
    size = int(vid.get("file_size") or 0)
    if size > 20 * 1024 * 1024:
        tg.send_message(chat, f"⚠️ That clip is {size / 1048576:.0f} MB - Telegram lets the bot download only 20 MB. "
                              "Please export it a bit smaller (720p) and send it again.")
        return True
    box["clips"].append({"file_id": vid["file_id"], "msg": msg["message_id"], "t": time.time()})
    box["last"] = time.time()
    tg.send_message(chat, f"🎬 Skit {sid}: got clip {len(box['clips'])}. Send the rest in order - I'll join them "
                          f"about 3 minutes after the last one.")
    return True


def _norm(src, out):
    """Every clip the same: 1080x1920, 30 fps, 48 kHz stereo sound (a silent track if the clip has none)."""
    has_audio = "Audio:" in subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", src], capture_output=True,
                                           text=True).stderr
    args = [ffmpeg_exe(), "-y", "-loglevel", "error", "-i", src]
    if not has_audio:
        args += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
    args += ["-vf", f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black,"
                    f"fps={FPS},setsar=1", "-map", "0:v:0", "-map", "0:a:0" if has_audio else "1:a:0",
             "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-shortest", out]
    subprocess.run(args, check=True, timeout=600)


def _join(paths, out):
    lst = out + ".txt"
    with open(lst, "w") as f:
        f.writelines(f"file '{p}'\n" for p in paths)
    tmp = out + ".cat.mp4"
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
                    tmp], check=True, timeout=600)
    # even loudness for the whole skit, tiny fade-in/out so the loop point is clean
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", subprocess.run(
        [ffmpeg_exe(), "-hide_banner", "-i", tmp], capture_output=True, text=True).stderr)
    dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", tmp, "-c:v", "copy",
                    "-af", f"loudnorm=I=-14:TP=-1.5,afade=t=in:d=0.05,afade=t=out:st={max(0.0, dur - 0.12):.2f}:d=0.12",
                    "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", out],
                   check=True, timeout=600)
    return dur


def process(st, chat):
    """Join every skit whose last clip arrived more than 3 minutes ago. Returns True if something was made."""
    made = False
    for sid, box in (st.get("skit_inbox") or {}).items():
        if box.get("done") or not box.get("clips") or time.time() - box.get("last", 0) < WAIT_S:
            continue
        work = tempfile.mkdtemp(prefix=f"skit{sid}_")
        try:
            clips = sorted(box["clips"], key=lambda c: c["msg"])  # the order MOE sent them in
            parts = []
            for i, c in enumerate(clips):
                raw = os.path.join(work, f"raw{i}.mp4")
                tg.download(c["file_id"], raw)
                part = os.path.join(work, f"p{i}.mp4")
                _norm(raw, part)
                parts.append(part)
            os.makedirs(OUT, exist_ok=True)
            out = os.path.join(OUT, f"skit_{sid}.mp4")
            dur = _join(parts, out)
            box["done"], box["file"], box["dur"] = True, out, round(dur, 1)
            tg.send_video(chat, out, f"✅ Skit {sid}: {len(parts)} clips joined ({dur:.0f} s). Nothing is posted yet - "
                                     "posting starts once the comedy channel's accounts are connected.")
            log(f"Skit {sid}: {len(parts)} clips joined ({dur:.1f}s)")
            made = True
        except Exception as e:
            log(f"Skit {sid} failed: {str(e)[:300]}")
            box["fails"] = box.get("fails", 0) + 1
            if box["fails"] >= 3:
                box["done"] = True
                tg.send_message(chat, f"⚠️ Skit {sid}: couldn't join the clips ({str(e)[:120]}). Please send them again.")
        finally:
            shutil.rmtree(work, ignore_errors=True)
    return made
