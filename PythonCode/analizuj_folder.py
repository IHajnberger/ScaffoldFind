"""Analiza wszystkich zdjec z folderu: detekcja elementow rusztowania + inspekcja.

Dla kazdego zdjecia zapisuje osobny plik JSON (i obraz z naniesionym wynikiem):
    <wejscie>/budynek01.jpg  ->  <wyjscie>/budynek01.json, <wyjscie>/budynek01.jpg
oraz zbiorczy plik <wyjscie>/podsumowanie.csv.

Wspolrzedne w JSON sa w pikselach zdjecia wejsciowego (po uwzglednieniu znacznika EXIF).

Uzycie:
    python analizuj_folder.py --wejscie zdjecia/ --wyjscie wyniki/ [--tryb scisly|zgodny] [--bez-obrazow]
"""
import argparse
import csv
import json
import time
from pathlib import Path

import cv2
import numpy as np

import main as v4
import inspekcja as ins

COFNIJ_OBROT = {90: cv2.ROTATE_90_COUNTERCLOCKWISE, 270: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180}


def do_wejscia(pts, rot, h, w):
    """Punkty (N, 2) z obrazu obroconego przez detect_oriented -> wspolrzedne zdjecia wejsciowego (h x w)."""
    x, y = pts[:, 0], pts[:, 1]
    if rot == 90:
        return np.stack([y, h - 1 - x], 1)
    if rot == 270:
        return np.stack([w - 1 - y, x], 1)
    if rot == 180:
        return np.stack([w - 1 - x, h - 1 - y], 1)
    return pts


def odcinki(seg, rot, h, w):
    """Lista odcinkow [x1, y1, x2, y2] w ukladzie zdjecia wejsciowego, zaokraglona do 0,1 px."""
    seg = np.asarray(seg, float).reshape(-1, 4)
    if not len(seg):
        return []
    p = do_wejscia(seg[:, :2], rot, h, w)
    q = do_wejscia(seg[:, 2:], rot, h, w)
    return np.round(np.hstack([p, q]), 1).tolist()


def analizuj(sciezka, scisla=True):
    """Zwraca (wynik_json, obraz_z_wynikiem) albo (None, None), gdy zdjecia nie da sie wczytac."""
    img = v4.load_image(sciezka)
    if img is None:
        return None, None
    h, w = img.shape[:2]
    t0 = time.time()
    img_r, res, rot = v4.detect_oriented(img)
    r = v4.to_original(res)
    rep = ins.inspect(res, scisla=scisla)
    czas = time.time() - t0

    wezly = []
    if r["nodes"]:
        P = do_wejscia(np.array([(x, y) for x, y, _ in r["nodes"]], float), rot, h, w)
        wezly = [{"x": round(float(x), 1), "y": round(float(y), 1), "zaobserwowany": bool(o)}
                 for (x, y), (_, _, o) in zip(P, r["nodes"])]

    braki = []
    for d in rep.get("defects", []):
        b = {"typ": d["type"], "poziom": d["level"], "przeslo": d["bay"],
             "linia": odcinki([d["line"]], rot, h, w)[0], "w_bloku": bool(d.get("in_block", False))}
        if "rail" in d:
            b["rzad"] = d["rail"]
        braki.append(b)

    st = r["struct"]
    wynik = {
        "zdjecie": Path(sciezka).name,
        "wersja_modelu": v4.VERSION,
        "tryb_inspekcji": "scisly" if scisla else "zgodny",
        "rozmiar": [w, h],
        "obrot": rot,
        "czas_s": round(czas, 2),
        "struktura": st is not None,
        "liczba_poziomow": int(st["decks"]) if st else 0,
        "wezly": wezly,
        "slupki": odcinki(r["V"], rot, h, w),
        "barierki": odcinki(r["H"], rot, h, w),
        "pomosty": odcinki(r["decks"], rot, h, w),
        "inspekcja": {
            "status": rep.get("status"),
            "sprawdzone_pola": rep.get("checked", 0),
            "wyciete_bloki": rep.get("missing_blocks", 0),
            "braki": braki,
        },
    }

    vis = ins.draw_defects(v4.draw(img_r, r), rep, orig=img_r)
    if rot in COFNIJ_OBROT:
        vis = cv2.rotate(vis, COFNIJ_OBROT[rot])
    return wynik, vis


def main():
    ap = argparse.ArgumentParser(description="Detekcja i inspekcja rusztowan dla calego folderu zdjec.")
    ap.add_argument("--wejscie", required=True, help="folder ze zdjeciami (.jpg, .jpeg, .png, .bmp)")
    ap.add_argument("--wyjscie", required=True, help="folder na wyniki (zostanie utworzony)")
    ap.add_argument("--tryb", choices=["scisly", "zgodny"], default="scisly", help="tryb inspekcji")
    ap.add_argument("--bez-obrazow", action="store_true", help="zapisuj tylko pliki JSON")
    a = ap.parse_args()

    wyj = Path(a.wyjscie)
    wyj.mkdir(parents=True, exist_ok=True)
    pliki = v4.list_images(a.wejscie)
    print(f"scaffold_v4 {v4.VERSION} | inspekcja: tryb {a.tryb} | zdjec: {len(pliki)}")

    wiersze = []
    for i, f in enumerate(pliki, 1):
        wynik, vis = analizuj(f, a.tryb == "scisly")
        if wynik is None:
            print(f"[{i}/{len(pliki)}] {f.name}: nie udalo sie wczytac, pominieto")
            continue
        with open(wyj / f"{f.stem}.json", "w", encoding="utf-8") as fh:
            json.dump(wynik, fh, indent=2, ensure_ascii=False)
        if not a.bez_obrazow:
            v4.save_image(wyj / f"{f.stem}.jpg", vis)
        br = wynik["inspekcja"]["braki"]
        wiersze.append({"zdjecie": f.name, "struktura": wynik["struktura"],
                        "poziomy": wynik["liczba_poziomow"], "wezly": len(wynik["wezly"]),
                        "braki_barierek": sum(b["typ"] == "BRAK BARIERKI" for b in br),
                        "braki_desek": sum(b["typ"] != "BRAK BARIERKI" for b in br),
                        "czas_s": wynik["czas_s"]})
        print(f"[{i}/{len(pliki)}] {f.name}: struktura={wynik['struktura']}, wezly={len(wynik['wezly'])}, "
              f"braki={len(br)}, {wynik['czas_s']} s")

    if wiersze:
        with open(wyj / "podsumowanie.csv", "w", newline="", encoding="utf-8") as fh:
            wr = csv.DictWriter(fh, fieldnames=list(wiersze[0]), delimiter=";")
            wr.writeheader()
            wr.writerows(wiersze)
    print(f"Wyniki: {wyj.resolve()}")


if __name__ == "__main__":
    main()
