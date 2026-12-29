"""Sound of the drive, all computed on a 14 s circle, so the loop has no seam. build(episode, world, wav) writes the finished sound.
"sound" in the episode file: road (wet, dry, snow), wind 0..1, sea 0..1, fan 0..1 (heater), room (hum of a tunnel all the way), add [["name", {...}], ...] = single sounds, music {...} (see music.py).
Rain, wipers, passing cars, roofs and stops are taken from the picture, so what is heard is what is seen."""
import math, re, subprocess, wave, numpy as np
import music
from music import SR, N, band, db, loud, hz
TT = np.arange(N) / SR; TAU = 2 * math.pi
def rms(x): return float(np.sqrt((x ** 2).mean())) + 1e-12
def noise(r, lo, hi, lev, sl=2.): x = band(r.normal(size=(N, 2)), lo, hi, sl); return x / rms(x) * db(lev)
def add(buf, t, s, pan=.5): i = (int(t * SR) + np.arange(len(s))) % N; np.add.at(buf[:, 0], i, s * math.cos(pan * math.pi / 2) * 1.2); np.add.at(buf[:, 1], i, s * math.sin(pan * math.pi / 2) * 1.2)
def loop(v): return np.interp(TT, np.linspace(0, 14, len(v) + 1), np.append(v, v[0]))
def soft(v, k=2):
    """a slow random line that closes on itself"""
    x = loop(v); f = np.fft.rfftfreq(N, 1 / SR); return np.fft.irfft(np.fft.rfft(x) * np.exp(-(f / k) ** 2), N)
def gate(e0, e1, a=.06, b=.04):
    """1 in the open, 0 under a roof between e0 and e1"""
    q = (TT - e0) % 14; d = e1 - e0
    return (1 - np.clip(q / a, 0, 1) * (1 - np.clip((q - d) / b, 0, 1)))[:, None] if d > 0 else np.ones((N, 1))
def bump(t, a, b): q = (TT - t + 7) % 14 - 7; return np.where(q < 0, np.exp(q / a), np.exp(-q / b))[:, None]
def far(x, sec=2.6, mix=.75, hi=1400., seed=7):
    """the same sound from a long way off"""
    r = np.random.default_rng(seed); n = int(sec * SR); ir = band(r.normal(size=(n, 2)), 80, hi, 1.) * np.exp(-6. * np.arange(n) / n)[:, None]; ir /= np.sqrt((ir ** 2).sum(0)); x = band(x, 60, hi, 1.); return x * (1 - mix) + mix * np.fft.irfft(np.fft.rfft(x, axis=0) * np.fft.rfft(ir, N, axis=0), N, axis=0)
def hollow(x, sec=.8, mix=.6, seed=3): return far(x, sec, mix, 2200., seed)
def patter(r, gust, rate, f0, f1, dec, tail, lev):
    """many single drops, each a short dull burst of noise; loud ones are rare"""
    out = np.zeros((N, 2))
    for _ in range(10):
        n = int(dec * 9 * SR); q = np.arange(n) / SR; k = r.normal(size=n) * np.exp(-q / (dec * r.uniform(.6, 1.6))); k = band(k, f0 * r.uniform(.7, 1.4), f1 * r.uniform(.6, 1.3), 1.); k /= np.sqrt((k ** 2).sum()); K = np.fft.rfft(k, N)
        for ch in (0, 1): imp = np.zeros(N); m = r.poisson(rate * 14 / 10 * .75); np.add.at(imp, r.integers(0, N, m), r.normal(size=m) * r.pareto(tail, m).clip(.05, 7)); out[:, ch] += np.fft.irfft(np.fft.rfft(imp * gust) * K, N)
    return out / rms(out) * db(lev)
def passes(w):
    """when does which vehicle go past our window: [(time, x, kind, +1 it overtakes us / -1 it comes towards us)]"""
    T = np.arange(0, 14, .02); z0 = np.array([float(w.z(t)) for t in T]); out = []
    for X, Zf, n, kind, I, warm in w.onc:
        if n == 0: continue
        zz = (Zf * w.L + n * w.L * T / 14 - z0 + w.back) % w.L - w.back; q = np.append(zz, zz[0]); out += [(float(T[i]), X, kind, -1) for i in np.where((q[:-1] > 0) & (q[1:] <= 0) & (q[:-1] - q[1:] < w.L / 3))[0]]
    for ev in w.ep.get("moves", []):
        p = np.array(ev["path"], float); t = np.arange(ev["t0"], ev["t1"], .02); zz = np.interp(t, p[:, 0], p[:, 2]); out += [(float(t[i]) % 14, float(np.interp(t[i], p[:, 0], p[:, 1])), ev.get("kind", "car"), 1) for i in np.where((zz[:-1] <= 0) & (zz[1:] > 0))[0]]
    return out
# ---- single sounds: f(r, **what the episode says) -> (N, 2) in scene time
def bell(r, t=(5.,), note="D4", lev=-34., sec=6., hi=1500.):
    """church bell, far away"""
    m = {c: i for c, i in music.PC.items()}[note[0]] + note.count("#") - note[1:].count("b") + 12 * int(note[-1]) + 12; f = hz(m); y = np.zeros((N, 2)); q = np.arange(int(sec * SR)) / SR; s = np.zeros(len(q))
    for k, a, d in ((.5, .55, 1.), (1., .75, .62), (1.19, .55, .5), (1.5, .28, .36), (2., 1., .34), (2.52, .30, .2), (3., .35, .16), (4.15, .20, .09)): s += a * np.exp(-q / (sec * .42 * d)) * np.sin(TAU * f * k * q + r.uniform(0, 6)) * (1 + .12 * np.sin(TAU * r.uniform(.6, 1.6) * q))
    s[:int(.006 * SR)] *= np.linspace(0, 1, int(.006 * SR)); s[-2400:] *= np.linspace(1, 0, 2400)
    for x in t: add(y, x, s, .62)
    y = far(y, 3.4, .55, hi); return y / np.abs(y).max() * db(lev + 9)
def ding(r, n=20, note="A4", lev=-40.):
    """warning bell of a level crossing, heard through the closed window; n strokes per lap"""
    m = music.PC[note[0]] + note.count("#") - note[1:].count("b") + 12 * int(note[-1]) + 12; f = hz(m); y = np.zeros((N, 2)); q = np.arange(int(1.1 * SR)) / SR; s = sum(a * np.exp(-q / d) * np.sin(TAU * f * k * q) for k, a, d in ((1, 1., .30), (2.01, .5, .20), (2.76, .35, .12), (5.4, .12, .05))); s[:200] *= np.linspace(0, 1, 200)
    for i in range(n): add(y, i * 14 / n, s * (1. if i % 2 == 0 else .85), .58)
    y = band(y, 200, 1900, 1.); return y / rms(y) * db(lev)
def horn(r, t=5., note="G2", lev=-33., d=2.4):
    """a ship says something, far out"""
    m = music.PC[note[0]] + note.count("#") - note[1:].count("b") + 12 * int(note[-1]) + 12; f = hz(m); q = np.arange(int((d + .5) * SR)) / SR; y = np.zeros((N, 2)); e = np.clip(q / .30, 0, 1) * np.clip((d + .5 - q) / .5, 0, 1); w = 1 + .004 * np.sin(TAU * 3.1 * q); ph = TAU * np.cumsum(f * w) / SR; s = sum(k ** -.8 * np.sin(k * ph + k) for k in range(1, 9)) + .5 * sum(k ** -.8 * np.sin(k * ph * 1.4983) for k in range(1, 7)); add(y, t, s * e, .35); y = far(y, 3.8, .70, 620.); return y / np.abs(y).max() * db(lev + 8)
def train(r, t0=1., t1=11., lev=-27., pan=-.35, beat=.62, near=1.):
    """rumble and wheels over the rail joints"""
    q = (TT - t0) % 14; d = t1 - t0; e = (np.clip(q / (d * .28), 0, 1) ** 1.4 * np.clip((d - q) / (d * .28), 0, 1) ** 1.2)[:, None]; m = max(1, round(14 / beat)); y = noise(r, 45, 420, 0, 1.2) + .35 * near * noise(r, 500, 2600, 0, 1.) * (1 + .5 * np.sin(TAU * m * 2 * TT / 14))[:, None]; y = y / rms(y); c = np.zeros((N, 2)); k = np.arange(int(.16 * SR)) / SR; s = (np.sin(TAU * 88 * k) + .5 * np.sin(TAU * 171 * k) + .25 * band(r.normal(size=len(k)), 300, 1500, 1.)) * np.exp(-k / .030)
    for i in range(m):
        for o, g in ((0, 1.), (.13, .85)): add(c, i * 14 / m + o, s * g, .5)
    y = (y + c * 2.6) * e; y[:, 0] *= 1 - pan * .6; y[:, 1] *= 1 + pan * .6; return y / loud(y) * db(lev)
def plane(r, t=8., lev=-29.):
    e = bump(t, 1.7, 2.1); y = noise(r, 70, 700, 0, 1.) * e + .30 * noise(r, 700, 3000, 0, 1.) * e ** 2.2; return y / loud(y) * db(lev)
def plough(r, lev=-35.):
    """steel on a frozen road, in front of us"""
    y = noise(r, 260, 1700, 0, 1.) * (soft(r.lognormal(0, .35, 160), 9) * (1 + .25 * np.sin(TAU * 14 * 9 * TT / 14)))[:, None]; return y / rms(y) * db(lev)
def flare(r, t=7.5, a=.9, b=1.4, lev=-32.): y = noise(r, 55, 480, 0, 1.) * (.18 + bump(t, a, b)) * (1 + .3 * soft(r.normal(size=120), 8))[:, None]; return y / loud(y) * db(lev)
def tick(r, t0=2., t1=9., n=20, lev=-38.):
    """indicator relay"""
    y = np.zeros((N, 2)); q = np.arange(int(.03 * SR)) / SR
    for i in range(n * 2):
        t = i * 7 / n
        if (t - t0) % 14 <= t1 - t0: f = 2100 if i % 2 else 1650; add(y, t, (np.sin(TAU * f * q) + .6 * band(r.normal(size=len(q)), 900, 4200, 1.)) * np.exp(-q / .0035) * (1. if i % 2 == 0 else .8), .42)
    return y / np.abs(y).max() * db(lev + 14) if np.abs(y).max() > 0 else y
def laps(r, lev=-38.):
    """small waves on a stony shore"""
    y = np.zeros((N, 2)); x = noise(r, 260, 1900, 0, 1.)
    for t in np.arange(7) * 2. + r.uniform(-.35, .35, 7): y += x * bump(t % 14, .35, .55) * r.uniform(.5, 1.)
    return y / rms(y) * db(lev)
def joints(r, n=16, lev=-36.):
    """expansion joints of a long bridge, n per lap"""
    y = np.zeros((N, 2)); q = np.arange(int(.2 * SR)) / SR; s = (np.sin(TAU * 62 * q) + .35 * np.sin(TAU * 128 * q)) * np.exp(-q / .042); s[:100] *= np.linspace(0, 1, 100)
    for i in range(n):
        for d, l in ((0, 1.), (.145, .8)): add(y, i * 14 / n + d, s * l, .5)
    return y / np.abs(y).max() * db(lev + 13)
def crickets(r, lev=-47.):
    y = np.zeros((N, 2))
    for f, p, n in ((4150, .25, 19), (4480, .8, 23)):
        q = np.arange(int(.16 * SR)) / SR; s = np.sin(TAU * f * q) * np.maximum(np.sin(TAU * 19 * q), 0) ** 1.5 * np.hanning(len(q))
        for i in range(n): add(y, i * 14 / n + r.uniform(-.02, .02), s * r.uniform(.6, 1.), p)
    return y / rms(y) * db(lev)
# ---- everything together
def ambience(ep, w):
    f, s = ep["film"], ep.get("sound", {}); r = np.random.default_rng(f["seed"] + 5); wet = f.get("rain", 0.) if f.get("wiper") else 0.; road = s.get("road", "wet" if wet else "snow" if f.get("snow") else "dry"); c = f.get("cover"); allin = c and c[1] - c[0] > 13.5; tun = w.tun > .5; e0, e1 = c if c and not allin else (0, 0)
    gust = loop(r.lognormal(0, .28, size=56)); mv = np.array([w.vel(t) / w.v if w.v else 0. for t in np.arange(0, 14, .1)]); mv = np.clip(soft(mv, 3), 0, 1)[:, None]; mix = np.zeros((N, 2)); room = np.zeros((N, 2))
    if wet > .3:
        k = 20 * math.log10(max(wet, .3) / 1.2) * .6; rain = patter(r, gust, 2600, 500, 5200, .0016, 3.4, -30 + k) + patter(r, gust, 420 * min(1.4, wet), 150, 1300, .006, 3.2, -28.5 + k * .6) + noise(r, 350, 5200, -33 + k, 1.) * gust[:, None] ** .5; rain = band(rain, 70, 5600, 1.2); out = band(rain, 90, 620, 1.) * .55; g = gate(e0, e1, .16, .32 if tun else .13); mix += rain * g ** 1.5 + out * (.35 if tun else .26) * (1 - g)
    elif wet: mix += band(patter(r, gust, 500, 300, 2600, .0022, 3.2, -46), 90, 4000, 1.)
    lo, hi, lev = dict(wet=(260, 1500, -37), dry=(90, 760, -35), snow=(150, 900, -38))[road]; tyre = noise(r, lo, hi, lev, 1.) * gust[:, None] ** .3
    if road == "snow": tyre += patter(r, gust, 900, 300, 1700, .0035, 2.8, -43)                 # frozen crumbs under the wheels
    hum = noise(r, 34, 170, -39, 1.2); f55 = round(s.get("engine", 55) * 14) / 14; hum += (np.sin(TAU * f55 * TT + 1.5 * np.sin(TAU * 3 / 14 * TT)) * db(-39) + .4 * np.sin(TAU * f55 * 1.5 * TT + 1) * db(-42))[:, None]
    if e1 > e0: g = gate(e0, e1, .16, .13); room = hollow((noise(r, 60, 620, -30, 1.1) + tyre * 1.3) * (1 - gate(e0, e1, .25, .10)), 1.4, .9) if tun else hollow((noise(r, 70, 700, -33, 1.2) + tyre * 1.1) * (1 - gate(e0, e1, .10, .05)), 1.0, .85); room *= db(-30.5 if tun else -40.5) / (rms(room[(1 - gate(e0, e1))[:, 0] > .5]) + 1e-9); mix += tyre * mv * (.12 + .88 * g) + room
    else: mix += tyre * mv ** 1.3
    if allin: mix = mix * .5 + hollow(noise(r, 55, 560, -30.5, 1.1) * gust[:, None] ** .25 + tyre * .6, 1.6, .9)
    mix += hum * (.45 + .55 * mv)
    if s.get("wind"): v = soft(r.normal(size=9), .5); v = np.clip(.62 + .30 * v / v.std(), .12, 1.4)[:, None]; mix += noise(r, 110, 620, -33, 1.) * v * s["wind"] + noise(r, 420, 900, -44, 2.) * v ** 2.2 * s["wind"]
    if s.get("sea"):
        y = np.zeros((N, 2)); a, b = noise(r, 70, 650, 0, 1.), noise(r, 600, 4200, 0, 1.)
        for t, g in zip((np.arange(3) * 14 / 3 + r.uniform(-.5, .5, 3)) % 14, r.uniform(.75, 1.1, 3)): y += (a * bump(t, 1.2, 1.7) + .5 * b * bump(t + .35, .45, 1.3)) * g
        y[:, 0] *= 1.25; y[:, 1] *= .75; mix += y / rms(y) * db(-32.5) * s["sea"]
    if s.get("fan"): mix += noise(r, 170, 1150, -39, 1.) * s["fan"]
    ev = np.zeros((N, 2)); gg = gate(e0, e1)[:, 0]
    for tp, X, kind, d in passes(w):
        big = kind in ("truck", "bus", "plough"); q = np.arange(int(4. * SR)) / SR - 1.6; near = min(1.2, 3.2 / max(1.6, abs(X - w.Xc))) ** .8
        if d < 0: e = np.where(q < 0, np.exp(q / .22), np.exp(-q / (.42 if big else .30))); x = band(r.normal(size=len(q)), 130 if big else 220, 1500 if big else 1900, 1.); l = -29 if big else -31
        else: e = np.where(q < 0, np.exp(q / .55), np.exp(-q / 1.05)); x = band(r.normal(size=len(q)), 100 if big else 150, 1300, 1.); l = -28.5 if big else -32
        x = x / rms(x) * e * np.clip((2.4 - q) / .5, 0, 1) * np.clip((q + 1.6) / .2, 0, 1); add(ev, (tp - 1.6) % 14, x * db(l) * near * (1. if road == "wet" else .72), .22 if X < w.Xc else .78)
    for ts, k in f.get("splash", []):
        q = np.arange(int(1.9 * SR)) / SR; x = band(r.normal(size=len(q)), 260, 5200, 1.); x = x / rms(x) * np.clip(q / .05, 0, 1) * (np.exp(-q / .16) + .16 * np.exp(-q / .55)) * np.clip((1.9 - q) / .3, 0, 1); add(ev, ts, x * db(-19.5) * k, .36)
    for t in f.get("wiper", []) if f.get("rain") else []:                              # wiper: rubber out and back, soft knock where it turns
        for k, (t0, d) in enumerate(((0, .80), (.86, .86))): q = np.arange(int(d * SR)) / SR; x = band(r.normal(size=len(q)), 380, 1500, 1.2); add(ev, t + t0, x / rms(x) * np.sin(np.pi * q / d) ** 1.4 * db(-31), .62 - .24 * k)
        for t0, l in ((.81, 1.), (1.71, .7)): q = np.arange(int(.12 * SR)) / SR; x = np.sin(TAU * 118 * q) * np.exp(-q / .022) * db(-27) * l; x[:60] *= np.linspace(0, 1, 60); add(ev, t + t0, x, .5)
    if e1 > e0:
        for b in (e0 % 14, e1 % 14):                                                   # joint in the road, front and rear axle
            for d, l in ((0, 1.), (.155, .8)): q = np.arange(int(.2 * SR)) / SR; x = np.sin(TAU * 62 * q) * np.exp(-q / .045) * db(-29) * l; x[:100] *= np.linspace(0, 1, 100); add(ev, b + d, x, .5)
    for a in s.get("add", []): ev += globals()[a[0]](r, **(a[1] if len(a) > 1 else {}))
    return mix + ev
def write(path, x): y = (np.clip(x, -1, 1) * 32767).astype("<i2"); f = wave.open(path, "wb"); f.setnchannels(2); f.setsampwidth(2); f.setframerate(SR); f.writeframes(y.tobytes()); f.close()
def lufs(p): return float(re.search(r"I:\s+(-?[\d.]+)", subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-i", p, "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True).stderr.decode("utf-8", "ignore").split("Summary:")[-1])[1])
def limit(x, top=.66):
    """gentle peak limiter that works on the circle: the gain curve closes too, so there is no step at the seam"""
    n = SR // 1000; p = np.abs(x).max(1).reshape(-1, n).max(1); g = np.minimum(1., top / np.maximum(p, 1e-9)); m = len(g); k = 9; g = np.min([np.roll(g, i) for i in range(-k, k + 1)], axis=0); h = np.hanning(2 * k + 3)[1:-1]; h /= h.sum(); g = np.fft.irfft(np.fft.rfft(g) * np.fft.rfft(np.roll(np.pad(h, (0, m - len(h))), -k)), m); return x * np.interp(np.arange(N) / n, np.arange(m + 1) + .5, np.append(g, g[0]), period=m)[:, None]
def master(x, path, target=-15.3, top=.66):
    """one gain for the whole lap; measured, limited, measured again"""
    write(path, x / np.abs(x).max() * .5); g = target - lufs(path) + 20 * math.log10(.5 / np.abs(x).max())
    for _ in range(3): write(path, limit(x * db(g), top)); g += target - lufs(path)
    write(path, limit(x * db(g), top)); return lufs(path)
def build(ep, w, path):
    f, s = ep["film"], ep.get("sound", {}); st = f.get("start", 0.); m = dict(s.get("music", {})); lev = m.pop("db", 0.); a = np.roll(ambience(ep, w), -int(round(st * SR)), axis=0); y = music.play(**m) if m else np.zeros((N, 2)); y = y / loud(y) * loud(a) * db(lev)
    if s.get("dip"): t0, t1, d = s["dip"]; y = y * db(-d * (1 - gate((t0 - st) % 14 - .02, (t0 - st) % 14 - .02 + t1 - t0, .22, .30)))      # the music leans back while the pause is heard
    return master(a + y, path, top=s.get("top", .66)), a, y                     # "top" = lower ceiling when the encoder overshoots on a drop
