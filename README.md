# WorkTracker: ile realnie pracujesz (macOS, dwa monitory)

> **Najszybciej z Claude:** sklonuj repo, otwórz folder w Claude (Claude Code albo aplikacja Claude z dostępem do folderu) i napisz:
> **„Przeczytaj SETUP-Z-CLAUDE.md i skonfiguruj mi WorkTrackera.”**
> Claude dopyta, co jest dla Ciebie pracą, ustawi `rules.json`, zainstaluje i przeprowadzi przez uprawnienia macOS.
>
> Wolisz ręcznie? Instrukcja jest niżej.

Lekki program w tle. Co 5 sekund zapisuje, co jest na Twoich ekranach. Raport dzieli każdą sekundę dnia na **dokładnie jedną** kategorię:

| Kategoria | Kiedy |
|---|---|
| **Praca** | to, co wpiszesz w `rules.json`. Domyślnie: IntelliJ IDEA, VS Code, Cursor, Terminal, Claude (aplikacja i claude.ai), ChatGPT, Gemini, Notatki, Discord, Canva, Teams, Excel, Notion, GitHub, lokalne `file://…*.html` / `*.pdf` w Chrome, PDF-y w Podglądzie |
| **Korki** | wyłącznie czas trwającego połączenia w Google Meet. Wtedy nic innego się nie liczy |
| **Opierdalanie** | wszystko inne, a także praca w fokusie, gdy na drugim monitorze **leci wideo** z nie-pracowej strony |
| **Poza komputerem** | zablokowany ekran, uśpiony Mac, brak ruchu myszą/klawiaturą dłużej niż próg |

Osobno raport pokazuje, ile minut **rozpraszacz wisiał obok** (np. statyczny Instagram na drugim ekranie, gdy piszesz w IntelliJ). Te minuty nadal liczą się jako praca.

Wszystko zostaje na Macu (`~/.worktracker/activity.db`). Program nie robi zrzutów ekranu i nic nie wysyła do internetu. Twoje dane i `rules.json` nie trafiają do gita (`.gitignore`).

---

## Instrukcja krok po kroku

### 0. Wymagania

- macOS i Google Chrome (adresy stron tracker czyta z Chrome)
- `python3` (jeśli go nie masz: `xcode-select --install`)

### 1. Instalacja (raz)

```bash
git clone https://github.com/JCzerwienkoo/workTracker.git ~/worktracker
cd ~/worktracker
chmod +x install.sh
./install.sh
```

Skrypt tworzy `.venv`, instaluje `pyobjc-framework-Quartz` i `pyobjc-framework-Cocoa`, tworzy Twój `rules.json` z `rules.example.json` (jeśli go jeszcze nie ma), a potem uruchamia testy. Na końcu powinno być `OK`.

**Teraz dopasuj `rules.json` do siebie**: co jest pracą, teksty przypomnień, progi. Najprościej z Claude (`SETUP-Z-CLAUDE.md`), ręcznie: sekcja „Dopisywanie pracy” niżej i `ZASADY.md`. `rules.json` jest w `.gitignore`, więc `git pull` go nie nadpisze.

### 2. Pierwsze uruchomienie z podglądem na żywo

```bash
.venv/bin/python tracker.py -v
```

Co 5 sekund zobaczysz coś takiego:

```
14:02:15 idle=   2s mysz=ekran1
=> PRACA  (IntelliJ IDEA; okno z fokusem) | obok: instagram.com
fokus: ekran0 IntelliJ IDEA worktracker – Main.java
   ekran0: IntelliJ IDEA
   ekran1: instagram.com
```

Przetestuj scenariusze: przełącz się na YouTube, puść film na drugim monitorze, kliknij w Finder i najedź kursorem na PDF. Linia `=>` pokazuje werdykt na żywo. Po zmianie `rules.json` podgląd sam wczytuje nowe reguły. Ctrl+C kończy.

### 3. Uprawnienia macOS

| Uprawnienie | Po co | Co się dzieje bez niego |
|---|---|---|
| **Automatyzacja → Google Chrome** (wymagane) | odczyt URL-a aktywnej karty w każdym oknie | Tracker nie zna adresów. **Każda karta Chrome, także claude.ai i GitHub, liczy się jako opierdalanie.** Tracker co 5 min wypisuje `[UWAGA]` w logu, a w tabeli „Opierdalanie” pojawia się pozycja „Google Chrome (brak URL - sprawdź uprawnienia)”. |
| **Automatyzacja → Podgląd** (zalecane) | ścieżka otwartego pliku, żeby odróżnić PDF od zdjęcia | Tracker korzysta z tytułu okna. Gdy go też nie ma, każde okno Podglądu liczy się jako PDF, czyli praca. |
| **Nagrywanie ekranu i dźwięku** (opcjonalne) | tytuły okien z `CGWindowList` (np. nazwa projektu w IntelliJ) | Wszystko działa, tylko podgląd na żywo pokazuje mniej szczegółów. Nie wpływa na klasyfikację, bo URL-e i pliki przychodzą przez Automatyzację. |

Przy pierwszym uruchomieniu macOS sam zapyta: *„Terminal chce sterować aplikacją Google Chrome”*. Kliknij **OK**. Jeśli przegapisz to pytanie, wejdź w *Ustawienia systemowe → Prywatność i ochrona → Automatyzacja*, rozwiń Terminal (później Python) i zaznacz Google Chrome oraz Podgląd.

Nie potrzeba uprawnień Dostępność ani Monitorowanie wprowadzania. Bezczynność (`CGEventSourceSecondsSinceLastEventType`) i pozycja kursora działają bez nich.

### 4. Autostart

Gdy podgląd działa poprawnie, zatrzymaj go (Ctrl+C) i włącz autostart:

```bash
./install.sh --autostart
```

Tracker działa wtedy jako LaunchAgent (`~/Library/LaunchAgents/pl.worktracker.tracker.plist`), startuje sam po zalogowaniu i wraca po awarii.

**Ważne:** z autostartu tracker działa jako **Python**, a nie Terminal, więc macOS **zapyta o Automatyzację jeszcze raz** (*„Python chce sterować Google Chrome”*). Kliknij OK. Jeśli w raporcie zaczną przybywać minuty „Google Chrome (brak URL…)”, sprawdź *Automatyzacja → Python*. Skrypt wypisuje dokładną ścieżkę binarki Pythona, którą możesz dodać do „Nagrywania ekranu”.

Podgląd na żywo możesz uruchomić także przy działającym autostarcie (`tracker.py -v`). Wykryje wtedy, że dane już się zapisują, i tylko pokaże podgląd, bez dublowania próbek.

```bash
./install.sh --status      # czy działa + ostatnie linie logu
./install.sh --restart     # restart trackera i licznika (np. po aktualizacji plików)
./install.sh --uninstall   # wyłącza autostart (dane zostają)
```

### 5. Raport

```bash
python3 report.py            # dziś
python3 report.py wczoraj
python3 report.py 2026-11-10
python3 report.py wszystko   # cała historia (albo: --all)
python3 report.py --no-open  # bez otwierania przeglądarki
```

W terminalu zobaczysz czas pracy, opierdalania i poza komputerem oraz kontrolę sumy (`✓`, gdy suma równa się czasowi od pierwszej do ostatniej aktywności). Dalej są: najdłuższy nieprzerwany blok pracy, liczba bloków ≥ 25 min, liczba wejść w opierdalanie, top 5 miejsc pracy i top 5 rozpraszaczy.

Plik HTML (`~/.worktracker/reports/RRRR-MM-DD.html`) otwiera się sam. Zawiera oś dnia z tooltipami, pasek „rozpraszacz obok”, bloki pracy, ostatnie 7 dni jako słupki i tabele „gdzie poszedł czas”. Raport ma zawsze ciemny motyw. Ze strony „Cała historia” link „← Raport z …” wraca do dnia, z którego przyszedłeś.

**Cała historia** (`python3 report.py wszystko`) pokazuje łączny czas pracy i opierdalania od pierwszego dnia, średnią na dzień, najlepszy dzień, najdłuższy blok pracy w historii, serię dni z ≥ 1h pracy (obecną i rekord), wykres dzień po dniu (powyżej 3 miesięcy tydzień po tygodniu), tabelę tygodni oraz top miejsca pracy i rozpraszacze od początku. Raport dzienny też ją odświeża: link „Cała historia →” w rogu. Zakończone dni są zapamiętywane w `activity.db.days-cache.json`, więc po pierwszym przeliczeniu (rok danych to ok. minuty) kolejne uruchomienia trwają ułamek sekundy. Po zmianie `rules.json` historia przelicza się wstecz automatycznie.

Doba trwa od **4:00 do 4:00**, więc kodowanie po północy liczy się do poprzedniego dnia.

---

## Przypomnienia, licznik i poranny raport

- **Licznik w pasku menu** (u góry ekranu, obok zegara): `3h12`, czyli dzisiejsza praca. Gdy się opierdalasz, pojawia się czerwone kółko: `🔴 3h12`. Po kliknięciu widać szczegóły dnia i skróty do raportów. „Ukryj licznik” chowa go do następnego logowania. Startuje razem z trackerem (`./install.sh --autostart`).
- **Przypomnienie po 2 min opierdalania**: na środku ekranu, nad wszystkimi oknami, wyskakuje okno z Twoim tekstem (`nudge_popup_text`, domyślnie „Wracasz do roboty?”) i opcjonalnym obrazkiem w tle (`nudge_popup_image`, dowolny plik z dysku, np. `~/Pictures/motywacja.jpg`), potem co kolejne 5 min. Po kliknięciu „Idę się opierdalać” na kilka sekund pokazuje się drugie okno (`nudge_snooze_text`, `nudge_snooze_image`), a przypomnienie wraca dopiero za 8 min (`nudge_snooze_minutes`). Opcjonalnie okno nie pokazuje się, gdy włączona jest aplikacja Discord (`nudge_skip_when_discord_open`, domyślnie wyłączone). Podgląd: `.venv/bin/python popup.py --reply` albo `.venv/bin/python popup.py`. `"nudge_style": "notification"` przywraca zwykły dymek. Krótkie wtrącenie (< 15 s) go nie resetuje, ale prawdziwy powrót do pracy, odejście od komputera albo uśpienie Maca już tak. Ustawienia: `nudge_after_minutes`, `nudge_repeat_minutes` (0 wyłącza).
- **Poranny raport**: przy pierwszej aktywności nowego dnia (po 4:00, gdy ruszysz myszą na odblokowanym ekranie) otwiera się raport z poprzedniego dnia z danymi (po weekendzie: z piątku), a w powiadomieniu pojawia się podsumowanie. Ustawienie: `morning_report`.
- Powiadomienia wysyła systemowy `osascript`, więc w Ustawieniach systemowych → Powiadomienia mogą być podpisane jako **Edytor skryptów** (Script Editor). Jeśli się nie pokazują, włącz tam powiadomienia dla tej pozycji.

## Zasady rozstrzygania (dwa monitory)

W tej kolejności:

1. **Ekran zablokowany** → poza komputerem.
   **Brak ruchu ≥ progu** → poza komputerem. Próg wynosi **5 min**, gdy na wierzchu *któregokolwiek* monitora jest materiał do czytania (`file://*.html`, `*.pdf`, Podgląd, GitHub), a **2 min** w pozostałych przypadkach.
   *Wyjątek:* gdy gra wideo z nie-pracowej strony widocznej na ekranie, to opierdalanie, nawet bez ruchu.
2. Decyduje **okno z fokusem**.
3. Fokus na Finderze lub pulpicie → decyduje **najwyższe okno na monitorze z kursorem** (np. czytasz PDF na drugim ekranie). Jeśli tam też nic nie ma, liczy się opierdalanie.
4. Fokus na pracy, ale obok **leci wideo** z nie-pracowej strony → opierdalanie. Statyczny rozpraszacz obok → praca plus licznik „rozpraszacz obok”.
5. Fokus na pracy, ale **scrollujesz nie-pracowe okno pod kursorem bez klikania w nie** (np. Facebook na drugim monitorze) i nie piszesz na klawiaturze → opierdalanie. Kursor po prostu leżący na Facebooku, gdy piszesz w IntelliJ, nadal liczy się jako praca. Okno: `scroll_seconds` (domyślnie 10 s).

Szczegóły:

- **Bezczynność wstecz** (`idle_retroactive: true`): gdy przekroczysz próg, cały okres od ostatniego ruchu staje się „poza komputerem”, a nie dopiero nadwyżka. Wyjście na obiad sprzed IntelliJ nie doda 2 min pracy.
- **Krótkie wtrącenia** (`blip_seconds: 15`): Cmd+Tab przez Slacka na 5 s nie przerywa bloku pracy i nie liczy się jako „wejście w opierdalanie”. Same te sekundy liczą się normalnie.
- **Uśpienie Maca** (przerwa między próbkami > 15 s) to „poza komputerem”. Nie jest doliczane do tego, co było na ekranie przed uśpieniem.
- **Wideo** wykrywa `pmset -g assertions` (`PreventUserIdleDisplaySleep` od Chrome). Rozmowy WebRTC (Meet) są pomijane. Liczy się tylko wideo z okna, które jest na wierzchu któregoś monitora. Muzyka z YouTube w schowanym oknie nie przeszkadza.

## Dopisywanie pracy: `rules.json`

```json
"work": {
  "apps": ["IntelliJ IDEA", "com.jetbrains.intellij", "Claude", "com.anthropic.claudefordesktop",
           "Terminal", "com.apple.Terminal", "Notes", "Notatki", "com.apple.Notes"],
  "domains": ["claude.ai", "github.com"],
  "local_files": ["*.html", "*.htm", "*.pdf"],
  "documents_in_apps": [{"app": "Preview", "also": ["Podgląd", "com.apple.Preview"], "files": ["*.pdf"]}]
}
```

- **apps**: fragment nazwy (bez wielkości liter) albo bundle ID. Przykład: dopisz `"iTerm"` albo `"com.googlecode.iterm2"`.
- **domains**: domena łapie subdomeny (`github.com` → `gist.github.com`). Przykład: `"stackoverflow.com"`.
- **local_files**: wzorce dla kart `file://`. Możesz zawęzić, np. `"*/Kurs/*.pdf"`. `local_files_exclude` wyklucza pliki; domyślnie raporty z `~/.worktracker`, żeby oglądanie raportu nie liczyło się jako praca.
- **reading**: co wydłuża próg bezczynności do 5 min.
- **browser_labels**: które strony raport pokazuje z nazwy (domyślnie Facebook, YouTube, Instagram, X, Gemini, ChatGPT). Każda inna strona, także claude.ai czy GitHub, jest w raporcie podpisana po prostu „Chrome” (`browser_other_label`). To zmienia tylko podpisy, nie kategorie: claude.ai dalej liczy się jako praca. Dopisz domenę, żeby ją widzieć osobno, np. `"claude.ai": "Claude (web)"`, albo usuń całe `browser_labels`, żeby widzieć każdą domenę.
- **neutral_apps**: aplikacje, które nie przesądzają o kategorii (Finder, Dock, Spotlight…).

Reguły działają **wstecz**. Tracker zapisuje surowe dane, a klasyfikacja dzieje się w raporcie. Dopisz domenę i od razu zmieni się też wczorajszy raport.

## Pliki

| Plik | Co robi |
|---|---|
| `tracker.py` | zbiera surowe próbki (pyobjc, `lsappinfo`, JXA, `pmset`) |
| `classify.py` | klasyfikacja jednej próbki: czysty Python, bez pyobjc |
| `analysis.py` | ciągła oś czasu dnia (każda sekunda dokładnie raz) i statystyki |
| `history.py` | statystyki z całej historii (z pamięcią podręczną zakończonych dni) |
| `report.py` | raport dzienny i całej historii (z kalendarzem pracy), w terminalu i w HTML |
| `menubar.py` | licznik w pasku menu (tylko czyta bazę) |
| `notify.py` | powiadomienia: przypomnienie o opierdalaniu i poranny raport |
| `popup.py` | duże okno z przypomnieniem na środku ekranu |
| `rules.example.json` | domyślne ustawienia (w repo) |
| `rules.json` | **Twoje** ustawienia: lista pracy, progi, teksty (poza gitem, tworzy go `install.sh`) |
| `SETUP-Z-CLAUDE.md` | instrukcja dla Claude, który skonfiguruje to za Ciebie |
| `ZASADY.md` | wszystkie zasady liczenia w jednym miejscu |
| `tests/` | testy: `python3 -m unittest discover -s tests` |
| `tests/demo_data.py` | sztuczny tydzień, żeby zobaczyć raport bez zbierania danych |

Podgląd raportu na sztucznych danych:

```bash
python3 tests/demo_data.py /tmp/demo.db && python3 report.py 2026-11-10 --db /tmp/demo.db
```

## Zużycie zasobów

Co 5 s tracker wykonuje kilka szybkich wywołań systemowych: `lsappinfo` ×2 i `pmset`. `osascript` uruchamia tylko wtedy, gdy widać okno Chrome albo Podglądu. Zużycie CPU jest pomijalne, a proces działa z niskim priorytetem. Baza rośnie o kilka MB dziennie przy pełnym dniu pracy.

## Ograniczenia

- Tracker widzi **aktywną kartę** każdego okna Chrome, a nie wszystkie karty.
- Wideo w karcie, która nie jest na wierzchu żadnego monitora, nie wpływa na kategorię. Wideo, które gra **w tej samej** karcie, co pracowa strona (np. film osadzony na GitHubie), nie jest opierdalaniem.
- Okno mniejsze niż 15% ekranu nie jest „na wierzchu” (`min_window_fraction`), żeby małe dymki i palety nie myliły klasyfikacji.
