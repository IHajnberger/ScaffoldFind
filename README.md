# ScaffoldFind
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
   automatycznie i nie powinien trafiać do repozytorium.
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
