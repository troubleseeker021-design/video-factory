"""AFC technical test lab (owner, Dec 23) - separate from the comedy model lab and from every channel.

Runs ONE approved AFC test step at a time: images (Gemini 3 Pro Image, paid from the Google prepay) and fight-test
clips (fal.ai image-to-video, paid from the fal balance). Nothing is ever posted.

Spending rules (owner, Dec 23):
  * The authorised budget is ZERO by default. Money becomes available only through an explicit authorisation task
    that Claude sends after MOE's yes:  afc_lab_authorize:<steps joined by +>:<max rupees>
    e.g. afc_lab_authorize:M1+M2:33.5   -> M1 and M2 may run, together spending at most Rs 33.5.
  * A step runs only if an authorisation names it AND has enough money left for the step's UPPER estimate.
  * Every step runs ONCE. A retry needs a new authorisation that names the step with the word retry:
    afc_lab_authorize:M1:16.8:retry
  * The sum of all authorisations can never exceed CEILING_INR (MOE's proposed Rs 600 test ceiling).
  * The 'running' mark is saved to GitHub BEFORE paying, so a crash can never cause a second paid attempt.
  * The exact model must be available and any master/keyframe a step needs must already be approved.
  * Everything is kept raw: outputs, the exact prompt, model id, every setting sent, the provider's full answer
    (with image bytes removed), token usage, estimated and actual cost, and any failure.

Tasks:  afc_lab_check                       free: lists models, validates prompts/settings, spends nothing
        afc_lab_authorize:<steps>:<rupees>[:retry]
        afc_lab:M1  afc_lab:M2              (Stage 1: the two masters only)
        afc_lab:KF1 .. afc_lab:KF4          (Stage 2 keyframes; KF3/KF4 = victory start frames)
        afc_lab:T1a / T2c / W1b ...          (Stage 2 clips: shot + model a=H3 Max Turbo, b=H3 Max, c=Kling 3 Pro)
        afc_lab:F1a/b/c  F2x  V1x  V2x       (Stages 3-5; a = H3 Max Turbo, b = H3 Max, c = Kling v3 Pro)
        afc_lab:A1x ... A5x                  (Stage 6)
        afc_lab_approve:<name>:<file>       (MOE approved this image, e.g. afc_lab_approve:sultan_master:M1.png)
        afc_lab_billed:<id>:<rupees>        (actual rupees billed, when known from the provider)"""
import base64
import copy
import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile

import requests

from . import fal_guard
from . import telegram as tg
from .common import DATA, STATE_SAFE_MB, ffmpeg_exe, log, read_json, state_mb, write_json

REAL_STATE = os.path.join(DATA, "cloud_state.json")
STATE_PATH = os.environ.get("AFC_LAB_STATE") or REAL_STATE   # simulations must use their own state file
BRANCH = "afc-tests"
REPO_RAW = "https://raw.githubusercontent.com/troubleseeker021-design/video-factory/afc-tests/"
CEILING_INR = 850.0          # owner Dec 24: raised from Rs 600 for the S7 test; NOT an authorisation
USD_INR = 96.0               # cautious planning rate
LIVE = os.environ.get("GITHUB_ACTIONS") == "true"
GEMINI = "https://generativelanguage.googleapis.com/v1beta"

PRO = "gemini-3-pro-image"
# Gemini 3 Pro Image, per image: 1,120 image tokens at $120/M + ~400 prompt tokens at $2/M + reference images at
# $0.0011 each + thinking tokens at the text-output rate (assumed $12/M; typically 700-900, upper 3,000).
IMG_EXPECTED_USD, IMG_UPPER_USD = 0.147, 0.1745
VIDEO = {  # code -> (fal endpoint, $ per second, start-image field, extra body)
    "a": ("minimax/h3-max-turbo/image-to-video", 0.04, "image_url",
          {"resolution": "768P", "prompt_expansion_mode": "disabled", "seed": 2412, "generate_audio": True}),
    "b": ("minimax/h3-max/image-to-video", 0.08, "image_url",
          {"resolution": "768P", "prompt_expansion_mode": "disabled", "seed": 2412, "generate_audio": True}),
    "c": ("fal-ai/kling-video/v3/pro/image-to-video", 0.168, "start_image_url",
          {"generate_audio": True, "cfg_scale": 0.5}),     # + negative_prompt from the pack
    "d": ("bytedance/seedance-2.0/fast/image-to-video", 0.2419, "image_url",      # owner-approved Dec 24, 720p price
          {"resolution": "720p", "aspect_ratio": "9:16", "generate_audio": True}),
    "e": ("kling/v4.5-preview/image-to-video", 0.066, "start_image_url",           # owner Dec 24: 480p draft, no audio
          {"resolution": "480p"}),
    "h": ("kling/v4.5-preview/draft-to-video", 0.246, "draft_id", {}),            # owner Dec 24: 1080p upgrade of a draft
    "f": ("bytedance/seedance-2.6/image-to-video", 0.5054, "image_url",           # full Seedance 2.6, 720p 9:16 (tokens H*W*s*24/1024 x $0.0234/1k)
          {"resolution": "720p", "aspect_ratio": "auto", "generate_audio": True}),
}
CLIP_S = 5
MINIMAX_OVERRUN_S = 0.7   # fal (checked Dec 23): H3 output "can run up to about 0.7 s longer", billed per second made
# Stage 2 (owner, Dec 23): shot -> (start keyframe, seconds). T = fight tests, W = victory celebrations.
# Dec 23: KF2 skipped for now (owner) - every fight test starts from the approved KF1 (KF1_r1, technical tests only).
STAGE2_SHOTS = {"T1": ("KF1", 4), "T2": ("KF1", 5), "T3": ("KF1", 5), "T4": ("KF1", 5), "T5": ("KF1", 5),
                "W1": ("KF3", 5), "W2": ("KF4", 5),
                # Combat ladder v2 (owner, Dec 24): single actions from the locked composite start frame KFC1
                "C1": ("KFC1", 5),
                "C2": ("KFC1", 5),   # jab - slip - counter (Kling 3 Pro only, owner Dec 24)
                "C3": ("KFC1", 3),   # step-in with an end frame (H3 Max Turbo, owner Dec 24)
                "C4": ("KFC1", 3),   # straight punch to end keyframe KFC3 (technical test, owner Dec 24)
                "C5": ("KFC1", 4),   # same punch on Seedance 2.0 Fast (owner Dec 24)
                "C6": ("KFC1", 4),   # attack-contact-reaction-recovery, start frame only (Kling 4.5 draft, owner Dec 24)
                # Episode 1 "The Open Challenge" (prepared Dec 24, nothing authorised): start frame only
                "E1S1": ("E1S1", 3), "E1S2": ("E1S2", 4), "E1S3": ("E1S3", 4), "E1S4": ("E1S4", 4),
                "E1S5": ("E1S5", 4), "E1S6": ("E1S6", 3), "E1R1": ("E1R1", 3), "E1S7": ("E1S7", 5)}
# Owner rule (Dec 24): AFC production uses only Kling 4.5 (draft "e" + upgrade "h") and full Seedance 2.6 ("f").
EP1_MODELS = {"E1S7": ("f",)}
# Which locked frame each Episode 1 shot may start from (owner Dec 24; S5: wide preferred, close-up fallback).
EP1_FRAMES = {"E1S1": ("EP1_S1_start.png",), "E1S2": ("EP1_S2_start.png",), "E1S3": ("EP1_S3_start.png",),
              "E1S4": ("EP1_S4_start.png",), "E1S5": ("EP1_S5_start_wide.png", "EP1_S5_start_close.png"),
              "E1S6": ("EP1_S6_start.png",), "E1R1": ("EP1_R1_start.png",), "E1S7": ("EP1_S7_start.png",)}            # S7 = dialogue / lip-sync on Seedance 2.6; every other E1 shot = Kling 4.5 draft
# Pixel locks (owner Dec 24): an E1 start frame is sent only if its decoded pixels match the registered checksum
# (the outputs folder re-encodes PNGs losslessly, so file checksums are not stable - pixels are).
LOCKED_PIXELS = {
                  "EP1_R1_start.png": "96d72d925ad75cef4cc0fbffe96d4009551ee226de5d2bc1873cd5fb5f09f1b6",
                  "EP1_S1_start.png": "2d5b3d0a47fcd432c9266a2de6d41b54993d088e1afb70a6b8adef3981fdb39a",
                  "EP1_S2_start.png": "5947a37e873894a0cd84aa6862039286639be6d65c1ac6cea9993ad1d837e6d1",
                  "EP1_S3_start.png": "92420450412abbf5eb2cba0df3324c610ffe144e401b3e9d5202311a8e168526",
                  "EP1_S4_start.png": "cf0ae9c118e612779b35d9e566e61bb9e727148ab5cb37ff2b69b4c307853e80",
                  "EP1_S5_start_close.png": "2270cefb945a3a3fa2f386ddb024afd735a41d0cbe4fb3514fff17a34ae8671c",
                  "EP1_S5_start_wide.png": "1e426782e7958bf59b5d9e4323b3ef62370a1a0a7cd2694a6fc88efa1cebf31b",
                  "EP1_S6_start.png": "fe25df7d56079b6f0c5101f232fb547ae9330a153b09bf1e040fe8e76b9ce5e5",
                  "EP1_S7_start.png": "644f7369e1d92f07f75eb7cd7220bac99f19fa60a2eeb9dfc47d89bbb95ebed8"
                 }
# Optional end keyframe per shot (owner, Dec 24): must be approved before the clip can run.
STAGE2_END = {"C3": "KFC2", "C4": "KFC3", "C5": "KFC3"}
IMAGE_SETTINGS = {"type": "image", "mime_type": "image/png", "aspect_ratio": "9:16", "image_size": "2K"}
PACK_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "afc_test_pack1.json")  # prompts, word for word from the Claude Doc


def _now():
    return _dt.datetime.utcnow().isoformat(timespec="seconds") + "Z"


def _pack():
    p = read_json(PACK_PATH, None)
    if not p:
        raise RuntimeError("factory/afc_test_pack1.json missing - nothing spent")
    return p


def _steps():
    img_exp, img_up = round(IMG_EXPECTED_USD * USD_INR, 2), round(IMG_UPPER_USD * USD_INR, 2)
    s = {"M1": {"kind": "master", "who": "sultan", "needs": []},
         "M2": {"kind": "master", "who": "toofan", "needs": []},
         }
    for v in s.values():
        v.update(est_inr=img_exp, upper_inr=img_up)
    # Stage 2 keyframes: the locked masters as references (KF1/KF2 both fighters; KF3/KF4 victory, one each).
    # KF2 also gets the approved KF1 as an arena reference (owner, Dec 23) so the Den stays identical.
    for kf, needs in (("KF1", ["sultan_master", "toofan_master"]),
                      ("KF2", ["sultan_master", "toofan_master", "KF1_keyframe"]),
                      ("KF3", ["sultan_master"]), ("KF4", ["toofan_master"])):
        exp = (1120 * 120 + 550 * 12 + 500 * 2) / 1e6 + 0.0011 * len(needs)
        up = (1120 * 120 + 3300 * 12 + 500 * 2) / 1e6 + 0.0011 * len(needs)
        s[kf] = {"kind": "keyframe", "needs": needs, "est_inr": round(exp * USD_INR, 2),
                 "upper_inr": round(up * USD_INR, 2)}
    # Stage 1b (owner, Dec 23): targeted edits of the first masters, using the raw M1/M2 files on the afc-tests
    # branch as references. Upper estimate: image 1,120 tok x $120/M + up to 3,300 text/thinking tok x $12/M
    # + ~500 prompt tok x $2/M + $0.0011 per input image.
    for tid, who, bases in (("M1e", "sultan", ["M1.png"]), ("M2e", "toofan", ["M2.png", "M1.png"]),
                           ("M2f", "toofan", ["M2e.png", "M1e.png"]),   # final Toofan refinement (owner review Dec 23)
                           # Plan v2 Step 1 (owner, Dec 23): new reference frames at fighting range. KF5 = start frame;
                           # KF6 = the approved KF5 one second later, jab missing.
                           # KF5 retry (owner, Dec 24): KF1_r1 removed - it was copied instead of used as a guide.
                           # Only the two locked masters; the arena is described in words, built from scratch.
                           ("KF5", "both", ["M1e.png", "M2f.png"]),
                           ("KF6", "both", ["@KF5_keyframe", "M1e.png", "M2f.png"])):
        exp = (1120 * 120 + 550 * 12 + 500 * 2) / 1e6 + 0.0011 * len(bases)
        up = (1120 * 120 + 3300 * 12 + 500 * 2) / 1e6 + 0.0011 * len(bases)
        s[tid] = {"kind": "edit", "who": who, "bases": bases, "needs": [],
                  "est_inr": round(exp * USD_INR, 2), "upper_inr": round(up * USD_INR, 2)}
    # KF6 may only start from a KF5 that finished AND that MOE's review approved (owner, Dec 23):
    # "@name" bases are resolved through lab["approved"], and "after" is checked before anything is paid.
    s["KF6"].update(needs=["KF5_keyframe"], after="KF5")
    # Compositing assets (owner, Dec 24): each fighter alone in a measured stance, then the empty arena.
    # Generated one at a time; each needs the previous asset generated AND approved by MOE first.
    for tid, bases, after in (("SUL1", ["M1e.png", "pose_guide_sultan.png"], None),
                              # cam02 (owner, Dec 24): lower cage-side camera; SUL1 doubles as the light/camera reference
                              # TOO1 retry (owner, Dec 24): SUL1 removed - Toofan copied its facing; guide v3 has arrows
                              ("TOO1", ["M2f.png", "pose_guide_toofan_v3.png"], "SUL1"),
                              # ARENA1 v2 (owner, Dec 24): one empty-arena plate for cam02 52 mm / 260 px lens shift; the
                              # 58 mm / 200 px camera is a crop of it. Gated on Toofan's FINAL production asset (below).
                              ("ARENA1", ["arena_guide_cam02_52s.png"], "TOO1E"),
                              # TOO1 costume/stance edit (owner, Dec 24): TOO1_r1 is the base image, M2f the costume
                              # reference only. Never regenerates Toofan. Runs only after MOE approves TOO1_r1 as the
                              # edit base; the edited result is then masked back onto TOO1_r1 (hips and legs only), free.
                              ("TOO1E", ["@TOO1_edit_base", "M2f.png"], "TOO1")):
        exp = (1120 * 120 + 550 * 12 + 1000 * 2) / 1e6 + 0.0011 * len(bases)
        up = (1120 * 120 + 3300 * 12 + 1000 * 2) / 1e6 + 0.0011 * len(bases)
        s[tid] = {"kind": "edit", "who": "asset", "bases": bases, "needs": [f"{after}_asset"] if after else [],
                  "est_inr": round(exp * USD_INR, 2), "upper_inr": round(up * USD_INR, 2)}
        if after:
            s[tid].update(after=after, after_key=f"{after}_asset")
    s["TOO1E"].update(needs=["TOO1_edit_base"], after_key="TOO1_edit_base")
    # SUL2 (owner, Dec 24): ONE posed jab keyframe asset edited from the approved SUL1, cap Rs 15. Upper estimate uses
    # 1,000 thinking tokens (observed on our edits: 241-305); Google has no hard cap, so this is an estimate only.
    exp = (1120 * 120 + 550 * 12 + 1000 * 2) / 1e6 + 0.0011
    up = (1120 * 120 + 1000 * 12 + 1000 * 2) / 1e6 + 0.0011
    s["SUL2"] = {"kind": "edit", "who": "asset", "bases": ["SUL1.png"], "needs": ["SUL1_asset"],
                 "est_inr": round(exp * USD_INR, 2), "upper_inr": round(up * USD_INR, 2)}
    # ARENA1 accepts only the owner-approved FINAL composited cut-out (TOO1E's edit masked onto TOO1_r1, made free),
    # never the raw TOO1E.png, and only if the file on the assets branch still has the locked checksum.
    s["ARENA1"].update(after="TOO1E", after_key="TOO1_asset", needs=["TOO1_asset"],
                       expect_file="TOO1E_final_cutout.png",
                       expect_sha256="be8c9d9438899de8a0e2dbb572fc211963f895c88c966c45c32c2c08c3ce5e9f")
    # C6 1080p upgrade (owner Dec 24, cap Rs 96): the existing C6e draft only - same take, nothing regenerated.
    s["C6H"] = {"kind": "clip", "shot": "C6", "model": "h", "secs": 4, "needs": [], "upgrade_of": "C6e",
                "est_inr": round(0.246 * 4 * USD_INR, 2), "upper_inr": 96.0}
    for shot, (kf, secs) in STAGE2_SHOTS.items():   # price is per second of output, so exact
        for code, (_ep, usd, _f, _x) in VIDEO.items():
            if code == "h":                        # upgrades are their own steps, never a new shot
                continue
            if shot.startswith("E1") and code not in EP1_MODELS.get(shot, ("e",)):
                continue                           # approved production models only
            if code == "f" and not shot.startswith("E1"):
                continue                           # Seedance 2.6 is used only where an approved shot names it
            over = MINIMAX_OVERRUN_S if code in ("a", "b") else (0.1 if code in ("e", "f") else 0.0)
            s[f"{shot}{code}"] = {"kind": "clip", "shot": shot, "model": code, "secs": secs,
                                  "needs": [kf + "_keyframe"] + ([STAGE2_END[shot] + "_keyframe"] if shot in STAGE2_END else []),
                                  "est_inr": round(usd * secs * USD_INR, 2),
                                  "upper_inr": round(usd * (secs + over) * USD_INR, 2)}
        if shot.startswith("E1") and "f" not in EP1_MODELS.get(shot, ("e",)):
            # 1080p upgrade of that shot's own 480p draft: same take; separate step, separate approval, sent
            # only while the draft is valid (provider expiry is ~1 h after the request).
            s[f"{shot}H"] = {"kind": "clip", "shot": shot, "model": "h", "secs": secs, "needs": [],
                             "upgrade_of": f"{shot}e", "est_inr": round(0.246 * secs * USD_INR, 2),
                             "upper_inr": round(0.246 * (secs + 0.1) * USD_INR, 2)}
    return s


def _pixel_sha(data):
    """SHA-256 of decoded RGB pixels + shape (same rule as tools/pixhash.py)."""
    from PIL import Image
    import io
    im = Image.open(io.BytesIO(data)).convert("RGB")
    return hashlib.sha256(im.tobytes() + str((im.size[1], im.size[0], 3)).encode()).hexdigest()


def _lab(st):
    lab = st.setdefault("afc_lab", {})
    for k, v in (("authorizations", []), ("tests", {}), ("approved", {}), ("events", []), ("halts", {})):
        lab.setdefault(k, v)
    # one-time migration (Dec 23): a balance refusal recorded before this code existed still halts its provider
    for tid, t in lab["tests"].items():
        if isinstance(t, dict) and t.get("status") == "failed" and not t.get("reconciled"):
            ref = _refusal(" ".join(t.get("failure_reasons") or []))
            if ref and ref["balance"]:
                if t.get("kind") == "clip":
                    fal_guard.halt_now(ref["text"], f"AFC {tid} (recorded before the guard existed)")
                elif "google" not in lab["halts"]:
                    lab["halts"]["google"] = {"since": t.get("finished"), "by": tid, "reason": ref["text"]}
    return lab


def _outcome(err, kind):
    """refused (confirmed: said no at submission, nothing generated) | uncertain | failed."""
    if kind == "clip":
        return fal_guard.classify(err)
    return "refused" if _refusal(str(err)) else "failed"


def _open_settlements(lab, prov):
    """AFC requests to this provider that were refused or uncertain and are not yet reconciled by MOE."""
    out = []
    for k, t in lab["tests"].items():
        if not isinstance(t, dict) or k.endswith(("_history", "_refused", "_uncertain")):
            continue
        if ("fal" if t.get("kind") == "clip" else "google") != prov or t.get("reconciled"):
            continue
        legacy = t.get("status") == "failed" and _refusal(" ".join(t.get("failure_reasons") or []))
        if t.get("status") in ("refused", "uncertain") or legacy:
            out.append(k)
    return out


def _next_fal_need_usd(lab):
    """The most the next authorised AFC fal.ai generation can cost, in USD (0 if none is authorised)."""
    steps, need = _steps(), 0.0
    for a in lab["authorizations"]:
        if a.get("closed") or a.get("frozen"):
            continue
        for sid in a["steps"]:
            st_ = steps.get(sid)
            if st_ and st_["kind"] == "clip" and sid not in a.get("used_by", []):
                need = max(need, st_["upper_inr"] / USD_INR)
    return round(need, 2)


def fal_admin(task):
    """fal_resume:<balance USD> | fal_report - the factory-wide fal.ai guard, run as a factory task."""
    st = read_json(STATE_PATH, {})
    lab = _lab(st)
    if task == "fal_report":
        log("fal.ai ledger: " + json.dumps(fal_guard.report(), indent=1)[:3000])
        write_json(STATE_PATH, st)
        return
    if task.startswith("fal_settle:"):                  # fal_settle:<reservation id>|run:<run id>:<usd> (MOE)
        body = task[len("fal_settle:"):]
        rid, _, usd = body.rpartition(":")
        ok, msg = fal_guard.settle(rid, usd)
        _event(lab, msg)
        write_json(STATE_PATH, st)
        return
    if task.startswith("fal_limit:"):                   # fal_limit:<workflow>:<usd> (MOE only)
        _, flow, usd = (task.split(":", 2) + ["", ""])[:3]
        ok, msg = fal_guard.set_limit(flow, usd)
        _event(lab, msg)
        write_json(STATE_PATH, st)
        return
    bal = task.split(":", 1)[1] if ":" in task else ""
    open_ = _open_settlements(lab, "fal")
    if open_:
        msg = f"fal.ai NOT resumed: reconcile {open_} first (afc_lab_billed:<step>:<rupees>)"
    else:
        ok, msg = fal_guard.resume(bal, _next_fal_need_usd(lab), note="fal_resume task")
    _event(lab, msg)
    write_json(STATE_PATH, st)


# ------------------------------------------------------------------ provider refusals (owner, Dec 23)
# A refusal = the provider said no BEFORE generating anything (HTTP 401/402/403/429 at submission).
# It is recorded in full, keeps its reservation until MOE confirms zero billing, and - when it is about money
# (balance, quota, locked account) - halts every further request to that provider until MOE resumes it after
# checking the balance. Nothing is ever topped up or retried automatically.
BALANCE_WORDS = ("exhausted balance", "insufficient", "user is locked", "quota", "top up", "billing", "credit")


def _refusal(msg):
    m = re.search(r"fal\.ai refused [^:]+: (\d{3})", msg) or re.search(r"Google refused \((\d{3})\)", msg)
    if not m or int(m.group(1)) not in (401, 402, 403, 429):
        return None
    low = msg.lower()
    return {"http": int(m.group(1)), "balance": any(w in low for w in BALANCE_WORDS), "text": msg[:400]}


def _event(lab, msg):
    lab["events"].append({"t": _now(), "msg": msg})
    log("AFC lab: " + msg)


def _authorised_total(lab):
    """Counts toward the Rs 600 ceiling: what a finished authorisation actually spent, and the full maximum of
    any authorisation that still has unrun steps."""
    tot = 0.0
    for a in lab["authorizations"]:
        closed = (set(a["steps"]) <= set(a.get("used_by", [])) or a.get("closed")) and not a.get("frozen")
        tot += a["spent_inr"] if closed else a["max_inr"]
    return round(tot, 2)


def _find_auth(lab, tid, retry, need_inr):
    """The authorisation that names this step, matches retry/first attempt, is unused for it, and has the most
    money left. Returns (authorisation or None, rupees left on the best matching one)."""
    best = None
    for a in lab["authorizations"]:
        if tid in a["steps"] and a.get("retry", False) == retry and tid not in a.get("used_by", []) \
                and not a.get("closed"):
            if best is None or a["max_inr"] - a["spent_inr"] > best["max_inr"] - best["spent_inr"]:
                best = a
    if best is None:
        return None, 0.0
    left = round(best["max_inr"] - best["spent_inr"], 2)
    return (best if left >= need_inr else None), left


# ------------------------------------------------------------------ Gemini (Interactions API)
def _gemini_key():
    k = os.environ.get("VEO_API_KEY", "").strip()
    if not k:
        raise RuntimeError("VEO_API_KEY missing - nothing spent")
    return k


def _gemini_models(key):
    r = requests.get(f"{GEMINI}/models", params={"pageSize": 200}, headers={"x-goog-api-key": key}, timeout=60)
    r.raise_for_status()
    return {m.get("name", "").split("/")[-1] for m in r.json().get("models", [])}


def _images_in(answer):
    """Every image block in an Interactions answer, in order, with the step type it came from. Google documents
    image blocks as {"type": "image", "mime_type": ..., "data": <base64>} and says the convenience output_image is
    'the last generated image block'; thinking can also produce interim images inside 'thought' steps."""
    found = []

    def walk(node, step_type):
        if isinstance(node, dict):
            st = node.get("type") if node.get("type") in ("model_output", "thought", "user_input") else step_type
            if node.get("type") == "image" and isinstance(node.get("data"), str) and len(node["data"]) > 100:
                found.append({"step": step_type, "mime_type": node.get("mime_type", "image/png"), "data": node["data"]})
            for v in node.values():
                walk(v, st)
        elif isinstance(node, list):
            for v in node:
                walk(v, step_type)
    walk(answer.get("steps", answer), None)
    if not found and isinstance(answer.get("output_image"), dict):
        o = answer["output_image"]
        found.append({"step": "model_output", "mime_type": o.get("mime_type", "image/png"), "data": o.get("data", "")})
    return [f for f in found if f["step"] != "user_input"]


DROP_KEYS = ("signature", "thought_signature", "thoughtSignature")  # Google's encrypted reasoning codes: never reused
BIG_TEXT = 200000  # any other field this huge is only logged and flagged, never removed


def _strip_bytes(answer):
    """The provider's full answer, kept for the record, with base64 image bytes replaced by their length and any
    other huge blob (e.g. a 7 MB 'thought signature') replaced by its length + sha256 - the state file stays small."""
    a = copy.deepcopy(answer)

    def walk(node):
        if isinstance(node, dict):
            for k, v in list(node.items()):
                if k == "data" and isinstance(v, str) and len(v) > 100:
                    node[k] = f"<{len(v)} base64 chars saved as a file>"
                elif k in DROP_KEYS and isinstance(v, str) and len(v) > 100:
                    node[k] = f"<{len(v)} chars omitted, sha256 {hashlib.sha256(v.encode()).hexdigest()}>"
                elif isinstance(v, str) and len(v) > BIG_TEXT:  # unknown huge field: flagged, never cut
                    log(f"AFC lab FLAG: unknown {len(v)}-char field '{k}' kept as is "
                        f"(sha256 {hashlib.sha256(v.encode()).hexdigest()}) - owner to review")
                else:
                    walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(a)
    return a


def _gemini_image(prompt, refs, key):
    inp = [{"type": "text", "text": prompt}] + [
        {"type": "image", "mime_type": "image/png", "data": base64.b64encode(b).decode()} for b in refs]
    body = {"model": PRO, "input": inp, "response_format": IMAGE_SETTINGS}
    r = requests.post(f"{GEMINI}/interactions", json=body, timeout=600,
                      headers={"x-goog-api-key": key, "Content-Type": "application/json"})
    if r.status_code >= 400:
        raise RuntimeError(f"Google refused ({r.status_code}): {r.text[:400]}")
    return r.json(), {k: v for k, v in body.items() if k != "input"}


def _actual_image_inr(usage):
    """Real cost of one Gemini 3 Pro Image request from Google's token counts (prices verified on the live pricing
    page, Dec 23): 1,120 image tokens at $120/M for a 1K/2K image, text+thinking output at $12/M, input at $2/M.
    Conservative: any output tokens beyond the image's 1,120 and any separately reported thinking tokens are both
    charged at the text rate (possible double count = over-estimate, never under). Returns None if the answer has
    no recognisable token counts - then the authorisation is frozen until MOE confirms."""
    if not isinstance(usage, dict):
        return None
    def pick(*keys):
        for k, v in usage.items():
            kl = k.lower()
            if all(x in kl for x in keys) and isinstance(v, (int, float)):
                return v
        return None
    inp, out, thought = pick("input", "token"), pick("output", "token"), pick("thought")
    if out is None and thought is None:
        return None
    usd = 1120 * 120 + max((out or 0) - 1120, 0) * 12 + (thought or 0) * 12 + (inp or 0) * 2
    return round(usd / 1e6 * USD_INR, 2)


def _usage(answer):
    for k in ("usage", "usage_metadata", "usageMetadata"):
        if isinstance(answer.get(k), dict):
            return answer[k]
    return {}


# ------------------------------------------------------------------ fal
def _fal_body(code, prompt, image_url, secs=CLIP_S, negative=None):
    _ep, _usd, field, extra = VIDEO[code]
    dur = secs if code in ("a", "b", "e") else str(secs)   # MiniMax + Kling 4.5: number; Kling 3 / Seedance: text
    body = {"prompt": prompt, field: image_url, "duration": dur, **extra}
    if code == "c" and negative:
        body["negative_prompt"] = negative
    return body


def _fal_clip(code, body):
    from .anim_sample import _fal
    out = _fal(VIDEO[code][0], body)
    url = ((out or {}).get("video") or {}).get("url")
    if not url:
        raise RuntimeError(f"no video in fal answer: {str(out)[:300]}")
    return url, out


# ------------------------------------------------------------------ review material (raw, never edited)
def _frame_sheets(clip, prefix, secs=CLIP_S):
    sheets = []
    for sec in range(secs + 1):
        out = f"{prefix}_frames_{sec}s.jpg"
        r = subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-ss", str(sec), "-t", "1", "-i", clip, "-vf",
                            "scale=180:-2,drawtext=text='%{pts\\:hms}':x=3:y=3:fontsize=12:fontcolor=yellow:box=1:"
                            "boxcolor=black@0.6,tile=6x5", "-frames:v", "1", "-q:v", "3", out], timeout=120)
        if r.returncode == 0 and os.path.exists(out):
            sheets.append(out)
    return sheets


def _push(files, msg):
    hdr = subprocess.run(["git", "config", "--get", "http.https://github.com/.extraheader"],
                         capture_output=True, text=True).stdout.strip()
    url = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True).stdout.strip()
    tmp = tempfile.mkdtemp(prefix="afcpush_")
    g = ["git", "-C", tmp]
    subprocess.run(g + ["init", "-q", "-b", BRANCH], check=True)
    for k, v in (("user.name", "video-factory-bot"), ("user.email", "factory-bot@users.noreply.github.com")):
        subprocess.run(g + ["config", k, v], check=True)
    if hdr:
        subprocess.run(g + ["config", "http.https://github.com/.extraheader", hdr], check=True)
    if subprocess.run(g + ["fetch", "-q", "--depth", "1", url, BRANCH], capture_output=True).returncode == 0:
        subprocess.run(g + ["checkout", "-q", "FETCH_HEAD"], check=True)
        subprocess.run(g + ["checkout", "-q", "-B", BRANCH], check=True)
    for f in files:
        shutil.copy(f, tmp)
    subprocess.run(g + ["add", "-A"], check=True)
    subprocess.run(g + ["commit", "-q", "-m", msg], check=True)
    subprocess.run(g + ["push", "-q", url, f"{BRANCH}:{BRANCH}"], check=True, timeout=300)   # appends, never forced
    shutil.rmtree(tmp, ignore_errors=True)


def _persist_lock(st, label):
    """Save the 'running' mark BEFORE paying - to THIS module's state file (a simulation never touches the real one)
    and, on a real GitHub run, push it, so a crash can never cause a second paid attempt."""
    write_json(STATE_PATH, st)
    if not LIVE or STATE_PATH != REAL_STATE:
        return True
    g = ["git", "-C", os.path.dirname(DATA)]
    for k, v in (("user.name", "video-factory-bot"), ("user.email", "factory-bot@users.noreply.github.com")):
        subprocess.run(g + ["config", k, v], check=False)
    subprocess.run(g + ["add", os.path.relpath(STATE_PATH, os.path.dirname(DATA))], check=True)
    subprocess.run(g + ["commit", "-q", "-m", f"AFC lab: {label} running (lock before paid request)"], check=True)
    for _ in range(3):
        if subprocess.run(g + ["push", "-q"], capture_output=True, timeout=120).returncode == 0:
            return True
        subprocess.run(g + ["pull", "-q", "--rebase"], capture_output=True, timeout=120)
    return False


def _raw(name):
    r = requests.get(REPO_RAW + name, timeout=60)
    r.raise_for_status()
    return r.content


def _save(work, name, data):
    p = os.path.join(work, name)
    with open(p, "wb") as f:
        f.write(data)
    return p


# ------------------------------------------------------------------ free check
def check():
    """Free: no generation. Lists the Gemini models, validates the prompt pack and every request body."""
    pack, steps, problems = _pack(), _steps(), []
    for tid, s in steps.items():
        if s["kind"] == "master" and not pack["masters"].get(s["who"]):
            problems.append(f"{tid}: prompt missing")
        if s["kind"] == "edit" and not pack.get("edits", {}).get(tid):
            problems.append(f"{tid}: prompt missing")
        if s["kind"] == "keyframe" and not pack["keyframes"].get(tid):
            problems.append(f"{tid}: prompt missing")
        if s["kind"] == "clip" and not pack["shots"].get(s["shot"]):
            problems.append(f"{tid}: prompt missing")
        if s["kind"] == "clip" and s["model"] == "c" and not pack.get("kling_negative"):
            problems.append(f"{tid}: Kling negative prompt missing")
    have = _gemini_models(_gemini_key())
    found = PRO in have
    log(f"AFC lab check: {PRO} available = {found}; image models seen = {sorted(m for m in have if 'image' in m)}")
    log(f"AFC lab check: prompt problems = {problems or 'none'}")
    log("AFC lab check: example bodies -> M1 " + json.dumps({"model": PRO, "response_format": IMAGE_SETTINGS}) +
        " | T1a " + json.dumps({k: v for k, v in _fal_body('a', '...', 'URL', 4).items() if k != 'prompt'}) +
        " | T2c " + json.dumps({k: v for k, v in _fal_body('c', '...', 'URL', 5, pack.get('kling_negative'))
                                .items() if k != 'prompt'}))
    return found and not problems


def parts_paid(task):
    """Only a step run (afc_lab:<step>) can call a paid provider; admin / free tasks are never blocked."""
    return task.split(":")[0] == "afc_lab"


def compact(path=None):
    """Free, no network: strips huge blobs from every stored AFC provider answer (tests and their histories).
    Keeps every record, cost, id and checksum; only the multi-megabyte strings go."""
    path = path or STATE_PATH
    before = os.path.getsize(path) if os.path.exists(path) else 0
    st = read_json(path, {})
    lab = st.get("afc_lab") or {}
    n = 0
    for tid, t in (lab.get("tests") or {}).items():
        for rec in (t if isinstance(t, list) else [t]):
            if isinstance(rec, dict) and isinstance(rec.get("provider_answer"), (dict, list)):
                rec["provider_answer"] = _strip_bytes(rec["provider_answer"]); n += 1
    write_json(path, st)
    after = os.path.getsize(path)
    log(f"AFC lab compact: {n} provider answers cleaned; state file {before / 1e6:.1f} MB -> {after / 1e6:.1f} MB")
    return after < before or n == 0


def _upgrade_funded(lab, tid, step):
    """Owner rule (Dec 25): a Kling draft is sent only if its 1080p upgrade is ALREADY authorised and affordable,
    so a good draft can never expire waiting for money. The upgrade itself still needs its own explicit run."""
    up = f"{step['shot']}H"
    ust = _steps().get(up) or {}
    auth, left = _find_auth(lab, up, False, ust.get("upper_inr", 0))
    if not auth:
        _upgrade_funded.why = f"draft needs its upgrade {up} authorised first (up to Rs {ust.get('upper_inr')}; has Rs {left:.2f})"
        return False
    try:
        free = fal_guard.room("AFC")
    except Exception as e:                       # unreadable guard = not affordable
        _upgrade_funded.why = f"fal guard unreadable ({str(e)[:80]})"
        return False
    need = round((step["upper_inr"] + ust["upper_inr"]) / USD_INR, 4)
    if free + 1e-9 < need:
        _upgrade_funded.why = f"AFC fal room ${free:.2f} < ${need:.2f} for draft + upgrade"
        return False
    return True


# ------------------------------------------------------------------ main
def run(task):
    if not LIVE and STATE_PATH == REAL_STATE:
        raise RuntimeError("afc lab: not a GitHub run - refusing to touch the real database")
    if task == "afc_lab_check":
        return check()
    if task == "afc_lab_compact":  # free, one-time (owner, 26 Dec): shrink the state file below GitHub's 100 MB limit
        return compact()
    if state_mb(STATE_PATH) >= STATE_SAFE_MB and parts_paid(task):  # owner, 26 Dec: safety stop at 80 MB
        compact()  # free maintenance first
        if state_mb(STATE_PATH) >= STATE_SAFE_MB:
            log(f"AFC lab: state file over {STATE_SAFE_MB} MB - paid AFC steps refused until it is cleaned")
            return
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    parts = task.split(":")
    st = read_json(STATE_PATH, {})
    lab = _lab(st)
    steps = _steps()

    if parts[0] == "afc_lab_authorize":                 # afc_lab_authorize:M1+M2:33.5[:retry]
        names, amount, retry = parts[1].split("+"), float(parts[2]), len(parts) > 3 and parts[3] == "retry"
        bad = [n for n in names if n not in steps]
        if bad or amount <= 0:
            _event(lab, f"authorisation refused: unknown steps {bad} or amount {amount}")
        elif _authorised_total(lab) + amount > CEILING_INR:
            _event(lab, f"authorisation refused: would exceed the Rs {CEILING_INR:.0f} ceiling")
        else:
            lab["authorizations"].append({"steps": names, "max_inr": amount, "spent_inr": 0.0, "retry": retry,
                                          "used_by": [], "date": _now()})
            _event(lab, f"authorised {names} up to Rs {amount}{' (retry)' if retry else ''}")
        write_json(STATE_PATH, st)
        return
    if parts[0] == "afc_lab_voices":                    # afc_lab_voices:S7 - FREE voice auditions (edge-tts only)
        from . import afc_voice
        work = tempfile.mkdtemp(prefix="afc_voices_")
        vid = os.path.join(work, afc_voice.S7_VIDEO)
        with open(vid, "wb") as f:
            f.write(_raw(afc_voice.S7_VIDEO))
        send = (lambda path, cap: tg.send_video(chat, path, cap)) if chat else None
        res = afc_voice.audition(vid, os.path.join(work, "out"), push=_push, send=send)
        _event(lab, "S7 voice auditions: " + "; ".join(f"#{r['sample']} {r.get('sync_check', r.get('error', 'ref'))}"
                                                        for r in res))
        write_json(STATE_PATH, st)
        return
    if parts[0] == "afc_lab_approve":
        lab["approved"][parts[1]] = parts[2]
        _event(lab, f"approved {parts[1]} = {parts[2]}")
        write_json(STATE_PATH, st)
        return
    if parts[0] == "afc_lab_close":                     # afc_lab_close:KF2 - release unused steps (owner decision)
        for a in lab["authorizations"]:
            if parts[1] in a["steps"] and parts[1] not in a.get("used_by", []) and not a.get("closed"):
                a["closed"] = f"{parts[1]} released unused on {_now()} (owner)"
                _event(lab, f"authorisation {a['steps']} closed: {parts[1]} released; it counts at Rs {a['spent_inr']} spent")
        write_json(STATE_PATH, st)
        return
    if parts[0] == "afc_lab_billed":                    # afc_lab_billed:T1a:0 (MOE checked the provider's billing)
        tid, checked = parts[1], len(parts) > 3 and parts[3] == "checked"
        try:
            amount = float(parts[2])
            assert amount >= 0 and amount == amount and amount != float("inf")
        except Exception:
            _event(lab, f"billing for {tid} not recorded: '{parts[2] if len(parts) > 2 else ''}' is not an amount")
            write_json(STATE_PATH, st)
            return
        t = lab["tests"].get(tid)
        if t is None:                   # idempotent: already reconciled (or never ran) - nothing is released twice
            done = [r for r in lab["tests"].get(tid + "_refused", []) + lab["tests"].get(tid + "_uncertain", [])
                    if r.get("reconciled")]
            _event(lab, f"{tid}: " + ("already reconciled - nothing released again" if done else "no such test run"))
            write_json(STATE_PATH, st)
            return
        t["billed_inr"] = amount
        _event(lab, f"{tid} billed Rs {amount} (confirmed by MOE)")
        legacy = t.get("status") == "failed" and _refusal(" ".join(t.get("failure_reasons") or []))
        kind = "refused" if (t.get("status") == "refused" or legacy) else t.get("status")
        if t.get("fal_reservation") and kind in ("uncertain", "failed") and (checked or amount > 0):
            ok_, msg_ = fal_guard.settle(t["fal_reservation"], round(amount / USD_INR, 4),
                                         note=f"AFC {tid}: MOE confirmed Rs {amount} from fal's billing")
            _event(lab, "fal guard: " + msg_)
        if kind == "done" and not t.get("reconciled"):     # owner, Dec 24: settle a finished test to its real bill
            for a in lab["authorizations"]:
                if a.get("date") == t.get("authorisation") and tid in a.get("used_by", []):
                    held = t.get("actual_inr_from_tokens") if t.get("actual_inr_from_tokens") is not None else t.get("upper_inr", 0)
                    a["spent_inr"] = round(a["spent_inr"] - held + amount, 2)
                    _event(lab, f"{tid}: reservation Rs {held} replaced by the confirmed bill Rs {amount}")
                    break
            t["reconciled"] = _now()
        if kind in ("refused", "uncertain") and amount == 0 and (kind == "refused" or checked):
            key = f"{tid}@{t.get('started')}"            # one release per attempt, ever
            for a in lab["authorizations"]:
                if a.get("date") == t.get("authorisation") and tid in a.get("used_by", []) \
                        and key not in [r.get("key") for r in a.get("released", [])]:
                    a["used_by"].remove(tid)
                    a["spent_inr"] = round(a["spent_inr"] - t.get("upper_inr", 0), 2)
                    a.setdefault("released", []).append({"key": key, "step": tid, "inr": t.get("upper_inr"),
                                                         "on": _now()})
            t.update(reconciled=_now(), outcome=f"{kind} - zero billed (confirmed by MOE); reservation released "
                                                "and attempt restored")
            lab["tests"].setdefault(f"{tid}_{kind}", []).append(t)   # complete record kept, never overwritten
            del lab["tests"][tid]
            _event(lab, f"{tid}: zero billing confirmed - Rs {t.get('upper_inr')} released, attempt restored")
        elif kind == "uncertain" and amount == 0:
            _event(lab, f"{tid}: uncertain submission - check fal's request history first, then "
                        f"afc_lab_billed:{tid}:0:checked. Nothing released.")
        elif kind in ("refused", "uncertain"):
            t["reconciled"] = _now()
            _event(lab, f"{tid}: {kind} but billed Rs {amount} - attempt NOT restored; MOE to decide")
        write_json(STATE_PATH, st)
        return
    if parts[0] == "afc_lab_resume":                    # afc_lab_resume:google:<note> (Google key, AFC only)
        prov = parts[1]                                 # fal.ai is resumed factory-wide with fal_resume:<balance>
        if prov == "fal":
            write_json(STATE_PATH, st)
            return fal_admin("fal_resume:" + (parts[2] if len(parts) > 2 else ""))
        open_ = _open_settlements(lab, prov)
        if open_:
            _event(lab, f"{prov} NOT resumed: reconcile {open_} first (afc_lab_billed:<step>:<rupees>)")
        elif lab["halts"].pop(prov, None) is not None:
            lab.setdefault("halt_log", []).append({"event": "resumed", "provider": prov, "t": _now()})
            _event(lab, f"{prov} resumed by MOE")
        else:
            _event(lab, f"{prov} was not halted - nothing to resume")
        write_json(STATE_PATH, st)
        return

    tid = parts[1] if len(parts) > 1 else ""
    step = steps.get(tid)
    if not step:
        _event(lab, f"unknown step {tid!r} - nothing done")
        write_json(STATE_PATH, st)
        return
    prev = lab["tests"].get(tid)
    retry = bool(prev and prev.get("status") in ("running", "done", "failed"))
    auth, left = _find_auth(lab, tid, retry, step["upper_inr"])
    reason = None
    named = any(tid in a["steps"] and a.get("retry", False) == retry and tid not in a.get("used_by", [])
                and not a.get("closed") for a in lab["authorizations"])
    frozen = [a for a in lab["authorizations"] if tid in a["steps"] and a.get("frozen")
              and tid not in a.get("used_by", [])]
    if not named:
        reason = ("already ran - a retry needs its own authorisation" if retry
                  else "no authorisation for this step (budget is zero by default)")
    elif frozen:
        reason = f"authorisation frozen: {frozen[0]['frozen']}"
    elif not auth:
        reason = f"authorisation has Rs {left:.2f} left, step needs up to Rs {step['upper_inr']}"
    else:
        missing = [n for n in step["needs"] if n not in lab["approved"]]
        src = lab["tests"].get(step.get("upgrade_of") or "") or {}
        exp = ((src.get("provider_answer") or {}).get("draft_expires_at") or 0) / 1000
        if missing:
            reason = f"needs approved {missing} first"
        elif step.get("upgrade_of") and not (src.get("provider_answer") or {}).get("draft_id"):
            reason = f"{step['upgrade_of']} has no draft id"
        elif step.get("upgrade_of") and exp < _dt.datetime.now(_dt.timezone.utc).timestamp() + 120:   # aware UTC (Dec 24 fix)
            reason = f"draft of {step['upgrade_of']} expired or expires within 2 minutes - not sent"
        elif step.get("upgrade_of") and (lab["tests"].get(step["upgrade_of"]) or {}).get("status") != "done":
            reason = f"{step['upgrade_of']} is not a finished draft"
        elif step.get("shot", "").startswith("E1") and step["model"] == "e" and not _upgrade_funded(lab, tid, step):
            reason = _upgrade_funded.why
        elif step.get("shot", "").startswith("E1") and not step.get("upgrade_of"):
            fname = lab["approved"].get(step["needs"][0])
            want = LOCKED_PIXELS.get(fname or "")
            if fname not in EP1_FRAMES.get(step["shot"], ()):
                reason = f"{step['needs'][0]} is {fname!r}, not the locked start frame for {step['shot']}"
            elif not want:
                reason = f"{step['needs'][0]} is {fname!r}, not a pixel-locked Episode 1 frame"
            else:
                try:
                    got = _pixel_sha(_raw(fname))
                except Exception as e:                  # free check; nothing is paid if it fails
                    got = f"unreadable ({str(e)[:80]})"
                if got != want:
                    reason = f"{fname} pixels {got[:16]} do not match the locked {want[:16]} - not sent"
        elif step.get("after"):
            dep = lab["tests"].get(step["after"]) or {}
            approved = lab["approved"].get(step.get("after_key") or step["after"] + "_keyframe")
            if dep.get("status") != "done" or not dep.get("result_file"):
                reason = f"needs {step['after']} generated successfully first (it is {dep.get('status') or 'not run'})"
            elif step.get("expect_file"):
                if approved != step["expect_file"]:
                    reason = (f"approved {step['after_key']} is {approved!r}, not the locked final asset "
                              f"{step['expect_file']!r} - the raw edit is never accepted")
                else:
                    try:
                        got = hashlib.sha256(_raw(step["expect_file"])).hexdigest()
                    except Exception as e:                      # free check; nothing is paid if it fails
                        got = f"unreadable ({str(e)[:80]})"
                    if got != step["expect_sha256"]:
                        reason = f"{step['expect_file']} checksum {got[:16]} does not match the locked {step['expect_sha256'][:16]}"
            elif approved != dep.get("result_file"):
                reason = (f"approved {step.get('after_key') or step['after'] + '_keyframe'} is {approved!r}, not the generated "
                          f"{dep.get('result_file')!r} - approve the generated file first")
    if reason:
        _event(lab, f"{tid} not run: {reason}. Nothing spent.")
        write_json(STATE_PATH, st)
        if chat:
            tg.send_message(chat, f"AFC test {tid} not run: {reason}. Nothing spent.")
        return

    pack = _pack()
    prov = "fal" if step["kind"] == "clip" else "google"
    try:
        h = fal_guard.halted() if prov == "fal" else lab["halts"].get(prov)
    except fal_guard.GuardError as e:   # fail closed: unreadable guard = halted
        h = {"since": "now", "reason": str(e)}
    if h:
        how = "fal_resume:<balance in USD>" if prov == "fal" else "afc_lab_resume:google"
        _event(lab, f"{tid} not run: {prov} is halted since {h.get('since')} ({h.get('reason', '')[:120]}). "
                    f"MOE tops up, then {how}. Nothing spent.")
        write_json(STATE_PATH, st)
        return
    if step["kind"] == "clip":
        if not os.environ.get("FAL_KEY", "").strip():
            _event(lab, f"{tid} not run: FAL_KEY missing. Nothing spent.")
            write_json(STATE_PATH, st)
            return
    else:
        if PRO not in _gemini_models(_gemini_key()):
            _event(lab, f"{tid} not run: {PRO} not available. Nothing spent.")
            write_json(STATE_PATH, st)
            return

    if retry:
        lab["tests"].setdefault(tid + "_history", []).append(prev)
    # retries get their own file names so earlier raw outputs are never replaced (owner rule: keep everything)
    base = f"{tid}_r{len(lab['tests'].get(tid + '_history', []))}" if retry else tid
    rec = lab["tests"][tid] = {"step": tid, "kind": step["kind"], "status": "running", "attempt": "retry" if retry else 1,
                               "est_inr": step["est_inr"], "upper_inr": step["upper_inr"], "billed_inr": None,
                               "started": _now(), "authorisation": auth["date"]}
    auth["used_by"].append(tid)
    auth["spent_inr"] = round(auth["spent_inr"] + step["upper_inr"], 2)   # reserve the upper cost before paying
    if not _persist_lock(st, f"afc {tid}"):
        rec.update(status="aborted", failure_reasons=["could not save the running mark - not paid"])
        auth["used_by"].remove(tid)
        auth["spent_inr"] = round(auth["spent_inr"] - step["upper_inr"], 2)
        write_json(STATE_PATH, st)
        return
    work = tempfile.mkdtemp(prefix=f"afc_{tid}_")
    files = []
    try:
        if step["kind"] in ("master", "keyframe", "edit"):
            if step["kind"] == "edit":
                prompt = pack["edits"][tid]
                ref_names = [lab["approved"][b[1:]] if b.startswith("@") else b for b in step["bases"]]
                refs = [_raw(b) for b in ref_names]              # the raw, unmodified earlier outputs
            else:
                prompt = pack["masters"][step["who"]] if step["kind"] == "master" else pack["keyframes"][tid]
                refs = [_raw(lab["approved"][n]) for n in step["needs"]]
                ref_names = [lab["approved"][n] for n in step["needs"]]
            rec.update(model=PRO, prompt=prompt, reference_images=ref_names)
            answer, sent = _gemini_image(prompt, refs, _gemini_key())
            rec.update(settings_sent=sent, provider_answer=_strip_bytes(answer), usage=_usage(answer))
            images = _images_in(answer)
            if not images:
                raise RuntimeError("Google answered without an image")
            for i, im in enumerate(images):            # keep every image, interim ones too; the LAST is the result
                ext = "png" if "png" in im["mime_type"] else "jpg"
                name = f"{base}.{ext}" if i == len(images) - 1 else f"{base}_interim{i + 1}.{ext}"
                files.append(_save(work, name, base64.b64decode(im["data"])))
            rec["result_file"] = os.path.basename(files[-1])
            actual = _actual_image_inr(rec["usage"])
            rec["actual_inr_from_tokens"] = actual
            if actual is None:                  # can't tell what it cost: stop the rest of this authorisation
                auth["frozen"] = "token counts missing from Google's answer - cost unknown until MOE checks billing"
            else:                               # replace the reserved upper estimate with the real cost
                auth["spent_inr"] = round(auth["spent_inr"] - step["upper_inr"] + actual, 2)
        else:
            from .anim_sample import _get
            if step.get("upgrade_of"):                  # same take: only the draft id is sent
                prompt = None
                body = {"draft_id": lab["tests"][step["upgrade_of"]]["provider_answer"]["draft_id"]}
                rec.update(model=VIDEO[step["model"]][0], upgrade_of=step["upgrade_of"], settings_sent={"draft_id": "<from " + step["upgrade_of"] + ">"})
                url, answer = _fal_clip(step["model"], body)
                rec["provider_answer"] = answer
                clip = _get(url, os.path.join(work, f"{base}_raw.mp4"))
                files.append(clip)
                files += _frame_sheets(clip, os.path.join(work, base), step["secs"])
                rec["result_file"] = os.path.basename(clip)
                rec.update(status="done", finished=_now())
                _event(lab, f"{tid} done; files {[os.path.basename(f) for f in files]}")
                return
            prompt = pack["shots"][step["shot"]]
            body = _fal_body(step["model"], prompt, REPO_RAW + lab["approved"][step["needs"][0]], step["secs"],
                             pack.get(f"kling_negative_{step['shot']}") or pack.get("kling_negative"))   # per-shot override (C2)
            if step["shot"] in STAGE2_END:                         # end keyframe (approved, checked in "needs")
                body["end_image_url"] = REPO_RAW + lab["approved"][STAGE2_END[step["shot"]] + "_keyframe"]
            rec.update(model=VIDEO[step["model"]][0], prompt=prompt,
                       settings_sent={k: v for k, v in body.items() if k != "prompt"})
            url, answer = _fal_clip(step["model"], body)
            rec["provider_answer"] = answer
            clip = _get(url, os.path.join(work, f"{base}_raw.mp4"))
            files.append(clip)
            files += _frame_sheets(clip, os.path.join(work, base), step["secs"])
            rec["result_file"] = os.path.basename(clip)
        rec.update(status="done", finished=_now())
        _event(lab, f"{tid} done; files {[os.path.basename(f) for f in files]}")
        exp_ms = ((rec.get("provider_answer") or {}).get("draft_expires_at") or 0)
        if step["model"] == "e" and exp_ms:
            left_min = (exp_ms / 1000 - _dt.datetime.now(_dt.timezone.utc).timestamp()) / 60
            when = _dt.datetime.fromtimestamp(exp_ms / 1000, _dt.timezone.utc).strftime("%H:%M UTC")
            rec["draft_valid_until"] = when
            _event(lab, f"{tid} DRAFT valid until {when} ({left_min:.0f} min left) - review now; upgrade only on MOE's word")
    except Exception as e:
        outcome = _outcome(e, step["kind"])
        if outcome == "blocked":    # the shared guard stopped it before anything was sent: certain zero cost
            rec.update(status="blocked", finished=_now(), failure_reasons=[str(e)[:600]],
                       outcome="blocked by the fal guard before sending - reservation released, attempt kept")
            if tid in auth["used_by"]:
                auth["used_by"].remove(tid)
                auth["spent_inr"] = round(auth["spent_inr"] - step["upper_inr"], 2)
            lab["tests"].setdefault(tid + "_blocked", []).append(dict(rec))
            _event(lab, f"{tid} BLOCKED by the fal guard (nothing sent): {str(e)[:200]}")
        elif outcome == "refused":    # confirmed: said no at submission, nothing generated - reservation held
            rec.update(status="refused", finished=_now(), failure_reasons=[str(e)[:600]],
                       charge_note="refused before generation - expected zero; reservation held until MOE "
                                   f"confirms with afc_lab_billed:{tid}:0")
            _event(lab, f"{tid} REFUSED by {prov} before generation: {str(e)[:200]}")
            money = fal_guard.is_money_refusal(e) if prov == "fal" else bool((_refusal(str(e)) or {}).get("balance"))
            if money and prov == "fal":
                fal_guard.halt_now(str(e)[:300], f"AFC {tid}")      # already done inside _fal; kept as a backstop
                _event(lab, "fal.ai halted for the whole factory until MOE resumes it")
            elif money:
                lab["halts"][prov] = {"since": _now(), "by": tid, "reason": str(e)[:300]}
                _event(lab, f"{prov} halted for AFC until MOE resumes it")
        elif outcome == "uncertain":  # submission error/timeout: fal may have started it - reservation held
            rec.update(status="uncertain", finished=_now(), failure_reasons=[str(e)[:600]],
                       charge_note="submission uncertain - may or may not be billed; check fal's request history, "
                                   f"then afc_lab_billed:{tid}:<rupees>[:checked]")
            _event(lab, f"{tid} UNCERTAIN ({prov}): {str(e)[:200]}")
        else:
            rec.update(status="failed", finished=_now(), failure_reasons=[str(e)[:600]],
                       charge_note="unknown until the provider's billing shows it; counted at the upper estimate")
            _event(lab, f"{tid} FAILED: {str(e)[:300]}")
    finally:
        if step["kind"] == "clip":
            rec["fal_reservation"] = fal_guard.last_reservation()
        rec["files"] = [os.path.basename(f) for f in files]
        rj = os.path.join(work, f"{base}_record.json")
        with open(rj, "w") as f:
            json.dump(rec, f, indent=1, ensure_ascii=False)
        try:
            _push(files + [rj], f"AFC test {tid} (raw, not posted)")
        except Exception as e:
            _event(lab, f"push of {tid} failed: {e}")
        write_json(STATE_PATH, st)
        if chat:
            tg.send_message(chat, f"AFC test {tid}: {rec['status']}. Raw files on the '{BRANCH}' branch for review. "
                                  "Nothing posted, nothing else started.")
        shutil.rmtree(work, ignore_errors=True)
