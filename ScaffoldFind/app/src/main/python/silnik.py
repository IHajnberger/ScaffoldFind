"""Punkt wejscia dla aplikacji Android (Chaquopy): detekcja + inspekcja jednego zdjecia."""
import json

import scaffold_v4 as v4
import inspekcja as ins


def analizuj(sciezka_zdjecia, sciezka_wyniku):
    """Wczytuje zdjecie, wykrywa elementy, wykonuje inspekcje i zapisuje obraz wynikowy (JPG).
    Zwraca raport JSON (str) - ten sam format co inspekcja_raport.json."""
    img = v4.load_image(sciezka_zdjecia)
    if img is None:
        return json.dumps({"status": "blad: nie wczytano zdjecia", "defects": []})
    img, r, rot = v4.detect_oriented(img)
    rep = ins.inspect(r)
    v4.save_image(sciezka_wyniku, ins.draw_defects(v4.draw(img, v4.to_original(r)), rep, orig=img))
    rep["rotation"] = rot
    rep["structure"] = r["struct"] is not None
    rep["joints"] = len(r["nodes"])
    rep.pop("cells", None)
    return json.dumps(rep, ensure_ascii=False)
