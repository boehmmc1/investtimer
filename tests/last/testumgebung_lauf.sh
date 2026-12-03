#!/bin/bash
# Lasttest der Testumgebung (Folgeauftrag 03.12.2026, 3d): NUR test.investtimer.net, nachts, ausserhalb der Scraper-Laeufe (:00/:30).
#   A  200 gleichzeitige Besucher abgemeldet (k6, tests/last/oeffentlich.js gegen test)
#   B  50 Anmeldungen in 10 Minuten (Admin-Code ohne Mail, echter Supabase-Code-Check, Seitenaufrufe nach dem Anmelden)
#   C  30 freie KI-Fragen je Minute (gleichzeitig mit B), KI mit Testantworten (testumgebung_dienste.py), Mails simuliert
# Messung alle 2 s: Last, freier Speicher, Speicher der Test-API (cgroup + RSS), Live-API, Antwortzeit volafly.net.
# Abbruch: volafly.net 2x in Folge > 3x Basis, freier Speicher < 400 MB.
# Waehrend des Laufs (danach alles zurueck): Ratenlimit-Ausnahme fuer die eigene IP, Drop-in fuer investtimer-test-api
# (nachgebaute KI/Mail, eigene ki.db), KI-Kontingente in /root/investtimer-test-api/.env hoch (Sicherung im Ergebnisordner).
# Aufruf: tests/last/testumgebung_lauf.sh <name> [--sofort]   Ergebnis: /var/lib/investtimer/last/test-<name>/
set -u
# Nachtrag 03.12.2026 abends: live hat Vorrang - niedrige Prioritaet, schwere Laeufe nur nachts (21-06 UTC), IT_TAGSUEBER=1 erzwingt
renice -n 10 -p $$ >/dev/null 2>&1; ionice -c2 -n7 -p $$ >/dev/null 2>&1
H=$(date -u +%-H)
if [ "$H" -ge 6 ] && [ "$H" -lt 21 ] && [ "${IT_TAGSUEBER:-0}" != "1" ]; then
  echo "schwerer Testlauf nur nachts (21:00-06:00 UTC), jetzt ${H} Uhr UTC - verschoben (IT_TAGSUEBER=1 erzwingt)"; exit 3
fi
NAME=${1:-lauf}; D=/var/lib/investtimer/last/test-$NAME; mkdir -p "$D"; cd "$(dirname "$0")"; HIER=$(pwd)
K6=/opt/investtimer-qa/k6; PORT=12199; ENVD=/root/investtimer-test-api/.env
DROPD=/etc/systemd/system/investtimer-test-api.service.d; DROP=$DROPD/lasttest.conf
log() { echo "$(date -u +%T) $*" | tee -a "$D/ablauf.txt"; }

frei=$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo)
[ "$frei" -lt 1200 ] && { log "ABBRUCH vor Start: nur $frei MB frei"; exit 1; }
if pgrep -f "e2e_abo.py|check_mobile.py|qa_gesamt.sh|qa_testumgebung.sh|hyperframes|ffmpeg" >/dev/null; then log "ABBRUCH vor Start: Browser-Test/Render laeuft"; exit 1; fi
# Zeitfenster: Start bei Minute 6-8 (bzw. 36-38), Dauer ca. 16 Min., Ende vor dem naechsten Scraper-Lauf
if [ "${2:-}" != "--sofort" ]; then
  log "warte auf Zeitfenster (Minute 6-8 nach dem Scraper)"
  ENDE=$(( $(date +%s) + 1800 ))  # Abbruchregel E-21: hoechstens 30 Min. auf das Zeitfenster warten
  while true; do m=$((10#$(date +%M) % 30)); [ $m -ge 6 ] && [ $m -le 8 ] && ! pgrep -f "barchart_scraper.py|etf_rsi.py" >/dev/null && break
    [ "$(date +%s)" -gt "$ENDE" ] && { log "ABBRUCH: kein Zeitfenster in 30 Min."; exit 1; }
    [ $(( $(date +%s) % 300 )) -lt 20 ] && log "warte auf Zeitfenster (Minute 6-8 nach dem Scraper)"  # Lebenszeichen fuer den Waechter
    sleep 20; done
fi
log "Start $NAME, frei ${frei} MB"

aufraeumen() {
  log "aufraeumen"
  kill $MPID $DPID 2>/dev/null; pkill -INT -f "k6 run" 2>/dev/null
  [ -f "$D/env.bak" ] && cp "$D/env.bak" "$ENVD" && rm -f "$D/env.bak"  # keine Zugangsdaten im Ergebnisordner liegen lassen
  rm -f "$DROP"; systemctl daemon-reload; systemctl restart investtimer-test-api
  : > /etc/nginx/investtimer-lasttest.conf; nginx -t -q && systemctl reload nginx
  log "zurueckgesetzt (Drop-in weg, .env zurueck, Ratenlimit-Ausnahme leer)"
}
trap aufraeumen EXIT

# Ratenlimit-Ausnahme fuer die eigene IP (nur waehrend des Laufs)
IP=$(curl -4 -s --max-time 5 https://api.ipify.org || echo 187.124.169.24)
printf '%s 1;\n127.0.0.1 1;\n' "$IP" > /etc/nginx/investtimer-lasttest.conf; nginx -t -q && systemctl reload nginx

# Nachgebaute KI und Mail, KI-Kontingente hoch
python3 "$HIER/testumgebung_dienste.py" $PORT "$D" & DPID=$!
cp "$ENVD" "$D/env.bak"; chmod 600 "$D/env.bak"
python3 - "$ENVD" <<'EOF'
import sys
p = sys.argv[1]; z = open(p).read().splitlines()
neu = {"IT_KI_TAG": "100000", "IT_KI_IP_TAG": "100000", "IT_KI_KOSTEN_TAG_EUR": "100000", "IT_KI_KOSTEN_MONAT_EUR": "100000",
       "INVESTTIMER_CHAT_TAGESLIMIT": "100000"}  # Gesamtgrenze wird aus .env gelesen (_it_zahl), nicht aus dem Drop-in (Lauf 03.12. nachher: 280x 429 "gesamt")
z = [l for l in z if l.split("=", 1)[0] not in neu] + ["%s=%s" % kv for kv in neu.items()]
open(p, "w").write("\n".join(z) + "\n")
EOF
mkdir -p "$DROPD"
cat > "$DROP" <<EOF
[Service]
Environment=ANTHROPIC_BASE_URL=http://127.0.0.1:$PORT
Environment=IT_RESEND_API=http://127.0.0.1:$PORT
Environment=INVESTTIMER_CHAT_TAGESLIMIT=100000
Environment=IT_KI_DB=$D/ki.db
Environment=IT_MAIL_DB=$D/mail.db
EOF
systemctl daemon-reload; systemctl restart investtimer-test-api
for i in $(seq 1 30); do curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8101/health 2>/dev/null | grep -q 200 && break; sleep 1; done
log "Test-API mit nachgebauten Diensten bereit"

# Messung
basis=$(for i in 1 2 3 4 5; do curl -s -o /dev/null -w "%{time_total}\n" https://volafly.net/; done | sort -n | sed -n 3p)
echo "zeit last1 frei_mb test_api_cgroup_mb test_api_rss_mb live_api_rss_mb volafly_s" > "$D/messung.txt"
( n=0; while true; do
    tp=$(systemctl show -p MainPID --value investtimer-test-api); lp=$(systemctl show -p MainPID --value volafly-chat)
    cg=$(( $(cat /sys/fs/cgroup/system.slice/investtimer-test-api.service/memory.current 2>/dev/null || echo 0) / 1048576 ))
    tr=$(ps -o rss= -p "$tp" 2>/dev/null | awk '{print int($1/1024)}'); lr=$(ps -o rss= -p "$lp" 2>/dev/null | awk '{print int($1/1024)}')
    fr=$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo); v=$(curl -s -o /dev/null -w "%{time_total}" --max-time 10 https://volafly.net/)
    echo "$(date -u +%T) $(cut -d' ' -f1 /proc/loadavg) $fr $cg ${tr:-0} ${lr:-0} $v" >> "$D/messung.txt"
    if awk -v t=$v -v b=$basis 'BEGIN{exit !(t>3*b && t>0.5)}'; then n=$((n+1)); else n=0; fi
    if [ $n -ge 2 ] || [ "$fr" -lt 400 ]; then echo "ABBRUCH: volafly.net ${v}s / frei ${fr} MB" >> "$D/ablauf.txt"; pkill -INT -f "k6 run"; pkill -f anmeldungen_ki.py; n=0; fi
    sleep 2; done ) & MPID=$!

log "A: 200 Besucher abgemeldet"
$K6 run -q -e STUFE=200 -e SEITE=https://test.investtimer.net --summary-export="$D/a-oeffentlich-200.json" oeffentlich.js > "$D/a-oeffentlich-200.txt" 2>&1
echo "rc=$?" >> "$D/a-oeffentlich-200.txt"
sleep 20
log "B+C: 50 Anmeldungen in 10 Min., 30 KI-Fragen je Minute"
/usr/bin/python3 "$HIER/anmeldungen_ki.py" "$D" --anmeldungen 50 --minuten 10 --ki-je-minute 30 > "$D/bc.txt" 2>&1
sleep 6
python3 - "$D" <<'EOF'
import json, sys
from pathlib import Path
d = Path(sys.argv[1]); z = {}
try:
    a = json.loads((d / "a-oeffentlich-200.json").read_text())["metrics"]
    z["A 200 Besucher"] = {"anfragen": a["http_reqs"]["count"], "fehlerquote": round(a["http_req_failed"]["value"], 4),
                           "median_s": round(a["http_req_duration"]["med"] / 1000, 3), "p95_s": round(a["http_req_duration"]["p(95)"] / 1000, 3),
                           "max_s": round(a["http_req_duration"]["max"] / 1000, 3)}
except Exception as e:
    z["A 200 Besucher"] = {"fehler": str(e)}
try:
    z["B/C"] = json.loads((d / "szenarien.json").read_text())
except Exception as e:
    z["B/C"] = {"fehler": str(e)}
m = [l.split() for l in (d / "messung.txt").read_text().splitlines()[1:] if len(l.split()) == 7]
if m:
    f = lambda i: [float(x[i]) for x in m]
    z["System"] = {"last1_max": max(f(1)), "frei_mb_min": min(f(2)), "test_api_cgroup_mb_max": max(f(3)), "test_api_rss_mb_max": max(f(4)),
                   "live_api_rss_mb_max": max(f(5)), "volafly_s_max": max(f(6)), "messpunkte": len(m)}
try:
    z["Dienste"] = json.loads((d / "dienste.json").read_text())
except Exception:
    pass
(d / "zusammenfassung.json").write_text(json.dumps(z, indent=1, ensure_ascii=False))
print(json.dumps(z, indent=1, ensure_ascii=False))
EOF
log "fertig"
