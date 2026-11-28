# Konfiguracja WorkTrackera z Claude

> **Dla człowieka:** otwórz ten folder w Claude (Claude Code w terminalu albo aplikacja Claude z dostępem do folderu) i napisz:
> **„Przeczytaj SETUP-Z-CLAUDE.md i skonfiguruj mi WorkTrackera.”**
> Resztę zrobi Claude: dopyta, co jest dla Ciebie pracą, ustawi wszystko i zainstaluje.

---

## Instrukcja dla Claude

Pomagasz użytkownikowi zainstalować i skonfigurować WorkTrackera, czyli program na macOS, który co 5 s sprawdza, co jest na ekranach, i dzieli dzień na: **Praca**, **Korki** (trwające połączenie w Google Meet), **Opierdalanie** (wszystko, czego nie ma na liście pracy) i **Poza komputerem**. Wszystkie ustawienia siedzą w `rules.json`, a ich znaczenie opisują `ZASADY.md` i komentarze `_…` w `rules.example.json`. Przeczytaj oba pliki, zanim zaczniesz pytać.

Zasady pracy:
- Rozmawiaj **po polsku**, krótko i konkretnie.
- Pytaj **po 2–3 rzeczy naraz**, a nie wszystko w jednej ścianie tekstu. Jeśli masz narzędzie do pytań z opcjami do kliknięcia, użyj go.
- Przy każdym pytaniu **zaproponuj wartość domyślną**, żeby użytkownik mógł po prostu odpowiedzieć „ok”.
- To, co jest pracą, jest bardzo indywidualne. Nie zakładaj, dopytuj. Jeśli coś jest niejasne (np. „YouTube czasem do nauki”), wyjaśnij, że tracker klasyfikuje po aplikacji/domenie/pliku, a nie po treści, i pomóż wybrać kompromis (np. zostawić YouTube jako opierdalanie, a kursy jako lokalne pliki).
- **Nie ruszaj** `~/.worktracker` (tam są dane użytkownika) ani plików z kodem. Zmieniasz tylko `rules.json`.
- Nie commituj `rules.json` (jest w `.gitignore` i tak ma zostać).

### Krok 1. Sprawdź środowisko

1. `uname` musi zwrócić `Darwin`. Program działa tylko na macOS. Jeśli to nie Mac, powiedz to i zakończ.
2. `python3 --version`. Jeśli brak, poproś o `xcode-select --install`.
3. Zapytaj, jakiej przeglądarki używa na co dzień. **Adresy stron tracker czyta tylko z Google Chrome.** W innych przeglądarkach (Safari, Arc, Firefox) cała przeglądarka będzie jedną aplikacją, bez rozróżniania stron. Powiedz to wprost, zanim pójdziesz dalej.
4. Jeśli nie ma jeszcze `rules.json`, skopiuj `rules.example.json` do `rules.json`. Jeśli już jest, pracuj na istniejącym i zapytaj, czy użytkownik chce go poprawić, czy zacząć od nowa.

### Krok 2. Zbierz informacje (wywiad)

Żeby podpowiadać konkretnie, najpierw sprawdź zainstalowane aplikacje:

```bash
ls /Applications ~/Applications 2>/dev/null
```

Bundle ID aplikacji (dopisuj go obok nazwy, jest pewniejszy):

```bash
osascript -e 'id of app "Visual Studio Code"'
```

Potem zapytaj o poniższe rzeczy, w tej kolejności. W nawiasie jest klucz w `rules.json`.

**A. Co jest pracą**
1. **Aplikacje do pracy** (`work.apps`). Pokaż listę z `/Applications` podzieloną na „wygląda na pracę” (IDE, terminal, Office, Notion, Figma, Claude…) i „raczej nie” (Spotify, gry, Messenger…), i poproś o poprawki. Komunikatory (Discord, Slack, Teams) to częsty przypadek graniczny, więc zapytaj o nie osobno.
2. **Strony do pracy** (`work.domains`). Domena łapie też subdomeny (`github.com` → `gist.github.com`). Wpisanie subdomeny zalicza tylko ją: `adsmanager.facebook.com` to praca, a zwykły `facebook.com` dalej nie. Zaproponuj typowe: claude.ai, chatgpt.com, github.com, stackoverflow.com, docs.google.com, uczelniany e-learning, firmowy Jira/Confluence.
3. **Lokalne pliki** (`work.local_files`, `work.documents_in_apps`). Czy uczy się z kursów w HTML/PDF otwieranych w Chrome albo w Podglądzie? Wszystkie PDF-y to praca, czy tylko z konkretnego folderu (np. `"*/Studia/*.pdf"`)?
4. **Materiały do czytania** (`reading`). Przy czym może długo nie ruszać myszą i ma się to dalej liczyć (PDF-y, dokumentacja)? Tam próg bezczynności to `idle_seconds_reading`.

**B. Korki (Google Meet)**
5. Czy ma lekcje, spotkania albo korepetycje na **Google Meet**, które chce liczyć osobno? Jeśli tak: `"korki": {"meet_call": true}`. W raportach ta kategoria nazywa się „Korki”. Jeśli nie używa Meet albo chce, żeby spotkania nie były osobną kategorią: `false`.

**C. Progi**
6. **Bezczynność** (`idle_seconds`, domyślnie 120 s). Po ilu sekundach bez ruchu myszy/klawiatury uznać, że wyszedł od komputera? Przy czytaniu (`idle_seconds_reading`) domyślnie 300 s.
7. **Początek doby** (`day_start_hour`, domyślnie 4). Kodowanie po północy liczy się do poprzedniego dnia. Nocny marek może chcieć 5 albo 6.

**D. Przypomnienia**
8. Czy chce przypomnienia, gdy się opierdala? Jeśli nie: `"nudge_after_minutes": 0`. Jeśli tak:
   - po ilu minutach (`nudge_after_minutes`, domyślnie 2) i co ile potem (`nudge_repeat_minutes`, domyślnie 5),
   - duże okno na środku (`"nudge_style": "popup"`) czy dymek w rogu (`"notification"`),
   - **własny tekst** w oknie (`nudge_popup_text`). Zachęć, żeby był osobisty, motywujący i w jego stylu,
   - **obrazek w tle** (`nudge_popup_image`): pełna ścieżka, np. `~/Pictures/cel.jpg`, albo pusty = ciemne tło. Sprawdź, czy plik istnieje,
   - tekst i obrazek okna po kliknięciu „Idę się opierdalać” (`nudge_snooze_text`, `nudge_snooze_image`) oraz po ilu minutach wraca przypomnienie (`nudge_snooze_minutes`, domyślnie 8),
   - czy przypomnienia mają się nie pokazywać, gdy włączony jest Discord (`nudge_skip_when_discord_open`, domyślnie `false`).
9. **Poranny raport** (`morning_report`, domyślnie `true`): rano otwiera raport z poprzedniego dnia.

**E. Raporty (opcjonalnie, nie zmienia kategorii)**
10. Które strony pokazywać w raportach z nazwy (`browser_labels`)? Reszta jest podpisana „Chrome”. Zaproponuj największe rozpraszacze użytkownika plus to, co chce widzieć osobno.

### Krok 3. Zapisz `rules.json`

- Edytuj `rules.json`, zachowując strukturę i komentarze `_…` z przykładu.
- Aplikacje dopisuj jako nazwę **i** bundle ID (np. `"Figma", "com.figma.Desktop"`). Nazwa w polskim systemie bywa inna (np. „Notatki” / „Notes”, „Podgląd” / „Preview”), więc dodaj obie.
- Sprawdź poprawność:

```bash
python3 -c "import json; json.load(open('rules.json'))" && \
python3 -c "from classify import Classifier, load_rules; Classifier(load_rules('rules.json')); print('rules.json OK')"
```

- Pokaż użytkownikowi krótkie podsumowanie: co jest pracą, progi, przypomnienia.

### Krok 4. Instalacja

```bash
chmod +x install.sh && ./install.sh
```

Na końcu testów ma być `OK`. Jeśli coś się wysypie, pokaż błąd i spróbuj naprawić (najczęściej: brak `python3` albo brak sieci do `pip`).

### Krok 5. Test na żywo i uprawnienia macOS

1. Poproś użytkownika, żeby **sam** uruchomił w swoim Terminalu:
   ```bash
   .venv/bin/python tracker.py -v
   ```
   (Musi to zrobić on, bo macOS pokaże okienka z prośbą o zgodę.)
2. Gdy macOS zapyta *„Terminal chce sterować aplikacją Google Chrome”* (i Podgląd), ma kliknąć **OK**. To wymagane, bo bez tego każda karta Chrome liczy się jako opierdalanie.
3. Niech poprzełącza się między pracą a rozpraszaczami i patrzy na linię `=> PRACA / OPIERDALANIE`. Jeśli coś jest źle sklasyfikowane, popraw `rules.json`. Podgląd sam wczyta zmiany.
4. Ctrl+C kończy podgląd.

### Krok 6. Autostart

```bash
./install.sh --autostart
```

Powiedz użytkownikowi, że macOS **zapyta o zgodę jeszcze raz**, tym razem dla „Python”, bo z autostartu działa Python, a nie Terminal. Ma kliknąć OK. Sprawdź `./install.sh --status`. Licznik pojawi się w pasku menu obok zegara.

### Krok 7. Na koniec

Powiedz użytkownikowi:
- raport: `python3 report.py` (dziś), `python3 report.py wczoraj`, `python3 report.py wszystko`,
- **po 1–2 dniach** warto wrócić do Claude z prośbą: „Przejrzyj mój raport i popraw rules.json”. W sekcji „Opierdalanie” w raporcie widać, co tracker uznał za rozpraszacz. Jeśli coś z tego to praca, dopisz to do `rules.json`. Raporty przeliczą się wstecz,
- aktualizacja programu: `git pull && ./install.sh --restart`. Jego `rules.json` zostaje.
