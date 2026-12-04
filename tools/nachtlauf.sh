#!/bin/bash
# Einmaliger Nachtlauf (Befunde Michel 04.12.2026): Abhakliste 375x812 und 1280 (Ablaeufe N, J, F; nur Mail-Senke) und Lighthouse mobil
# auf test. Startet nur im Nachtfenster (E-25), nacheinander, nachrangig. Schritte und Herzschlag in die Ausgabe (Waechter-Log, E-21).
# Aufruf ueber deploy/zeitgrenze.py (Grenze 7200 s). Ergebnisse: /var/lib/investtimer/nachtlauf/<Datum>/
set -u
cd "$(dirname "$0")/.."
A=${NACHTLAUF_ZIEL:-/var/lib/investtimer/nachtlauf/$(date -u +%Y-%m-%d)}; mkdir -p "$A"
PY=/opt/investtimer-qa/venv/bin/python
renice -n 10 $$ >/dev/null 2>&1; ionice -c 3 -p $$ >/dev/null 2>&1
( while sleep 300; do echo "$(date -u +%H:%M:%S) Herzschlag: $(cat "$A/schritt" 2>/dev/null) – $(tail -1 "$A/$(cat "$A/log" 2>/dev/null)" 2>/dev/null | cut -c1-100)"; done ) &
HERZ=$!; trap 'kill $HERZ 2>/dev/null' EXIT
python3 tools/mail_echt.py status | grep -q '"echt_aktiv": false' || { echo "Abbruch: echte Mails freigegeben, Nachtlauf nur mit Mail-Senke"; exit 3; }
for b in 375 1280; do
  echo "abhakliste-$b" > "$A/schritt"; echo "abhakliste-$b.log" > "$A/log"; echo "$(date -u +%H:%M:%S) Schritt: Abhakliste $b"
  if [ "$(free -m | awk '/^Mem:/{print $7}')" -lt 1200 ]; then echo "BLOCK zu wenig Speicher" > "$A/abhakliste-$b.log"; continue; fi
  timeout 2700 $PY tests/ui/abhakliste.py --breite $b > "$A/abhakliste-$b.log" 2>&1; echo "$(date -u +%H:%M:%S) fertig: Abhakliste $b (rc $?) $(grep ERGEBNIS "$A/abhakliste-$b.log")"
done
echo "lighthouse" > "$A/schritt"; echo "lighthouse.log" > "$A/log"; echo "$(date -u +%H:%M:%S) Schritt: Lighthouse mobil"
NACH=$A bash tools/lighthouse_median.sh https://test.investtimer.net/ nachts-mobil 3 > "$A/lighthouse.log" 2>&1
echo "$(date -u +%H:%M:%S) fertig: $(grep MEDIAN "$A/lighthouse.log")"
timeout 900 python3 tools/testkonten.py aufraeumen > "$A/aufraeumen.log" 2>&1
timeout 900 python3 tools/testkonten.py anlegen > "$A/testkonten.log" 2>&1; sleep 90; timeout 300 python3 tools/testkonten.py pruefen >> "$A/testkonten.log" 2>&1
echo "$(date -u +%H:%M:%S) Testkonten: $(tail -5 "$A/testkonten.log" | tr '\n' ' ')"
echo "$(date -u +%H:%M:%S) Ende Nachtlauf"
