"""Agent 7 - The Sound Designer.
Creates original sound effects (whoosh, pop, ding, impact, click, bell, ticks)
and places them on a timeline that matches the edit. 100% generated, no copyright."""
import wave

import numpy as np

SR = 44100
_rng = np.random.default_rng(7)


def _env(n, attack, decay_rate):
    t = np.arange(n) / SR
    a = np.clip(t / max(attack, 1e-4), 0, 1)
    return a * np.exp(-np.maximum(t - attack, 0) * decay_rate)


def _band(noise, lo, hi):
    spec = np.fft.rfft(noise)
    f = np.fft.rfftfreq(len(noise), 1 / SR)
    spec[(f < lo) | (f > hi)] = 0
    return np.fft.irfft(spec, len(noise))


def whoosh(length=0.42, up=True):
    n = int(length * SR)
    noise = _rng.standard_normal(n)
    out = np.zeros(n)
    parts = 12
    for i in range(parts):
        a, b = i * n // parts, (i + 1) * n // parts
        k = i / (parts - 1)
        c = 400 + (3800 if up else 2200) * (k if up else 1 - k)
        seg = _band(noise[a:b], c * 0.5, c * 1.6)
        out[a:b] = seg
    t = np.linspace(0, 1, n)
    shape = np.sin(np.pi * t ** 0.7) ** 2
    out = out * shape
    return out / (np.abs(out).max() + 1e-9) * 0.55


def pop():
    n = int(0.12 * SR)
    t = np.arange(n) / SR
    f = 900 * np.exp(-t * 30) + 220
    ph = 2 * np.pi * np.cumsum(f) / SR
    s = np.sin(ph) * np.exp(-t * 38)
    s[:200] += _rng.standard_normal(200) * np.linspace(0.4, 0, 200)
    return s * 0.6


def ding():
    n = int(1.1 * SR)
    t = np.arange(n) / SR
    s = sum(np.sin(2 * np.pi * 1318.5 * m * t) * a * np.exp(-t * d)
            for m, a, d in ((1, 1, 4), (2.01, 0.45, 6), (3.02, 0.25, 9), (4.2, 0.12, 12)))
    return s * _env(n, 0.002, 0) * 0.35


def impact():
    n = int(0.9 * SR)
    t = np.arange(n) / SR
    f = 30 + 90 * np.exp(-t * 12)
    boom = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 4.5)
    hit = _band(_rng.standard_normal(n), 80, 2500) * np.exp(-t * 18) * 0.5
    s = boom + hit
    return s / np.abs(s).max() * 0.8


def click():
    n = int(0.03 * SR)
    s = _band(_rng.standard_normal(n), 1500, 9000) * np.exp(-np.arange(n) / SR * 220)
    return s / np.abs(s).max() * 0.45


def bell():
    a = ding()
    n = int(0.16 * SR)
    t = np.arange(len(a)) / SR
    b = sum(np.sin(2 * np.pi * 1760 * m * t) * amp * np.exp(-t * d)
            for m, amp, d in ((1, 1, 4), (2.0, 0.4, 7), (3.0, 0.2, 10))) * 0.3
    out = np.zeros(len(a) + n)
    out[:len(a)] += a
    out[n:] += b
    return out


def tick():
    n = int(0.025 * SR)
    t = np.arange(n) / SR
    return np.sin(2 * np.pi * 2200 * t) * np.exp(-t * 300) * 0.22


def riser(length=1.0):
    n = int(length * SR)
    t = np.arange(n) / SR
    f = 200 + 900 * (t / length) ** 2
    tone = np.sin(2 * np.pi * np.cumsum(f) / SR)
    nz = _band(_rng.standard_normal(n), 2000, 8000)
    nz /= np.abs(nz).max()
    s = (tone * 0.4 + nz * 0.4) * (t / length) ** 2
    return s * 0.5


def brand():
    """Channel signature (owner's pick Dec 1, option B "Deep Boom"): a short rising whoosh into a deep
    cinematic hit with a soft tail. Plays at the very start of every Hidden Facts HQ Short."""
    pre = 0.18
    n_pre, n_hit = int(pre * SR), int(1.3 * SR)
    t = np.arange(n_hit) / SR
    w = _band(_rng.standard_normal(n_pre), 300, 6000)
    w = w / (np.abs(w).max() + 1e-9) * np.linspace(0, 1, n_pre) ** 2 * 0.5
    f = 40 + 70 * np.exp(-t * 18)
    boom = np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n_hit, 0.003, 2.6)
    hit = _band(_rng.standard_normal(n_hit), 80, 3000)
    hit = hit / (np.abs(hit).max() + 1e-9) * _env(n_hit, 0.001, 20) * 0.5
    s = np.concatenate([w, boom * 1.1 + hit])
    y = s.copy()
    for dly, g in [(0.031, .5), (0.047, .4), (0.071, .32), (0.113, .25), (0.167, .18), (0.241, .12)]:
        d = int(dly * SR)
        y[d:] += s[:-d] * g * 0.6
    return y / (np.abs(y).max() + 1e-9) * 0.9


def brand_hi():
    """Kya Sach Hai? signature (owner's pick Dec 1, "Mystery Pulse"): two low 'dun-dun' notes and a sparkle -
    a curious, mysterious opening that fits the channel's question."""
    out = np.zeros(int(1.5 * SR))
    for i, f in enumerate([110.0, 116.54]):
        n = int(0.7 * SR)
        t = np.arange(n) / SR
        s = np.sign(np.sin(2 * np.pi * f * t)) * 0.5 + np.sin(2 * np.pi * f * 2 * t) * 0.3
        s = np.convolve(s, np.ones(18) / 18, mode="same") * _env(n, 0.01, 4.0)
        i0 = int((0.02 + i * 0.38) * SR)
        out[i0:i0 + n] += s * 0.7
    n = int(1.0 * SR)
    t = np.arange(n) / SR
    bell = sum(a * np.sin(2 * np.pi * 1318.5 * m * t) for m, a in [(1, 1), (2.76, .35), (5.4, .15)]) * _env(n, 0.004, 2.0)
    i0 = int(0.42 * SR)
    out[i0:i0 + n] += bell[:len(out) - i0] * 0.12
    y = out.copy()
    for dly, g in [(0.031, .5), (0.047, .4), (0.071, .32), (0.113, .25), (0.167, .18), (0.241, .12)]:
        d = int(dly * SR)
        y[d:] += out[:-d] * g * 0.9
    return y / (np.abs(y).max() + 1e-9) * 0.9


def _verb(s, wet):
    y = s.copy()
    for dly, g in [(0.029, .5), (0.043, .42), (0.067, .34), (0.101, .27), (0.149, .2), (0.223, .14), (0.311, .09)]:
        d = int(dly * SR)
        y[d:] += s[:-d] * g * wet
    return y


def _chime(f, dur=1.2, d=3):
    n = int(dur * SR)
    t = np.arange(n) / SR
    return sum(a * np.sin(2 * np.pi * f * m * t) * np.exp(-t * d * k)
               for m, a, k in [(1, 1, 1), (2.76, .35, 1.6), (5.4, .15, 2.5)]) * _env(n, 0.003, 0)


def _string(f, dur=0.8, damp=0.998, seed=0):
    """Plucked string (Karplus-Strong)."""
    n, N = int(dur * SR), int(SR / f)
    buf = np.random.default_rng(seed).uniform(-1, 1, N)
    out = np.zeros(n)
    for i in range(n):
        j = i % N
        out[i] = buf[j]
        buf[j] = damp * 0.5 * (buf[j] + buf[(j + 1) % N])
    return out


def _bayan(f=60, dur=0.9):
    """Low tabla drum with its upward 'woomp' glide."""
    n = int(dur * SR)
    t = np.arange(n) / SR
    ff = f * (1 + 0.6 * (1 - np.exp(-t * 8)))
    return np.sin(2 * np.pi * np.cumsum(ff) / SR) * _env(n, 0.004, 5)


def _put(out, s, t, g):
    i = int(t * SR)
    m = min(len(s), len(out) - i)
    out[i:i + m] += s[:m] * g


def sitar_mystery():
    """Kya Sach Hai? opening (owner's pick Dec 10, "Sitar Mystery"): a sitar-style phrase over a low drum."""
    out = np.zeros(int(1.6 * SR))
    for i, f in enumerate([293.66, 349.23, 440.0]):
        s = _string(f, 0.8, 0.998, seed=i)
        s = s + 0.3 * np.sign(s) * np.abs(s) ** 0.5 * 0.4  # a little buzz, like a sitar's bridge
        _put(out, s, i * 0.13, 0.5)
    _put(out, _bayan(60, 0.9), 0.0, 0.6)
    y = _verb(out, 0.55)
    return y / (np.abs(y).max() + 1e-9) * 0.9


def soft_shimmer():
    """Closing sound for both channels (owner's pick Dec 10, "Soft Shimmer"): a gentle chime and a soft whoosh out."""
    out = np.zeros(int(1.5 * SR))
    _put(out, _chime(1567.98, 1.2, 2.2), 0, 0.6)
    _put(out, _chime(2349.3, 1.0, 3), 0.09, 0.35)
    n = int(0.6 * SR)
    w = _band(np.random.default_rng(3).standard_normal(n), 500, 5000)
    w = w / (np.abs(w).max() + 1e-9) * np.sin(np.pi * np.linspace(0, 1, n)) ** 2 * 0.25
    _put(out, w, 0.15, 1)
    y = _verb(out, 0.6)
    return y / (np.abs(y).max() + 1e-9) * 0.75


BANK = {"sitar_mystery": sitar_mystery, "soft_shimmer": soft_shimmer, "brand": brand, "brand_hi": brand_hi, "whoosh": whoosh, "whoosh_down": lambda: whoosh(0.5, up=False), "pop": pop, "ding": ding,
        "impact": impact, "click": click, "bell": bell, "tick": tick, "riser": riser}


def build_track(events, duration, path):
    """events: list of (time_seconds, name, gain)."""
    n = int((duration + 1.5) * SR)
    track = np.zeros(n)
    cache = {}
    for t, name, gain in events:
        if name not in cache:
            cache[name] = BANK[name]()
        s = cache[name] * gain
        i = int(max(0, t) * SR)
        if i >= n:
            continue
        m = min(len(s), n - i)
        track[i:i + m] += s[:m]
    peak = np.abs(track).max()
    if peak > 0.95:
        track *= 0.95 / peak
    st = np.repeat(track[:, None], 2, axis=1)
    pcm = (st * 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return path
