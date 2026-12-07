#!/bin/bash
# Naechtliche Pruefung der Testumgebung (Nachtrag N5): tests/qa/testumgebung.py (Bearer-Token eines kurzlebigen Testkontos gegen
# test.investtimer.net, Kontoloeschung -> alter Token 401, nginx /api/ ohne Basic-Auth). Mail an info@ nur bei Befunden.
# Laeuft ueber investtimer-qa-test.timer (taeglich 02:40 UTC, A3 07.12.2026: entzerrt von 05:00 UTC, aus dem Checkout der Testumgebung) und in tools/qa_gesamt.sh.
set -u
# Zeitgrenzen je Schritt nach E-21 (ca. 3x uebliche Dauer, Messung 03.12.2026): Unit 300 s, Testumgebung 300 s (20 s), Abo-Integration 720 s (4 Min.),
# Partner 300 s (40 s), kostenlos 300 s (30 s), E2E 1800 s (ca. 21 Min. inkl. Warten auf das Scraper-freie Fenster); gesamt 60 Min. (zeitgrenze.py im Timer).
cd "$(dirname "$0")/.."
export QA_AUSGABE=${QA_AUSGABE_ZIEL:-/var/lib/investtimer/qa-test/$(date +%Y-%m-%d)}
mkdir -p "$QA_AUSGABE"; chmod 700 "$QA_AUSGABE"; rm -f "$QA_AUSGABE/ergebnisse.jsonl" "$QA_AUSGABE/erledigt"
echo "$QA_AUSGABE" > "${QA_AKTUELL:-/var/lib/investtimer/qa-test/aktuell}"  # fuer den Kurzbericht nach einem Abbruch (tests/qa/abbruch_bericht.py)
# Nachtrag QA 04.12.2026: Schritte und Herzschlag in die Ausgabe (= Log des Waechters), sonst gilt ein langes Warten als Haenger
printf '%s\n' "Testumgebung" "Unit-Tests Abo" "Integration Abo" "Integration Partner" "Integration kostenlos" "Ende-zu-Ende Abo" > "$QA_AUSGABE/schritte"
schritt() { echo "$1" > "$QA_AUSGABE/schritt"; echo "$(date -u +%H:%M:%S) Schritt: $1"; }
fertig() { echo "$1" >> "$QA_AUSGABE/erledigt"; echo "$(date -u +%H:%M:%S) fertig: $1 (rc $2)"; }
( while sleep "${QA_HERZ:-300}"; do echo "$(date -u +%H:%M:%S) Herzschlag: laeuft $(cat "$QA_AUSGABE/schritt" 2>/dev/null) – $(tail -1 "$QA_AUSGABE/$(cat "$QA_AUSGABE/log" 2>/dev/null)" 2>/dev/null | cut -c1-100)"; done ) &
HERZ=$!; trap 'kill $HERZ 2>/dev/null' EXIT
log() { echo "$1" > "$QA_AUSGABE/log"; }
echo "$(date -u +%H:%M:%S) Start naechtliche QA, Ausgabe $QA_AUSGABE"
PY=/opt/investtimer-qa/venv/bin/python
export QA_BETREFF_PRAEFIX="TEST Testumgebung – "
export QA_BLOECKE_WOECHENTLICH="2,3,4,5,6"  # naechtlich nur Block 1; 2-6 laufen in der woechentlichen Gesamtpruefung (Bericht: "geplant fuer <Datum>")
printf '{"QA_BETREFF_PRAEFIX": "%s", "QA_BLOECKE_WOECHENTLICH": "%s"}\n' "$QA_BETREFF_PRAEFIX" "$QA_BLOECKE_WOECHENTLICH" > "$QA_AUSGABE/umgebung.json"  # fuer den Bericht nach Abbruch
schritt "Testumgebung"; log lauf.log
timeout 300 $PY -W ignore tests/qa/testumgebung.py > "$QA_AUSGABE/lauf.log" 2>&1 || echo "testumgebung abgebrochen" >> "$QA_AUSGABE/lauf.log"; fertig "Testumgebung" $?
# Gesamtauftrag 02.12.2026 (Block I): Abo-Strecke naechtlich - Unit-Tests, Integration (Stripe-Testmodus, Mail-Zustellung), Ende-zu-Ende im Browser
# Ergebnis je Skript als Eintrag in ergebnisse.jsonl (FEHL/BLOCK-Zeilen einzeln), damit bericht.py bei Befunden mailt.
eintragen() {  # $1 Name, $2 Logdatei, $3 Exitcode
  $PY - "$1" "$2" "$3" "$QA_AUSGABE/ergebnisse.jsonl" <<'EOP'
import json, sys, time
name, log, code, ziel = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
zeilen = [z.rstrip() for z in open(log, encoding="utf-8", errors="replace")]
befunde = [z for z in zeilen if z.startswith(("FEHL", "BLOCK", "Traceback"))]
with open(ziel, "a") as f:
    for b in befunde[:30]:
        f.write(json.dumps({"zeit": time.strftime("%Y-%m-%dT%H:%M:%S"), "bereich": "1 Funktion", "name": name + ": " + b[:160], "ok": False,
                            "schwere": "hoch", "nachweis": log, "info": ""}, ensure_ascii=False) + "\n")
    f.write(json.dumps({"zeit": time.strftime("%Y-%m-%dT%H:%M:%S"), "bereich": "1 Funktion", "name": name + " (%d Zeilen ok)" % sum(1 for z in zeilen if z.startswith("ok")),
                        "ok": code == 0 and not befunde, "schwere": "hoch", "nachweis": log, "info": (zeilen[-1] if zeilen else "")[:200]}, ensure_ascii=False) + "\n")
EOP
}
schritt "Unit-Tests Abo"; log unit.log
timeout 300 python3 -m unittest tests/test_abo.py tests/test_konto.py tests/test_vertrag.py tests/test_testkonten_quelle.py tests/test_zeitpunkt.py tests/test_anbieter.py > "$QA_AUSGABE/unit.log" 2>&1; c=$?
grep -q "^OK" "$QA_AUSGABE/unit.log" || echo "FEHL Unit-Tests" >> "$QA_AUSGABE/unit.log"; eintragen "Unit-Tests Abo" "$QA_AUSGABE/unit.log" $c; fertig "Unit-Tests Abo" $c
schritt "Integration Abo"; log abo_integration.log
timeout 720 python3 tests/qa/abo_integration.py > "$QA_AUSGABE/abo_integration.log" 2>&1; c=$?; eintragen "Integration Abo (Stripe-Test, Mail-Senke)" "$QA_AUSGABE/abo_integration.log" $c; fertig "Integration Abo" $c
schritt "Integration Partner"; log partner_integration.log
timeout 300 python3 tests/qa/partner_integration.py > "$QA_AUSGABE/partner_integration.log" 2>&1; c=$?; eintragen "Integration Partner (Test Clocks, Bericht)" "$QA_AUSGABE/partner_integration.log" $c; fertig "Integration Partner" $c
schritt "Integration kostenlos"; log kostenlos_integration.log
timeout 300 python3 tests/qa/kostenlos_integration.py > "$QA_AUSGABE/kostenlos_integration.log" 2>&1; c=$?; eintragen "Integration kostenloses Konto" "$QA_AUSGABE/kostenlos_integration.log" $c; fertig "Integration kostenlos" $c
schritt "Ende-zu-Ende Abo"; log e2e_abo.log
if [ "$(free -m | awk '/^Mem:/{print $7}')" -ge 1200 ]; then
  timeout 1800 $PY tests/ui/e2e_abo.py > "$QA_AUSGABE/e2e_abo.log" 2>&1; c=$?; eintragen "Ende-zu-Ende Abo (Browser)" "$QA_AUSGABE/e2e_abo.log" $c; fertig "Ende-zu-Ende Abo" $c
else
  echo "BLOCK zu wenig Speicher fuer Browser-Tests" > "$QA_AUSGABE/e2e_abo.log"; eintragen "Ende-zu-Ende Abo (Browser)" "$QA_AUSGABE/e2e_abo.log" 1
fi
if ! [ -s "$QA_AUSGABE/ergebnisse.jsonl" ] || grep -q '"ok": false' "$QA_AUSGABE/ergebnisse.jsonl"; then
  [ -s "$QA_AUSGABE/ergebnisse.jsonl" ] || echo '{"zeit":"","bereich":"1 Funktion","name":"Pruefung Testumgebung gelaufen","ok":false,"schwere":"hoch","nachweis":"tools/qa_testumgebung.sh","info":"keine Ergebnisse"}' > "$QA_AUSGABE/ergebnisse.jsonl"
  $PY tests/qa/bericht.py "$QA_AUSGABE" --mail
fi
echo "$(date -u +%H:%M:%S) Ende naechtliche QA"
timeout 900 python3 tools/testkonten.py aufraeumen > "$QA_AUSGABE/aufraeumen.log" 2>&1  # liegengebliebene Testkonten/Testuhren
find /var/lib/investtimer/qa-test -mindepth 1 -maxdepth 1 -type d -mtime +30 -exec rm -rf {} + 2>/dev/null
exit 0
