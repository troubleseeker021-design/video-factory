"""fal.ai guard (owner, Dec 23): ONE shared halt, ONE set of spending limits, ONE reservation book and ONE audit
ledger for every fal.ai request in the factory.

Every fal.ai request goes through anim_sample._fal:  rid = check(endpoint, body)  ->  send  ->  record(rid, ...).
Nothing else in the factory talks to queue.fal.run (verified by a scan in the dry-run checks).

Files (saved by the workflow's "Save progress" step, and pushed early when a run opens a spending envelope):
  data/fal_guard.json              halt, limits, reservations, run envelopes, settled totals, event log
  data/fal_ledger/YYYY-MM.jsonl    every request, one line each, append-only - never trimmed or rewritten

Money rules
* RESERVE FIRST: check() atomically (under an exclusive lock) checks the workflow's monthly limit against
  settled spend + every outstanding reservation + other runs' open envelopes + this request's MAXIMUM cost, and
  writes a reservation BEFORE anything is sent. Endpoints without a known price are blocked, never treated as free.
* SURVIVES CRASHES AND RUNS: the first paid request of each workflow in a GitHub run opens a run "envelope" that
  is committed and pushed to the repository BEFORE the request is sent (and pushed again if the run needs more).
  If the run dies without saving, the next run still sees the open envelope and counts it until MOE releases it
  (fal_settle:run:<run id>:<usd>) after checking fal's billing. If the push fails, nothing is sent.
* RECONCILE: after the request, the reservation becomes "settled" (the cost fal/OpenRouter reported, or the
  listed price for fixed-price endpoints), "released" (confirmed refusal: nothing generated, $0) or "unverified"
  (uncertain or failed, or no cost reported where the price varies) - unverified ones stay counted at their
  maximum until MOE settles them from fal's billing (fal_settle:<reservation id>:<usd>).
* FAIL CLOSED: an unreadable guard file, a failed save or a failed push blocks fal.ai. An existing halt is never
  reset by an error; only fal_resume:<balance> clears it. Nothing is ever topped up or retried.
* AFC's Rs 600 cumulative ceiling is enforced separately by factory/afc_lab.py; this guard enforces AFC's
  monthly fal.ai limit. Both apply.
"""
import atexit
import contextlib
import datetime as _dt
import fcntl
import inspect
import json
import math
import os
import re
import subprocess
import threading
import uuid

from .common import DATA, log

PATH = os.environ.get("FAL_GUARD_PATH") or os.path.join(DATA, "fal_guard.json")
LEDGER_DIR = os.environ.get("FAL_LEDGER_DIR") or os.path.join(DATA, "fal_ledger")
REAL = PATH == os.path.join(DATA, "fal_guard.json") and os.environ.get("GITHUB_ACTIONS") == "true"
RUN = os.environ.get("GITHUB_RUN_ID") or f"local-{os.getpid()}-{uuid.uuid4().hex[:6]}"
WORKFLOWS = ("AFC", "normal Shorts", "stock-clip selection", "experimental", "other")
BALANCE_WORDS = ("exhausted balance", "insufficient", "user is locked", "quota", "top up", "billing", "credit")
DEFAULT_LIMITS = {"AFC": 6.25, "normal Shorts": 30.0, "stock-clip selection": 15.0, "experimental": 5.0,
                  "other": 0.0}                                    # approved by MOE, Dec 23 (USD per month)
# How much one run reserves at once per workflow (pushed before its first paid request); grows if needed.
RUN_ENVELOPE = {"AFC": 0.0, "normal Shorts": 3.0, "stock-clip selection": 0.75, "experimental": 3.0, "other": 0.0}
# Prices, checked Dec 23. ("img", $) fixed per request; ("s", $/s, overrun s) per second of video asked for;
# ("max", $) varies with usage - $ is a cautious MAXIMUM per request, settled from the reported cost.
PRICE = {"fal-ai/nano-banana": ("img", 0.0398), "fal-ai/nano-banana/edit": ("img", 0.0398),
         "fal-ai/nano-banana-pro": ("img", 0.15),
         "minimax/h3-max-turbo/image-to-video": ("s", 0.04, 0.7), "minimax/h3-max/image-to-video": ("s", 0.08, 0.7),
         "minimax/h3-max-turbo/text-to-video": ("s", 0.04, 0.7),
         "fal-ai/kling-video/v3/pro/image-to-video": ("s", 0.168, 0.0),
         "bytedance/seedance-2.0/fast/image-to-video": ("s", 0.2419, 0.0),   # 720p, audio same price (Dec 24)
         "kling/v4.5-preview/image-to-video": ("s", 0.066, 0.1),   # 480p draft; +0.1 s margin for output overrun (Dec 24)
         "bytedance/seedance-2.6/image-to-video": ("s", 0.5054, 0.1),   # 720p 9:16; +0.1 s for actual-output billing (C5d lesson)
         "kling/v4.5-preview/draft-to-video": ("max", 1.25),   # 1080p upgrade, $0.246/s, no duration in the body: cap covers <=5 s drafts (5.1 s x 0.246 = $1.25); the lab caps each step exactly
         "fal-ai/bytedance/seedance/v1/pro/fast/text-to-video": ("max", 0.30),
         "openrouter/router/vision": ("max", 0.05), "openrouter/router": ("max", 0.05)}


class GuardError(RuntimeError):
    """The guard cannot prove it is safe to spend - fail closed, nothing is sent."""


_BROKEN = []
_LOCAL = threading.local()


def _now():
    return _dt.datetime.utcnow().isoformat(timespec="seconds") + "Z"


@contextlib.contextmanager
def _locked():
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    with open(PATH + ".lock", "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lk, fcntl.LOCK_UN)


def _read():
    if not os.path.exists(PATH):
        d = {}
    else:
        try:
            with open(PATH) as f:
                d = json.load(f)
            if not isinstance(d, dict):
                raise ValueError("not a JSON object")
        except Exception as e:
            raise GuardError(f"fal guard file unreadable ({str(e)[:120]}) - no fal.ai request sent; "
                             f"data/fal_guard.json must be repaired (it is never reset automatically)")
    for k, v in (("halt", None), ("halt_log", []), ("limits_usd", dict(DEFAULT_LIMITS)), ("settled", {}),
                 ("reservations", {}), ("envelopes", {})):
        d.setdefault(k, v)
    return d


def _write(d):
    tmp = PATH + ".tmp"
    try:
        with open(tmp, "w") as f:
            json.dump(d, f, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, PATH)
    except Exception as e:
        _BROKEN.append(str(e)[:120])
        raise GuardError(f"fal guard could not save ({str(e)[:120]}) - fal.ai blocked for the rest of this run")


def _append_ledger(entry):
    try:
        os.makedirs(LEDGER_DIR, exist_ok=True)
        with open(os.path.join(LEDGER_DIR, entry["t"][:7] + ".jsonl"), "a") as f:
            f.write(json.dumps(entry) + "\n")
            f.flush()
            os.fsync(f.fileno())
    except Exception as e:
        _BROKEN.append(str(e)[:120])
        raise GuardError(f"fal ledger could not save ({str(e)[:120]}) - fal.ai blocked for the rest of this run")


def _durable_push(msg):
    """Commit and push data/fal_guard.json now (real GitHub runs only). Returns True when it is on the remote."""
    if not REAL:
        return True
    root = os.path.dirname(DATA)
    g = ["git", "-C", root]
    for k, v in (("user.name", "video-factory-bot"), ("user.email", "factory-bot@users.noreply.github.com")):
        subprocess.run(g + ["config", k, v], check=False)
    subprocess.run(g + ["add", os.path.relpath(PATH, root)], check=False)
    if subprocess.run(g + ["commit", "-q", "-m", f"fal guard: {msg}"], capture_output=True).returncode != 0:
        return False
    for _ in range(3):
        if subprocess.run(g + ["push", "-q"], capture_output=True, timeout=120).returncode == 0:
            return True
        subprocess.run(g + ["pull", "-q", "--rebase"], capture_output=True, timeout=120)
    return False


def _load():
    with _locked():
        return _read()


def workflow(endpoint=""):
    """Which part of the factory is spending, from the endpoint and the calling module."""
    if endpoint == "openrouter/router/vision":
        return "stock-clip selection"
    frames = [(os.path.basename(f.filename), f.function) for f in inspect.stack()[1:18]]
    frames = [fr for fr in frames if fr[0] != "fal_guard.py" and fr[1] not in ("_fal", "_fal_request")]
    mods = [fr[0] for fr in frames]
    if "afc_lab.py" in mods:
        return "AFC"
    if any(m in mods for m in ("model_lab.py", "comedy.py", "eel_real.py")) or mods[:1] == ["anim_sample.py"]:
        return "experimental"
    if any(m in mods for m in ("real_shorts.py", "media.py", "writer.py", "documentary.py", "cloud.py", "main.py")):
        return "normal Shorts"
    return "other"


def classify(err):
    """refused (confirmed, nothing generated) | uncertain | failed | blocked (the guard stopped it, nothing sent)."""
    msg = str(err)
    if isinstance(err, GuardError) or "fal.ai is halted" in msg or "over its monthly limit" in msg \
            or "no known price" in msg:
        return "blocked"
    m = re.search(r"fal\.ai refused [^:]+: (\d{3})", msg)
    if m:
        return "refused" if 400 <= int(m.group(1)) < 500 else "uncertain"
    if re.search(r"fal\.ai submission (error|timeout)", msg) or "took too long" in msg:
        return "uncertain"
    return "failed"


def is_money_refusal(err):
    low = str(err).lower()
    return classify(err) == "refused" and any(w in low for w in BALANCE_WORDS)


def max_cost(endpoint, body):
    """The most this request can cost in USD, or None when the price is unknown (then it is blocked)."""
    p = PRICE.get(endpoint)
    if not p:
        return None
    if p[0] == "s":
        try:
            secs = float((body or {}).get("duration") or 5)
        except Exception:
            return None
        return round(p[1] * (secs + p[2]), 4)
    return float(p[1])


def list_cost(endpoint, body):
    """The listed price of a finished fixed-price request (None when the price varies with usage)."""
    p = PRICE.get(endpoint)
    if not p or p[0] == "max":
        return None
    return max_cost(endpoint, body)


def _committed(d, flow, month):
    """Settled spend + every outstanding reservation + other runs' open envelopes, for one workflow and month."""
    tot = d["settled"].get(month, {}).get(flow, 0.0)
    for r in d["reservations"].values():
        if r["workflow"] == flow and r["status"] in ("open", "unverified") and r["t"][:7] == month:
            tot += r["max_usd"]
    for e in d["envelopes"].values():
        if e["workflow"] == flow and e["status"] == "open" and e["run"] != RUN and e["t"][:7] == month:
            tot += e["usd"]
    return round(tot, 4)


def room(flow="AFC"):
    """USD still free this month for a workflow (limit - settled - open reservations - other runs' envelopes)."""
    d = _load()
    return round(d["limits_usd"].get(flow, 0.0) - _committed(d, flow, _now()[:7]), 4)


def halted():
    if _BROKEN:
        return {"since": "this run", "reason": "fal guard could not save: " + _BROKEN[0]}
    return _load()["halt"]


def last_reservation():
    return getattr(_LOCAL, "rid", None)


def check(endpoint, body=None):
    """Called before every fal.ai submission. Atomically checks and RESERVES the request's maximum cost, or raises
    (nothing sent). Returns the reservation id."""
    if _BROKEN:
        raise GuardError("fal guard could not save earlier in this run - fal.ai blocked: " + _BROKEN[0])
    flow, month = workflow(endpoint), _now()[:7]
    need = max_cost(endpoint, body)
    if need is None:
        raise RuntimeError(f"fal.ai: {endpoint} has no known price in factory/fal_guard.py - blocked, nothing sent "
                           f"(add its price there first, with MOE's OK)")
    with _locked():
        d = _read()
        if d["halt"]:
            raise RuntimeError(f"fal.ai is halted since {d['halt'].get('since')} ({d['halt'].get('reason', '')[:120]})"
                               f" - nothing sent to {endpoint}. MOE tops up, then runs fal_resume:<balance in USD>.")
        limit = d["limits_usd"].get(flow, 0.0)
        committed = _committed(d, flow, month)
        if committed + need > limit + 1e-9:
            raise RuntimeError(f"fal.ai: {flow} is over its monthly limit (${committed:.2f} spent or reserved + "
                               f"${need:.2f} for this request > ${limit:.2f}) - nothing sent to {endpoint}. "
                               f"MOE can change it with fal_limit:{flow}:<usd>.")
        rid = f"{RUN}-{uuid.uuid4().hex[:10]}"
        d["reservations"][rid] = {"id": rid, "t": _now(), "run": RUN, "endpoint": endpoint, "workflow": flow,
                                  "max_usd": need, "status": "open"}
        # this run's envelope for the workflow must cover everything it has in flight or unverified
        eid = f"{RUN}:{flow}"
        mine = sum(r["max_usd"] for r in d["reservations"].values()
                   if r["run"] == RUN and r["workflow"] == flow and r["status"] in ("open", "unverified"))
        env = d["envelopes"].get(eid)
        push = False
        if not env or env["status"] != "open" or env["usd"] + 1e-9 < mine:
            room = max(limit - committed - need, 0.0)
            size = round(max(mine, min(RUN_ENVELOPE.get(flow, 0.0), mine + room)), 4)
            d["envelopes"][eid] = {"id": eid, "run": RUN, "workflow": flow, "usd": size, "status": "open",
                                   "t": env["t"] if env else _now(), "updated": _now()}
            push = True
        _write(d)
        if push and not _durable_push(f"{flow} reserves ${d['envelopes'][eid]['usd']:.2f} for run {RUN}"):
            d["reservations"][rid]["status"] = "released"
            d["reservations"][rid]["note"] = "not sent: the envelope could not be pushed"
            _write(d)
            raise GuardError("fal guard could not push this run's reservation to the repository - nothing sent")
    _LOCAL.rid = rid
    return rid


def record(rid, endpoint, body, outcome, out=None, err=None):
    """Called after every fal.ai request: reconcile the reservation and append the ledger. A confirmed money refusal
    halts fal.ai for the whole factory. Raises GuardError if it cannot save (and blocks the rest of the run)."""
    reported = None
    usage = (out or {}).get("usage") if isinstance(out, dict) else None
    if isinstance(usage, dict) and usage.get("cost") is not None:
        try:
            c = float(usage["cost"])
            reported = c if math.isfinite(c) and c >= 0 else None
        except Exception:
            reported = None
    with _locked():
        d = _read()
        r = d["reservations"].get(rid) if rid else None
        flow = r["workflow"] if r else workflow(endpoint)
        if outcome == "blocked":
            status, cost, basis = "released", 0.0, "blocked before sending"
        elif outcome == "refused":
            status, cost, basis = "released", 0.0, "confirmed refusal: nothing generated"
        elif outcome == "ok" and reported is not None:
            status, cost, basis = "settled", reported, "reported by fal/OpenRouter"
        elif outcome == "ok" and list_cost(endpoint, body) is not None:
            status, cost, basis = "settled", list_cost(endpoint, body), "listed price"
        else:
            status, cost, basis = "unverified", None, f"{outcome}: check fal's billing, then fal_settle:{rid}:<usd>"
        entry = {"t": _now(), "rid": rid, "run": RUN, "endpoint": endpoint, "workflow": flow, "outcome": outcome,
                 "status": status, "cost_usd": cost, "basis": basis, "max_usd": r["max_usd"] if r else None}
        if err is not None:
            entry["error"] = str(err)[:400]
        _append_ledger(entry)
        if r:
            r.update(status=status, cost_usd=cost, basis=basis, done=_now())
            if status == "settled":
                m = d["settled"].setdefault(r["t"][:7], {})
                m[flow] = round(m.get(flow, 0.0) + cost, 4)
        if err is not None and is_money_refusal(err) and not d["halt"]:
            d["halt"] = {"since": _now(), "by": f"{flow}: {endpoint}", "reason": str(err)[:300]}
            d["halt_log"].append({"event": "halted", **d["halt"]})
            log(f"fal guard: fal.ai HALTED for the whole factory ({str(err)[:120]})")
        _write(d)
    return entry


def settle(rid, usd, note="MOE checked fal's billing"):
    """fal_settle:<reservation id>:<usd> or fal_settle:run:<run id>:<usd> - MOE reconciles from fal's billing.
    Idempotent: settling the same thing twice changes nothing."""
    try:
        v = float(usd)
        assert math.isfinite(v) and v >= 0
    except Exception:
        return False, f"not settled: '{usd}' is not an amount"
    with _locked():
        d = _read()
        if rid.startswith("run:"):
            run = rid[4:]
            envs = [e for e in d["envelopes"].values() if e["run"] == run and e["status"] == "open"]
            if not envs:
                return False, f"run {run} has no open envelope - nothing to settle (already done?)"
            for e in envs:
                e.update(status="settled", settled_usd=v, note=note, done=_now())
            if v:
                m = d["settled"].setdefault(envs[0]["t"][:7], {})
                m[envs[0]["workflow"]] = round(m.get(envs[0]["workflow"], 0.0) + v, 4)
            for r in d["reservations"].values():          # anything of that run still pending is now covered
                if r["run"] == run and r["status"] in ("open", "unverified"):
                    r.update(status="settled", cost_usd=0.0, basis=f"covered by run {run} settlement", done=_now())
            d["halt_log"].append({"event": "settled run", "t": _now(), "run": run, "usd": v, "note": note})
            _write(d)
            return True, f"run {run} settled at ${v:.2f}; its envelope is released"
        r = d["reservations"].get(rid)
        if not r:
            return False, f"no reservation {rid}"
        if r["status"] not in ("unverified", "open"):
            return False, f"{rid} is already {r['status']} - nothing changed"
        r.update(status="settled", cost_usd=v, basis=note, done=_now())
        m = d["settled"].setdefault(r["t"][:7], {})
        m[r["workflow"]] = round(m.get(r["workflow"], 0.0) + v, 4)
        d["halt_log"].append({"event": "settled", "t": _now(), "rid": rid, "usd": v, "note": note})
        _write(d)
    return True, f"{rid} settled at ${v:.2f}"


def close_run():
    """At the end of a run (atexit): this run's envelopes close; anything still in flight becomes unverified."""
    try:
        with _locked():
            d = _read()
            changed = False
            for e in d["envelopes"].values():
                if e["run"] == RUN and e["status"] == "open":
                    e.update(status="closed", done=_now())
                    changed = True
            for r in d["reservations"].values():
                if r["run"] == RUN and r["status"] == "open":
                    r.update(status="unverified", basis="run ended while in flight - check fal's billing")
                    changed = True
            if changed:
                _write(d)
    except Exception as e:      # the envelope stays open in the pushed copy: still counted - safe
        log(f"fal guard: could not close this run's envelopes ({str(e)[:100]}) - they stay counted")


atexit.register(close_run)


def resume(balance, needed_usd=0.0, note=""):
    """fal_resume:<balance>. MOE's confirmed balance must be finite, positive and cover the next authorised
    generation. Returns (ok, message)."""
    try:
        bal = float(str(balance).strip().lstrip("$"))
    except Exception:
        return False, f"not resumed: '{balance}' is not a number"
    if not math.isfinite(bal) or bal <= 0:
        return False, f"not resumed: the balance must be a positive amount (got {balance})"
    if bal < needed_usd:
        return False, f"not resumed: ${bal:.2f} does not cover the next authorised generation (${needed_usd:.2f})"
    with _locked():
        d = _read()
        if not d["halt"]:
            return False, "fal.ai was not halted - nothing to resume"
        d["halt_log"].append({"event": "resumed", "t": _now(), "balance_usd": bal, "needed_usd": needed_usd,
                              "note": note, "was": d["halt"]})
        d["halt"] = None
        _write(d)
    return True, f"fal.ai resumed; MOE confirmed a balance of ${bal:.2f} (next authorised generation ${needed_usd:.2f})"


def set_limit(flow, usd):
    """fal_limit:<workflow>:<usd> - MOE sets one workflow's monthly limit."""
    if flow not in WORKFLOWS:
        return False, f"unknown workflow '{flow}' (one of {', '.join(WORKFLOWS)})"
    try:
        v = float(usd)
        assert math.isfinite(v) and v >= 0
    except Exception:
        return False, f"limit '{usd}' is not a valid amount"
    with _locked():
        d = _read()
        old = d["limits_usd"].get(flow)
        d["limits_usd"][flow] = v
        d["halt_log"].append({"event": "limit", "t": _now(), "workflow": flow, "from": old, "to": v})
        _write(d)
    return True, f"{flow} monthly fal.ai limit: ${old} -> ${v:.2f}"


def halt_now(reason, by):
    """Halt fal.ai by hand, or from a refusal recorded before this guard existed. Never clears a halt."""
    with _locked():
        d = _read()
        if not d["halt"]:
            d["halt"] = {"since": _now(), "by": by, "reason": reason[:300]}
            d["halt_log"].append({"event": "halted", **d["halt"]})
            _write(d)


def report(month=None):
    d = _load()
    month = month or _now()[:7]
    return {"month": month, "limits_usd": d["limits_usd"], "halt": d["halt"],
            "committed_usd": {f: _committed(d, f, month) for f in WORKFLOWS},
            "settled_usd": d["settled"].get(month, {}),
            "unverified": [r for r in d["reservations"].values() if r["status"] == "unverified"][-30:],
            "open_envelopes": [e for e in d["envelopes"].values() if e["status"] == "open"]}
