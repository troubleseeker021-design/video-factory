"""Shared paths, config loading, logging and ffmpeg discovery."""
import json
import os
import shutil
import sys
import datetime as _dt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")
FONTS = os.path.join(ASSETS, "fonts")
DATA = os.path.join(ROOT, "data")
OUTPUT = os.path.join(ROOT, "output")
REVIEW = os.path.join(OUTPUT, "review")
APPROVED = os.path.join(OUTPUT, "approved")
REJECTED = os.path.join(OUTPUT, "rejected")
POSTED = os.path.join(OUTPUT, "posted")
LOGS = os.path.join(OUTPUT, "logs")

for _d in (DATA, REVIEW, APPROVED, REJECTED, POSTED, LOGS):
    os.makedirs(_d, exist_ok=True)


ENV_KEYS = {"GEMINI_API_KEY": "gemini_api_key", "PEXELS_API_KEY": "pexels_api_key", "CHANNEL_NAME": "channel_name"}


def load_config():
    with open(os.path.join(ROOT, "config.json"), "r", encoding="utf-8") as f:
        cfg = json.load(f)
    # in the cloud, keys come from GitHub Secrets instead of config.json
    for env, key in ENV_KEYS.items():
        if os.environ.get(env, "").strip():
            cfg[key] = os.environ[env].strip()
    return cfg


def log(msg):
    stamp = _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{stamp}] {msg}"
    try:
        print(line, flush=True)
    except UnicodeEncodeError:
        print(line.encode("ascii", "replace").decode(), flush=True)
    try:
        with open(os.path.join(LOGS, "factory.log"), "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def ffmpeg_exe():
    """Find ffmpeg: bundled via imageio-ffmpeg (Windows-friendly) or system PATH."""
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        pass
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    sys.exit("ffmpeg not found. Run SETUP.bat again (it installs imageio-ffmpeg).")


def read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


STATE_WARN_MB, STATE_SAFE_MB = 50, 80  # owner, 26 Dec: GitHub refuses files over 100 MB


def state_mb(path):
    try:
        return os.path.getsize(path) / 1e6
    except OSError:
        return 0.0


def write_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)
    if path.endswith("cloud_state.json"):  # monitor only: a save is never blocked
        mb = state_mb(path)
        if mb >= STATE_WARN_MB:
            log(f"WARNING: state file is {mb:.1f} MB (warn {STATE_WARN_MB}, safety {STATE_SAFE_MB}, GitHub limit 100)")


def retry(fn, tries=3, wait=5, what="step"):
    """Run fn(); on any error wait and try again (wait doubles each time)."""
    import time
    last = None
    for i in range(tries):
        try:
            return fn()
        except Exception as e:
            last = e
            if i < tries - 1:
                log(f"  {what} failed ({e}); retrying in {wait}s ({i + 2}/{tries})")
                time.sleep(wait)
                wait *= 2
    raise last
