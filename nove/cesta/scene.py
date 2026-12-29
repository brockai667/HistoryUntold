"""World outside the car: a street that repeats after L metres, put together from parts named in the episode file ("world": [["part", {...}], ...]).
The car covers exactly L in 14 s, so frame(t + 14) == frame(t). Parts far away live in sky.py, the drawing itself in draw.py."""
import math, numpy as np, cv2
import sky, flora
from draw import *
HW, HH, CX, HZ, F = 560, 992, 280.0, 446.0, 700.0       # half-size render (final is cropped from 1120x1984)
DUR = 14.0; W1 = 2 * math.pi / DUR

def sm(a, b, x): q = np.clip((x - a) / (b - a), 0, 1); return q * q * (3 - 2 * q)

class World:
    def __init__(s, ep):
        s.ep = ep; rng = s.rng = np.random.default_rng(ep["seed"]); s.DUR = DUR; s.v = ep.get("speed", 17.0)
        # where the car is at time t: even speed, or a slow-down given as [[time, share of the speed], ...]
        q = np.linspace(0, DUR, 5601); k = np.ones(5600)
        if ep.get("pace"):
            p = np.array(ep["pace"], float); k = np.interp(q[:-1], p[:, 0], p[:, 1], period=DUR); g = np.exp(-.5 * ((np.arange(5600) - 2800) / 400. / .45) ** 2); k = np.maximum(np.fft.irfft(np.fft.rfft(k) * np.fft.rfft(np.fft.ifftshift(g / g.sum())), 5600), 0)
        s.tq = q; s.kq = np.append(k, k[0]); s.pq = np.append(0, np.cumsum(k)) * DUR / 5600 * s.v; s.L = float(s.pq[-1]) if s.v > 0 else float(ep.get("length", 160.)); s.dir = -1. if ep.get("rear") else 1.
        s.lamp = np.array(ep.get("lamp", [1.0, .36, .075]), np.float64); s.Rc = ep.get("coc", 7.0)
        s.sky = np.array(ep.get("sky", [.0115, .0095, .0125]), np.float64); s.amb0 = np.array(ep.get("amb", s.sky), np.float64)
        s.fog = ep.get("fog", 1 / 210.); s.fogc = np.array(ep.get("fogc", [.030, .021, .020]), np.float64); s.snow = float(ep.get("snow", 0.)); s.tun = 0.; s.boun = .075
        s.Xc, s.Yc = ep.get("lane", 1.95), ep.get("eye", 1.25); s.yaw0 = math.radians(ep.get("look", 0.)); s.back = ep.get("back", 14. if abs(s.yaw0) < .3 else 95.)
        s.bend = ep.get("bend", [[5.5, 1, 1.1], [1.6, 2, .4]]); s.rise = ep.get("rise", [])
        c = ep.get("cover"); s.cover = tuple(c) if c else None; s.br = (s.z(c[0]), s.z(c[1])) if c else (-9., -8.); s.mark = 1; s.edge = 3.75; s.half = 4.; s.cross = 0.
        s.quads = []; s.mat = []; s.obj = []; s.T = []; s.ld = []; s.ls = []; s.sp = []; s.cd = []; s.wr = []; s.lv = []; s.sw = [None]; s.em = []; s.onc = []; s.ahead = []; s.dynf = []; s.fl = None
        s.o(1., .47, .14)                                                                # object 0 = colour of the light that bounces in a tunnel
        # noise tile for the wet road: periodic in Z
        a = rng.normal(size=(1536, 192)).astype(np.float32); b = rng.normal(size=(1536, 192)).astype(np.float32)
        def g(n, sz, sx):
            fz = np.fft.fftfreq(1536)[:, None]; fx = np.fft.fftfreq(192)[None]; k = np.exp(-2 * np.pi ** 2 * ((fz * sz) ** 2 + (fx * sx) ** 2))
            r = np.real(np.fft.ifft2(np.fft.fft2(n) * k)); return r / r.std()
        p = g(a, 9, 3.5) * .8 + g(b, 2.5, 1.5) * .45; p = np.clip(.5 + .45 * p, 0, 1)
        s.NT = np.stack([p, g(b, 2.0, 1.6), g(a, 1.6, 2.2)], -1).astype(np.float32)
        s.AT = None; s.pan = sky.Sky(ep, s.sky, s.fogc); s._pt = None
        for w in ep["world"]: getattr(s, w[0])(**(w[1] if len(w) > 1 else {}))
        for c in ep.get("cars", []): s.onc.append(list(c))                               # [x, place on the lap 0..1, own laps per 14 s (-1 = comes towards us, 0 = parked), kind, light, warm]
        for c in ep.get("ahead", []): s.ahead.append(list(c))                            # [x, gap in metres, kind]
        if ep.get("flakes"): s.snowfall(**ep["flakes"])
        s.Q = np.array(s.quads, np.float64).reshape(-1, 4, 3); s.M = np.array(s.mat, np.int64); s.O = np.array(s.obj, np.int64); s.nstat = len(s.Q); s.T = [list(t) + [0.] * (12 - len(t)) for t in s.T]
        s.cd = np.array(s.cd, np.float64).reshape(-1, 10); s.wr = np.array(s.wr, np.float64).reshape(-1, 11); w = []
        if ep.get("sea"):
            r = np.random.default_rng(ep["seed"] + 9); st = ep.get("waves", 1.)
            if st < 0:                                                                 # a sea of fog: a few long swells, marked by the minus sign
                for lam, am, n in ((260., .50, 4), (130., .32, 5), (70., .18, 5)):
                    for _ in range(n): th = r.uniform(0, math.pi); k = 2 * math.pi / (lam * r.uniform(.75, 1.35)); w.append([k * math.sin(th), round(k * math.cos(th) * s.L / 2 / math.pi) * 2 * math.pi / s.L, r.uniform(0, 6.28), am * st, 0.])
            for lam, am, n in () if st < 0 else ((9., .030, 5), (4., .045, 7), (1.9, .055, 8), (.9, .050, 7)):
                for _ in range(n): th = r.normal() * .75 + ep.get("wave_dir", 2.6); k = 2 * math.pi / (lam * r.uniform(.7, 1.4)); kz = round(k * math.cos(th) * s.L / 2 / math.pi) * 2 * math.pi / s.L; w.append([k * math.sin(th), kz, r.uniform(0, 6.28), am * st, max(1, round(math.sqrt(9.81 * k) / W1)) * W1])
        s.WV = np.array(w).reshape(-1, 5)
    # ---- time and place
    def z(s, t): return s.dir * (np.interp(np.asarray(t) % DUR, s.tq, s.pq) + np.floor(np.asarray(t) / DUR) * s.L) if s.v > 0 else np.asarray(t) * 0.
    def vel(s, t): return s.v * float(np.interp(t % DUR, s.tq, s.kq))
    def o(s, *p): s.T.append(list(p) + [0.] * (12 - len(p))); return len(s.T) - 1
    def grp(s, f): s.sw.append(f); return len(s.sw) - 1                                  # f(t, distance ahead) -> brightness (n,) or colour (n, 3)
    def gain(s, g, t, z):
        k = np.ones((len(z), 3))
        for i in np.unique(g):
            if i > 0: q = np.asarray(s.sw[int(i)](t % DUR, z[g == i])); k[g == i] = q if q.ndim == 2 else q[..., None] * np.ones(3)
        return k
    def q(s, m, o, a, b, c, d): s.quads.append((a, b, c, d)); s.mat.append(m); s.obj.append(o)
    def wallX(s, m, o, X, y0, y1, za, zb, step=7.):
        n = max(1, int(math.ceil((zb - za) / step))); e = np.linspace(za, zb, n + 1)
        for a, b in zip(e[:-1], e[1:]): s.q(m, o, (X, y0, a), (X, y0, b), (X, y1, b), (X, y1, a))
    def flat(s, m, o, Y, x0, x1, za, zb, step=7.):
        n = max(1, int(math.ceil((zb - za) / step))); e = np.linspace(za, zb, n + 1)
        for a, b in zip(e[:-1], e[1:]): s.q(m, o, (x0, Y, a), (x1, Y, a), (x1, Y, b), (x0, Y, b))
    def front(s, m, o, Z, x0, x1, y0, y1): s.q(m, o, (x0, y0, Z), (x1, y0, Z), (x1, y1, Z), (x0, y1, Z))
    def box(s, m, o, x0, x1, y0, y1, z0, z1):
        s.front(m, o, z0, x0, x1, y0, y1); s.front(m, o, z1, x0, x1, y0, y1)
        for X in (x0, x1): s.q(m, o, (X, y0, z0), (X, y0, z1), (X, y1, z1), (X, y1, z0))
        s.q(m, o, (x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1))
    # ---- vehicles
    def car(s, X, Z, c, d=1, van=False):
        """d=+1: we see its back (same direction), quads relative to world Z"""
        o = s.o(*c); h = 1.25 if van else .92; l = 4.4; w = .88; z0, z1 = Z - l / 2, Z + l / 2
        s.box(CAR, o, X - w, X + w, .28, h, z0, z1); t = 2.0 if van else 1.46; a0, a1 = (z0 + .1, z1 - 1.1) if d > 0 else (z0 + 1.1, z1 - .1)
        i0, i1 = (.15, .7) if d > 0 else (.7, .15)
        R = []                                                                       # cabin in rings, the last ones round off the roof edge
        for u, ins in ((0., .05), (.66, .15), (.87, .22), (.97, .34), (1., .50)):
            y = h + (t - h) * u; R.append([(X - w + ins, y, a0 + i0 * u), (X + w - ins, y, a0 + i0 * u), (X + w - ins, y, a1 - i1 * u), (X - w + ins, y, a1 - i1 * u)])
        for A, B in zip(R[:-1], R[1:]):
            for k in range(4): s.q(GLASS, o, A[k], A[(k + 1) % 4], B[(k + 1) % 4], B[k])
        s.q(CAR, o, *R[-1]); s.box(DARK, o, X - w + .05, X + w - .05, .02, .3, z0 + .3, z1 - .3)
    def veh(s, kind, X, zz, d, I, warm, B, P, col=None):
        """one vehicle whose near end is zz metres in front of us; d=+1 we see its back, -1 its front; B = brake light"""
        sp, ls, ld, lv = P; r = lambda *a: sp.append(list(a)); red = (1., .045, .03)
        if kind in ("car", "van"):
            s.car(X, zz + 2.2, col or ((.06, .06, .07) if d < 0 else (.05, .05, .055)), d, kind == "van"); w, y = .67, .74; y = .78 if d > 0 else .68; hb = 1.42 if kind == "car" else 1.95
        elif kind in ("truck", "plough"):
            o = s.o(*(col or (.30, .30, .31))); w, y = 1.02, .95; hb = 3.6
            if d > 0:
                s.box(CAR, o, X - 1.25, X + 1.25, 1.1, 3.95, zz, zz + 12.5); k = s.o(.03, .03, .03); s.front(CAR, k, zz - .02, X - .02, X + .02, 1.15, 3.9); s.box(DARK, k, X - 1.2, X + 1.2, .35, 1.1, zz + .15, zz + 12.)
                for dx in (-1.17, 1.17): r(X + dx, 3.88, zz - .05, .55 * I, .05 * I, .03 * I, .05, 2); [r(X + dx * 1.08, 1.25, zz + q, .60 * I, .26 * I, .03 * I, .05, 0) for q in np.arange(1.2, 12.2, 2.2)]
            else:
                s.box(CAR, o, X - 1.25, X + 1.25, .5, 3.3, zz, zz + 2.2); s.front(GLASS, o, zz - .02, X - 1.1, X + 1.1, 1.75, 2.8); s.box(CAR, o, X - 1.27, X + 1.27, 1.1, 3.95, zz + 2.6, zz + 13.)
                for dx in (-1.1, -.55, 0., .55, 1.1): r(X + dx, 3.42, zz - .05, .85 * I, .62 * I, .30 * I, .05, 0)
        elif kind == "bus":
            w, y = 1.05, .92; hb = 2.9; o = s.o(.10, .10, .11, 1.45, .86, -(zz + s.z0now) if False else -zz, 1.25, 2.55, 1.0, .86, .95 * I, 0); s.box(TRAIN, o, X - 1.27, X + 1.27, .45, 3.1, zz, zz + 11.5); s.front(CAR, s.o(.16, .035, .03), zz - .015, X - 1.27, X + 1.27, .45, 3.1); [s.front(EMIT, s.o(q * I, q * .80 * I, q * .52 * I), zz - .03, X - 1.0, X + 1.0, a, b) for q, a, b in ((.20, 1.62, 1.86), (.30, 1.86, 2.10), (.40, 2.10, 2.32), (.50, 2.32, 2.46))]; k = s.o(1.15 * I, .95 * I, .64 * I); [s.front(EMIT, k, zz - .035, X + q - .17, X + q + .17, 2.33, 2.42) for q in (-.52, .52)]; k = s.o(.035 * I, .029 * I, .022 * I); [s.front(EMIT, k, zz - .035, X + q - .18, X + q + .18, 1.62, 1.92) for q in (-.74, -.27, .27, .74)]; [s.front(EMIT, k, zz - .036, X + q - .02, X + q + .02, 1.62, 2.46) for q in (-.42, .46)]; k = s.o(1.1 * I, .50 * I, .08 * I); s.front(EMIT, k, zz - .03, X - .55, X + .55, 2.66, 2.92); s.box(DARK, s.o(0), X - 1.2, X + 1.2, .2, .45, zz + .1, zz + 11.4)
            ls.append([X, 2., zz - .1, 1.6 * I, 1.25 * I, .8 * I, .9]); ld.append([X, 1.9, zz - .7, 2.2 * I, 1.7 * I, 1.1 * I, 9.]); r(X, 2., zz - .06, .10 * I, .08 * I, .05 * I, .7, 0)
        if d > 0:
            for dx in (-w, w):
                q = (.95 + 1.5 * B) * I; r(X + dx, y, zz - .05, red[0] * q, red[1] * q, red[2] * q, .11, 2); ls.append([X + dx, y, zz - .1, 5.0 * q, .22 * q, .14 * q, .15]); qq = q * (.12 if kind in ("truck", "plough") else .5); ld.append([X + dx, .35, zz - 1.1, qq, .04 * qq, .022 * qq, 7.])
            if B > 0: r(X, hb, zz + .3, 1.2 * B * I, .05 * B * I, .03 * B * I, .12, 2)
            r(X, .62, zz - .05, .03, .028, .022, .06, 3); lv.append([X, y, zz - .1, 3.2 * I * (1 + B), .14 * I, .09 * I, 0])
        elif I > 0:
            c = np.array([1., .80, .52]) if warm else np.array([.86, .94, 1.0])
            for dx in (-w + .01, w - .01): r(X + dx, y, zz - .05, *(c * 6.5 * I), .10, 4); ls.append([X + dx, y, zz - .1, *(c * 6 * I), .12]); lv.append([X + dx, y, zz - .1, *(c * 9. * I), 2])
            ld.append([X, .7, zz - 3., *(c * 2.2 * I), 11.])
        if kind == "plough":                                                             # amber lamp that turns on the roof, 14 turns per lap
            k = np.array([1., .42, .04]); sw = getattr(s, "tnow", 0.) % DUR; e = [max(0., math.cos(2 * math.pi * (14 * sw / DUR + p))) ** 3 for p in (0., .5)]; g = .15 + 1.6 * max(e)
            for dx, q in ((-.75, e[0]), (.75, e[1])): r(X + dx, 4.15, zz + 1., *(k * (.2 + 2.6 * q) * I), .16, 0)
            ld.append([X, 4.6, zz - 1.5, *(k * 26 * g * I), 30.]); ls.append([X, 4.1, zz, *(k * 7 * g * I), .3]); lv.append([X, 4.2, zz, *(k * 26 * g * I), 0])
    def brake(s, t):
        b = s.ep.get("brake", []); t = t % DUR; return max([float(np.clip((t - a) / .12, 0, 1) * np.clip((e - t) / .15, 0, 1)) for a, e in b] + [0.])
    def cars_dyn(s, t):
        n0 = len(s.T); keep = (s.quads, s.mat, s.obj); s.quads, s.mat, s.obj = [], [], []; sp, ls, ld, lv = P = [], [], [], []; z0 = float(s.z(t)); tt = t % DUR; s.tnow = t
        for k, (X, gap, kind) in enumerate(s.ahead):
            zz = gap * (1 - .45 * (1 - s.vel(t) / s.v) if s.v else 1.) + (2.2 * math.sin(W1 * t + 2.2 + k) + .8 * math.sin(2 * W1 * t + k)) * min(1., gap / 24.); X = X + .12 * math.sin(W1 * 2 * t + k); s.veh(kind, X, zz, 1 if s.dir > 0 else -1, 1. if s.dir > 0 else .8, k % 2, s.brake(t - .25 * (1 - k)), P, (.2, .2, .2) if k else None)
        for ev in s.ep.get("moves", []):                                                  # {"kind","t0","t1","path":[[t, x, z], ...],"face":1,"fade":2.6}
            q = (tt - ev["t0"]) % DUR
            if q < ev["t1"] - ev["t0"]:
                p = np.array(ev["path"], float); u = q + ev["t0"]; i = np.clip(np.searchsorted(p[:, 0], u) - 1, 0, len(p) - 2); f = np.clip((u - p[i, 0]) / (p[i + 1, 0] - p[i, 0]), 0, 1); X = float(p[i, 1] + (p[i + 1, 1] - p[i, 1]) * (f * f * (3 - 2 * f))); Z = float(np.interp(u, p[:, 0], p[:, 2])) if len(p) < 4 else float(_mono(p[:, 0], p[:, 2], u)); fd = ev.get("fade", 2.6)
                vis = float(np.clip((ev["t1"] - .4 - u) / fd, 0, 1) if fd > 0 else 1.) * float(np.clip((u - ev["t0"]) / ev.get("in", 1e-3), 0, 1)); s.veh(ev.get("kind", "car"), X, Z, ev.get("face", 1), vis * ev.get("I", 1.), ev.get("warm", 0), s.brake(t) if ev.get("brakes") else 0., P)
        for X, Zf, n, kind, I, warm in s.onc:
            zz = (Zf * s.L + n * s.L * t / DUR - z0 + s.back) % s.L - s.back; d = 1 if (n * s.L - s.dir * s.L) >= 0 else -1; d = -1 if n * s.dir < 0 and s.dir > 0 else (1 if s.dir > 0 else (1 if n > -1 else -1)); f = float(np.clip((s.L - s.back - zz) / 60, 0, 1)) * I
            s.veh(kind, X, zz, d, f if n else 0., warm, 0., P)
        for f in s.dynf: f(t, z0, P)
        Q = np.array(s.quads, np.float64).reshape(-1, 4, 3); M = np.array(s.mat, np.int64); O = np.array(s.obj, np.int64); s.quads, s.mat, s.obj = keep; T = np.array([list(x) + [0.] * (12 - len(x)) for x in s.T], np.float64); del s.T[n0:]
        for o, g, Z in s.em: T[o, :3] *= s.gain(np.array([g]), t, np.array([(Z - z0 + s.back) % s.L - s.back]))[0]
        return Q, M, O, T, sp, ls, ld, lv
    # ---- light and small things along the road
    def lampY(s, X, Z, side, arm=2.6, h=8.2, I=1.0, col=None, g=0, pole=True):
        c = s.lamp if col is None else np.array(col); o = s.o(0)
        if pole: s.box(DARK, o, X - .09, X + .09, 0, h, Z - .09, Z + .09)
        xl = X - side * arm
        if pole: s.box(DARK, o, min(X, xl), max(X, xl), h - .05, h + .08, Z - .05, Z + .05)
        s.ld.append([xl, h, Z, *(c * 24 * I), 34., g]); s.ls.append([xl, h, Z, *(c * 9 * I), .25, g]); s.sp.append([xl, h, Z, *(c * 2.3 * I), .22, 0, g]); s.lv.append([xl, h, Z, *(c * 24 * I), 1, g])
    def tree(s, X, Z, R, H, Yc, trunk=True):
        o = s.o(X, Yc, Z, R, H, s.rng.random() * 50); s.front(TREE, o, Z, X - R, X + R, Yc - H, Yc + H)
        p = s.o(0)
        if trunk: s.box(DARK, p, X - .13, X + .13, 0, Yc - H * .3, Z - .1, Z + .1)
    def card(s, kind, X, Z, h, y=0., tone=1., wide=None):
        if s.AT is None: s.AT = flora.atlas(s.ep["seed"] + 21, s.ep.get("tree_snow", .28 if s.snow else 0.))
        k = flora.KIND[kind]; s.cd.append([X, y, Z, (h * flora.CW / flora.CH if wide is None else wide), h, k[s.rng.integers(len(k))], s.rng.integers(2), tone, s.ep.get("needle", 1.) if kind in ("fir", "slim", "pine", "round") else 1., 0])
    def belt(s, side=1, x0=8., x1=14., n=30, kind="fir", h0=6., h1=11., y=0., z0=0., z1=1., skip=None, tone=1.):
        """a strip of trees between x0 and x1 metres from the middle of the road; n per lap; skip = [[from, to], ...] shares of the lap"""
        kinds = kind if isinstance(kind, list) else [kind]; r = s.rng
        for sd in ((-1, 1) if side == 0 else (side,)):
            for i in range(n):
                u = z0 + (z1 - z0) * (i + r.uniform(.1, .9)) / n
                if skip and any(a < u < b for a, b in skip): continue
                k = kinds[r.integers(len(kinds))]; h = r.uniform(h0, h1); x = max(x0 + (x1 - x0) * r.random(), s.half + .4 + dict(fir=.44, slim=.30, pine=.30, round=.36, bush=.40).get(k, 0.) * h * flora.CW / flora.CH)      # low branches never reach over the road
                s.card(k, sd * x, u * s.L, h, y, tone * r.uniform(.8, 1.2))
    def road(s, half=4.4, verge=48., land=(.034, .031, .021), rough=.35, mark=1, edge=None, kerb=0., drop=.04, furrow=0., wide_l=None, step=5., snowland=(.42, .45, .50)):
        """asphalt and open ground on both sides"""
        o = s.o(0); s.flat(ROAD, o, 0, -half, half, 0, s.L, step); s.half = half; s.mark = mark; s.edge = half - .55 if edge is None else edge; c = snowland if s.snow else land; g = s.o(*c, rough, furrow)
        for sd in (-1, 1):
            v = verge if sd > 0 or wide_l is None else wide_l
            if v <= half: continue
            x = [half, half + 1.6, half + 5., half + 14., v]; y = [kerb if kerb else 0., -drop if not kerb else kerb, -drop * 4, -drop * 6, -drop * 6]
            if kerb: s.wallX(WALK, o, sd * half, 0, kerb, 0, s.L, 6.); y = [kerb] * 5
            for a in range(4):
                if x[a + 1] <= x[a]: continue
                for za in np.arange(0, s.L - .01, 8.): zb = min(za + 8., s.L); s.q(LAND, g, (sd * x[a], y[a], za), (sd * x[a + 1], y[a + 1], za), (sd * x[a + 1], y[a + 1], zb), (sd * x[a], y[a], zb))
    def grass(s, side=0, x=5.4, n=150, h=.6, spread=1.8, tone=1.):
        for sd in ((-1, 1) if side == 0 else (side,)):
            for i in range(n): s.card("grass", sd * (x + s.rng.random() ** 1.5 * spread), (i + s.rng.random()) / n * s.L, h * s.rng.uniform(.5, 1.3), -.05, tone, h * 1.4)
    def posts(s, step=25., x=5.1, side=0, I=1., col=(.95, .97, 1.), h=.95):
        """white posts whose reflectors shine back at us"""
        n = round(s.L / step); p = s.o(.55, .55, .55)
        for sd in ((-1, 1) if side == 0 else (side,)):
            for i in range(n): Z = (i + .5) * s.L / n; s.box(STEEL, p, sd * x - .05, sd * x + .05, 0, h, Z - .04, Z + .04); s.sp.append([sd * x, h * .84, Z - .06, *(np.array(col) * 1.5 * I), .055, 5, 0])
    def eyes(s, step=9., x=0., I=1., col=(.95, 1., .92)):
        """glass studs in the middle line"""
        n = round(s.L / step)
        for i in range(n): s.sp.append([x, .03, (i + .5) * s.L / n, *(np.array(col) * 1.1 * I), .035, 5, 0])
    def snowpoles(s, step=20., x=5.4, h=2.6, side=0):
        n = round(s.L / step); a = s.o(.60, .16, .02); b = s.o(.02, .02, .02)
        for sd in ((-1, 1) if side == 0 else (side,)):
            for i in range(n):
                Z = (i + (.3 if sd > 0 else .75)) * s.L / n; k = 5
                for j in range(k): s.box(STEEL, a if j % 2 == 0 else b, sd * x - .045, sd * x + .045, h * j / k, h * (j + 1) / k, Z - .045, Z + .045)
                s.sp.append([sd * x, h * .92, Z - .06, 1.3, .55, .12, .055, 5, 0])
    def rail(s, x=6.3, side=0, tone=.30, z0=0., z1=1.):
        for sd in ((-1, 1) if side == 0 else (side,)):
            s.wallX(CAR, s.o(tone, tone, tone * 1.05), sd * x, .42, .74, z0 * s.L, z1 * s.L, 6.); o = s.o(0)
            if s.snow: s.flat(SNOW, o, .76, *sorted((sd * (x - .08), sd * (x + .12))), z0 * s.L, z1 * s.L, 6.)
            for Z in np.arange(z0 * s.L + 1, z1 * s.L, 4.): s.box(DARK, o, *sorted((sd * (x + .05), sd * (x + .17))), 0, .72, Z, Z + .1)
    def lamps(s, step=30., x=6.4, side=1, h=8.2, arm=2.4, I=1., col=None, z0=0., z1=1., off=.5, g=0, only=None):
        a, b = z0 * s.L, z1 * s.L; n = max(1, round((b - a) / step))
        for sd in ((-1, 1) if side == 0 else (side,)):
            for i in range(n):
                if only and i not in only: continue
                s.lampY(sd * x, a + (i + (off if sd > 0 or side != 0 else (off + .5) % 1)) * (b - a) / n, sd, arm=arm, h=h, I=I, col=col, g=g)
    def wake(s, **k):
        """street lamps that sleep and light up one after another when somebody comes"""
        a, b = k.pop("near", 74.), k.pop("far", 92.); lo = k.pop("dim", .035); g = s.grp(lambda t, z: lo + (1 - lo) * sm(b, a, z)); s.lamps(g=g, **k)
    def wires(s, x=9., h=8., step=42., n=3, tone=.012, arm=1.1):
        k = max(1, round(s.L / step)); p = s.o(.06, .05, .04)
        for i in range(k):
            Z = (i + .5) * s.L / k; Zn = Z + s.L / k; s.box(DARK, p, x - .11, x + .11, 0, h + .5, Z - .11, Z + .11); s.box(DARK, p, x - arm, x + arm, h - .05, h + .07, Z - .06, Z + .06)
            for j in range(n):
                X = x + (j - (n - 1) / 2) * 2 * arm / max(1, n - 1); q = np.linspace(0, 1, 9); Y = h + .12 - 4 * .9 * q * (1 - q)
                for a in range(8): s.wr.append([X, Y[a], Z + (Zn - Z) * q[a], X, Y[a + 1], Z + (Zn - Z) * q[a + 1], .018, tone, tone, tone * 1.1, .9])
    def bank(s, side=0, x=4.6, h=1.6, w=2.6, var=.35, z0=0., z1=1.):
        """snow thrown aside by the plough"""
        n = int(s.L * (z1 - z0) / .8); r = s.rng; G = np.exp(-.5 * (np.arange(-12, 13) / 2.2) ** 2); G2 = np.exp(-.5 * (np.arange(-12, 13) / 5.) ** 2)
        for sd in ((-1, 1) if side == 0 else (side,)):
            sf = lambda K: np.convolve(np.tile(r.normal(size=n), 3), K / np.sqrt((K ** 2).sum()), "same")[n:2 * n]; a = 1 + var * (.55 * sf(G) + .5 * sf(G2)); b = .13 * sf(G); c = .06 * sf(G); d = .06 * sf(G)
            R = [[(sd * (x + b[i] * .5), 0.), (sd * (x + .22 + b[i]), h * (.34 + c[i])), (sd * (x + .50 + b[i]), h * (.62 + d[i]) * a[i]), (sd * (x + .90 + b[i]), h * (.88 + c[i]) * a[i]), (sd * (x + 1.4 + b[i] * .6), h * a[i]), (sd * (x + w), h * .86 * a[i]), (sd * (x + w * 1.9), h * .55)] for i in range(n)]; zs = np.linspace(z0 * s.L, z1 * s.L, n + 1); o = s.o(1., h * 1.05, sd)
            for i in range(n):
                A, B = R[i], R[(i + 1) % n]
                for j in range(6): s.q(SNOW, o, (*A[j], zs[i]), (*A[j + 1], zs[i]), (*B[j + 1], zs[i + 1]), (*B[j], zs[i + 1]))
    def cliff(s, side=1, x=7., h=14., lean=.35, col=(.20, .17, .14), z0=0., z1=1.):
        o = s.o(*col); n = max(3, int(s.L * (z1 - z0) / 4.)); r = s.rng; m = 5; D_ = np.stack([np.convolve(np.tile(r.normal(size=n), 3), [.25, .5, .25], "same")[n:2 * n] for _ in range(m + 1)], 1); zs = np.linspace(z0 * s.L, z1 * s.L, n + 1)
        P = lambda i, j: (side * (x + lean * h * (j / m) ** 1.3 + D_[i % n, j] * .9 * min(1, j)), h * j / m * (1 + .10 * D_[i % n, m - j]), zs[i])
        for i in range(n):
            for j in range(m): s.q(ROCK, o, P(i, j), (*P(i + 1, j)[:2], zs[i + 1]), (*P(i + 1, j + 1)[:2], zs[i + 1]), P(i, j + 1))
    def wall(s, side=-1, x=5.4, h=.8, col=(.22, .20, .17), th=.45, z0=0., z1=1.):
        o = s.o(*col); a, b = z0 * s.L, z1 * s.L; s.wallX(ROCK, o, side * x, 0, h, a, b, 5.); s.flat(SNOW if s.snow else ROOF, o, h, *sorted((side * x, side * (x + th))), a, b, 5.)
    # ---- buildings
    def house(s, side, x, z0, z1, H=5.4, rise=2.6, col=(.34, .30, .24), lit=.26, gable=False, deep=8., door=True, shop=0., roof=(.10, .055, .04), cw=2.6):
        r = s.rng; X = side * x; B = side * (x + deep); sg = [(1, .75, .4), (.95, .95, 1), (.1, .95, .5), (.3, .6, 1.)][r.integers(4)]; o = s.o(*col, 2.6, cw * r.uniform(.9, 1.15), r.uniform(0, 90), shop, *sg, lit, 3.3 if shop else .5); t = s.o(*(np.array(roof) * r.uniform(.8, 1.2))); a, b = sorted((X, B))
        s.wallX(FACADE, o, X, 0, H, z0, z1, 6.); s.front(FACADE, o, z0, a, b, 0, H); s.front(FACADE, o, z1, a, b, 0, H)
        if gable:
            zm = (z0 + z1) / 2; s.q(FACADE, o, (X, H, z0), (X, H, z1), (X, H + rise, zm), (X, H + rise, zm))
            for za, zb in ((z0 - .3, zm), (z1 + .3, zm)): s.q(ROOF, t, (X - side * .4, H - .15, za), (B, H - .15, za), (B, H + rise, zb), (X - side * .4, H + rise, zb))
        else:
            xm = (X + B) / 2; s.q(ROOF, t, (X - side * .45, H - .2, z0 - .25), (X - side * .45, H - .2, z1 + .25), (xm, H + rise, z1 + .25), (xm, H + rise, z0 - .25)); s.q(ROOF, t, (B, H - .2, z0 - .25), (B, H - .2, z1 + .25), (xm, H + rise, z1 + .25), (xm, H + rise, z0 - .25))
            for Z in (z0, z1): s.q(FACADE, o, (X, H, Z), (B, H, Z), (xm, H + rise, Z), (xm, H + rise, Z))
            c = r.uniform(z0 + 1, z1 - 1); s.box(CONC, o, xm - .3 - side * 1.2, xm + .3 - side * 1.2, H + rise * .5, H + rise + .7, c - .3, c + .3)
        if shop:
            for zc in np.arange(z0 + 2, z1 - 1, 5.): cc = np.array([1, .74, .48]) * r.uniform(.5, 1.); s.ld.append([X - side * 1., 2., zc, *(cc * 1.6), 9., 0]); s.ls.append([X - side * .3, 2., zc, *(cc * 1.3), 1., 0])
        elif door and r.random() < .5: zc = r.uniform(z0 + 1, z1 - 1); cc = np.array([1., .62, .28]); s.sp.append([X - side * .25, 2.35, zc, *(cc * 1.2), .10, 0, 0]); s.ld.append([X - side * .5, 2.35, zc, *(cc * 4.5), 9., 0]); s.ls.append([X - side * .3, 2.35, zc, *(cc * 2.4), .15, 0]); s.lv.append([X - side * .5, 2.35, zc, *(cc * 3.), 0, 0])
    def village(s, x=6.2, half=4.0, lit=.26, skip=((0., 0.),), shop=.12, hmin=4.6, hmax=7.6, gap=.35, cols=None, side=0, lampstep=0., lamph=4.6, z0=0., z1=1.):
        """rows of old houses close to the road"""
        r = s.rng; o = s.o(0); C_ = cols or [[.42, .36, .27], [.36, .30, .22], [.46, .42, .36], [.40, .25, .18], [.30, .31, .32], [.44, .38, .22]]
        for sd in ((-1, 1) if side == 0 else (side,)):
            s.flat(WALK, o, .12, *sorted((sd * half, sd * (x + 9))), z0 * s.L, z1 * s.L, 6.); s.wallX(WALK, o, sd * half, 0, .12, z0 * s.L, z1 * s.L, 6.); z = z0 * s.L + r.uniform(0, 3)
            while z < z1 * s.L - 7:
                w = r.uniform(7.5, 14.); z1_ = min(z + w, z1 * s.L - .2); u0, u1 = z / s.L, z1_ / s.L
                k = next((b for a, b in skip if u1 > a and u0 < b), None)
                if k: z = k * s.L + .1; continue
                s.house(sd, x + r.uniform(0, 1.3), z, z1_, r.uniform(hmin, hmax), r.uniform(2., 3.4), np.array(C_[r.integers(len(C_))]) * r.uniform(.8, 1.1), lit, r.random() < .32, shop=.9 if r.random() < shop else 0.); z = z1_ + (r.uniform(1.5, 5.) if r.random() < gap else .1)
    def church(s, X=-15., Z=60., h=19., I=1., col=(1., .72, .40), clock=True, flip=False):
        """tower with a clock and a nave behind it; flip = the nave stands on the far side, away from the road"""
        o = s.o(.46, .42, .35, 9., 99., 1., 0, 0, 0, 0, 0, 90.); t = s.o(.07, .075, .07); w = 2.6; s.box(CONC, o, X - w, X + w, 0, h, Z - w, Z + w); m = -1. if flip else 1.; s.box(CONC, o, *sorted((X + m * (.3 - w), X + m * 9)), 0, 7.5, Z + w, Z + 16)
        for a, b in (((-w - .3, -w - .3), (w + .3, -w - .3)), ((w + .3, -w - .3), (w + .3, w + .3)), ((w + .3, w + .3), (-w - .3, w + .3)), ((-w - .3, w + .3), (-w - .3, -w - .3))): s.q(ROOF, t, (X + a[0], h, Z + a[1]), (X + b[0], h, Z + b[1]), (X, h + 10.5, Z), (X, h + 10.5, Z))
        s.q(ROOF, t, (X - m * w, 7.3, Z + w), (X - m * w, 7.3, Z + 16), (X + m * 3, 11.5, Z + 16), (X + m * 3, 11.5, Z + w)); c = np.array(col) * I
        for dx, dz in ((-1.5, -5.5), (4.5, -5.), (-6., 0.), (6.5, 3.)): s.ld.append([X + m * dx, .6, Z + dz, *(c * 34), 24., 0])
        if clock:                                                            # lit face with dark hands, one o'clock
            y = h - 3.; z = Z - w - .12; e = s.o(*(np.array([1., .86, .58]) * .60 * I)); k = s.o(0); P = lambda u, r, q=0.: (X + r * math.sin(u) + q * math.cos(u), y + r * math.cos(u) - q * math.sin(u), z - .04)
            for i in range(8): s.q(EMIT, e, (X, y, z), *[(X + .72 * math.sin(math.pi * j / 8), y + .72 * math.cos(math.pi * j / 8), z) for j in (2 * i, 2 * i + 1, 2 * i + 2)])
            for u, r0, r1, q in ((0., -.12, .56, .045), (math.pi / 6, -.12, .38, .060), *((math.pi / 2 * i, .58, .69, .035) for i in range(4))): s.q(DARK, k, P(u, r0, -q), P(u, r0, q), P(u, r1, q), P(u, r1, -q))
        s.lv.append([X, 6., Z - 4., *(c * 22), 0, 0])
    def gate(s, depth=6., hw=3.7, h=10.5, lean=1.9, col=(.40, .33, .25), lamp=(1., .62, .28), I=1.):
        """a tower over the road with an arched passage: the place where the rain stops for a moment"""
        b0, b1 = s.br; o = s.o(*col); y = lambda x: 3.1 + lean * math.sqrt(max(0., 1 - (x / hw) ** 2)); X = np.linspace(-hw, hw, 13); t = s.o(.09, .05, .04)
        for Z in (b0, b1):
            for a, b in zip(X[:-1], X[1:]): s.q(ROCK, o, (a, y(a), Z), (b, y(b), Z), (b, h, Z), (a, h, Z))
            for sd in (-1, 1): s.front(ROCK, o, Z, *sorted((sd * hw, sd * (hw + 6.5))), 0, h)
            for x in (-1.6, 1.6): k = s.o(.9 * I, .55 * I, .24 * I); s.front(EMIT, k, Z + (-.03 if Z == b0 else .03), x - .32, x + .32, 7.3, 8.6)
        for za in np.arange(b0, b1 - .05, 1.5):
            zb = min(za + 1.5, b1)
            for a, b in zip(X[:-1], X[1:]): s.q(ROCK, o, (a, y(a), za), (b, y(b), za), (b, y(b), zb), (a, y(a), zb))
            for sd in (-1, 1): s.q(ROCK, o, (sd * hw, 0, za), (sd * hw, 0, zb), (sd * hw, 3.1, zb), (sd * hw, 3.1, za))
        for sd in (-1, 1): s.wallX(ROCK, o, sd * (hw + 6.5), 0, h, b0, b1)
        zm = (b0 + b1) / 2; e = hw + 6.9; q = [(-e, h, b0 - .5), (e, h, b0 - .5), (e, h, b1 + .5), (-e, h, b1 + .5)]; r = [(-2.5, h + 6, zm), (2.5, h + 6, zm)]; s.q(ROOF, t, q[0], q[1], r[1], r[0]); s.q(ROOF, t, q[3], q[2], r[1], r[0]); s.q(ROOF, t, q[1], q[2], r[1], r[1]); s.q(ROOF, t, q[0], q[3], r[0], r[0])
        c = np.array(lamp) * I; s.sp.append([0, 4.45, zm, *(c * 1.6), .16, 0, 0]); s.ld.append([0, 4.3, zm, *(c * 15), 14., 0]); s.ls.append([0, 4.4, zm, *(c * 5), .2, 0]); s.lv.append([0, 4.4, zm, *(c * 12), 0, 0])
        for sd in (-1, 1):
            for Z, k in ((b0 - 1.2, 1), (b1 + 1.2, 1)): s.ld.append([sd * 5.3, .5, Z, *(c * 12), 14., 0])
    def deck(s, y=5., h=1.9, wide=26., wall=8.6, col=(.72, .90, 1.), strips=True, cars=0):
        """a road bridge above us"""
        b0, b1 = s.br; o = s.o(0); s.front(CONC, o, b0, -wide, wide, y, y + h); s.front(CONC, o, b1, -wide, wide, y, y + h); s.flat(SOFFIT, o, y, -max(12, wall), max(12, wall), b0, b1, 4.)
        for sd in (-1, 1): s.wallX(CONC, o, sd * wall, 0, y, b0, b1, 4.); s.front(CONC, o, b0, *sorted((sd * wall, sd * wide)), 0, y); s.front(CONC, o, b1, *sorted((sd * wall, sd * wide)), 0, y)
        if strips:
            c = np.array(col)
            for k, X in ((.26, -5.6), (.74, 5.6)):
                Z = b0 + k * (b1 - b0); so = s.o(*(c * 3.2)); s.box(EMIT, so, X - .10, X + .10, y - .28, y - .14, Z - 1.5, Z + 1.5)
                for dz in (-1, 0, 1): s.ld.append([X, y - .4, Z + dz, *(c * 5.), 17., 0]); s.ls.append([X, y - .4, Z + dz, *(c * 1.7), .3, 0])
    def gantry(s, at=.5, hw=7.2, y=6.0, signs=((-2.2, 3.2, .02, .10, .32), (2.1, 3.0, .02, .10, .32)), white=.55, I=1.):
        """portal with lit boards"""
        Z = at * s.L; o = s.o(.18, .18, .19)
        for sd in (-1, 1): s.box(STEEL, o, sd * hw - .16, sd * hw + .16, 0, y + 1.9, Z, Z + .3)
        for Y in (y + .1, y + 1.7): s.box(STEEL, o, -hw, hw, Y, Y + .16, Z, Z + .3)
        for X in np.arange(-hw, hw, 1.6): s.wr.append([X, y + .2, Z, X + .8, y + 1.75, Z, .05, .05, .05, .055, 1.]); s.wr.append([X + .8, y + 1.75, Z, X + 1.6, y + .2, Z, .05, .05, .05, .055, 1.])
        for x, w, *c in signs: k = s.o(*(np.array(c) * I), white * I, 0, x - w / 2, w, y - .5, 2.7); s.front(SIGN, k, Z - .12, x - w / 2, x + w / 2, y - .5, y + 2.2); s.ls.append([x, y + .8, Z - .2, *(np.array(c) * 5 * I), 1.2, 0])
    def pylon(s, at=.5, hw=6.4, h=62., lean=.055, cross=10.5, I=1., col=(.80, .92, 1.), beacon=True, top=(1., .05, .04), light=True):
        """tower of a hanging bridge, lit from below"""
        Z = at * s.L; o = s.o(0); n = 8; c = np.array(col)
        for sd in (-1, 1):
            for k in range(n):
                y0, y1 = h * k / n, h * (k + 1) / n; x0, x1 = sd * (hw + 1.1 - lean * y0), sd * (hw + 1.1 - lean * y1); w0, w1 = 1.1 - .45 * k / n, 1.1 - .45 * (k + 1) / n; d = 1.5 - .5 * k / n
                for za in (Z - d, Z + d): s.q(CONC, o, (x0 - w0, y0, za), (x0 + w0, y0, za), (x1 + w1, y1, za), (x1 - w1, y1, za))
                for e in (-1, 1): s.q(CONC, o, (x0 + e * w0, y0, Z - d), (x0 + e * w0, y0, Z + d), (x1 + e * w1, y1, Z + d), (x1 + e * w1, y1, Z - d))
            if light:
                for y, k in ((1.6, 1.), (14., 1.8), (30., 1.8)): s.ld.append([sd * (hw - 1.6), y, Z - 4., *(c * 40 * I * k), 34., 0]); s.ld.append([sd * (hw - 1.6), y, Z + 4., *(c * 20 * I * k), 30., 0])
                s.lv.append([sd * (hw - .8), 6., Z - 2.2, *(c * 34 * I), 0, 0]); s.lv.append([sd * (hw - 1.4), 20., Z - 2.2, *(c * 30 * I), 0, 0])
        for y in (cross, h * .72): e = hw + 1.1 - lean * y; s.box(CONC, o, -e, e, y, y + 2., Z - 1.1, Z + 1.1)
        if beacon: g = s.grp(lambda t, z: np.ones(len(z)) * float(sm(0, .1, t % 2.) * (1 - sm(.8, 1.05, t % 2.)))); [s.sp.append([sd * (hw + 1.1 - lean * h), h + .5, Z, *(np.array(top) * 2.2), .3, 0, g]) for sd in (-1, 1)]
    def stays(s, at=.5, hw=6.4, h=60., lean=.055, n=11, reach=.46, lamps=True, col=(.80, .92, 1.), I=1., low=.42):
        """cables of that tower in a fan, small lamps where they meet the deck"""
        Z = at * s.L; c = np.array(col)
        for sd in (-1, 1):
            for e in (-1, 1):
                for k in range(n):
                    u = (k + 1) / n; y1 = h * (low + (1 - low) * u); x1 = sd * (hw + 1.1 - lean * y1); z1 = Z + e * u * reach * s.L; q = np.linspace(0, 1, 7)
                    for a in range(6): f = .06 + .30 * q[a] ** 1.5; s.wr.append([sd * hw + (x1 - sd * hw) * q[a], .9 + (y1 - .9) * q[a], z1 + (Z - z1) * q[a], sd * hw + (x1 - sd * hw) * q[a + 1], .9 + (y1 - .9) * q[a + 1], z1 + (Z - z1) * q[a + 1], .055, *(c * f * I), .95])
                    if lamps: s.sp.append([sd * hw, 1.15, z1, *(c * 1.5 * I), .09, 0, 0]); s.ls.append([sd * hw, 1.15, z1, *(c * 2.2 * I), .1, 0]); s.lv.append([sd * hw, 1.2, z1, *(c * 5 * I), 0, 0])
    def rope(s, at=.5, hw=6.4, h=44., low=3.2, step=8., col=(1., .80, .50), I=1.):
        """main cable of a suspension bridge with a chain of lamps and thin hangers"""
        c = np.array(col); n = int(s.L / step)
        for sd in (-1, 1):
            y = lambda z: low + (h - low) * (min(1., abs((z / s.L - at + .5) % 1 - .5) * 2) - 1) ** 2
            for k in range(n):
                z0, z1 = k * s.L / n, (k + 1) * s.L / n; s.wr.append([sd * hw, y(z0), z0, sd * hw, y(z1), z1, .20, .02, .02, .022, 1.]); s.wr.append([sd * hw, .9, z0, sd * hw, y(z0), z0, .035, .02, .02, .022, .9]); s.sp.append([sd * hw, y(z0) + .25, z0, *(c * 1.7 * I), .12, 0, 0]); s.ls.append([sd * hw, y(z0), z0, *(c * 2.4 * I), .15, 0])
    def bridge(s, half=5.4, sea=True, tone=.26):
        """deck high above the water: railing instead of ground"""
        o = s.o(0); s.flat(ROAD, o, 0, -half, half, 0, s.L, 5.); s.mark = 1; s.edge = half - .6
        for sd in (-1, 1):
            s.flat(WALK, o, .16, *sorted((sd * half, sd * (half + 1.6))), 0, s.L, 6.); s.wallX(WALK, o, sd * half, 0, .16, 0, s.L, 6.); k = s.o(tone, tone, tone * 1.05)
            for y in (.55, .85, 1.15): s.wallX(CAR, k, sd * (half + 1.5), y, y + .07, 0, s.L, 6.)
            for Z in np.arange(1, s.L, 2.): s.box(DARK, o, *sorted((sd * (half + 1.46), sd * (half + 1.56))), .1, 1.2, Z, Z + .08)
            s.wallX(CONC, o, sd * (half + 1.65), -.9, .16, 0, s.L, 8.)
    def barrier(s, side=0, x=5.6, h=1.1, screen=0., tone=1.):
        """concrete edge of a city motorway, with a glass screen on top"""
        o = s.o(0)
        for sd in ((-1, 1) if side == 0 else (side,)):
            s.wallX(CONC, o, sd * x, 0, h, 0, s.L, 5.); s.flat(CONC, o, h, *sorted((sd * x, sd * (x + .3))), 0, s.L, 6.)
            if screen:
                k = s.o(.10, .10, .11)
                for Z in np.arange(0, s.L, 4.): s.box(STEEL, k, *sorted((sd * (x + .1), sd * (x + .22))), h, h + screen, Z, Z + .14)
                m = int(math.ceil(s.L / 6.))
                for i in range(m): s.box(STEEL, k, *sorted((sd * (x + .08), sd * (x + .24))), h + screen, h + screen + .1, i * s.L / m, (i + 1) * s.L / m)
    def towers(s, n=26, x0=16., x1=60., h0=18., h1=75., lit=.30, side=0, z0=0., z1=1., tone=1., crown=.3, beacons=True, base=-14.):
        """office blocks beside a raised road"""
        r = s.rng; g = s.grp(lambda t, z: np.ones(len(z)) * float(sm(0, .12, t % 2.) * (1 - sm(.9, 1.2, t % 2.))))
        for sd in ((-1, 1) if side == 0 else (side,)):
            for k in range(n):
                Z = (z0 + (z1 - z0) * (k + r.uniform(.2, .8)) / n) * s.L; x = r.uniform(x0, x1); w = r.uniform(9, 18); d = r.uniform(9, 16); H = h0 + (h1 - h0) * r.random() ** 1.6; X = sd * x; c = np.array([[.10, .10, .11], [.13, .12, .11], [.08, .09, .11]][r.integers(3)]) * tone; o = s.o(*c, r.uniform(2.8, 3.4), r.uniform(1.6, 2.8), r.uniform(0, 90), 0, 0, 0, 0, lit * r.uniform(.4, 1.6), .01)
                s.front(FACADE, o, Z, *sorted((X, X + sd * w)), base, H); s.wallX(FACADE, o, X, base, H, Z, Z + d, 8.)
                if r.random() < crown: q = [(1., .75, .45), (.3, .65, 1.), (.95, .97, 1.), (.9, .2, .35)][r.integers(4)]; e = s.o(*(np.array(q) * r.uniform(.5, 1.3))); s.front(EMIT, e, Z - .1, *sorted((X, X + sd * w)), H - 1.3, H - .5); s.wallX(EMIT, e, X - sd * .1, H - 1.3, H - .5, Z, Z + d, 8.)
                if beacons and H > h0 + (h1 - h0) * .45: s.sp.append([X + sd * .5, H + 1.5, Z, 2.2, .09, .07, .35, 0, g])
    def station(s, at=.55, side=1, x=9., col=(.95, .30, .10), I=1., cars=True):
        """petrol station seen while driving past"""
        Z = at * s.L; sd = side; o = s.o(.4, .4, .42); X0, X1 = sd * x, sd * (x + 13); a, b = sorted((X0, X1)); w = s.o(1.7 * I, 1.75 * I, 1.8 * I); f = s.o(*(np.array(col) * 1.1 * I)); g = s.o(1.1 * I, 1.12 * I, 1.15 * I)
        s.flat(WALK, o, .03, *sorted((sd * 4.6, sd * (x + 26))), Z - 22, Z + 22, 6.)
        s.box(EMIT, f, a, b, 5.35, 5.75, Z - 8, Z + 8); s.box(EMIT, g, a, b, 5.75, 6.15, Z - 8, Z + 8); s.flat(SOFFIT, o, 5.3, a, b, Z - 8, Z + 8, 4.)
        for i in range(3):
            for j in range(4):
                x_ = X0 + sd * (2.2 + 4.3 * i); z_ = Z - 6 + 4 * j; s.box(EMIT, w, x_ - .55, x_ + .55, 5.18, 5.28, z_ - .55, z_ + .55)
                if j % 2 == 0 or i == 0: s.ld.append([x_, 5.1, z_, *(np.array([1., .98, .95]) * 15 * I), 24., 0]); s.ls.append([x_, 5.1, z_, *(np.array([1., .98, .95]) * 5 * I), .6, 0]); s.lv.append([x_, 5.1, z_, *(np.array([1., .98, .95]) * 12 * I), 0, 0])
        for x_ in (X0 + sd * 3.4, X0 + sd * 9.4):
            for z_ in (Z - 5, Z + 5): s.box(CONC, o, x_ - .16, x_ + .16, 0, 5.3, z_ - .16, z_ + .16); s.box(CAR, s.o(.5, .5, .52), x_ - .5, x_ + .5, .1, 1.9, z_ + 1.2, z_ + 2.); s.box(EMIT, s.o(.35 * I, .55 * I, .8 * I), x_ - .52, x_ + .52, 1.25, 1.6, z_ + 1.18, z_ + 2.02)
        k = s.o(.42, .42, .42, 3., 2.4, 5., 1., .9, .9, 1., .0, 3.4); s.wallX(FACADE, k, sd * (x + 18), 0, 3.6, Z - 7, Z + 9, 6.); s.front(FACADE, k, Z - 7, *sorted((sd * (x + 18), sd * (x + 26))), 0, 3.6)
        for zc in (Z - 4, Z + 1, Z + 6): s.ld.append([sd * (x + 16.8), 2., zc, 5 * I, 4.4 * I, 3.4 * I, 14., 0])
        t = sd * 6.4; zt = Z - 13; s.box(DARK, o, t - .12, t + .12, 0, 5.6, zt, zt + .25)
        for j, c in enumerate((np.array(col) * 1.3, np.array([.9, .92, .95]), np.array([.9, .92, .95]), np.array([.2, .85, .35]))): e = s.o(*(c * I * .9)); s.box(EMIT, e, t - .85, t + .85, 5.0 - .95 * j, 5.8 - .95 * j, zt - .1, zt + .35)
        s.ls.append([t, 4.2, zt, *(np.array(col) * 3 * I), .8, 0]); s.lv.append([t, 4.2, zt, *(np.array(col) * 7 * I), 0, 0])
        if cars: s.car(X0 + sd * 1.6, Z + 5.5, (.18, .19, .21), 1)
    def greenhouses(s, side=1, x=11., z0=.1, z1=.9, rows=3, w=7., col=(1., .12, .62), I=1., h=3.2, gap=1.2):
        """long glass houses with grow lights; the fog takes the colour"""
        c = np.array(col) * I; a, b = z0 * s.L, z1 * s.L
        for r in range(rows):
            X0 = side * (x + r * (w + gap)); X1 = side * (x + r * (w + gap) + w); xm = (X0 + X1) / 2; e = s.o(*(c * .95), 2.4, 1.5); q = s.o(*(c * .75), 2.4, 0.); d = s.o(0)
            s.wallX(EMIT, e, X0, .35, h, a, b, 6.); s.wallX(CONC, d, X0, 0, .35, a, b, 6.); s.front(EMIT, s.o(*(c * .8), 1.2, 1.5), a, *sorted((X0, X1)), 0, h); s.q(EMIT, s.o(*(c * .7), 1.2, 0.), (X0, h, a), (X1, h, a), (xm, h + 1.7, a), (xm, h + 1.7, a))
            for za in np.arange(a, b - .1, 6.): zb = min(za + 6., b); s.q(EMIT, q, (X0, h, za), (X0, h, zb), (xm, h + 1.7, zb), (xm, h + 1.7, za)); s.q(EMIT, q, (X1, h, za), (X1, h, zb), (xm, h + 1.7, zb), (xm, h + 1.7, za))
        for Z in np.arange(a + 3, b, 7.): s.ld.append([side * (x - .8), 2.4, Z, *(c * 12.), 26., 0]); s.ls.append([side * (x - .1), 2.2, Z, *(c * 3.4), 1.6, 0]); s.lv.append([side * (x + 2.), 4.2, Z, *(c * 17.), 0, 0]); s.lv.append([side * (x + 14.), 6., Z, *(c * 17.), 0, 0])
    # ---- signals
    def signal(s, X, Z, Y=2.6, col=(.02, 1., .42), g=0, arm=None, I=1.):
        """traffic light: one lamp that is on"""
        p = s.o(0); c = np.array(col, float); s.box(DARK, p, X - .17, X + .17, Y - .5, Y + .5, Z, Z + .2)
        if arm is not None: s.box(DARK, p, min(X, arm), max(X, arm), Y + .1, Y + .22, Z + .05, Z + .15); s.box(DARK, p, arm - .08, arm + .08, 0, Y + .2, Z, Z + .15)
        else: s.box(DARK, p, X - .06, X + .06, 0, Y, Z + .05, Z + .15)
        s.sp.append([X, Y - .3 if g == 0 else Y, Z - .05, *(c * I), .1, 1, g]); s.ls.append([X, Y - .3, Z, *(c * 4. * I), .15, g]); s.ld.append([X, Y, Z - .6, *(c * 2.2 * I), 12., g]); s.lv.append([X, Y, Z - .2, *(c * 5. * I), 0, g])
    def redgreen(s, at=.4, red=(3., 8.2), I=1.6, amber=.0):
        """one set of lights that goes from red to green while we wait"""
        a, b = red; on = lambda t: float(sm(a, a + .08, t) * (1 - sm(b, b + .08, t))); R = s.grp(lambda t, z: np.ones(len(z)) * on(t)); G = s.grp(lambda t, z: np.ones(len(z)) * (1 - on(t))); Z = at * s.L
        for X, Y, arm in ((6.6, 2.7, None), (2.6, 5.3, 6.6), (-6.6, 2.7, None)): s.signal(X, Z, Y + .28, (1., .05, .03), R, arm, I); s.signal(X, Z, Y - .28, (.03, 1., .45), G, arm, I)
    def blinkers(s, n=16, z0=.2, step=5., x0=4.4, x1=.6, runs=12, I=1., col=(1., .46, .03), h=1.05, side=1, wave=7):
        """road works: amber lamps that run one after the other and guide us aside"""
        k = np.array(col) * I
        for i in range(n):
            u = i / (n - 1); X = side * (x0 + (x1 - x0) * u); Z = z0 * s.L + i * step; g = s.grp(lambda t, z, i=i: np.ones(len(z)) * (.03 + .97 * float(np.clip(1.25 - 5.5 * ((t / DUR * runs - i / wave) % 1.), 0, 1)))); p = s.o(.55, .12, .03); q = s.o(.6, .6, .6)
            for j in range(4): s.box(STEEL, p if j % 2 == 0 else q, X - .13, X + .13, .1 + .2 * j, .3 + .2 * j, Z - .04, Z + .04)
            s.sp.append([X, h, Z, *(k * 2.6), .10, 0, g]); s.ls.append([X, h, Z, *(k * 6.), .12, g]); s.ld.append([X, h + .2, Z - .3, *(k * 5.), 10., g]); s.lv.append([X, h, Z, *(k * 9.), 0, g])
    def crossing(s, z=16., x=5.4, tr=None, runs=16, barrier=True, I=1., body=(.16, .17, .20), warm=1.):
        """level crossing: two red lamps in turn, a barrier, a lit train from the side. tr = [first second, last second, direction]"""
        o = s.o(0); r = s.o(.35, .30, .26); s.flat(WALK, o, .02, -60, 60, z - .4, z + 4.6)
        for k in (0., 1.5): s.box(STEEL, r, -60, 60, .02, .10, z + 1. + k, z + 1.08 + k)
        red = np.array([1., .045, .03]) * I
        for j in (0, 1):
            g = s.grp(lambda t, z_, j=j: np.ones(len(z_)) * float(np.clip(1.5 * math.sin(2 * math.pi * (runs / 2 * 2 * t / DUR / 2 * 1. + j / 2.)) + .5, 0, 1)))
            for sd in (-1, 1):
                X = sd * x + (j - .5) * .62; Z = z - 1.6; s.box(DARK, o, X - .28, X + .28, 2.1, 2.66, Z + .05, Z + .12); s.sp.append([X, 2.38, Z, *(red * 2.2), .15, 0, g]); s.ls.append([X, 2.38, Z, *(red * 7.), .15, g]); s.ld.append([X, 2.38, Z - .5, *(red * 11.), 17., g]); s.lv.append([X, 2.38, Z - .1, *(red * 13.), 0, g])
        for sd in (-1, 1):
            s.box(DARK, o, sd * x - .07, sd * x + .07, 0, 3.2, z - 1.55, z - 1.45); w = s.o(.6, .6, .6)
            for e in (-1, 1): s.q(STEEL, w, (sd * x - .62, 3.2 - e * .3, z - 1.6), (sd * x - .62, 3.36 - e * .3, z - 1.6), (sd * x + .62, 3.36 + e * .3, z - 1.6), (sd * x + .62, 3.2 + e * .3, z - 1.6))
        if barrier:
            for k in range(12): X0 = 5. - k * .85; q = s.o(*((.55, .03, .02) if k % 2 else (.62, .62, .62))); s.box(STEEL, q, X0 - .85, X0, 1.0, 1.13, z - 1.1, z - 1.04)
            for X in (-4.6, -1.8, 1.0, 3.8): s.sp.append([X, 1.2, z - 1.12, *(red * .9), .05, 0, 0])
        if tr:
            t0, t1, d = tr[:3]; V = tr[3] if len(tr) > 3 else 17.; Ln = V * (t1 - t0); Zt = z + .4
            def f(t, z0, P):
                sp, ls, ld, lv = P; q = (t % DUR) - t0
                if not -2. < q < (t1 - t0) + 2.5: return
                xh = -d * 34 + d * V * q; a, b = sorted((xh, xh - d * Ln)); a_, b_ = max(a, -60.), min(b, 60.)
                if b_ <= a_: return
                o1 = s.o(*body, 2.3, .74, -xh + 200 * 2.3 * 11, 2.0, 3.15, warm, .86 * warm, 1.25, 11); s.box(TRAIN, o1, a_, b_, .95, 4.0, Zt, Zt + 2.9); k = s.o(0); s.box(DARK, k, a_, b_, .25, .95, Zt + .3, Zt + 2.6)
                for X in np.arange(math.ceil((a_ - xh) / 4.6) * 4.6 + xh, b_, 4.6): ld.append([X, 2.6, Zt - .5, 8. * warm, 6.6 * warm, 4.4 * warm, 15.]); ls.append([X, 2.6, Zt - .1, 2.6 * warm, 2.1 * warm, 1.4 * warm, 1.2]); lv.append([X, 2.6, Zt - .3, 6. * warm, 5. * warm, 3.4 * warm, 0])
                if -50 < xh < 50: [sp.append([xh, y, Zt + e, *(np.array([1., .95, .82]) * 3.), .12, 4]) for y, e in ((1.3, .5), (1.3, 2.4), (3.6, 1.4))]
            s.dynf.append(f)
    def train(s, x=-17., y=1.6, t0=2., t1=11., rel=26., coaches=7, body=(.13, .14, .17), warm=1., bank=True):
        """a night train on the line beside the road; `rel` = how much faster than us in m/s"""
        o = s.o(.05, .05, .045)
        if bank:
            sd = 1 if x > 0 else -1
            for za in np.arange(0, s.L - .1, 8.): zb = min(za + 8, s.L); s.q(LAND, s.o(.045, .042, .036, .8), (x - sd * 5.5, 0, za), (x - sd * 5.5, 0, zb), (x - sd * 2.4, y - .1, zb), (x - sd * 2.4, y - .1, za))
            for i in range(max(1, round(s.L / 48.))): Z = (i + .5) * s.L / max(1, round(s.L / 48.)); s.box(DARK, o, x - sd * 2.6 - .1, x - sd * 2.6 + .1, 0, y + 6.6, Z - .1, Z + .1); s.box(DARK, o, *sorted((x - sd * 2.6, x)), y + 5.6, y + 5.7, Z - .04, Z + .04)
        Ln = 26.4 * coaches
        def f(t, z0, P):
            sp, ls, ld, lv = P; q = (t % DUR) - t0
            if not 0 < q < t1 - t0: return
            zh = -24. + rel * q; a, b = max(zh - Ln, -20.), min(zh, s.L - 16.)
            if b <= a: return
            fd = float(np.clip((t1 - t0 - q) / 1.6, 0, 1)); o1 = s.o(*body, 2.4, .70, -zh + 2400., y + 1.55, y + 2.6, warm * fd, .84 * warm * fd, 1.45, 11); s.box(TRAIN, o1, x - 1.45, x + 1.45, y + .5, y + 3.5, a, b); k = s.o(0); s.box(DARK, k, x - 1.2, x + 1.2, y, y + .5, a, b)
            e = 1.6 if x < 0 else -1.6
            for Z in np.arange(math.ceil((a - zh) / 7.2) * 7.2 + zh, min(b, 90.), 7.2): ld.append([x + e, y + 2., Z, 7. * warm * fd, 5.6 * warm * fd, 3.6 * warm * fd, 16.]); lv.append([x + e, y + 2., Z, 6. * fd, 4.8 * fd, 3.2 * fd, 0])
            if zh < s.L - 16: sp.append([x, y + 1.1, zh + .1, .5, .5, .5, .1, 0])
            if a > -19: [sp.append([x + dx, y + 1.0, a - .1, 1.6, .07, .05, .12, 2]) for dx in (-.9, .9)]
        s.dynf.append(f)
    def plane(s, t0=4., t1=10.5, x0=46., x1=-30., y0=34., y1=20., z0=210., z1=30., I=1.):
        """an airliner that comes in over the road with its landing lights on"""
        def f(t, zz, P):
            sp, ls, ld, lv = P; q = (t % DUR) - t0
            if not 0 < q < t1 - t0: return
            u = q / (t1 - t0); X, Y, Z = x0 + (x1 - x0) * u, y0 + (y1 - y0) * u, z0 + (z1 - z0) * u; fd = float(sm(0, .12, u) * (1 - sm(.93, 1., u))) * I; w = np.array([1., .97, .9]); d = np.array([x1 - x0, 0, z1 - z0]); d /= np.linalg.norm(d); n = np.array([d[2], 0, -d[0]])
            for e, k in ((-5.5, 6.), (5.5, 6.), (0., 8.)): p = np.array([X, Y, Z]) + n * e; sp.append([*p, *(w * k * fd), .5, 4]); lv.append([*p, *(w * 60 * fd), 0])
            for e, c in ((-17., (1., .05, .04)), (17., (.05, 1., .35))): p = np.array([X, Y + .8, Z]) + n * e - d * 5; sp.append([*p, *(np.array(c) * 1.5 * fd), .3, 0])
            b = max(0., 1 - ((t % DUR) * 1.0 % 1.) * 7); sp.append([X, Y - 2., Z, *(np.array([1., .1, .08]) * 5 * b * fd), .4, 0]); ls.append([X, Y, Z, *(w * 30 * fd), 1.]); ld.append([X, Y, Z, *(w * 240 * fd), 70.])
        s.dynf.append(f)
    def runway(s, z=.72, n=9, x0=-60., x1=70., I=1.):
        """rows of approach lamps in the field"""
        for i, X in enumerate(np.linspace(x0, x1, n * 3)):
            if abs(X) < 7: continue
            for k in (-1.4, 0, 1.4): s.sp.append([X, 1.2, z * s.L + k + X * .25, *(np.array([1., .93, .8]) * 1.5 * I), .10, 0, 0])
        for X in np.arange(12, 70, 5.): s.sp.append([X, .5, z * s.L - 30 + X * .25, .12 * I, .35 * I, 1.4 * I, .08, 0, 0])
    # ---- three big places from the first videos
    def city(s, lights="green", trees=.55, park=.62, lit=(.10, .30), shops=.6, signs=.55, floors=(2, 6), step=26.4, amp=1., sky_blocks=True, trams=False, kind="leaf", walk=4.3, gapfree=False):
        r = s.rng; L = s.L; b0, b1 = s.br; road = s.o(0); J0, J1 = 58., 72.; wk = 6.1 + walk; s.cross = 62.
        s.flat(ROAD, road, 0, -6.1, 6.1, 0, L, 5.); s.flat(ROAD, road, 0, -60, -6.1, J0, J1, 5.); s.flat(ROAD, road, 0, 6.1, 60, J0, J1, 5.)
        for sd in (-1, 1):
            for a, b in ((0, J0), (J1, L)):
                x0, x1 = sorted((sd * 6.1, sd * wk)); s.flat(WALK, road, .14, x0, x1, a, b, 6.); s.wallX(WALK, road, sd * 6.1, 0, .14, a, b)
            # buildings
            z = 0.
            while z < L - 4:
                w = r.uniform(13, 24); z1 = min(z + w, L)
                for g0, g1 in ((J0 - 1, J1 + 1), (b0 - 5, b1 + 5)):
                    if g0 < z < g1: z = g1; z1 = min(z + w, L)
                    if z < g0 < z1: z1 = g0
                if z1 - z < 4: z = z1 + .1; continue
                if r.random() < .10 and z1 - z < 18:           # gap with trees
                    for _ in range(3): s.tree(sd * r.uniform(11, 17), r.uniform(z, z1), r.uniform(2.6, 3.8), r.uniform(2.6, 3.8), r.uniform(4.5, 6.5))
                    z = z1; continue
                base = np.array([[.34, .27, .20], [.26, .22, .19], [.36, .33, .29], [.27, .16, .11], [.20, .21, .23]][r.integers(5)]) * r.uniform(.7, 1.1)
                sg = [(1, .10, .12), (.12, .45, 1), (.1, .95, .5), (1, .75, .4), (.95, .95, 1), (1, .25, .55)][r.integers(6)]
                H = 3.9 + r.integers(*floors) * 3.1; X = sd * (wk + (r.uniform(0, 1.5) if r.random() < .3 else 0))
                o = s.o(*base, 3.1, r.uniform(2.2, 3.1), r.uniform(0, 90), .75 if r.random() < shops else .12, *sg, r.uniform(*lit))
                s.wallX(FACADE, o, X, 0, H, z, z1, 6.); s.front(FACADE, o, z, *sorted((X, X + sd * 11)), 0, H); s.front(FACADE, o, z1, *sorted((X, X + sd * 11)), 0, H)
                if s.T[o][6] > .5:                              # shop: light on the pavement and streaks on the road
                    for zc in np.arange(z + 2.5, z1 - 1, 5.5):
                        cc = np.array([1, .74, .48]) * r.uniform(.5, 1.); s.ld.append([X - sd * 1.0, 2.0, zc, *(cc * 1.6), 9., 0]); s.ls.append([X - sd * .3, 2.0, zc, *(cc * 1.3), 1.0, 0])
                    if r.random() < signs:                        # sign sticking out
                        zc = r.uniform(z + 1, z1 - 1); so = s.o(*(np.array(sg) * r.uniform(1.0, 1.8))); xa, xb = sorted((X - sd * 1.15, X - sd * .15))
                        s.box(EMIT, so, xa, xb, 3.9, 5.0, zc - .08, zc + .08); s.ls.append([X - sd * .6, 4.3, zc, *(np.array(sg) * 1.5), .6, 0]); s.ld.append([X - sd * .6, 4.3, zc, *(np.array(sg) * 2.2), 9., 0])
                z = z1 + (r.uniform(0, 2.5) if r.random() < .3 else 0)
            # far block behind (skyline)
            for _ in range(9 if sky_blocks else 0):
                zc = r.uniform(0, L); X = sd * r.uniform(26, 60); H = r.uniform(18, 42); w = r.uniform(12, 20)
                if b0 - 25 < zc < b1 + 25: continue
                o = s.o(.12, .11, .11, 3.1, 2.7, r.uniform(0, 90), 0, 0, 0, 0, r.uniform(.12, .28)); s.front(FACADE, o, zc, *sorted((X, X + sd * w)), 0, H); s.wallX(FACADE, o, X, 0, H, zc, zc + 14)
            # lamps, trees, parked cars
            n = int(round(L / step)); sp = L / n
            for i in range(n):
                Z = (i + (.12 if sd < 0 else .62)) * sp
                if b0 - 2.5 < Z < b1 + 2.5: Z = b0 - 5.5 if Z < (b0 + b1) / 2 else b1 + 5.5
                s.lampY(sd * 6.8, Z, sd, I=r.uniform(.85, 1.1) * amp)
                if r.random() < trees and not (b0 - 12 < Z + 11 < b1 + 8) and not (J0 - 4 < Z + 11 < J1 + 4):
                    if kind == "leaf": s.tree(sd * 8.2, Z + 11, r.uniform(1.7, 2.5), r.uniform(1.8, 2.6), r.uniform(4.2, 5.4))
                    else: s.card(kind, sd * 8.2, Z + 11, r.uniform(6., 8.5))
            z = 3.
            while z < L - 3:
                if not (J0 - 9 < z < J1 + 8 or b0 - 6 < z < b1 + 6) and r.random() < park:
                    c = np.array([[.02, .02, .025], [.16, .16, .17], [.30, .30, .30], [.10, .015, .015], [.02, .03, .07], [.07, .07, .075]][r.integers(6)])
                    s.car(sd * 5.05, z, c, 1 if sd > 0 else -1, r.random() < .15)
                    if s.snow: s.flat(SNOW, road, 1.50, sd * 5.05 - .5, sd * 5.05 + .5, z - 1.3, z + .8)
                z += r.uniform(5.2, 7.5)
        # junction
        if lights == "green":
            for X, Z, Y, arm in ((6.7, J0 - 1.2, 2.6, None), (3.2, J1 + 1.0, 5.4, 6.9)): s.signal(X, Z, Y, arm=arm)
            p = s.o(0); s.box(DARK, p, -6.87, -6.53, 2.1, 3.1, J1 + 1, J1 + 1.2); s.box(DARK, p, -6.76, -6.64, 0, 2.6, J1 + 1.05, J1 + 1.15)
        elif lights == "amber":
            g = s.grp(lambda t, z: np.ones(len(z)) * float(sm(0, .07, t % 1.) * (1 - sm(.48, .58, t % 1.))))
            for X, Z, Y, arm in ((6.7, J0 - 1.2, 2.6, None), (3.2, J1 + 1.0, 5.4, 6.9), (-6.7, J1 + 1., 2.6, None), (-3.2, J0 - 1.2, 5.4, -6.9)): s.signal(X, Z, Y, (1., .42, .02), g, arm, 1.9)
        elif lights == "redgreen": s.redgreen((J0 - 1.) / L, s.ep["red"])
        for sd in (-1, 1):
            for k in (18, 38): s.lampY(sd * k, J0 + 2, 1, I=.8 * amp)
        if s.cover: s.deck()
    def tunnel(s, ceil=(1., .45, .12), sp=11., open_=True, cavern=None, strip=False, wall=None, ld=5.6, lamps=3, exits=True):
        """a road that dives in and out of a lit tunnel; one direction, two lanes"""
        r = s.rng; L = s.L; b0, b1 = s.br; road = s.o(0); hw = 5.7; am = np.array(ceil); s.tun = 1.; s.T[0][:3] = [am[0], am[1] * 1.045, am[2] * 1.17]; s.edge = 3.75
        s.flat(ROAD, road, 0, -4.6, 4.6, 0, L, 5.); C = [(a * L, b * L) for a, b in (cavern or {}).get("at", [])]
        def inside(z0_, z1_): return any(a < (z0_ + z1_) / 2 % L < b for a, b in C)
        for sd in (-1, 1):
            x0, x1 = sorted((sd * 4.6, sd * hw)); s.flat(WALK, road, .18, x0, x1, 0, L, 6.); s.wallX(WALK, road, sd * 4.6, 0, .18, 0, L, 6.)
            for za in np.arange(b0, b1 - .1, 5.):
                zb = min(za + 5., b1)
                if inside(za, zb): continue
                s.wallX(TUNW, road, sd * hw, .18, 4.6, za, zb, 5.); s.q(SOFFIT, road, (sd * hw, 4.6, za), (sd * hw, 4.6, zb), (sd * 4.5, 5.6, zb), (sd * 4.5, 5.6, za))          # sloped shoulder between wall and ceiling
        for za in np.arange(b0, b1 - .1, 5.):
            zb = min(za + 5., b1)
            if inside(za, zb): continue
            s.flat(SOFFIT, road, 5.6, -4.5, 4.5, za, zb, 5.); s.flat(DARK, road, 5.35, 2.95, 3.35, za, zb, 6.); s.flat(DARK, road, 5.35, -3.35, -2.95, za, zb, 6.)            # cable trays above the lights
        n = int(round((b1 - b0) / sp)); sp = (b1 - b0) / n
        for i in range(n):
            Z = b0 + (i + .5) * sp
            if inside(Z - 1, Z + 1): continue
            for X in (-3.15, 3.15):
                so = s.o(*(am * 2.6)); hl = .85 if not strip else sp * .46; s.box(EMIT, so, X - .17, X + .17, 5.16, 5.30, Z - hl, Z + hl)
                s.ld.append([X, 5.1, Z, *(am * ld), 17., 0]); s.ls.append([X, 5.1, Z, *(am * 3.4), .4, 0])
                for dz in (-.55, 0, .55): s.sp.append([X, 5.18, Z + dz, *(am * .75), .10, 0, 0])
        for a, b in C:                                                       # a hall in the rock, lit in cold colours
            c = np.array(cavern.get("col", [.05, .30, 1.])); w = np.array(cavern.get("low", [1., .75, .15])); R = 11.; o = s.o(.62, .64, .66); ov = s.o(.62, .64, .66, 1.); m = 9; k = int((b - a) / 4.) + 1; zs = np.linspace(a, b, k); D_ = r.normal(size=(k, m + 1)) * .55
            P = lambda i, j: (math.cos(math.pi * j / m) * (R + D_[i, j]) * (1. - .42 * ((i in (0, k - 1)) * 1.)), max(0., math.sin(math.pi * j / m) * (R * .92 + D_[i, j])), zs[i])
            for i in range(k - 1):
                for j in range(m): s.q(ROCK, ov, P(i, j), P(i + 1, j), P(i + 1, j + 1), P(i, j + 1))
            for Z in (a, b):
                for j in range(m): x0, x1 = -14 + 28 * j / m, -14 + 28 * (j + 1) / m; s.front(ROCK, o, Z, x0, x1, 5.6, 13.)
                for sd in (-1, 1): s.front(ROCK, o, Z, *sorted((sd * hw, sd * 14)), 0, 5.6)
            for Z in np.arange(a + 2, b, 5.):
                for sd in (-1, 1): s.ld.append([sd * 7.2, 1.0, Z, *(c * 15), 26., 0]); s.ls.append([sd * 8.4, 3., Z, *(c * 4.), 2., 0]); s.ld.append([sd * 7.6, .4, Z + 2.5, *(w * 5), 8., 0]); s.sp.append([sd * 8.2, .5, Z, *(c * 1.4), .3, 0, 0])
                s.ld.append([0, 5., Z, *(c * 5), 22., 0]); s.lv.append([0, 5., Z, *(c * 16), 0, 0])
            for sd in (-1, 1): s.flat(WALK, road, .10, *sorted((sd * hw, sd * 11)), a, b, 6.)
        k = 0
        for Z in np.arange(b0 + 14, b1 - 6, 27.) if exits else []:                           # exit signs, emergency niches
            if inside(Z - 5, Z + 9): continue
            for sd in (-1, 1):
                g = s.o(.05, .95, .42); s.box(EMIT, g, *sorted((sd * (hw - .06), sd * (hw - .01))), 1.25, 1.65, Z - .45, Z + .45)
                if sd > 0: s.sp.append([hw - .1, 1.45, Z, .02, .5, .22, .10, 0, 0])
            if k % 3 == 1:
                p = s.o(0); s.wallX(DARK, p, hw - .03, .2, 2.7, Z + 6, Z + 8.4); g = s.o(1., .62, .18); s.box(EMIT, g, hw - .1, hw - .02, 2.75, 3.1, Z + 6.2, Z + 8.2)
            if k % 2 == 0:
                p = s.o(0)
                for X in (-.75, .75): s.box(DARK, p, X - .42, X + .42, 4.5, 5.3, Z + 4, Z + 7)
            k += 1
        if not open_: return
        o = s.o(0)                                                           # portals and the hill above them
        for Z in (b0, b1):
            s.front(CONC, o, Z, -13, 13, 5.6, 7.6)
            for _ in range(26):
                X = r.uniform(-34, 34); h = 7.5 + 3.5 * math.exp(-(X / 16) ** 2) + r.uniform(-1, 1); s.tree(X, Z + r.uniform(.4, 5) * (1 if Z == b0 else -1), r.uniform(3, 5), r.uniform(3, 4.6), h, False)
            for sd in (-1, 1): s.q(DARK, o, (sd * 13, 0, Z + .2), (sd * 40, 0, Z + .2), (sd * 40, 2, Z + .2), (sd * 13, 8, Z + .2))
            for sd in (-1, 1): s.front(CONC, o, Z, *sorted((sd * hw, sd * 13)), 0, 5.6)
        g0, g1 = b1 % L, b0                                                  # open stretch
        for sd in (-1, 1):
            s.box(CAR, s.o(.35, .35, .36), *sorted((sd * 5.0, sd * 5.08)), .45, .78, g0 + 1, g1 - 1)
            for Z in np.arange(g0 + 2, g1 - 1, 4.): s.box(DARK, o, *sorted((sd * 5.05, sd * 5.15)), 0, .75, Z, Z + .1)
            x0, x1 = sorted((sd * 5.7, sd * 40)); s.flat(DARK, o, .05, x0, x1, g0, g1, 8.)
            for Z in np.arange(g0 + 3, g1 - 2, 4.2): s.tree(sd * r.uniform(9, 13), Z, r.uniform(2.4, 3.6), r.uniform(2.6, 4.2), r.uniform(4., 6.4))
            for Z in np.arange(g0 + 4, g1 - 2, 9.): s.tree(sd * r.uniform(15, 22), Z, 5., 5.5, 7.5)
        for Z in np.linspace(g0 + 12, g1 - 14, lamps): s.lampY(6.6, Z, 1, arm=2.2, h=9.5, I=1.25, col=s.lamp)
    def snowfall(s, n=5200, high=7., wide=11., fall=1.0, size=1., far=34., I=1., lit=True, sway=.35, col=(.92, .96, 1.05)):
        r = s.rng; s.fl = np.stack([r.uniform(-wide, wide, n), r.uniform(0, high, n), r.uniform(0, s.L, n), r.uniform(.5, 1.5, n), r.uniform(0, 6.28, n)], 1); k = max(1, round(fall * DUR / high)); s.fp = dict(high=high, fall=k * high / DUR, size=size, far=far, I=I, lit=lit, sway=sway, col=np.array(col))
    def flakes(s, t, f, cx, cy, wide, LD=None):
        """snow in the beam of the headlights; fixed in the air, so the drive makes it stream towards us"""
        F_ = s.fl; p = s.fp; z0 = float(s.z(t)); v = s.vel(t) * s.dir; dt = 1 / 32.; z = (F_[:, 2] - z0 + s.back) % s.L - s.back; k = (z < p["far"]) & (z > -p["far"] if abs(s.yaw0) > .3 else z > 0); F_ = F_[k]; z = z[k]
        def P(tt, z): return np.stack([F_[:, 0] + p["sway"] * np.sin(W1 * 3 * tt + F_[:, 4]) + s.Xc, (F_[:, 1] - p["fall"] * tt) % p["high"] - .4, z], 1)
        a = P(t, z + v * dt / 2); b = P(t, z - v * dt / 2); b[:, 1] = a[:, 1] - .03 * p["fall"]; x0, y0, za = s.project(a, t, f, cx, cy); x1, y1, zb_ = s.project(b, t, f, cx, cy); ok = (zb_ > 1.7) & (za > 1.7); a, F2, z, x0, y0, x1, y1, za = a[ok], F_[ok], z[ok], x0[ok], y0[ok], x1[ok], y1[ok], za[ok]
        L = np.zeros((len(a), 3))
        if p["lit"]: ang = np.hypot(a[:, 0] - s.Xc, a[:, 1] - .7) / np.maximum(z, 1.); L += (10. * np.exp(-(ang * 1.7) ** 2) / (z ** 2 + 16) * (z > 0) + .012)[:, None] * p["col"]
        if LD is not None:
            for q in LD:
                if q[1] < 2.5 or abs(q[2]) > 60: continue
                d2 = (a[:, 0] - q[0]) ** 2 + (a[:, 1] - q[1]) ** 2 + (z - q[2]) ** 2; L += (.022 / (d2 + 1.2) * (d2 < q[6] ** 2))[:, None] * q[3:6]
        own = np.clip(9. / za * p["size"], .25, 5.); I = F2[:, 3] * 1.5 / (.4 + own ** 1.4) * np.clip((p["far"] - np.abs(z)) / 10, 0, 1) * p["I"]; c = L * I[:, None] * (.4 if wide else 1.)
        return np.column_stack([x0, y0, x1, y1, za - 1., c, own])
    # ---- camera
    def curve(s, Z): w = 2 * math.pi / s.L; return sum(a * np.sin(n * w * Z + p) for a, n, p in s.bend) + 0. * Z
    def dcurve(s, Z): w = 2 * math.pi / s.L; return sum(a * n * w * np.cos(n * w * Z + p) for a, n, p in s.bend) + 0. * Z
    def hill(s, Z): w = 2 * math.pi / s.L; return sum((a * np.sin(n * w * Z + p) for a, n, p in s.rise), 0. * Z)
    def dhill(s, Z): w = 2 * math.pi / s.L; return sum((a * n * w * np.cos(n * w * Z + p) for a, n, p in s.rise), 0. * Z)
    def shake(s, t):
        w = W1; k = min(1., s.vel(t) / 12.) if s.v else 0.; k = .25 + .75 * k; yw = .0022 * math.sin(w * 3 * t) + .0012 * k * math.sin(w * 11 * t + 1); pt = .0016 * math.sin(w * 5 * t + 2) + k * (.0011 * math.sin(w * 17 * t) + .0006 * math.sin(w * 31 * t + .5))
        for b in (s.cover or ()):                                              # expansion joint / kerb bumps at the bridge
            d = (t - b) % DUR
            if 0 < d < .9: pt += .006 * math.exp(-d * 6) * math.sin(d * 26)
        return yw, pt
    def head(s, t):
        """which way the camera looks: yaw against the axis of the road pattern, pitch"""
        z0 = float(s.z(t)); yw, pt = s.shake(t); return math.atan(float(s.dcurve(z0))) + yw + s.yaw0, pt + s.ep.get("tilt", 0.) - math.atan(float(s.dhill(z0))) * math.cos(s.yaw0)
    def cam(s, P, t):
        """road coords with Z relative to the car -> camera coords"""
        z0 = float(s.z(t)); W = P.copy(); W[..., 0] += s.curve(P[..., 2] + z0) - s.curve(z0) - s.Xc; W[..., 1] -= s.Yc
        if s.rise: W[..., 1] += s.hill(P[..., 2] + z0) - s.hill(z0)
        a, pt = s.head(t); c, d = math.cos(a), math.sin(a); X, Z = W[..., 0].copy(), W[..., 2].copy()
        W[..., 0] = X * c - Z * d; W[..., 2] = X * d + Z * c; W[..., 1] += pt * W[..., 2]; return W
    def project(s, pts, t, f, cx, cy):
        c = s.cam(np.asarray(pts, np.float64), t); z = c[..., 2]; zz = np.maximum(z, .2); return cx + f * c[..., 0] / zz, cy - f * c[..., 1] / zz, z
    def near(s, Z, z0): return (Z - z0 + s.back) % s.L - s.back
    def visible(s, t):
        z0 = float(s.z(t)); Q = s.Q.copy(); zc = Q[..., 2].mean(1); Q[..., 2] += (s.near(zc, z0) - zc)[:, None]; return Q
    def rel(s, a, t, n):
        """static lamps -> distance from the car now, with switches and with the far end faded out"""
        if not len(a): return np.zeros((0, n))
        a = np.array(a, np.float64); g = a[:, n]; a[:, 2] = s.near(a[:, 2], float(s.z(t))); a[:, 3:6] *= np.clip((s.L - s.back - a[:, 2]) / 60, 0, 1)[:, None] * s.gain(g, t, a[:, 2]); return a[:, :n]
    # ---- one picture
    def panorama(s, t):
        if s._pt != t: s._pt = t; P = s.pan.at(t); s._P = {1: P, 2: cv2.resize(P, (sky.NA // 2, sky.NE // 2), interpolation=cv2.INTER_AREA), 5: cv2.resize(P, (sky.NA // 5, sky.NE // 5), interpolation=cv2.INTER_AREA)}; s._amb = s.pan.amb(t)
        return s._P
    def render(s, t, f=F, W=HW, H=HH, cx=CX, cy=HZ, Rc=None, shutter=1 / 32., sub=None, wide=False):
        Rc = s.Rc if Rc is None else Rc; sub = (s.ep.get("sub", 3) if not wide else 1) if sub is None else sub
        gs = 1. if wide or Rc < 5 else .5; fW, fH, ff_, fcx, fcy = W, H, f, cx, cy
        if not wide: W, H, f, cx, cy = int(W * gs), int(H * gs), f * gs, cx * gs, cy * gs        # surfaces at a quarter size: they are out of focus anyway
        PS = s.panorama(t); km = 5 if wide else (1 if gs == 1. else 2); S = PS[km]; ep = s.ep; acc = np.zeros((H, W, 3), np.float32); amb = s.amb0 + s._amb; mo = ep.get("moon"); U = np.zeros(NU)
        U[[uF, uCX, uCY, uXC, uYC, uL, uB0, uB1, uFOG, uHEAD, uBEAM, uTUN, uSNW, uWET, uST, uSEA, uMARK, uEDGE, uCROSS, uPH, uBOUN, uHAZE]] = [f, cx, cy, s.Xc, s.Yc, s.L, s.br[0], s.br[1], s.fog, ep.get("headl", 14.) if s.dir > 0 else 0., ep.get("beam", 0.) if s.dir > 0 else 0., s.tun, s.snow, ep.get("wet", 1.), sky.ST * km, ep.get("sea", 0.), s.mark, s.edge, s.cross, W1 * t, s.boun, 0]
        U[uE0] = sky.E0 + (km - 1) / 2 * sky.ST; U[uA0] = s.pan.a0 + (km - 1) / 2 * sky.ST; U[uAMB:uAB + 1] = amb; U[uFGC:uFG2 + 1] = s.fogc * (1 + s._amb / np.maximum(s.amb0, 1e-4) * ep.get("fog_flash", .5)); U[uDASH] = s.L / round(s.L / 6.8); U[uSC:uSC2 + 1] = ep.get("deep", [.0006, .0010, .0014])
        if mo: a, e = math.radians(mo[0]), math.radians(mo[1]); U[uSX:uSB + 1] = [math.sin(a) * math.cos(e), math.sin(e), math.cos(a) * math.cos(e), *mo[2:5]]
        WV = np.column_stack([s.WV[:, :2], s.WV[:, 2] - s.WV[:, 4] * t, s.WV[:, 3]]) if len(s.WV) else np.zeros((0, 4)); LDf = None
        for k in range(sub):
            tt = t + shutter * (k + .5) / sub - shutter / 2; z0 = float(s.z(tt))
            Qd, Md, Od, T, sp, ls, ld, lv = s.cars_dyn(tt); Qs = s.visible(tt)
            Q = np.concatenate([Qs, Qd]); M = np.concatenate([s.M, Md]); O = np.concatenate([s.O, Od])
            N = np.cross(Q[:, 1] - Q[:, 0], Q[:, 3] - Q[:, 0]); N /= np.linalg.norm(N, axis=1, keepdims=True) + 1e-9
            vw = np.array([s.Xc, s.Yc, 0.]) - Q.mean(1); N[(N * vw).sum(1) < 0] *= -1; zm = z0 % s.L; ya, pt = s.head(tt)
            zb = np.empty((H, W)); ab = np.zeros((H, W, 3)); mb = np.empty((H, W), np.int64); qb = np.zeros((H, W), np.int64)
            raster(s.cam(Q, tt), Q, M, O, N, T, f, cx, cy, W, H, zb, ab, mb, qb, zm, s.L)
            LD = np.concatenate([s.rel(s.ld, tt, 7), np.array(ld).reshape(-1, 7)]); LS = np.concatenate([s.rel(s.ls, tt, 7), np.array(ls).reshape(-1, 7)]); LDf = LD
            U[uYAW] = ya; U[uPIT] = pt; U[uZ0] = zm; U[uCRV] = float(s.curve(z0)); out = np.zeros((H, W, 3)); wet = np.zeros((H, W)); shade(zb, ab, mb, qb, N, O, T, LD, LS, s.NT, S, WV, out, wet, U)
            if len(s.cd): s.draw_cards(out, zb, tt, f, cx, cy, LD, amb, U)
            if len(s.wr): s.draw_lines(out, zb, tt, f, cx, cy, U)
            im = out.astype(np.float32); wet = wet.astype(np.float32)
            # mirror of the buildings in the water: flip about the horizon, smear down
            hy = int(round(cy - f * pt)); up = im[:hy][::-1]; rf = np.zeros_like(im); n = min(H - hy, hy); rf[hy:hy + n] = up[:n]
            kz = max(3, int(f * .11)) | 1; rf = cv2.blur(cv2.blur(np.minimum(rf, 1.2), (3, kz)), (3, kz // 2 | 1)); im += rf * wet[..., None] * .8
            acc += im / sub
        if ep.get("air", 0.) > 0:
            C = np.concatenate([s.rel(s.lv, t, 7), np.array(lv).reshape(-1, 7)]) if len(s.lv) or len(lv) else np.zeros((0, 7)); C = C[(C[:, 2] < 190) & (C[:, 3:6].max(1) > .02)] if len(C) else C; p = s.cam(C[:, :3], t); C = np.column_stack([p, C[:, 3:]]); C = C[(C[:, 2] > -12)] if len(C) else C
            hz = np.zeros((H // 2, W // 2, 3)); haze(hz, zb[::2, ::2][:H // 2, :W // 2].copy(), C, f / 2, cx / 2, cy / 2, ep["air"], ep.get("glare", 0.) if s.dir > 0 else 0., pt); acc += cv2.resize(cv2.GaussianBlur(hz.astype(np.float32), (0, 0), 1.), (W, H), interpolation=cv2.INTER_LINEAR)
        W, H, f, cx, cy = fW, fH, ff_, fcx, fcy
        if not wide:
            if gs != 1.: zb = cv2.resize(zb, (W, H), interpolation=cv2.INTER_NEAREST); acc = cv2.resize(acc, (W, H), interpolation=cv2.INTER_LINEAR)
            if Rc > .6: acc = cv2.filter2D(acc, -1, disc_kernel(Rc), borderType=cv2.BORDER_REPLICATE)
        else: acc = cv2.GaussianBlur(acc, (0, 0), 1.0)
        # light sources as discs
        t0, t1 = t - shutter / 2, t + shutter / 2; A = []; dz = (float(s.z(t1)) - float(s.z(t0))) / 2
        def add(a, tt0, b, tt1, own=False):                                                 # own = lamps of moving vehicles: tested at their nearest point, otherwise a fast oncoming car hides its own headlights
            x0, y0, za = s.project(a[:, :3], tt0, f, cx, cy); x1, y1, zc = s.project(b[:, :3], tt1, f, cx, cy); z = za; ty = a[:, 7]; ok = np.minimum(za, zc) > 1.
            zq = np.maximum(z, .5); k = np.where(ty == 4, (30. / (zq + 4)) ** .7 * np.exp(-zq * s.fog * .5), (30. / (zq + 6)) ** .55 * np.exp(-zq * s.fog * .6))
            if (ty == 5).any(): g = np.abs(a[:, 0] - s.Xc) / np.maximum(a[:, 2], 1.); k = np.where(ty == 5, np.exp(-zq * s.fog * 1.4) * np.exp(-(g * 2.2) ** 2) / (1 + (zq / 60.) ** 2.4) * np.clip(zq / 9., 0, 1) * 1.7 * (s.dir > 0), k)
            for i in np.nonzero(ok)[0]: A.append([x0[i], y0[i], x1[i], y1[i], min(z[i], zc[i]) if own else z[i], *(a[i, 3:6] * k[i] * (1.0 if not wide else 5.)), min(a[i, 6] * f / z[i], 40)])
        if len(s.sp): a = s.rel(s.sp, t, 8); b = a.copy(); a[:, 2] += dz; b[:, 2] -= dz; add(a, t0, b, t1)
        d0 = s.cars_dyn(t0); d1 = s.cars_dyn(t1)
        if len(d0[4]) and len(d0[4]) == len(d1[4]): add(np.array(d0[4], np.float64), t0, np.array(d1[4], np.float64), t1, True)
        if s.fl is not None and not (s.cover and s.under(t)): q = s.flakes(t, f, cx, cy, wide, LDf); sprites(acc, zb, q, f, cx, cy, (.9 if not wide else .5) * ep.get("flake_blur", 1.), 0., 1.4)
        if A: sprites(acc, zb, np.array(A, np.float64), f, cx, cy, Rc if not wide else .9, (.22 if Rc > 3 else .10) if not wide else 0., 1.6 if not wide else 1.2)
        return acc
    def under(s, t): return s.cover is not None and (t - s.cover[0]) % DUR < s.cover[1] - s.cover[0]
    def draw_cards(s, out, zb, t, f, cx, cy, LD, amb, U):
        z0 = float(s.z(t)); C = s.cd.copy(); C[:, 2] = s.near(C[:, 2], z0); x, y, z = s.project(C[:, :3], t, f, cx, cy); hw = C[:, 3] / 2 * f / np.maximum(z, .2); hp = C[:, 4] * f / np.maximum(z, .2); ok = (z > 1.2) & (x + hw > 0) & (x - hw < out.shape[1]); i = np.nonzero(ok)[0]; i = i[np.argsort(-z[i])]
        if not len(i): return
        C = C[i]; x, y, z, hw, hp = x[i], y[i], z[i], hw[i], hp[i]; ep = s.ep; alb = np.array(ep.get("bark", [.050, .046, .038])); A = np.zeros((len(i), 18)); E = []
        for u in (.82, .12):                                                                     # light at the crown and at the foot
            Y = C[:, 1] + C[:, 4] * u; e = np.tile(amb * .62, (len(i), 1));
            for q in LD:
                d2 = (q[0] - C[:, 0]) ** 2 + (q[1] - Y) ** 2 + (q[2] - C[:, 2]) ** 2 + 1.; k = np.where(d2 < q[6] ** 2, .42 / d2 * (1 - d2 / q[6] ** 2), 0.) * (np.where(q[2] > C[:, 2] + .5, .45, 1.)); e = e + k[:, None] * q[3:6]
            bm = U[uBEAM]
            if bm > 0: g = np.abs(C[:, 0] - s.Xc) / np.maximum(C[:, 2], 1.); up = (Y - .6) / np.maximum(C[:, 2], 1.); k = (.70 * np.exp(-(g * 2.1) ** 2) + .30 * np.exp(-(g * .9) ** 2)) * (np.clip((.012 - up) * 55 + .5, 0, 1) + .050) * 20. / (C[:, 2] ** 2 + 160.) * bm * (C[:, 2] > 1); e = e + k[:, None] * np.array([1., .93, .80])
            elif U[uHEAD] > 0: g = np.abs(C[:, 0] - s.Xc) / np.maximum(C[:, 2], 1.); up = (Y - .6) / np.maximum(C[:, 2], 1.); k = U[uHEAD] * np.exp(-(g * 2.4) ** 2) * np.clip((.030 - up) * 26, .03, 1) / (C[:, 2] ** 2 + 60) * (C[:, 2] > 1); e = e + k[:, None] * np.array([1., .93, .80])
            if ep.get("moon"): e = e + np.array(ep["moon"][2:5]) * .35
            E.append(e)
        A[:, 0] = x - hw; A[:, 1] = x + hw; A[:, 2] = y - hp; A[:, 3] = y; A[:, 4] = z; A[:, 5] = C[:, 5]; A[:, 6] = C[:, 6]; A[:, 7:10] = E[0] * alb * C[:, 7:8]; A[:, 10:13] = E[1] * alb * C[:, 7:8]; A[:, 13:16] = (E[0] * .5 + E[1] * .5) * np.array([.42, .45, .50]); A[:, 16] = np.clip((s.L - s.back - C[:, 2]) / 25, 0, 1) * np.clip((z - 1.2) / 1.5, 0, 1); A[:, 17] = f * np.abs(C[:, 0] - s.Xc) / np.maximum(z, 1.) ** 2 * s.vel(t) / 32. / s.ep.get("sub", 3) * .8; cards(out, zb, A, s.AT, flora.CW, flora.CH, flora.LV, s.fog, U[uFGC:uFG2 + 1].copy())
    def draw_lines(s, out, zb, t, f, cx, cy, U):
        z0 = float(s.z(t)); P = s.wr.copy(); d = s.near((P[:, 2] + P[:, 5]) / 2, z0) - (P[:, 2] + P[:, 5]) / 2; P[:, 2] += d; P[:, 5] += d; a = s.cam(P[:, :3], t); b = s.cam(P[:, 3:6], t); n = 1.; ok = (a[:, 2] > n) | (b[:, 2] > n); P, a, b, zc = P[ok], a[ok], b[ok], ((P[:, 2] + P[:, 5]) / 2)[ok]
        for p, q in ((a, b), (b, a)): k = np.nonzero(p[:, 2] < n)[0]; w = ((n - p[k, 2]) / (q[k, 2] - p[k, 2] + 1e-9))[:, None]; p[k] = p[k] + (q[k] - p[k]) * w
        A = np.column_stack([cx + f * a[:, 0] / a[:, 2], cy - f * a[:, 1] / a[:, 2], a[:, 2], cx + f * b[:, 0] / b[:, 2], cy - f * b[:, 1] / b[:, 2], b[:, 2], P[:, 6] * f / np.minimum((a[:, 2] + b[:, 2]) / 2, 1e3), P[:, 7:11]]); A[:, 10] *= np.clip((s.L - s.back - zc) / 40, 0, 1); lines(out, zb, A, s.fog, U[uFGC:uFG2 + 1].copy())

def _mono(x, y, u):
    """smooth curve through the points that never overshoots"""
    d = np.diff(y) / np.diff(x); m = np.zeros(len(x)); m[0], m[-1] = d[0], d[-1]
    for i in range(1, len(x) - 1): m[i] = 0. if d[i - 1] * d[i] <= 0 else 2 / (1 / d[i - 1] + 1 / d[i])
    i = int(np.clip(np.searchsorted(x, u) - 1, 0, len(x) - 2)); h = x[i + 1] - x[i]; t = min(1., max(0., (u - x[i]) / h)); return (1 + 2 * t) * (1 - t) ** 2 * y[i] + t * (1 - t) ** 2 * h * m[i] + t * t * (3 - 2 * t) * y[i + 1] + t * t * (t - 1) * h * m[i + 1]
