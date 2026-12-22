#!/bin/bash
# Nachtschicht einbauen oder aktualisieren (E-42). Die laufende Kopie liegt ausserhalb des Repos, damit ein Push sie nie von selbst aendert.
set -euo pipefail
cd "$(dirname "$0")"
Z=/usr/local/lib/investtimer-nachtschicht
id investtimer-nacht >/dev/null 2>&1 || useradd --system --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin investtimer-nacht
install -d -m 755 "$Z"; install -d -m 711 /var/lib/investtimer-nacht; install -d -m 700 /root/investtimer-nachtschicht
[ -e "$Z/claude" ] || { printf '#!/bin/sh\n' > "$Z/claude"; chmod 755 "$Z/claude"; }   # Platzhalter, in der Kiste liegt dort das echte Programm
install -m 644 nachtschicht.py "$Z/nachtschicht.py"
# Demo-Konto fuer die Apple-Pruefung (liegt nur auf Branch app); fehlt es, wird es nachts neu angelegt
git fetch -q origin app && git show origin/app:deploy/app_review_konto.py > "$Z/app_review_konto.py"
[ -e /root/investtimer-nachtschicht/auftraege.md ] || printf '%s\n' '# Aufträge für die Nachtschicht' '' 'Eine Zeile je Auftrag. Ohne Angabe: P2, nur Testumgebung.' '' 'Beispiele (ohne Kästchen zählen sie nicht):' '    P2 Text des Auftrags' '    P2 App: Auftrag für die iPhone-App' '    P1 Fehler live: was auf investtimer.net kaputt ist' '' > /root/investtimer-nachtschicht/auftraege.md
for u in investtimer-nachtschicht investtimer-nachtschicht-mail; do install -m 644 "$u.service" "$u.timer" /etc/systemd/system/; done
systemctl daemon-reload
systemctl enable --now investtimer-nachtschicht.timer investtimer-nachtschicht-mail.timer
