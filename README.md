# H5-ARKATH-PROJECTS

Katalog projektów Heroes V dla ARKATH: wersje, pliki i sumy SHA-256 do weryfikacji instalacji.

ARKATH pobierze stąd `projects.json` i porówna sumy z plikami w folderze gry, żeby rozpoznać już zainstalowany projekt bez ponownego pobierania. W repozytorium nie ma plików gry.

## Dodawanie nowej wersji

1. Wejdź w **Actions → Dodaj wersję projektu → Run workflow**.
2. Podaj projekt, wersję, język i bezpośredni adres paczki (np. pliku z GitHub Releases).
3. Po około minucie nowy wpis jest w `projects.json`. Gdy coś się nie zgadza, katalog zostaje bez zmian, a powód jest w logu.

Obsługiwane paczki: ZIP, 7z oraz pojedyncze pliki H5M, H5U i PAK. Paczkę z dysku można dodać lokalnie (Python 3.11+): `python tools/catalog.py add --help`.

## Format `projects.json`

- `schemaVersion`: wersja formatu, teraz 1.
- `projects[]`: `id`, `name` i `versions[]`, od najnowszej.
- `versions[]`: `version`, `language` (`PL`, `ENG`, `MULTI`), `package` (paczka do pobrania albo `null`) i `files[]`.
- `files[]`: `role`, `required`, `name`, `size`, `sha256`.

| `role` | Co to jest | `required` przy dodawaniu z paczki |
|---|---|---|
| `map` | mapa H5M | tak |
| `mod` | H5U albo PAK | tak |
| `exe` | EXE gry | tak |
| `tool` | dodatek, np. Skillwheel | nie |
| `changelog` | lista zmian (HTML, PDF albo TXT z „changelog” w nazwie) | nie |

Plik rozpoznaje się po `sha256`, a nie po nazwie. Wersję wyznacza komplet wymaganych plików: Arena 3.2.5 ENG i 3.2.6 PL mają ten sam `Arena3.exe`, różni je mapa. Dlatego dwie wersje nie mogą mieć identycznego kompletu.
