# ocrlookup

[English](README.md) | **Polski**

Podpowiadacz odpowiedzi na macOS. Wciskasz skrót klawiszowy i zaznaczasz myszką fragment ekranu, na przykład pytanie z quizu. Program rozpoznaje tekst (OCR), szuka najbliższego pytania w Twojej lokalnej bazie i pokazuje odpowiedź w małej, półprzezroczystej nakładce w prawym dolnym rogu ekranu.

- OCR działa offline, przez wbudowane w macOS Apple Vision (polski i angielski).
- Wyszukiwanie jest rozmyte: działa, gdy zaznaczysz tylko kawałek pytania, gdy OCR zrobi błędy albo gdy zaznaczysz pytanie razem z odpowiedziami.
- Nakładka nie zabiera fokusu, przepuszcza kliknięcia i znika sama po kilku sekundach.
- Pytania typu „dopasuj” pokazują się jako kolorowe pary `lewa → prawa`.

Baza pytań **nie jest częścią repozytorium**. Tworzysz ją sam w katalogu `db/` (opis niżej).

## Wymagania

- macOS (testowane na macOS 26)
- Python 3.10+ (`python3`)

## Instalacja

```sh
git clone https://github.com/fkandefer/ocr-lookup.git
cd ocr-lookup
./setup.sh
```

`setup.sh` tworzy środowisko `.venv`, instaluje zależności (`pyobjc`: Cocoa, Quartz, Vision) i zakłada pusty katalog `db/`.

## Jak to działa

1. `screencapture -i` (systemowy celownik macOS) robi zrzut zaznaczonego obszaru. Esc anuluje.
2. Apple Vision (`VNRecognizeTextRequest`) rozpoznaje tekst na zrzucie.
3. Rozpoznany tekst jest porównywany z każdym pytaniem z `db/*.json`. Ocena łączy podobieństwo ciągów (`difflib`) z pokryciem słów. Wynik poniżej 45% jest odrzucany (`MIN_SCORE` w `ocrlookup.py`).
4. Najlepsza odpowiedź trafia do terminala, do nakładki (`overlay.py`, AppKit) i opcjonalnie do schowka.

## Komendy

```sh
./ocrlookup snap                    # zaznacz obszar ekranu, wynik w terminalu
./ocrlookup snap --gui --clip       # wynik w nakładce w rogu + odpowiedź w schowku
./ocrlookup text "fragment pytania" # szukanie bez OCR
./ocrlookup image zrzut.png         # OCR z pliku
./ocrlookup add                     # dodaj wpis interaktywnie (db/my_entries.json)
./ocrlookup import plik.json        # skopiuj plik z pytaniami do db/
./ocrlookup list                    # wypisz wszystkie wpisy
./ocrlookup learn                   # tryb nauki z pytań w study/
```

Opcje:

| opcja | znaczenie |
|---|---|
| `--gui` | wynik w nakładce w rogu ekranu |
| `--corner br\|bl\|tr\|tl` | róg ekranu (domyślnie `br`, prawy dolny) |
| `--seconds 6` | jak długo nakładka jest widoczna |
| `--opacity 0.75` | przezroczystość nakładki (0.1–1) |
| `--dialog` | zamiast nakładki klasyczne okienko z pełnym pytaniem i wyjaśnieniem |
| `--clip` | skopiuj odpowiedź do schowka |
| `--quiet` | nie wypisuj rozpoznanego tekstu |
| `--keep` | nie usuwaj zrzutu ekranu |
| `--langs pl-PL,en-US` | języki OCR (podaj przed komendą) |

## Dodawanie własnej bazy

Każdy plik `db/*.json` jest wczytywany automatycznie. Inny katalog wskażesz zmienną `OCRLOOKUP_DB=/ścieżka`. W jednym pliku możesz mieszać typy pytań.

**Pytania testowe** (`answer` to indeksy poprawnych opcji, liczone od 0):

```json
{
  "questions": [
    {
      "id": "q01",
      "text": "Which protocol provides reliable, ordered delivery of data?",
      "options": ["UDP", "TCP", "ICMP", "ARP"],
      "answer": [1],
      "explanation": "TCP is connection-oriented."
    }
  ]
}
```

**Pytania typu „dopasuj”** (każda para dostaje w nakładce swój kolor):

```json
{
  "questions": [
    {
      "id": "m01",
      "text": "Match the commonly used ports with the corresponding service.",
      "pairs": [["SMTP", "25"], ["Telnet", "23"], ["DNS", "53"], ["HTTPS", "443"]]
    }
  ]
}
```

**Zwykłe wpisy pytanie–odpowiedź:**

```json
{ "entries": [ { "text": "treść pytania", "answer": "odpowiedź", "explanation": "opcjonalnie" } ] }
```

Zamiast `text` może być `question` albo `q`, a zamiast `answer` może być `a`. Pojedynczy wpis dodasz też przez `./ocrlookup add`, a gotowy plik przez `./ocrlookup import plik.json`.

Wskazówka: dobra baza ma w `text` pełną treść pytania, dokładnie tak jak na ekranie. Wtedy dopasowanie zwykle przekracza 90%.

## Skrót klawiszowy (aplikacja Skróty)

1. Otwórz aplikację **Skróty** i utwórz nowy skrót, np. „OCR Lookup”.
2. Dodaj akcję **Uruchom skrypt powłoki** (Run Shell Script) z treścią (podmień ścieżkę na swoją):
   ```sh
   ~/ocr-lookup/ocrlookup snap --gui --clip --quiet
   ```
   Ustaw powłokę na `zsh`, a „Przekaż dane wejściowe” na „do stdin”.
3. W szczegółach skrótu (ikona ⓘ) wybierz **Dodaj skrót klawiszowy** i wciśnij np. ⌃⌥O.
4. Przy pierwszym uruchomieniu macOS poprosi o uprawnienie **Nagrywanie ekranu**: *Ustawienia systemowe → Prywatność i ochrona → Nagrywanie ekranu*. Włącz je dla **Skrótów** (albo dla Terminala, jeśli uruchamiasz z terminala). Po włączeniu może być potrzebne ponowne uruchomienie Skrótów.
5. Przy akcji **Uruchom skrypt powłoki** Skróty mogą też poprosić o zgodę na uruchamianie skryptów: *Skróty → Ustawienia → Zaawansowane → Zezwalaj na uruchamianie skryptów*.

Od teraz: ⌃⌥O, zaznaczasz pytanie i po chwili w prawym dolnym rogu pojawia się odpowiedź (a w schowku jej tekst).

Inny róg albo dłuższe wyświetlanie: dopisz np. `--corner tr --seconds 10 --opacity 0.5`.

## Pliki

| plik | rola |
|---|---|
| `ocrlookup` | uruchamia program w środowisku `.venv` |
| `ocrlookup.py` | zrzut ekranu, OCR, baza, wyszukiwanie, CLI |
| `overlay.py` | nakładka w rogu ekranu (AppKit) |
| `learn.py` | tryb nauki (system pudełek Leitnera) z plików w `study/` |
| `setup.sh` | instalacja zależności |
