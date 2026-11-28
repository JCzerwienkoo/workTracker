# WorkTracker: wszystkie zasady

Opisuje **domyślne** ustawienia z `rules.example.json`. Swoje ustawiasz w `rules.json` (tworzy go `install.sh`; najprościej przez `SETUP-Z-CLAUDE.md`). Zmiany działają **wstecz**: tracker zapisuje surowe dane, a kategorie liczy dopiero raport.

---

## 1. Cztery kategorie

Każda sekunda dnia trafia do **dokładnie jednej** kategorii:

| Kategoria | Co to znaczy |
|---|---|
| **Praca** | to, co jest na liście pracy (punkt 2) |
| **Korki** | trwające połączenie w Google Meet (punkt 2a) |
| **Opierdalanie** | **wszystko inne** |
| **Poza komputerem** | zablokowany ekran, uśpiony Mac albo brak ruchu myszą/klawiaturą dłużej niż próg |

Suma tych czterech zawsze równa się czasowi od pierwszej do ostatniej aktywności w danym dniu (raport pokazuje to jako ✓).

---

## 2. Co jest pracą (domyślnie)

**Aplikacje** (`work.apps`):
- IntelliJ IDEA (każda wersja)
- Claude (aplikacja)
- Terminal
- Notatki
- Discord
- ChatGPT (aplikacja)
- Canva (aplikacja i canva.com)
- Visual Studio Code
- Microsoft Teams (aplikacja i teams.microsoft.com)
- Cursor, Microsoft Excel, Notion

**Strony w Chrome** (`work.domains`, razem z subdomenami):
- claude.ai
- github.com (także gist.github.com itp.)
- discord.com
- gemini.google.com (Gemini)
- chatgpt.com i chat.openai.com (ChatGPT)

**Lokalne pliki w Chrome** (`work.local_files`): karty z adresem `file://…` kończącym się na `.html`, `.htm` albo `.pdf`.
- **Wyjątek** (`work.local_files_exclude`): pliki z `~/.worktracker`, czyli raporty trackera. Oglądanie raportu to opierdalanie.

**PDF-y w Podglądzie** (`work.documents_in_apps`): okno Podglądu liczy się jako praca tylko wtedy, gdy jest w nim plik `.pdf`. Zdjęcia w Podglądzie to opierdalanie. Jeśli tracker nie zna nazwy pliku (brak zgody), zakłada, że to PDF.

**Wszystko inne to opierdalanie**, np. Facebook, YouTube, Instagram, X, Messenger, Spotify, Telefon, Ustawienia systemowe, Monitor aktywności i każda strona, której nie ma na liście.

---

## 2a. Korki

Osobna kategoria: ani praca, ani opierdalanie.
- **Korki to wyłącznie czas trwającego połączenia w Google Meet.** Tracker sprawdza dwie rzeczy naraz: Chrome zgłasza systemowi aktywną rozmowę i w którejś karcie Chrome jest otwarte spotkanie Meet (`meet.google.com/abc-defg-hij`).
- **Gdy połączenie trwa, nic innego się nie liczy:** ani to, co masz na ekranach (YouTube, IntelliJ, inna przeglądarka), ani bezczynność, ani zablokowany ekran. Liczy się tylko to, że są korki.
- **Otwarta karta Meet bez połączenia** (przed lekcją albo po niej) to zwykła strona, czyli opierdalanie.
- **Rozmowy w innych aplikacjach** (Discord, Messenger) to nie korki.
- Wyłączenie: `"korki": {"meet_call": false}`.

---

## 3. Jak rozstrzygane są dwa monitory (w tej kolejności)

0. **Trwa połączenie w Google Meet** → korki. Reszta zasad wtedy nie obowiązuje.
1. **Ekran zablokowany** → poza komputerem.
2. **Brak ruchu myszą i klawiaturą dłużej niż próg** → poza komputerem.
   - Próg wynosi **5 min**, jeśli na wierzchu *któregokolwiek* monitora jest materiał do czytania: PDF w Podglądzie, lokalny `.html`/`.pdf` w Chrome albo GitHub (`reading`).
   - W pozostałych przypadkach próg wynosi **2 min** (`idle_seconds`).
   - **Wyjątek:** jeśli w tym czasie gra **wideo** z nie-pracowej strony widocznej na ekranie (np. YouTube), to opierdalanie, nawet bez ruchu myszą.
3. **Decyduje okno z fokusem**, czyli to, które kliknąłeś ostatnie i do którego trafia klawiatura. W Chrome liczy się aktywna karta tego okna.
4. **Fokus na Finderze lub pulpicie** → decyduje najwyższe okno na monitorze z kursorem, np. PDF czytany na drugim ekranie. Jeśli tam też nie ma nic pracowego, to opierdalanie. Takie aplikacje „neutralne” ustawiasz w `neutral_apps`: Finder, Dock, Spotlight, Centrum sterowania, Centrum powiadomień.
5. **Fokus na pracy, ale na drugim monitorze gra wideo** z nie-pracowej strony → opierdalanie.
6. **Fokus na pracy, ale scrollujesz nie-pracowe okno pod kursorem bez klikania w nie** (np. Facebook na drugim monitorze) i nie piszesz na klawiaturze → opierdalanie. Liczy się scrollowanie z ostatnich **10 s** (`scroll_seconds`).
7. **Fokus na pracy, a na drugim monitorze wisi coś nie-pracowego**, np. statyczny Instagram → **praca**, ale te minuty trafiają do licznika **„Rozpraszacz wisiał obok”**.

Okno mniejsze niż **15% ekranu** nie jest uznawane za „na wierzchu” (`min_window_fraction`), żeby małe dymki i palety nie myliły klasyfikacji.

---

## 4. Poza komputerem: szczegóły

| Przyczyna w raporcie | Kiedy |
|---|---|
| **bezczynność** | Mac działa, ale nikt nie rusza myszą ani nie pisze dłużej niż próg (2 lub 5 min) |
| **ekran zablokowany** | ekran jest zablokowany (np. Ctrl+Cmd+Q) |
| **uśpienie / brak danych** | Mac spał albo tracker był wyłączony (przerwa między próbkami > 15 s) |

- **Bezczynność liczona wstecz** (`idle_retroactive: true`): gdy próg minie, *cały* okres od ostatniego ruchu staje się „poza komputerem”, a nie dopiero nadwyżka. Jeśli wyjdziesz na obiad sprzed IntelliJ, nie dostaniesz 2 minut pracy.
- **Telefonu tracker nie widzi.** Używanie iPhone'a przez dłużej niż 2 min wygląda jak bezczynność.

---

## 5. Podpisy w raportach (nie zmieniają kategorii)

- **Strony widoczne z nazwy** (`browser_labels`): Facebook, YouTube, Instagram, X, Gemini, ChatGPT.
- **Każda inna strona**, także claude.ai, GitHub i Discord w Chrome, jest podpisana po prostu **„Chrome”** (`browser_other_label`). claude.ai dalej liczy się jako praca, zmienia się tylko podpis.
- **Lokalne pliki** mają podpis `plik: nazwa.html`.
- **Aplikacje** mają podpis z nazwą aplikacji, np. Claude, Terminal, Discord, Spotify.
- **„Google Chrome (brak URL - sprawdź uprawnienia)”** to minuty, w których tracker nie mógł odczytać adresu strony (brak zgody na Automatyzację). Liczą się jako opierdalanie.

---

## 6. Statystyki

| Statystyka | Jak liczona |
|---|---|
| **Dzień** | od **4:00 do 4:00** (`day_start_hour`), więc kodowanie po północy liczy się do poprzedniego dnia |
| **Najdłuższy nieprzerwany blok pracy** | najdłuższy ciąg pracy |
| **Bloki pracy ≥ 25 min** | ile było takich ciągów (`focus_block_min_minutes`) |
| **Wejścia w opierdalanie** | ile razy zacząłeś się opierdalać na co najmniej 15 s |
| **Krótkie wtrącenia** | wtrącenie krótsze niż **15 s** (np. Cmd+Tab przez Spotify) nie przerywa bloku pracy i nie liczy się jako wejście w opierdalanie. Jego czas liczy się normalnie (`blip_seconds`) |
| **Rozpraszacz wisiał obok** | minuty pracy, w których na drugim monitorze było coś nie-pracowego |
| **Seria (cała historia)** | dni z rzędu z co najmniej **1h** pracy: obecna seria i rekord (`streak_min_work_minutes`) |

---

## 7. Przypomnienia i licznik

| Co | Jak działa |
|---|---|
| **Licznik w pasku menu** | `3h12` = dzisiejsza praca (korki widać po kliknięciu, w menu). Gdy się opierdalasz, pojawia się czerwone kółko: `🔴 3h12`. Po kliknięciu widać szczegóły i raporty |
| **Przypomnienie o opierdalaniu** | po **2 min** ciągłego opierdalania, potem co **5 min** (`nudge_after_minutes`, `nudge_repeat_minutes`; 0 wyłącza), na środku ekranu wyskakuje okno z Twoim tekstem (`nudge_popup_text`, domyślnie „Wracasz do roboty?”) z obrazkiem w tle (`nudge_popup_image`). Znika po kliknięciu albo po 60 s. Po kliknięciu „Idę się opierdalać” na kilka sekund pokazuje się drugie okno (`nudge_snooze_text`, obrazek `nudge_snooze_image`), a przypomnienie wraca dopiero za **8 min** (`nudge_snooze_minutes`). `"nudge_style": "notification"` = zwykły dymek w rogu. Wtrącenie < 15 s nie przerywa liczenia. Opcjonalnie: **gdy Discord jest włączony, okno się nie pokazuje** (`nudge_skip_when_discord_open`, domyślnie wyłączone) |
| **Poranny raport** | przy pierwszym ruchu myszą nowego dnia (po 4:00) otwiera się raport z poprzedniego dnia z danymi, a w powiadomieniu pojawia się podsumowanie (`morning_report`) |
| **Kalendarz pracy** | na stronie „Cała historia”: kratka na każdy dzień, im jaśniejsza, tym więcej pracy: do 1h, 1–2h, 2–4h, 4–6h, 6h+ |

---

## 8. Komendy

```bash
python3 report.py              # dziś
python3 report.py wczoraj
python3 report.py 2026-11-10
python3 report.py wszystko     # cała historia
./install.sh --status          # czy tracker i licznik działają
./install.sh --restart         # restart po aktualizacji plików
.venv/bin/python tracker.py -v # podgląd na żywo
```

---

## 9. Jak coś zmienić

| Chcę… | W `rules.json` |
|---|---|
| dodać aplikację do pracy | dopisz nazwę do `work.apps`, np. `"Visual Studio Code"` |
| dodać stronę do pracy | dopisz domenę do `work.domains`, np. `"stackoverflow.com"` |
| widzieć stronę z nazwy w raporcie | dopisz do `browser_labels`, np. `"claude.ai": "Claude (web)"` |
| dłuższy próg przy myśleniu nad kodem | zwiększ `idle_seconds`, np. `180` |
| wyłączyć przypomnienia | `"nudge_after_minutes": 0` |
| ustawić obrazek w oknie przypomnienia | `"nudge_popup_image": "~/Pictures/motywacja.jpg"` |
| zmienić tekst w oknie | `"nudge_popup_text": "…"` |
| wyłączyć poranny raport | `"morning_report": false` |
| liczyć tylko pliki z jednego folderu | zmień `local_files` na np. `["*/Kurs/*.html", "*/Kurs/*.pdf"]` |

Po zapisaniu `rules.json` wystarczy odpalić raport jeszcze raz. Trackera nie trzeba restartować.
