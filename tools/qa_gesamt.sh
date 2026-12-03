#!/bin/bash
# InvestTimer Gesamtpruefung (tests/qa): Funktion, Daten, Sicherheit, Datenschutz, Qualitaet, Betrieb.
# Aufruf: tools/qa_gesamt.sh [--mail] [--mails] [--schnell]
#   --mail    Kurzbericht per Mail an info@investtimer.net (woechentlicher Cron)
#   --mails   zusaetzlich Monitoring-Testmails ausloesen (Betreff "TEST"; nur bei manueller Pruefung)
#   --schnell ohne Lighthouse/axe/check_mobile --voll (Bereich 5 entfaellt)
# Ergebnisse: /var/lib/investtimer/qa/<datum>/ (ergebnisse.jsonl, kurzbericht.md, Lighthouse/axe/KI-Stichproben).
# Nur Testkonten (werden geloescht), nichts wird dauerhaft veraendert. Werkzeuge: /opt/investtimer-qa (venv, node_modules).
set -u
# Nachtrag 03.12.2026 abends: live hat Vorrang - niedrige Prioritaet, schwere Laeufe nur nachts (21-06 UTC), IT_TAGSUEBER=1 erzwingt
renice -n 10 -p $$ >/dev/null 2>&1; ionice -c2 -n7 -p $$ >/dev/null 2>&1
H=$(date -u +%-H)
if [ "$H" -ge 6 ] && [ "$H" -lt 21 ] && [ "${IT_TAGSUEBER:-0}" != "1" ]; then
  echo "schwerer Testlauf nur nachts (21:00-06:00 UTC), jetzt ${H} Uhr UTC - verschoben (IT_TAGSUEBER=1 erzwingt)"; exit 3
fi
cd "$(dirname "$0")/.."
export QA_AUSGABE=${QA_AUSGABE:-/var/lib/investtimer/qa/$(date +%Y-%m-%d)}
mkdir -p "$QA_AUSGABE"; chmod 700 "$QA_AUSGABE"; rm -f "$QA_AUSGABE/ergebnisse.jsonl"
PY=/opt/investtimer-qa/venv/bin/python
exec > >(tee -a "$QA_AUSGABE/lauf.log") 2>&1
echo "== InvestTimer QA $(date -Is) =="
# Jeder Block laeuft unabhaengig (ein roter oder abgebrochener Block stoppt die anderen nicht) mit eigener Zeitgrenze (E-21, ca. 3x
# uebliche Dauer, Messung 29.11.2026); ohne Ergebniszeile wird "Block abgebrochen" als Befund eingetragen (tests/qa/block_pruefen.py).
block() {  # $1 Modul, $2 Bereich, $3 Grenze in Sekunden, weitere: Argumente
  local m=$1 b=$2 g=$3; shift 3
  echo "--- $m"; local log="$QA_AUSGABE/block-$m.log"; local vorher=$(cat "$QA_AUSGABE/ergebnisse.jsonl" 2>/dev/null | wc -l)
  timeout -k 30 $g nice -n 10 $PY -W ignore tests/qa/$m.py "$@" > >(tee "$log") 2>&1; local rc=$?
  [ $rc -ne 0 ] && echo "$m abgebrochen (rc=$rc)"
  $PY tests/qa/block_pruefen.py "$QA_AUSGABE" "$b" $rc "$log" "$m" $vorher || true
}
block funktion "1 Funktion" 600            # ueblich 45 s
block testumgebung "1 Funktion" 900
block daten "2 Daten" 600                  # ueblich 2 s
block sicherheit "3 Sicherheit" 1200       # ueblich 4 Min.
block datenschutz "4 Datenschutz" 1200     # ueblich 2 Min.
if [[ " $* " != *" --schnell "* ]]; then
  block qualitaet "5 Qualitaet" 5400       # ueblich 48 Min.
fi
block betrieb "6 Betrieb" 600 $([[ " $* " == *" --mails "* ]] && echo --mails)   # ueblich 2 s
$PY tests/qa/bericht.py "$QA_AUSGABE" $([[ " $* " == *" --mail "* ]] && echo --mail)
# alte Laeufe aufraeumen (90 Tage)
find /var/lib/investtimer/qa -mindepth 1 -maxdepth 1 -type d -mtime +90 -exec rm -rf {} + 2>/dev/null
