"""Detektor rur i wezlow rusztowan v4 (klasyczny, bez sieci, bez etykiet).

1. Wydluzone filtry grzbietowe (calkowanie WZDLUZ rury, "meksykanski kapelusz" w poprzek)
   dla orientacji prawie pionowych (slupki) i prawie poziomych (rygle).
2. NMS + histereza + laczenie w odcinki (dylatacja wzdluz osi, dopasowanie prostej).
3. RANSAC punktow zbiegu osobno dla slupkow i ryglow, scalanie kolinearnych odcinkow.
4. Rektyfikacja afiniczna z linii horyzontu; slupki leza na REGULARNEJ kracie
   (okresowosc po osi s): odrzuca okna/tlo, uzupelnia zaslonione slupki.
5. Wezly = przeciecia linii kraty (slupki) z ryglami; observed = slupek wykryty lokalnie,
   inferred = zaslonieta (zolte).

"""
import argparse
import json
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
# Tylko numpy + OpenCV (+ Pillow do EXIF): dziala takze na Androidzie (Chaquopy).
# scipy jest potrzebne wylacznie w trybie "robust" i importowane dopiero tam.

VERSION = "v6.8 (2026-12-01)"
PROJECT_ROOT = Path(r"C:")s
S = 1600                 # dluzszy bok po normalizacji
PW = 0.0045 * S          # szerokosc rury [px] (ok. 7 px); od niej zaleza tolerancje


@dataclass
class Cfg:
    infer: bool = False         # (opcja) uzupelniaj wezly na zaslonietych slupkach (zolte) - bez styku
    contact_ext: float = 1.5    # tolerancja styku [x PW]: joint = realny styk slupka z rygłem
    h_min_bays: float = 0.9     # rygiel musi miec dlugosc >= tyle przesel (odsiewa ramy okien)
    weak_thr: float = 0.05      # nizszy prog dowodu dla slupka NA linii kraty (ulamek 99.5-percentyla)
    weak_gap: float = 40.0      # max luka [px] zasypywana wzdluz slupka (zaslona, pomost)
    guardrails: bool = False    # (eksperymentalne) bloki guardrail na przeslo i poziom
    structure: bool = True      # model struktury: drewno (kolor) + 2 barierki nad kazdym drewnem
    achromatic: str = "auto"    # "auto"/"on"/"off": filtr rur na mapie SZAROSCI (rura ocynkowana nie ma barwy);
                                # kolorowa sciana, jej cienie, niebo i zielen znikaja. auto = gdy tlo mocno kolorowe
    ach_c0: float = 18.0        # chroma, przy ktorej piksel uznany za calkowicie kolorowy (wygaszony)
    ach_auto: float = 15.0      # auto: wlacz, gdy mediana chromy obrazu > tyle
    deck_fallback: bool = False # (eksperymentalne) pomost stalowy: deska = linia z 2 barierkami nad nia
    chain_dev: float = 0.45     # max. zmiana szerokosci sasiednich przesel (przesla bywaja 2 / 2.5 / 3 m)
    std_strong: float = 0.6     # slupek 'wyrazny': silny dowod >= tyle x najlepsza rura na zdjeciu
    chain_pen: float = 2.0      # kara za nierowne przesla przy wyborze slupkow
    bay_min: float = 0.6        # przeslo wezsze niz tyle x typowa szerokosc -> odrzucone (np. wieza z boku)
    bay_max: float = 1.5        # przeslo szersze niz tyle x typowa szerokosc -> odrzucone
    mode: str = "detect"        # "detect": rysuj TYLKO wykryte elementy, struktura usuwa bledy i lata braki
                                # "model": (stare) elementy generowane z modelu struktury
    min_std_levels: float = 1.2 # slupek bez przejscia przez deske musi miec >= tyle wysokosci poziomu
    gap_v: float = 1.0          # max. latana dziura w slupku [x wysokosc poziomu]
    gap_h: float = 1.0          # max. latana dziura w barierce bez dowodu [x szerokosc przesla]
    fill_thr: float = 0.30      # slaby dowod rury: odpowiedz filtra >= tyle x 99.5-percentyl
    fill_cov: float = 0.95      # odcinek slupka/barierki przyjety, gdy slaby dowod pokrywa >= tyle jego dlugosci
    std_thr: float = 0.15       # slupek: prog dowodu rury (x 99.5-percentyl) przy sledzeniu przez poziomy
    std_cov: float = 0.5        # slupek: poziom zaliczony, gdy dowod pokrywa >= tyle jego wysokosci
    lat_min_len: float = 0.2    # do wyznaczenia rozstawu slupkow tylko DLUGIE linie (>= tyle x bok obrazu):
                                # slupki ida przez wiele poziomow, ramy okien maja ~1 poziom
    wide_h: str = "auto"        # zakres katow rygli: "auto" (szeroki gdy waski zawiedzie), "never", "always"
    h_wide_now: bool = False    # (wewnetrzne)
    row_cov: float = 0.0        # (opcja) min. pokrycie dowodem wiersza w sasiednim przesle; 0 = struktura wystarcza
    n_rails: int = 2            # liczba barierek nad drewnem
    rail_prior: tuple = (0.25, 0.50)   # standard: barierki 0,5 m i 1,0 m nad deska przy poziomie 2 m
    rail_win: float = 0.12      # okno +- wokol prior: barierka nie moze byc blisko drewna (ani nad, ani pod)
    enhance_h: bool = True      # preprocessing dla RYGLI: denoise + lokalna normalizacja + wiele skal
    enhance_v: bool = False     # to samo dla SLUPKOW (na Twoich zdjeciach pogarszalo czerwone linie)
    min_conf_v: float = 0.50    # slupek NA KRANCU (poza rdzeniem kraty): min. odsetek dlugosci z MOCNYM dowodem
    core_weak: float = 0.60     # slupek w rdzeniu kraty: min. odsetek dlugosci z dowodem >= weak_thr
    min_conf_h: float = 0.30    # rygiel: j.w. (mniej restrykcyjnie - rygle dzialaja dobrze)
    prep_chroma: bool = False   # dodatkowo kanaly barwy a,b (pomaga gdy rura ma inny kolor niz tlo)
    sigmas_c: tuple = (1.5, 2.4)  # szerokosc poprzeczna filtra: cienkie i grubsze rury
    den_l: float = 7.0          # sila odszumiania jasnosci (fastNlMeans h)
    den_c: float = 12.0         # sila odszumiania barwy
    edge_ext: int = 1           # ile linii kraty doszukac sie POZA skrajnymi slupkami (krance)
    edge_cover: float = 0.3     # min. pokrycie dowodem, by przyjac slupek na kranca
    contact_far: float = 4.5    # joint takze gdy rygiel/slupek konczy sie dalej niz contact_ext, ale
                                # luka ma dowod w obrazie (x PW)
    use_color: bool = True      # rygiel musi miec kolor rury (wzorzec z wykrytych slupkow)
    bright_prefilter: bool = True  # odrzuc ciemne linie (ogrodzenie) przed grupowaniem
    color_tol_c: float = 18.0   # min. tolerancja chromatycznosci (a,b w LAB) wzgledem wzorca rury
    min_l: float = 70.0         # min. jasnosc L (0-255): odsiewa czarne rynny; odcien rury moze byc dowolny
    deck_a: float = 7.0         # pomost = czerwony/brazowy: a-128 >= deck_a, b-128 >= deck_b, chroma >= deck_c
    deck_b: float = -10.0       # niebieskie niebo ma b << 0, wiec odpada
    deck_c: float = 9.0         # min. nasycenie drewna (ciemne deski w pochmurny dzien ~10-13)
    deck_hue: float = 50.0      # max. odcien (st., atan2(b,a)): czerwien/braz ~10-40, piasek/zolty ~70+
    deck_max: float = 0.05      # max. grubosc pasa drewna (x S): dluzszy pas koloru to sciana, nie deska
    hyst_lo: float = 0.22       # progi histerezy (ulamek 99.5-percentyla odpowiedzi filtra)
    hyst_hi: float = 0.45
    min_lattice: float = 0.25   # min. wynik dopasowania kraty slupkow (inaczej: tylko przeciecia)
    v_tol_deg: float = 2.0      # tolerancja punktu zbiegu slupkow
    h_tol_deg: float = 3.0      # tolerancja punktu zbiegu ryglow (perspektywa/dystorsja obiektywu)


def seg_len(s):
    return np.hypot(s[:, 2] - s[:, 0], s[:, 3] - s[:, 1])

def line_h(s):
    """Proste jednorodne (a,b,c) z normalizacja |(a,b)|=1."""
    p1 = np.c_[s[:, 0], s[:, 1], np.ones(len(s))]
    p2 = np.c_[s[:, 2], s[:, 3], np.ones(len(s))]
    l = np.cross(p1, p2)
    return l / (np.linalg.norm(l[:, :2], axis=1, keepdims=True) + 1e-12)

def group_vp(segs, thr_deg, rng, iters=400, max_groups=3, min_inl=6):
    """Zwraca (grupy, lista punktow zbiegu jednorodnych); grupa k <-> vps[k]."""
    n = len(segs)
    g = np.full(n, -1)
    vps = []
    L = seg_len(segs)
    l = line_h(segs)
    mid = (segs[:, :2] + segs[:, 2:]) / 2
    d = (segs[:, 2:] - segs[:, :2]) / L[:, None]
    cos_t = np.cos(np.radians(thr_deg))

    def inl(v, idx):  # kierunek odcinka vs kierunek do p. zbiegu (takze w nieskonczonosci)
        u = v[:2][None, :] - v[2] * mid[idx]
        c = np.abs((u * d[idx]).sum(1)) / (np.linalg.norm(u, axis=1) + 1e-12)
        return c > cos_t

    free = np.arange(n)
    for gi in range(max_groups):
        if len(free) < min_inl:
            break
        p = L[free] / L[free].sum()
        best, best_m, best_sc = None, None, 0.0
        for _ in range(iters):
            i, j = rng.choice(len(free), 2, replace=False, p=p)
            v = np.cross(l[free[i]], l[free[j]])
            nv = np.linalg.norm(v)
            if nv < 1e-9:
                continue
            v /= nv
            m = inl(v, free)
            sc = L[free][m].sum()
            if sc > best_sc:
                best, best_m, best_sc = v, m, sc
        if best is None or best_m.sum() < min_inl:
            break
        idx = free[best_m]
        v = np.linalg.svd(l[idx] * L[idx][:, None])[2][-1]   # doprecyzowanie LS
        v = v / np.linalg.norm(v)
        m = inl(v, free)
        if m.sum() < min_inl:
            v, m = best, best_m
        g[free[m]] = gi
        vps.append(v)
        free = free[~m]
    return g, vps

def merge_segments(segs, g, ang_tol=np.radians(4), lat_tol=1.5 * PW,
                   gap_max=0.06 * S, min_len=0.04 * S):
    n = len(segs)
    if n == 0:
        return segs, g
    L = seg_len(segs)
    mid = (segs[:, :2] + segs[:, 2:]) / 2
    d = (segs[:, 2:] - segs[:, :2]) / L[:, None]
    ang = np.arctan2(d[:, 1], d[:, 0]) % np.pi
    parent = np.arange(n)

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    order = np.argsort(-L)
    for a, i in enumerate(order):
        js = order[a + 1:]
        js = js[g[js] == g[i]]
        if len(js) == 0:
            continue
        da = np.abs(ang[js] - ang[i])
        ok = np.minimum(da, np.pi - da) < ang_tol
        nrm = np.array([-d[i, 1], d[i, 0]])
        e1, e2 = segs[js, :2] - mid[i], segs[js, 2:] - mid[i]
        lat = np.maximum(np.abs(e1 @ nrm), np.abs(e2 @ nrm))
        t1, t2 = e1 @ d[i], e2 @ d[i]
        gap = np.maximum(0, np.maximum(np.minimum(t1, t2) - L[i] / 2,
                                       -L[i] / 2 - np.maximum(t1, t2)))
        ok &= (lat < lat_tol) & (gap < gap_max)
        for j in js[ok]:
            parent[find(j)] = find(i)

    roots = np.array([find(i) for i in range(n)])
    out, og = [], []
    for r in np.unique(roots):
        idx = np.where(roots == r)[0]
        pts = np.vstack([segs[idx, :2], segs[idx, 2:]])
        w = np.tile(L[idx], 2)
        c = (pts * w[:, None]).sum(0) / w.sum()
        cov = ((pts - c) * w[:, None]).T @ (pts - c)
        dirv = np.linalg.eigh(cov)[1][:, -1]
        t = (pts - c) @ dirv
        a, b = c + dirv * t.min(), c + dirv * t.max()
        if np.hypot(*(b - a)) >= min_len:
            out.append([*a, *b])
            og.append(g[idx[0]])
    return np.array(out).reshape(-1, 4), np.array(og, int)

def mean_dir(sg):
    """Srednii kierunek (cos, sin) wazony dlugoscia, przez podwojony kat."""
    d = sg[:, 2:] - sg[:, :2]
    L, th = np.hypot(d[:, 0], d[:, 1]), np.arctan2(d[:, 1], d[:, 0])
    a = 0.5 * np.arctan2((L * np.sin(2 * th)).sum(), (L * np.cos(2 * th)).sum())
    return np.array([np.cos(a), np.sin(a)])

def rectifier(vh, vv, shape):
    """Rektyfikacja afiniczna: linia horyzontu l = vh x vv, H=[[1,0,0],[0,1,0],[a,1]]."""
    h, w = shape
    c = np.array([w / 2, h / 2])
    cen = lambda v: np.array([v[0] - v[2] * c[0], v[1] - v[2] * c[1], v[2]])
    l = np.cross(cen(vh), cen(vv))
    l /= np.linalg.norm(l) + 1e-15
    if np.hypot(l[0], l[1]) < 1e-7:
        a = np.zeros(2)                       # fasada frontalna: obraz juz afiniczny
    elif abs(l[2]) < 1e-9:
        return None
    else:
        a = l[:2] / l[2]
    corners = np.array([[0, 0], [w, 0], [0, h], [w, h]], float) - c
    if np.any(1 + corners @ a < 0.05):        # horyzont przecina obraz
        return None
    fwd = lambda P: (P - c) / (1 + (P - c) @ a)[:, None]
    inv = lambda Q: Q / (1 - Q @ a)[:, None] + c
    return fwd, inv

def best_period(x, w, lo, hi, tol, n=400):
    """Okres kraty: max (udzial wagi pasujacej do kraty) * (zajetosc slotow)^2.
    Zajetosc karze male okresy (puste sloty) i wygrywa dominujaca plaszczyzna."""
    W, starts = w.sum(), x[np.argsort(-w)[:6]]

    def score(a, s0):
        idx = np.round((x - s0) / a)
        inl = np.abs(x - s0 - idx * a) < tol
        if not inl.any():
            return -1.0, inl, idx
        u = np.unique(idx[inl])
        occ = len(u) / (u.max() - u.min() + 1)
        return (w[inl].sum() / W) * occ ** 2 + 1e-6 * a / hi, inl, idx

    best = (-1.0, lo, starts[0])
    for a in np.geomspace(lo, hi, n):
        for s0 in starts:
            sc = score(a, s0)[0]
            if sc > best[0]:
                best = (sc, a, s0)
    sc, a, s0 = best
    for a2 in np.linspace(a * 0.97, a * 1.03, 41):          # doprecyzowanie okresu
        sc2 = score(a2, s0)[0]
        if sc2 > sc:
            sc, a = sc2, a2
    _, inl, idx = score(a, s0)
    if inl.sum() >= 3:                                       # LS: x = s0 + idx * a
        A = np.c_[np.ones(inl.sum()), idx[inl]]
        sw = np.sqrt(w[inl])
        s0, a = np.linalg.lstsq(A * sw[:, None], x[inl] * sw, rcond=None)[0]
    return float(a), float(s0), float(sc)

def degrade(img, k=7, sigma=15, q=30, seed=0):
    rng = np.random.default_rng(seed)
    img = cv2.GaussianBlur(img, (k, k), 0)
    img = np.clip(img + rng.normal(0, sigma, img.shape), 0, 255).astype(np.uint8)
    return cv2.imdecode(cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, q])[1], 1)

def f1_match(a, b, r):
    from scipy.optimize import linear_sum_assignment     # tylko test stabilnosci (nie na telefonie)
    from scipy.spatial.distance import cdist
    if len(a) == 0 and len(b) == 0:
        return 1.0
    if len(a) == 0 or len(b) == 0:
        return 0.0
    D = cdist(a, b)
    ri, ci = linear_sum_assignment(D)
    return 2 * (D[ri, ci] <= r).sum() / (len(a) + len(b))


def apply_hysteresis_threshold(image, low, high):
    """Progowanie z histereza (jak skimage.filters.apply_hysteresis_threshold): piksele > low, polaczone
    (4-sasiedztwo) z co najmniej jednym pikselem > high."""
    lo = (image > low).astype(np.uint8)
    n, lab = cv2.connectedComponents(lo, connectivity=4)
    keep = np.zeros(n, bool)
    keep[np.unique(lab[image > high])] = True
    keep[0] = False
    return keep[lab]


def nms(R, ang):
    h, w = R.shape
    dx, dy = np.cos(ang), np.sin(ang)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    def samp(sg):
        return cv2.remap(R, xx + sg * dx, yy + sg * dy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return (R >= samp(1)) & (R >= samp(-1))


def link_segments(mask, axis, min_len, gap, inl_tol=3.0, min_density=0.35):
    """Laczy piksele osi w odcinki: dylatacja wzdluz osi (zasypuje luki <= gap),
    skladowe spojne, dopasowanie prostej (Huber), zakres po rzucie na prosta."""
    k = (3, gap) if axis == 'v' else (gap, 3)
    dil = cv2.dilate(mask.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_RECT, k))
    n, lab = cv2.connectedComponents(dil, connectivity=8)
    ys, xs = np.nonzero(mask)
    labs = lab[ys, xs]
    out = []
    order = np.argsort(labs)
    ys, xs, labs = ys[order], xs[order], labs[order]
    bounds = np.searchsorted(labs, np.arange(n + 1))
    for c in range(1, n):
        a, b = bounds[c], bounds[c + 1]
        if b - a < min_len * 0.3:
            continue
        P = np.c_[xs[a:b], ys[a:b]].astype(np.float32)
        vx, vy, x0, y0 = cv2.fitLine(P, cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
        d = np.array([vx, vy]); p0 = np.array([x0, y0])
        r = (P - p0)
        perp = np.abs(r[:, 0] * -vy + r[:, 1] * vx)
        inl = perp < inl_tol
        if inl.sum() < 8:
            continue
        t = r[inl] @ d
        length = t.max() - t.min()
        if length < min_len or inl.sum() / length < min_density:
            continue
        out.append([*(p0 + d * t.min()), *(p0 + d * t.max()), inl.sum() / length])
    return np.array(out).reshape(-1, 5)


def local_norm(ch, sig_bg=10.0, sig_sd=25.0, floor=0.35):
    """Lokalna normalizacja kontrastu: (x - tlo) / lokalne odchylenie. Podbija rury w cieniu i na
    jasnej scianie; podloga floor ogranicza wzmacnianie szumu w plaskich obszarach (niebo)."""
    f = ch.astype(np.float32)
    d = f - cv2.GaussianBlur(f, (0, 0), sig_bg)
    sd = np.sqrt(cv2.GaussianBlur(d * d, (0, 0), sig_sd))
    return d / np.maximum(sd, floor * np.median(sd))


VANG = np.arange(76, 105, 2)
HANG = np.arange(-10, 11, 2)                                                        # rygle: ujecie frontalne
HANG_W = np.r_[np.arange(-36, -10, 3), np.arange(-10, 11, 2), np.arange(13, 37, 3)]  # rygle pod katem do +-36 st.


def ridge_maps(im, L, cfg):
    """Odpowiedzi wydluzonych filtrow: slupki (V) i rygle (H); preprocessing osobno dla kazdego."""
    lab = cv2.cvtColor(im, cv2.COLOR_BGR2LAB) if (cfg.enhance_h or cfg.enhance_v) else None
    chans = None

    def enhanced(ang):
        nonlocal chans
        if chans is None:
            chans = [local_norm(L)]                        # L: jasnosc albo mapa szarosci (achromatic)
            if cfg.prep_chroma:
                chans += [local_norm(cv2.fastNlMeansDenoising(lab[:, :, k], None, h=cfg.den_c)) for k in (1, 2)]
        best = arg = None
        for ch in chans:
            for sc in cfg.sigmas_c:
                R, A = oriented_ridge(ch, ang, sc=sc)
                R = R / (np.percentile(R, 99.5) + 1e-9)
                if best is None:
                    best, arg = R, A
                else:
                    u = R > best
                    best[u], arg[u] = R[u], A[u]
        return best, arg

    Rv, av = enhanced(VANG) if cfg.enhance_v else oriented_ridge(L, VANG)
    hang = HANG_W if cfg.h_wide_now else HANG
    Rh, ah = enhanced(hang) if cfg.enhance_h else oriented_ridge(L, hang)
    return Rv, av, Rh, ah


def line_kernel(theta, sc, sa):
    K = int(3 * sa) * 2 + 1
    c = K // 2
    yy, xx = np.mgrid[-c:c + 1, -c:c + 1].astype(np.float32)
    u = xx * np.cos(theta) + yy * np.sin(theta)       # wzdluz
    v = -xx * np.sin(theta) + yy * np.cos(theta)      # w poprzek
    g = np.exp(-u ** 2 / (2 * sa ** 2)) * (1 - v ** 2 / sc ** 2) * np.exp(-v ** 2 / (2 * sc ** 2))
    g -= g.mean()
    g /= np.abs(g).sum() / 2
    return g


def oriented_ridge(L, thetas_deg, sc=2.0, sa=16.0):
    """Max po orientacjach z wydluzonego filtra 'meksykanski kapelusz' (wzdluz rury calkowanie)."""
    f = L.astype(np.float32)
    best = np.zeros(f.shape, np.float32)
    arg = np.zeros(f.shape, np.float32)
    for t in thetas_deg:
        r = np.abs(cv2.filter2D(f, cv2.CV_32F, line_kernel(np.radians(t), sc, sa)))
        u = r > best
        best[u], arg[u] = r[u], t
    return best, arg

def load_image(path):
    """Wczytanie z orientacja EXIF (telefony zapisuja zdjecie bokiem + znacznik) i obsluga polskich
    znakow w sciezce (cv2.imread na Windows ich nie obsluguje)."""
    try:
        from PIL import Image, ImageOps
        with Image.open(str(path)) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            return cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)
    except Exception:
        data = np.fromfile(str(path), np.uint8)
        return cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None


def save_image(path, img):
    ok, buf = cv2.imencode(Path(path).suffix or ".jpg", img)
    if ok:
        buf.tofile(str(path))


ROTATIONS = {0: None, 90: cv2.ROTATE_90_CLOCKWISE, 270: cv2.ROTATE_90_COUNTERCLOCKWISE, 180: cv2.ROTATE_180}


def plank_orientation(img, cfg):
    """Deski sa zawsze dlugimi POZIOMYMI pasami. Zwraca (pasy_poziome, pasy_pionowe) cienkich pasow
    w kolorze drewna (duze plamy, np. sciana, odrzucone)."""
    s = 800 / max(img.shape[:2])
    im = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(im, cv2.COLOR_BGR2LAB).astype(np.float32)
    A, B = lab[:, :, 1] - 128, lab[:, :, 2] - 128
    m = ((A >= cfg.deck_a) & (B >= cfg.deck_b) & (np.hypot(A, B) >= cfg.deck_c) &
         (np.degrees(np.arctan2(B, A)) <= cfg.deck_hue)).astype(np.uint8)
    big = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((15, 15), np.uint8))
    thin = cv2.subtract(m, cv2.dilate(big, np.ones((5, 5), np.uint8)))
    h = int(cv2.morphologyEx(thin, cv2.MORPH_OPEN, np.ones((1, 31), np.uint8)).sum())
    v = int(cv2.morphologyEx(thin, cv2.MORPH_OPEN, np.ones((31, 1), np.uint8)).sum())
    return h, v


def detect_oriented(img, cfg=None):
    """Zdjecie lezace bokiem (bez znacznika EXIF): deski biegna wtedy pionowo. Obraca o 90/270 st.
    (wybierajac orientacje z wieksza liczba realnych stykow). Zwraca (obraz_wyprostowany, wynik, kat)."""
    cfg = cfg or Cfg()
    h, v = plank_orientation(img, cfg)
    if v > 2 * h and v > 500:                              # pasy drewna pionowe -> zdjecie lezy bokiem
        best = None
        for ang in (90, 270):
            im2 = cv2.rotate(img, ROTATIONS[ang])
            r2 = detect(im2, cfg)
            key = (r2["struct"] is not None, sum(o for *_, o in r2["nodes"]))
            if best is None or key > best[0]:
                best = (key, im2, r2, ang)
        return best[1], best[2], best[3]
    return img, detect(img, cfg), 0


def list_images(folder):
    return sorted(f for f in Path(folder).iterdir()
                  if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".bmp"))


def segs_from(R, arg, axis, cfg):
    N = nms(R, np.radians(arg + 90))
    sc = np.percentile(R, 99.5)
    m = apply_hysteresis_threshold(np.where(N, R, 0), cfg.hyst_lo * sc, cfg.hyst_hi * sc) & N
    return link_segments(m, axis, int((0.06 if axis == "v" else 0.04) * S), 21,
                         inl_tol=2.5, min_density=0.3)[:, :4]


def merge_axis(X):
    if len(X) == 0:
        return X
    return merge_segments(X, np.zeros(len(X), int), lat_tol=1.5 * PW, gap_max=0.06 * S,
                          min_len=0.05 * S)[0]


D_MIN = 3.0 * PW   # jointy nie moga sie dotykac: blizszy sasiad => skip


def suppress(cands, d_min=D_MIN):
    """cands: (x, y, observed, waga). Priorytet: observed, potem dluzszy rygiel.
    Joint, ktory ma juz kolege w odleglosci < d_min, jest pomijany."""
    kept = []
    for x, y, o, w in sorted(cands, key=lambda c: (-c[2], -c[3])):
        if all(np.hypot(x - k[0], y - k[1]) >= d_min for k in kept):
            kept.append((x, y, o, w))
    return [(float(x), float(y), bool(o)) for x, y, o, _ in kept]


def joints_dictate_lines(V, nodes, tol=2 * PW, ext=D_MIN):
    """Slupek (czerwona linia) istnieje tylko, jesli styka sie z jointem."""
    if len(V) == 0 or not nodes:
        return V[:0]
    P = np.array([(x, y) for x, y, _ in nodes])
    keep = []
    for x1, y1, x2, y2 in V:
        L = np.hypot(x2 - x1, y2 - y1)
        d = np.array([x2 - x1, y2 - y1]) / L
        r = P - (x1, y1)
        along, perp = r @ d, np.abs(r[:, 0] * d[1] - r[:, 1] * d[0])
        keep.append(bool(np.any((perp < tol) & (along > -ext) & (along < L + ext))))
    return V[np.array(keep)]


def lattice_standards(Rv, M, inv, s0, a, imin, imax, t_lo, t_hi, shape, cfg):
    """(imin..imax = linie rdzenia; dodatkowo cfg.edge_ext linii z kazdej strony - krance.)"""
    """Slupki na liniach kraty doszukiwane NIZSZYM progiem (dowod slaby, ale miejsce wskazane
    przez krate): zasypuje luki <= weak_gap, zwraca odcinki obrazowe."""
    sc = np.percentile(Rv, 99.5)
    Rd = cv2.dilate(Rv, np.ones((1, 5), np.uint8))          # tolerancja +-2 px w poprzek
    ts = np.arange(t_lo, t_hi, 2.0)
    out = []
    for i in range(imin - cfg.edge_ext, imax + cfg.edge_ext + 1):
        P = inv(np.c_[np.full_like(ts, s0 + i * a), ts] @ M.T)
        ix, iy = P[:, 0].round().astype(int), P[:, 1].round().astype(int)
        ok = (ix >= 0) & (ix < shape[1]) & (iy >= 0) & (iy < shape[0])
        sup = np.zeros(len(ts), bool)
        sup[ok] = Rd[iy[ok], ix[ok]] >= cfg.weak_thr * sc
        if (i < imin or i > imax) and sup.mean() < cfg.edge_cover:
            continue                                        # linia poza rdzeniem: wymaga wyraznego dowodu
        idx = np.where(sup)[0]
        if len(idx) == 0:
            continue
        cuts = np.where(np.diff(idx) * 2.0 > cfg.weak_gap)[0]    # luki dluzsze niz weak_gap
        for run in np.split(idx, cuts + 1):
            if len(run) >= 15 and sup[run[0]:run[-1] + 1].mean() >= 0.5:
                out.append([*P[run[0]], *P[run[-1]]])
    return np.array(out).reshape(-1, 4)


def seg_color(seg, lab):
    """Mediana koloru LAB (L, a, b) wzdluz osi odcinka (odporna na czesciowe przeslonienia)."""
    n = max(3, int(np.hypot(seg[2] - seg[0], seg[3] - seg[1]) / 3))
    xs = np.clip(np.linspace(seg[0], seg[2], n).round().astype(int), 0, lab.shape[1] - 1)
    ys = np.clip(np.linspace(seg[1], seg[3], n).round().astype(int), 0, lab.shape[0] - 1)
    return np.median(lab[ys, xs], axis=0)


def guardrail_blocks(h4, rail_ok, red, s0, a, imin, imax, M, inv, nodes_st, d_min):
    """Guardrail = blok na przeslo i poziom: miedzy dwoma slupkami, od dolnego do gornego rygla
    NAD pomostem (rygle musza miec jointy na obu slupkach). Poziomy rozdzielaja czerwone pomosty
    (maska koloru probkowana wzdluz dwoch linii wewnatrz przesla)."""
    tolS, tolT = 2 * PW, d_min
    if not rail_ok.any():
        return []

    def t_at(k, s_):
        sa, ta, sb, tb = h4[k]
        return ta + (s_ - sa) * (tb - ta) / (sb - sa) if abs(sb - sa) > 1e-6 else ta

    def spans(k, lo, hi, tol):
        return min(h4[k, 0], h4[k, 2]) <= lo + tol and max(h4[k, 0], h4[k, 2]) >= hi - tol

    def has_joint(s_, t_):
        return len(nodes_st) > 0 and np.any((np.abs(nodes_st[:, 0] - s_) < tolS) &
                                            (np.abs(nodes_st[:, 1] - t_) < tolT))

    t_all = h4[rail_ok][:, [1, 3]]
    ts = np.arange(t_all.min() - 0.04 * S, t_all.max() + 0.04 * S, 2.0)
    hh, ww = red.shape

    def deck_ts(i):                                          # pomosty w przesle i: srodki pasow koloru
        fr = np.zeros(len(ts))
        for f in (0.35, 0.65):
            P = inv(np.c_[np.full_like(ts, s0 + (i + f) * a), ts] @ M.T)
            ix, iy = P[:, 0].round().astype(int), P[:, 1].round().astype(int)
            ok = (ix >= 0) & (ix < ww) & (iy >= 0) & (iy < hh)
            v = np.zeros(len(ts))
            v[ok] = red[iy[ok], ix[ok]]
            fr += v / 2
        idx = np.where(fr >= 0.5)[0]
        if len(idx) == 0:
            return []
        runs = np.split(idx, np.where(np.diff(idx) * 2.0 > 0.02 * S)[0] + 1)
        return [float(ts[r].mean()) for r in runs if len(r) >= 4]

    decks = {i: deck_ts(i) for i in range(imin, imax)}
    gaps = [d[j + 1] - d[j] for d in decks.values() for j in range(len(d) - 1)]
    if not gaps:
        return []
    sp = float(np.median(gaps))                              # typowy odstep poziomow

    out = []
    for i in range(imin, imax):
        sL, sR = s0 + i * a, s0 + (i + 1) * a
        sC = (sL + sR) / 2
        rails = [k for k in np.where(rail_ok)[0] if spans(k, sL, sR, 2 * PW)
                 and has_joint(sL, t_at(k, sL)) and has_joint(sR, t_at(k, sR))]
        d = decks[i]
        for lv, dk in enumerate(d):
            lo = max(d[lv - 1] + 0.5 * PW if lv else -1e9, dk - 1.05 * sp)
            sel = [k for k in rails if lo < t_at(k, sC) < dk - 0.5 * PW]
            if len(sel) < 2:
                continue
            sel.sort(key=lambda k: t_at(k, sC))
            top, bot = sel[0], sel[-1]
            corners = [(sL, t_at(top, sL)), (sR, t_at(top, sR)), (sR, t_at(bot, sR)), (sL, t_at(bot, sL))]
            poly = inv(np.array([(M @ np.array(c)) for c in corners]))
            out.append({"bay": int(i), "level": int(lv), "rails": len(sel), "poly": poly})
    return out


def line_confidence(segs, R, thr, axis):
    """Pewnosc linii = odsetek jej dlugosci, na ktorym odpowiedz filtra >= thr (mocny dowod)."""
    if len(segs) == 0:
        return np.zeros(0)
    Rd = cv2.dilate(R, np.ones((1, 5) if axis == "v" else (5, 1), np.uint8))
    out = []
    for sg in segs:
        n = max(3, int(np.hypot(sg[2] - sg[0], sg[3] - sg[1]) / 3))
        xs = np.clip(np.linspace(sg[0], sg[2], n).round().astype(int), 0, R.shape[1] - 1)
        ys = np.clip(np.linspace(sg[1], sg[3], n).round().astype(int), 0, R.shape[0] - 1)
        out.append(float((Rd[ys, xs] >= thr).mean()))
    return np.array(out)


def deck_rows(red, M, inv, s0, a, bay_ids, t_lo, t_hi, deck_max=0.05 * S):
    """Drewno (czerwone/brazowe) w kazdym przesle: srodki pasow maski wzdluz dwoch linii wewnatrz przesla."""
    ts = np.arange(t_lo, t_hi, 2.0)
    hh, ww = red.shape
    per_bay = {}
    for i in bay_ids:
        fr = np.zeros(len(ts))
        for f in (0.35, 0.65):
            P = inv(np.c_[np.full_like(ts, s0 + (i + f) * a), ts] @ M.T)
            ix, iy = P[:, 0].round().astype(int), P[:, 1].round().astype(int)
            ok = (ix >= 0) & (ix < ww) & (iy >= 0) & (iy < hh)
            v = np.zeros(len(ts))
            v[ok] = red[iy[ok], ix[ok]]
            fr += v / 2
        idx = np.where(fr >= 0.5)[0]
        runs = np.split(idx, np.where(np.diff(idx) * 2.0 > 0.02 * S)[0] + 1) if len(idx) else []
        per_bay[i] = [float(ts[r].mean()) for r in runs if 4 <= len(r) and (ts[r[-1]] - ts[r[0]]) <= deck_max]
    return per_bay


def decks_from_rails(h4, rail_ok, cfg):
    """Deska bez koloru: pozioma linia, nad ktora na wysokosci 0.25 i 0.5 poziomu leza dwie barierki
    (a nie ma linii na 0.75 - to odroznia deske od barierki). Wysokosc poziomu dobierana do wzoru."""
    ht = np.sort((h4[rail_ok][:, 1] + h4[rail_ok][:, 3]) / 2)
    if len(ht) < 3:
        return []
    cl = []
    for t in ht:
        if cl and t - cl[-1][-1] < 1.5 * PW:
            cl[-1].append(t)
        else:
            cl.append([t])
    cand = np.array([np.mean(c) for c in cl])
    tolp = 1.5 * PW
    has = lambda t: bool(np.any(np.abs(cand - t) < tolp))

    def is_deck(c, H_):
        return all(has(c - f * H_) for f in cfg.rail_prior[: cfg.n_rails]) and not has(c - 0.75 * H_)

    def chain(H_):                                         # deski musza tworzyc rytm: sasiednia deska co H_
        dk = [c for c in cand if is_deck(c, H_)]
        return [c for c in dk if any(abs(abs(c - d) - H_) < tolp for d in dk)]

    Hs = np.geomspace(0.06 * S, 0.3 * S, 300)
    sc = np.array([len(chain(H_)) for H_ in Hs])
    if sc.max() < 2:
        return []
    H_ = float(Hs[np.where(sc == sc.max())[0][-1]])          # remis: wiekszy poziom (mniejszy to alias)
    return [(float(c), []) for c in chain(H_)]


def structure_joints(v_idx, v_st, s0, a, M, inv, red, h4, rail_ok, Rh, contact_pts, cfg, shape, col_cov=None, row_ev=None):
    """Model struktury rusztowania: drewno wykryte po kolorze rozdziela poziomy; nad kazdym drewnem sa
    zawsze cfg.n_rails barierki na STALYCH ulamkach wysokosci poziomu (afiniczna rektyfikacja zachowuje
    stosunki dlugosci). Joint = linia kraty x wiersz barierki. Zwraca None, gdy model sie nie dopasuje."""
    lines = sorted(set(v_idx.tolist()))
    bays = [i for i in lines if i + 1 in lines]
    if len(lines) < 2 or not bays or not rail_ok.any():
        return None
    t_all = h4[rail_ok][:, [1, 3]]
    per_bay = deck_rows(red, M, inv, s0, a, bays, t_all.min() - 0.05 * S, t_all.max() + 0.05 * S, cfg.deck_max * S)

    # globalne drewno: klastry po t, wsparcie >= 2 przesla (lub 30% przesel)
    allt = sorted((t, i) for i in bays for t in per_bay[i])
    groups = []
    for t, i in allt:
        if groups and t - groups[-1][-1][0] < 0.03 * S:
            groups[-1].append((t, i))
        else:
            groups.append([(t, i)])
    need = max(1, min(2, len(bays)))
    decks = [(float(np.mean([t for t, _ in g])), sorted({i for _, i in g})) for g in groups
             if len({i for _, i in g}) >= need]
    if True:                                              # czerwone NIE-deski (balkony) albo pomost stalowy:
        rt_ = (h4[rail_ok][:, 1] + h4[rail_ok][:, 3]) / 2
        Dc = np.array(sorted(d for d, _ in decks))
        n_sup = 0
        if len(Dc) >= 2:
            Hc = float(np.median(np.diff(Dc)))
            n_sup = sum(all(np.any(np.abs(rt_ - (d - f * Hc)) < 2 * PW) for f in cfg.rail_prior[: cfg.n_rails])
                        for d in Dc)
        if n_sup < 2:                                      # kolorowe "deski" bez barierek nad nimi to nie deski
            decks = decks_from_rails(h4, rail_ok, cfg) if cfg.deck_fallback else []
    if len(decks) < 2:
        return None
    D = np.array([d for d, _ in decks])
    Hl = float(np.median(np.diff(D)))

    def regular(g_):                                      # odstep ~ n * wysokosc poziomu (n>=1)
        r_ = g_ / Hl
        return 0.8 <= r_ <= 1.25 or (round(r_) >= 2 and abs(r_ - round(r_)) < 0.2)

    while len(D) > 2 and not regular(D[-1] - D[-2]):      # krawedziowe "drewno" o zlym odstepie (np. worki)
        D = D[:-1]
    while len(D) > 2 and not regular(D[1] - D[0]):
        D = D[1:]
    gaps = np.diff(D)
    # Brak wykrytej deski = koniec rusztowania w tym miejscu: drewna NIE uzupelniamy.
    d_ = np.diff(D)
    reg = (d_ / Hl >= 0.8) & (d_ / Hl <= 1.25)
    Hl = float(np.median(d_[reg])) if reg.any() else Hl     # typowa wysokosc poziomu
    G = np.full(len(D), Hl)

    # --- za malo desek po kolorze (siatka, cien, ujecie pod katem): o desce decyduje wzor z barierkami.
    # Wysokosc poziomu Hl dopasowana do wzoru deska -> barierki (0.25/0.5 Hl) -> deska (co Hl).
    rail_t = np.sort((h4[rail_ok][:, 1] + h4[rail_ok][:, 3]) / 2)
    tol_r = 1.5 * PW
    ambig = len(D) < 3

    def pattern_f1(H_, dks):
        pred = [d_ + k_ * H_ - f_ * H_ for d_ in dks for k_ in range(-12, 13) for f_ in cfg.rail_prior[: cfg.n_rails]]
        pred = np.array([p for p in pred if rail_t.min() - tol_r <= p <= rail_t.max() + tol_r])
        if len(pred) == 0:
            return 0.0
        m_pred = np.mean(np.min(np.abs(pred[:, None] - rail_t[None, :]), axis=1) < tol_r)
        m_rail = np.mean(np.min(np.abs(rail_t[:, None] - pred[None, :]), axis=1) < tol_r)
        return 2 * m_pred * m_rail / (m_pred + m_rail + 1e-9)

    if ambig and len(rail_t) >= 2:
        cands_H = np.geomspace(0.06 * S, 0.5 * S, 240)
        sc_ = np.array([pattern_f1(H_, D) for H_ in cands_H])
        if sc_.max() >= 0.3:
            H_ = float(cands_H[int(np.argmax(sc_))])
            if pattern_f1(H_ / 2, D) >= 0.85 * sc_.max():  # alias: wzor co 2H pasuje prawie tak samo
                H_ /= 2
            Hl = H_
            G = np.full(len(D), Hl)

        def pair_ok(d_):
            return all(np.any(np.abs(rail_t - (d_ - f_ * Hl)) < tol_r) for f_ in cfg.rail_prior[: cfg.n_rails])
        keepD = np.array([pair_ok(d_) or any(np.any(np.abs(rail_t - (d_ - f_ * Hl)) < tol_r)
                                                 for f_ in cfg.rail_prior[: cfg.n_rails]) for d_ in D])
        if keepD.any():
            D = D[keepD]                                   # "deska" bez barierek (np. ogrodzenie) odpada

    # deska tam, gdzie kolor jej nie wydal (np. sciana w kolorze drewna), ale OBIE barierki nad nia sa
    # dokladnie na swoich wysokosciach, a poziom pasuje do rytmu desek (co Hl)
    # Krok po kroku od NAJBLIZSZEJ deski (nie od pierwszej): blad Hl nie kumuluje sie przez wiele poziomow,
    # a kazda przyjeta deska jest dosuwana do faktycznie wykrytych barierek.
    if len(rail_t):
        def snap_pair(c_):
            offs = []
            for f_ in cfg.rail_prior[: cfg.n_rails]:
                e_ = rail_t - (c_ - f_ * Hl)
                j_ = int(np.argmin(np.abs(e_)))
                if abs(e_[j_]) >= tol_r:
                    return None
                offs.append(e_[j_])
            return c_ + float(np.mean(offs))

        extra, Dl = [], list(D)
        for start in list(D):
            for direction in (1, -1):
                cur = start
                for _ in range(12):
                    c_ = cur + direction * Hl
                    if not (rail_t.min() - 0.1 * Hl <= c_ <= rail_t.max() + 0.6 * Hl):
                        break
                    if np.min(np.abs(np.array(Dl) - c_)) <= 0.3 * Hl:
                        break                                  # dotarlo do istniejacej deski
                    c2 = snap_pair(c_)
                    if c2 is None:
                        break
                    extra.append(c2)
                    Dl.append(c2)
                    cur = c2
        if extra:
            D = np.sort(np.array(Dl))
            G = np.full(len(D), Hl)

    # stale ulamki wysokosci poziomu, na ktorych leza barierki: histogram po wykrytych ryglach
    t_mid = (h4[:, 1] + h4[:, 3]) / 2
    Lr = np.hypot(h4[:, 2] - h4[:, 0], h4[:, 3] - h4[:, 1])
    u, w = [], []
    for k, dk in enumerate(D):
        for r in np.where(rail_ok)[0]:
            uu = (dk - t_mid[r]) / G[k]
            if 0.08 < uu < 0.85:
                u.append(uu)
                w.append(Lr[r])
    u, w = np.array(u), np.array(w)
    # barierki tylko w oknach wokol standardowych wysokosci: blisko drewna (u ~ 0 lub ~ 1) nie moze byc barierki.
    # W kazdym oknie szukamy piku wsrod wykrytych rygli; brak piku => standardowa wysokosc (prior).
    fr = []
    for p0 in cfg.rail_prior[: cfg.n_rails]:
        sel = np.abs(u - p0) <= cfg.rail_win
        if sel.sum() >= 2:
            bins = np.arange(p0 - cfg.rail_win, p0 + cfg.rail_win + 0.02, 0.02)
            hist = np.convolve(np.histogram(u[sel], bins=bins, weights=w[sel])[0], np.ones(3) / 3, mode="same")
            fr.append(float(0.5 * (bins[hist.argmax()] + bins[hist.argmax() + 1])))
        else:
            fr.append(float(p0))
    if len(fr) < cfg.n_rails or (len(fr) > 1 and fr[1] - fr[0] < 0.12):
        fr = list(cfg.rail_prior[: cfg.n_rails])
    fr.sort()

    sc995 = np.percentile(Rh, 99.5)
    Rd = cv2.dilate(Rh, np.ones((5, 1), np.uint8))
    hh, ww = Rh.shape

    def row_cov(sa_, sb_, t_):
        ss = np.linspace(sa_, sb_, max(5, int(abs(sb_ - sa_) / 3)))
        P = inv(np.c_[ss, np.full_like(ss, t_)] @ M.T)
        ix, iy = P[:, 0].round().astype(int), P[:, 1].round().astype(int)
        ok = (ix >= 0) & (ix < ww) & (iy >= 0) & (iy < hh)
        v = np.zeros(len(ss), bool)
        v[ok] = Rd[iy[ok], ix[ok]] >= cfg.weak_thr * sc995
        return float(v.mean())

    # profil dowodu: srednie pokrycie rygla na kazdej wysokosci f nad drewnem (diagnostyka/kontrola priora)
    prof = []
    for f_ in np.arange(0.05, 0.96, 0.05):
        cv_ = [row_cov(s0 + i * a, s0 + (i + 1) * a, d_ - f_ * Hl) for d_ in D for i in bays]
        prof.append((round(float(f_), 2), round(float(np.mean(cv_)), 2)))
    nodes, rows = [], {}
    cp = np.array(contact_pts).reshape(-1, 2)
    rl = np.where(rail_ok)[0]
    r_t = (h4[rl, 1] + h4[rl, 3]) / 2
    r_lo, r_hi = np.minimum(h4[rl, 0], h4[rl, 2]), np.maximum(h4[rl, 0], h4[rl, 2])

    def pair_in_bay(i, dk):                                # obie barierki tej deski przechodza przez przeslo i
        sC = s0 + (i + 0.5) * a
        return all(np.any((np.abs(r_t - (dk - f_ * Hl)) < tol_r) & (r_lo <= sC) & (sC <= r_hi))
                   for f_ in cfg.rail_prior[: cfg.n_rails])

    pres = []
    for dk in D:
        p_col = {i for i in bays if any(abs(t - dk) < 0.04 * S for t in per_bay[i])}
        p_pair = {i for i in bays if pair_in_bay(i, dk)}
        if not p_col and len(p_pair) < 2:                  # deska bez koloru: barierki w >= 2 przeslach
            p_pair = set()                                 # (pojedynczy "blok" to zwykle krawedz obiektu)
        p_ = p_col | p_pair
        if p_:                                             # deska nie konczy sie w polowie: luki wypelnione
            p_ |= set(range(min(p_), max(p_) + 1))          # takze przesla kraty bez wykrytych linii
        pres.append(p_)
    hh_, ww_ = red.shape

    def deck_ev(sl, sr, dk):                               # czesc przesla sl..sr z kolorem deski przy t = dk
        ss_ = np.arange(sl + 0.05 * (sr - sl), sr - 0.05 * (sr - sl), 2.0)
        if len(ss_) < 3:
            return 0.0
        hit = np.zeros(len(ss_), bool)
        for dt in np.arange(-0.02 * S, 0.02 * S + 1, 2.0):
            P = inv(np.c_[ss_, np.full_like(ss_, dk + dt)] @ M.T)
            ix, iy = P[:, 0].round().astype(int), P[:, 1].round().astype(int)
            ok = (ix >= 0) & (ix < ww_) & (iy >= 0) & (iy < hh_)
            hit[ok] |= red[iy[ok], ix[ok]]
        return float(hit.mean())

    if cfg.mode == "detect":
        return correct_detections(v_idx, v_st, s0, a, M, inv, h4, rail_ok, cp, D, Hl, fr, pres, lines,
                                  row_cov, prof, cfg, col_cov, row_ev, deck_ev)
    for k, dk in enumerate(D):
        line_ok = {i for i in lines if i in pres[k] or i - 1 in pres[k]}   # drewno w przesle obok => 4 jointy
        for f in fr:
            t_row = dk - f * G[k]
            for i in lines:
                if i not in line_ok:
                    continue
                sel = v_idx == i
                if not np.any((v_st[sel][:, 1] - 0.6 * G[k] <= t_row) & (t_row <= v_st[sel][:, 3] + 0.6 * G[k])):
                    continue                                   # slupek nie siega tej wysokosci
                p = inv((M @ np.array([s0 + i * a, t_row]))[None, :])[0]
                if len(cp) and np.min(np.hypot(*(cp - p).T)) < D_MIN:      # realny styk obok
                    q = cp[np.argmin(np.hypot(*(cp - p).T))]
                    nodes.append((float(q[0]), float(q[1]), True))
                    rows.setdefault((k, f), []).append(i)
                    continue
                cl = row_cov(s0 + (i - 1) * a, s0 + i * a, t_row) if i - 1 in lines else 0.0
                cr = row_cov(s0 + i * a, s0 + (i + 1) * a, t_row) if i + 1 in lines else 0.0
                if cfg.row_cov <= 0 or max(cl, cr) >= cfg.row_cov:   # struktura: deska + slupki => joint
                    nodes.append((float(p[0]), float(p[1]), False))
                    rows.setdefault((k, f), []).append(i)
    if not nodes:
        return None
    std_seg = []
    for i in lines:
        ks = [k for k in range(len(D)) if (i in pres[k] or i - 1 in pres[k]) and any(i in rows.get((k, f), []) for f in fr)]
        if ks:
            t_top = min(D[k] - max(fr) * G[k] for k in ks)
            t_bot = max(D[k] for k in ks)
            p0 = inv((M @ np.array([s0 + i * a, t_top]))[None, :])[0]
            p1 = inv((M @ np.array([s0 + i * a, t_bot]))[None, :])[0]
            std_seg.append([*p0, *p1])
    rails, deck_seg = [], []
    for k in range(len(D)):
        bays_k = sorted(i for i in pres[k] if i in lines and i + 1 in lines)
        for f in fr:
            if (k, f) not in rows:
                continue
            t_ = D[k] - f * G[k]
            run = []
            for i in bays_k + [None]:                      # ciagle przesla z drewnem -> jedna linia barierki
                if i is not None and run and i == run[-1] + 1:
                    run.append(i)
                    continue
                if run:
                    p0 = inv((M @ np.array([s0 + run[0] * a, t_]))[None, :])[0]
                    p1 = inv((M @ np.array([s0 + (run[-1] + 1) * a, t_]))[None, :])[0]
                    rails.append([*p0, *p1])
                run = [i] if i is not None else []
    for k, dk in enumerate(D):
        bi = sorted(pres[k])                               # deska w przeslach (kolor, luki, para barierek)
        if bi:
            a_ = inv((M @ np.array([s0 + bi[0] * a, dk]))[None, :])[0]
            b_ = inv((M @ np.array([s0 + (bi[-1] + 1) * a, dk]))[None, :])[0]
            deck_seg.append([*a_, *b_])
    return {"nodes": nodes, "rails": np.array(rails).reshape(-1, 4), "decks": np.array(deck_seg).reshape(-1, 4),
            "standards": np.array(std_seg).reshape(-1, 4),
            "info": {"decks": len(D), "fractions": fr, "level_h": float(np.median(G)), "profile": prof}}


def merge_intervals(iv, gap):
    """Scala przedzialy [lo, hi]; luki <= gap sa zasypywane. Zwraca liste [lo, hi, zasypane_luki]."""
    out = []
    for lo, hi in sorted(iv):
        if out and lo - out[-1][1] <= gap:
            if lo > out[-1][1]:
                out[-1][2].append((out[-1][1], lo))
            out[-1][1] = max(out[-1][1], hi)
        else:
            out.append([lo, hi, []])
    return out


def correct_detections(v_idx, v_st, s0, a, M, inv, h4, rail_ok, cp, D, Hl, fr, pres, lines, row_cov, prof, cfg,
                        col_cov=None, row_ev=None, deck_ev=None):
    """Tryb "detect": rysowane sa TYLKO wykryte elementy. Wiedza o budowie rusztowania sluzy do
    (1) usuwania bledow: slupek musi przechodzic przez poziomy (rama okna nie), barierka musi lezec na swojej
        wysokosci nad wykryta deska, nic ponizej najnizszej deski ani nad gorna barierka;
    (2) latania brakow: krotkie dziury w wykrytym slupku/barierce (zasloniecie) sa zasypywane.
    Joint = przeciecie wykrytego slupka i wykrytej barierki; zolty, gdy jeden z nich byl w tym miejscu zalatany."""
    tolR = 2 * PW
    pt_img = lambda s_, t_: inv((M @ np.array([s_, t_]))[None, :])[0]
    t_top = D.min() - max(fr) * Hl - tolR                   # gorna barierka najwyzszego poziomu
    t_bot = D.max() + tolR                                   # najnizsza deska

    # ---------------- slupki: skan pionow (po rektyfikacji slupek to s = const), NIEZALEZNIE od kraty.
    # Slupek = linia, wzdluz ktorej dowod rury ciagnie sie przez CALE poziomy (okna maja przerwe na stropie).
    bounds = [D[0] - Hl] + list(D)                           # poziomy: (deska nad, deska pod)
    bands = [(max(t0_, t_top), t1_) for t0_, t1_ in zip(bounds[:-1], bounds[1:])]
    rl_ = np.where(rail_ok)[0]
    s_min = min(h4[rl_][:, [0, 2]].min(), v_st[:, [0, 2]].min() if len(v_st) else np.inf) - 0.3 * a
    s_max = max(h4[rl_][:, [0, 2]].max(), v_st[:, [0, 2]].max() if len(v_st) else -np.inf) + 0.3 * a
    # Slupek nie musi byc idealnie pionowy po rektyfikacji (dystorsja obiektywu, niedokladny punkt zbiegu):
    # linia SLEDZI rure poziom po poziomie - przesuniecie w kazdym poziomie <= 3 PW od startu,
    # miedzy sasiednimi poziomami zmiana <= 1 PW (programowanie dynamiczne).
    ss = np.arange(s_min - 4 * PW, s_max + 4 * PW, 2.0)
    N, nb = len(ss), len(bands)
    C = np.array([col_cov.grid(ss, b0, b1, cfg.std_thr) for b0, b1 in bands])   # (poziomy, linie)
    offs = np.arange(-int(round(1.5 * PW)), int(round(1.5 * PW)) + 1)     # przesuniecia w krokach siatki (2 px)
    step = max(1, int(round(0.5 * PW)))
    shift = lambda k, o: C[k, np.clip(np.arange(N) + o, 0, N - 1)]
    Vd = np.stack([shift(0, o) for o in offs])
    back = []
    for k in range(1, nb):
        prev = np.stack([Vd[max(0, j - step): j + step + 1].max(0) for j in range(len(offs))])
        arg = np.stack([max(0, j - step) + Vd[max(0, j - step): j + step + 1].argmax(0) for j in range(len(offs))])
        Vd = prev + np.stack([shift(k, o) for o in offs])
        back.append(arg)
    path = np.zeros((nb, N), int)
    path[-1] = Vd.argmax(0)
    for k in range(nb - 1, 0, -1):
        path[k - 1] = back[k - 1][path[k], np.arange(N)]
    pos = ss[None, :] + 2.0 * offs[path]                                 # (poziomy, linie): s rury w poziomie
    covs = np.array([C[k, np.clip(np.arange(N) + offs[path[k]], 0, N - 1)] for k in range(nb)]).T
    good = covs >= cfg.std_cov
    score = covs.sum(1) * (good.sum(1) >= 2)
    tmid = np.array([(b0 + b1) / 2 for b0, b1 in bands])
    cands, taken_pos = [], []
    for idx in np.argsort(-score):
        lv = np.where(good[idx])[0]
        if score[idx] <= 0:
            break
        sv = float(np.mean(pos[lv, idx]))
        if any(abs(sv - p_) < 4 * PW for p_ in taken_pos):
            continue                                         # NMS: jedna rura = jeden pik
        taken_pos.append(sv)
        runs = np.split(lv, np.where(np.diff(lv) > 1)[0] + 1)
        cands.append((sv, idx, max(runs, key=len), bool(good[idx].all())))
    # pewne slupki: dowod w KAZDYM poziomie. Czesciowe: tylko w rytmie rozstawu pewnych (rowne przesla).
    # Slupek = pion z dowodem rury prawie na calej wysokosci (wszystkie poziomy poza co najwyzej jednym:
    # zaslona przez lampe/czlowieka). Bez "rytmu" (przy perspektywie przesla nie sa rowne).
    need_lv = max(2, nb - 1)
    ok_c = [c for c in cands if good[c[1]].sum() >= need_lv]
    # Wybor slupkow: lancuch kandydatow (od lewej do prawej) o PLYNNIE zmieniajacej sie szerokosci przesel
    # (perspektywa zmienia ja stopniowo). Ramy okien, rynny, drabiny psuja rytm i wypadaja.
    oc = sorted(ok_c, key=lambda c: c[0])
    n_ = len(oc)
    # Wybor slupkow w dwoch krokach:
    # 1) WYRAZNE rury (silny dowod na calej wysokosci, wzgledem najlepszej rury na zdjeciu) tworza lancuch
    #    o plynnie zmieniajacej sie szerokosci przesel (dopuszczalne "podwojne" przeslo = brakujacy slupek);
    # 2) w podwojne przesla wstawiany jest slabszy kandydat lezacy w polowie (slupek daleko / slabo widoczny).
    # Ramy okien i krawedzie sa slabsze od rur i nie leza w rytmie przesel.
    strong_thr = 2.0 * cfg.std_thr
    st8 = {c[0]: float(np.mean([col_cov.grid(np.array([pos[k, c[1]]]), b0, b1, strong_thr)[0]
                                for k, (b0, b1) in enumerate(bands)])) for c in oc}
    smax = max(st8.values()) if st8 else 1.0
    # slupek PRZECHODZI przez deski (ciagla rura), rama okna konczy sie na stropie / desce
    def deck_cross(c):
        hit = 0
        for k, (b0, b1) in enumerate(bands):
            v_ = max(col_cov.grid(np.array([pos[k, c[1]] + d]), b1 - 0.10 * Hl, b1 + 0.04 * Hl, cfg.std_thr)[0]
                     for d in np.arange(-PW, PW + 1, 1.0))
            hit += v_ >= 0.6
        return hit

    xc = {c[0]: deck_cross(c) for c in oc}

    # waga: sila dowodu + przechodzenie przez deski; slabe / urywajace sie na deskach piony maja wage ujemna
    sc_ = [c for c in oc if st8[c[0]] >= 0.3 * smax]
    n_ = len(sc_)
    w8 = [0.6 * st8[c[0]] / smax + 1.2 * xc[c[0]] / nb - 1.0 for c in sc_]
    gmin = 0.045 * S

    def ratio_ok(g, g0):                                     # zmiana szerokosci przesla: plynna (+-45%) albo
        r_ = g / g0                                          # dokladnie podwojna/polowa (brakujacy slupek)
        if abs(r_ - 1) <= cfg.chain_dev:
            return abs(r_ - 1)
        for base_ in (2.0, 0.5):
            if abs(r_ / base_ - 1) <= 0.15:
                return abs(r_ / base_ - 1) + 0.8
        return None

    best_ = {}
    for i in range(n_):
        for j in range(i):
            g = sc_[i][0] - sc_[j][0]
            if g < gmin:
                continue
            cand_ = [(w8[j] + w8[i], None)]
            for (h, jj), (scv, _) in best_.items():
                if jj != j:
                    continue
                dev = ratio_ok(g, sc_[j][0] - sc_[h][0])
                if dev is not None:
                    cand_.append((scv + w8[i] - cfg.chain_pen * dev, h))
            best_[(j, i)] = max(cand_, key=lambda x: x[0])
    chain = [sc_[0][0]] if n_ else []
    if best_:
        (j, i), (scv, h) = max(best_.items(), key=lambda kv: kv[1][0])
        chain = [sc_[i][0], sc_[j][0]]
        while h is not None:
            chain.append(sc_[h][0])
            j, i = h, j
            h = best_[(j, i)][1]
        chain = sorted(chain)
    # 2) uzupelnienie przesel: lancuch z kroku 1 moze przeskakiwac co drugi slupek (slabiej widoczny).
    #    a) gdy W WIEKSZOSCI przesel w polowie stoi wyrazny pion - lancuch jest "podwojny": wstaw wszystkie;
    #    b) pojedyncze przeslo >= 1.6 x sasiednie z pionem w polowie: wstaw.
    def mid_cand(a_, b_):
        g = b_ - a_
        mid = (a_ + b_) / 2
        near = [c[0] for c in oc if abs(c[0] - mid) <= 0.15 * g and st8[c[0]] >= 0.3 * smax
                and xc[c[0]] >= nb]                          # dodatkowy slupek: musi przechodzic przez KAZDA deske
        return max(near, key=lambda v: st8[v] - abs(v - mid) / g) if near and g >= 2 * gmin else None

    if len(chain) >= 3:
        mids = [mid_cand(a_, b_) for a_, b_ in zip(chain[:-1], chain[1:])]
        if sum(m_ is not None for m_ in mids) >= 0.6 * len(mids):
            chain = sorted(set(chain + [m_ for m_ in mids if m_ is not None]))
        for _ in range(3):
            g_ = np.diff(chain)
            added = []
            for n, g in enumerate(g_):
                gmed = float(np.median(g_))
                nbw = [g_[q] for q in range(n - 3, n + 4)
                       if 0 <= q < len(g_) and q != n and g_[q] >= 0.6 * gmed]   # bez waskich (wieza, rama boczna)
                if nbw and g >= 1.6 * min(nbw):
                    m_ = mid_cand(chain[n], chain[n + 1])
                    if m_ is not None:
                        added.append(m_)
            if not added:
                break
            chain = sorted(set(chain + added))
    anchors = chain
    accepted = set(chain)
    g_ = np.diff(chain)
    typ = float(np.median(g_)) if len(g_) else a
    sp = typ

    stds = {}
    for sv, idx, lv, full in cands:
        if sv not in accepted:
            continue
        fit = np.polyfit(tmid[lv], pos[lv, idx], 1) if len(lv) >= 2 else np.array([0.0, sv])
        for _ in range(1):                                   # dosun do rury: w kazdym poziomie najlepsze przesuniecie
            pk, tk = [], []
            for k, (b0, b1) in enumerate(bands):
                base_ = np.polyval(fit, tmid[k])
                dd = np.arange(-2 * PW, 2 * PW + 1, 2.0)
                cv_ = col_cov.grid(base_ + dd, b0, b1, cfg.std_thr)
                if cv_.max() >= cfg.std_cov:
                    best_ = dd[cv_ == cv_.max()]
                    pk.append(base_ + best_[np.argmin(np.abs(best_))]); tk.append(tmid[k])
            if len(pk) >= 2:
                fit = np.polyfit(tk, pk, 1)
        raw = [(v_st[k, 1], v_st[k, 3]) for k in range(len(v_st))
               if abs((v_st[k, 0] + v_st[k, 2]) / 2 - np.polyval(fit, (v_st[k, 1] + v_st[k, 3]) / 2)) < 2 * PW]
        iv = [bands[k] for k in lv] + [(max(lo, t_top), min(hi, t_bot)) for lo, hi in raw]
        merged = merge_intervals([x for x in iv if x[1] > x[0]], cfg.gap_v * Hl)
        merged = [m for m in merged if m[1] - m[0] >= 0.5 * Hl]
        if merged:
            stds[len(stds)] = (merged, fit, raw, float(score[idx]))

    # Nachylenie slupkow zmienia sie plynnie z polozeniem (perspektywa): pojedynczy slupek nie moze miec
    # innego nachylenia niz sasiedzi (inaczej "przeskakuje" np. na rynne). Wspolny model nachylenia + przesuniecie
    # kazdego slupka tak, by lezal na rurze na CALEJ wysokosci.
    if len(stds) >= 3:
        tm_ = float(np.mean(tmid))
        ids = sorted(stds)
        smid = np.array([np.polyval(stds[i][1], tm_) for i in ids])
        slp = np.array([stds[i][1][0] for i in ids])
        keep = np.ones(len(ids), bool)
        for _ in range(2):
            mdl = np.polyfit(smid[keep], slp[keep], 1)
            res = np.abs(slp - np.polyval(mdl, smid))
            keep = res <= max(np.percentile(res, 70), 1e-3)
        for i, sm in zip(ids, smid):
            sl = float(np.polyval(mdl, sm))
            best_d, best_c = 0.0, -1.0
            for d in np.arange(-2 * PW, 2 * PW + 1, 1.0):
                fn = lambda t_, sl=sl, sm=sm, d=d: sm + d + sl * (t_ - tm_)
                c_ = np.mean([col_cov.grid(np.array([fn(tmid[k])]), b0, b1, cfg.std_thr)[0]
                              for k, (b0, b1) in enumerate(bands)])
                if c_ > best_c + 1e-6:
                    best_d, best_c = d, c_
            merged_, _, raw_, sc_ = stds[i]
            stds[i] = (merged_, np.array([sl, sm + best_d - sl * tm_]), raw_, sc_)
    s_of = lambda i, t_: float(np.polyval(stds[i][1], t_))

    def std_cover(i, t_):                                    # 0 = brak, 1 = wykryty, 2 = slaby dowod / zalatany
        for lo, hi, gaps in stds[i][0]:
            if lo - tolR <= t_ <= hi + tolR:
                return 1 if any(r0 - D_MIN <= t_ <= r1 + D_MIN for r0, r1 in stds[i][2]) else 2
        return 0

    # ---------------- barierki: wykryte rygle na wysokosciach barierek nad deska, tylko w przeslach z deska
    rows = {}
    for r in np.where(rail_ok)[0]:
        sa, ta, sb, tb = h4[r]
        tm = (ta + tb) / 2
        best = None
        for k, dk in enumerate(D):
            for j, f in enumerate(fr):
                e = abs(tm - (dk - f * Hl))
                if e < tolR and (best is None or e < best[0]):
                    best = (e, k, j)
        if best is None:
            continue                                         # rygiel poza wysokoscia barierki: blad (okno, cien)
        _, k, j = best
        lo, hi = min(sa, sb), max(sa, sb)
        for i in pres[k]:                                    # tylko nad wykryta deska
            l2, h2 = max(lo, s0 + i * a), min(hi, s0 + (i + 1) * a)
            if h2 - l2 > 0.2 * a:
                rows.setdefault((k, j), {"iv": [], "pts": []})["iv"].append((l2, h2))
        rows.get((k, j), {"pts": []})["pts"].extend([(sa, ta), (sb, tb)])

    if row_ev is not None:                                   # barierka w przesle, gdzie odcinka nie wykryto,
        for k, dk in enumerate(D):                           # ale dowod rury ciagnie sie przez cale przeslo
            for j, f in enumerate(fr):
                have = rows.get((k, j), {"iv": []})["iv"]
                for i in pres[k]:
                    b0, b1 = s0 + i * a, s0 + (i + 1) * a
                    if any(min(h_, b1) - max(l_, b0) > 0.5 * a for l_, h_ in have):
                        continue
                    best = max(((row_ev(b0 + 0.1 * a, b1 - 0.1 * a, dk - f * Hl + dt), dt)
                                for dt in np.arange(-3 * PW, 3 * PW + 1, 1.0)), key=lambda x: x[0])
                    if best[0] >= cfg.fill_cov:
                        t_ = dk - f * Hl + best[1]
                        rw = rows.setdefault((k, j), {"iv": [], "pts": []})
                        rw["iv"].append((b0, b1))
                        rw["pts"].extend([(b0, t_), (b1, t_)])
    # ---------------- ZASADY BLOKU: deska -> 2 barierki -> deska, w przesle 4 jointy.
    # Przeslo = dwa SASIEDNIE WYKRYTE slupki. Blok istnieje, gdy pod przeslem jest WYKRYTA deska i oba slupki
    # siegaja tego poziomu. Wtedy blok jest zawsze kompletny: 2 proste barierki rownolegle do deski + 4 jointy.
    std_s = {i: s_of(i, (t_top + t_bot) / 2) for i in stds}
    order_s = sorted(stds, key=lambda i: std_s[i])
    gaps_s = np.diff([std_s[i] for i in order_s])
    if len(gaps_s):                                          # typowy rozstaw: duze odstepy (male to duble rury)
        med_s = float(np.median(gaps_s[gaps_s >= 0.5 * gaps_s.max()]))
        keep_ = []
        for i in sorted(stds, key=lambda i: -stds[i][3]):    # od najsilniejszego; blizej niz 0.4 rozstawu = dubel
            if all(abs(std_s[i] - std_s[k_]) >= 0.4 * med_s for k_ in keep_):
                keep_.append(i)
        order_s = sorted(keep_, key=lambda i: std_s[i])
        gaps_s = np.diff([std_s[i] for i in order_s])
    med_s = float(np.median(gaps_s)) if len(gaps_s) else a

    # Skrajny slupek BLOKU (koniec ciagu przesel z deska): krawedz budynku tez jest dluga pionowa linia.
    # Prawdziwy slupek jest tam, gdzie KONCZA SIE barierki - przesuwamy go na zewnatrz, dopoki rury barierek
    # ciagna sie dalej i w tym miejscu jest pionowy dowod rury.
    rails_t = [D[k] - f * (D[k] - D[k - 1] if k and 0.8 * Hl <= D[k] - D[k - 1] <= 1.25 * Hl else Hl)
               for k in range(len(D)) for f in fr]
    bands_ = [(max(D[0] - Hl, t_top), D[0])] + [(D[k - 1], D[k]) for k in range(1, len(D))]

    def rails_reach(s0_, s1_):                               # srednia z NAJLEPSZYCH polowy rzedow (zaslony)
        lo_, hi_ = min(s0_, s1_), max(s0_, s1_)
        if hi_ - lo_ < 3:
            return 1.0
        ev = sorted((max(row_ev(lo_, hi_, t + dt) for dt in (-PW, 0.0, PW)) for t in rails_t), reverse=True)
        return float(np.mean(ev[: max(1, len(ev) // 2)]))

    def edge_fix(end, sgn, levels):
        s_cur = std_s[end]
        cand_s = s_cur + sgn * np.arange(3 * PW, 0.35 * med_s, 2.0)
        if not len(cand_s):
            return
        vcov = np.array([col_cov.grid(cand_s, b0, b1, cfg.std_thr) for b0, b1 in bands_])   # (poziomy, pozycje)
        best = None
        valid = np.where((vcov >= cfg.std_cov).sum(0) >= 2)[0]
        groups = np.split(valid, np.where(np.diff(valid) > 1)[0] + 1) if len(valid) else []
        for g in groups:                                     # NAJBLIZSZA rura na zewnatrz, do ktorej dochodza
            n = g[np.argmax(vcov[:, g].sum(0))]              # barierki (dalsze rury to juz sasiednia wieza)
            lo_, hi_ = sorted((s_cur, cand_s[n]))
            deck_ok = deck_ev is not None and \
                np.mean([deck_ev(lo_, hi_, D[k]) >= 0.5 for k in levels]) >= 0.5   # deska tez siega dalej
            if rails_reach(s_cur, cand_s[n]) >= 0.6 and deck_ok:
                best = cand_s[n]
            break
        if best is not None:
            d_ = best - s_cur
            merged_, fit_, raw_, sc_ = stds[end]
            stds[end] = (merged_, fit_ + np.array([0.0, d_]), raw_, sc_)
            std_s[end] = best

    def near_level(i, k):                                    # slupek wykryty w odleglosci <= 2 poziomow od poziomu k
        b0, b1 = D[k] - Hl, D[k]
        return any(lo - 2 * Hl <= b1 and hi + 2 * Hl >= b0 for lo, hi, _ in stds[i][0])
    def local_bays(order_, gaps_):                           # przeslo porownane z SASIEDNIMI (perspektywa:
        out_ = []                                            # szerokosc zmienia sie stopniowo wzdluz fasady)
        for n in range(len(order_) - 1):
            nbw = [gaps_[q] for q in (n - 1, n + 1) if 0 <= q < len(gaps_)]
            ref = (nbw[0] if len(nbw) == 1 else float(np.median(nbw + [gaps_[n]]))) if nbw else med_s
            if cfg.bay_min * ref <= gaps_[n] <= cfg.bay_max * ref and gaps_[n] >= 0.04 * S:
                out_.append((order_[n], order_[n + 1]))
        return out_

    # przeslo musi miec szerokosc zblizona do typowej: duzo wezsze/szersze to inna rama (wieza z boku,
    # rusztowanie prostopadle) - wywalamy je
    sbays = local_bays(order_s, gaps_s)

    def deck_over(k, sl, sr):                                # wykryta deska pod >= polowa przesla
        cov = sum(max(0.0, min(sr, s0 + (i + 1) * a) - max(sl, s0 + i * a)) for i in pres[k])
        if cov >= 0.5 * (sr - sl):
            return True
        return deck_ev is not None and deck_ev(sl, sr, D[k]) >= 0.5   # kolor deski bezposrednio w tym przesle

    if row_ev is not None and col_cov is not None and hasattr(col_cov, "grid") and len(order_s) >= 2:
        ends = {}
        for k in range(len(D)):                              # konce ciagow przesel z deska w kazdym poziomie
            bl = [(iL, iR) for iL, iR in sbays
                  if deck_over(k, std_s[iL], std_s[iR]) and near_level(iL, k) and near_level(iR, k)]
            for iL, iR in bl:
                if not any(b[1] == iL for b in bl):
                    ends.setdefault((iL, -1), []).append(k)
                if not any(b[0] == iR for b in bl):
                    ends.setdefault((iR, 1), []).append(k)
        ends = {key: v for key, v in ends.items()          # tylko skrajne slupki calego rusztowania
                if key[0] in (order_s[0], order_s[-1])}
        for (end, sgn), lv_ in ends.items():
            edge_fix(end, sgn, lv_)
        # Brakujace skrajne przeslo: barierki i deska ciagna sie dalej o cale przeslo, a slupka nie wykryto
        # (zasloniety np. siatka). Slupek stawiamy tam, gdzie konczy sie barierka; nachylenie jak u sasiada.
        for (end, sgn), lv_ in ends.items():
            nb_ = [b for b in sbays if end in b]
            if not nb_:
                continue
            w_ref = abs(std_s[nb_[0][0]] - std_s[nb_[0][1]])
            best = None
            win = 6 * PW                                     # koniec barierki: lokalny dowod rury spada
            for d in np.arange(win, 1.5 * w_ref, 2.0):
                s_new = std_s[end] + sgn * d
                if any(abs(s_new - std_s[o]) < 2 * PW for o in std_s if o != end):
                    break
                if rails_reach(s_new - sgn * win, s_new) < 0.5:
                    break
                best = s_new
            if best is not None:
                lo_, hi_ = sorted((std_s[end], best))
                deck_ok = deck_ev is not None and np.mean([deck_ev(lo_, hi_, D[k]) >= 0.6 for k in lv_]) >= 0.5
                if not (0.6 * w_ref <= hi_ - lo_ <= 1.5 * w_ref and deck_ok):
                    best = None
            if best is not None and all(abs(best - std_s[o]) > 0.45 * w_ref for o in std_s):
                merged_, fit_, raw_, sc_ = stds[end]
                nid = max(stds) + 1
                stds[nid] = (merged_, fit_ + np.array([0.0, best - std_s[end]]), [], 0.0)
                std_s[nid] = best
        order_s = sorted(stds, key=lambda i: std_s[i])
        gaps_s = np.diff([std_s[i] for i in order_s])
        sbays = local_bays(order_s, gaps_s)

    # Za szerokie przeslo (> 1.4 typowego): w srodku brakuje slupka (zasloniety). Barierki od lewego slupka
    # koncza sie na nim - tam go wstawiamy.
    if row_ev is not None:
        for _ in range(3):
            order_s = sorted(stds, key=lambda i: std_s[i])
            ins = False
            ws_ = np.diff([std_s[i] for i in order_s])
            for n_i, (iL, iR) in enumerate(zip(order_s[:-1], order_s[1:])):
                w_ = std_s[iR] - std_s[iL]
                nbw = [ws_[q] for q in (n_i - 1, n_i + 1) if 0 <= q < len(ws_)]
                loc = float(np.mean(nbw)) if nbw else med_s        # szerokosc sasiednich przesel (perspektywa)
                if w_ <= 1.6 * loc:
                    continue
                for base_i, sgn_ in ((iL, 1), (iR, -1)):
                    win = 6 * PW
                    e_ = None
                    for d in np.arange(win, w_ - 0.3 * med_s, 2.0):
                        if rails_reach(std_s[base_i] + sgn_ * (d - win), std_s[base_i] + sgn_ * d) < 0.5:
                            break
                        e_ = std_s[base_i] + sgn_ * d
                    if e_ is not None and 0.6 * loc <= abs(e_ - std_s[base_i]) <= 1.4 * loc and \
                            abs(e_ - std_s[iR if sgn_ > 0 else iL]) >= 0.6 * loc:
                        merged_, fit_, raw_, sc_ = stds[base_i]
                        nid = max(stds) + 1
                        stds[nid] = (merged_, fit_ + np.array([0.0, e_ - std_s[base_i]]), [], 0.0)
                        std_s[nid] = e_
                        ins = True
                        break
                if ins:
                    break
            if not ins:
                break
        order_s = sorted(stds, key=lambda i: std_s[i])
        gaps_s = np.diff([std_s[i] for i in order_s])
        sbays = local_bays(order_s, gaps_s)

    # Jedno rusztowanie na zdjeciu: zostaje najwieksza spojna grupa przesel z deska (oddzielne fragmenty,
    # np. sciana boczna za naroznikiem, odpadaja).
    blk_any = [b for b in sbays if any(deck_over(k, std_s[b[0]], std_s[b[1]]) for k in range(len(D)))]
    comps, cur = [], []
    for b in sorted(blk_any, key=lambda b: std_s[b[0]]):
        if cur and cur[-1][1] == b[0]:
            cur.append(b)
        else:
            if cur:
                comps.append(cur)
            cur = [b]
    if cur:
        comps.append(cur)
    if len(comps) > 1:
        main_ = max(comps, key=len)
        sbays = [b for b in sbays if b in main_]
    # perspektywa zmienia szerokosc przesel stopniowo: skrajne przeslo duzo wezsze/szersze od sasiada to inna
    # rama (wieza, sciana boczna) - odcinane
    changed = True
    while changed and len(sbays) >= 3:
        changed = False
        sb = sorted(sbays, key=lambda b: std_s[b[0]])
        wid = lambda b: abs(std_s[b[1]] - std_s[b[0]])
        for e, n_ in ((sb[0], sb[1]), (sb[-1], sb[-2])):
            r_ = wid(e) / max(wid(n_), 1e-6)
            if not (0.6 <= r_ <= 1.6):
                sbays.remove(e)
                changed = True
                break
    sl_, sr_ = (min(std_s.values()), max(std_s.values())) if std_s else (0.0, 0.0)
    row_cache = {}

    def row_t(k, j):                                         # rzad barierki: wysokosc z REALNEJ rury w obrazie
        if (k, j) in row_cache:
            return row_cache[(k, j)]
        Gk = D[k] - D[k - 1] if k and 0.8 * Hl <= D[k] - D[k - 1] <= 1.25 * Hl else Hl   # wysokosc TEGO poziomu
        nom = D[k] - fr[j] * Gk
        best = (0.0, nom)
        if row_ev is not None and sr_ > sl_:                 # szczyt dowodu rury w oknie +-0.08 poziomu
            for t_ in np.arange(nom - 0.08 * Gk, nom + 0.08 * Gk + 1, 1.0):
                if j and abs(t_ - row_t(k, 0)) < 0.12 * Gk:
                    continue                                 # dwie barierki nie moga wpasc na te sama rure
                e = row_ev(sl_, sr_, t_)
                if e > best[0] + 1e-6 or (abs(e - best[0]) < 1e-6 and abs(t_ - nom) < abs(best[1] - nom)):
                    best = (e, t_)
        if best[0] < 0.3:                                    # brak wyraznej rury: wykryte rygle albo wysokosc nominalna
            offs = [t - nom for _, t in rows.get((k, j), {}).get("pts", []) if abs(t - nom) < tolR]
            best = (0.0, nom + (float(np.median(offs)) if offs else 0.0))
        row_cache[(k, j)] = best[1]
        return best[1]

    def rails_in_bay(iL, iR, tt):                            # barierka z przodu: rura biegnie wzdluz rzedu w tym
        if row_ev is None:                                   # przesle (rusztowanie z boku ma barierki pod innym katem)
            return True
        m_ = 0.1 * (std_s[iR] - std_s[iL])
        return max(max(row_ev(std_s[iL] + m_, std_s[iR] - m_, t + dt) for dt in (-PW, 0.0, PW)) for t in tt) >= 0.5

    rails_out, nodes, std_t, deck_seg = [], [], {}, []

    def runs_of(blocks):                                     # ciagi sasiednich przesel
        out, run = [], []
        for b in blocks:
            if run and b[0] == run[-1][1]:
                run.append(b)
            else:
                if run:
                    out.append(run)
                run = [b]
        if run:
            out.append(run)
        return out

    blk_k = {}
    for k in range(len(D)):
        tt = [row_t(k, j) for j in range(len(fr))]
        # wykryta deska pod przeslem => slupki sa dociagane do tego poziomu (pelna rama), barierki od slupka do slupka
        blk_k[k] = [(iL, iR) for iL, iR in sbays
                    if deck_over(k, std_s[iL], std_s[iR]) and near_level(iL, k) and near_level(iR, k)
                    and rails_in_bay(iL, iR, tt)]
    cnt = {b: sum(b in v for v in blk_k.values()) for b in sbays}
    if cnt:                                                  # przeslo z blokiem w 1 poziomie, gdy inne maja ich wiele:
        top = max(cnt.values())                              # przypadkowe (siatka, sciana boczna) - usuwane
        for k in blk_k:
            blk_k[k] = [b for b in blk_k[k] if cnt[b] >= max(2, 0.3 * top) or top < 3]
    for k in range(len(D)):
        tt = [row_t(k, j) for j in range(len(fr))]
        blocks = blk_k[k]
        for run in runs_of(blocks):
            sL, sR = std_s[run[0][0]], std_s[run[-1][1]]
            deck_seg.append([*pt_img(sL, D[k]), *pt_img(sR, D[k])])
            for j, t_ in enumerate(tt):
                rails_out.append([*pt_img(s_of(run[0][0], t_), t_), *pt_img(s_of(run[-1][1], t_), t_)])
        for iL, iR in blocks:
            for j, t_ in enumerate(tt):
                for i in (iL, iR):
                    si = s_of(i, t_)
                    p = pt_img(si, t_)
                    det_h = any(l_ - tolR <= si <= h_ + tolR for l_, h_ in rows.get((k, j), {}).get("iv", []))
                    if not det_h and row_ev is not None:     # rura barierki widoczna przy jointcie (slaby kontrast)
                        det_h = row_ev(std_s[iL], std_s[iR], t_) >= 0.6
                    real = len(cp) > 0 and np.min(np.hypot(*(cp - p).T)) < D_MIN
                    nodes.append((float(p[0]), float(p[1]), bool(real or (std_cover(i, t_) >= 1 and det_h))))
                    std_t.setdefault(i, []).append(t_)

    if not nodes:
        return None
    nodes = suppress([(x, y, o, 1.0) for x, y, o, *_ in nodes])

    # (dla inspekcji) siatka pol przeslo x poziom w prostokacie zajetym przez bloki: co model wykryl w kazdym polu.
    # Nie zmienia wyniku detekcji - tylko go opisuje.
    grid = []
    h4r = h4[rail_ok]

    def seg_cov(sa_, sb_, t_):                               # czesc przesla pokryta WYKRYTYMI odcinkami barierek
        iv = [(max(sa_, min(g[0], g[2])), min(sb_, max(g[0], g[2]))) for g in h4r
              if abs((g[1] + g[3]) / 2 - t_) < tolR]
        iv = sorted((x, y) for x, y in iv if y > x)
        tot, cur = 0.0, None
        for x, y in iv:
            if cur is None or x > cur[1]:
                tot += (cur[1] - cur[0]) if cur else 0.0
                cur = [x, y]
            else:
                cur[1] = max(cur[1], y)
        tot += (cur[1] - cur[0]) if cur else 0.0
        return float(tot / max(sb_ - sa_, 1e-6))

    used = sorted({i for v in blk_k.values() for b in v for i in b}, key=lambda i: std_s[i])
    lv_b = [k for k in blk_k if blk_k[k]]
    if used and lv_b:
        for k in range(min(lv_b), max(lv_b) + 1):
            tt = [row_t(k, j) for j in range(len(fr))]
            for n, (iL, iR) in enumerate(zip(used[:-1], used[1:])):
                m_ = 0.1 * (std_s[iR] - std_s[iL])
                rails_j = [bool(row_ev is not None and max(row_ev(std_s[iL] + m_, std_s[iR] - m_, t + dt)
                                                           for dt in (-PW, 0.0, PW)) >= 0.5) for t in tt]
                sa_, sb_ = std_s[iL] + m_, std_s[iR] - m_
                rev_j = [float(max(row_ev(sa_, sb_, t + dt) for dt in (-PW, 0.0, PW))) if row_ev is not None
                         else 0.0 for t in tt]
                seg_j = [seg_cov(sa_, sb_, t) for t in tt]
                grid.append({"level": len(D) - k, "bay": n + 1,
                             "block": bool((iL, iR) in blk_k[k]),
                             "deck_ev": float(deck_ev(std_s[iL], std_s[iR], D[k])) if deck_ev is not None else 0.0,
                             "rails_ev": rev_j, "rails_seg": seg_j,
                             "deck": bool(deck_over(k, std_s[iL], std_s[iR])),
                             "rails": rails_j,
                             "rail_lines": [[float(c) for c in (*pt_img(s_of(iL, t), t), *pt_img(s_of(iR, t), t))]
                                            for t in tt],
                             "deck_line": [float(c) for c in (*pt_img(std_s[iL], D[k]), *pt_img(std_s[iR], D[k]))]})

    # slupek rysowany od gornej barierki swojego najwyzszego bloku do deski najnizszego bloku
    std_seg = []
    for i, ts in std_t.items():
        t_lo_, t_hi_ = min(ts), max(ts)
        below = [dk for dk in D if t_hi_ < dk <= t_hi_ + max(fr) * Hl + tolR]
        if below:
            t_hi_ = min(below)
        std_seg.append([*pt_img(s_of(i, t_lo_), t_lo_), *pt_img(s_of(i, t_hi_), t_hi_)])

    return {"nodes": nodes, "rails": np.array(rails_out).reshape(-1, 4), "decks": np.array(deck_seg).reshape(-1, 4),
            "standards": np.array(std_seg).reshape(-1, 4),
            "info": {"decks": len(D), "fractions": fr, "level_h": float(Hl), "profile": prof,
                     # (dla inspekcji) poziomy desek, wysokosci barierek, slupki s(t) = c0*t + c1 w ukladzie (s,t)
                     "D": [float(d) for d in D],
                     "rails_t": [[float(row_t(k, j)) for j in range(len(fr))] for k in range(len(D))],
                     "std_lines": [[float(c) for c in stds[i][1]] for i in sorted(std_t, key=lambda i: std_s[i])],
                     "grid": grid}}


def make_bridge(R, thr, axis):
    """Czy luka miedzy koncem odcinka a punktem styku ma dowod w obrazie (odpowiedz filtra >= thr)?"""
    Rd = cv2.dilate(R, np.ones((1, 5) if axis == "v" else (5, 1), np.uint8))

    def ok(seg, pt):
        a_, b_ = seg[:2], seg[2:]
        end = a_ if np.hypot(*(pt - a_)) < np.hypot(*(pt - b_)) else b_
        n = max(2, int(np.hypot(*(pt - end)) / 2))
        xs = np.linspace(end[0], pt[0], n).round().astype(int)
        ys = np.linspace(end[1], pt[1], n).round().astype(int)
        if xs.min() < 0 or ys.min() < 0 or xs.max() >= R.shape[1] or ys.max() >= R.shape[0]:
            return False
        return bool((Rd[ys, xs] >= thr).mean() >= 0.6)
    return ok


def contacts(V, H, ext, far=0.0, bridge_v=None, bridge_h=None):
    """Realne styki slupek x rygiel. Punkt przeciecia lezy NA obu odcinkach (tolerancja ext) albo
    do far od konca, jesli luka ma dowod w obrazie (odcinki sa na krancach skrocone przez filtr).
    Zwraca (x, y, observed=True, waga=dlugosc rygla)."""
    out = []
    for v in V:
        for h in H:
            d1, d2 = v[2:] - v[:2], h[2:] - h[:2]
            den = d1[0] * d2[1] - d1[1] * d2[0]
            if abs(den) < 1e-9:
                continue
            w = h[:2] - v[:2]
            t = (w[0] * d2[1] - w[1] * d2[0]) / den
            u = (w[0] * d1[1] - w[1] * d1[0]) / den
            L1, L2 = np.hypot(*d1), np.hypot(*d2)
            pt = v[:2] + t * d1
            ov = max(0.0, -t, t - 1) * L1
            oh = max(0.0, -u, u - 1) * L2
            ok_v = ov <= ext or (ov <= far and bridge_v is not None and bridge_v(v, pt))
            ok_h = oh <= ext or (oh <= far and bridge_h is not None and bridge_h(h, pt))
            if ok_v and ok_h:
                out.append((*pt, True, float(L2)))
    return out


def direct_nodes(V, H, ext=1.5 * PW):
    """Fallback bez kraty: tylko realne styki V x H."""
    return suppress(contacts(V, H, ext))


def _detect(img, cfg=Cfg()):
    s = S / max(img.shape[:2])
    im = cv2.resize(img, None, fx=s, fy=s,
                    interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
    lab_ = cv2.cvtColor(im, cv2.COLOR_BGR2LAB).astype(np.float32)
    chroma = np.hypot(lab_[:, :, 1] - 128, lab_[:, :, 2] - 128)
    use_ach = cfg.achromatic == "on" or (cfg.achromatic == "auto" and float(np.median(chroma)) > cfg.ach_auto)
    base = lab_[:, :, 0] * (np.clip(1 - chroma / cfg.ach_c0, 0, 1) if use_ach else 1.0)
    L = cv2.fastNlMeansDenoising(np.clip(base, 0, 255).astype(np.uint8), None, h=5)
    Rv, av, Rh, ah = ridge_maps(im, L, cfg)                # slupki +-14 st. od pionu, rygle +-10 st.
    V, H = segs_from(Rv, av, "v", cfg), segs_from(Rh, ah, "h", cfg)
    out = {"V": np.zeros((0, 4)), "H": np.zeros((0, 4)), "nodes": [], "lattice": None, "s": s,
           "guardrails": [], "decks": np.zeros((0, 4)), "struct": None}
    if len(V) < 3 or len(H) < 3:
        return out
    if cfg.use_color and cfg.bright_prefilter:            # rura (ocynk) jest jasna: ciemne prety ogrodzenia odpadaja
        lab0 = cv2.cvtColor(im, cv2.COLOR_BGR2LAB).astype(np.float32)
        V = V[np.array([seg_color(v, lab0)[0] >= cfg.min_l for v in V], bool)] if len(V) else V
        H = H[np.array([seg_color(h, lab0)[0] >= cfg.min_l for h in H], bool)] if len(H) else H
        if len(V) < 3 or len(H) < 3:
            return out
    rng = np.random.default_rng(0)
    gv, vpv = group_vp(V, cfg.v_tol_deg, rng, max_groups=1, min_inl=3)
    gh, vph = group_vp(H, cfg.h_tol_deg, rng, max_groups=1, min_inl=3)
    if not vpv or not vph:
        return out
    V, H = merge_axis(V[gv == 0]), merge_axis(H[gh == 0])
    out["V"], out["H"] = V, H
    if len(V) < 3 or len(H) < 2:
        out["nodes"] = direct_nodes(V, H)
        return out

    rect = rectifier(vph[0], vpv[0], L.shape)
    if rect is None:
        rect = (lambda P: P - np.array(L.shape[::-1]) / 2, lambda Q: Q + np.array(L.shape[::-1]) / 2)
    fwd, inv = rect
    rv = np.hstack([fwd(V[:, :2]), fwd(V[:, 2:])])
    rh = np.hstack([fwd(H[:, :2]), fwd(H[:, 2:])])
    M = np.c_[mean_dir(rh), mean_dir(rv)]
    # znak wektorow wlasnych jest dowolny: wymus t rosnace W DOL obrazu, s rosnace W PRAWO
    # (inaczej "nad deska" potrafi wypasc pod deska - blad odkryty na zdjeciach z odwrocona osia)
    c_img = np.array(L.shape[::-1], float)[None, :] / 2
    q0 = fwd(c_img)
    for col, comp in ((1, 1), (0, 0)):
        step_ = inv(q0 + 20 * M[:, col][None, :])[0] - inv(q0)[0]
        if step_[comp] < 0:
            M[:, col] *= -1
    if abs(np.linalg.det(M)) < 0.2:
        out["nodes"] = direct_nodes(V, H)
        return out
    Mi = np.linalg.inv(M)
    st = lambda Q: Q @ Mi.T
    v4 = st(rv.reshape(-1, 2)).reshape(-1, 4)
    h4 = st(rh.reshape(-1, 2)).reshape(-1, 4)
    Lv = np.hypot(*(V[:, 2:] - V[:, :2]).T)
    v_s = v4[:, [0, 2]].mean(1)
    v_lo, v_hi = v4[:, [1, 3]].min(1), v4[:, [1, 3]].max(1)
    span = np.percentile(v_s, 98) - np.percentile(v_s, 2)
    if span < 0.05 * S:
        out["nodes"] = direct_nodes(V, H)
        return out
    hi_ = max(min(0.6 * S, span * 1.05), 0.08 * S)
    long_v = Lv >= cfg.lat_min_len * max(L.shape)
    cand_lat = [best_period(v_s, Lv, 0.05 * S, hi_, 2 * PW)]
    if long_v.sum() >= 3:                                  # druga kandydatka: tylko dlugie linie (slupki, nie okna)
        cand_lat.append(best_period(v_s[long_v], Lv[long_v] ** 2, 0.05 * S, hi_, 2 * PW))

    def lat_quality(a_, s0_):
        """zgodnosc dlugich linii z krata x zajetosc linii kraty (okna daja krate niezgodna ze slupkami)."""
        I_ = np.round((v_s - s0_) / a_).astype(int)
        on = np.abs(v_s - s0_ - I_ * a_) < 2 * PW
        if not on.any():
            return 0.0
        w_ = Lv ** 2
        lv = long_v if long_v.sum() >= 3 else np.ones(len(v_s), bool)
        agree = w_[lv & on].sum() / (w_[lv].sum() + 1e-9)
        occ = len(set(I_[on])) / (I_[on].max() - I_[on].min() + 1)
        return agree * occ

    cand_lat.sort(key=lambda c: -lat_quality(c[0], c[1]))
    a, s0, score = cand_lat[0]
    for c in cand_lat[1:]:                                 # krata co pol przesla (okna, cienie) to alias:
        if abs(c[0] - 2 * a) < 0.1 * c[0] and 1.25 * lat_quality(c[0], c[1]) >= lat_quality(a, s0):
            a, s0, score = c                               # wybierz pelny rozstaw, jesli jest prawie tak dobry
    if score < cfg.min_lattice:
        out["nodes"] = direct_nodes(V, H)
        return out
    I = np.round((v_s - s0) / a).astype(int)
    inl = np.abs(v_s - s0 - I * a) < 2 * PW
    imin, imax = I[inl].min(), I[inl].max()
    # joint = REALNY styk: slupek z kraty x rygiel (dluzszy niz ~przeslo), bez styku nie ma jointa
    Lh_r = np.hypot(h4[:, 2] - h4[:, 0], h4[:, 3] - h4[:, 1])
    long_h = Lh_r >= cfg.h_min_bays * a
    lab = cv2.cvtColor(im, cv2.COLOR_BGR2LAB).astype(np.float32)
    pipe_h = np.ones(len(H), bool)
    A, B = lab[:, :, 1] - 128, lab[:, :, 2] - 128      # maska pomostow (czerwony/brazowy)
    red = cv2.morphologyEx(((A >= cfg.deck_a) & (B >= cfg.deck_b) & (np.hypot(A, B) >= cfg.deck_c) &
                            (np.degrees(np.arctan2(B, A)) <= cfg.deck_hue)).astype(np.uint8),
                           cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)) > 0
    Vl0 = V[inl] if cfg.mode == "detect" else np.vstack([V[inl], lattice_standards(Rv, M, inv, s0, a, imin, imax,
                                               h4[long_h][:, [1, 3]].min() if long_h.any() else 0.0,
                                               h4[long_h][:, [1, 3]].max() if long_h.any() else 1.0,
                                               L.shape, cfg)])
    # duble: ten sam slupek wykryty dwa razy (|ds| < 1.5 PW i zakres po t sie pokrywa) -> zostaje dluzszy.
    # Rozne slupki (np. rama boczna, odleglosc >= 1.5 PW) zostaja.
    if len(Vl0) > 1:
        e1, e2 = st(fwd(Vl0[:, :2])), st(fwd(Vl0[:, 2:]))
        vs_ = (e1[:, 0] + e2[:, 0]) / 2
        tlo, thi = np.minimum(e1[:, 1], e2[:, 1]), np.maximum(e1[:, 1], e2[:, 1])
        Lv0 = np.hypot(*(Vl0[:, 2:] - Vl0[:, :2]).T)
        keep0 = np.ones(len(Vl0), bool)
        for j in np.argsort(Lv0):                      # od najkrotszych
            for i in np.where(keep0 & (Lv0 > Lv0[j]))[0]:
                ov = min(thi[i], thi[j]) - max(tlo[i], tlo[j])
                if abs(vs_[i] - vs_[j]) < 1.5 * PW and ov >= 0.5 * (thi[j] - tlo[j]):
                    keep0[j] = False
                    break
        Vl0 = Vl0[keep0]
    if cfg.use_color and len(Vl0) >= 2:                  # wzorzec koloru rury = wykryte slupki
        cV = np.array([seg_color(v, lab) for v in Vl0])
        ref = np.median(cV, axis=0)
        dcV = np.hypot(cV[:, 1] - ref[1], cV[:, 2] - ref[2])
        tol_c = max(cfg.color_tol_c, 3 * np.median(dcV))
        cH = np.array([seg_color(h, lab) for h in H])
        pipe_h = (np.hypot(cH[:, 1] - ref[1], cH[:, 2] - ref[2]) <= tol_c) & (cH[:, 0] >= cfg.min_l)
        out["dbg"] = {"ref": ref, "tol_c": tol_c, "cH": cH, "pipe": pipe_h, "H": H, "cV": cV}
    confH = line_confidence(H, Rh, cfg.hyst_lo * np.percentile(Rh, 99.5), "h")
    Hl = H[long_h & pipe_h & (confH >= cfg.min_conf_h)]

    Vl = Vl0
    v_idx = np.zeros(0, int)
    if len(Vl0):
        e1, e2 = st(fwd(Vl0[:, :2])), st(fwd(Vl0[:, 2:]))
        Ii = np.round(((e1[:, 0] + e2[:, 0]) / 2 - s0) / a).astype(int)
        p995 = np.percentile(Rv, 99.5)
        cs = line_confidence(Vl0, Rv, cfg.hyst_lo * p995, "v")
        cw = line_confidence(Vl0, Rv, cfg.weak_thr * p995, "v")
        Lv1 = np.hypot(*(Vl0[:, 2:] - Vl0[:, :2]).T)
        keepv = np.zeros(len(Vl0), bool)
        for li in np.unique(Ii):
            m = Ii == li
            agg_s, agg_w = np.average(cs[m], weights=Lv1[m]), np.average(cw[m], weights=Lv1[m])
            if (imin <= li <= imax and agg_w >= cfg.core_weak) or (not imin <= li <= imax and agg_s >= cfg.min_conf_v):
                keepv[m] = True
        Vl = Vl0[keepv]
        v_idx = Ii[keepv]
    out["V"] = Vl
    out["H"] = H[pipe_h]                                  # tylko linie o kolorze rury
    cands = contacts(Vl, Hl, cfg.contact_ext * PW, cfg.contact_far * PW,
                     make_bridge(Rv, cfg.weak_thr * np.percentile(Rv, 99.5), "v"),
                     make_bridge(Rh, cfg.weak_thr * np.percentile(Rh, 99.5), "h"))
    if cfg.infer:                                  # opcja: wezly bez styku na kracie (zolte)
        for i in range(imin, imax + 1):
            s_ = s0 + i * a
            for k in np.where(long_h)[0]:
                sa, ta, sb, tb = h4[k]
                if abs(sb - sa) < 1e-6 or not (min(sa, sb) - 0.35 * a <= s_ <= max(sa, sb) + 0.35 * a):
                    continue
                t_ = ta + (s_ - sa) * (tb - ta) / (sb - sa)
                p = inv((M @ np.array([s_, t_]))[None, :])[0]
                cands.append((p[0], p[1], False, float(Lh_r[k])))
    out["nodes"] = suppress(cands)
    if cfg.structure and len(Vl):
        e1, e2 = st(fwd(Vl[:, :2])), st(fwd(Vl[:, 2:]))
        up = e1[:, 1] <= e2[:, 1]
        top, bot = np.where(up[:, None], e1, e2), np.where(up[:, None], e2, e1)
        v_st = np.c_[top, bot]                            # (s, t_gora, s, t_dol) dla kazdego slupka
        Rvd = cv2.dilate(Rv, np.ones((1, 5), np.uint8))
        p995v = np.percentile(Rv, 99.5)

        def col_cov(s_fn, t0, t1):                        # slaby dowod rury wzdluz pionu s = s_fn(t), t0..t1
            ts = np.arange(t0, t1, 2.0)
            if len(ts) < 3:
                return 0.0
            P = inv(np.c_[s_fn(ts), ts] @ M.T)
            ix, iy = P[:, 0].round().astype(int), P[:, 1].round().astype(int)
            ok = (ix >= 0) & (ix < Rv.shape[1]) & (iy >= 0) & (iy < Rv.shape[0])
            v = np.zeros(len(ts), bool)
            v[ok] = Rvd[iy[ok], ix[ok]] >= cfg.fill_thr * p995v
            return float(v.mean())

        def col_grid(ss_, t0, t1, thr=None):              # to samo dla wielu pionow naraz: (len(ss_),)
            ts = np.arange(t0, t1, 2.0)
            if len(ts) < 3:
                return np.zeros(len(ss_))
            SS, TT = np.meshgrid(ss_, ts, indexing="ij")
            P = inv(np.c_[SS.ravel(), TT.ravel()] @ M.T)
            ix, iy = P[:, 0].round().astype(int), P[:, 1].round().astype(int)
            ok = (ix >= 0) & (ix < Rv.shape[1]) & (iy >= 0) & (iy < Rv.shape[0])
            v = np.zeros(len(P), bool)
            v[ok] = Rvd[iy[ok], ix[ok]] >= (cfg.fill_thr if thr is None else thr) * p995v
            return v.reshape(SS.shape).mean(1)

        col_cov.grid = col_grid

        Rhd = cv2.dilate(Rh, np.ones((5, 1), np.uint8))
        p995h = np.percentile(Rh, 99.5)

        def row_ev(sa_, sb_, t_):                          # slaby dowod rury wzdluz poziomu t = t_, s: sa_..sb_
            ss_ = np.arange(sa_, sb_, 2.0)
            if len(ss_) < 3:
                return 0.0
            P = inv(np.c_[ss_, np.full_like(ss_, t_)] @ M.T)
            ix, iy = P[:, 0].round().astype(int), P[:, 1].round().astype(int)
            ok = (ix >= 0) & (ix < Rh.shape[1]) & (iy >= 0) & (iy < Rh.shape[0])
            v = np.zeros(len(ss_), bool)
            v[ok] = Rhd[iy[ok], ix[ok]] >= cfg.fill_thr * p995h
            return float(v.mean())

        sm = structure_joints(v_idx, v_st, s0, a, M, inv, red, h4, long_h & pipe_h, Rh,
                              [(c[0], c[1]) for c in cands], cfg, L.shape, col_cov, row_ev)
        if sm:
            out["nodes"], out["H"], out["decks"], out["struct"] = sm["nodes"], sm["rails"], sm["decks"], sm["info"]
            out["V"] = sm["standards"]                     # slupek tylko tam, gdzie nalezy do blokow
    if cfg.guardrails and out["nodes"]:
        nst = st(fwd(np.array([(x, y) for x, y, _ in out["nodes"]])))
        for g in guardrail_blocks(h4, long_h & pipe_h, red, s0, a, imin, imax, M, inv, nst, D_MIN):
            out["guardrails"].append(g)
    out["lattice"] = {"step": float(a), "score": float(score), "lines": int(imax - imin + 1)}
    out["_xf"] = (fwd, M, Mi, float(s0), float(a))
    out["_ev"] = {"Rh": Rh, "red": red, "inv": inv, "M": M, "lab": lab}                  # (dla inspekcji) mapa rygli i maska drewna
    return out


def _detect_best(img, cfg):
    from dataclasses import replace
    if cfg.achromatic != "auto":
        return _detect(img, cfg)
    s = 800 / max(img.shape[:2])
    lab = cv2.cvtColor(cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2LAB).astype(np.float32)
    if float(np.median(np.hypot(lab[:, :, 1] - 128, lab[:, :, 2] - 128))) <= cfg.ach_auto:
        return _detect(img, replace(cfg, achromatic="off"))
    r_off, r_on = _detect(img, replace(cfg, achromatic="off")), _detect(img, replace(cfg, achromatic="on"))
    key = lambda r: (r["struct"] is not None, sum(o for *_, o in r["nodes"]))
    if r_off["struct"] is None and r_on["struct"] is None:
        return r_on
    return r_on if key(r_on) >= key(r_off) else r_off


def detect(img, cfg=Cfg()):
    from dataclasses import replace
    out = _detect_best(img, replace(cfg, h_wide_now=(cfg.wide_h == "always")))
    if cfg.wide_h == "auto":                              # ujecie pod katem: rygle mocno nachylone
        n_ = len(out["nodes"])
        obs = sum(o for *_, o in out["nodes"])
        if out["struct"] is None or n_ == 0 or obs < 0.6 * n_:
            out2 = _detect_best(img, replace(cfg, h_wide_now=True))
            if out2["struct"] is not None and sum(o for *_, o in out2["nodes"]) > obs:
                out = out2
    out["V"] = joints_dictate_lines(out["V"], out["nodes"])   # priorytet maja jointy
    out["H"] = joints_dictate_lines(out["H"], out["nodes"])
    return out


def to_original(res):
    s = res["s"]
    return {"nodes": [(x / s, y / s, o) for x, y, o in res["nodes"]],
            "V": res["V"] / s, "H": res["H"] / s, "lattice": res["lattice"],
            "decks": res["decks"] / s, "struct": res["struct"],
            "guardrails": [dict(g, poly=g["poly"] / s) for g in res["guardrails"]]}


def draw(img, r):
    v = img.copy()
    t = max(1, int(round(max(img.shape[:2]) / 1000)))
    if r["guardrails"]:                                   # guardrail = polprzezroczysty blok
        ov = v.copy()
        for g in r["guardrails"]:
            cv2.fillPoly(ov, [g["poly"].round().astype(np.int32)], (255, 0, 200))
        v = cv2.addWeighted(ov, 0.38, v, 0.62, 0)
        for g in r["guardrails"]:
            cv2.polylines(v, [g["poly"].round().astype(np.int32)], True, (255, 0, 200), t)
    for x1, y1, x2, y2 in r["decks"]:                     # drewno: gruba pomaranczowa linia
        cv2.line(v, (int(x1), int(y1)), (int(x2), int(y2)), (0, 165, 255), 5 * t)
    for x1, y1, x2, y2 in r["H"]:                         # rygle/barierki: pogrubione niebieskie linie
        cv2.line(v, (int(x1), int(y1)), (int(x2), int(y2)), (255, 140, 0), 2 * t)
    for x1, y1, x2, y2 in r["V"]:
        cv2.line(v, (int(x1), int(y1)), (int(x2), int(y2)), (0, 0, 255), 2 * t)
    for x, y, o in r["nodes"]:
        cv2.circle(v, (int(x), int(y)), 5 * t, (0, 255, 0) if o else (0, 255, 255), 2 * t)
    return v


def run_folder(folder, out_dir, cfg=Cfg()):
    vis_dir = out_dir / "visualizations"
    vis_dir.mkdir(parents=True, exist_ok=True)
    files = list_images(folder)
    if not files:
        print(f"Brak zdjec w: {folder}")
        return
    db = {}
    for idx, f in enumerate(files, 1):
        img = load_image(f)
        if img is None:
            print(f"Nie wczytano: {f}")
            continue
        t0 = time.time()
        img, r, rot = detect_oriented(img, cfg)
        r = to_original(r)
        if rot:
            print(f"   uwaga: zdjecie bylo obrocone, wyprostowane o {rot} st.")
        save_image(vis_dir / f"v4_{f.name}", draw(img, r))
        db[f.name] = {
            "lattice": r["lattice"],
            "structure": r["struct"],
            "decks": [[round(float(c), 1) for c in d] for d in r["decks"]],
            "joints_count": len(r["nodes"]),
            "joints": [{"id": i + 1, "x": round(x, 1), "y": round(y, 1), "observed": o}
                       for i, (x, y, o) in enumerate(r["nodes"])],
            "guardrails": [{"bay": g["bay"], "level": g["level"], "rails": g["rails"],
                            "polygon": [[round(float(x), 1), round(float(y), 1)] for x, y in g["poly"]]}
                           for g in r["guardrails"]],
            "standards": [[round(float(c), 1) for c in s] for s in r["V"]],
            "ledgers": [[round(float(c), 1) for c in s] for s in r["H"]],
        }
        print(f"[{idx}/{len(files)}] {f.name}: {len(r['nodes'])} wezlow "
              f"({sum(not n[2] for n in r['nodes'])} uzupelnionych), {len(r['V'])} slupkow, "
              f"{len(r['H'])} ryglow, {len(r['decks'])} drewno, struktura={'tak' if r['struct'] else 'NIE'}, krata={'tak' if r['lattice'] else 'NIE'}, {time.time() - t0:.1f}s")
    with open(out_dir / "scaffolding_v4_database.json", "w", encoding="utf-8") as fh:
        json.dump(db, fh, indent=2, ensure_ascii=False)
    print(f"Gotowe: {out_dir}")


LEVELS = {"lekka": (3, 5, 70), "srednia": (7, 15, 30), "silna": (11, 25, 15)}


def robust(folder, n):
    """Stabilnosc: F1 miedzy wezlami z oryginalu i z pogorszonej kopii (bez etykiet)."""
    imgs = [load_image(f) for f in list_images(folder)[:n]]
    imgs = [i for i in imgs if i is not None]
    base = [to_original(detect(i)) for i in imgs]
    for name, p in LEVELS.items():
        f1s = []
        for img, b in zip(imgs, base):
            c = to_original(detect(degrade(img, *p)))
            a_ = np.array([(x, y) for x, y, _ in b["nodes"]]).reshape(-1, 2)
            c_ = np.array([(x, y) for x, y, _ in c["nodes"]]).reshape(-1, 2)
            f1s.append(f1_match(a_, c_, 0.015 * max(img.shape[:2])))
        print(f"degradacja {name}: sredni F1 stabilnosci = {np.mean(f1s):.3f}  {np.round(f1s, 2).tolist()}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", nargs="?", default="run", choices=["run", "robust"])
    ap.add_argument("--input", default=str(PROJECT_ROOT / "images2"))
    ap.add_argument("--output", default=str(PROJECT_ROOT / "wyniki_v4"))
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--blocks", action="store_true", help="eksperymentalne: bloki guardrail")
    a = ap.parse_args()
    print(f"scaffold_v4 {VERSION}")
    print(f"Zdjecia: {a.input}")
    if a.mode == "robust":
        robust(a.input, a.n)
    else:
        run_folder(a.input, Path(a.output), Cfg(guardrails=a.blocks))


if __name__ == "__main__":
    main()
