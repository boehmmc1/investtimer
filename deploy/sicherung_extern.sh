#!/bin/bash
# Verschluesselte Sicherung ausser Haus mit restic (Auftrag F3, 07.12.2026, E-37).
#
# Ziel:     /root/.investtimer/backup.env (Rechte 600) mit RESTIC_REPOSITORY und Zugangsdaten des externen Speichers.
#           Fehlt die Datei, laeuft die Sicherung gegen das lokale Test-Repo /var/backups/restic-test (nur Probe, kein zweiter Ort).
#           Sobald die Datei existiert, wird automatisch extern gesichert ("scharf"): beim ersten externen Lauf Repo anlegen,
#           sichern, Wiederherstellung pruefen und Michel das Ergebnis per Mail melden.
# Passwort: /root/.investtimer/restic-passwort (600), einmal erzeugt; ohne dieses Passwort ist die Sicherung nicht lesbar.
# Inhalt:   /etc (systemd-Units, nginx, ssh), /root/.investtimer, /root/volafly-chat (ohne venv/Caches/Sicherungskopien),
#           /var/www (ohne node_modules), Repos und Volafly-Werkzeuge unter /root (ohne node_modules/venv), /var/backups/investtimer
#           (konsistente DB-Kopien aus server/sichern.sh, 03:15), /var/lib/investtimer ohne neu erzeugbare Bilder und Testprotokolle,
#           crontab.
# Aufbewahrung: 7 taeglich, 4 woechentlich, 6 monatlich.
# Aufruf:   sicherung_extern.sh [--wiederherstellen-pruefen]
set -euo pipefail
GEHEIM=/root/.investtimer
PW=$GEHEIM/restic-passwort
ENV=$GEHEIM/backup.env
STAND=/var/lib/investtimer/sicherung-extern
mkdir -p "$STAND"; chmod 700 "$STAND"
umask 077
if [ ! -s "$PW" ]; then
  head -c 48 /dev/urandom | base64 | tr -d '\n=+/' > "$PW"; chmod 600 "$PW"
  echo "Sicherungs-Passwort neu erzeugt: $PW"
fi
export RESTIC_PASSWORD_FILE=$PW
SFTP_OPT=()
if [ -f "$ENV" ]; then
  [ "$(stat -c %a "$ENV")" = 600 ] || { echo "backup.env muss Rechte 600 haben"; exit 2; }
  set -a; . "$ENV"; set +a
  ART=extern
  # Hetzner Storage Box: nur STORAGEBOX_USER=u123456 noetig; Schluessel /root/.investtimer/backup_ed25519 (oeffentlicher Teil
  # muss in der Storage Box hinterlegt sein), Port 23, Ordner /investtimer
  if [ -n "${STORAGEBOX_USER:-}" ] && [ -z "${RESTIC_REPOSITORY:-}" ]; then
    H="${STORAGEBOX_USER}.your-storagebox.de"
    export RESTIC_REPOSITORY="sftp:${STORAGEBOX_USER}@${H}:investtimer"
    SFTP_OPT=(-o "sftp.command=ssh -i $GEHEIM/backup_ed25519 -p 23 -o StrictHostKeyChecking=accept-new -o BatchMode=yes ${STORAGEBOX_USER}@${H} -s sftp")
  fi
else
  export RESTIC_REPOSITORY=/var/backups/restic-test
  ART=lokal-test
fi
: "${RESTIC_REPOSITORY:?RESTIC_REPOSITORY fehlt in backup.env}"
echo "$(date -u '+%F %T') Sicherung $ART"
restic "${SFTP_OPT[@]}" snapshots --quiet >/dev/null 2>&1 || { echo "Repo anlegen"; restic "${SFTP_OPT[@]}" init; }

pruefen() {  # Wiederherstellung in ein Testverzeichnis, Vergleich mit dem Original
  local Z=/var/tmp/restic-wiederherstellung-test
  rm -rf "$Z"; mkdir -p "$Z"
  restic "${SFTP_OPT[@]}" restore latest --target "$Z" --include /root/.investtimer --include /etc/nginx/sites-available --include /var/backups/investtimer --quiet
  local abw; abw=$( { diff -rq /etc/nginx/sites-available "$Z/etc/nginx/sites-available" || true; } | wc -l)
  abw=$((abw + $( { diff -rq /root/.investtimer "$Z/root/.investtimer" || true; } | { grep -v "restic-passwort\|backup.env" || true; } | wc -l)))
  local n; n=$(find "$Z" -type f | wc -l)
  rm -rf "$Z"
  echo "Wiederherstellung: $n Dateien, $abw Abweichungen"
  [ "$abw" = 0 ] && [ "$n" -gt 5 ]
}
if [ "${1:-}" = --wiederherstellen-pruefen ]; then pruefen; exit $?; fi

crontab -l > /var/backups/crontab-root.txt 2>/dev/null || true
AUSNAHMEN=(--exclude '/root/volafly-chat/venv' --exclude '**/__pycache__' --exclude '**/node_modules' --exclude '**/.venv'
           --exclude '**/venv' --exclude '/root/volafly-chat/*.bak-*' --exclude '**/.cache'
           --exclude '/var/lib/investtimer/teilen' --exclude '/var/lib/investtimer/og' --exclude '/var/lib/investtimer/qa'
           --exclude '/var/lib/investtimer/qa-test' --exclude '/var/lib/investtimer/nachtlauf' --exclude '/var/lib/investtimer/abbruch/bilder'
           --exclude '/var/lib/investtimer/speicher-diag' --exclude '/var/www/**/public/media/*.mp4')
QUELLEN=(/etc /root/.investtimer /root/volafly-chat /var/www /var/backups/investtimer /var/backups/crontab-root.txt /var/lib/investtimer
         /var/lib/investtimer-test /root/investtimer-ki-halbmond /root/investtimer-main-stand /root/investtimer-test-api
         /root/volafly-scraper /root/volafly-agent /root/volafly-wissensbasis /root/auftrag-investtimer.md /root/.claude/projects)
VORHANDEN=(); for q in "${QUELLEN[@]}"; do [ -e "$q" ] && VORHANDEN+=("$q"); done
nice -n 10 ionice -c2 -n7 restic "${SFTP_OPT[@]}" backup --quiet --tag investtimer "${AUSNAHMEN[@]}" "${VORHANDEN[@]}"
restic "${SFTP_OPT[@]}" forget --quiet --prune --keep-daily 7 --keep-weekly 4 --keep-monthly 6
[ "$(date -u +%u)" = 7 ] && restic "${SFTP_OPT[@]}" check --read-data-subset=1/10 --quiet

if [ "$ART" = extern ] && [ ! -f "$STAND/scharf" ]; then
  # erster externer Lauf: Wiederherstellung pruefen und melden (einmal)
  if pruefen > "$STAND/erster-lauf.txt" 2>&1; then ok=ja; else ok=nein; fi
  restic "${SFTP_OPT[@]}" snapshots --compact >> "$STAND/erster-lauf.txt" 2>&1 || true
  date -u '+%F %T UTC' > "$STAND/scharf"
  python3 - "$ok" "$STAND/erster-lauf.txt" <<'P'
import sys
sys.path.insert(0, "/root/volafly-chat")
import investtimer_mailversand as mv
ok, datei = sys.argv[1], sys.argv[2]
mv.resend_post({"from": mv.ABSENDER_BETRIEB, "to": [mv.AN_MICHEL],
                "subject": "InvestTimer Betrieb: Sicherung ausser Haus ist scharf (%s)" % ("Wiederherstellung ok" if ok == "ja" else "Wiederherstellung FEHLER"),
                "text": "Die naechtliche Sicherung laeuft jetzt gegen den externen Speicher aus /root/.investtimer/backup.env.\n\n" + open(datei).read()
                + "\n\nPasswort: liegt in /root/.investtimer/restic-passwort (bitte zusaetzlich im Passwort-Manager sichern)."}, "betrieb")
P
fi
restic "${SFTP_OPT[@]}" snapshots --compact --latest 1 2>/dev/null | tail -3 || restic "${SFTP_OPT[@]}" snapshots --compact --last 1 | tail -3
echo "$(date -u '+%F %T') fertig ($ART)"
