# WorkTracker

Jeśli użytkownik chce zainstalować albo skonfigurować WorkTrackera (albo nie ma jeszcze `rules.json`), postępuj według `SETUP-Z-CLAUDE.md`.

- Rozmawiaj po polsku.
- Ustawienia użytkownika są w `rules.json` (poza gitem). Domyślne w `rules.example.json`. Nie commituj `rules.json`.
- Dane są w `~/.worktracker`, więc ich nie ruszaj.
- Testy: `python3 -m unittest discover -s tests` (korzystają z `rules.example.json`).
