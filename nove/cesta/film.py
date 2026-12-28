"""One picture of the video: the street (scene.py) through the windscreen (glass.py), the inside of the car, the lens and the grain.
Film(ep).frame(f) gives frame f as 1920x1080 BGR; frame(f + 420) is the same picture."""
import os, sys, math; os.environ.setdefault("OPENBLAS_NUM_THREADS", "4")
import numpy as np, cv2, numba
from numba import njit, prange
import scene, glass
from glass import RW, RH
FPS = 30; NF = 420; OX, OY = scene.CX * 2, scene.HZ * 2; FR = scene.F * 2; W1 = 2 * math.pi / 14
WF, WW, WH, WCX, WCY = 115., 322, 428, 161., 206.
def threads(n): cv2.setNumThreads(n); numba.set_num_threads(min(n, numba.config.NUMBA_NUM_THREADS))
threads(int(os.environ.get("VLAKNA", "4")))

@njit(parallel=True, cache=True, fastmath=True)
def dash_mask(m, m2, edge):
    H, W = m.shape
    for x in prange(W):
        for y in range(H): d = (y - edge[x]); m[y, x] = min(1., max(0., d / 9. + .5)); m2[y, x] = max(0., d)

@njit(parallel=True, cache=True, fastmath=True)
def dash_light(E, L, fade):
    """light of the street on the dashboard top; the roof edge and pillars cut it, so patches slide over it.
    fade = metres of road over which a lamp goes behind the roof edge: long, so that no lamp ever switches off in one frame"""
    H, W = E.shape[:2]
    for i in prange(H):
        for j in range(W):
            # dash plane: y=-.33 below the eye, deeper (z .95 -> .55) towards the bottom of the frame
            v = i / (H - 1.); z = .98 - .42 * v; x = (j / (W - 1.) - .5) * .80 * z
            for l in range(L.shape[0]):
                dx = L[l, 0] - x; dy = L[l, 1] + .33; dz = L[l, 2] - z; d2 = dx * dx + dy * dy + dz * dz; di = 1 / math.sqrt(d2); dx *= di; dy *= di; dz *= di
                if dy <= .01: continue
                hr = .72 / dy; q = (L[l, 2] - z - (L[l, 1] + .33) * (.30 - z) / .72) / fade; q = min(1., max(0., q)); k = q * q * (3 - 2 * q)            # roof edge .72 m above the dash
                xp = x + dx * hr * .5; k *= min(1., max(0., (.85 - abs(xp + .1)) * 9))              # pillars
                e = dy * k / (d2 + 2.);
                for c in range(3): E[i, j, c] += L[l, 3 + c] * e

def _tone():
    v = (np.arange(4096) / 4095.) ** 2 * 6; v = 1 - np.exp(-v * 1.9); v = np.where(v > .0012, 1.055 * np.maximum(v, 1e-9) ** (1 / 2.35) - .055, v * 10); v = v - .05 * (1 - v) ** 5
    return np.clip(v * 255 + .5, 0, 255).astype(np.uint8)
TONE = _tone(); DIT = np.random.default_rng(1).random(16)

@njit(parallel=True, cache=True, fastmath=True)
def finish(im, no, no2, gr, gg, gb, sh, out, TONE, dit):
    H, W = out.shape[:2]
    for y in prange(H):
        for x in range(W):
            r, g, b = im[y, x, 0] * gr, im[y, x, 1] * gg, im[y, x, 2] * gb
            # keep the hue of bright lights but let the cores go warm white like a sensor does
            m = max(r, g, b);
            if m > .8: q = min(1., max(0., (g - .06 * r) / (.36 * r + 1e-6))); w = .45 * (1 - math.exp(-(m - .8) * .29)) * (.14 + .86 * q * q * (3 - 2 * q)); r += (m - r) * w; g += (m - g) * w; b += (m - b) * w
            l = .3 * r + .59 * g + .11 * b
            ns = (.0016 + .0105 * math.sqrt(max(l, 0.) + .0004)) * sh
            n0 = no[y, x]
            for c, v in ((0, r), (1, g), (2, b)):
                v = v + ns * (n0 + .30 * no2[y >> 1, x >> 1, c]) * (.55 + .5 * min(1., l * 2))
                q = math.sqrt(max(v, 0.) * (1 / 6.)) * 4095.; out[y, x, 2 - c] = TONE[int(min(q + dit[(x * 7 + y * 13 + c * 5) & 15], 4095.))]

class Film:
    def __init__(s, ep):
        s.ep = ep; s.w = w = scene.World(ep); c = w.cover; s.tun = w.tun > .5; s.has_dash = ep.get("dashboard", True)
        s.g = glass.Glass(ep, rain=lambda t: 0. if c and (t - c[0] + .05) % 14 < c[1] - c[0] + .07 else 1.); s.clean = s.g.dry and not ep.get("drops")
        x = np.arange(RW); e = 1610 + ep.get("dash_y", 0) if s.has_dash else RH + 400; s.edge = (e + 26 * ((x - 700) / 560.) ** 2 + 5 * np.sin(x / 210.)).astype(np.float32)
        s.dm = np.zeros((RH, RW), np.float32); s.dd = np.zeros((RH, RW), np.float32); dash_mask(s.dm, s.dd, s.edge); s.dm = cv2.GaussianBlur(s.dm, (0, 0), 3.0)
        r = np.random.default_rng(5); n = cv2.GaussianBlur(r.normal(size=(RH, RW)).astype(np.float32), (0, 0), 1.6); n /= n.std(); s.grainy = np.clip(1 + .07 * n, .3, 1.9)
        yy, xx = np.mgrid[:1920, :1080].astype(np.float32); s.vig = (1 - .34 * np.clip(((xx - 540) / 980) ** 2 + ((yy - 900) / 1350) ** 2, 0, 1)).astype(np.float32)
        yy = np.linspace(0, 1, RH, dtype=np.float32)[:, None]; s.dof = ((.12 + np.clip((.20 - yy) / .20, 0, 1) * .75 + np.clip((yy - .50) / .28, 0, 1) * .80) * (1. if not s.g.dry else .25))[..., None]
        k = np.zeros((161, 161), np.float32); c_, d_ = math.cos(math.radians(97)), math.sin(math.radians(97))
        for q in np.arange(-80, 80.5, .5): k[int(round(80 + q * d_)), int(round(80 + q * c_))] += (math.exp(-abs(q) / 5) + .35 * math.exp(-abs(q) / 26))
        s.streak = k / k.sum() * ep.get("streak", 1.)
        # dashboard relief: soft roll behind the glass, defroster slot, seam
        d = s.dd; n = np.exp(-d / 34.); xx = np.arange(RW, dtype=np.float32)[None]
        slot = np.clip(1.5 - np.abs(d - 92) / 9., 0, 1) * np.clip((np.abs(xx - 560) < 420) * 1., 0, 1); fins = .55 + .45 * (np.sin(xx / 8.5) > -.2)
        rel = .30 + 1.2 * n + .35 * np.exp(-((d - 112) / 7.) ** 2) * (np.abs(xx - 560) < 425) + .30 * np.exp(-((d - 214) / 5.) ** 2) - .15 * np.exp(-((d - 224) / 6.) ** 2); rel = rel * (1 - slot * (1 - .25 * fins)) * np.exp(-d / 420.)
        s.rel = cv2.GaussianBlur(rel.astype(np.float32), (0, 0), 4.); s.grade = np.array(ep.get("grade", [1., 1., 1.]), float)
        xx, yy = np.meshgrid(np.arange(RW, dtype=np.float32), np.arange(RH, dtype=np.float32)); s.cock = (np.exp(-((xx - 300) / 470) ** 2) * np.clip((yy - 1590) / 330, 0, 1) ** .8 * .75 + .25)[..., None] * np.array(ep.get("cockpit", [.0068, .0078, .0094]), np.float32)          # the instruments shine on the dashboard from below
        s.heat = None                                                                     # rear window: the thin heating wires in the glass, out of focus
        if ep.get("rear"): d = (yy - 60 - 15 * ((xx - 560) / 560) ** 2) % 112; s.heat = (1 - .40 * np.exp(-((d - 56) / 2.6) ** 2) * np.clip((np.abs(xx - 560) < 900) * 1., 0, 1))[..., None].astype(np.float32)
        s.exp = s.exposure(); s.DE = s.dash_all() if s.has_dash else None
    def spring(s, tgt, k=34., d=7.6):
        """a lens that hunts a little: small overshoot, closed circle"""
        y = v = 0.; o = np.zeros(NF)
        for i in range(3 * NF):
            for _ in range(4): v += ((tgt[i % NF] - y) * k - v * d) / FPS / 4; y += v / FPS / 4
            o[i % NF] = y
        return o
    def exposure(s):
        """the phone opens up a little under the bridge and closes again afterwards"""
        tgt = np.zeros(NF); c = s.w.cover
        for i in range(NF): t = i / FPS; tgt[i] = (-.55 if s.tun else .5) if c and (t - c[0] - .1) % 14 < c[1] - c[0] - .05 else 0.
        y = 0.; o = np.zeros(NF)
        for i in range(2 * NF): y += (tgt[i % NF] - y) * (1 - math.exp(-1 / FPS / .45)); o[i % NF] = y
        # focus: 1 = on the drops (street soft), 0 = on the street. In the tunnel the glass is dry, so the phone looks through it
        s.foc = np.ones(NF) * s.ep.get('focus', 1.)
        if s.tun and c[1] - c[0] < 13: s.foc = s.spring(np.array([0. if (i / FPS - c[0] - .9) % 14 < c[1] - c[0] - .15 else 1. for i in range(NF)]) * s.ep.get('focus', 1.))
        if "pull" in s.ep: p = np.array(s.ep["pull"], float); s.foc = s.spring(np.array([p[np.searchsorted(p[:, 0], i / FPS, side="right") - 1, 1] for i in range(NF)]))     # [[time, focus], ...]: the phone changes what it looks at
        return np.exp(o * .7) * s.ep.get("gain", 1.)
    def dash_all(s, sig=7.):
        """lamp light on the dashboard for the whole circle, softened over neighbouring frames so that nothing blinks"""
        A = np.stack([s.dashE(i / FPS) for i in range(NF)]).astype(np.float32); f = np.fft.rfftfreq(NF).reshape(-1, 1, 1, 1)
        return np.maximum(np.fft.irfft(np.fft.rfft(A, axis=0) * np.exp(-2 * (np.pi * f * s.ep.get('dash_soft', sig)) ** 2), NF, axis=0), 0).astype(np.float32)
    def dashE(s, tm):
        """lamp light on the dashboard at one moment, 60x40"""
        w = s.w; z0 = float(w.z(tm)); ld = w.cars_dyn(tm)[6]; b0, b1 = w.br; LB = b1 - b0
        A = np.concatenate([w.rel(w.ld, tm, 7), np.array(ld, float).reshape(-1, 7)]) if len(w.ld) or len(ld) else np.zeros((0, 7)); a = A[(A[:, 2] < 40) & (A[:, 2] > -13)].copy()
        def ins(Z, wd=1e-3): d = (Z - b0) % w.L; q = np.clip(np.where(d < LB, np.minimum(d, LB - d), -np.minimum(d - LB, w.L - d)) / wd + .5, 0, 1) * (w.cover is not None); return q * q * (3 - 2 * q)
        me = ins(np.array([z0]), 10.)[0]
        if len(a): a[:, 3:6] *= ((1 - .94 * np.abs(ins(a[:, 2] + z0) - me)) * np.clip((40 - a[:, 2]) / 10, 0, 1))[:, None]; a[:, 0] -= w.Xc; a[:, 1] -= w.Yc
        E = np.zeros((60, 40, 3), np.float64); dash_light(E, a, max(6., w.v) * s.ep.get('dash_fade', .42)); return E + (w.amb0 * .5 + w.pan.amb(tm)) * s.ep.get("dash_sky", .5) * np.linspace(1.4, .3, 60)[:, None, None]
    def frame(s, f):
        t = f / FPS; i = f % NF; tm = i / FPS; ep = s.ep
        fo = float(np.clip(s.foc[i], 0, 1.2)); B = s.w.render(tm, Rc=1.6 + (s.w.Rc - 1.6) * fo)
        q = cv2.resize(np.minimum(B, 3.), (140, 248), interpolation=cv2.INTER_AREA)
        hal = cv2.GaussianBlur(q, (0, 0), 5) * .10 + cv2.GaussianBlur(q, (0, 0), 16) * .075 + cv2.GaussianBlur(q, (0, 0), 40) * .05
        h4 = np.minimum(cv2.resize(np.maximum(B - .55, 0), (280, 496), interpolation=cv2.INTER_AREA), 4.); h4 = h4 * .72 + h4.max(2, keepdims=True) * np.array([.28, .20, .13], np.float32); st = cv2.filter2D(h4, -1, s.streak)
        hal = cv2.resize(hal, (scene.HW, scene.HH), interpolation=cv2.INTER_CUBIC) + cv2.resize(st, (scene.HW, scene.HH), interpolation=cv2.INTER_LINEAR) * .26
        B = (B + hal).astype(np.float32); Bm = cv2.GaussianBlur(B, (0, 0), 9)
        if s.clean: out = cv2.resize(B, (RW, RH), interpolation=cv2.INTER_LINEAR) * .94 + cv2.resize(Bm, (RW, RH), interpolation=cv2.INTER_LINEAR) * .10
        else:
            wd = s.w.render(tm, f=WF, W=WW, H=WH, cx=WCX, cy=WCY, sub=1, wide=True)
            age = s.g.wipe_age(tm); wr = np.zeros_like(age) + ep.get("haze", 1.2) if s.g.dry else (s.g.wet(tm) - s.g.wet(tm - age) if s.tun else age); h, r = s.g.maps(f); h = cv2.GaussianBlur(h, (0, 0), .75); wr = wr.astype(np.float32)
            out = np.empty((RH, RW, 3), np.float32); W2 = cv2.GaussianBlur(wd, (0, 0), 2.5)
            glass.compose(B, Bm.astype(np.float32), wd, W2, h, r, s.g.mist, s.g.mth if not s.g.dry else s.g.mth * .15, s.g.clr, float(s.g.wet(f / FPS)) if not s.g.dry else 0., age, wr, FR, s.g.fx, s.g.fy, float(ep.get('film_decay', 2.)), FR, WCX, WCY, WF, OX, OY, out)
        so = cv2.resize(cv2.GaussianBlur(cv2.resize(out, (RW // 2, RH // 2), interpolation=cv2.INTER_AREA), (0, 0), 1.5), (RW, RH), interpolation=cv2.INTER_LINEAR); dof = np.clip(s.dof + (0. if s.clean else (1 - min(fo, 1.))), 0, 1); out = out * (1 - dof) + so * dof
        if s.heat is not None: out = out * s.heat
        bl = s.g.blade(tm, 1 / 32.) if not s.g.dry else None
        if bl is not None: out *= (1 - .96 * bl[..., None])
        if s.has_dash:                                                                # inside of the car
            y0 = 1560 + ep.get("dash_y", 0); Ef = cv2.resize(s.DE[i], (RW, RH - y0), interpolation=cv2.INTER_CUBIC); hz = B[600:760].mean((0, 1))                    # soft light from outside on the edge
            ds = np.zeros((RH, RW, 3), np.float32); dd = s.dd[y0:]; ds[y0:] = (np.maximum(Ef, 0) * ep.get('dash', .075) + hz * (.012 + .07 * np.exp(-dd / 16.))[..., None] + np.array([.0011, .0012, .0015]) + s.cock[y0:]) * s.grainy[y0:, :, None]
            ds[y0:] *= s.rel[y0:, :, None]; m = s.dm[..., None]; out = out * (1 - m) + ds * m
        # hand: the phone floats a little against the glass
        w = W1; tx = 5.5 * math.sin(w * 2 * t) + 2.4 * math.sin(w * 5 * t + 1) + .7 * math.sin(w * 23 * t); ty = 6 * math.sin(w * t + 1) + 2.6 * math.sin(w * 6 * t) + .8 * math.sin(w * 29 * t + 2); ro = .0035 * math.sin(w * t + 2) + .0012 * math.sin(w * 4 * t)
        M = np.array([[math.cos(ro), -math.sin(ro), 0], [math.sin(ro), math.cos(ro), 0]]); c = M[:, :2] @ np.array([560, 992.]); M[:, 2] = [540 - c[0] + tx, 960 - c[1] + ty]
        im = cv2.warpAffine(out, M, (1080, 1920), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        lu = cv2.GaussianBlur(im, (0, 0), 1.3); im = np.maximum(im + (im - lu) * .22, 0) * s.vig[..., None]
        rg = np.random.default_rng(i + 9); no = rg.standard_normal((1920, 1080), np.float32); no = cv2.GaussianBlur(no, (0, 0), .75) * 2.2
        no2 = cv2.resize(cv2.GaussianBlur(rg.standard_normal((270, 160, 3), np.float32), (0, 0), .8) * 2., (540, 960), interpolation=cv2.INTER_LINEAR)
        o = np.empty((1920, 1080, 3), np.uint8); g = s.exp[i] * s.grade; finish(im.astype(np.float32), no, no2, float(g[0]), float(g[1]), float(g[2]), ep.get("grain", 1.), o, TONE, DIT); return o
