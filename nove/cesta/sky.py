"""Everything far away: sky, moon, stars, clouds, hills, city lights, beams, lightning, fireworks, northern lights.
One panorama (rows = elevation, columns = azimuth, step 0.1 degree) in linear light. Things that stand still are merged once,
things that move are functions of t with a period of 14 s, so the loop has no seam. In front of them stand the later layers."""
import math, numpy as np, cv2
from numba import njit, prange
DEG = math.pi / 180; ST = .1 * DEG; NE, NA = 700, 1400; E0 = -4 * DEG; DUR = 14.0

def sm(a, b, x): q = np.clip((x - a) / (b - a), 0, 1); return q * q * (3 - 2 * q)

@njit(cache=True, fastmath=True)
def splat(P, S, r0, c0):
    """soft dots: S rows = column, row, radius px, r, g, b (P is a window that starts at r0, c0)"""
    H, W = P.shape[:2]
    for i in range(S.shape[0]):
        x, y, R = S[i, 0] - c0, S[i, 1] - r0, S[i, 2]; k = R * 2.6 + 1
        if x < -k or y < -k or x > W + k or y > H + k: continue
        for yy in range(max(0, int(y - k)), min(H, int(y + k + 1))):
            for xx in range(max(0, int(x - k)), min(W, int(x + k + 1))):
                g = math.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (R * R))
                if g > .004:
                    P[yy, xx, 0] += S[i, 3] * g; P[yy, xx, 1] += S[i, 4] * g; P[yy, xx, 2] += S[i, 5] * g

@njit(cache=True, fastmath=True)
def strip(B, V, soft):
    """a line whose width and brightness change along the way; V rows = column, row, radius px, value. Brighter piece wins."""
    H, W = B.shape
    for i in range(V.shape[0] - 1):
        x0, y0, r0, a0 = V[i]; x1, y1, r1, a1 = V[i + 1]; R = max(r0, r1) * (2. if soft else 1.) + 1.5
        if a0 <= 0 and a1 <= 0: continue
        dx, dy = x1 - x0, y1 - y0; L2 = dx * dx + dy * dy + 1e-9
        for yy in range(int(max(0, min(y0, y1) - R)), int(min(H - 1, max(y0, y1) + R)) + 1):
            for xx in range(int(max(0, min(x0, x1) - R)), int(min(W - 1, max(x0, x1) + R)) + 1):
                q = min(1., max(0., ((xx - x0) * dx + (yy - y0) * dy) / L2)); d = math.sqrt((xx - x0 - q * dx) ** 2 + (yy - y0 - q * dy) ** 2); r = r0 + (r1 - r0) * q
                g = math.exp(-1.6 * (d / r) ** 2) if soft else min(1., max(0., r + .5 - d))
                v = (a0 + (a1 - a0) * q) * g
                if v > B[yy, xx]: B[yy, xx] = v

@njit(parallel=True, cache=True, fastmath=True)
def curtain(O, a0, da, e0, de, B, NX, t, lo, hi):
    """northern lights: light collected along the line of sight between 95 and 260 km. B rows = distance km, bend1, k1, phase1, turns1, bend2, k2, phase2, turns2, width, strength"""
    H, W = O.shape[:2]; n = NX.shape[0]; w = 2 * math.pi / 14.
    for i in prange(H):
        el = e0 + i * de; ct = math.cos(el) / math.sin(el)
        for j in range(W):
            az = a0 + j * da; sa, ca = math.sin(az), math.cos(az); r = g = b = 0.
            for k in range(34):
                h = 95. + 165. * ((k + .5) / 34.) ** 1.35; dh = 165. * 1.35 * ((k + .5) / 34.) ** .35 / 34.; x = h * ct * sa; z = h * ct * ca
                pr = min(1., max(0., (h - 96.) / 9.)) * math.exp(-max(0., h - 108.) / 34.); red = math.exp(-((h - 210.) / 45.) ** 2) * .10
                for m in range(B.shape[0]):
                    zc = B[m, 0] + B[m, 1] * math.sin(B[m, 2] * x + B[m, 3] + B[m, 4] * w * t) + B[m, 5] * math.sin(B[m, 6] * x + B[m, 7] + B[m, 8] * w * t)
                    d = (z - zc) / B[m, 9]
                    if d > 3. or d < -3.: continue
                    u = (x * .55 + 40. * math.sin(B[m, 3])) % n; i0 = int(u); f = u - i0; f = f * f * (3 - 2 * f); s = NX[i0] * (1 - f) + NX[(i0 + 1) % n] * f            # rays standing in the curtain
                    u2 = (x * .13 + 9. * m) % n; i2 = int(u2); f2 = u2 - i2; f2 = f2 * f2 * (3 - 2 * f2); s2 = NX[i2] * (1 - f2) + NX[(i2 + 1) % n] * f2
                    q = math.exp(-d * d) * (.35 + 1.0 * s) * (.25 + 1.2 * s2) * B[m, 10] * dh
                    g += q * pr; r += q * (pr * .10 + red); b += q * (pr * .34 + red * .7)
            fd = min(1., max(0., (el - lo) / (hi - lo))); O[i, j, 0] = r * fd; O[i, j, 1] = g * fd; O[i, j, 2] = b * fd

def tile(seed, n=1024, beta=2.6, lo=2):
    """cloud-like noise that closes on itself, values 0 to 1 spread evenly"""
    r = np.random.default_rng(seed); f = np.hypot(np.fft.fftfreq(n)[:, None], np.fft.rfftfreq(n)[None]) * n; f[0, 0] = 1
    x = np.fft.irfft2(np.fft.rfft2(r.normal(size=(n, n))) * (f ** (-beta / 2) * (f >= lo)), s=(n, n)); x = (x - x.mean()) / x.std()
    return (.5 + .5 * np.tanh(x * .85)).astype(np.float32)

class Sky:
    def __init__(s, ep, sky, fogc):
        s.ep = ep; s.a0 = ep.get("pan", 0.) * DEG - NA / 2 * ST; s.r = np.random.default_rng(ep["seed"] + 400); s.dyn = []; s.ambs = []
        s.el = E0 + np.arange(NE) * ST; s.az = s.a0 + np.arange(NA) * ST; EL = s.el[:, None]
        if "grad" in ep:                                                      # own sky colours: [[elevation, r, g, b], ...]
            g = np.array(ep["grad"], float); P = np.stack([np.interp(s.el / DEG, g[:, 0], g[:, 1 + c]) for c in range(3)], -1)[:, None] * np.ones((1, NA, 1))
        else: P = (np.array(sky)[None] * (.35 + 1.5 * np.exp(-np.abs(np.tan(EL)) * 3.2)))[:, None] * np.ones((1, NA, 1))
        s.P = P.astype(np.float32)
        for a, e, wa, we, c in ep.get("glows", []): s.glow(a, e, wa, we, c)     # light of a town or of the coming day behind the horizon
        for f in ep.get("far", []): getattr(s, f[0])(**(f[1] if len(f) > 1 else {}))
        s.P = s.P.astype(np.float32)
    # ---- helpers
    def c(s, a): return (np.asarray(a, float) * DEG - s.a0) / ST
    def rw(s, e): return (np.asarray(e, float) * DEG - E0) / ST
    def glow(s, az, el, wa, we, col, p=2.):
        q = np.exp(-(np.abs((s.az[None] / DEG - az) / wa) ** p + np.abs((s.el[:, None] / DEG - el) / we) ** p)).astype(np.float32); s.P += q[..., None] * np.array(col, np.float32)
    def front(s, a, rgb):
        """a layer in front of all that is there now"""
        a = a.astype(np.float32); s.P = s.P * (1 - a[..., None]) + np.asarray(rgb, np.float32) * a[..., None]
        for d in s.dyn: r0, r1, c0, c1 = d[1]; d[2] *= (1 - a[r0:r1, c0:c1])
    def move(s, f, r0=0, r1=NE, c0=0, c1=NA):
        r0, c0 = max(0, int(r0)), max(0, int(c0)); r1, c1 = min(NE, int(r1)), min(NA, int(c1)); s.dyn.append([f, (r0, r1, c0, c1), np.ones((r1 - r0, c1 - c0), np.float32)])
    def dots(s, az, el, rad, col, I):
        A = np.zeros((len(az), 6)); A[:, 0] = s.c(az); A[:, 1] = s.rw(el); A[:, 2] = rad; A[:, 3:] = np.asarray(col) * np.asarray(I).reshape(-1, 1); splat(s.P, A, 0, 0)
    def at(s, t):
        if not s.dyn: return s.P
        P = s.P.copy()
        for f, (r0, r1, c0, c1), tr in s.dyn:
            x = f(t % DUR)
            if x is None: continue
            if isinstance(x, tuple): a, col = x; a = (a * tr)[..., None]; P[r0:r1, c0:c1] = P[r0:r1, c0:c1] * (1 - a) + np.asarray(col, np.float32) * a       # dark thing in front of a bright sky
            else: P[r0:r1, c0:c1] += x * tr[..., None]
        return P
    def amb(s, t): return sum((f(t % DUR) for f in s.ambs), np.zeros(3))
    # ---- standing still
    def stars(s, n=1500, I=1.):
        r = s.r; e = np.degrees(np.arcsin(r.uniform(0, .92, n))); a = r.uniform(-70, 70, n) + s.ep.get("pan", 0.); m = .045 * (1 + r.pareto(1.35, n)).clip(1, 26) * I
        w = r.uniform(0, 1, n)[:, None]; c = np.array([1., .86, .70]) * (1 - w) + np.array([.72, .86, 1.15]) * w; s.dots(a, e, r.uniform(.62, .85, n), c, m * np.clip(e / 9, .12, 1))
    def milky(s, az=14, tilt=62, I=.02, w=9.):
        A, E = s.az[None] / DEG - az, s.el[:, None] / DEG; c, d = math.cos(tilt * DEG), math.sin(tilt * DEG); x = A * c + E * d; y = -A * d + E * c
        T = tile(s.r.integers(1 << 30), 1024, 2.4, 3); mx = ((x + 90) * 7).astype(np.float32); my = ((y + 90) * 11).astype(np.float32); n = cv2.remap(T, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP); m = cv2.remap(T, mx * 2.3, my * 1.6 + 300, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
        b = np.exp(-(y / w) ** 2) * (.45 + .9 * n) * (1 - .85 * np.exp(-((y - 1.2 + 5 * (n - .5)) / 2.6) ** 2) * (.3 + m)); s.P += (np.clip(b, 0, 2) * np.clip(E / 12, 0, 1))[..., None].astype(np.float32) * np.array([.92, .86, 1.0], np.float32) * I
    def moon(s, az=8, el=30, rad=.42, I=5., halo=1., col=(1., .93, .80), hc=None):
        A, E = (s.az[None] / DEG - az) * math.cos(el * DEG), s.el[:, None] / DEG - el; d = np.hypot(A, E); col = np.array(col, np.float32); hc = np.array(col if hc is None else hc, np.float32)
        face = 1.
        if rad > 1: T = tile(s.ep["seed"] + 71, 256, 2.6, 2); q = 34. / rad; face = (1 - .42 * sm(.46, .80, cv2.remap(T, ((A * q + 0 * E + 128) % 256).astype(np.float32), ((E * q + 0 * A + 128) % 256).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP))) * (1 - .22 * np.clip(d / rad, 0, 1) ** 4)
        s.P += (np.clip((rad - d) / .1 + .5, 0, 1) * I * face)[..., None].astype(np.float32) * col + ((.055 * np.exp(-d / 1.6) + .022 * np.exp(-d / 6.) + .010 * np.exp(-d / 17.)) * halo)[..., None].astype(np.float32) * hc; s.mz = (az, el)
    def clouds(s, cover=.5, soft=.22, K=70., col=(.02, .02, .025), op=.95, under=(0, 0, 0), ue=6., edge=0., beta=2.7, seed=0, stretch=1.):
        """a layer of cloud above us, seen in perspective; `under` = light of towns from below near the horizon, `edge` = moon light through thin parts"""
        T = tile(s.ep["seed"] * 7 + seed, 1024, beta, 3); el = np.maximum(s.el, .7 * DEG)[:, None]; ct = 1 / np.tan(el); u = ct * np.sin(s.az[None]) * K * stretch; v = ct * np.cos(s.az[None]) * K
        L = [cv2.GaussianBlur(np.tile(T, (1, 1)), (0, 0), q, borderType=cv2.BORDER_WRAP) if q else T for q in (0, 2.5, 7, 18)] if False else [T] + [cv2.resize(cv2.resize(T, (1024 // q, 1024 // q), interpolation=cv2.INTER_AREA), (1024, 1024), interpolation=cv2.INTER_CUBIC) for q in (4, 12, 32)]
        lod = np.clip(np.log2(np.maximum(ST * K / np.sin(el) ** 2, 1e-3)) / 1.6, 0, 2.999); n = np.zeros((NE, NA), np.float32)
        for k in range(4): w = np.clip(1 - np.abs(lod - k), 0, 1).astype(np.float32); n += w * cv2.remap(L[k], (u % 1024).astype(np.float32), (v % 1024).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
        d = sm(1 - cover - soft, 1 - cover + soft, n); c = np.array(col, np.float32)[None, None] * (.55 + .9 * n[..., None]) + (np.array(under, np.float32) * np.exp(-np.maximum(s.el, 0) / DEG / ue)[:, None])[:, None] * (.35 + .9 * n[..., None])
        if edge and hasattr(s, "mz"): D_ = np.hypot((s.az[None] / DEG - s.mz[0]) * math.cos(s.mz[1] * DEG), s.el[:, None] / DEG - s.mz[1]); c = c + (edge * (np.exp(-D_ / 3.2) + .30 * np.exp(-D_ / 11)) * (1.15 - d) * (.4 + n))[..., None].astype(np.float32) * np.array([1., .95, .85], np.float32)
        s.cn = n; s.front(d * op * np.clip(s.el[:, None] / DEG / 1.2, 0, 1), c)
    def hills(s, h=4., var=.5, col=(.004, .005, .007), rough=1., seed=1, snow=0., lit=(.05, .06, .08), mist=(0, 0, 0), mw=1.2, cut=None, tilt=0., beta=2.0, rs=1., con=3.2):
        """a ridge against the sky; snow > 0 paints lit and dark faces under it (rs = how fine the ribs are, con = their contrast). Returns the height of the ridge per column in degrees"""
        r = np.random.default_rng(s.ep["seed"] * 31 + seed); n = 4096; f = np.fft.rfftfreq(n) * n; f[0] = 1; q = np.fft.irfft(np.fft.rfft(r.normal(size=n)) * f ** (-beta / 2 - .15) * (f > 1), n); q /= q.std(); x = (np.arange(NA) * rough + 900) % n; q = np.interp(x, np.arange(n), q)
        e = h * (1 + var * q) + tilt * s.az / DEG; e = np.maximum(e, .25)
        if cut is not None: a, b, k = cut; e *= 1 - k * np.exp(-((s.az / DEG - a) / b) ** 2)                 # a gap in the ridge, where the road goes
        E = s.el[:, None] / DEG; al = np.clip((e[None] - E) / .1 + .5, 0, 1); c = np.ones((NE, NA, 1), np.float32) * np.array(col, np.float32)
        if snow:
            # ribs and gullies that run downhill, one side in the light; the snow thins out towards the foot
            T = tile(s.ep["seed"] + 71 + seed, 1024, 2.6, 3); X, Y = np.meshgrid(np.arange(NA, dtype=np.float32), np.arange(NE)); dep = np.maximum(e[None] - E, 0).astype(np.float32); du = dep; dep = dep * rs; W = lambda u, v: cv2.remap(T, (u % 1024).astype(np.float32), (v % 1024).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
            wp = W(X * .45, dep * 5 + 300) - .5; rib = lambda x: (1 - np.abs(2 * W(x * 1.5 + 330 * wp + 9 * dep, dep * 7) - 1)) + .45 * (1 - np.abs(2 * W(x * 3.7 + 520 * wp - 12 * dep, dep * 17 + 500) - 1)); a = rib((X - 1.5 / rs) * rs); b = rib((X + 1.5 / rs) * rs)
            sh = np.clip(.40 + cv2.GaussianBlur(a - b, (0, 0), 1.1 / rs) * con, .05, 1.) * np.clip(1.15 - du / (h * 1.25) + .5 * (W(X * .9, dep * 11 + 700) - .5), .12, 1); c = c + (snow * sh)[..., None].astype(np.float32) * np.array(lit, np.float32)
        c = c + np.exp(-np.maximum(E, 0) / mw)[..., None].astype(np.float32) * np.array(mist, np.float32); s.front(al, c); s.ridge = e; return e
    def lights(s, az0=-60, az1=60, el0=.05, el1=.5, n=120, I=.6, warm=.7, rad=.7, clump=0., cols=None, slope=False):
        """a town far away: many small lamps; slope = they climb up the last ridge"""
        r = s.r; a = r.uniform(az0, az1, n)
        if clump: k = r.uniform(az0, az1, max(2, n // 14)); a = k[r.integers(len(k), size=n)] + r.normal(size=n) * clump
        e = el0 + (el1 - el0) * r.random(n) ** 2.2
        if slope: e = np.interp(a, s.az / DEG, s.ridge) * r.uniform(.03, .80, n) ** 1.4
        P = np.array([[1., .55, .20], [1., .78, .48], [.85, .95, 1.]] if cols is None else cols); w = r.random(n); j = np.where(w < warm, r.integers(0, 2, n) if cols is None else r.integers(0, len(P), n), len(P) - 1); s.dots(a, e, np.full(n, rad), P[j], I * r.lognormal(-.4, .7, n))
    def skyline(s, az0=-60, az1=60, n=60, hmin=1.2, hmax=6., lit=.30, I=.9, base=(.012, .012, .016), glow=(.05, .035, .025), beacons=5, peak=0., pw=25., el=0., blink=(1, .25), wmin=1.2, wmax=3.4, tone=None):
        """towers with lit windows; higher around azimuth `peak`; red lamps on the highest ones"""
        r = s.r; X0 = s.a0 / DEG; s.glow((az0 + az1) / 2, el, (az1 - az0) / 2.2, 5., glow); A = np.zeros((NE, NA), np.float32); C = np.zeros((NE, NA, 3), np.float32); tops = []; o = int(s.rw(el))
        tones = np.array([[1., .74, .42], [1., .86, .62], [.90, .95, 1.], [.70, .85, 1.]]) if tone is None else np.array(tone)
        for k in range(n):
            a = r.uniform(az0, az1); w = r.uniform(wmin, wmax); h = hmin + (hmax - hmin) * r.random() ** 1.7 * (.22 + .78 * math.exp(-((a - peak) / pw) ** 2)); c0, c1 = int(s.c(a - w / 2)), int(s.c(a + w / 2)); r1 = o + int(h * 10); f = r.uniform(.55, 1.2); c0, c1 = max(c0, 0), min(c1, NA)
            if c1 - c0 < 4: continue
            A[o:r1, c0:c1] = 1; C[o:r1, c0:c1] = np.array(base) * f; tn = tones[r.integers(len(tones))]; L = lit * r.uniform(.35, 1.5); px, py = r.integers(2, 4), r.integers(2, 4); off = r.integers(0, 2)
            for y in range(o + 2, r1 - 2, py):
                row = r.random() < .08
                for x in range(c0 + 1 + off, c1 - 1, px):
                    if row or r.random() < L: C[y, x] += tn * I * r.lognormal(-.75, .55)
            if r.random() < .30: C[r1 - 2:r1, c0:c1] += tn * I * r.uniform(.2, .8)                                    # lit crown
            if r.random() < .10: C[o + 2:r1, c0] += np.array([[.2, .6, 1.], [1., .3, .45], [.3, 1., .7]][r.integers(3)]) * I * .5             # lit edge
            tops.append((h, (c0 + c1) / 2, r1))
        s.front(A, C); tops.sort(reverse=True); B = np.array([[x, y + 3, .9, 1., .05, .04] for _, x, y in tops[:beacons]]).reshape(-1, 6); per, duty = blink
        if len(B): s.pulse(B, per, duty, 2.2)
    def pulse(s, B, n=4, duty=.35, I=2., soft=.09):
        """red lamps that all go on and off together, n times in 14 s"""
        r0, r1 = B[:, 1].min() - 6, B[:, 1].max() + 7; c0, c1 = B[:, 0].min() - 6, B[:, 0].max() + 7; r0, c0, r1, c1 = max(0, int(r0)), max(0, int(c0)), min(NE, int(r1)), min(NA, int(c1)); im = np.zeros((r1 - r0, c1 - c0, 3), np.float32); splat(im, B, r0, c0); im *= I; T = DUR / n
        s.on = lambda t: float(sm(0, soft, t % T) * (1 - sm(duty * T, duty * T + soft * 2, t % T)))
        s.move(lambda t: im * s.on(t) if s.on(t) > 0 else None, r0, r1, c0, c1)
    def turbines(s, P=None, n=9, az0=-40, az1=40, el0=1.2, el1=4., cyc=4, duty=.42, I=2.6, tower=(.010, .011, .014), blades=False, turn=3, mid=False):
        """a wind farm: the red lamps of all machines blink in the same moment"""
        r = s.r; P = P or [[r.uniform(az0, az1), el0 + (el1 - el0) * r.random() ** 1.6] for _ in range(n)]; P = sorted(P, key=lambda p: p[1]); A = np.zeros((NE, NA), np.float32)
        for a, h in P: strip(A, np.array([[s.c(a), s.rw(-.5), .055 * h * 10 * .5 + .25, 1.], [s.c(a), s.rw(h), .028 * h * 10 * .5 + .2, 1.]]), False)
        s.front(A, np.array(tower))
        if blades:
            for k, (a, h) in enumerate(P):
                R = h * .62 * 10; x, y = float(s.c(a)), float(s.rw(h)); ph = r.uniform(0, 6.28); n_ = turn * (1 if k % 3 else 2); b = int(R + 3); r0, c0 = int(y) - b, int(x) - b
                if c0 < 0 or c0 + 2 * b > NA or r0 < 0: continue
                def f(t, x=x, y=y, R=R, ph=ph, n_=n_, b=b, r0=r0, c0=c0):
                    Q = np.zeros((2 * b, 2 * b), np.float32)
                    for j in range(3): q = ph + 2 * math.pi * (n_ * t / DUR + j) / 3; strip(Q, np.array([[x - c0, y - r0, .03 * R + .25, 1.], [x - c0 + R * math.sin(q), y - r0 + R * math.cos(q), .25, .8]]), False)
                    return Q * .92, tower
                s.move(f, r0, r0 + 2 * b, c0, c0 + 2 * b)
        B = np.array([[s.c(a), s.rw(h) + .8, .75 + .10 * h, 1., .035, .02] for a, h in P] + ([[s.c(a), s.rw(h * .5), .6, .4, .014, .008] for a, h in P] if mid else [])); s.pulse(B, cyc, duty, I)
    def ship(s, az=20, w=3., el=.05, I=.8, deck=4, col=(1., .84, .58)):
        """a lit ship standing off the coast"""
        r = s.r; a, e = [], []
        for d in range(deck):
            k = 1 - .16 * d; x = np.arange(-w / 2 * k, w / 2 * k, .16 + .02 * d); a += list(az + x + .1 * d); e += [el + .18 + .15 * d] * len(x)
        x0, x1, y0, y1 = int(s.c(az - w * .62)), int(s.c(az + w * .62)), int(s.rw(el)), int(s.rw(el + .16)); A = np.zeros((NE, NA), np.float32); A[y0:y1, x0:x1] = 1; A[y1:y1 + deck * 2, int(s.c(az - w * .5)):int(s.c(az + w * .5))] = 1; s.front(A, (.006, .006, .008)); s.dots(a, e, np.full(len(a), .6), np.tile(np.array(col), (len(a), 1)), I * r.uniform(.4, 1.1, len(a)))
    def bridgefar(s, az0=-30, az1=10, el=.9, h=3.4, n=2, I=.8, col=(.9, .95, 1.), cars=26, deck=(.9, .62, .3)):
        """a long hanging bridge across the water: lamps on the cables, small car lights crawling over it"""
        W = (az1 - az0); T = [az0 + W * (k + .5) / n for k in range(n)]; A = np.zeros((NE, NA), np.float32); strip(A, np.array([[s.c(az0), s.rw(el), .7, 1.], [s.c(az1), s.rw(el), .7, 1.]]), False)
        for a in T: strip(A, np.array([[s.c(a), s.rw(0), .9, 1.], [s.c(a), s.rw(el + h), .7, 1.]]), False)
        s.front(A, (.02, .021, .026)); a, e, c, i = [], [], [], []
        for x in np.arange(az0, az1, .26):
            d = min(abs(x - q) for q in T) / (W / n / 2); y = el + .25 + (h - .3) * (1 - min(1., d)) ** 2; a.append(x); e.append(y); c.append(col); i.append(I * .55)
        for x in np.arange(az0, az1, .62): a.append(x); e.append(el + .12); c.append(deck); i.append(I * .8)
        s.dots(a, e, np.full(len(a), .62), np.array(c), np.array(i)); B = np.array([[s.c(q), s.rw(el + h) + 1, .9, 1., .05, .03] for q in T]); s.pulse(B, 7, .4, 1.8); r = s.r; ph = r.uniform(0, W, cars); dr = np.where(r.random(cars) < .5, 1, -1); m = r.integers(1, 3, cars); r0, r1, c0, c1 = s.rw(el) - 4, s.rw(el) + 7, s.c(az0) - 3, s.c(az1) + 3; r0, c0 = int(max(0, r0)), int(max(0, c0))
        def f(t):
            im = np.zeros((int(r1) - r0, int(c1) - c0, 3), np.float32); x = az0 + (ph + dr * m * W * .5 * (t / DUR * 2 % 1 if False else t / DUR)) % W; k = np.clip(np.minimum(x - az0, az1 - x) / 1.5, 0, 1); C_ = np.where(dr[:, None] > 0, np.array([[1., .08, .05]]), np.array([[1., .95, .8]])) * (I * .7 * k)[:, None]
            splat(im, np.column_stack([s.c(x), np.full(cars, s.rw(el + .02)), np.full(cars, .6), C_]), r0, c0); return im
        return f, (r0, int(r1), c0, int(c1))
    def castle(s, az=16, el=3.4, w=5., I=.32, col=(1., .66, .30)):
        """an old castle on the hill, lit from below"""
        x0 = float(s.c(az)); y0 = float(s.rw(el)); k = w * 10 / 50.; A = np.zeros((NE, NA), np.float32); C = np.zeros((NE, NA), np.float32); X = np.arange(NA)[None]; Y = np.arange(NE)[:, None]; T = np.tile(tile(s.ep["seed"] + 3, 256, 1.2, 6), (3, 6))[:NE, :NA]
        for a, b, h, roof in ((-25, 25, 7, 0), (-20, -12, 15, 7), (-6, 7, 19, 0), (10, 17, 24, 11), (18, 24, 12, 6), (-3, 1, 27, 9)):
            q = (X > x0 + a * k) & (X < x0 + b * k) & (Y > y0 - 6) & (Y < y0 + h * k); A[q] = 1; m = (a + b) / 2 * k; ww = (b - a) / 2 * k; u = (X - x0 - m) / ww; C[q] = ((.16 + .95 * np.exp(-(Y - y0 + 2) / (9. * k))) * (1.05 - .55 * np.abs(u + .25) ** 1.6) * (.72 + .5 * T))[q] * (.62 + .10 * (a % 5))
            if roof: m = (a + b) / 2 * k; ww = (b - a) / 2 * k + 1; q = (np.abs(X - x0 - m) < ww * (1 - (Y - y0 - h * k) / (roof * k))) & (Y >= y0 + h * k) & (Y < y0 + (h + roof) * k); A[q] = 1; C[q] = .10
        s.front(cv2.GaussianBlur(A, (0, 0), .6), cv2.GaussianBlur(C, (0, 0), .6)[..., None] * np.array(col) * I); s.glow(az, el + .5, w * .8, 2.2, np.array(col) * I * .16)
    def refinery(s, az0=-12, az1=26, n=26, hmax=5.5, I=1., flare=None, steam=6, burst=None):
        """a plant that works all night: ladders of lamps, white steam, one flame"""
        r = s.r; s.glow((az0 + az1) / 2, 1.5, (az1 - az0) * .55, 4.5, np.array([.11, .055, .018]) * I); A = np.zeros((NE, NA), np.float32); a, e, c, i = [], [], [], []; P = []
        for k in range(n):
            x = r.uniform(az0, az1); h = .8 + (hmax - .8) * r.random() ** 1.8; w = r.uniform(.25, 1.3) if h < hmax * .6 else r.uniform(.2, .5); A[int(s.rw(-.5)):int(s.rw(h)), max(0, int(s.c(x - w / 2))):int(s.c(x + w / 2)) + 1] = 1; P.append((x, h))
            for y in np.arange(.25, h, r.uniform(.28, .5)):
                for z in ((x - w / 2, x + w / 2) if w > .45 else (x,)):
                    if r.random() < .82: a.append(z); e.append(y); c.append([[1., .62, .25], [1., .80, .5], [.82, .95, 1.]][r.choice(3, p=[.45, .35, .2])]); i.append(r.lognormal(-.6, .45))
        s.front(A, (.012, .010, .009))
        T = tile(s.ep["seed"] + 5, 512, 2.4, 3)
        for k in range(steam):
            x, h = P[r.integers(len(P))]; X = (s.az[None] / DEG - x); Y = np.maximum(s.el[:, None] / DEG - h, 0); w = .30 + .42 * Y; n_ = cv2.remap(T, ((X * 26 + Y * 12 + 90 * k) % 512).astype(np.float32), ((Y * 22 + 37 * k) % 512 * np.ones((1, NA))).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP); d = np.exp(-((X - .5 * Y - .12 * np.sin(Y * 2 + k)) / w) ** 2) * np.exp(-Y / 3.4) * (Y > 0) * sm(.2, .7, n_); s.front(d * .55, np.array([.16, .10, .055]) * I)
        s.dots(a, e, np.full(len(a), .62), np.array(c), np.array(i) * .75 * I)
        if flare:
            x, h = flare; A = np.zeros((NE, NA), np.float32); strip(A, np.array([[s.c(x), s.rw(0), .8, 1.], [s.c(x), s.rw(h), .5, 1.]]), False); s.front(A, (.012, .010, .009)); X0, Y0 = float(s.c(x)), float(s.rw(h)); p = r.uniform(0, 6.28, 9); w = 2 * math.pi / DUR; r0, r1, c0, c1 = max(0, int(Y0) - 110), int(Y0) + 170, max(0, int(X0) - 170), int(X0) + 170; yy, xx = np.mgrid[r0:r1, c0:c1]; d = np.hypot(xx - X0, yy - Y0); g = ((np.exp(-d / 17.) + .22 * np.exp(-d / 60.)) * np.clip((165 - d) / 80, 0, 1) * np.clip((yy - r0) / 60., 0, 1))[..., None].astype(np.float32) * np.array([.30, .12, .025], np.float32) * I
            fl = lambda t: .78 + .10 * math.sin(w * 9 * t + p[0]) + .09 * math.sin(w * 23 * t + p[1]) + .07 * math.sin(w * 41 * t + p[2]) + (burst[2] * math.exp(-(((t - burst[0] + 7) % DUR - 7) / burst[1]) ** 2) if burst else 0.)
            def f(t):
                im = g * fl(t); q = np.linspace(0, 1, 9); L = 13. * (.8 + .5 * (fl(t) - .7)); sx = X0 + 4.5 * q ** 1.4 * L / 9 + q * 2.4 * np.array([math.sin(w * (13 + 2 * j) * t + p[j] - 3 * v) for j, v in enumerate(q)]); splat(im, np.column_stack([sx, Y0 + 1.5 + q * L, 2.3 * (1 - q) ** .7 + .8, (1.9 * (1 - .5 * q))[:, None] * np.array([[1., .46, .10]]) * I * fl(t)]), r0, c0); return im
            s.move(f, r0, r1, c0, c1); s.ambs.append(lambda t: np.array([.006, .0024, .0006]) * I * (fl(t) - .4))
    # ---- moving
    def cars_on(s, **k): f, w = s.bridgefar(**k); s.move(f, *w)
    def lighthouse(s, az=20., el=2.6, D=700., per=2, ph=0., I=1., bw=1.7, col=(1., .95, .82), up=26., amb=1., tower=True):
        """the beam goes round `per` times in 14 s; when it points at us the lamp flares up"""
        col = np.array(col, np.float32)
        if tower:
            A = np.zeros((NE, NA), np.float32); C = np.zeros((NE, NA), np.float32); X0 = float(s.c(az)); w = 420 / D * 5; strip(A, np.array([[X0, s.rw(0), w * .95, 1.], [X0, s.rw(el) - w * .3, w * .62, 1.]]), False); strip(A, np.array([[X0, s.rw(el) - w * .2, w * .9, 1.], [X0, s.rw(el) + w * .2, w * .75, 1.]]), False); yy = np.arange(NE)[:, None]; C[:] = np.where(((yy - s.rw(0)) / (s.rw(el) - s.rw(0) + 1e-6) * 5 % 2) < 1, .055, .018); s.front(A, C[..., None] * np.array([1., .93, .85]))
        bt = math.tan(bw * DEG); d = 5. * 1.022 ** np.arange(0, 290); X0, Y0 = float(s.c(az)), float(s.rw(el))
        def turn(t): x = (t * per / DUR + ph) % 1; return 2 * math.pi * (x - 1 if x > .5 else x)
        def f(t):
            th = turn(t); B = np.zeros((NE, NA), np.float32)
            for q in (-1.5, -.5, .5, 1.5):                                          # the lamp turns on while the shutter is open: no single bright frame
                phi = az * DEG + math.pi + turn(t + q / 30); x = D * math.sin(az * DEG) + d * math.sin(phi); z = D * math.cos(az * DEG) + d * math.cos(phi); h = np.maximum(np.hypot(x, z), 1.); a = np.arctan2(x, z); e = np.arctan2(math.tan(el * DEG) * D + d * .012, h); r = (1.4 + d * bt)
                sn = np.abs(x / h * math.cos(phi) - z / h * math.sin(phi)); R = np.arctan(r / h) / ST; val = .075 * I / (r * np.maximum(sn, .10)) * np.exp(-d / 1300.); u = np.unwrap(a); ok = (R < 260) & (z > -40)
                V = np.column_stack([(u - s.a0) / ST, (e - E0) / ST, R, np.where(ok, val, 0.)]); V = V[(V[:, 0] > -400) & (V[:, 0] < NA + 400) & (V[:, 1] < NE + 300)]
                if len(V) > 1: b = np.zeros((NE, NA), np.float32); strip(b, V.astype(np.float64), True); B += b
            fl = 1 / (1 + (th / .155) ** 4) * (.35 + .65 * math.exp(-(th / .10) ** 2)); im = np.minimum(B, .5)[..., None] * col
            yy, xx = np.ogrid[:NE, :NA]; q = np.hypot(xx - X0, yy - Y0).astype(np.float32); im += ((.30 * np.exp(-q / 3.) + .035 * np.exp(-q / 22.)) * (.35 + 5. * fl) * I + fl * .045 * np.exp(-q / 170.) * I)[..., None] * col; return im
        s.move(f); s.ambs.append(lambda t: col * .020 * amb * math.exp(-(turn(t) / .16) ** 2)); s.flash = [((k - ph) % per) * DUR / per for k in range(per)]
    def lightning(s, ev, K=60.):
        """silent flashes far away, clouds lit from inside. ev rows = time, azimuth, elevation, width deg, strength, bolt 0/1"""
        T = tile(s.ep["seed"] * 3 + 9, 1024, 2.7, 3); el = np.maximum(s.el, 1.2 * DEG)[:, None]; ct = 1 / np.tan(el); n = cv2.remap(T, ((ct * np.sin(s.az[None]) * K) % 1024).astype(np.float32), ((ct * np.cos(s.az[None]) * K) % 1024).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP); n2 = cv2.remap(T, ((s.az[None] / DEG * 9 + 400) * np.ones((NE, 1)) % 1024).astype(np.float32), ((s.el[:, None] / DEG * 15) * np.ones((1, NA)) % 1024).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP); n = .4 * n + .6 * n2; r = s.r
        for t0, az, e, w, I, bolt in ev:
            A = s.az[None] / DEG - az; E = s.el[:, None] / DEG - e; q = np.exp(-(A / w) ** 2 - (E / (w * .55)) ** 2) + .22 * np.exp(-(A / (w * 2.4)) ** 2 - (E / (w * 1.3)) ** 2); g = (q * (.10 + 1.7 * sm(.30, .85, n) ** 1.5) * sm(-.3, 1.5, s.el[:, None] / DEG)).astype(np.float32); B = np.zeros((NE, NA), np.float32)
            if bolt:
                x, y = float(s.c(az)) + r.uniform(-8, 8), float(s.rw(e)); V = [[x, y, 1., 1.]]
                while y > s.rw(.2): x += r.normal() * 3.4; y -= r.uniform(2, 5); V.append([x, y, .75, 1.])
                strip(B, np.array(V), True)
                for _ in range(3):
                    k = r.integers(3, max(4, len(V) - 3)); x, y = V[k][:2]; dx = r.choice([-1, 1]) * r.uniform(1.5, 3.2); W = [[x, y, .7, .5]]
                    for j in range(r.integers(5, 12)): x += dx + r.normal() * 2.4; y -= r.uniform(1, 3.4); W.append([x, y, .55, .45 * (1 - j / 12)])
                    strip(B, np.array(W), True)
            L = g[..., None] * np.array([.62, .70, 1.], np.float32) * I + B[..., None] * np.array([.85, .9, 1.], np.float32) * 2.2 * I; d2 = r.uniform(.30, .42); a2 = r.uniform(.5, .8)
            fl = lambda t, t0=t0, d2=d2, a2=a2: (lambda u: (min(1., u / .035) * math.exp(-u / .16) if u < 3 else 0.) + (a2 * min(1., (u - d2) / .05) * math.exp(-(u - d2) / .30) if d2 < u < 5 else 0.))((t - t0) % DUR)
            s.move(lambda t, L=L, fl=fl: L * fl(t) if fl(t) > .004 else None); s.ambs.append(lambda t, fl=fl, I=I: np.array([.030, .035, .050]) * I * fl(t))
        s.fl_t = [e[0] for e in ev]
    def fireworks(s, ev, el0=.4, grav=.55):
        """small bursts behind the hills, too far to hear. ev rows = time, azimuth, elevation, radius deg, colour index, count"""
        r = s.r; PAL = np.array([[1., .62, .22], [1., .16, .14], [.25, .55, 1.], [.35, 1., .45], [1., .92, .78], [.85, .35, 1.], [1., .45, .7]]); X = []
        for t0, az, e, R, c, n in ev:
            z = r.uniform(-1, 1, n); p = r.uniform(0, 6.28, n); q = np.sqrt(1 - z * z); D_ = np.stack([q * np.cos(p), z], 1) * r.uniform(.86, 1.05, n)[:, None]; X.append((t0, az, e, R, PAL[int(c)], D_, r.uniform(.8, 1.25, n), r.uniform(0, 6.28, n)))
        a = [x[1] for x in X]; m = max(x[3] for x in X) + 6.; c0, c1, r0, r1 = s.c(min(a) - m), s.c(max(a) + m), s.rw(-.5), s.rw(max(x[2] for x in X) + m); c0, r0, c1, r1 = max(0, int(c0)), max(0, int(r0)), min(NA, int(c1)), min(NE, int(r1)); yy, xx = np.ogrid[r0:r1, c0:c1]
        def f(t):
            im = np.zeros((r1 - r0, c1 - c0, 3), np.float32)
            for t0, az, e, R, col, D_, sp, ph in X:
                u = (t - t0) % DUR; x0, y0 = float(s.c(az)), float(s.rw(e))
                if u > DUR - 1.: k = (u - DUR + 1.); y = el0 + (e - el0) * (1 - (1 - k) ** 2); splat(im, np.array([[x0 + 1.2 * math.sin(k * 9), s.rw(y) - j * 1.6, .7, 1. * (1 - j / 5), .6 * (1 - j / 5), .25 * (1 - j / 5)] for j in range(5)]), r0, c0)
                elif u < 3.2:
                    for back in (0., .05, .10, .16):                                   # short tails
                        v = u - back
                        if v <= 0: continue
                        k = R * 10 * (1 - np.exp(-2.6 * v * sp)); br = np.exp(-(v / (1.05 * sp)) ** 2) * np.where(v > .9, .55 + .45 * np.sin(ph + v * 40), 1.) * (1 - back * 4.5) * .8; w = min(1., v / .5); C_ = (np.array([1., .95, .8]) * (1 - w) + col * w)[None] * np.maximum(br, 0)[:, None]; splat(im, np.column_stack([x0 + D_[:, 0] * k, y0 + D_[:, 1] * k - grav * 10 * v * v * .5, np.full(len(k), .72), C_]), r0, c0)
                    g = math.exp(-u / .5); h = np.hypot(xx - x0, yy - y0); im += (.10 * g * R / 2.5 * np.exp(-h / (R * 11)) * np.clip(1 - (h / ((R + 5.5) * 10)) ** 2, 0, 1) ** 2)[..., None].astype(np.float32) * col.astype(np.float32)
            return im
        s.move(f, r0, r1, c0, c1); s.ambs.append(lambda t: sum((x[4] * .012 * x[3] / 2.5 * math.exp(-((t - x[0]) % DUR) / .55) for x in X), np.zeros(3))); s.boom = [(x[0], x[3]) for x in X]
    def aurora(s, bands, I=1., peak=None, lo=2., hi=11.):
        """bands rows = distance km, bend1, k1, phase1, turns1, bend2, k2, phase2, turns2, width km, strength; peak = [time, seconds, gain]"""
        B = np.array(bands, np.float64); NX = s.r.random(4096); NX = np.convolve(np.r_[NX, NX[:2]], [.25, .5, .25], "valid")[:4096]; NX = np.clip((NX - .5) * 1.9 + .5, 0, 1); r0 = int(s.rw(lo)); h, w = (NE - r0) // 4, NA // 4
        def gain(t):
            if not peak: return I
            d = (t - peak[0] + 7) % DUR - 7; return I * (1 + peak[2] * math.exp(-(d / peak[1]) ** 2))
        def f(t): O = np.zeros((h, w, 3)); curtain(O, s.a0 + 1.5 * ST, 4 * ST, E0 + (r0 + 1.5) * ST, 4 * ST, B, NX, t, lo * DEG, hi * DEG); return cv2.resize(O.astype(np.float32), (NA, NE - r0), interpolation=cv2.INTER_CUBIC).clip(0) * .010 * gain(t)
        s.move(f, r0, NE); s.ambs.append(lambda t: np.array([.0010, .0052, .0026]) * gain(t))
    def wheel(s, az=14, el=4.2, rad=3.6, n=20, turn=1, I=.8, pal=((1., .25, .5), (.3, .6, 1.), (1., .75, .3), (.4, 1., .8))):
        """a big wheel at the shore; it turns by whole spokes in 14 s and its colours run from the middle outwards"""
        PAL = np.array(pal); X0, Y0, R = float(s.c(az)), float(s.rw(el)), rad * 10; A = np.zeros((NE, NA), np.float32)
        for d in (-1, 1): strip(A, np.array([[X0, Y0, .7, 1.], [X0 + d * R * .45, s.rw(-.2), .9, 1.]]), False)
        s.front(A, (.05, .045, .05)); r0, r1, c0, c1 = max(0, int(Y0 - R - 8)), int(Y0 + R + 9), int(X0 - R - 8), int(X0 + R + 9)
        def f(t):
            im = np.zeros((r1 - r0, c1 - c0, 3), np.float32); q = 2 * math.pi * (np.arange(n) + turn * t / DUR) / n; S = []
            for k in range(n):
                for j, u in enumerate(np.linspace(.12, .94, 9)):
                    c = (t / DUR * 4 - u * 1.2) % 1 * len(PAL); i0 = int(c); m = c - i0; m = float(sm(.6, 1., m)); C_ = PAL[i0 % len(PAL)] * (1 - m) + PAL[(i0 + 1) % len(PAL)] * m; S.append([X0 + R * u * math.sin(q[k]), Y0 + R * u * math.cos(q[k]), .7, *(C_ * I * (.35 + .4 * u))])
                S.append([X0 + R * 1.05 * math.sin(q[k]), Y0 + R * 1.05 * math.cos(q[k]), 1.1, *(np.array([1., .9, .7]) * I * .9)])
            for g in np.arange(0, 2 * math.pi, 2 * math.pi / 96): S.append([X0 + R * math.sin(g), Y0 + R * math.cos(g), .7, *(np.array([1., .95, .9]) * I * .6)])
            splat(im, np.array(S), r0, c0); return im
        s.move(f, r0, r1, c0, c1); s.glow(az, el, rad * 1.5, rad * 1.5, np.array([.03, .02, .035]) * I)
    def birds(s, t0=4., t1=13., n=15, az0=30., az1=-34., el0=15., el1=20., gap=.62, size=.42, col=(.012, .014, .022), beat=2.6):
        """wild geese in a loose V, far away against the light"""
        r = s.r; k = (np.arange(n) + 1) // 2 * np.where(np.arange(n) % 2, 1, -1) * 1.; k = np.where(k < 0, k * .72, k); ph = r.uniform(0, 6.28, n); jx, jy = r.normal(size=(2, n)) * .10; c0, c1 = 0, NA; r0, r1 = int(s.rw(min(el0, el1) - 7)), int(s.rw(max(el0, el1) + 7)); d = -1. if az1 < az0 else 1.
        def f(t):
            u = ((t - t0) % DUR) / (t1 - t0)
            if u >= 1: return None
            fd = float(sm(0, .06, u) * (1 - sm(.94, 1., u))); B = np.zeros((r1 - r0, c1 - c0), np.float32); w = 2 * math.pi / DUR; X = az0 + (az1 - az0) * u - d * np.abs(k) * gap + jx + .10 * np.sin(w * 3 * t + ph); Y = el0 + (el1 - el0) * u + k * gap * .42 + jy + .08 * np.sin(w * 4 * t + ph * 2)
            for i in range(n):
                a = .15 + .55 * math.sin(2 * math.pi * round(beat * DUR) * t / DUR + ph[i]); x, y = float(s.c(X[i])) - c0, float(s.rw(Y[i])) - r0; h = size * 10 / 2 * 1.
                strip(B, np.array([[x - h * math.cos(a), y + h * math.sin(a), .22, .55], [x, y, .62, 1.], [x + h * math.cos(a), y + h * math.sin(a), .22, .55]]), False)
            return B * fd * .92, col
        s.move(f, r0, r1, c0, c1)
    def shooting(s, t0=8., az0=16, el0=40, az1=2, el1=27, dur=.75, I=2.2, wd=1.):
        """one shooting star"""
        r0, r1, c0, c1 = int(s.rw(min(el0, el1)) - 12), int(s.rw(max(el0, el1)) + 12), int(s.c(min(az0, az1)) - 12), int(s.c(max(az0, az1)) + 12); c0 = max(0, c0)
        def f(t):
            u = (t - t0) % DUR
            if u > dur + .5: return None
            B = np.zeros((r1 - r0, c1 - c0), np.float32); q = np.linspace(0, 1, 26); h = min(1.15, u / dur); p = h - .42 * q; k = np.where((p > 0) & (p < 1), (1 - q) ** 1.6 * np.sin(np.pi * np.clip(p, 0, 1)) ** .6, 0) * (1 if u < dur else max(0., 1 - (u - dur) / .5)); strip(B, np.column_stack([s.c(az0 + (az1 - az0) * p) - c0, s.rw(el0 + (el1 - el0) * p) - r0, wd * (1.1 - .5 * q), k * I]), True); return B[..., None] * np.array([.92, 1., .95], np.float32)
        s.move(f, r0, r1, c0, c1)
    def satellite(s, t0=.6, t1=12.4, az0=-17., el0=8.5, az1=13., el1=21., I=1.7, col=(1., .97, .90)):
        """the space station: a steady bright dot that does not blink, crosses the sky and goes out in the shadow of the Earth"""
        r0, r1, c0, c1 = int(s.rw(min(el0, el1)) - 40), int(s.rw(max(el0, el1)) + 60), max(0, int(s.c(min(az0, az1)) - 40)), int(s.c(max(az0, az1)) + 40); col = np.array(col)
        def f(t):
            u = ((t - t0) % DUR) / (t1 - t0)
            if u >= 1: return None
            k = float(sm(0, .10, u) * (1 - sm(.80, 1., u))); im = np.zeros((r1 - r0, c1 - c0, 3), np.float32); x, y = float(s.c(az0 + (az1 - az0) * u)), float(s.rw(el0 + (el1 - el0) * u + 4. * math.sin(math.pi * u))); q = col * np.array([1., 1 - .35 * sm(.80, 1., u), 1 - .6 * sm(.80, 1., u)])
            splat(im, np.array([[x, y, 1.05, *(q * I * k)], [x, y, 3.2, *(q * .10 * I * k)], [x, y, 9., *(q * .020 * I * k)]]), r0, c0); return im
        s.move(f, r0, r1, c0, c1)
    def fogsea(s, top=1.2, var=.45, col=(.150, .172, .225), dark=.55, seed=0):
        """the top of a sea of fog at the horizon: soft billows, brighter where the moon stands"""
        T = tile(s.ep["seed"] + 90 + seed, 1024, 2.4, 3); az = (s.az / DEG).astype(np.float32); W = lambda x, y: cv2.remap(T, (np.ones((NE, 1)) * (x % 1024)[None]).astype(np.float32), ((y % 1024)[:, None] * np.ones((1, NA))).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
        E = (s.el / DEG).astype(np.float32); ln = cv2.remap(T, (az * 7 % 1024)[None], np.full((1, NA), 200, np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)[0]; ln2 = cv2.remap(T, (az * 17 % 1024)[None], np.full((1, NA), 640, np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)[0]
        ln, ln2 = cv2.GaussianBlur(ln[None], (0, 0), 5)[0], cv2.GaussianBlur(ln2[None], (0, 0), 3)[0]; e = top * (1 + var * (2.2 * ln - 1.1) + .35 * var * (2 * ln2 - 1)); a = sm(.55, -.35, (E[:, None] - e[None]) / max(.35, .30 * top)); dep = np.maximum(e[None] - E[:, None], 0); n = W(az * 13, E * 95) * .6 + W(az * 34 + 300, E * 210 + 90) * .4
        k = (1 - dark) + dark * (.35 + 1.1 * n) * (.75 + .45 * np.exp(-dep / .8)); m = 1. if not hasattr(s, "mz") else .72 + .60 * np.exp(-((az - s.mz[0]) / 13) ** 2)[None]
        s.front(a, (k * m)[..., None].astype(np.float32) * np.array(col, np.float32))
    def funnel(s, az=0, el=0, w=20, h=6, col=(.05, .05, .06), seed=3, soft=.35):
        """low fog bank with a ragged top"""
        T = tile(s.ep["seed"] + 50 + seed, 1024, 3., 3); X = (s.az[None] / DEG * 14 % 1024 * np.ones((NE, 1))).astype(np.float32); Y = (s.el[:, None] / DEG * 40 % 1024 * np.ones((1, NA))).astype(np.float32); n = cv2.remap(T, X, Y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP); E = s.el[:, None] / DEG - el; a = np.exp(-(np.maximum(E, 0) / (h * (.35 + n))) ** 2) * np.exp(-((s.az[None] / DEG - az) / w) ** 4); s.front(a * (1 - soft * (1 - n)), np.array(col))
