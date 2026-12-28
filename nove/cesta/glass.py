"""Water on the windscreen. Drops are simulated (land, merge, hold, run, get wiped), drawn as a height map and refract the street.
The rain repeats every 14 s and the wiper empties the glass, so the state at t and t+14 is the same.
Without a wiper the drops just sit there ("drops": how many), what is right after the rain."""
import math, numpy as np, cv2
from numba import njit, prange
RW, RH = 1120, 1984
PX, PY = 800., 2010.                      # wiper pivot (below the dashboard edge)
SWEEP = 1.36; UP, HOLD, DOWN = .80, .06, .86

def wiper_angle(t, times, dur):
    """angle from straight up, + = right; None when parked"""
    for w in times:
        d = (t - w) % dur
        if d < UP: return SWEEP * math.cos(math.pi * d / UP)
        if d < UP + HOLD: return -SWEEP
        if d < UP + HOLD + DOWN: return -SWEEP * math.cos(math.pi * (d - UP - HOLD) / DOWN)
    return None

@njit(cache=True)
def sim(ev, thr, nf, fps, W, H, wa, wind, out, cnt, clr, maxn, seed, keep, lap):
    """ev: t,x,y,r,shape. out[frame, i] = x,y,r,stretch,shape,speed. clr[frame] list of cleared segments x,y,r"""
    np.random.seed(seed); SUB = 3; dt = 1 / fps / SUB
    x = np.zeros(maxn); y = np.zeros(maxn); r = np.zeros(maxn); v = np.zeros(maxn); s = np.zeros(maxn); ph = np.zeros(maxn); hold = np.zeros(maxn); last = np.zeros(maxn); vx = np.zeros(maxn); gap = np.full(maxn, 12.)
    n = 0; e = 0; C = 24; gw = W // C + 3; gh = H // C + 3; head = np.zeros((gh, gw), np.int64); nxt = np.zeros(maxn, np.int64)
    kx = np.zeros((9, maxn)); kn = 0
    for fr in range(nf):
        if fr == lap + keep:                                # just wiped: remember this state ...
            np.random.seed(seed + 1); kn = n
            for i in range(n): kx[0, i] = x[i]; kx[1, i] = y[i]; kx[2, i] = r[i]; kx[3, i] = v[i]; kx[4, i] = s[i]; kx[5, i] = ph[i]; kx[6, i] = hold[i]; kx[7, i] = last[i]; kx[8, i] = vx[i]
            gap[:] = 12.
        if fr == 2 * lap + keep:                            # ... and go on from exactly the same one a lap later, so the end meets the start
            np.random.seed(seed + 1); n = kn
            for i in range(n): x[i] = kx[0, i]; y[i] = kx[1, i]; r[i] = kx[2, i]; v[i] = kx[3, i]; s[i] = kx[4, i]; ph[i] = kx[5, i]; hold[i] = kx[6, i]; last[i] = kx[7, i]; vx[i] = kx[8, i]
            gap[:] = 12.
        for sb in range(SUB):
            t = (fr + sb / SUB) / fps
            while e < ev.shape[0] and ev[e, 0] <= t:
                if n < maxn - 60:
                    x[n], y[n], r[n], ph[n] = ev[e, 1], ev[e, 2], ev[e, 3], ev[e, 4]; v[n] = 0; vx[n] = 0; s[n] = 1. + .25 * np.random.random(); hold[n] = 0; last[n] = y[n]; n += 1
                e += 1
            # wiper
            k = fr * SUB + sb; a0 = wa[k]; a1 = wa[k + 1]
            if a0 < 9 and a1 < 9:
                lo = min(a0, a1) - .012; hi = max(a0, a1) + .012; j = 0
                for i in range(n):
                    a = math.atan2(x[i] - 800., 2010. - y[i])
                    if not (lo <= a <= hi):
                        x[j], y[j], r[j], v[j], s[j], ph[j], hold[j], last[j], vx[j] = x[i], y[i], r[i], v[i], s[i], ph[i], hold[i], last[i], vx[i]; j += 1
                n = j
            # run or hold
            n0 = n
            for i in range(n0):
                if r[i] <= 0: continue
                sc = 1.22 - .5 * y[i] / H
                rc = (14.5 + 9. * thr[int(min(max(y[i], 0), H - 1)) // 16, int(min(max(x[i], 0), W - 1)) // 16]) * sc
                hold[i] -= dt
                if r[i] > rc and hold[i] <= 0:
                    tv = 90 + 75 * (r[i] / sc - 9); v[i] += (tv - v[i]) * dt * 5
                else: v[i] -= v[i] * dt * 11
                if v[i] > 4:
                    vx[i] += (np.random.random() - .5) * 900 * dt * 3 - vx[i] * dt * 4 + wind * dt * 60
                    y[i] += v[i] * dt; x[i] += vx[i] * dt * min(1., v[i] / 120.); s[i] += (min(1.75, 1.15 + v[i] / 420) - s[i]) * dt * 7
                    if y[i] - last[i] > gap[i] and n < maxn - 5:       # leaves small beads behind
                        rr = (1.5 + 2.6 * np.random.random() ** 2 + .07 * r[i]) * sc
                        x[n] = x[i] + (np.random.random() - .5) * r[i] * .7; y[n] = y[i] - r[i] * s[i] * 1.15; r[n] = rr; ph[n] = np.random.random() * 100; s[n] = 1.1 + .5 * np.random.random(); v[n] = 0; vx[n] = 0; hold[n] = 0; last[n] = y[n]; n += 1
                        r[i] = max(1., r[i] ** 3 - 2.2 * rr ** 3) ** (1 / 3.); last[i] = y[i]; gap[i] = (5 + 14 * np.random.random() + (60 * np.random.random() if np.random.random() < .3 else 0)) * sc
                    if np.random.random() < dt * .55: hold[i] = .25 + 1.3 * np.random.random()
                else: s[i] += (1.08 - s[i]) * dt * 1.5
                if y[i] - r[i] * 2 > H or x[i] < -60 or x[i] > W + 60: r[i] = 0
            # merge
            head[:] = -1
            for i in range(n):
                if r[i] <= 0: continue
                gx = int(min(max(x[i] / C + 1, 0), gw - 1)); gy = int(min(max(y[i] / C + 1, 0), gh - 1)); nxt[i] = head[gy, gx]; head[gy, gx] = i
            for i in range(n):
                if r[i] < 5.5: continue
                gx = int(min(max(x[i] / C + 1, 0), gw - 1)); gy = int(min(max(y[i] / C + 1, 0), gh - 1)); q = int(r[i] / C) + 2
                for yy in range(max(0, gy - q), min(gh, gy + q + 1)):
                    for xx in range(max(0, gx - q), min(gw, gx + q + 1)):
                        j = head[yy, xx]
                        while j >= 0:
                            if j != i and r[j] > 0 and r[j] <= r[i] and r[i] > 0:
                                dx = x[j] - x[i]; dy = (y[j] - y[i]) / s[i]; d = math.sqrt(dx * dx + dy * dy)
                                if d < r[i] + r[j] * .55 - 1.0:
                                    m = r[j] ** 3; M = r[i] ** 3; f = m / (m + M); x[i] += dx * f; y[i] += (y[j] - y[i]) * f; r[i] = (M + m) ** (1 / 3.); r[j] = 0
                                    if r[j] > 4: s[i] = min(1.6, s[i] + .3 * f)
                            j = nxt[j]
            j = 0
            for i in range(n):
                if r[i] > 0:
                    x[j], y[j], r[j], v[j], s[j], ph[j], hold[j], last[j], vx[j] = x[i], y[i], r[i], v[i], s[i], ph[i], hold[i], last[i], vx[i]; j += 1
            n = j
        k = fr - 2 * lap
        if k < 0: continue
        cnt[k] = n
        for i in range(n): out[k, i, 0] = x[i]; out[k, i, 1] = y[i]; out[k, i, 2] = r[i]; out[k, i, 3] = s[i]; out[k, i, 4] = ph[i]; out[k, i, 5] = v[i]

@njit(parallel=True, cache=True, fastmath=True)
def draw(D, n, hm, rm, clr, t):
    """height map of all drops (union), rm = drop radius, clr = time when a running drop last cleaned the fine mist here"""
    H, W = hm.shape; NB = 8
    for b in prange(NB):
        y0b = b * H // NB; y1b = (b + 1) * H // NB
        for i in range(n):
            x, y, r, s, p, v = D[i]
            big = r > 8; ext = r * 1.35 + 2; exy = ext * s * (1.25 if v > 30 else 1.) + 2
            if y + exy < y0b or y - exy >= y1b: continue
            qv = max(.25, 1 - v / 90.); a1 = (.12 if big else .07) * qv * math.sin(p * 1.7); a2 = (.055 if big else .03) * qv * math.sin(p * 3.1 + 1); a3 = (.022 if big else .0) * qv * math.sin(p * 5.3 + 2); f1 = p; f2 = p * 2.3; f3 = p * 4.1
            hm_ = r * (.46 - .006 * min(r, 24.)); fl = 2. + .5 * min(1., r / 24.)
            for yy in range(int(max(y0b, y - exy)), int(min(y1b, y + exy + 1))):
                dy = (yy - y) / s; tail = 0.
                if v > 30 and dy < 0: dy *= 1 / (1 + min(.45, v / 900.)); tail = min(.55, v / 700.)
                w = r * (1 - tail * min(1.2, max(0., -dy / r)) ** 1.6 * .62)
                for xx in range(int(max(0, x - ext)), int(min(W, x + ext + 1))):
                    dx = xx - x
                    if abs(dx) > ext: continue
                    d = math.sqrt((dx * r / w) ** 2 + dy * dy) / r
                    if d > 1.4: continue
                    if r > 3.2:
                        th = math.atan2(dy, dx); d /= 1 + a1 * math.cos(2 * th + f1) + a2 * math.cos(3 * th + f2) + a3 * math.cos(5 * th + f3)
                    if d >= 1: continue
                    h = hm_ * math.sqrt(1 - d ** fl)
                    if h > hm[yy, xx]: hm[yy, xx] = h; rm[yy, xx] = r
                    if v > 30: clr[yy, xx] = t

@njit(parallel=True, cache=True, fastmath=True)
def compose(B, Bm, W1, W2, hm, rm, mist, mth, clr, t, wt, wr, fr_, fbx, fby, fdec, fw, wcx, wcy, wf, ox, oy, out):
    """B blurred street (half size), W1/W2 wide sharp street for the refraction, everything sampled per pixel"""
    H, W = hm.shape; h2_, w2_ = B.shape[:2]; hh, ww = W1.shape[:2]
    for y in prange(H):
        y0 = max(0, y - 1); y1 = min(H - 1, y + 1)
        for x in range(W):
            x0 = max(0, x - 1); x1 = min(W - 1, x + 1)
            h = hm[y, x]; gx = (hm[y, x1] - hm[y, x0]) * .5; gy = (hm[y1, x] - hm[y0, x]) * .5
            # film after the wiper: fine grooves along the arc, gone in a second
            age = wt[y, x]; ddx = ddy = 0.
            if age < 2.5:
                k = math.exp(-age * fdec); ddx = fbx[y, x] * k; ddy = fby[y, x] * k
            sx = (x + ddx) * .5 - .25; sy = (y + ddy) * .5 - .25
            sx = min(max(sx, 0.), w2_ - 1.001); sy = min(max(sy, 0.), h2_ - 1.001); ix = int(sx); iy = int(sy); fx = sx - ix; fy = sy - iy
            c0 = (1 - fx) * (1 - fy); c1 = fx * (1 - fy); c2 = (1 - fx) * fy; c3 = fx * fy
            # mist: how much fine water sits here
            a_clean = min(wr[y, x], t - clr[y, x]); mi = min(1., max(0., a_clean / 5.0)); a = min(1., h / .9)
            micro = 0.
            if a < 1 and mth[y, x] < a_clean: micro = mist[y, x]
            for c in range(3):
                b = B[iy, ix, c] * c0 + B[iy, ix + 1, c] * c1 + B[iy + 1, ix, c] * c2 + B[iy + 1, ix + 1, c] * c3
                bm = Bm[iy, ix, c] * c0 + Bm[iy, ix + 1, c] * c1 + Bm[iy + 1, ix, c] * c2 + Bm[iy + 1, ix + 1, c] * c3
                out[y, x, c] = b * (1 - .20 * mi) + bm * (.20 * mi + .10)
                if micro != 0.: out[y, x, c] = out[y, x, c] * (1 - .35 * abs(micro)) + bm * max(0., micro) * .75
            if a > 0:
                g = math.sqrt(gx * gx + gy * gy) + 1e-6; th = math.atan(g); sn = 1.333 * math.sin(th)
                if sn >= .995: sn = .995
                de = math.tan(min(1.0, math.asin(sn) - th)); T = 1.3 * (1 - .88 * sn ** 10)
                # outward normal is -grad; convex drop bends the view the other way: image upside down
                tx = (x - ox) / fr_ + gx / g * de * 1.25; ty = (y - oy) / fr_ + gy / g * de * 1.25
                ux = min(max(wcx + tx * wf, 0.), ww - 1.001); uy = min(max(wcy + ty * wf, 0.), hh - 1.001); ix = int(ux); iy = int(uy); fx = ux - ix; fy = uy - iy
                c0 = (1 - fx) * (1 - fy); c1 = fx * (1 - fy); c2 = (1 - fx) * fy; c3 = fx * fy; m = min(1., max(0., (rm[y, x] - 4) / 9.))
                for c in range(3):
                    p = W1[iy, ix, c] * c0 + W1[iy, ix + 1, c] * c1 + W1[iy + 1, ix, c] * c2 + W1[iy + 1, ix + 1, c] * c3
                    q = W2[iy, ix, c] * c0 + W2[iy, ix + 1, c] * c1 + W2[iy + 1, ix, c] * c2 + W2[iy + 1, ix + 1, c] * c3
                    d = (p * m + q * (1 - m)) * T * .96 + out[y, x, c] * .05
                    out[y, x, c] = out[y, x, c] * (1 - a) + d * a

class Glass:
    def __init__(s, ep, dur=14., fps=30, rain=None):
        """rain(t) -> 0..1 how hard it rains at time t"""
        s.ep = ep; s.dur = dur; s.fps = fps; s.N = int(round(dur * fps)); rng = np.random.default_rng(ep["seed"] + 77); s.times = ep.get("wiper", [3.0, 10.0]) if ep.get("rain", 1.) > 0 else []; rain = rain or (lambda t: 1.); s.dry = not s.times
        E = []
        for rate, lo, sh in ((300, 1.8, 2.6), (95, 4.6, 3.0), (13, 8., 4.)):
            n = rng.poisson(rate * ep.get("rain", 1.) * dur)
            for _ in range(n):
                t = rng.random() * dur; y = rng.random() * RH
                if rng.random() > rain(t): continue
                E.append((t, rng.random() * RW, y, min(19., lo * (1 + rng.pareto(sh))) * (1.22 - .5 * y / RH), rng.random() * 100))
        for ts, k in ep.get("splash", []):                                         # a lorry throws a sheet of water at us: [[time, strength], ...]
            for _ in range(int(620 * k)): u = rng.random(); E.append(((ts + .16 * u + .05 * rng.random()) % dur, RW * (.02 + .96 * (rng.random() * .75 + .25 * u)), rng.random() * RH, min(17., 3.2 * (1 + rng.pareto(2.3))), rng.random() * 100))
        E.sort(); E = np.array(E).reshape(-1, 5); ev = np.concatenate([E + np.array([k * dur, 0, 0, 0, 0]) for k in range(3)])
        thr = cv2.GaussianBlur(rng.random((RH // 16 + 2, RW // 16 + 2)), (0, 0), 1.2); thr = np.clip((thr - .5) / thr.std() * .3 + .5, 0, 1)
        if s.dry: s.still(rng, int(ep.get("drops", 0)))
        else: s.simulate(rng, ev, thr, dur, fps, ep)
        s.maps_of_glass(rng, ep, dur, rain)
    def still(s, rng, n):
        """drops that stay: small ones many, big ones few, no two in one place"""
        P = []; k = 0; T_ = 0
        while k < n and T_ < n * 30:
            T_ += 1; x, y, r = rng.random() * RW, rng.random() * RH, min(17., 2.2 * (1 + rng.pareto(2.2))) if rng.random() < .8 else rng.uniform(6, 15)
            if r > 5 and any((x - q[0]) ** 2 + (y - q[1]) ** 2 < (r + q[2]) ** 2 * 1.6 for q in P): continue
            if r > 5: P.append((x, y, r))
            else: P.append((x, y, r * .8))
            k += 1
        s.D = np.zeros((1, max(1, len(P)), 6), np.float32); s.n = np.full(s.N, len(P), np.int64)
        for i, (x, y, r) in enumerate(P): s.D[0, i] = x, y, r * (1.18 - .36 * y / RH), 1.06 + .22 * rng.random(), rng.random() * 100, 0.
        s.one = None
    def simulate(s, rng, ev, thr, dur, fps, ep):
        nf = 3 * s.N; keep = int(round((max(s.times) + UP + HOLD + DOWN + .05) * fps)) % s.N; wa = np.array([(lambda a: 99. if a is None else a)(wiper_angle(k / 3 / fps, s.times, dur)) for k in range(nf * 3 + 2)])
        MX = 9000; s.D = np.zeros((s.N, MX, 6), np.float32); s.n = np.zeros(s.N, np.int64)
        sim(ev, thr, nf, fps, RW, RH, wa, ep.get("wind", .25), s.D, s.n, np.zeros(1), MX, ep["seed"], keep, s.N)
    def maps_of_glass(s, rng, ep, dur, rain):
        yy, xx = np.mgrid[:RH, :RW].astype(np.float32); s.ang = np.arctan2(xx - PX, PY - yy); s.rad = np.hypot(xx - PX, yy - PY)
        # time at which each pixel is wiped last (relative to the start of the wipe)
        s.off = np.where(np.abs(s.ang) < SWEEP, UP + HOLD + np.arccos(np.clip(-s.ang / SWEEP, -1, 1)) / math.pi * DOWN, UP).astype(np.float32)
        s.off1 = (np.arccos(np.clip(s.ang / SWEEP, -1, 1)) / math.pi * UP).astype(np.float32)
        # micro droplets: each has its own birth age
        m = np.zeros((RH, RW), np.float32); th = np.full((RH, RW), 99., np.float32); K = 30000
        for x, y, r, a in zip(rng.random(K) * RW, rng.random(K) * RH, .7 + rng.random(K) ** 2 * 1.3, rng.random(K) ** .8 * 7): 
            cv2.circle(th, (int(x), int(y)), 2, float(a), -1); cv2.circle(m, (int(x * 16), int((y - .5) * 16)), int(r * 16), float(rng.uniform(-.8, 1.)), -1, cv2.LINE_AA, 4)
        s.mist = cv2.GaussianBlur(m, (0, 0), .7) * ep.get("mist", 1. if not s.dry else (.45 if ep.get("drops") else 0.)); s.mth = th
        g = cv2.GaussianBlur(rng.normal(size=(1, 2600)).astype(np.float32), (0, 0), 3.) * 5 + cv2.GaussianBlur(rng.normal(size=(1, 2600)).astype(np.float32), (0, 0), 14.) * 14; g = g[0]
        q = np.interp(s.rad, np.arange(2600), g).astype(np.float32) * (1 + .5 * np.sin(s.ang * 9 + s.rad / 90)); s.fx = (np.sin(s.ang) * q * 3.4).astype(np.float32); s.fy = (-np.cos(s.ang) * q * 3.4).astype(np.float32)
        fa, fb = ep.get('film', 1.), ep.get('film_blur', 0.); s.fx *= fa; s.fy *= fa
        if fb: s.fx = cv2.GaussianBlur(s.fx, (0, 0), fb); s.fy = cv2.GaussianBlur(s.fy, (0, 0), fb)          # a sharp street needs a smoother film, else edges break into steps
        s.clr = np.full((RH, RW), -999., np.float32); s.last = None
        q = np.array([rain(k / 60 % dur) for k in range(int(dur * 60))]); q = np.concatenate([[0.], np.cumsum(np.tile(q, 4)) / 60]); s.rt = np.arange(len(q)) / 60 - 2 * dur; s.rv = q       # seconds of rain so far
    def wet(s, t): return np.interp(t, s.rt, s.rv)
    def maps(s, f):
        """must be called for consecutive frames; the first call warms up the traces"""
        if s.dry:
            if s.one is None: h = np.zeros((RH, RW), np.float32); r = np.zeros((RH, RW), np.float32); draw(s.D[0], s.n[0], h, r, s.clr, 0.); s.clr[:] = -999.; s.one = (h, r)
            return s.one
        if s.last is None:
            st = f - 420
            for k in range(st, f): s._d(k)
        elif f != s.last + 1:
            s.last = None; s.clr[:] = -999.; return s.maps(f)
        s.last = f; return s._d(f)
    def _d(s, k):
        i = k % s.N; h = np.zeros((RH, RW), np.float32); r = np.zeros((RH, RW), np.float32); draw(s.D[i], s.n[i], h, r, s.clr, float(s.wet(k / s.fps))); return h, r
    def wipe_age(s, t):
        a = np.full((RH, RW), 99., np.float32)
        if s.dry: return a
        if min((t - w) % s.dur for w in s.times) > UP + HOLD + DOWN + .02:            # not moving: one simple subtraction per pass
            for w in s.times: np.minimum(a, ((t - w) % s.dur) - s.off, out=a)
            return a
        for w in s.times:
            d = (t - w) % s.dur; x = np.where(d >= s.off, d - s.off, np.where(d >= s.off1, d - s.off1, d - s.off + s.dur)); a = np.minimum(a, x)
        return a
    def blade(s, t, shutter):
        """share of the exposure during which the wiper covers a pixel"""
        A = [wiper_angle(t + d * shutter, s.times, s.dur) for d in (-.5, -.25, 0, .25, .5)]
        if any(a is None for a in A): return None
        lo, hi = min(A), max(A); c = np.zeros((RH, RW), np.float32)
        for hw, shift, ra, rb in ((24., 0., 420., 2300.), (17., 62., 0., 1500.)):
            q = hw / np.maximum(s.rad, 60.); sh = shift / np.maximum(s.rad, 300.); a = s.ang - sh; w = hi - lo + 1e-6
            v = np.clip(np.minimum(hi, a + q) - np.maximum(lo, a - q), 0, None) / np.maximum(w, 2 * q) if hi - lo > 1e-3 else (np.abs(a - lo) < q).astype(np.float32)
            v = np.where((s.rad > ra) & (s.rad < rb), v, 0); c = np.maximum(c, v)
        return cv2.GaussianBlur(np.clip(c, 0, 1).astype(np.float32), (0, 0), 1.6)
