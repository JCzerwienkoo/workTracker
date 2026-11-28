#!/bin/bash
# Instalacja WorkTrackera.
#   ./install.sh              - środowisko Pythona (.venv) + pyobjc + testy
#   ./install.sh --autostart  - to samo + tracker i licznik w pasku menu startują po zalogowaniu
#   ./install.sh --restart    - uruchom ponownie tracker i licznik (np. po aktualizacji plików)
#   ./install.sh --status     - czy działają, ostatnie linie logu
#   ./install.sh --uninstall  - wyłącza autostart (dane w ~/.worktracker zostają)
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
DOMAIN="gui/$(id -u)"
AGENTS="$HOME/Library/LaunchAgents"
LABEL="pl.worktracker.tracker"
MLABEL="pl.worktracker.menubar"
LOG="$HOME/.worktracker/tracker.log"
MLOG="$HOME/.worktracker/menubar.log"

unload() {  # wyładuj i poczekaj, aż launchd naprawdę zwolni usługę (inaczej: "Bootstrap failed: 5")
  launchctl bootout "$DOMAIN/$1" 2>/dev/null || true
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    launchctl print "$DOMAIN/$1" >/dev/null 2>&1 || break
    sleep 0.5
  done
}

load() {
  if ! launchctl bootstrap "$DOMAIN" "$AGENTS/$1.plist" 2>/dev/null; then
    sleep 2
    launchctl bootstrap "$DOMAIN" "$AGENTS/$1.plist" 2>/dev/null || launchctl kickstart -k "$DOMAIN/$1"
  fi
}

status() {
  if launchctl print "$DOMAIN/$1" >/dev/null 2>&1; then
    echo "$2: $(launchctl print "$DOMAIN/$1" | grep -E '^\s*state =' | head -1 | xargs)"
  else
    echo "$2: autostart wyłączony"
  fi
}

case "${1:-}" in
  --uninstall)
    for l in "$LABEL" "$MLABEL"; do unload "$l"; rm -f "$AGENTS/$l.plist"; done
    echo "✓ Autostart wyłączony, tracker i licznik zatrzymane."
    echo "  Dane zostały w ~/.worktracker (usuń ręcznie: rm -rf ~/.worktracker)"
    exit 0 ;;
  --status)
    status "$LABEL" "Tracker"
    status "$MLABEL" "Licznik w pasku menu"
    [[ -f "$LOG" ]] && { echo "--- ostatnie linie $LOG"; tail -n 10 "$LOG"; }
    exit 0 ;;
  --restart)
    for l in "$LABEL" "$MLABEL"; do
      [[ -f "$AGENTS/$l.plist" ]] && { unload "$l"; load "$l"; }
    done
    echo "✓ Uruchomiono ponownie."
    exit 0 ;;
  ""|--autostart) ;;
  *) echo "Nieznana opcja: $1  (dostępne: --autostart, --restart, --status, --uninstall)"; exit 1 ;;
esac

if [[ "$(uname)" != "Darwin" ]]; then
  echo "WorkTracker działa tylko na macOS."; exit 1
fi
if ! command -v python3 >/dev/null; then
  echo "Brak python3. Zainstaluj: xcode-select --install  (albo: brew install python)"; exit 1
fi

echo "→ Środowisko Pythona: $DIR/.venv"
[[ -x "$DIR/.venv/bin/python" ]] || python3 -m venv "$DIR/.venv"
"$DIR/.venv/bin/pip" install -q --upgrade pip
echo "→ Instaluję pyobjc (Quartz, Cocoa)"
"$DIR/.venv/bin/pip" install -q pyobjc-framework-Quartz pyobjc-framework-Cocoa
mkdir -p "$HOME/.worktracker"
if [[ ! -f "$DIR/rules.json" ]]; then
  cp "$DIR/rules.example.json" "$DIR/rules.json"
  echo "→ Utworzono rules.json z przykładu (dopasuj go do siebie - patrz SETUP-Z-CLAUDE.md)"
fi

echo "→ Testy"
(cd "$DIR" && "$DIR/.venv/bin/python" -m unittest discover -s tests -q 2>&1 | tail -n 3)

PYREAL="$("$DIR/.venv/bin/python" -c 'import os,sys; print(os.path.realpath(sys.executable))')"

write_plist() {  # label, skrypt, log, keepalive-xml
  cat > "$AGENTS/$1.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$1</string>
  <key>ProgramArguments</key>
  <array>
    <string>$DIR/.venv/bin/python</string>
    <string>$DIR/$2</string>
  </array>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key>$4
  <key>ThrottleInterval</key><integer>30</integer>
  <key>LowPriorityIO</key><true/>
  <key>Nice</key><integer>10</integer>
  <key>StandardOutPath</key><string>$3</string>
  <key>StandardErrorPath</key><string>$3</string>
</dict>
</plist>
EOF
}

if [[ "${1:-}" == "--autostart" ]]; then
  mkdir -p "$AGENTS"
  write_plist "$LABEL" "tracker.py" "$LOG" "<true/>"
  # licznik: po "Ukryj licznik" nie wraca aż do ponownego logowania, po awarii wraca
  write_plist "$MLABEL" "menubar.py" "$MLOG" "<dict><key>SuccessfulExit</key><false/></dict>"
  for l in "$LABEL" "$MLABEL"; do unload "$l"; load "$l"; done
  echo "✓ Tracker działa w tle, a licznik jest w pasku menu (u góry, obok zegara)."
  echo "  Oba wystartują same po każdym zalogowaniu.  Status: ./install.sh --status"
  echo
  echo "  Z autostartu działa jako:  $PYREAL"
  echo "  Gdy macOS zapyta, czy „Python” może sterować „Google Chrome” / „Podgląd” – kliknij OK."
else
  echo "✓ Gotowe. Uruchom podgląd na żywo:  $DIR/.venv/bin/python $DIR/tracker.py -v"
fi
echo "  Raport:  python3 $DIR/report.py   (albo: wczoraj / RRRR-MM-DD / wszystko)"
