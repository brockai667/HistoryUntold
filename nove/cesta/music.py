"""Quiet own music, all computed, no samples. A piece lasts 14 seconds and is written on a circle: a note that rings past the end goes on
at the start, so the loop has no seam. An episode names the mood, the beats per lap, the chords and the scale. The tune grows from one short
idea that is repeated and bent to fit every chord, so it sounds like a tune and not like dice."""
import math, re, numpy as np
SR = 48000; N = 14 * SR; TAU = 2 * math.pi
PC = dict(C=0, D=2, E=4, F=5, G=7, A=9, B=11)
KIND = {"": (0, 4, 7), "m": (0, 3, 7), "6": (0, 4, 7, 9), "m6": (0, 3, 7, 9), "7": (0, 4, 7, 10), "maj7": (0, 4, 7, 11), "m7": (0, 3, 7, 10), "add9": (0, 4, 7, 14), "madd9": (0, 3, 7, 14), "9": (0, 4, 7, 10, 14),
        "maj9": (0, 4, 7, 11, 14), "m9": (0, 3, 7, 10, 14), "69": (0, 4, 7, 9, 14), "m11": (0, 3, 7, 10, 17), "sus2": (0, 2, 7), "sus4": (0, 5, 7), "7sus": (0, 5, 7, 10), "9sus": (0, 5, 7, 10, 14)}
MODE = dict(major=(0, 2, 4, 5, 7, 9, 11), minor=(0, 2, 3, 5, 7, 8, 10), dorian=(0, 2, 3, 5, 7, 9, 10), lydian=(0, 2, 4, 6, 7, 9, 11), mixo=(0, 2, 4, 5, 7, 9, 10), penta=(0, 2, 4, 7, 9))
CELL = {2: ((0,), (0, 1), (.5, 1), (1,)), 3: ((0, 2), (0, 1.5), (1, 2), (0, 1, 2), (.5, 2), (0, 2, 2.5)), 4: ((0, 2.5), (0, 1.5, 3), (1, 2, 3), (0, 3), (.5, 1.5, 2), (0, 1, 2.5), (1.5, 3), (0, 2, 3, 3.5)),
        5: ((0, 2, 3.5), (1, 2.5, 4), (0, 1.5, 3), (.5, 3)), 6: ((0, 1.5, 3, 5), (1, 3, 4.5), (0, 2, 3, 4), (.5, 2, 5)), 8: ((0, 1.5, 3, 5, 6.5), (1, 2, 4, 6), (0, 3, 4.5, 6), (.5, 2.5, 4, 7))}
def hz(m): return 440. * 2 ** ((m - 69) / 12)
def pc(n): return (PC[n[0]] + n[1:].count("#") - n[1:].count("b")) % 12
def chord(c): m = re.match(r"([A-G][#b]?)([^/]*)(?:/([A-G][#b]?))?$", c); return pc(m[1]), KIND[m[2]], pc(m[3]) if m[3] else pc(m[1])
def band(x, lo, hi, sl=2.):
    X = np.fft.rfft(x, axis=0); f = np.fft.rfftfreq(len(x), 1 / SR); f = np.maximum(f[:, None] if x.ndim > 1 else f, 1.); return np.fft.irfft(X / np.sqrt(1 + (lo / f) ** (2 * sl)) / np.sqrt(1 + (f / hi) ** (2 * sl)), len(x), axis=0)
def db(x): return 10 ** (x / 20)
def loud(x):
    """level of the louder part, heard through a phone (low notes count little)"""
    y = band(x, 160, 7000, 1.); y = y if y.ndim > 1 else y[:, None]; n = SR // 10; p = (y[:len(y) // n * n] ** 2).mean(1).reshape(-1, n).mean(1); return float(np.sqrt(np.mean(np.sort(p)[len(p) // 2:]))) + 1e-12
def put(buf, t, y, pan=.5):
    i = (int(round(t * SR)) + np.arange(len(y))) % N; np.add.at(buf[:, 0], i, y * math.cos(pan * math.pi / 2) * 1.41); np.add.at(buf[:, 1], i, y * math.sin(pan * math.pi / 2) * 1.41)
def _t(d): return np.arange(int(d * SR)) / SR
def _fade(y, a, r):
    i, j = max(2, int(a * SR)), max(2, int(r * SR)); i, j = min(i, len(y) // 2), min(j, len(y) // 2); y[:i] *= .5 - .5 * np.cos(np.pi * np.arange(i) / i); y[-j:] *= .5 + .5 * np.cos(np.pi * np.arange(j) / j); return y
# ---- instruments: midi note, seconds held, force 0..1, random generator -> mono signal
def felt(m, d, v, r):
    """piano with felt on the hammers"""
    f = hz(m); T = 2.3 * (262 / f) ** .5; q = _t(min(d + 1.4, 2.6 * T + .5, 7.)); y = np.zeros(len(q))
    for k in range(1, 12):
        fk = f * k * math.sqrt(1 + 3.5e-4 * k * k * (f / 262) ** .6)
        if fk > 5200: break
        ph = r.uniform(0, 6.28); y += math.exp(-(k - 1) * (.95 - .45 * v)) * (.4 if k == 7 else 1.) * np.exp(-q * (1 + .55 * (k - 1)) / T) * (np.sin(TAU * fk * q + ph) + .55 * np.sin(TAU * fk * 1.00026 * q + ph + .4))
    n = int(.03 * SR); h = np.convolve(r.normal(size=n + 48), np.hanning(49), "valid")[:n]; y[:n] += h / np.abs(h).max() * .10 * v * np.exp(-np.arange(n) / (.006 * SR)); return _fade(y * np.exp(-np.maximum(q - d, 0) / .30) * (.3 + .7 * v), .004 + .004 * (1 - v), .06)
def rhodes(m, d, v, r):
    f = hz(m); T = 2.0 * (262 / f) ** .35; q = _t(min(d + .9, 6.)); e = np.exp(-q / T); i = (.18 + 1.15 * v) * np.exp(-q / (.55 * T)); y = np.sin(TAU * f * q + i * np.sin(TAU * f * q + .3)) * e
    if f < 600: y += .07 * v * np.exp(-q / .09) * np.sin(TAU * f * 7.96 * q)
    return _fade(np.tanh(y * (1 + .6 * v)) * np.exp(-np.maximum(q - d, 0) / .16) * (.35 + .65 * v), .005, .05)
def vibes(m, d, v, r):
    f = hz(m); T = 2.4 * (440 / f) ** .4; q = _t(min(d + 1.2, 6.)); y = np.exp(-q / T) * np.sin(TAU * f * q) + .20 * v * np.exp(-q / (.16 * T)) * np.sin(TAU * f * 3.98 * q) + .05 * v * np.exp(-q / .05) * np.sin(TAU * min(f * 10.1, 9000) * q); return _fade(y * np.exp(-np.maximum(q - d, 0) / .5) * (.35 + .65 * v), .004, .08)
def box(m, d, v, r):
    f = hz(m); T = 1.2 * (880 / f) ** .5; q = _t(min(4.5 * T, 5.)); y = np.exp(-q / T) * np.sin(TAU * f * q) + .30 * np.exp(-q / (.5 * T)) * np.sin(TAU * f * 2.004 * q) + .13 * v * np.exp(-q / (.14 * T)) * np.sin(TAU * min(f * 5.41, 9500) * q); return _fade(y * (.4 + .6 * v), .003, .1)
def kalimba(m, d, v, r):
    f = hz(m); T = .75 * (440 / f) ** .5; q = _t(min(5 * T, 4.)); y = np.exp(-q / T) * np.sin(TAU * f * q) + .10 * np.exp(-q / (.35 * T)) * np.sin(TAU * f * 2 * q) + .22 * v * np.exp(-q / .035) * np.sin(TAU * min(f * 5.9, 7000) * q); return _fade(y * (.4 + .6 * v), .003, .08)
def _string(f, d, v, r, p, bright, T0, hum):
    q = _t(min(d + .8, 3.2 * T0 + .4, 5.5)); y = np.zeros(len(q))
    for k in range(1, 18):
        fk = f * k * math.sqrt(1 + 9e-5 * k * k)
        if fk > 6000: break
        y += abs(math.sin(math.pi * k * p)) / k * math.exp(-(k - 1) * (bright - .10 * v)) * np.exp(-q / (T0 / (1 + hum * (k - 1) ** 1.15))) * np.sin(TAU * fk * q + r.uniform(0, 6.28))
    return y * np.exp(-np.maximum(q - d, 0) / .22) * (.35 + .65 * v), q
def nylon(m, d, v, r): f = hz(m); y, q = _string(f, d, v, r, .19, .26, 1.9 * (196 / f) ** .5, .30); y += .10 * v * np.exp(-q / .045) * np.sin(TAU * 98 * q); return _fade(y, .004, .06)
def harp(m, d, v, r): f = hz(m); y, q = _string(f, d + 1.5, v, r, .36, .36, 2.6 * (262 / f) ** .5, .26); return _fade(y, .006, .1)
def upright(m, d, v, r): f = hz(m); y, q = _string(f, d, v, r, .23, .40, 1.0 * (65 / f) ** .3, .35); return _fade(y, .009, .08)
def cello(m, d, v, r):
    f = hz(m); q = _t(d + .55); w = 1 + .0045 * np.sin(TAU * 5.3 * q + r.uniform(0, 6)) * np.clip((q - .35) / .7, 0, 1) + .002 * np.sin(TAU * .7 * q + r.uniform(0, 6)); ph = TAU * np.cumsum(f * w) / SR; y = np.zeros(len(q)); g = lambda x, c, b: math.exp(-((x - c) / b) ** 2)
    for k in range(1, 18):
        fk = f * k
        if fk > 3600: break
        y += (.22 + g(fk, 230, 130) + .85 * g(fk, 430, 190) + .40 * g(fk, 1150, 480)) / k ** .95 * np.sin(k * ph + r.uniform(0, 6.28))
    n = band(r.normal(size=len(q)), 500, 2200, 1.); y += n / n.std() * .022; return _fade(y * (.82 + .18 * np.sin(np.pi * np.minimum(q / d, 1))) * v, min(.32, d * .4), .5)
def flute(m, d, v, r):
    f = hz(m); q = _t(d + .25); w = 1 + .0035 * np.sin(TAU * 4.7 * q) * np.clip((q - .3) / .6, 0, 1); ph = TAU * np.cumsum(f * w) / SR; n = band(r.normal(size=len(q)), f * .8, f * 3.2, 1.); return _fade((np.sin(ph) + .16 * np.sin(2 * ph + .5) + .05 * np.sin(3 * ph) + n / n.std() * .05) * v, .11, .28)
def pad(m, d, v, r, hi=900., a=1.4, rel=2.2):
    """d = seconds until the next chord; it comes in before and leaves after"""
    f = hz(m); q = _t(d + rel); y = np.zeros(len(q))
    for k in range(1, 10):
        fk = f * k; g = k ** -1.25 / (1 + (fk / hi) ** 3)
        if g < .004: break
        for dt in (-.0021, .0004, .0024): y += g * np.sin(TAU * fk * (1 + dt) * q + r.uniform(0, 6.28))
    return _fade(y * (1 + .10 * np.sin(TAU * r.uniform(.1, .22) * q + r.uniform(0, 6))) * v, a, rel)
def choir(m, d, v, r):
    f = hz(m); q = _t(d + 1.9); y = np.zeros(len(q)); g = lambda x, c, b: math.exp(-((x - c) / b) ** 2)
    for s in range(3):
        w = 1 + (s - 1) * .0028 + .0040 * np.sin(TAU * r.uniform(4.3, 5.4) * q + r.uniform(0, 6)) * np.clip(q / 1.5, 0, 1) + .003 * np.sin(TAU * r.uniform(.2, .5) * q + r.uniform(0, 6)); ph = TAU * np.cumsum(f * w) / SR
        for k in range(1, 14):
            fk = f * k
            if fk > 3200: break
            y += (.10 + g(fk, 380, 150) + .60 * g(fk, 820, 170) + .10 * g(fk, 2500, 350)) / k ** .55 * np.sin(k * ph + r.uniform(0, 6.28))
    return _fade(y * v, 1.3, 1.9)
def sub(m, d, v, r): f = hz(m); q = _t(d + .5); return _fade((np.sin(TAU * f * q) + .30 * np.sin(TAU * 2 * f * q) + .10 * np.sin(TAU * 3 * f * q)) * v * np.exp(-q / (d * 2.2)), .05, .5)
def saw(m, d, v, r, hi=1100.):
    f = hz(m); q = _t(d + .25); y = np.zeros(len(q))
    for k in range(1, 22):
        fk = f * k; g = 1 / k / (1 + (fk / hi) ** 4)
        if g < .004: break
        y += g * np.exp(-q * k * .55) * (np.sin(TAU * fk * q + r.uniform(0, 6)) + np.sin(TAU * fk * 1.0031 * q + r.uniform(0, 6)))
    return _fade(y * v * np.exp(-q / .55), .010, .2)
def kick(v, r): q = _t(.32); return _fade(np.sin(TAU * np.cumsum(46 + 52 * np.exp(-q / .028)) / SR) * np.exp(-q / .13) * v, .003, .06)
def brush(v, r, d=.20, lo=1500, hi=6500): q = _t(d); y = band(r.normal(size=len(q)), lo, hi, 1.); return _fade(y / y.std() * (q / d) ** .5 * np.exp(-q / (d * .42)) * v * .35, .012, .05)
def rim(v, r): q = _t(.12); y = band(r.normal(size=len(q)), 900, 3800, 1.); return _fade((y / y.std() * .30 + .8 * np.sin(TAU * 410 * q)) * np.exp(-q / .016) * v, .001, .03)
def shaker(v, r): q = _t(.07); y = band(r.normal(size=len(q)), 4200, 8500, 1.); return _fade(y / y.std() * np.exp(-((q - .022) / .016) ** 2) * v * .25, .004, .02)
def hall(x, sec=2.4, mix=.3, hi=4200., seed=1):
    """a soft room, folded around the circle"""
    r = np.random.default_rng(seed); n = int(sec * 1.1 * SR); q = np.arange(n) / SR; ir = np.zeros((n, 2))
    for lo, up, s in ((110, 500, 1.), (500, 1800, .85), (1800, hi, .5)): w = band(r.normal(size=(n, 2)), lo, up); ir += w / w.std() * np.exp(-6.9 * q / (sec * s))[:, None]
    ir[:int(.018 * SR)] = 0; w = np.fft.irfft(np.fft.rfft(x, axis=0) * np.fft.rfft(ir / np.sqrt((ir ** 2).sum(0)), N, axis=0), N, axis=0); return x + w * mix * loud(x) / loud(w)
# ---- the piece
class Piece:
    def __init__(p, mood="piano", beats=16, chords="Am9 Fmaj7 Cmaj7 G6", scale="A minor", seed=1, lo=62, hi=81, dry=False, **k):
        p.r = np.random.default_rng(seed); p.cs = [chord(c) for c in chords.split()]; p.n = len(p.cs); p.bt = 14. / beats; p.B = beats / p.n; p.D = p.B * p.bt; a, b = scale.split(); p.sc = [(pc(a) + i) % 12 for i in MODE[b]]; p.lo, p.hi = lo, hi; p.mood = mood; p.stem = {}; p.k = k
        prev = None; p.V = []
        for c, iv, b in p.cs:
            t = [(c + i) % 12 for i in iv]; t = t[1:] if len(t) > 4 else t; best = None
            for q in range(3 ** len(t)):
                v = sorted(x + 48 + 12 * (q // 3 ** i % 3) for i, x in enumerate(t))
                if v[0] < 52 or v[-1] > 74 or min(np.diff(v)) < 1 or v[-1] - v[0] > 17 or v[1] - v[0] < 3: continue
                w = (sum(abs(x - y) for x, y in zip(v, prev)) if prev and len(prev) == len(v) else 0) + .35 * abs(np.mean(v) - 62) + 40 * any(y - x in (1, 13) for i, x in enumerate(v) for y in v[i + 1:])      # no half steps and no minor ninths inside a chord
                if best is None or w < best[0]: best = (w, v)
            prev = best[1] if best else [x + 48 if x > 4 else x + 60 for x in t]; p.V.append(prev)
        p.bass = [36 + (b - 4) % 12 + 4 if (b - 4) % 12 < 9 else 28 + (b - 4) % 12 for _, _, b in p.cs]
        p.mel = p.tune()
    def tune(p):
        r = p.r; C = CELL.get(int(round(p.B)), None) or tuple(tuple(x for x in c if x < p.B) for c in CELL[8]); i = r.permutation(len(C)); form = {1: "A", 2: "AB", 3: "AAB", 4: "AABa", 5: "AABAa", 6: "ABAABa", 7: "AABAABa", 8: "AABAAABa"}[p.n]; con = {}; out = []; c0 = (p.lo + p.hi) / 2; f0 = r.uniform(0, 6.28); last = None
        S = [m for m in range(p.lo - 5, p.hi + 6) if m % 12 in p.sc]
        for b, L in enumerate(form):
            cell = C[i["AaB".find(L) % len(C) if L != "a" else 0]]; cell = (cell[0],) if L == "a" else cell
            if L.upper() not in con: con[L.upper()] = np.concatenate([[0], np.cumsum([r.choice([-2, -1, -1, 1, 1, 2, 3]) for _ in range(9)])])
            c, iv, _ = p.cs[b]; T = {(c + x) % 12 for x in iv}; bad = {(x + 1) % 12 for x in T} - T; good = [m for m in S if m % 12 in T]; rub = lambda m: any(m - v in (1, 13, 25) or v - m == 1 for v in p.V[b]); far = lambda m: last is not None and abs(m - last) in (6, 10, 11, 13, 14, 15, 16, 17, 18, 19, 20); good = [m for m in good if not rub(m)] or good; tg = c0 + (p.hi - p.lo) * .30 * math.sin(TAU * b / p.n + f0)
            first = min([m for m in good if m != last and not far(m)] or good, key=lambda m: abs(m - tg) + (.4 * abs(m - last) if last else 0)); j = S.index(first)
            for k, o in enumerate(cell):
                m = S[int(np.clip(j + con[L.upper()][k], 0, len(S) - 1))]; end = cell[k + 1] if k + 1 < len(cell) else p.B
                if k == len(cell) - 1 or end - o >= 1.5 or m % 12 in bad or rub(m) or far(m): m = min([x for x in good if not far(x)] or good, key=lambda x: abs(x - m) + (.6 if x == last else 0))
                m = m - 12 if m > p.hi + 2 else m + 12 if m < p.lo - 2 else m; out.append((b * p.D + o * p.bt, m, (end - o) * p.bt, float(np.clip((.62 if o == 0 else .5) + r.normal() * .05, .3, .8)))); last = m
        return out
    def s(p, name, y, lev): p.stem[name] = (y, lev)
    def new(p): return np.zeros((N, 2))
    def j(p, a=.010): return float(p.r.normal() * a)
    def pads(p, lev=-9., f=pad, v=None, **k):
        y = p.new()
        for b, V in enumerate(p.V):
            for i, m in enumerate(V if v is None else V[:v]): put(y, b * p.D - .7, f(m, p.D + .7, .5, p.r, **k), .25 + .5 * i / max(1, len(V) - 1))
        p.s("pad", y, lev)
    def low(p, lev=-6., f=sub, up=0):
        y = p.new()
        for b, m in enumerate(p.bass): put(y, b * p.D, f(m + up, p.D * .95, .8, p.r), .5)
        p.s("bass", y, lev)
    def lead(p, f, lev=0., up=0, pan=.5, wide=.15, keep=1.):
        y = p.new()
        for t, m, d, v in p.mel:
            if p.r.random() <= keep: put(y, t + p.j(), f(m + up, d * 1.6, v, p.r), pan + p.r.uniform(-wide, wide))
        p.s("lead", y, lev)
    def broken(p, f, pat, lev=-5., v=.36, up=0, hold=1.5, name="chords"):
        """chord notes one after another: pat = [(beat, index of the voice, force), ...]"""
        y = p.new()
        for b, V in enumerate(p.V):
            W = V + [m + 12 for m in V]
            for o, i, g in pat:
                if o < p.B: put(y, b * p.D + o * p.bt + p.j(.008), f((p.bass[b] + 12 if i < 0 else W[i % len(W)]) + up, hold * p.bt, v * g, p.r), .5 + (.22 if i % 2 else -.22) * (i >= 0))
        p.s(name, y, lev)
    def block(p, f, at=(0.,), lev=-4., v=.42, hold=None, strum=.022):
        y = p.new()
        for b, V in enumerate(p.V):
            for n, o in enumerate(at):
                for i, m in enumerate(V): put(y, b * p.D + o * p.bt + i * strum + p.j(.006), f(m, (hold or (p.B - o)) * p.bt, v * (1. if n == 0 else .72), p.r), .3 + .4 * i / 3)
        p.s("chords", y, lev)
    def motor(p, name, hzv=4.5, depth=.30, spread=1.2):
        """tremolo that closes on the circle"""
        k = round(hzv * 14); q = TAU * k * np.arange(N) / N; y, l = p.stem[name]; p.stem[name] = (y * np.stack([1 + depth * np.sin(q), 1 + depth * np.sin(q + spread)], 1), l)
    def beat(p, lev=-9., k=((0., 1.), (2.5, .6)), s=((1., .8), (3., 1.)), h=.5, swing=.06, snare=rim):
        y = p.new(); B = int(round(14 / p.bt)); bar = 4 if p.B % 3 else 3
        for b in range(0, B, bar):
            for o, v in k:
                if o < bar: put(y, (b + o) * p.bt, kick(v, p.r))
            for o, v in s:
                if o < bar: put(y, (b + o) * p.bt + .008, snare(v * .55, p.r), .56)
            for i in range(int(bar / h)): put(y, (b + i * h + (swing if i % 2 else 0)) * p.bt + p.j(.004), shaker(.55 if i % 2 else .9, p.r), .38)
        p.s("beat", y, lev)
    def mix(p, room=2.4, wet=.30):
        out = p.new(); y0 = 0
        for k, (y, l) in p.stem.items():
            if np.abs(y).max() > 0: out += y / loud(y) * db(l)
        return band(hall(out, room, wet, seed=p.r.integers(99)), 48, 5600, 1.)
# ---- moods
def m_piano(p): p.pads(-13); p.low(-13); p.broken(felt, [(0, -1, 1.1), (1, 0, .9), (2, 2, .9), (3, 1, .8)] if p.B % 3 else [(0, -1, 1.1), (1, 0, .9), (2, 2, .9), (4, 0, .8), (5, 2, .8)], -7); p.lead(felt, 0); return p.mix(2.6, .34)
def m_rhodes(p): p.block(rhodes, (0., 2.5) if p.B >= 4 else (0.,), -3); p.motor("chords", 4.2, .22); p.low(-9); p.lead(rhodes, -1, up=0, keep=.85); p.motor("lead", 4.2, .22); p.pads(-17); return p.mix(2.0, .26)
def m_drone(p):
    y = p.new(); q = np.arange(N) / N; f = hz(p.bass[0] + 12)
    for k, a in ((.5, .5), (1, 1.), (1.5, .55), (2, .42), (3, .18), (4, .08)):
        for c in (0, 1): n = round(f * k * 14) + (c * 3 - 1); y[:, c] += a * np.sin(TAU * n * q + p.r.uniform(0, 6)) * (1 + .3 * np.sin(TAU * (1 + c) * q + k))
    p.s("drone", y, -7); p.pads(-3, hi=1300, a=2.0, rel=3.0); p.lead(box, -5, up=12, wide=.35, keep=.62); return p.mix(4.2, .62)
def m_box(p): h = .5 if p.bt > .6 else 1.; n = int(p.B / h); p.pads(-7, hi=1000); p.low(-11); p.broken(box, [(i * h, (0, 2, 1, 3, 2, 4, 3, 1)[i % 8], .8) for i in range(n)], -7, up=12); p.lead(box, 0, up=12); return p.mix(2.8, .36)
def m_guitar(p): n = int(p.B * 2); p.broken(nylon, [(i * .5, (-1, 1, 2, 3, 0, 2, 3, 1)[i % 8], 1.2 if i == 0 else .85) for i in range(n)], -2, .5, hold=2.2); p.lead(nylon, 0, wide=.08); p.pads(-15); return p.mix(1.7, .24)
def m_lofi(p): p.block(rhodes, (0., 1.5) if p.B >= 4 else (0.,), -2, .40, strum=.012); p.motor("chords", 5.0, .16); p.low(-6); p.lead(felt, -1, keep=.8); p.beat(-7); return p.mix(1.4, .20)
def m_cello(p):
    p.pads(-11); p.low(-13); p.broken(felt, [(0, -1, 1.), (1, 1, .8), (2, 2, .8), (3, 0, .7)], -7); y = p.new(); L = p.mel
    for i, (t, m, d, v) in enumerate(L):
        if i and d < 1. * p.bt: continue
        nx = min([(x[0] - t) % 14 or 14 for k, x in enumerate(L) if k != i and x[2] >= 1. * p.bt] + [14.]); put(y, t, cello(m - 12, min(nx, 5.) * 1.04, .8, p.r), .44)
    p.s("lead", y, 0); return p.mix(2.8, .36)
def m_kalimba(p): n = int(p.B * 2); a = [0, 2, 3, 1, 4, 2, 3, 0] if p.r.random() < .5 else [2, 0, 3, 4, 1, 3, 2, 0]; p.broken(kalimba, [(i * .5, a[i % 8], 1. if i % 4 == 0 else .7) for i in range(n) if i % 8 not in (3,)], -2, .55); p.pads(-7, hi=1100); p.low(-10); p.lead(kalimba, 0, up=12, keep=.7); return p.mix(2.0, .28)
def m_choir(p): p.pads(0, choir); p.low(-9); p.lead(felt, -3, keep=.7); return p.mix(3.6, .46)
def m_vibes(p):
    y = p.new()
    for b, m in enumerate(p.bass):
        nx = p.bass[(b + 1) % p.n]; h = p.D / 2; put(y, b * p.D, upright(m, h * .95, .8, p.r), .5); put(y, b * p.D + h, upright(m + 7 if m < 42 else m - 5, h * .55, .6, p.r), .5); put(y, (b + 1) * p.D - p.bt, upright(min((x for x in range(nx - 3, nx + 4) if x % 12 in p.sc and x != nx), key=lambda x: abs(x - nx) + .1 * abs(x - m)), p.bt * .9, .55, p.r), .5)
    p.s("bass", y, -4); p.block(vibes, (1.,) if p.B >= 4 else (0.,), -6, .34, strum=.03); p.lead(vibes, 0, up=0); p.motor("lead", 5.1, .24); p.motor("chords", 5.1, .24)
    z = p.new(); B = int(round(14 / p.bt))
    for b in range(B): put(z, b * p.bt - .03, brush(.9 if b % 2 else .5, p.r, .30), .42 + .16 * (b % 2))
    p.s("brush", z, -15); return p.mix(1.9, .28)
def m_harp(p): p.broken(harp, [(i * .25, i, .95 - .06 * i) for i in range(7)] + ([(p.B / 2 + i * .25, 6 - i, .62) for i in range(4)] if p.B >= 4 else []), -2, .55, hold=3.); p.low(-12); y = p.new(); [put(y, t, flute(m, max(d * .92, .5), .5, p.r), .56) for t, m, d, v in p.mel]; p.s("lead", y, -2); p.pads(-12); return p.mix(3.0, .42)
def m_synth(p): n = int(p.B * 2); a = [0, 1, 2, 3, 2, 1, 3, 2]; p.broken(saw, [(i * .5, a[i % 8], 1. if i % 2 == 0 else .75) for i in range(n)], -4, .55, hold=.6); p.pads(-5, hi=1200); p.low(-7); p.lead(rhodes, -1, keep=.7); p.beat(-13, s=(), k=((0., .8), (2., .55)), h=1.); return p.mix(2.6, .34)
def m_strings(p): p.pads(0, hi=1900, a=1.1, rel=1.8); p.low(-9); p.broken(harp, [(0, 0, 1.), (1, 2, .8), (2, 3, .8), (3, 1, .7)], -5, hold=2.); p.lead(harp, -2, up=12, keep=.6); return p.mix(3.2, .42)
def m_waltz(p): p.broken(felt, [(o + 3 * k, i if i >= 0 or k == 0 else 0, g) for k in range(max(1, int(p.B // 3))) for o, i, g in ((0, -1, 1.1), (1, 1, .7), (1, 2, .7), (2, 1, .62), (2, 3, .62))], -5); p.lead(box, 0, up=12); p.pads(-13); p.low(-14); return p.mix(2.4, .32)
def play(**k): p = Piece(**k); return globals()["m_" + p.mood](p)
