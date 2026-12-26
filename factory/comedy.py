"""Comedy channel SAMPLES (owner, Dec 17): two styles, made cheaply. It NEVER posts anything - the videos go to the
'comedy-sample' branch so Claude can check every frame before the owner sees them.

  doc   real stock footage of ONE animal (free Pexels/Pixabay clips, each picked by looking at it, ~1 cent) + a calm
        nature-documentary narrator + funny animal voices (free Microsoft voices). Original characters only.
  pets  AI talking-pet one-shot skits: Seedance 1.0 Pro Fast on fal.ai, vertical 9:16, 720p, about $0.22 a 10 s clip,
        a free cartoon voice on top. Hard cap: 3 clips per run.

Run workflow > task: comedy_sample (both) | comedy_doc | comedy_pets | comedy_friends (true friendship story)"""
import json
import os
import shutil
import subprocess
import tempfile

from .anim_sample import FPS, H, W, _caption, _chip, _fal, _get, _probe_dur
from .common import DATA, ffmpeg_exe, load_config, log

OUT = os.path.join(DATA, "comedy_sample")
BRANCH = "comedy-sample"
NARRATOR = ("en-GB-RyanNeural", "-6%", "-4Hz")
VOICES = {  # free Microsoft voices, pitched for animals (never a real person's voice)
    "deep": ("en-US-GuyNeural", "-4%", "-12Hz"), "squeaky": ("en-US-AnaNeural", "+8%", "+22Hz"),
    "sassy": ("en-US-AriaNeural", "+6%", "+6Hz"), "posh": ("en-GB-SoniaNeural", "+0%", "+0Hz"),
    "kid": ("en-US-AnaNeural", "+0%", "+4Hz"), "aussie": ("en-AU-WilliamNeural", "+4%", "+0Hz"),
    "nervous": ("en-US-ChristopherNeural", "+12%", "+10Hz")}
CHIP = [(255, 196, 0), (64, 156, 255), (60, 200, 90), (235, 64, 52), (255, 140, 0)]
SAFE = ("Family-friendly. Original characters only - never a known cartoon, film, brand, song, celebrity or real "
        "presenter (do not imitate any famous narrator). No weapons, smoking, alcohol, money piles, gore or bullying.")

DOC_PROMPT = """Write a funny 25-40 second nature-documentary PARODY Short for a new comedy channel.
Pick ONE animal that is COMMONLY FILMED in stock video (e.g. cat, dog, goat, duck, penguin, squirrel, owl, parrot,
monkey, chicken, frog, sea otter, raccoon, pigeon, seal, cow). Not these recent ones: {recent}
Style: a calm, serious documentary NARRATOR describes ordinary behaviour, then the animal's own voice cuts in with
something petty, dramatic or ridiculous (like a soap opera). Contrast = the joke.
- 7 to 9 short lines, each under 16 words, alternating narrator and 1-2 animal characters (give them names).
- Line 1 is the hook: an absurd, specific situation in the first second.
- The narrator only says things that are TRUE about the animal; the jokes come from the animals' voices.
- End on a punchline; the last line should lead naturally back into line 1 when the video loops.
- For every line, "search" = a 2-4 word stock-footage search showing what is on screen (the animal doing something).
- {safe}
Return ONLY JSON: {{"title": "funny title under 60 chars", "animal": "plain common name",
 "caption": "1 funny sentence + a question for comments + 5 hashtags",
 "lines": [{{"speaker": "narrator" or a character name, "voice": "narrator" or one of {voices}, "text": "...",
            "search": "..."}}]}}"""

PETS_PROMPT = """Invent 3 ORIGINAL one-shot comedy skits for vertical AI video, each about 10 seconds: a pet or farm
animal acting like a human in an ordinary human job or situation (e.g. a hamster lifeguard, a pigeon parking
attendant, a goat barista, a duck tour guide, a cat bank teller). Each must have a clear twist/punchline.
- "video": a prompt for a photoreal text-to-video model: ONE continuous handheld vertical shot, the animal faces the
  camera with its mouth moving as if talking, wearing a small costume, a specific setting and action, natural light,
  realistic fur, no text, no logos, no watermark.
- "lines": 1-3 short spoken lines (total under 22 words) - mostly the animal; optionally one line from the person
  filming ("cameraman"). Give the animal a voice type from {voices}.
- {safe}
Return ONLY JSON: {{"skits": [{{"title": "...", "animal": "...", "video": "...", "voice": "...",
 "lines": [{{"speaker": "animal" or "cameraman", "text": "..."}}], "caption": "1 line + 4 hashtags"}}]}}"""


def _tts(text, voice, work, i):
    from . import voice as V
    d = os.path.join(work, f"v{i}")
    os.makedirs(d, exist_ok=True)
    name, rate, pitch = voice
    wav, dur, words = V.narrate(text, {}, d, voices=[name, "en-US-GuyNeural"], rate=rate, pitch=pitch)
    return wav, dur, words


def _voice_for(v):
    return NARRATOR if v == "narrator" else VOICES.get(str(v).lower(), VOICES["sassy"])


def _fit(src, d, start, out):
    cdur = _probe_dur(src) or 5.0
    st = start if start + 1.0 < cdur else 0.0
    vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS},"
          f"tpad=stop_mode=clone:stop_duration={max(0.0, d - (cdur - st)) + 0.5:.2f},trim=duration={d:.3f},"
          "setpts=PTS-STARTPTS")
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-ss", f"{st:.2f}", "-i", src, "-an", "-vf", vf,
                    "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", out],
                   check=True, timeout=600)


def _finish(film, lines_audio, over, total, out, work, music_gain=0.10):
    """lines_audio: [(wav, start_s)]; over: [(png, a, b)] - mixes voices + quiet music, burns overlays."""
    from . import music
    mus = music.pick_music(total, 11, work)
    args = ["-i", film]
    for p, a, b in over:
        args += ["-loop", "1", "-framerate", str(FPS), "-t", f"{max(0.2, b - a):.2f}", "-i", p]
    for wav, _ in lines_audio:
        args += ["-i", wav]
    args += ["-i", mus]
    fc, cur = [], "[0:v]"
    for n, (p, a, b) in enumerate(over, 1):
        fc.append(f"[{n}:v]format=rgba,setpts=PTS-STARTPTS+{a:.3f}/TB[o{n}]")
        fc.append(f"{cur}[o{n}]overlay=0:0:eof_action=pass[v{n}]")
        cur = f"[v{n}]"
    base = len(over) + 1
    vs = []
    for k, (_, st) in enumerate(lines_audio):
        ms = int(st * 1000)
        fc.append(f"[{base + k}:a]aresample=48000,adelay={ms}|{ms},apad=whole_dur={total:.2f}[l{k}]")
        vs.append(f"[l{k}]")
    fc.append("".join(vs) + f"amix=inputs={len(vs)}:duration=longest:normalize=0,asplit=2[vo][key]")
    fc.append(f"[{base + len(lines_audio)}:a]aresample=48000,volume={music_gain},afade=t=out:st={total - 1.5:.2f}:d=1.5[mu]")
    fc.append("[mu][key]sidechaincompress=threshold=0.02:ratio=6:attack=15:release=300[mud]")
    fc.append("[vo][mud]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]")
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", *args, "-filter_complex", ";".join(fc),
                    "-map", cur, "-map", "[a]", "-t", f"{total:.2f}", "-c:v", "libx264", "-preset", "medium",
                    "-crf", "19", "-pix_fmt", "yuv420p", "-r", str(FPS), "-c:a", "aac", "-b:a", "192k",
                    "-ar", "48000", "-movflags", "+faststart", out], check=True, timeout=1200)


def _captions(words, offset, work, tag, over, end_limit):
    for g in range(0, len(words), 3):
        chunk = words[g:g + 3]
        for j, w in enumerate(chunk):
            p = os.path.join(work, f"cap_{tag}_{g + j}.png")
            _caption([x["word"] for x in chunk], j, p)
            nxt = chunk[j + 1]["start"] if j + 1 < len(chunk) else w["end"] + 0.15
            over.append((p, offset + w["start"], min(end_limit, offset + max(nxt, w["start"] + 0.12))))


def make_doc(cfg, recent=()):
    from . import real_shorts
    from .writer import gemini_json
    s = gemini_json(cfg, DOC_PROMPT.format(recent=", ".join(recent) or "none", safe=SAFE, voices=list(VOICES)),
                    temperature=0.9, paid_backup=True)
    if not s or not s.get("lines"):
        raise RuntimeError("no comedy script")
    from .banned import banned
    if banned(s):  # owner rule (26 Dec), before any voice or image work
        raise RuntimeError("script used a banned animal (pig / guinea pig family)")
    animal, lines = str(s.get("animal", "")).strip(), s["lines"][:9]
    log(f"Comedy doc: {s.get('title')} ({animal}, {len(lines)} lines)")
    work, used, clips = tempfile.mkdtemp(prefix="cdoc_"), set(), []
    tl, t = [], 0.3
    for i, ln in enumerate(lines):
        wav, dur, words = _tts(ln["text"], _voice_for(ln.get("voice")), work, i)
        tl.append((ln, wav, dur, words, t))
        t += dur + 0.25
    total = t + 0.6
    for i, (ln, wav, dur, words, st) in enumerate(tl):
        c = real_shorts._pick_real(cfg, animal, ln["text"] if ln.get("speaker") == "narrator" else
                                   f"{animal}: {ln.get('search', '')}", [ln.get("search") or animal, animal],
                                   used, gemini_ok=False)
        if c:
            used.add(c["id"])
            try:
                clips.append((i, real_shorts._get(c["url"], os.path.join(work, f"{c['id']}.mp4"))))
                log(f"  line {i}: clip {c['id']} ({c.get('why', '')})")
            except Exception as e:
                log(f"  line {i}: download failed {str(e)[:80]}")
    if len(clips) * 5 < len(tl) * 3:  # under 60% real footage of THIS animal: no video (never off-topic pictures)
        raise RuntimeError(f"only {len(clips)} of {len(tl)} lines found fitting footage of the {animal}")
    got = dict(clips)
    parts, prev = [], clips[0][1]
    for i, (ln, wav, dur, words, st) in enumerate(tl):
        a = 0.0 if i == 0 else st - 0.12
        b = total if i == len(tl) - 1 else tl[i + 1][4] - 0.12
        src = got.get(i, prev)
        prev = src
        out = os.path.join(work, f"p{i}.mp4")
        _fit(src, b - a, 0.0 if i in got else 2.5, out)
        parts.append(out)
    lst, film = os.path.join(work, "list.txt"), os.path.join(work, "film.mp4")
    with open(lst, "w") as f:
        f.writelines(f"file '{p}'\n" for p in parts)
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
                    film], check=True)
    over, colors = [], {}
    for i, (ln, wav, dur, words, st) in enumerate(tl):
        spk = str(ln.get("speaker", "narrator"))
        if spk.lower() != "narrator":  # who is talking: a name chip at the top
            col = colors.setdefault(spk, CHIP[len(colors) % len(CHIP)])
            p = os.path.join(work, f"chip{i}.png")
            _chip(spk.upper()[:18], col, p)
            over.append((p, st, st + dur))
        _captions(words, st, work, i, over, st + dur + 0.2)
    os.makedirs(OUT, exist_ok=True)
    out = os.path.join(OUT, "doc.mp4")
    _finish(film, [(w, st) for (_, w, _, _, st) in tl], over, total, out, work)
    shutil.rmtree(work, ignore_errors=True)
    return {"style": "doc", "file": "doc.mp4", "cost_usd": round(0.002 * len(tl), 3), **s}


def make_pets(cfg, n=3):
    from .writer import gemini_json
    s = gemini_json(cfg, PETS_PROMPT.format(voices=list(VOICES), safe=SAFE), temperature=1.0, paid_backup=True)
    skits = (s or {}).get("skits") or []
    if not skits:
        raise RuntimeError("no skit ideas")
    from .banned import banned
    if banned(s):  # owner rule (26 Dec), before any voice or image work
        raise RuntimeError("script used a banned animal (pig / guinea pig family)")
    os.makedirs(OUT, exist_ok=True)
    done = []
    for k, sk in enumerate(skits[:min(n, 3)], 1):  # hard cap: 3 paid clips per run
        work = tempfile.mkdtemp(prefix="cpet_")
        prompt = (sk["video"] + " Vertical 9:16 phone video, the animal looks into the camera and its mouth moves as "
                  "if it is talking. Photoreal, no text, no logos, no watermark.")
        res = None
        for dur in (10, "10"):
            try:
                res = _fal("fal-ai/bytedance/seedance/v1/pro/fast/text-to-video",
                           {"prompt": prompt, "aspect_ratio": "9:16", "resolution": "720p", "duration": dur})
                break
            except RuntimeError as e:
                if "422" not in str(e):
                    raise
        url = ((res or {}).get("video") or {}).get("url")
        if not url:
            log(f"  skit {k}: no video ({str(res)[:150]})")
            continue
        clip = _get(url, os.path.join(work, "clip.mp4"))
        cdur = _probe_dur(clip) or 10.0
        lines_audio, over, t = [], [], 0.4
        for i, ln in enumerate(sk.get("lines", [])[:3]):
            v = VOICES["deep"] if ln.get("speaker") == "cameraman" else _voice_for(sk.get("voice"))
            wav, dur, words = _tts(ln["text"], v, work, i)
            if t + dur > cdur - 0.2:
                break
            lines_audio.append((wav, t))
            _captions(words, t, work, i, over, t + dur + 0.2)
            t += dur + 0.3
        if not lines_audio:
            log(f"  skit {k}: no voice line fits the clip - skipped")
            continue
        film = os.path.join(work, "film.mp4")
        _fit(clip, cdur, 0.0, film)
        out = os.path.join(OUT, f"pets{k}.mp4")
        _finish(film, lines_audio, over, cdur, out, work, music_gain=0.08)
        done.append({"style": "pets", "file": f"pets{k}.mp4", "cost_usd": round(0.022 * cdur, 3), **sk})
        log(f"  skit {k}: {sk.get('title')} ({cdur:.1f}s, about ${0.022 * cdur:.2f})")
        shutil.rmtree(work, ignore_errors=True)
    return done


FRIENDS_PROMPT = """Write a 20-30 second emotional TRUE animal-friendship mini-story for vertical video (like a
tiny wildlife documentary): problem -> a small helper arrives -> warm happy ending.
Pick ONE well-documented real partnership that is COMMONLY FILMED, e.g. cleaner shrimp cleaning a moray eel's mouth,
oxpeckers eating ticks off a buffalo or rhino, cleaner wrasse at a reef cleaning station, cattle egrets with cattle,
remoras riding a shark, fish cleaning a hippo or turtle. Not: clownfish (owner's rule), or anything unproven.
Not these recent ones: {recent}
- 4 or 5 lines, each 6-14 words, gentle and simple, spoken by one warm narrator. Line 1 = the problem, in the first second.
- EVERY fact must be true and in the Wikipedia articles you name (no invented feelings presented as fact - say
  "seems", "almost like"); no anthropomorphic lies like a bird curing blindness.
- For each line: "animal" = the creature on screen (plain stock-footage name, e.g. "moray eel", "cleaner shrimp")
  and "search" = a 2-5 word stock search showing exactly that moment.
- {safe}
Return ONLY JSON: {{"title": "emotional title under 60 chars", "wiki": ["exact Wikipedia titles", "..."],
 "caption": "1 warm sentence + a question + 5 hashtags",
 "lines": [{{"text": "...", "animal": "...", "search": "..."}}]}}"""


def _cine(src, d, start, out, k):
    """Gentle cinematic shot: slow push-in, warm grade, soft dip from black (the emotional-reel look)."""
    cdur = _probe_dur(src) or 5.0
    st = start if start + 1.0 < cdur else 0.0
    zoom = f"zoompan=z='min(1.0+0.0009*on,1.10)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS}"
    vf = (f"scale={W * 1.1:.0f}:{H * 1.1:.0f}:force_original_aspect_ratio=increase,crop={W * 1.1:.0f}:{H * 1.1:.0f},"
          f"fps={FPS},tpad=stop_mode=clone:stop_duration={max(0.0, d - (cdur - st)) + 0.5:.2f},"
          f"trim=duration={d:.3f},setpts=PTS-STARTPTS,{zoom},eq=saturation=1.12:contrast=1.05:gamma=1.02,"
          f"colorbalance=rs=0.04:gs=0.01:bs=-0.04,fade=t=in:st=0:d={0.6 if k == 0 else 0.25}")
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-ss", f"{st:.2f}", "-i", src, "-an", "-vf", vf,
                    "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", out],
                   check=True, timeout=900)


def make_friends(cfg, recent=()):
    """A TRUE animal-friendship story in the style of the owner's favourite emotional reel - fact-checked against
    Wikipedia, real footage only (each clip looked at), one warm narrator, soft music, slow cinematic push-ins."""
    from . import real_shorts
    from . import voice as V
    from .writer import _fact_check, gemini_json
    s = gemini_json(cfg, FRIENDS_PROMPT.format(recent=", ".join(recent) or "none", safe=SAFE), temperature=0.8,
                    paid_backup=True)
    if not s or len(s.get("lines") or []) < 3:
        raise RuntimeError("no friendship script")
    from .banned import banned
    if banned(s):  # owner rule (26 Dec), before any voice or image work
        raise RuntimeError("script used a banned animal (pig / guinea pig family)")
    rows = s["lines"][:5]
    chk = {"hook": rows[0]["text"], "body": [r["text"] for r in rows[1:-1]], "cta": rows[-1]["text"],
           "title": s.get("title", ""), "wiki": s.get("wiki") or []}
    if not _fact_check(cfg, chk, paid_backup=True):
        raise RuntimeError(f"fact-check failed for '{s.get('title')}'")
    texts = [chk["hook"], *chk["body"], chk["cta"]]
    if len(texts) != len(rows):  # a line was cut by the checker: keep the clip searches of the lines that are left
        left = [r for r in rows if any(r["text"][:20] == x[:20] for x in texts)] or rows
        rows = (left + rows)[:len(texts)]
    s["title"] = chk.get("title") or s.get("title")
    log(f"Friendship story: {s['title']} ({len(texts)} lines, fact-checked)")
    work, used = tempfile.mkdtemp(prefix="cfr_"), set()
    try:  # the warm Gemini voice (free), else the Microsoft one
        wav, vdur, words = V.gemini_narrate(texts, cfg, work, cfg.get("english_gemini_voice", "Charon"),
                                            lang="English", tempo=0.95)
    except Exception as e:
        log(f"  Gemini voice failed ({str(e)[:100]}) - Microsoft voice")
        wav, vdur, words = V.narrate(" ".join(texts), {}, work, voices=["en-US-AndrewMultilingualNeural"],
                                     rate="-8%", pitch="-2Hz")
    if len(words) != sum(len(t.split()) for t in texts):
        allw = [w for t in texts for w in t.split()]
        tot, t0, words = sum(len(w) + 1 for w in allw), 0.05, []
        for w in allw:
            d = (vdur - 0.1) * (len(w) + 1) / tot
            words.append({"word": w, "start": t0, "end": t0 + d})
            t0 += d
    lead = 0.6
    starts, k = [], 0
    for t in texts:
        starts.append(lead + words[k]["start"] if k else 0.0)
        k += len(t.split())
    total = lead + vdur + 1.8
    clips = {}
    for i, (t, r) in enumerate(zip(texts, rows)):
        an = str(r.get("animal") or rows[0].get("animal") or "animal")
        c = real_shorts._pick_real(cfg, an, t, [r.get("search") or an, an], used, gemini_ok=False)
        if c:
            used.add(c["id"])
            try:
                clips[i] = real_shorts._get(c["url"], os.path.join(work, f"{c['id']}.mp4"))
                log(f"  line {i}: {an} clip {c['id']} ({c.get('why', '')})")
            except Exception as e:
                log(f"  line {i}: download failed {str(e)[:80]}")
    if len(clips) < len(texts) - 1:  # at most one shot may re-use a checked clip - never an off-topic picture
        raise RuntimeError(f"only {len(clips)} of {len(texts)} lines found real footage for '{s['title']}'")
    parts, prev = [], clips[min(clips)]
    for i in range(len(texts)):
        a, b = starts[i], (starts[i + 1] if i + 1 < len(texts) else total)
        src = clips.get(i, prev)
        prev = src
        out = os.path.join(work, f"p{i}.mp4")
        _cine(src, b - a, 0.0 if i in clips else 2.5, out, i)
        parts.append(out)
    lst, film = os.path.join(work, "list.txt"), os.path.join(work, "film.mp4")
    with open(lst, "w") as f:
        f.writelines(f"file '{p}'\n" for p in parts)
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
                    film], check=True)
    over, k = [], 0
    for i, t in enumerate(texts):  # captions never run from one sentence into the next
        n = len(t.split())
        _captions(words[k:k + n], lead, work, f"f{i}", over, (starts[i + 1] if i + 1 < len(texts) else total))
        k += n
    os.makedirs(OUT, exist_ok=True)
    out = os.path.join(OUT, "friends.mp4")
    _finish(film, [(wav, lead)], over, total, out, work, music_gain=0.22)  # music carries the emotion here
    shutil.rmtree(work, ignore_errors=True)
    return {"style": "friends", "file": "friends.mp4", "cost_usd": round(0.002 * len(texts) + 0.01, 3),
            **s, "lines": texts}


def _push(branch=BRANCH):
    hdr = subprocess.run(["git", "config", "--get", "http.https://github.com/.extraheader"],
                         capture_output=True, text=True).stdout.strip()
    url = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True).stdout.strip()
    tmp = tempfile.mkdtemp(prefix="cpush_")
    for f in os.listdir(OUT):
        shutil.copy(os.path.join(OUT, f), tmp)
    g = ["git", "-C", tmp]
    subprocess.run(g + ["init", "-q", "-b", branch], check=True)
    subprocess.run(g + ["config", "user.name", "video-factory-bot"], check=True)
    subprocess.run(g + ["config", "user.email", "factory-bot@users.noreply.github.com"], check=True)
    if hdr:
        subprocess.run(g + ["config", "http.https://github.com/.extraheader", hdr], check=True)
    subprocess.run(g + ["add", "-A"], check=True)
    subprocess.run(g + ["commit", "-q", "-m", "Comedy channel samples (not posted)"], check=True)
    subprocess.run(g + ["push", "-q", "-f", url, f"{branch}:{branch}"], check=True, timeout=300)
    log(f"comedy samples pushed to the '{branch}' branch (not posted)")


def run(task="comedy_sample"):
    if task.startswith("comedy_lab"):  # Dec 17: controlled model-capability tests, one approved clip at a time
        from . import model_lab
        return model_lab.run(task)
    if task.startswith("comedy_omni"):  # Dec 17: talking-animal skits (Google Omni Flash), script approved first
        from . import omni_skits
        return omni_skits.run(task)
    cfg = load_config()
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT, exist_ok=True)
    made = []
    if task in ("comedy_sample", "comedy_doc"):
        recent = []
        for attempt in range(3):  # an animal without enough real footage: try another one
            try:
                made.append(make_doc(cfg, recent))
                break
            except Exception as e:
                log(f"comedy doc attempt {attempt + 1} failed: {str(e)[:200]}")
                recent.append(str(e).rsplit("the ", 1)[-1][:30])
    if task == "comedy_friends":  # its own branch, so it never replaces the other samples
        recent = []
        for attempt in range(3):
            try:
                made.append(make_friends(cfg, recent))
                break
            except Exception as e:
                log(f"friendship story attempt {attempt + 1} failed: {str(e)[:200]}")
                recent.append(str(e)[-60:])
    if task in ("comedy_sample", "comedy_pets"):
        try:
            made += make_pets(cfg)
        except Exception as e:
            log(f"talking pets failed: {str(e)[:300]}")
    with open(os.path.join(OUT, "samples.json"), "w") as f:
        json.dump(made, f, indent=1, ensure_ascii=False)
    if made:
        _push("comedy-friends" if task == "comedy_friends" else BRANCH)
