# ScaffoldFind
## Spis treści

1. [Opis projektu](#opis-projektu)
2. [Analiza folderu ze zdjęciami (PC)](#analiza-folderu-ze-zdjęciami-pc)
   - [Format pliku JSON](#format-pliku-json)
3. [Uruchomienie aplikacji Android](#uruchomienie-aplikacji-android)
4. [Opis metody](#opis-metody)
   - [Potok przetwarzania (10 kroków)](#potok-przetwarzania-10-kroków)
   - [Parametry](#parametry)
5. [Method](#method)
   - [Pipeline (10 steps)](#pipeline-10-steps)
   - [Parameters](#parameters)

## Opis projektu

**ScaffoldFind** to system do identyfikacji wybranych nieprawidłowości rusztowań budowlanych na podstawie
pojedynczego zdjęcia elewacji. Powstał w ramach pracy inżynierskiej „Identyfikacja wybranych
nieprawidłowości rusztowań budowlanych” (Politechnika Wrocławska).

System składa się z dwóch części:

1. **Model detekcji** (`main.py`) – klasyczny algorytm przetwarzania obrazu, bez sieci neuronowych.
   Odnajduje słupki, barierki, pomosty i węzły rusztowania, a z nich odtwarza siatkę przęseł i poziomów.
2. **Moduł inspekcji** (`inspekcja.py`) – na podstawie wykrytej struktury sprawdza każde pole
   (przęsło × poziom) i zgłasza dwa rodzaje braków: **brak barierki** oraz **brak deski krawężnikowej**.

Oba moduły działają na komputerze (`analizuj_folder.py` – analiza całego folderu, wynik JSON dla każdego
zdjęcia) oraz w aplikacji na Androida, która działa w pełni offline (Chaquopy).

Kod w tym repozytorium jest zamrożony w wersji użytej w pracy.

## Analiza folderu ze zdjęciami (PC)

Wymagania: Python 3.9 oraz pakiety z pliku `requirements.txt`:

```
pip install -r requirements.txt
```

Analiza wszystkich zdjęć z folderu:

```
python analizuj_folder.py --wejscie zdjecia/ --wyjscie wyniki/
```

Dla każdego zdjęcia wejściowego zapisywany jest osobny wynik:

```
zdjecia/budynek01.jpg  →  wyniki/budynek01.json   (wynik detekcji i inspekcji)
                          wyniki/budynek01.jpg    (zdjęcie z naniesionym wynikiem)
```

Dodatkowo powstaje plik `wyniki/podsumowanie.csv`, w którym każde zdjęcie ma jeden wiersz.

Opcje:
- `--tryb zgodny`: inspekcja w trybie zgodnym zamiast domyślnego trybu ścisłego;
- `--bez-obrazow`: zapisywane są tylko pliki JSON.

Pliki `scaffold_v4.py` i `inspekcja.py` muszą leżeć w tym samym folderze co skrypt.

### Format pliku JSON

Wszystkie współrzędne są podane w pikselach zdjęcia wejściowego, po uwzględnieniu orientacji zapisanej w EXIF.

| Pole | Znaczenie |
|---|---|
| `zdjecie`, `rozmiar`, `obrot` | nazwa pliku, `[szerokość, wysokość]`, obrót zastosowany dla zdjęcia zrobionego bokiem (0/90/270) |
| `wersja_modelu`, `tryb_inspekcji` | wersja modelu i tryb inspekcji |
| `struktura` | `true`, jeśli wykryto strukturę rusztowania; w przeciwnym razie inspekcja nie jest wykonywana |
| `liczba_poziomow` | liczba wykrytych poziomów (pomostów) |
| `wezly` | węzły: `x`, `y`, `zaobserwowany` (`true` – widoczny styk, `false` – węzeł wywnioskowany) |
| `slupki`, `barierki`, `pomosty` | słupki, barierki i pomosty jako odcinki `[x1, y1, x2, y2]` |
| `inspekcja.braki` | brakujące elementy (opis pól niżej) |
| `czas_s` | czas analizy w sekundach |

Każdy brak w `inspekcja.braki` ma pola:
- `typ`: `BRAK BARIERKI` albo `BRAK DESKI OCHRONNEJ`;
- `rzad`: `glowna` albo `posrednia`;
- `poziom`, `przeslo`: numerowane od dołu i od lewej;
- `linia`;
- `w_bloku`.

## Uruchomienie aplikacji (Android)
   
Aplikacja ScaffoldFind uruchamia kod detekcji i inspekcji w Pythonie bezpośrednio na telefonie,
za pomocą wtyczki [Chaquopy](https://chaquo.com/chaquopy/). Nie potrzebuje serwera ani internetu.

> **Uwaga:** Chaquopy 16.1 nie działa z Gradle 9 / AGP 9 (błąd
> `Unable to load class 'org.gradle.util.VersionNumber'`). **Nie aktualizuj** Gradle, AGP ani
> bibliotek AndroidX, nawet jeśli Android Studio to proponuje.

### Wymagania

| Składnik | Wersja |
|---|---|
| Android Studio | dowolna wspierająca AGP 8.13 |
| Android Gradle Plugin (AGP) | 8.13 |
| Gradle (wrapper) | 8.13 |
| Chaquopy | 16.1 |
| Python w aplikacji | 3.9 |
| JDK / JVM target | 11 |
| compileSdk | 36 |
| `androidx.core:core-ktx` | 1.17.0 (nowsze wymagają AGP 9) |

Na komputerze, na którym budujesz projekt, musi być zainstalowany **Python 3.9**. Chaquopy używa
go podczas budowania do instalacji pakietów (`buildPython`).

### Kroki

1. Sklonuj repozytorium i otwórz folder aplikacji w Android Studio (**File → Open**).
2. Jeśli Android Studio zgłosi brak SDK, wskaż jego ścieżkę. Plik `local.properties` utworzy się
   automatycznie.
3. Poczekaj na synchronizację Gradle (**Sync Project with Gradle Files**). Za pierwszym razem
   Chaquopy pobiera Pythona i pakiety (`numpy`, `opencv-python`), więc może to potrwać kilka minut.
4. Podłącz telefon z Androidem (włączone debugowanie USB) albo uruchom emulator z architekturą
   `arm64-v8a` lub `x86_64`.
5. Uruchom aplikację przyciskiem **Run ▶**.

Kod Pythona znajduje się w `app/src/main/python/`:
- `scaffold_v4.py` – model detekcji elementów rusztowania,
- `inspekcja.py` – system inspekcji (braki barierek i desek krawężnikowych),
- `silnik.py` – punkt wejścia wywoływany z Kotlina (`analizuj(sciezka_zdjecia, sciezka_wyniku)`).

### Najczęstsze problemy

| Błąd | Rozwiązanie |
|---|---|
| `Unable to load class 'org.gradle.util.VersionNumber'` | Gradle lub AGP zostały zaktualizowane do wersji 9. Przywróć Gradle 8.13 w `gradle/wrapper/gradle-wrapper.properties` i AGP 8.13 w `gradle/libs.versions.toml`. |
| `Verification of Gradle distribution failed` | Usuń linię `distributionSha256Sum` z `gradle-wrapper.properties` albo wpisz sumę kontrolną zgodną z wersją z `distributionUrl`. |
| `Dependency ... requires compileSdk 37` / `requires AGP 9.1` | Biblioteka AndroidX została zaktualizowana. Cofnij `coreKtx` do `1.17.0` (oraz ewentualnie activity / lifecycle / Compose BOM do wersji sprzed aktualizacji). |
| `Inconsistent JVM-target compatibility (11) and (21)` | W `app/build.gradle.kts` ustaw `kotlin { compilerOptions { jvmTarget.set(JvmTarget.JVM_11) } }`, tak samo jak `compileOptions` w bloku `android`. |
| Chaquopy nie znajduje Pythona | Zainstaluj Python 3.9 i dodaj go do `PATH` albo wskaż go w `chaquopy { defaultConfig { buildPython("ścieżka/do/python3.9") } }`. |

## Opis metody

### Oznaczenia

- $S = 1600$ px – długość dłuższego boku obrazu po przeskalowaniu,
- $P_W = 0{,}0045\,S \approx 7{,}2$ px – przybliżona szerokość rury na obrazie; od niej zależą wszystkie tolerancje,
- $L, a, b$ – kanały przestrzeni barw CIELAB (OpenCV, zakres 0–255); $a^{\ast} = a - 128$, $b^{\ast} = b - 128$,
- $p_{99,5}$ – 99,5. percentyl odpowiedzi filtra na danym obrazie.

### Potok przetwarzania (10 kroków)

**1. Wczytanie i orientacja.** Obraz jest obracany zgodnie ze znacznikiem EXIF i skalowany tak, aby dłuższy
bok miał $S$ pikseli. Orientację sprawdza się po deskach pomostów, które zawsze są poziome: na kopii
800 px zlicza się cienkie pasy w kolorze drewna. Jeśli pasów pionowych $N_V$ jest wyraźnie więcej niż
poziomych $N_H$, obraz jest obracany o 90°:

```math
N_V > 2\,N_H \quad \text{oraz} \quad N_V > 500
```

**2. Przygotowanie kanału jasności.** Rury rusztowania są ocynkowane, czyli prawie bezbarwne. Gdy tło jest
mocno kolorowe (mediana chromy $> 15$), zamiast samej jasności używana jest mapa achromatyczna, która
wygasza kolorowe piksele:

```math
C = \sqrt{(a^{\ast})^2 + (b^{\ast})^2}
```

```math
A = L \cdot \max\left(0,\; 1 - \frac{C}{18}\right)
```

Następnie stosowana jest lokalna normalizacja kontrastu, która wyrównuje rury w cieniu i na jasnej ścianie.
$G_\sigma$ oznacza rozmycie Gaussa o odchyleniu $\sigma$, a $I$ kanał wejściowy:

```math
D = I - G_{10} \ast I
```

```math
\sigma_{\mathrm{lok}} = \sqrt{G_{25} \ast D^2}
```

```math
N = \frac{D}{\max\left(\sigma_{\mathrm{lok}},\; 0{,}35 \cdot \mathrm{med}(\sigma_{\mathrm{lok}})\right)}
```

Dolne ograniczenie $0{,}35 \cdot \mathrm{med}$ zapobiega wzmacnianiu szumu w płaskich obszarach (np. niebo).

**3. Filtry kierunkowe.** Rury mają postać jasnych lub ciemnych wąskich pasów (grzbietów). Obraz $N$ jest
filtrowany zestawem jąder liniowych o profilu „kapelusza meksykańskiego” w poprzek linii, dla kątów
76°–104° (słupki) i −10°–10° (rygle), co 2°, przy dwóch szerokościach $\sigma = 1{,}5$ i $2{,}4$.
Odpowiedź w punkcie to maksimum po kierunkach:

```math
R(x, y) = \max_{\theta}\, \left| K_\theta \ast N \right|(x, y)
```

**4. Progowanie z histerezą i odcinki.** Piksele z $R \geq 0{,}45\,p_{99,5}$ są pewne, a piksele z
$R \geq 0{,}22\,p_{99,5}$ są przyjmowane tylko wtedy, gdy łączą się z pewnymi. Z otrzymanej maski
wyznaczane są odcinki pionowe i poziome, a odcinki współliniowe są scalane.

**5. Punkty zbiegu i rektyfikacja.** Algorytm RANSAC (400 iteracji) wyznacza punkt zbiegu słupków i punkt
zbiegu rygli. Na ich podstawie obraz jest prostowany do układu $(s, t)$, w którym słupki są pionowe,
a rygle poziome. Dalsze kroki działają w tym układzie.

**6. Pomosty.** Deski pomostów rozpoznawane są po kolorze drewna:

```math
a^{\ast} \geq 7, \qquad b^{\ast} \geq -10, \qquad C \geq 9, \qquad \mathrm{atan2}(b^{\ast}, a^{\ast}) \leq 50^{\circ}
```

Pomost to poziomy pas takiego koloru o grubości $\leq 0{,}05\,S$, próbkowany na liniach 35% i 65%
szerokości przęsła (dopuszczalna luka 32 px). Pasy na zbliżonej wysokości ($\pm 0{,}03\,S$) obejmujące
co najmniej 2 przęsła tworzą jeden poziom.

**7. Krata słupków.** Spośród kandydatów na słupki wybierany jest ciąg o możliwie regularnym rozstawie
(programowanie dynamiczne). Waga kandydata $i$ zależy od jego siły $q_i$ i liczby poziomów $x_i$, przez
które przechodzi ($K$ – liczba poziomów):

```math
w_i = 0{,}6\,\frac{q_i}{q_{\max}} + 1{,}2\,\frac{x_i}{K} - 1
```

Maksymalizowana jest funkcja

```math
J = \sum_i w_i \;-\; 2 \sum_j \Delta_j
```

gdzie $\Delta_j$ to względna zmiana szerokości sąsiednich przęseł. Zmiana większa niż 0,45 jest niedozwolona,
za pominięcie słupka (podwójne przęsło) dodawana jest kara 0,8, a przęsła węższe niż 0,6 lub szersze niż 1,5
typowej szerokości są odrzucane.

**8. Barierki.** Nad każdym pomostem szukane są dwie barierki w oknach wynikających z normy (0,5 m i 1,0 m
nad deską przy poziomie 2 m):

```math
t_{\mathrm{barierka}} = t_{\mathrm{pomost}} - r \cdot h_{\mathrm{poz}}, \qquad r \in \{0{,}25;\; 0{,}50\}, \qquad \text{okno } \pm 0{,}12\,h_{\mathrm{poz}}
```

Barierka jest przyjęta w przęśle, gdy dowód rury pokrywa co najmniej 50% jego szerokości (w przedziale
0,1–0,9 przęsła, w pasie $\pm P_W$).

**9. Węzły i bloki.** Węzeł powstaje w miejscu styku słupka z barierką lub pomostem (tolerancja
$1{,}5\,P_W$). Węzły widoczne na obrazie oznaczane są jako **zaobserwowane**, a uzupełnione z regularności
struktury jako **wywnioskowane**. Dwa węzły nie mogą leżeć bliżej niż $d_{\min} = 3\,P_W$; z dwóch bliskich
pozostaje węzeł zaobserwowany. Kompletne pole (pomost i dwie barierki nad nim w jednym przęśle) tworzy
**blok**. Bloki muszą się powtarzać: gdy w rzędzie jest ich najwięcej $n_{\max} \geq 3$, przyjmowane są tylko
rzędy z co najmniej $\max(2,\; 0{,}3\,n_{\max})$ blokami.

**10. Kontrola wyniku.** Jeśli mniej niż 60% węzłów jest zaobserwowanych, analiza jest powtarzana
z szerszym zakresem kątów rygli (zdjęcia robione pod kątem). Gdy struktury nie da się odtworzyć, model
przechodzi w tryb awaryjny i zwraca tylko wykryte przecięcia rur, bez inspekcji.

### Parametry

| Parametr | Wartość | Jednostka |
|---|---|---|
| dłuższy bok obrazu | 1600 | px ($S$) |
| szerokość rury | 0,0045 | $S$ ($P_W \approx 7{,}2$ px) |
| tolerancja styku słupek–rygiel | 1,5 | $P_W$ |
| minimalna odległość węzłów | 3 | $P_W$ |
| pas sprawdzania barierki | ±1 | $P_W$ |
| maks. grubość pasa deski | 0,05 | $S$ |
| grupowanie pasów desek w poziom | 0,03 | $S$ |
| kąty filtrów: słupki / rygle | 76–104 / −10–10, co 2 | ° |
| szerokość filtra | 1,5; 2,4 | px |
| progi histerezy | 0,22 / 0,45 | $p_{99,5}$ |
| okna barierek | 0,25 i 0,50 (±0,12) | $h_{\mathrm{poz}}$ |
| maks. zmiana szerokości przęsła | 0,45 | – |
| dopuszczalne przęsło | 0,6–1,5 | typowa szerokość |
| próg ponownej analizy | 60 | % węzłów zaobserwowanych |

### Reguły inspekcji

Inspekcja dzieli prostokąt obejmujący wykryte bloki na pola (przęsło × poziom). Dla każdego pola model
detekcji zapisuje, czy pole jest blokiem, pokrycie pomostu dowodem koloru (`deck_ev`) oraz pokrycie każdej z dwóch barierek
dowodem rury (`rails_ev`). Domyślny jest **tryb ścisły**: element narysowany przez model, ale bez
wystarczającego dowodu w obrazie, jest zgłaszany jako brak.

```text
dla każdego poziomu:
    poziom_pewny = (co najmniej 50% pól ma deck_ev >= 0.5)

    dla każdego pola (przęsło, poziom):
        # pomost
        jeśli poziom_pewny:  deska_widoczna = deck_ev >= 0.5
        w przeciwnym razie:  deska_widoczna = pomost wykryty przez model

        jeśli nie deska_widoczna:
            zgłoś BRAK DESKI OCHRONNEJ (poziom, przęsło)

        # barierki (główna i pośrednia)
        dla każdej barierki j z c = rails_ev[j]:
            mediana = mediana rails_ev[j] w pozostałych polach poziomu
            barierka_widoczna = c >= 0.5 i nie (c < 0.8 i mediana >= 0.95)
            jeśli nie barierka_widoczna:
                zgłoś BRAK BARIERKI (rząd j, poziom, przęsło)

wynik = "OK" jeśli brak zgłoszeń, w przeciwnym razie "NIEPRAWIDŁOWOŚCI"
```

Warunek z medianą wychwytuje barierkę wyraźnie słabszą niż pozostałe na tym samym poziomie: jeśli
w sąsiednich przęsłach barierka jest widoczna prawie na całej długości, pokrycie poniżej 80% oznacza
najpewniej brak. Element zgłoszony jako brak jest usuwany z rysunku detekcji i oznaczany linią
przerywaną (magenta – barierka, cyjan – deska).

W **trybie zgodnym** (`--tryb zgodny`) liczy się to, co narysował model detekcji, łącznie z elementami
uzupełnionymi w miejscach zasłoniętych. Braki są zgłaszane w polach, które nie są blokami, oraz w bloku
z pomostem i tylko jedną barierką.

## Method

The system has two parts: a **classical detection model** (no neural networks, no training data)
that finds standards, guardrails, decks and joints, and an **inspection module** that uses the
detection output to report missing guardrails and toe boards. All distances are expressed relative
to the normalised image size $S$ or the pipe width $P_W$:

$$S = 1600\ \text{px (longer image side after scaling)}, \qquad P_W = 0.0045\,S \approx 7.2\ \text{px}$$

$P_W$ corresponds to a 48.3 mm scaffold tube (≈ 6.7 mm per pixel), so all tolerances scale with
the image.

### Pipeline (10 steps)

1. **Normalisation and orientation.** The image is rotated according to EXIF and scaled so that
   its longer side equals $S$. If EXIF is missing, the orientation is estimated from the wooden
   decks (a decks-only colour mask is opened with long horizontal and vertical kernels on an
   800 px copy). The image is rotated by 90° when
   $N_V > 2N_H$ and $N_V > 500$, where $N_V, N_H$ are pixel counts of vertical and horizontal
   wood strips. If both variants are plausible, the one with a structure and more observed joints wins.

2. **Pre-processing.** The image is converted to CIELAB. Chroma is
   $C = \sqrt{a'^2 + b'^2}$, with $a' = a - 128$, $b' = b - 128$.
   On colourful backgrounds (median $C > 15$) pipes are searched on an *achromatic* lightness map,
   which suppresses coloured walls, sky and vegetation (galvanised pipes have no colour):
   $$L_{ach} = L \cdot \max\left(0,\ 1 - \frac{C}{18}\right)$$
   Lightness is denoised (non-local means) and locally contrast-normalised:
  ```math
   d = L - G_\sigma \ast L, \qquad \sigma_d = \sqrt{G_\sigma \ast d^2}, \qquad
   \hat{L} = \frac{d}{\max\left(\sigma_d,\ 0.35\,\mathrm{median}(\sigma_d)\right)}
   ```

3. **Oriented ridge filters and segment extraction.** Elongated line templates are applied at
   orientations 76°–104° (vertical response $R_V$) and −10°–10° (horizontal response $R_H$),
   in 2° steps and at two transverse widths. The filter responds to both bright and dark pipes.
   Responses are thinned with non-maximum suppression, thresholded with hysteresis
   (0.22 / 0.45 of the 99.5th percentile), linked into segments and fitted with a robust
   (Huber) line.

4. **Vanishing points and rectification.** Vertical and horizontal segments are grouped with
   RANSAC into vanishing points. The number of iterations follows from
   $$1 - (1 - w^2)^N \ge 0.99 \ \Rightarrow\ N = 400 \text{ is enough for an inlier fraction } w \ge 0.107$$
   (segments are sampled with probability proportional to length). An affine rectification maps
   the image to façade coordinates $(s, t)$, in which standards are vertical and ledgers horizontal.

5. **Standard lattice and segment filtering.** Long vertical segments (≥ 0.2 of the image side)
   define a regular lattice of standard positions (spacing and phase). Horizontal segments are kept
   only if they have the pipe colour, span at least 0.9 of a bay and touch standards
   (real contact ≤ 1.5 $P_W$, or ≤ 4.5 $P_W$ when a pipe trace continues).

6. **Deck detection.** Decks define the levels. A pixel is wood if all four conditions hold (CIELAB, $a' = a - 128$, $b' = b - 128$):
   - $a' \geq 7$ (reddish),
   - $b' \geq -10$ (not blue, rejects sky),
   - $C \geq 9$ (saturated enough),
   - hue $h = \mathrm{atan2}(b', a') \leq 50°$ (red–brown, rejects yellow and orange).
   
   In every bay the mask is sampled along two vertical lines (35 % and 65 % of the bay width).
   Continuous wood strips no thicker than $0.05\,S$ are deck candidates. Candidates at similar
   height (tolerance $0.03\,S$) in at least two bays form a deck $D_k$. A deck is confirmed only
   if guardrails are found above it (see step 7). The level height is $H_\ell$.

7. **Guardrail heights.** For each horizontal segment at height $t_r$ above deck $D_k$
   $$\varphi = \frac{D_k - t_r}{H_\ell}$$
   is computed. Segments with $\varphi$ within $\pm 0.12$ of the priors $f_1 = 0.25$ (mid-rail)
   and $f_2 = 0.50$ (top rail) define the rail rows. The expected rail height on level $k$ is
   $$t_{k,j} = D_k - f_j\,G_k$$
   where $G_k$ is the distance to the next deck (or $H_\ell$ if irregular); the exact row is
   searched within ±8 % of the level height.

8. **Standard selection.** Candidates are tracked from level to level (shift ≤ $P_W$ per level).
   Each candidate $i$ gets a weight from its strength $q_i$ and the number of decks it crosses $x_i$
   (out of $K$):
   $$w_i = 0.6\,\frac{q_i}{q_{max}} + 1.2\,\frac{x_i}{K} - 1$$
   The final chain of standards maximises
   $$J = \sum_i w_i - \lambda \sum_n \Delta_n, \qquad \Delta_n = \left|\frac{g_n}{g_{n-1}} - 1\right|,
     \qquad \lambda = 2$$
   where $g_n$ is the bay width. A change of more than 45 % between neighbouring bays is not
   allowed, a bay exactly twice as wide is allowed with an extra penalty of 0.8. Window frames,
   gutters and back-frame pipes are rejected because they do not cross all decks in the bay rhythm.

9. **Blocks and joints.** A bay on a level becomes a *block* when the block rules hold (see
   pseudocode). Each block is drawn complete: two rails from standard to standard, a deck and four
   joints. A joint is **observed** (green) if a real rail–standard contact is visible, otherwise
   **inferred** (yellow). Joints closer than $d_{min} = 3P_W$ are merged (observed wins).
   *Variants:* if fewer than 60 % of joints are observed, the run is repeated with a wide
   ledger angle range (±36°); if no deck is confirmed, a fallback mode returns only real contacts.

10. **Inspection.** The rectangle spanned by all blocks is divided into fields (bay × level).
    For each field the detection model stores whether a block exists ($b$), whether a deck is
    present ($d$) and whether each rail row is present ($r_j$), plus the evidence values
    $e_D$ (fraction of the bay with deck colour) and $c_j$ (fraction of the bay with pipe evidence
    at rail height $j$). Missing elements are drawn as dashed lines at the heights of the same level:
    magenta for a missing guardrail, cyan for a missing toe board.

### Parameters

| Parameter | Value | At $S = 1600$ |
|---|---|---|
| Normalised image size | $S$ | 1600 px |
| Pipe width | $0.0045\,S = P_W$ | 7.2 px |
| Real contact (rail–standard) | $1.5\,P_W$ | 10.8 px |
| Extended contact (pipe trace continues) | $4.5\,P_W$ | 32.4 px |
| Minimum joint distance $d_{min}$ | $3\,P_W$ | 21.6 px |
| Rail-row search tolerance (inspection) | $\pm P_W$ | ±7.2 px |
| Deck max. thickness | $0.05\,S$ | 80 px |
| Deck height grouping tolerance | $0.03\,S$ | 48 px |
| Deck max. gap along the strip | $0.02\,S$ | 32 px |
| Long vertical segment (lattice) | $0.2 \times$ longer side | 320 px |
| Max. gap bridged along a standard | $0.025\,S$ | 40 px |
| Vanishing point tolerance (vertical / horizontal) | 2° / 3° | – |
| Filter orientations (vertical / horizontal) | 76°–104° / −10°–10°, step 2° | – |
| Transverse filter width $\sigma$ | 1.5 and 2.4 px | ≈ 0.2 and 0.33 $P_W$ |
| Hysteresis thresholds | 0.22 / 0.45 × p99.5 of response | – |
| Weak pipe evidence | 0.30 × p99.5 | – |
| RANSAC iterations | 400 | – |
| Achromatic map: chroma saturation / auto threshold | 18 / 15 | – |
| Local normalisation floor | 0.35 × median($\sigma_d$) | – |
| Deck colour: $a'$, $b'$, $C$, hue | ≥ 7, ≥ −10, ≥ 9, ≤ 50° | – |
| Minimum pipe lightness $L$ | 70 (0–255) | – |
| Rail priors $f_1$, $f_2$ / window | 0.25, 0.50 / ±0.12 of $H_\ell$ | – |
| Rail span (ledger filter) | ≥ 0.9 bay | – |
| Bay width limits | 0.6–1.5 × typical bay | – |
| Max. width change between bays | 45 % | – |
| Chain penalty $\lambda$ | 2.0 | – |
| Wide-angle rerun trigger | < 60 % observed joints | – |
| Inspection: deck evidence $e_D$ | ≥ 0.5 of bay | – |
| Inspection: rail evidence $c_j$ | ≥ 0.5 of bay (0.1–0.9 of width) | – |
| Inspection (strict): relative rail test | $c_j < 0.8$ while level median ≥ 0.95 | – |
| Stability test matching radius | 0.015 × longer side | 24 px |

### Block rules (detection)

```python
for level in levels:
    for bay in bays:                                   # pair of neighbouring standards
        if (deck_under(bay, level)                     # deck range or wood colour >= 1/2 bay
                and standards_near(bay, level)         # both standards visible near this level
                and rail_visible(bay, level)           # pipe evidence >= 1/2 bay at one rail height
                and repeats(bay)):                     # see below
            draw_block(bay, level)                     # deck + 2 rails + 4 joints
            for joint in rail_ends(bay, level):
                joint.observed = (real_contact(joint, 3 * P_W)
                                  or (standard_visible(joint) and rail_visible_at(joint)))

# repetitiveness: if some bay has blocks on >= 3 levels (n_max),
# every bay needs blocks on >= max(2, 0.3 * n_max) levels, otherwise its blocks are dropped
merge_joints(min_dist=3 * P_W)                         # observed joint wins
drop_lines_without_joints()
```

### Inspection rules

```python
for field in grid:                                     # field = (level k, bay n)
    deck_ok = deck_seen(field)
    rails_ok = [rail_seen(field, j) for j in (1, 2)]   # 1 = mid-rail, 2 = top rail

    if field.block:
        if strict:                                     # default mode
            if not deck_ok:
                report("MISSING TOE BOARD", field, in_block=True)
            for j in (1, 2):
                if not rails_ok[j]:
                    report("MISSING GUARDRAIL", field, rail=j, in_block=True)
        else:                                          # compatible mode: trust the detection
            if field.deck and sum(field.rails) == 1:
                report("MISSING GUARDRAIL", field, rail=missing_row(field), in_block=True)
        continue

    # field inside the scaffold rectangle but without a block
    if deck_ok: draw_present(deck)
    else:       report("MISSING TOE BOARD", field)
    for j in (1, 2):
        if rails_ok[j]: draw_present(rail j)
        else:           report("MISSING GUARDRAIL", field, rail=j)
    # nothing detected at all -> "cut-out block": toe board and both rails reported


def deck_seen(field):                                  # strict mode
    level = fields_on_same_level(field)
    if share(f.e_D >= 0.5 for f in level) < 0.5:       # deck colour unreliable on this level
        return field.deck                              # fall back to the detection result
    return field.e_D >= 0.5

def rail_seen(field, j):                               # strict mode
    c = field.c[j]
    others = [f.c[j] for f in fields_on_same_level(field) if f is not field]
    return c >= 0.5 and not (c < 0.8 and median(others) >= 0.95)
```

In-block defects are drawn by first restoring the original pixels under the line the detection
model had drawn, so a field is never shown as both present and missing.
