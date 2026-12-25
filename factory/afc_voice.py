"""AFC voice auditions (free): Shamsher's S7 line in the factory's free Microsoft Indian voices, fitted into the S7
speech windows, mixed under the untouched S7 picture, and scored against the real mouth movement.
Task: afc_lab_voices:S7   (owner approval needed to commit; it makes NO fal.ai or Gemini request - edge-tts only)
Nothing is posted; results go to the afc-tests branch (afc_voices/) and Telegram for MOE to listen."""
import asyncio, json, os, subprocess, tempfile, wave
import numpy as np

S7_VIDEO = "E1S7f_raw.mp4"                               # original, never modified
WINDOWS = [(0.70, 2.25), (2.60, 3.45), (3.80, 4.60)]    # measured speech in E1S7f
MOUTH_BOX = (310, 490, 96, 50)                           # Shamsher's mouth in E1S7f (716x1284)
PHRASES = ["A F C zero zero one.", "Heavyweight title.", "Fight confirmed."]   # spoken form: three separate letters, no full stops (run 1 lesson)
MAX_STRETCH = 0.20
EXTEND_INTO_PAUSE = 0.15                                 # free fallback: let a phrase run up to 0.15 s into the pause
# (label, voice, pitch, processing) - starting points from AFC_VOICE_IDENTITY_REGISTER.md, NOT locked
CANDIDATES = [
    ("Prabhat - mature baritone, royal", "en-IN-PrabhatNeural", "-12Hz", "royal"),
    ("Prabhat - deeper, controlled menace", "en-IN-PrabhatNeural", "-22Hz", "royal"),
    ("Madhur - Desi gravitas (English line)", "hi-IN-MadhurNeural", "-14Hz", "royal"),
    ("Madhur - deeper, cold authority", "hi-IN-MadhurNeural", "-24Hz", "royal"),
    ("Prabhat - dry reference (no processing)", "en-IN-PrabhatNeural", "-12Hz", "dry"),
]
FX = {"royal": "highpass=f=60,equalizer=f=140:t=q:w=1:g=3,equalizer=f=3200:t=q:w=1.4:g=-1.5,"
               "acompressor=threshold=-20dB:ratio=3:attack=8:release=140,aecho=1.0:1.0:38|74:0.10|0.06",
      "dry": "anull"}
RATES = [f"{r:+d}%" for r in range(-35, 35, 5)]


def _ff():
    try:
        from .common import ffmpeg_exe
        return ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def _run(*a):
    subprocess.run([_ff(), "-v", "error", "-y", *a], check=True, capture_output=True)


def _read(path, sr=48000):
    t = tempfile.mktemp(suffix=".wav")
    _run("-i", path, "-ac", "1", "-ar", str(sr), t)
    w = wave.open(t)
    x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    os.remove(t)
    return x


def _write(path, x, sr=48000):
    w = wave.open(path, "w"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
    w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes()); w.close()


def _trim(x, sr=48000, db=-45):
    h = int(sr * 0.01)
    env = np.array([20 * np.log10(np.sqrt(np.mean(x[i:i + h] ** 2)) + 1e-9) for i in range(0, max(len(x) - h, 1), h)])
    on = np.where(env > db)[0]
    return x[on[0] * h:(on[-1] + 1) * h] if len(on) else x


def tts(text, voice, rate, pitch, path):            # replaced by a stub in offline simulations
    from .voice import _tts
    asyncio.run(_tts(text, voice, rate, pitch, path))


def _phrase(text, voice, pitch, target, room, work, tag, mode="natural"):
    """Slow, controlled delivery first: the SLOWEST speaking rate whose natural length fits the window (plus up to
    `room` s of the following mouth-closed pause) with at most 12 % speed-up. Falls back to the closest fit."""
    takes = []
    for r in RATES:                                   # RATES run slow -> fast
        mp3 = os.path.join(work, f"{tag}_{r}.mp3")
        tts(text, voice, r, pitch, mp3)
        x = _trim(_read(mp3))
        takes.append((x, len(x) / 48000, r))
    if mode == "natural":
        for x, d, r in takes:
            if d <= (target + room) * 1.12:
                return x, d, r
    return min(takes, key=lambda t: abs(t[1] - target))        # "sync": closest to the mouth window


def _lipsync(video, audio48=None):
    """Mouth openness vs voice loudness. Timing is judged on the DRY voice (compression flattens loudness and would
    understate sync even though nothing moved in time)."""
    x, y, w, h = MOUTH_BOX
    raw = subprocess.run([_ff(), "-v", "error", "-i", video, "-vf", f"crop={w}:{h}:{x}:{y},format=gray", "-f", "rawvideo",
                          "-"], capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, h, w)
    mouth = (fr < 45).mean(axis=(1, 2))
    a = _read(video, 24000) if audio48 is None else audio48[::2]
    env = np.array([np.sqrt(np.mean(a[i * 1000:(i + 1) * 1000] ** 2)) for i in range(len(fr))])
    lag0 = float(np.corrcoef(env, mouth)[0, 1])
    best = max(((float(np.corrcoef(np.roll(env, k), mouth)[0, 1]), k / 24) for k in range(-6, 7)))
    return round(lag0, 3), round(best[0], 3), round(best[1], 3)


def audition(video_path, out_dir, push=None, send=None):
    os.makedirs(out_dir, exist_ok=True)
    work = tempfile.mkdtemp(prefix="afcvox_")
    native = _read(video_path)
    base_score = _lipsync(video_path)
    results = [{"sample": 0, "label": "original S7 native voice (reference)", "lipsync": base_score}]
    jobs = [(c, m) for c in CANDIDATES for m in ("sync", "natural")]
    for n, ((label, voice, pitch, fx), mode) in enumerate(jobs, 1):
        label = f"{label} [{mode}]"
        rec = {"sample": n, "label": label, "voice": voice, "pitch": pitch, "fx": fx, "mode": mode, "phrases": []}
        try:
            bed = native.copy() * 0.5                      # native ambience under the new voice, -6 dB
            for a, b in WINDOWS:
                bed[int((a - 0.05) * 48000):int((b + 0.05) * 48000)] = 0.0
            track = bed.copy(); dry_track = bed.copy(); dry_all = []
            for i, ((a, b), text) in enumerate(zip(WINDOWS, PHRASES)):
                nxt = WINDOWS[i + 1][0] if i + 1 < len(WINDOWS) else 5.0
                room = max(0.0, min(EXTEND_INTO_PAUSE, nxt - 0.08 - b))
                x, d, r = _phrase(text, voice, pitch, b - a, room, work, f"s{n}p{i}", mode)
                end = b if (mode == "sync" or d <= (b - a) * 1.05) else min(b + room, a + d)   # free fallback: a little of the pause
                ratio = d / (end - a)
                if abs(ratio - 1) > MAX_STRETCH:            # keep going so MOE can still hear the voice
                    rec.setdefault("does_not_fit", []).append(f"phrase {i + 1}: natural {d:.2f}s vs window {a}-{b}s")
                    ratio = max(min(ratio, 1 + MAX_STRETCH), 1 - MAX_STRETCH)
                src, dst = os.path.join(work, "in.wav"), os.path.join(work, "out.wav")
                _write(src, x)
                _run("-i", src, "-af", f"atempo={ratio:.5f}", "-ar", "48000", "-ac", "1", dst)
                yd = _read(dst); yd *= 0.7 / (np.abs(yd).max() + 1e-9)
                dry_track[int(a * 48000):int(a * 48000) + len(yd)] += yd[:len(dry_track) - int(a * 48000)]
                _run("-i", src, "-af", f"atempo={ratio:.5f},{FX[fx]}", "-ar", "48000", "-ac", "1", dst)
                y = _read(dst)
                y *= 0.7 / (np.abs(y).max() + 1e-9)          # every phrase at the same speaking level (-3 dBFS peak)
                track[int(a * 48000):int(a * 48000) + len(y)] += y[:len(track) - int(a * 48000)]
                dry_all.append(y)
                rec["phrases"].append({"window": [a, round(end, 2)], "rate": r, "natural_s": round(d, 2),
                                       "stretch": round(ratio, 3), "used_pause": round(end - b, 2)})
            track *= min(1.0, 0.89 / (np.abs(track).max() + 1e-9))
            wav = os.path.join(work, "mix.wav"); _write(wav, track)
            mp4 = os.path.join(out_dir, f"S7_voice_{n}.mp4")
            subprocess.run([_ff(), "-v", "error", "-y", "-i", video_path, "-i", wav, "-map", "0:v", "-map", "1:a",
                            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ac", "2", "-shortest", mp4],
                           check=True, capture_output=True)
            solo = os.path.join(out_dir, f"S7_voice_{n}_voice_only.wav")
            _write(solo, np.concatenate([np.concatenate([d, np.zeros(int(0.35 * 48000))]) for d in dry_all]))
            rec["lipsync"] = _lipsync(video_path, dry_track)
            lag0, best, lag = rec["lipsync"]
            rec["sync_check"] = ("DOES NOT FIT" if rec.get("does_not_fit") else
                                 "PASS" if best >= base_score[1] * 0.85 and abs(lag) <= 0.1 else "REVIEW")
            rec["files"] = [os.path.basename(mp4), os.path.basename(solo)]
        except Exception as e:
            rec["error"] = str(e)[:300]
        results.append(rec)
        if send and rec.get("files"):
            send(os.path.join(out_dir, rec["files"][0]), f"S7 voice #{n}: {label} - sync {rec['sync_check']}")
    rep = os.path.join(out_dir, "S7_voice_report.json")
    json.dump(results, open(rep, "w"), indent=1)
    if push:
        push([os.path.join(out_dir, f) for f in os.listdir(out_dir)], "AFC: free S7 voice auditions (not posted)")
    return results
