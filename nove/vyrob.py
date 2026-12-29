# -*- coding: utf-8 -*-
"""Nocna cesta: z nove/epizody/<slug>.json spravi hotove 14-sekundove video v slucke a skontroluje ho. Bez PC, zadarmo, vsetko pocitane.

    python nove/vyrob.py <slug> --out out                 # <slug>.mp4 .txt .jpg a -prehlad.jpg; kod 1 = nieco nepreslo, do zasoby nejde
    python nove/vyrob.py <slug> --out out --snimky 0,7,13.9   # len obrazky na posudenie (sekundy videa)
    python nove/vyrob.py --texty                          # kontrola titulkov a popisov vsetkych epizod

Epizoda: title, caption, event (co sa v zabere stane), film = svet a kamera (nove/cesta/scene.py, sky.py, film.py), sound = zvuk a hudba (sound.py, music.py).
film.start = sekunda okruhu, ktorou video zacina; okruh je uzavrety, takze zacat sa da kdekolvek."""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

TU = Path(__file__).resolve().parent
EPIZODY = TU / "epizody"
PRIZNANIE = "Computer-made scene, not real footage."
FPS, NF, W, H = 30, 420, 1080, 1920
OBRAZ = "16600k"                       # + zvuk 192k = asi 17 Mbit/s; Instagram nad 25 Mbit/s video odmietne, nas strop je 20


def nacitaj(slug):
    return json.loads((EPIZODY / f"{slug}.json").read_text(encoding="utf-8"))


def chyby_textu(slug):
    ep, zle = nacitaj(slug), []
    t, c = ep["title"].strip(), ep["caption"].strip()
    riadky = c.split("\n")
    if not re.fullmatch(r"road-\d{3}(-[a-z0-9]+)+", slug):
        zle.append("slug ma byt road-000-nieco")
    if not 3 <= len(t) <= 60 or "#" in t:
        zle.append(f"titulok {len(t)} znakov (najviac 60, bez #)")
    if PRIZNANIE not in riadky:
        zle.append("v popise chyba riadok: " + PRIZNANIE)
    if not 3 <= len(re.findall(r"#\w+", c)) <= 5:
        zle.append("hashtagov ma byt 3 az 5")
    for p in EPIZODY.glob("*.json"):
        if p.stem != slug:
            e = json.loads(p.read_text(encoding="utf-8"))
            if e["title"].strip().lower() == t.lower():
                zle.append(f"rovnaky titulok ma {p.stem}")
            if e["caption"].split("\n")[0].strip().lower() == riadky[0].strip().lower():
                zle.append(f"rovnaky popis ma {p.stem}")
    return zle


def ff(*args, **k):
    return subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-y", "-v", "error", *map(str, args)], check=True, **k)


def cast(slug, k, n, kam):
    """Jeden proces: k-ta z n casti videa, skoro bezstratovo."""
    import film
    ep = nacitaj(slug)
    t0 = time.time()
    F = film.Film(ep["film"])
    st = int(round(ep["film"].get("start", 0) * FPS))
    a, b = NF * k // n, NF * (k + 1) // n
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-vf", "scale=out_color_matrix=bt709:out_range=tv", "-c:v", "libx264",
                          "-preset", "ultrafast", "-qp", "5", "-pix_fmt", "yuv420p", "-threads", "2", kam], stdin=subprocess.PIPE)
    print(f"cast {k + 1}/{n}: pripravene za {time.time() - t0:.0f} s", flush=True)
    for f in range(a, b):
        p.stdin.write(F.frame(st + f).tobytes())
        if (f - a) % 30 == 29:
            print(f"cast {k + 1}/{n}: {f - a + 1}/{b - a} obrazkov, {time.time() - t0:.0f} s", flush=True)
    p.stdin.close()
    sys.exit(p.wait())


def snimky(slug, casy, out):
    import cv2
    import film
    import numpy as np
    ep = nacitaj(slug)
    F = film.Film(ep["film"])
    st = int(round(ep["film"].get("start", 0) * FPS))
    cv2.imwrite(str(out / f"{slug}-snimky.jpg"), np.hstack([F.frame(st + int(round(t * FPS))) for t in casy]), [cv2.IMWRITE_JPEG_QUALITY, 92])


def citaj(video, w, h, fmt="bgr24", krok=1, vstup=("-i",)):
    import numpy as np
    r = ff(*vstup, video, "-vf", f"select=not(mod(n\\,{krok})),scale={w}:{h}:flags=area", "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", fmt, "-", capture_output=True)
    return np.frombuffer(r.stdout, np.uint8).reshape((-1, h, w, 3) if fmt == "bgr24" else (-1, h, w))


def prehlad(video, kam):
    """28 obrazkov z celeho videa a pod nimi spoj slucky: posledne tri a prve tri."""
    import cv2
    import numpy as np
    w, h = 216, 384
    G = citaj(video, w, h)
    def bunka(i, napis):
        a = G[i].copy()
        cv2.putText(a, napis, (6, 20), cv2.FONT_HERSHEY_SIMPLEX, .5, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(a, napis, (6, 20), cv2.FONT_HERSHEY_SIMPLEX, .5, (255, 255, 255), 1, cv2.LINE_AA)
        return cv2.copyMakeBorder(a, 2, 2, 2, 2, cv2.BORDER_CONSTANT)
    B = [bunka(i * 15, f"{i / 2:.1f} s") for i in range(28)] + [bunka(i % len(G), f"spoj {i:+d}") for i in (-3, -2, -1, 0, 1, 2, 3)]
    cv2.imwrite(str(kam), np.vstack([np.hstack(B[r * 7:r * 7 + 7]) for r in range(5)]), [cv2.IMWRITE_JPEG_QUALITY, 88])


def posun(casti, okno=20):
    """Okruh je uzavrety, preto video moze zacat aj o par obrazkov skor alebo neskor. Vyberie najpokojnejsi spoj slucky v okoli ziadaneho zaciatku."""
    import numpy as np
    G = citaj(casti, 270, 480, "gray", vstup=("-f", "concat", "-i")).astype(np.float32)
    if len(G) != NF:
        raise SystemExit(f"::error::spocitanych obrazkov je {len(G)}, ma ich byt {NF}")
    k = min(range(-okno, okno + 1), key=lambda k: np.abs(G[k % NF] - G[(k - 2) % NF]).mean() + .02 * abs(k))
    print(f"zaciatok posunuty o {k / FPS:+.2f} s, rozdiel na spoji {np.abs(G[k % NF] - G[(k - 2) % NF]).mean():.1f}", flush=True)
    return k


def kontrola(video):
    """Spolocna kontrola check.py a k nej to, co je dolezite prave tu: spoj slucky v obraze aj vo zvuku, datovy tok, spicky."""
    import numpy as np
    zle = []
    def ok(co, hodnota, plati, ma):
        print(("ok   " if plati else "FAIL ") + f"{co}: {hodnota}   ({ma})", flush=True)
        if not plati:
            zle.append(co)
    if subprocess.run([sys.executable, str(TU / "cesta" / "check.py"), str(video), "--kind", "trance", "--min", "13.9", "--max", "14.1", "--loop", "5", "--still", "0.5"]).returncode:
        zle.append("check.py")
    mbit = video.stat().st_size * 8 / 14 / 1e6
    ok("mbit_s", round(mbit, 1), 6 <= mbit <= 20, "6 az 20")
    G = citaj(video, 270, 480, "gray").astype(np.float32)
    ok("pocet_obrazkov", len(G), len(G) == NF, f"= {NF}")
    d = np.array([np.abs(G[i] - G[(i + 1) % len(G)]).mean() for i in range(len(G))])
    okolie = float(np.r_[d[-9:-1], d[:8]].max())
    ok("spoj_obrazu", round(float(d[-1]), 2), d[-1] <= max(1.3 * okolie, .8), f"najviac 1.3 x susedne kroky, tie maju do {okolie:.2f}")
    # blik: polovica obrazu na jediny obrazok zosvetlie alebo stmavne a hned sa vrati (auto, stierac ani blesk to nespravia)
    m = np.stack([g.reshape(2, 240, 270).mean((1, 2)) for g in G])
    blik = np.minimum(np.abs(m - np.roll(m, 1, 0)), np.abs(m - np.roll(m, -1, 0))) - np.abs(np.roll(m, 1, 0) - np.roll(m, -1, 0))
    i = int(blik.max(1).argmax())
    ok("blik", round(float(blik.max()), 1), blik.max() <= 3, f"najviac 3 urovne; najsilnejsi v case {i / FPS:.2f} s")
    x = np.frombuffer(ff("-i", video, "-vn", "-ac", "2", "-ar", "48000", "-f", "f32le", "-", capture_output=True).stdout, np.float32).reshape(-1, 2)
    y = x[:14 * 48000]
    s = np.abs(np.diff(np.concatenate([y[-4800:], y[:4800]]), axis=0)).max(1)
    bezne = float(np.sort(np.delete(s, slice(4797, 4802)))[-20])
    ok("spoj_zvuku", round(float(s[4797:4802].max()), 4), len(y) == 14 * 48000 and s[4797:4802].max() <= max(1.6 * bezne, .02), f"skok nie vacsi ako bezny pohyb zvuku {bezne:.4f}")
    t = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-i", str(video), "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True).stderr.decode("utf-8", "ignore").split("Summary:")[-1]
    hlas, spicka = float(re.search(r"I:\s+(-?[\d.]+)", t)[1]), float(re.search(r"Peak:\s+(-?[\d.]+)", t)[1])
    ok("hlasitost", hlas, -16 <= hlas <= -14, "-16 az -14 LUFS")
    ok("spicka", spicka, spicka <= -1.5, "najviac -1.5 dB")
    return zle


def vyrob(slug, out, procesy, vlakna):
    zle = chyby_textu(slug)
    if zle:
        raise SystemExit(f"::error::{slug}: " + "; ".join(zle))
    ep, T0 = nacitaj(slug), time.time()
    prac = out / "_prac"
    prac.mkdir(exist_ok=True)
    P = [subprocess.Popen([sys.executable, "-X", "utf8", "-u", __file__, slug, "--cast", f"{k}/{procesy}", "--out", str(prac)], env={**os.environ, "VLAKNA": str(vlakna)}) for k in range(procesy)]
    if any([p.wait() for p in P]):
        raise SystemExit(f"::error::{slug}: obraz sa nepodarilo spocitat")
    casti = "".join(f"file 'cast{k}.mp4'\n" for k in range(procesy))
    (prac / "okruh.txt").write_text(casti, encoding="utf-8")
    (prac / "casti.txt").write_text(casti * 2, encoding="utf-8")
    k = posun(prac / "okruh.txt")
    ep["film"]["start"] = (round(ep["film"].get("start", 0) * FPS) + k) % NF / FPS
    t1 = time.time()
    import scene
    import sound
    L, _, _ = sound.build(ep, scene.World(ep["film"]), str(prac / "zvuk.wav"))
    t2 = time.time()
    video = out / f"{slug}.mp4"
    x264 = ["-c:v", "libx264", "-preset", "medium", "-b:v", OBRAZ, "-maxrate", "19500k", "-bufsize", "24M", "-g", "30", "-pix_fmt", "yuv420p", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv", "-passlogfile", str(prac / "x264")]
    vstup, x264 = ["-f", "concat", "-i", prac / "casti.txt"], ["-vf", f"trim=start_frame={k % NF}:end_frame={k % NF + NF},setpts=PTS-STARTPTS", *x264]
    ff(*vstup, *x264, "-pass", "1", "-an", "-f", "mp4", os.devnull)
    ff(*vstup, "-i", prac / "zvuk.wav", "-map", "0:v", "-map", "1:a", *x264, "-pass", "2", "-c:a", "aac", "-aac_tns", "0", "-b:a", "192k", "-ar", "48000", "-t", "14", "-movflags", "+faststart", video)        # bez TNS: ffmpeg 6.1 s nim robi z kvapky na skle hlasne lupnutie
    c = round((ep.get("cover", ep["film"]["start"]) - ep["film"]["start"]) % 14 * FPS) % NF        # "cover" = cas vo filme, ak prvy obrazok nie je najlepsi
    ff("-ss", f"{c / FPS:.3f}", "-i", video, "-frames:v", "1", "-vf", "scale=out_color_matrix=bt601:out_range=pc", "-q:v", "2", out / f"{slug}.jpg")
    (out / f"{slug}.txt").write_text(ep["title"].strip() + "\n\n" + ep["caption"].strip() + "\n", encoding="utf-8", newline="\n")
    prehlad(video, out / f"{slug}-prehlad.jpg")
    t3 = time.time()
    zle = kontrola(video)
    for p in prac.iterdir():
        p.unlink()
    prac.rmdir()
    print(f"cas: obraz {(t1 - T0) / 60:.1f} min, zvuk {t2 - t1:.0f} s, kodovanie {t3 - t2:.0f} s, spolu {(time.time() - T0) / 60:.1f} min")
    if zle:
        raise SystemExit(f"::error::{slug} neprešiel kontrolou: " + ", ".join(zle))
    print(f"VYSLEDOK {slug}: OK")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("slug", nargs="?")
    ap.add_argument("--out", default="out")
    ap.add_argument("--procesy", type=int, default=2)
    ap.add_argument("--vlakna", type=int, default=2)
    ap.add_argument("--snimky", default="")
    ap.add_argument("--cast", default="", help=argparse.SUPPRESS)
    ap.add_argument("--texty", action="store_true")
    a = ap.parse_args()
    sys.path.insert(0, str(TU / "cesta"))
    if a.texty:
        zle = {s: z for s in sorted(p.stem for p in EPIZODY.glob("*.json")) if (z := chyby_textu(s))}
        print("\n".join(f"{s}: {'; '.join(z)}" for s, z in zle.items()) or "texty su v poriadku")
        sys.exit(1 if zle else 0)
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    if a.cast:
        k, n = map(int, a.cast.split("/"))
        cast(a.slug, k, n, str(out / f"cast{k}.mp4"))
    elif a.snimky:
        snimky(a.slug, [float(x) for x in a.snimky.split(",")], out)
    else:
        vyrob(a.slug, out, a.procesy, a.vlakna)


if __name__ == "__main__":
    main()
