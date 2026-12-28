"""Is the loop point a jump? Compares last->first with every ordinary neighbouring pair of frames (same measure as check.py)."""
import sys, cv2, numpy as np
c = cv2.VideoCapture(sys.argv[1]); G = []
while True:
    ok, a = c.read()
    if not ok: break
    G.append(cv2.cvtColor(cv2.resize(a, (270, 480), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32))
d = np.array([np.abs(G[i] - G[(i + 1) % len(G)]).mean() for i in range(len(G))]); m = np.array([g.mean() for g in G])
print(len(G), "frames; last->first", d[-1].round(2), "| neighbours: median", np.median(d).round(2), "p90", np.percentile(d, 90).round(2), "max", d.max().round(2), "at", d.argmax() / 30, "| last 4", d[-5:-1].round(2), "first 4", d[:4].round(2))
print("mean luma last/first", m[-1].round(1), m[0].round(1), "| lowest mean luma", m.min().round(1), "at", m.argmin() / 30, "| in 8.0-9.2 s", m[240:276].min().round(1))
g = []                                                                     # the gate's own sampling: 15 fps, so its last sample is two frames before the first
p = __import__("subprocess").run(["ffmpeg", "-v", "error", "-nostdin", "-i", sys.argv[1], "-vf", "fps=15,scale=180:320,format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
g = np.frombuffer(p, np.uint8).reshape(-1, 320, 180).astype(np.float32); e = np.abs(np.diff(g, axis=0)).mean((1, 2))
print("at the gate's sampling: loop", np.abs(g[0] - g[-1]).mean().round(2), "| ordinary neighbours: median", np.median(e).round(2), "min", e.min().round(2), "max", e.max().round(2))
