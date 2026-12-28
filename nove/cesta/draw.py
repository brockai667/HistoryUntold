"""The drawing core: triangles with a z-buffer, light in linear units, trees as cards, thin lines, haze around lamps, lamps as soft discs.
Road coordinates: X right, Y up, Z along the road. Everything that depends on Z repeats after Lp metres, so the drive closes on itself."""
import math, numpy as np
from numba import njit, prange
ROAD, WALK, FACADE, CAR, GLASS, DARK, TREE, CONC, EMIT, SOFFIT, TUNW, SNOW, LAND, ROOF, TRAIN, ROCK, SIGN, STEEL = range(18)
# places in the vector U that carries all numbers of one moment
(uF, uCX, uCY, uYAW, uPIT, uXC, uYC, uZ0, uL, uB0, uB1, uFOG, uHEAD, uBEAM, uTUN, uSNW, uWET, uA0, uE0, uST, uSEA, uCRV, uAMB, uAG, uAB, uFGC, uFG1, uFG2,
 uSX, uSY, uSZ, uSR, uSG, uSB, uMARK, uEDGE, uCROSS, uPH, uDASH, uSC, uSC1, uSC2, uSHAD, uHAZE, uBOUN) = range(45); NU = 45

@njit(cache=True, fastmath=True)
def h2(a, b, c):
    n = math.sin(a * 12.9898 + b * 78.233 + c * 37.719) * 43758.5453
    return n - math.floor(n)

@njit(cache=True, fastmath=True)
def vn(x, y, s):
    xi = math.floor(x); yi = math.floor(y); fx = x - xi; fy = y - yi; fx = fx * fx * (3 - 2 * fx); fy = fy * fy * (3 - 2 * fy)
    return (h2(xi, yi, s) * (1 - fx) + h2(xi + 1, yi, s) * fx) * (1 - fy) + (h2(xi, yi + 1, s) * (1 - fx) + h2(xi + 1, yi + 1, s) * fx) * fy

@njit(cache=True, fastmath=True)
def vp(x, z, k, s, Lp):
    """noise along the road that closes on itself after Lp metres"""
    w = min(1., max(0., (z - Lp + 8.) / 8.)); a = vn(x, z * k, s)
    return a if w == 0 else a * (1 - w) + vn(x, (z - Lp) * k, s) * w

@njit(parallel=True, cache=True, fastmath=True)
def raster(P, A, mat, obj, NO, T, f, cx, cy, W, H, zb, ab, mb, qb, z0, Lp):
    n = P.shape[0]; NB = 8
    zb[:] = 1e9; mb[:] = -1
    for b in prange(NB):
        by0 = b * H // NB; by1 = (b + 1) * H // NB
        cp = np.zeros((8, 6)); q = np.zeros((8, 6))
        for i in range(n):
            m = 0
            for k in range(4):
                k2 = (k + 1) & 3; z1 = P[i, k, 2]; z2 = P[i, k2, 2]
                if z1 > .4:
                    cp[m, 0] = P[i, k, 0]; cp[m, 1] = P[i, k, 1]; cp[m, 2] = z1; cp[m, 3:] = A[i, k]; m += 1
                if (z1 > .4) != (z2 > .4):
                    s = (.4 - z1) / (z2 - z1)
                    for j in range(3):
                        cp[m, j] = P[i, k, j] + s * (P[i, k2, j] - P[i, k, j]); cp[m, 3 + j] = A[i, k, j] + s * (A[i, k2, j] - A[i, k, j])
                    m += 1
            if m < 3: continue
            ymn = 1e9; ymx = -1e9; xmn = 1e9; xmx = -1e9
            for k in range(m):
                iz = 1 / cp[k, 2]; q[k, 0] = cx + f * cp[k, 0] * iz; q[k, 1] = cy - f * cp[k, 1] * iz; q[k, 2] = iz
                for j in range(3): q[k, 3 + j] = cp[k, 3 + j] * iz
                ymn = min(ymn, q[k, 1]); ymx = max(ymx, q[k, 1]); xmn = min(xmn, q[k, 0]); xmx = max(xmx, q[k, 0])
            if ymx < by0 or ymn > by1 or xmx < 0 or xmn > W: continue
            for tr in range(1, m - 1):
                x0, y0 = q[0, 0], q[0, 1]; x1, y1 = q[tr, 0], q[tr, 1]; x2, y2 = q[tr + 1, 0], q[tr + 1, 1]
                ar = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
                if abs(ar) < 1e-6: continue
                ia = 1 / ar; ya = max(by0, math.ceil(min(y0, y1, y2) - .5)); yb = min(by1 - 1, math.floor(max(y0, y1, y2) - .5))
                xa = max(0, math.ceil(min(x0, x1, x2) - .5)); xb = min(W - 1, math.floor(max(x0, x1, x2) - .5))
                for y in range(int(ya), int(yb) + 1):
                    py = y + .5
                    for x in range(int(xa), int(xb) + 1):
                        px = x + .5
                        w1 = ((px - x0) * (y2 - y0) - (x2 - x0) * (py - y0)) * ia
                        w2 = ((x1 - x0) * (py - y0) - (px - x0) * (y1 - y0)) * ia
                        w0 = 1 - w1 - w2
                        if w0 < -1e-6 or w1 < -1e-6 or w2 < -1e-6: continue
                        iz = w0 * q[0, 2] + w1 * q[tr, 2] + w2 * q[tr + 1, 2]; z = 1 / iz
                        if z >= zb[y, x]: continue
                        aX = (w0 * q[0, 3] + w1 * q[tr, 3] + w2 * q[tr + 1, 3]) * z
                        aY = (w0 * q[0, 4] + w1 * q[tr, 4] + w2 * q[tr + 1, 4]) * z
                        aZ = (w0 * q[0, 5] + w1 * q[tr, 5] + w2 * q[tr + 1, 5]) * z
                        if mat[i] == TREE:       # leaves: noisy alpha, round crown
                            o = obj[i]; u = (aX - T[o, 0]) / T[o, 3]; vv = (aY - T[o, 1]) / T[o, 4]
                            d = u * u + vv * vv + .9 * (vn(aX * 1.3, aY * 1.3, T[o, 5]) - .5) + .7 * (vn(aX * 5, aY * 5, T[o, 5] + 3) - .5)
                            if d > .72: continue
                        zb[y, x] = z; ab[y, x, 0] = aX; ab[y, x, 1] = aY; ab[y, x, 2] = aZ; mb[y, x] = mat[i]; qb[y, x] = i

@njit(cache=True, fastmath=True)
def pano(S, x, y):
    H, W = S.shape[:2]; x = min(max(x, 0.), W - 1.001); y = min(max(y, 0.), H - 1.001); i = int(x); j = int(y); u = x - i; v = y - j; a = (1 - u) * (1 - v); b = u * (1 - v); c = (1 - u) * v; d = u * v
    return (S[j, i, 0] * a + S[j, i + 1, 0] * b + S[j + 1, i, 0] * c + S[j + 1, i + 1, 0] * d, S[j, i, 1] * a + S[j, i + 1, 1] * b + S[j + 1, i, 1] * c + S[j + 1, i + 1, 1] * d, S[j, i, 2] * a + S[j, i + 1, 2] * b + S[j + 1, i, 2] * c + S[j + 1, i + 1, 2] * d)

TAP = np.array([-1.65, -1.04, -.67, -.35, -.0, .35, .67, 1.04, 1.65])

@njit(parallel=True, cache=True, fastmath=True)
def shade(zb, ab, mb, qb, NO, obj, T, LD, LS, NT, S, WV, out, wet, U):
    """LD diffuse lights [X,Y,Z,r,g,b,range], LS lights seen as streaks on the wet road [X,Y,Z,r,g,b,size], S = panorama, WV = waves [kx,kz,phase,slope]"""
    H, W = zb.shape; nh, nw = NT.shape[:2]; f, cx, cy, yaw, pit, Xc, Yc, z0, Lp, br0, br1, fog, headl, beam, tun, snw, wk = U[:17]; a0, e0, st, sea, crv = U[uA0:uCRV + 1]; s0, s1, s2 = U[uAMB:uAB + 1]; fc0, fc1, fc2 = U[uFGC:uFG2 + 1]; sx_, sy_, sz_, sr, sg, sb = U[uSX:uSB + 1]; mk = U[uMARK]; edge = U[uEDGE]; dash = U[uDASH]; bounce = U[uBOUN]; ph = U[uPH]
    for y in prange(H):
        for x in range(W):
            m = mb[y, x]
            wet[y, x] = 0
            if m < 0:
                dx = (x + .5 - cx) / f; dy = (cy - y - .5) / f - pit; az = yaw + math.atan(dx); el = math.atan(dy / math.sqrt(1 + dx * dx))
                if sea > 0 and el < 0:                                        # water down to the horizon: waves near, spread of slopes far away
                    dn = max(-el, 2e-4); zz = min(sea / math.tan(dn), 6000.); sa = math.sin(az); ca = math.cos(az); X = crv + Xc + zz * sa; Z = z0 + zz * ca; foot = zz * zz / (sea * f); fl = zz / f; sx = sz = lost = 0.
                    if WV.shape[0] > 0 and WV[0, 3] < 0:                      # not water but the top of fog: swells with soft creases, bright towards the moon
                        ma = math.atan2(sx_, sz_); mx = math.sin(ma); mz = math.cos(ma); q0 = q1 = 0.
                        for k in range(WV.shape[0]):
                            kx, kz, p, am = WV[k]; kv = kx * sa + kz * ca; kl = kx * ca - kz * sa; q = math.exp(-((kv * foot) ** 2 + (kl * fl) ** 2) * .30) * -am; p += kx * X + kz * Z; q0 += math.sin(p) * q; q1 += math.cos(p) * q * (kx * mx + kz * mz) * 30.
                        q2 = .70 + .34 * (1 - math.exp(-abs(q0) * 1.6)) + .16 * math.tanh(q1 * 1.4); q2 *= .80 + .55 * math.exp(-((az - ma) / .24) ** 2); fg = 1 - math.exp(-zz * fog)
                        out[y, x, 0] = U[uSC] * q2 * (1 - fg) + fc0 * fg; out[y, x, 1] = U[uSC1] * q2 * (1 - fg) + fc1 * fg; out[y, x, 2] = U[uSC2] * q2 * (1 - fg) + fc2 * fg; continue
                    for k in range(WV.shape[0]):
                        kx, kz, p, am = WV[k]; kv = kx * sa + kz * ca; kl = kx * ca - kz * sa; q = math.exp(-((kv * foot) ** 2 + (kl * fl) ** 2) * .30); kk = 1 / math.sqrt(kx * kx + kz * kz); c = math.cos(kx * X + kz * Z + p) * am * q; sx += c * kv * kk; sz += c * kl * kk; lost += am * am * .5 * (1 - q * q)
                    sg_ = math.sqrt(lost + 1e-7); r = g = b = 0.
                    for j in range(9):
                        er = abs(dn + 2 * (sx + sg_ * TAP[j])); q0, q1, q2 = pano(S, (az + 2 * sz * dn - a0) / st, (er - e0) / st); r += q0 / 9; g += q1 / 9; b += q2 / 9
                    Fr = .02 + .98 * (1 - math.sin(min(1.2, dn + .6 * sg_ + max(sx, 0.)))) ** 5
                    if sr + sg + sb > 0:                                      # path of the moon: how many facets are tilted right
                        vx = -sa * math.cos(dn); vy = math.sin(dn); vz = -ca * math.cos(dn); hx = sx_ + vx; hy = sy_ + vy; hz = sz_ + vz; pv = (hx * sa + hz * ca) / hy; pl = (hx * ca - hz * sa) / hy
                        s2v = lost + .0035; e = ((pv + sx) ** 2 + (pl + sz) ** 2) / (2 * s2v); D = math.exp(-min(e, 40.)) / (6.283 * s2v); hh_ = math.sqrt(hx * hx + hy * hy + hz * hz); vh = (vx * hx + vy * hy + vz * hz) / hh_; F_ = .02 + .98 * (1 - vh) ** 5; k = D * F_ / (4 * max(vy, .035)) * .80
                        r += sr * k / Fr; g += sg * k / Fr; b += sb * k / Fr
                    fg = 1 - math.exp(-zz * fog); r = r * Fr + U[uSC]; g = g * Fr + U[uSC1]; b = b * Fr + U[uSC2]
                    out[y, x, 0] = r * (1 - fg) + fc0 * fg; out[y, x, 1] = g * (1 - fg) + fc1 * fg; out[y, x, 2] = b * (1 - fg) + fc2 * fg; continue
                q0, q1, q2 = pano(S, (az - a0) / st, (el - e0) / st); out[y, x, 0] = q0; out[y, x, 1] = q1; out[y, x, 2] = q2; continue
            X = ab[y, x, 0]; Y = ab[y, x, 1]; Z = ab[y, x, 2]; z = zb[y, x]; i = qb[y, x]; o = obj[i]
            nx = NO[i, 0]; ny = NO[i, 1]; nz = NO[i, 2]; r = g = b = 0.0; ar = ag = ab_ = .1; er = eg = eb = 0.0
            aZ = (Z + z0) % Lp; zz = aZ
            under = 1.0 if (br1 > 0 and (aZ - br0) % Lp < br1 - br0) else 0.0
            us = 0.                                   # how far under (or out from under) the deck: light does not stop at a line
            if br1 > 0:
                d0 = (aZ - br0) % Lp; d1 = br1 - br0; us = min(1., max(0., min(d0, d1 - d0) if under > 0 else min(d0 - d1, Lp - d0)) / 4.5); us = us * us * (3 - 2 * us)
            if m == EMIT:
                vv = .75 + .5 * vn(aZ * 1.1 + X * 1.1, Y * 3., o); k = 1.
                if T[o, 3] > 0:                                               # glass wall: thin frames
                    u = (aZ if abs(nx) > .3 or ny > .3 else X) / T[o, 3]; u = abs(u - math.floor(u) - .5); w = z / f / T[o, 3]; k = .25 + .75 * min(1., max(0., (.5 - .03 - u) / max(.02, w) + .5))
                    if T[o, 4] > 0: u = Y / T[o, 4]; u = abs(u - math.floor(u) - .5); w = z / f / T[o, 4]; k *= .4 + .6 * min(1., max(0., (.5 - .04 - u) / max(.03, w) + .5))
                er = T[o, 0] * vv * k; eg = T[o, 1] * vv * k; eb = T[o, 2] * vv * k; ar = ag = ab_ = .03
            elif m == SIGN:                                                   # road sign seen from far away: a lit board with rows of white marks
                u = (X - T[o, 5]) / max(T[o, 6], .1); v = (Y - T[o, 7]) / max(T[o, 8], .1); q = .12
                if .10 < u < .90:
                    for l in range(2):
                        c = .32 + .36 * l
                        if abs(v - c) < .09 and vn(u * 9. + o, l * 7.3, 2.) > .36: q = 1.
                er = T[o, 0] * (1 - q) + q * T[o, 3]; eg = T[o, 1] * (1 - q) + q * T[o, 3]; eb = T[o, 2] * (1 - q) + q * T[o, 3]; ar = ag = ab_ = .05
            elif m == TRAIN:                                                  # side of a train or a bus with lit windows
                side = abs(nx) > .5; u = (Z if side else X) + T[o, 5]; c = T[o, 3]; k = math.floor(u / c); fu = u / c - k; ar = T[o, 0]; ag = T[o, 1]; ab_ = T[o, 2]; y0_ = T[o, 6]; y1_ = T[o, 7]; v = (Y - y0_) / (y1_ - y0_)
                if 0 < v < 1 and abs(ny) < .5:
                    w = min(1., max(0., (T[o, 4] * .5 - abs(fu - .5)) * c * f / z + .5))
                    if T[o, 11] > 0 and (k % T[o, 11]) == 0: w = 0.                      # solid piece between two coaches
                    q = T[o, 10] * (.62 + .55 * v) * (.85 + .3 * h2(k, 1., 3.)); hh_ = h2(k, 5., o * 1.)
                    if hh_ < .62: a = (fu - (.32 + .36 * h2(k, 6., 1.))) * c / .23; bb = (v * (y1_ - y0_) - .36) / .30; q *= 1 - .72 * min(1., max(0., (1.05 - a * a - bb * bb) * 3)) - (.60 * min(1., max(0., (1.6 - (a * .55) ** 2 * 4) * 1.2)) if v * (y1_ - y0_) < .16 else 0.)
                    er = q * w * T[o, 8]; eg = q * w * T[o, 9]; eb = q * w * T[o, 9] * (.62 + .5 * (T[o, 9] - .8)); ar *= 1 - w; ag *= 1 - w; ab_ *= 1 - w
            elif m == FACADE:
                side = abs(nx) > .5; u = (aZ if side else X) + T[o, 5]; fh = T[o, 3]; cw = T[o, 4]; se = T[o, 5]
                ar = T[o, 0]; ag = T[o, 1]; ab_ = T[o, 2]; Yg = T[o, 11] if T[o, 11] > 0 else 3.9
                if Y < Yg and T[o, 6] > 0 and side:
                    k = math.floor(u / 4.6); fu = u / 4.6 - k; on = h2(k, se, 5.)
                    if .06 < fu < .94 and .45 < Y < 2.9 and on < T[o, 6]:
                        s = .35 + 1.1 * vn(u * 2.3, Y * 1.7, se); s *= .55 + .6 * h2(k, se, 6.)
                        warm = h2(k, se, 7.)
                        er = .95 * s; eg = (.62 + .28 * warm) * s; eb = (.30 + .55 * warm) * s
                    elif 3.05 < Y < 3.7 and .1 < fu < .85 and on < T[o, 6]:
                        s = 1.3 * (.3 + .9 * (vn(u * 5., 0., se) > .4)); er = T[o, 7] * s; eg = T[o, 8] * s; eb = T[o, 9] * s
                    else: ar *= .6; ag *= .6; ab_ *= .6
                else:
                    k = math.floor(u / cw); fu = u / cw - k; l = math.floor((Y - Yg) / fh); fv = (Y - Yg) / fh - l
                    if .24 < fu < .76 and .22 < fv < .80 and Y > Yg:
                        q = h2(k, l, se)
                        if q < T[o, 10]:
                            w = h2(k, l, se + 9); s = (.18 + .75 * h2(k, l, se + 4) ** 2) * (.55 + .75 * fv)
                            if abs(fu - .5) < .02: s *= .3
                            er = s; eg = s * (.55 + .38 * w); eb = s * (.22 + .72 * w * w)
                            if h2(k, l, se + 2) < .07: er, eg, eb = s * .35, s * .55, s * 1.1
                        else: ar = ag = ab_ = .02; er = s0 * .8; eg = s1 * .8; eb = s2 * .8
                    elif fv < .06: ar *= 1.5; ag *= 1.5; ab_ *= 1.5
                    d = .75 + .5 * vn(u * .5, Y * .4, se); ar *= d; ag *= d; ab_ *= d
            elif m == ROAD:
                d = .8 + .5 * vp(X * 1.2, aZ, .35, 3., Lp); w = .5 * z / f
                if beam > 0: lx = abs(abs(X) - 1.9); d = (.62 + .62 * vp(X * 1.2, aZ, .35, 3., Lp) + .5 * (vp(X * 7., aZ, 5.5, 12., Lp) - .5) / (1 + z * .10)) * (1 - .20 * math.exp(-((lx - .78) / .30) ** 2)) * (1 - .42 * wk)
                ar = .03 * d; ag = .029 * d; ab_ = .03 * d
                if mk > 0:
                    q = 0.
                    if mk != 3 and (aZ % dash) < 3.: q = min(1., max(0., (.08 - abs(X)) / max(w, .01) + .5))
                    if mk == 4: q = min(1., max(0., (.055 - abs(abs(X) - .16)) / max(w, .01) + .5))       # double line
                    q = max(q, min(1., max(0., (.06 - abs(abs(X) - edge)) / max(w, .01) + .5)))
                    if U[uCROSS] > 0:
                        zc = zz - U[uCROSS]
                        if 0 < zc < 3.2 and abs(X) < 6. and (X * 1.0 % 1.0) < .5: q = .9
                    ar += .19 * q; ag += .19 * q; ab_ += .19 * q
                if snw > 0:                                               # snow left between the wheel tracks and along the edges
                    lx = abs(abs(X) - 1.9); tr = 1 - math.exp(-((lx - .75) / .30) ** 2); sn = min(1., max(0., tr * (.30 + .5 * min(1., abs(X) / 4.)) + .75 * (vp(X * 1.6, aZ, .22, 4., Lp) - .45) + .25 * (vp(X * 6, aZ, 1.5, 9., Lp) - .5) + max(0., abs(X) - 3.6) * .8 + (snw - .5) * .9))
                    ar = .035 + .30 * sn; ag = .035 + .315 * sn; ab_ = .038 + .335 * sn
            elif m == WALK:
                d = .8 + .4 * vp(X * 2, aZ, .8, 8., Lp); ar = ag = ab_ = .10 * d
                if snw > 0: d = .75 + .35 * vp(X * .9, aZ, .5, 8., Lp); ar = .42 * d; ag = .44 * d; ab_ = .47 * d
            elif m == LAND:
                d = .30 + .80 * vp(X * T[o, 3], aZ, T[o, 3], 8., Lp) + 1.1 * (vp(X * T[o, 3] * 5, aZ, T[o, 3] * 4, 2., Lp) - .4) / (1 + z * .03) + .8 * (vp(X * 6., aZ, 5., 17., Lp) - .5) / (1 + z * .10); d = max(d, .10)
                if T[o, 4] > 0: d *= .75 + .25 * math.sin(X * T[o, 4]) / (1 + (z * abs(X) * .00012) ** 2)              # furrows
                ar = T[o, 0] * d; ag = T[o, 1] * d; ab_ = T[o, 2] * d
            elif m == SNOW:
                if T[o, 0] > 0: q = min(1., max(0., Y / T[o, 1])); nx = -T[o, 2] * (1.05 - q) ** .8; ny = .30 + 1.1 * q; nz = 0.       # a bank: round, not made of plates
                d = .62 + .30 * vp(X * .9 + Y, aZ, .5, 8., Lp) + .10 * vp(X * 4 + Y * 4, aZ, 2.5, 3., Lp); ar = .80 * d; ag = .84 * d; ab_ = .90 * d; q = (vp(X * 1.7, aZ, 1.1, 21., Lp) - .5) * .7; w = (vp(Y * 2.1 + X, aZ, .9, 22., Lp) - .5) * .7; nx += q; nz += w; k = 1 / math.sqrt(nx * nx + ny * ny + nz * nz); nx *= k; ny *= k; nz *= k
            elif m == ROCK:
                if T[o, 3] > 0: q = 1 / math.sqrt(X * X + Y * Y + .01); nx = -X * q; ny = -Y * q; nz = 0.                                # vault of a cavern: looks at its own axis
                q = vp(Y * 1.1 + X * .4, aZ, .55, 5., Lp); w = vp(Y * 2.9 + X, aZ, 1.7, 6., Lp); e = vp(Y * 7., aZ, 4.6, 7., Lp); d = .16 + .62 * q * q + .42 * w * q + .22 * (e - .4); d *= .55 + .45 * min(1., abs(vp(Y * .55 + X * .3, aZ, .25, 9., Lp) - .5) * 9); ar = T[o, 0] * d; ag = T[o, 1] * d; ab_ = T[o, 2] * d; nz += (w - .5) * .9 + (q - .5) * .7; ny += (e - .5) * .5 + (vp(Y * .8 + 9, aZ, .7, 32., Lp) - .5) * .8; k = 1 / math.sqrt(nx * nx + ny * ny + nz * nz); nx *= k; ny *= k; nz *= k
                if snw > 0 and ny > .25 + .5 * vp(Y * 2., aZ, 1., 33., Lp): ar = .42; ag = .44; ab_ = .48
            elif m == ROOF:
                d = .7 + .4 * vn(aZ * 2.2 + X * 2.2, Y * 6., o); ar = T[o, 0] * d; ag = T[o, 1] * d; ab_ = T[o, 2] * d
                if snw > 0: d = .85 + .2 * vn(aZ * .7, X * .7, 3.); ar = .60 * d; ag = .63 * d; ab_ = .68 * d
            elif m == CAR or m == STEEL: ar = T[o, 0]; ag = T[o, 1]; ab_ = T[o, 2]
            elif m == GLASS: ar = ag = ab_ = .015
            elif m == DARK: ar = ag = ab_ = .05
            elif m == TREE:
                d = .6 + .9 * vn(X * 3. + aZ * 3., Y * 3., 1.); ar = .05 * d; ag = .062 * d; ab_ = .022 * d
                if tun > .5: ar *= .8; ag *= .8; ab_ *= .8
                if snw > 0: d = vn(X * 4., Y * 4., 5.); d = .04 + .34 * max(0., d - .35); ar = d; ag = d * 1.03; ab_ = d * 1.08
            elif m == CONC: d = .7 + .6 * vn(X * .6 + aZ * .6, Y * .9, 2.); ar = ag = ab_ = .20 * d
            elif m == SOFFIT: ar = ag = ab_ = .13
            elif m == TUNW: d = .8 + .4 * vn(aZ * .5, Y * 1.1, 2.); s = .30 if Y < 3.2 else .12; ar = ag = ab_ = s * d
            amb = .16 + .10 * max(ny, 0.)
            if br1 > 0: amb *= (.625 - .375 * us) if under > 0 else (.625 + .375 * us)
            r = s0 * amb * 3; g = s1 * amb * 3; b = s2 * amb * 3
            if tun > .5 and under > 0: k = bounce * (1.1 - .3 * ny); r = k * T[0, 0]; g = k * T[0, 1]; b = k * T[0, 2]        # light bounced around in the tunnel
            if sr + sg + sb > 0 and under == 0:                              # moon or first light
                nl = nx * sx_ + ny * sy_ + nz * sz_
                if m == TREE: nl = .35 + .4 * abs(nl)
                if nl > 0: r += sr * nl; g += sg * nl; b += sb * nl
            for l in range(LD.shape[0]):
                dz = LD[l, 2] - Z; rg = LD[l, 6]
                if abs(dz) > rg: continue
                dx = LD[l, 0] - X; dy = LD[l, 1] - Y; d2 = dx * dx + dy * dy + dz * dz + .15
                if d2 > rg * rg: continue
                lz = (LD[l, 2] + z0) % Lp; ul = 1.0 if (br1 > 0 and (lz - br0) % Lp < br1 - br0) else 0.0
                k = 1.0
                if ul != under: k = 1 - .95 * us
                di = 1 / math.sqrt(d2); nl = (nx * dx + ny * dy + nz * dz) * di
                if m == TREE: nl = .35 + .4 * abs(nl)
                if nl <= 0: continue
                if LD[l, 1] > 6.: k *= min(1., max(.10, dy * di * 2.2 + .25))      # cut-off lamp heads throw light down
                e = nl / d2 * k * (1 - d2 / (rg * rg)); r += LD[l, 3] * e; g += LD[l, 4] * e; b += LD[l, 5] * e
            if headl > 0 and Z > 1:                                          # own dipped headlights: low, warm white, wide
                ang = abs(X - Xc + .05) / Z; up = (Y - .6) / Z
                if beam > 0:                                                  # dark road: evened out beam that reaches 60 m, sharp upper edge
                    lat = .70 * math.exp(-(ang * 2.1) ** 2) + .30 * math.exp(-(ang * .9) ** 2)
                    if ny > .6: q = (X - Xc - .9) / Z; e = beam * (lat + .55 * math.exp(-(q * 6.5) ** 2 - ((Z - 21.) / 11.) ** 2)) * min(1., (Z / 7.6) ** 1.5) / (1 + (Z / 19.) ** 2.5) * .24 * ny * (.86 + .14 * math.sin(ang * 31.) * math.exp(-Z / 30.))
                    else: k = min(1., max(0., (.012 - up) * 55 + .5)); e = beam * lat * (k + .030) * (.62 * max(0., -nz) + .38) * 26. / (Z * Z + 160.)
                    r += e; g += e * .93; b += e * .80
                else:
                    e = headl * math.exp(-(ang * 2.4) ** 2) * max(0., min(1., (.018 - up) * 40)) / (z * z + 40)
                    nl = max(0., -nz) + (max(0., ny) * .6 / z)
                    r += e * nl; g += e * nl * .92; b += e * nl * .8
            r = r * ar + er; g = g * ag + eg; b = b * ab_ + eb
            if m == CAR or m == GLASS:
                fr = .05 + .35 * max(0., ny) + (.10 if m == GLASS else .0); kt = us if tun > .5 and under > 0 else 0.; r += (s0 * 5 * (1 - kt) + bounce * .67 * T[0, 0] * kt) * fr; g += (s1 * 5 * (1 - kt) + bounce * .97 * T[0, 1] * kt) * fr; b += (s2 * 5 * (1 - kt) + bounce * 2. * T[0, 2] * kt) * fr      # in the tunnel cars mirror lamp light, not sky
            if (m == ROAD or m == WALK) and wk > 0:
                # water: low roughness in puddles, more on open asphalt; micro facets stretch lights towards the camera by themselves
                fu = (X + 16) / 32 * nw - .5; fv = zz / Lp * nh - .5; iu = math.floor(fu); iv = math.floor(fv); fu -= iu; fv -= iv; iu = int(iu) % nw; iv = int(iv) % nh; iu2 = (iu + 1) % nw; iv2 = (iv + 1) % nh; q0 = (1 - fu) * (1 - fv); q1 = fu * (1 - fv); q2 = (1 - fu) * fv; q3 = fu * fv
                pud = NT[iv, iu, 0] * q0 + NT[iv, iu2, 0] * q1 + NT[iv2, iu, 0] * q2 + NT[iv2, iu2, 0] * q3; al = (.055 + .16 * pud) * (1.25 if m == WALK else 1.0) + (1 - wk) * .10; a2 = al * al
                vx = Xc - X; vy = Yc; vz = -Z; vd = 1 / math.sqrt(vx * vx + vy * vy + vz * vz); vx *= vd; vy *= vd; vz *= vd
                Nx = (NT[iv, iu, 1] * q0 + NT[iv, iu2, 1] * q1 + NT[iv2, iu, 1] * q2 + NT[iv2, iu2, 1] * q3) * .05; Nz = (NT[iv, iu, 2] * q0 + NT[iv, iu2, 2] * q1 + NT[iv2, iu, 2] * q2 + NT[iv2, iu2, 2] * q3) * .05
                cv = max(vy, .02); dry = tun > .5 and under > 0; sw = wk
                if snw > 0: sw = .45 * wk; al += .06; a2 = al * al
                if dry: al = al * (1 - us) + (.30 + .10 * pud) * us; a2 = al * al; Nx *= 1 - .8 * us; Nz *= 1 - .8 * us; sw = 1 - .70 * us
                for l in range(LS.shape[0]):
                    dx = LS[l, 0] - X; dy = LS[l, 1] - Y; dz = LS[l, 2] - Z
                    lz = (LS[l, 2] + z0) % Lp; ul = 1.0 if (br1 > 0 and (lz - br0) % Lp < br1 - br0) else 0.0
                    kk = 1.
                    if ul != under and (ul > 0 or dy > 2.) and tun < .5: kk = 1 - us
                    if kk < .01: continue
                    d2 = dx * dx + dy * dy + dz * dz; di = 1 / math.sqrt(d2); dx *= di; dy *= di; dz *= di
                    if dy <= 0: continue
                    hx = dx + vx; hy = dy + vy; hz = dz + vz; hi = 1 / math.sqrt(hx * hx + hy * hy + hz * hz); hx *= hi; hy *= hi; hz *= hi
                    nh_ = (hx * Nx + hy + hz * Nz) / math.sqrt(1 + Nx * Nx + Nz * Nz)
                    a2l = a2 + (LS[l, 6] * di) ** 2 * .3
                    dd = nh_ * nh_ * (a2l - 1) + 1; D = a2l / (3.1416 * dd * dd)
                    vh = vx * hx + vy * hy + vz * hz; q5 = 1 - vh; q2 = q5 * q5; Fr = .02 + .98 * q2 * q2 * q5; sd = 1 / di
                    k = kk * sw * min(D * Fr / (4 * cv) , 60.) / (sd * math.sqrt(sd) * .93 + 20) * math.sqrt(math.sqrt(dy))
                    r += LS[l, 3] * k; g += LS[l, 4] * k; b += LS[l, 5] * k
                if sr + sg + sb > 0 and under == 0:                          # silver path of the moon on the road
                    hx = sx_ + vx; hy = sy_ + vy; hz = sz_ + vz; hi = 1 / math.sqrt(hx * hx + hy * hy + hz * hz); hx *= hi; hy *= hi; hz *= hi; nh_ = (hx * Nx + hy + hz * Nz) / math.sqrt(1 + Nx * Nx + Nz * Nz); a2l = a2 + .004; dd = nh_ * nh_ * (a2l - 1) + 1; D = a2l / (3.1416 * dd * dd); q5 = 1 - (vx * hx + vy * hy + vz * hz); q2 = q5 * q5; Fr = .02 + .98 * q2 * q2 * q5; k = sw * min(D * Fr / (4 * cv), 60.) * 1.6; r += sr * k; g += sg * k; b += sb * k
                wet[y, x] = wk * (.02 + .98 * (1 - cv) ** 5) * (1.0 - .55 * pud) * (1 - .78 * us if dry else (.35 if snw > 0 else 1.))
            fg = 1 - math.exp(-z * fog * (.5 if m == TREE and tun > .5 else 1.))
            if under > 0: fg *= .5
            out[y, x, 0] = r * (1 - fg) + fc0 * fg; out[y, x, 1] = g * (1 - fg) + fc1 * fg; out[y, x, 2] = b * (1 - fg) + fc2 * fg

@njit(parallel=True, cache=True, fastmath=True)
def cards(out, zb, C, AT, W0, H0, LV, fog, fc):
    """trees from the far ones to the near ones. C rows: x0, x1, ytop, ybase, z, layer, flip, top rgb, base rgb, snow rgb, fade"""
    H, W = zb.shape; NB = 8
    for b in prange(NB):
        by0 = b * H // NB; by1 = (b + 1) * H // NB
        for i in range(C.shape[0]):
            x0, x1, y0, y1, z = C[i, 0], C[i, 1], C[i, 2], C[i, 3], C[i, 4]
            if y1 < by0 or y0 > by1 or x1 < 0 or x0 > W or x1 - x0 < .6: continue
            t = int(C[i, 5]); fl = C[i, 6] > 0; su = W0 / (x1 - x0); sv = H0 / (y1 - y0); lod = min(LV - 1.001, max(0., math.log2(max(su * max(1., C[i, 17]), sv, 1.)))); l0 = int(lod); lf = lod - l0; fg = 1 - math.exp(-z * fog); off0 = 2 * H0 - (2 * H0 >> l0); off1 = 2 * H0 - (2 * H0 >> (l0 + 1)); w0 = W0 >> l0; h0 = H0 >> l0; w1 = W0 >> (l0 + 1); h1 = H0 >> (l0 + 1)
            for y in range(max(by0, int(y0)), min(by1, int(y1) + 1)):
                v = (y + .5 - y0) / (y1 - y0)
                if v <= 0 or v >= 1: continue
                for x in range(max(0, int(x0)), min(W, int(x1) + 1)):
                    if z >= zb[y, x]: continue
                    u = (x + .5 - x0) / (x1 - x0)
                    if u <= 0 or u >= 1: continue
                    if fl: u = 1 - u
                    a = s = 0.
                    for l in range(2):
                        ww, hh, of, k = (w0, h0, off0, 1 - lf) if l == 0 else (w1, h1, off1, lf)
                        px = min(max(u * ww - .5, 0.), ww - 1.001); py = min(max(v * hh - .5, 0.), hh - 1.001); ix = int(px); iy = int(py); p = px - ix; q = py - iy; iy += of
                        c0 = (1 - p) * (1 - q) * k; c1 = p * (1 - q) * k; c2 = (1 - p) * q * k; c3 = p * q * k
                        a += AT[t, iy, ix, 0] * c0 + AT[t, iy, ix + 1, 0] * c1 + AT[t, iy + 1, ix, 0] * c2 + AT[t, iy + 1, ix + 1, 0] * c3; s += AT[t, iy, ix, 1] * c0 + AT[t, iy, ix + 1, 1] * c1 + AT[t, iy + 1, ix, 1] * c2 + AT[t, iy + 1, ix + 1, 1] * c3
                    a = max(a, s * .9) * C[i, 16]
                    if a < .004: continue
                    s = min(1., s)
                    for c in range(3):
                        e = C[i, 7 + c] * (1 - v) + C[i, 10 + c] * v; e = e * (1 - s) + C[i, 13 + c] * e * s; out[y, x, c] = out[y, x, c] * (1 - a) + (e * (1 - fg) + fc[c] * fg) * a
                    if a > .55: zb[y, x] = z

@njit(cache=True, fastmath=True)
def lines(out, zb, P, fog, fc):
    """thin things: wires, cables, railings. P rows: x0,y0,z0,x1,y1,z1, half width px, r,g,b, alpha"""
    H, W = zb.shape
    for i in range(P.shape[0]):
        x0, y0, z0, x1, y1, z1, w, r, g, b, al = P[i]
        if z0 < .5 or z1 < .5: continue
        if max(x0, x1) < -3 or min(x0, x1) > W + 3 or max(y0, y1) < -3 or min(y0, y1) > H + 3: continue
        if w < .5: al *= w * 2; w = .5
        dx, dy = x1 - x0, y1 - y0; L2 = dx * dx + dy * dy + 1e-9; st = abs(dy) > abs(dx); a0, a1 = (min(y0, y1), max(y0, y1)) if st else (min(x0, x1), max(x0, x1)); pad = w * 1.5 + 1
        for a in range(int(max(0, a0 - .5)), int(min((H if st else W) - 1, a1 + .5)) + 1):
            q = ((a + .5) - (y0 if st else x0)) / (dy if st else dx) if abs(dy if st else dx) > 1e-6 else 0.; q = min(1., max(0., q)); c = (x0 + dx * q) if st else (y0 + dy * q)
            for e in range(int(max(0, c - pad)), int(min((W if st else H) - 1, c + pad)) + 1):
                x, y = (e, a) if st else (a, e); z = 1 / ((1 - q) / z0 + q / z1)
                if z >= zb[y, x]: continue
                d = abs((x + .5 - x0) * dy - (y + .5 - y0) * dx) / math.sqrt(L2); k = min(1., max(0., w + .5 - d)) * al
                if k <= 0: continue
                fg = 1 - math.exp(-z * fog); out[y, x, 0] = out[y, x, 0] * (1 - k) + (r * (1 - fg) + fc[0] * fg) * k; out[y, x, 1] = out[y, x, 1] * (1 - k) + (g * (1 - fg) + fc[1] * fg) * k; out[y, x, 2] = out[y, x, 2] * (1 - k) + (b * (1 - fg) + fc[2] * fg) * k

@njit(parallel=True, cache=True, fastmath=True)
def haze(out, zb, C, f, cx, cy, sig, own, pit):
    """light that hangs in fog and rain around each lamp. C rows in camera space: x,y,z,r,g,b,kind (0 all around, 1 street lamp shining down, 2 headlight shining at us)"""
    H, W = zb.shape; NS = 5
    for y in prange(H):
        for x in range(W):
            dx = (x + .5 - cx) / f; dy = (cy - y - .5) / f; n = 1 / math.sqrt(dx * dx + dy * dy + 1); dx *= n; dy *= n; dz = n; tm = min(zb[y, x] / n, 420.)
            for i in range(C.shape[0]):
                px, py, pz = C[i, 0], C[i, 1], C[i, 2]; b = dx * px + dy * py + dz * pz; h = math.sqrt(max(px * px + py * py + pz * pz - b * b, .02)); t0 = math.atan(-b / h); t1 = math.atan((tm - b) / h); d = (t1 - t0) / NS; s = 0.
                if t1 <= t0: continue
                for k in range(NS):
                    q = h * math.tan(t0 + (k + .5) * d); r = math.sqrt(h * h + q * q); w = math.exp(-sig * (r + max(0., b + q)))
                    if C[i, 6] == 1: c = -(dy * (b + q) - py) / r; c = min(1., max(0., (c + .10) * 1.25)); w *= .06 + .94 * c * c * (3 - 2 * c)
                    elif C[i, 6] == 2: c = (pz - dz * (b + q)) / r; w *= .05 + 5. * max(0., c) ** 24 + .6 * max(0., c) ** 4
                    s += w
                s *= d / h * sig * .30; out[y, x, 0] += C[i, 3] * s; out[y, x, 1] += C[i, 4] * s; out[y, x, 2] += C[i, 5] * s
            if own > 0:                                                       # the car's own beam in the fog
                e = dy / n - pit; k = min(1., max(0., (.030 - e) * 14)); lat = math.exp(-(dx / n * 1.6) ** 2); s = own * k * lat * (math.atan(min(tm, 60.) / 4.) - math.atan(1.5 / 4.)) * sig; out[y, x, 0] += s; out[y, x, 1] += s * .94; out[y, x, 2] += s * .84

@njit(cache=True, fastmath=True)
def sprites(im, zb, S, f, cx, cy, Rc, rim, soft):
    """S rows: x0,y0,x1,y1 (screen, start and end of the exposure), z, r,g,b (radiance in the disc), own radius px"""
    H, W = zb.shape
    for i in range(S.shape[0]):
        x0, y0, x1, y1, z, cr, cg, cb, own = S[i]; R = Rc + own
        L = math.hypot(x1 - x0, y1 - y0)
        if L > 160: continue
        n = int(min(48, 1 + L / max(.8, R * .13))); mxx = (x0 + x1) / 2; myy = (y0 + y1) / 2
        if mxx < -R - L or mxx > W + R + L or myy < -R - L or myy > H + R + L: continue
        vis = 0; tot = 0
        for a in range(-2, 3):
            for b in range(-2, 3):
                if a * a + b * b > 5: continue
                px = int(min(max(mxx + a * R * .42, 0), W - 1)); py = int(min(max(myy + b * R * .42, 0), H - 1)); tot += 1
                if zb[py, px] > z - .6: vis += 1
        if vis == 0: continue
        w = vis / tot / n
        for s in range(n):
            q = (s + .5) / n; x = x0 + (x1 - x0) * q; y = y0 + (y1 - y0) * q
            xa = int(max(0, x - R - 2)); xb = int(min(W - 1, x + R + 2)); ya = int(max(0, y - R - 2)); yb = int(min(H - 1, y + R + 2))
            for yy in range(ya, yb + 1):
                for xx in range(xa, xb + 1):
                    d = math.sqrt((xx + .5 - x) ** 2 + (yy + .5 - y) ** 2); m = (R - d) / soft + .5
                    if m <= 0: continue
                    if m > 1: m = 1.
                    m *= (1 - rim) + rim * 1.6 * min(1., (d / R)) ** 5
                    im[yy, xx, 0] += cr * w * m; im[yy, xx, 1] += cg * w * m; im[yy, xx, 2] += cb * w * m

def disc_kernel(R):
    n = int(math.ceil(R)) * 2 + 1; c = n // 2; yy, xx = np.mgrid[:n, :n]
    d = np.hypot(xx - c, yy - c); k = np.clip(R - d + .5, 0, 1); return (k / k.sum()).astype(np.float32)
