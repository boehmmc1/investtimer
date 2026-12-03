#!/bin/bash
# Naechtliche Pruefung der Testumgebung (Nachtrag N5): tests/qa/testumgebung.py (Bearer-Token eines kurzlebigen Testkontos gegen
# test.investtimer.net, Kontoloeschung -> alter Token 401, nginx /api/ ohne Basic-Auth). Mail an info@ nur bei Befunden.
# Laeuft ueber investtimer-qa-test.timer (taeglich 04:40 UTC, aus dem Checkout der Testumgebung) und in tools/qa_gesamt.sh.
set -u
# Zeitgrenzen je Schritt nach E-21 (ca. 3x uebliche Dauer, Messung 03.12.2026): Unit 300 s, Testumgebung 300 s (20 s), Abo-Integration 720 s (4 Min.),
# Partner 300 s (40 s), kostenlos 300 s (30 s), E2E 1800 s (ca. 21 Min. inkl. Warten auf das Scraper-freie Fenster); gesamt 60 Min. (zeitgrenze.py im Timer).
cd "$(dirname "$0")/.."
export QA_AUSGABE=/var/lib/investtimer/qa-test/$(date +%Y-%m-%d)
mkdir -p "$QA_AUSGABE"; chmod 700 "$QA_AUSGABE"; rm -f "$QA_AUSGABE/ergebnisse.jsonl"
PY=/opt/investtimer-qa/venv/bin/python
export QA_BETREFF_PRAEFIX="TEST Testumgebung – "
export QA_BLOECKE_WOECHENTLICH="2,3,4,5,6"  # naechtlich nur Block 1; 2-6 laufen in der woechentlichen Gesamtpruefung (Bericht: "geplant fuer <Datum>")
timeout 300 $PY -W ignore tests/qa/testumgebung.py > "$QA_AUSGABE/lauf.log" 2>&1 || echo "testumgebung abgebrochen" >> "$QA_AUSGABE/lauf.log"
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
timeout 300 python3 -m unittest tests/test_abo.py tests/test_konto.py tests/test_vertrag.py > "$QA_AUSGABE/unit.log" 2>&1; c=$?
grep -q "^OK" "$QA_AUSGABE/unit.log" || echo "FEHL Unit-Tests" >> "$QA_AUSGABE/unit.log"; eintragen "Unit-Tests Abo" "$QA_AUSGABE/unit.log" $c
timeout 720 python3 tests/qa/abo_integration.py > "$QA_AUSGABE/abo_integration.log" 2>&1; eintragen "Integration Abo (Stripe-Test, Resend)" "$QA_AUSGABE/abo_integration.log" $?
timeout 300 python3 tests/qa/partner_integration.py > "$QA_AUSGABE/partner_integration.log" 2>&1; eintragen "Integration Partner (Test Clocks, Bericht)" "$QA_AUSGABE/partner_integration.log" $?
timeout 300 python3 tests/qa/kostenlos_integration.py > "$QA_AUSGABE/kostenlos_integration.log" 2>&1; eintragen "Integration kostenloses Konto" "$QA_AUSGABE/kostenlos_integration.log" $?
if [ "$(free -m | awk '/^Mem:/{print $7}')" -ge 1200 ]; then
  timeout 1800 $PY tests/ui/e2e_abo.py > "$QA_AUSGABE/e2e_abo.log" 2>&1; eintragen "Ende-zu-Ende Abo (Browser)" "$QA_AUSGABE/e2e_abo.log" $?
else
  echo "BLOCK zu wenig Speicher fuer Browser-Tests" > "$QA_AUSGABE/e2e_abo.log"; eintragen "Ende-zu-Ende Abo (Browser)" "$QA_AUSGABE/e2e_abo.log" 1
fi
if ! [ -s "$QA_AUSGABE/ergebnisse.jsonl" ] || grep -q '"ok": false' "$QA_AUSGABE/ergebnisse.jsonl"; then
  [ -s "$QA_AUSGABE/ergebnisse.jsonl" ] || echo '{"zeit":"","bereich":"1 Funktion","name":"Pruefung Testumgebung gelaufen","ok":false,"schwere":"hoch","nachweis":"tools/qa_testumgebung.sh","info":"keine Ergebnisse"}' > "$QA_AUSGABE/ergebnisse.jsonl"
  $PY tests/qa/bericht.py "$QA_AUSGABE" --mail
fi
timeout 900 python3 tools/testkonten.py aufraeumen > "$QA_AUSGABE/aufraeumen.log" 2>&1  # liegengebliebene Testkonten/Testuhren
find /var/lib/investtimer/qa-test -mindepth 1 -maxdepth 1 -type d -mtime +30 -exec rm -rf {} + 2>/dev/null
exit 0
