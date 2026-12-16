"""Inspekcja rusztowania (dodatek do scaffold_v4 >= v6.6): BRAK BARIERKI, BRAK DESKI OCHRONNEJ.

Inspekcja opiera sie WYLACZNIE na tym, co wykryl model detekcji (pole struct["grid"]):
rusztowanie to prostokat przesel x poziomow zajety przez wykryte bloki. Kazde pole tego prostokata,
w ktorym model NIE narysowal bloku, jest sprawdzane:
  - wykryta deska, brak barierek          -> BRAK BARIERKI (tylko brakujace rzedy),
  - wykryte barierki, brak deski          -> BRAK DESKI OCHRONNEJ,
  - nic nie wykryto ("wyciety" blok)      -> BRAK DESKI OCHRONNEJ + BRAK BARIERKI (oba rzedy),
  - blok narysowany, ale wykryto w nim deske i tylko JEDNA barierke -> BRAK BARIERKI (drugi rzad).
Tryb scisly (domyslny, inspect(res, scisla=True)): w narysowanym bloku sprawdzany jest kazdy element;
deska/barierka, ktora model tylko UZUPELNIL (w polu nie ma jej koloru / rury), jest zglaszana jako brak.
Brakujace elementy sa dorysowywane na wysokosciach elementow z TEGO SAMEGO poziomu
(barierki: wysokosci rzedow barierek poziomu, deska: wysokosc deski poziomu), miedzy slupkami przesla.
Elementy wykryte w takim polu (np. barierki nad brakujaca deska) sa dorysowywane w zwyklych kolorach,
a kazda dorysowana barierka konczy sie jointem (zolty, gdy modelu nie bylo tam jointa).

Kolory: brak barierki - przerywana linia purpurowa, brak deski - gruba przerywana linia turkusowa.

Uzycie:
  python inspekcja.py --input <folder> [--output <folder>]
"""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np

import main as v4

COL_RAIL = (255, 0, 255)      # BGR: purpurowy
COL_DECK = (255, 255, 0)      # BGR: turkusowy

# Tryb scisly (domyslny): element jest obecny tylko wtedy, gdy model go w danym polu ZOBACZYL.
# Model detekcji celowo uzupelnia krotkie luki (zasloniecie), wiec w trybie zgodnym (scisla=False)
# taki element liczy sie jako obecny; w trybie scislym - jako brak.
DECK_EV = 0.5        # min. czesc przesla z kolorem deski na jej wysokosci
RAIL_EV = 0.5        # min. dowod rury barierki wzdluz przesla
RAIL_REL = 0.8       # ... lub mniej niz to, gdy ten sam rzad barierek na poziomie jest wyraznie widoczny
RAIL_LEVEL = 0.95    # "wyraznie widoczny" = mediana dowodu w pozostalych polach poziomu


def inspect(res, scisla=True):
    """res: wynik v4.detect / v4.detect_oriented. Zwraca raport we wspolrzednych oryginalu.
    scisla=True: brak = model w tym polu NIC nie zobaczyl (takze w narysowanym bloku)."""
    st = res.get("struct")
    if not st or not st.get("grid"):
        return {"status": "inspekcja niemozliwa: brak modelu struktury", "defects": [], "checked": 0}
    s = res["s"]
    n_r = len(st["fractions"])
    rail_name = (lambda j: "glowna" if j == n_r - 1 else "posrednia") if n_r > 1 else (lambda j: "glowna")
    sc = lambda ln: [round(c / s, 1) for c in ln]
    P = np.array([(x, y) for x, y, _ in res["nodes"]]).reshape(-1, 2)
    defects, present, added = [], [], []

    def joint(x, y):                                        # barierka konczy sie jointem: dodaj, jesli go nie ma
        q = np.array([x, y])
        if (len(P) and np.min(np.hypot(*(P - q).T)) < v4.D_MIN) or \
                any(np.hypot(x - a_ * s, y - b_ * s) < v4.D_MIN for a_, b_ in added):
            return
        added.append((round(x / s, 1), round(y / s, 1)))

    level = {}
    for c in st["grid"]:
        level.setdefault(c["level"], []).append(c)
    strict = scisla and "deck_ev" in st["grid"][0]           # starsza wersja modelu: tryb zgodny

    def deck_seen(c):
        if not strict:
            return c["deck"]
        ev = [d["deck_ev"] >= DECK_EV for d in level[c["level"]]]
        if np.mean(ev) < 0.5:                               # kolor desek na tym poziomie niewiarygodny
            return c["deck"]
        return c["deck_ev"] >= DECK_EV

    def rail_seen(c, j):
        if not strict:
            return c["rails"][j]
        e = c["rails_ev"][j]
        others = [d["rails_ev"][j] for d in level[c["level"]] if d is not c]
        return e >= RAIL_EV and not (e < RAIL_REL and others and np.median(others) >= RAIL_LEVEL)

    for c in st["grid"]:
        where = {"level": c["level"], "bay": c["bay"]}
        deck_ok = deck_seen(c)
        rails_ok = [rail_seen(c, j) for j in range(len(c["rails"]))]
        if c["block"]:
            if strict:
                # blok narysowany przez model, ale czesc jego elementow zostala tylko UZUPELNIONA:
                # brak na wysokosci elementow tego poziomu (narysowana linia jest wymazywana)
                if not deck_ok:
                    defects.append({"type": "BRAK DESKI OCHRONNEJ", **where, "line": sc(c["deck_line"]),
                                    "in_block": True})
                missing = [j for j, ok in enumerate(rails_ok) if not ok]
            else:
                # blok kompletny, ale wykryto tylko JEDNA barierke (i deske)
                missing = [c["rails"].index(False)] if c["deck"] and sum(c["rails"]) == 1 and len(c["rails"]) > 1 \
                    else []
            for j in missing:
                ln = c["rail_lines"][j]
                defects.append({"type": "BRAK BARIERKI", "rail": rail_name(j), **where, "line": sc(ln),
                                "in_block": True})
                joint(ln[0], ln[1])
                joint(ln[2], ln[3])
            continue
        # elementy WYKRYTE w polu bez bloku: model ich nie narysowal - dorysowujemy je jako obecne
        if deck_ok:
            present.append({"type": "DESKA", **where, "line": sc(c["deck_line"])})
        else:
            defects.append({"type": "BRAK DESKI OCHRONNEJ", **where, "line": sc(c["deck_line"])})
        for j, ok in enumerate(rails_ok):
            ln = c["rail_lines"][j]
            if ok:
                present.append({"type": "BARIERKA", "rail": rail_name(j), **where, "line": sc(ln)})
            else:
                defects.append({"type": "BRAK BARIERKI", "rail": rail_name(j), **where, "line": sc(ln)})
            joint(ln[0], ln[1])
            joint(ln[2], ln[3])
    return {"status": "OK" if not defects else f"{len(defects)} brak(ow)", "defects": defects,
            "present": present, "added_joints": [list(p) for p in added],
            "checked": len(st["grid"]),
            "missing_blocks": sum(not c["block"] for c in st["grid"])}


def _dashed(img, p, q, col, th, dash):
    p, q = np.array(p, float), np.array(q, float)
    L = np.hypot(*(q - p))
    if L < 1:
        return
    for a in np.arange(0, L, 2 * dash):
        b = min(a + dash, L)
        cv2.line(img, tuple((p + (q - p) * a / L).astype(int)), tuple((p + (q - p) * b / L).astype(int)),
                 col, th, cv2.LINE_AA)


def draw_defects(img, rep, orig=None):
    """Dorysowuje brakujace elementy (bez napisow). Grubosci jak w v4.draw: barierka 2t, deska 5t.
    orig: zdjecie bez oznaczen - pod brakujaca barierka w bloku model narysowal juz niebieska linie;
    jest ona wymazywana (przywrocenie pikseli oryginalu), zostawiajac jointy na koncach."""
    v = img.copy()
    t = max(1, int(round(max(img.shape[:2]) / 1000)))
    if orig is not None:
        m = np.zeros(v.shape[:2], np.uint8)
        for d in rep["defects"]:
            if d.get("in_block"):
                rail = d["type"] == "BRAK BARIERKI"
                p, q = np.array(d["line"][:2]), np.array(d["line"][2:])
                u = (q - p) / max(np.hypot(*(q - p)), 1e-6)
                e = (9 if rail else 3) * t                   # bez koncow: tam sa jointy / slupki
                a_, b_ = p + u * e, q - u * e
                cv2.line(m, tuple(a_.astype(int)), tuple(b_.astype(int)), 255, (2 if rail else 5) * t + 4)
        v[m > 0] = orig[m > 0]
    for d in rep.get("present", []):                       # wykryte, a nienarysowane: kolory jak w v4.draw
        x1, y1, x2, y2 = map(int, d["line"])
        if d["type"] == "DESKA":
            cv2.line(v, (x1, y1), (x2, y2), (0, 165, 255), 5 * t)
        else:
            cv2.line(v, (x1, y1), (x2, y2), (255, 140, 0), 2 * t)
    for d in rep["defects"]:
        x1, y1, x2, y2 = d["line"]
        if d["type"] == "BRAK BARIERKI":
            _dashed(v, (x1, y1), (x2, y2), COL_RAIL, 3 * t, 12 * t)
        else:
            _dashed(v, (x1, y1), (x2, y2), COL_DECK, 5 * t, 16 * t)
    for x, y in rep.get("added_joints", []):               # joint na koncu dorysowanej barierki (zolty = uzupelniony)
        cv2.circle(v, (int(x), int(y)), 5 * t, (0, 255, 255), 2 * t)
    return v


def run(folder, out_dir):
    out_dir = Path(out_dir)
    (out_dir / "inspekcja").mkdir(parents=True, exist_ok=True)
    db = {}
    for f in v4.list_images(folder):
        img = v4.load_image(f)
        if img is None:
            continue
        img, r, rot = v4.detect_oriented(img)
        rep = inspect(r)
        v4.save_image(out_dir / "inspekcja" / f"insp_{f.name}",
                      draw_defects(v4.draw(img, v4.to_original(r)), rep, orig=img))
        db[f.name] = rep
        nb = sum(d["type"] == "BRAK BARIERKI" for d in rep["defects"])
        nd = sum(d["type"] != "BRAK BARIERKI" for d in rep["defects"])
        print(f"{f.name}: {rep['status']} (pol: {rep['checked']}, brak barierki: {nb}, brak deski: {nd})")
    with open(out_dir / "inspekcja_raport.json", "w", encoding="utf-8") as fh:
        json.dump(db, fh, indent=2, ensure_ascii=False)
    print(f"Raport: {out_dir / 'inspekcja_raport.json'}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=str(v4.PROJECT_ROOT / "valid/images"))
    ap.add_argument("--output", default=str(v4.PROJECT_ROOT / "wyniki"))
    a = ap.parse_args()
    print(f"scaffold_v4 {v4.VERSION} + inspekcja")
    run(a.input, a.output)
