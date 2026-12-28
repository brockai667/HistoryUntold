"""Trees and grass drawn once as flat cards (own drawing, no pictures): alpha + tone (tone > 1 = snow on the branch). Smaller copies are packed under
the big one, so that thin twigs far away turn into soft grey and never flicker."""
import math, numpy as np, cv2
CW, CH, LV = 384, 512, 6
KIND = {}                                                                     # name -> list of layers in the atlas

def _line(im, x0, y0, x1, y1, w, v):
    if w < 1.: v = v * max(w, .25); w = 1.
    cv2.line(im, (int(x0 * 16), int(y0 * 16)), (int(x1 * 16), int(y1 * 16)), int(min(255, v)), max(1, int(round(w))), cv2.LINE_AA, 4)

def bare(r, W, H, spread=1., up=.05, depth=10, trunk=.17, lead=.86, side=.66):
    """a winter tree: a leading stem that keeps going and side branches that leave it, down to thin twigs"""
    im = np.zeros((H, W), np.uint8)
    def br(x, y, a, l, w, d):
        if d <= 0 or l < 3: return
        k = 3
        for _ in range(k): a += r.normal() * .06 - a * up; x1 = x + math.sin(a) * l / k; y1 = y - math.cos(a) * l / k; _line(im, x, y, x1, y1, w, 255); x, y = x1, y1
        sd = r.choice([-1, 1]); br(x, y, a - sd * r.uniform(.04, .22) * spread, l * r.uniform(lead - .08, lead + .04), w * .80, d - 1); br(x, y, a + sd * r.uniform(.42, .80) * spread, l * r.uniform(side - .08, side + .14), w * .56, d - 1)
        if r.random() < .45: br(x, y, a - sd * r.uniform(.45, .85) * spread, l * r.uniform(side - .15, side + .05), w * .46, d - 2)
    br(W / 2, H - 1, r.normal() * .03, H * trunk, W * .030, depth); return im.astype(np.float32) / 255, None

def conifer(r, W, H, snow=0., wide=.40, dense=1.):
    im = np.zeros((H, W), np.uint8); sn = np.zeros((H, W), np.uint8); c = W / 2; _line(im, c, H - 1, c, H * .02, W * .022, 255); y = H * .02; phase = r.uniform(0, 6)
    while y < H * .955:
        q = y / H; w = W * wide * (q ** .82) * (1 + .16 * math.sin(q * 23 + phase) + r.normal() * .10) + 2; step = H * (.0065 + .012 * q) / dense
        for sd in (-1, 1):
            for _ in range(2):
                L = w * r.uniform(.62, 1.08); dr = .20 + .34 * q; n = max(3, int(L / 6)); px, py = c, y
                for i in range(n):
                    u = (i + 1) / n; x1 = c + sd * L * u; y1 = y + L * dr * u ** 1.35 - L * .10 * max(0, u - .75) * 2 + r.normal() * .8; _line(im, px, py, x1, y1, 2.2 * (1 - u) + 1.0, 235)
                    for _k in range(3): a = r.uniform(.2, 1.3); nl = r.uniform(3, 9) * (.6 + q); _line(im, x1, y1, x1 + sd * math.cos(a) * nl, y1 + math.sin(a) * nl, 1., 205)
                    if snow and r.random() < snow: _line(sn, px, py - 1.6, x1, y1 - 1.6, 2.6, 255)
                    px, py = x1, y1
        y += step
    return im.astype(np.float32) / 255, sn.astype(np.float32) / 255

def pine(r, W, H):
    """tall bare trunk, crown only on top"""
    im = np.zeros((H, W), np.uint8); c = W / 2; x = c; pts = [(c, H - 1)]
    for k in range(1, 9): x += r.normal() * W * .010; pts.append((x, H - 1 - H * .93 * k / 8))
    for i in range(8): _line(im, *pts[i], *pts[i + 1], W * .034 * (1 - i / 11), 255)
    for _ in range(11):
        k = r.uniform(4.3, 8); i = int(min(k, 7)); f = k - i; bx = pts[i][0] * (1 - f) + pts[i + 1][0] * f; by = pts[i][1] * (1 - f) + pts[i + 1][1] * f; sd = r.choice([-1, 1]); L = W * r.uniform(.12, .36) * (1.15 - .07 * k); ex, ey = bx + sd * L, by - L * r.uniform(-.1, .5); _line(im, bx, by, ex, ey, 3, 255)
        for _k in range(70): u = r.uniform(.35, 1.1); px = bx + (ex - bx) * u + r.normal() * L * .15; py = by + (ey - by) * u - abs(r.normal()) * L * .14; a = r.uniform(0, math.pi); _line(im, px, py, px + math.cos(a) * 9, py - math.sin(a) * 7, 1.4, 190)
    return im.astype(np.float32) / 255, None

def round_(r, W, H):
    """a leafy or thick crown, for summer-like coast trees and hedges"""
    im = np.zeros((H, W), np.uint8); _line(im, W / 2, H - 1, W / 2 + r.normal() * 6, H * .5, W * .045, 255)
    for _ in range(900): a, q = r.uniform(0, 2 * math.pi), math.sqrt(r.random()); x = W / 2 + math.cos(a) * q * W * .40 * (1 + .12 * math.sin(a * 3 + 1)); y = H * .36 + math.sin(a) * q * H * .31; cv2.ellipse(im, (int(x), int(y)), (int(r.uniform(4, 13)), int(r.uniform(3, 8))), r.uniform(0, 180), 0, 360, int(r.uniform(170, 255)), -1, cv2.LINE_AA)
    return im.astype(np.float32) / 255, None

def palm(r, W, H):
    im = np.zeros((H, W), np.uint8); x = W / 2; y = H - 1.; lean = r.normal() * .05; tx, ty = x, y
    for k in range(20): nx = tx + math.sin(lean * (1 + k * .12)) * H * .038; ny = ty - H * .038; _line(im, tx, ty, nx, ny, W * (.030 - .0006 * k), 255); tx, ty = nx, ny
    for _ in range(24):
        a = r.uniform(-1.9, 1.9); L = W * r.uniform(.30, .44); px, py = tx, ty; g = a
        for i in range(12):
            u = i / 11; g = a + (1.25 if a > 0 else -1.25) * u ** 1.5; nx = px + math.sin(g) * L / 12; ny = py - math.cos(g) * L / 12; _line(im, px, py, nx, ny, 2, 255)
            for sd in (-1, 1): b = g + sd * .85; l = L * .20 * math.sin(math.pi * min(1, u * .85 + .15)); _line(im, nx, ny, nx + math.sin(b) * l, ny - math.cos(b) * l + l * .35, 1.3, 215)
            px, py = nx, ny
    return im.astype(np.float32) / 255, None

def grass(r, W, H, snow=0.):
    im = np.zeros((H, W), np.uint8)
    for _ in range(210): x = r.uniform(W * .04, W * .96); h = H * r.uniform(.25, .95) * math.sin(math.pi * x / W) ** .5; l = r.normal() * .35; _line(im, x, H - 1, x + l * h * .3, H - 1 - h * .6, 1.6, 230); _line(im, x + l * h * .3, H - 1 - h * .6, x + l * h * .75, H - 1 - h, 1., 180)
    return im.astype(np.float32) / 255, None

def bush(r, W, H):
    im = np.zeros((H, W), np.uint8)
    for _ in range(60):
        x = W / 2 + r.normal() * W * .10; y = H - 1.; a = r.uniform(-1., 1.)
        for k in range(8): nx = x + math.sin(a) * H * .085; ny = y - math.cos(a) * H * .085; _line(im, x, y, nx, ny, 2.2 - .2 * k, 220); a += r.normal() * .22; x, y = nx, ny
    return im.astype(np.float32) / 255, None

def atlas(seed, snow=0.):
    """[layers, 2*CH, CW, 2]"""
    r = np.random.default_rng(seed); L = []; KIND.clear()
    def put(name, f, n, **k):
        KIND[name] = []
        for _ in range(n):
            a, s = f(r, CW, CH, **k); m = np.zeros((2 * CH, CW, 2), np.float32); s = np.zeros_like(a) if s is None else s; y = 0; A, S = a, np.maximum(a * .0, s)
            for l in range(LV): h, w = CH >> l, CW >> l; m[y:y + h, :w, 0] = A; m[y:y + h, :w, 1] = S; y += h; A, S = (cv2.resize(q, (w // 2, h // 2), interpolation=cv2.INTER_AREA) for q in (A, S))
            KIND[name].append(len(L)); L.append(m)
    put("bare", bare, 4); put("oak", bare, 2, spread=1.35, up=.02, trunk=.14, side=.74); put("poplar", bare, 2, spread=.42, up=.22, trunk=.13, lead=.89, side=.70); put("fir", conifer, 4, snow=snow); put("slim", conifer, 2, snow=snow, wide=.24); put("pine", pine, 3); put("round", round_, 2); put("palm", palm, 2); put("grass", grass, 3); put("bush", bush, 2)
    return np.stack(L)
