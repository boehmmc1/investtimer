#!/usr/bin/env python3
"""Abbruchregel E-21 in die systemd-Dienste einbauen (idempotent).

Jeder oneshot-Dienst laeuft ueber deploy/zeitgrenze.py (Zeitgrenze ~3x uebliche Dauer, Haenger nach 15 Min. ohne Logzuwachs,
Abbruchmail) und bekommt TimeoutStartSec als Rueckfallgrenze (Grenze + 2 Min.), falls der Waechter selbst haengt.
Aufruf: zeitgrenzen_einbauen.py [--pruefen] DATEI...   (Repo-Kopien und /etc/systemd/system/*.service)
"""
import re
import sys
from pathlib import Path

LIVE = "/var/www/investtimer/deploy/zeitgrenze.py"
TEST = "/var/www/investtimer-test/deploy/zeitgrenze.py"
# Dienst -> (Name in der Mail, Umgebung, Grenze in Sekunden). Uebliche Dauer in Klammern (Messung 03.12.2026).
GRENZEN = {
    "investtimer-data": ("Datenabruf Marktstress", "live", 600),          # 2 s
    "investtimer-deploy": ("Deploy live", "live", 600),                  # 2 s, mit Neubau ca. 60 s
    "investtimer-test-deploy": ("Deploy test", "test", 600),             # wie live
    "investtimer-mengen": ("Mengenwaechter", "live", 600),               # 3 s
    "investtimer-og": ("Vorschaubild", "live", 600),                     # 4 s
    "investtimer-sicherung": ("Datensicherung", "live", 600),            # < 1 s
    "investtimer-statistik": ("Statistik", "live", 600),                 # 2 s
    "investtimer-wochenbericht": ("Wochenbericht", "live", 600),
    "investtimer-teilen": ("Teilen-Bilder", "live", 600),
    "investtimer-teilen-live": ("Teilen vorab", "live", 120),            # 2 s
    "investtimer-historie": ("Historie holen", "live", 600),
    "investtimer-cert": ("Zertifikat", "live", 600),
    "investtimer-speicher": ("Speicherwaechter", "live", 120),
    "investtimer-abo-erinnerung": ("Abo-Erinnerungen", "live", 600),
    "investtimer-abo-erinnerung-test": ("Abo-Erinnerungen", "test", 600),
    "investtimer-partner-bericht-test": ("Partnerbericht", "test", 600),
    "investtimer-teilen-live-test": ("Teilen vorab", "test", 120),
    "investtimer-qa-test": ("Naechtliche QA", "test", 3600),            # 27 Min.
    "investtimer-qa": ("Woechentliche Gesamtpruefung", "live", 7200),   # 56 Min. (Ausnahme E-21: woechentlich, nicht naechtlich)
}


def einbauen(text, dienst):
    name, umg, grenze = GRENZEN[dienst]
    w = TEST if umg == "test" else LIVE
    zeilen = text.splitlines()
    neu = []
    for z in zeilen:
        if z.startswith("TimeoutStartSec="):
            continue
        if z.startswith("ExecStart=") and "zeitgrenze.py" not in z:
            befehl = z[len("ExecStart="):]
            z = 'ExecStart=/usr/bin/python3 %s --name "%s" --umgebung %s --max %d -- %s' % (w, name, umg, grenze, befehl)
        neu.append(z)
        if z.startswith("ExecStart="):
            neu.append("TimeoutStartSec=%d" % (grenze + 120))
    # TimeoutStartSec nur einmal (bei mehreren ExecStart die letzte Angabe behalten)
    ts = [i for i, z in enumerate(neu) if z.startswith("TimeoutStartSec=")]
    for i in reversed(ts[:-1]):
        del neu[i]
    return "\n".join(neu) + "\n"


def main():
    pruefen = "--pruefen" in sys.argv
    for p in [Path(a) for a in sys.argv[1:] if not a.startswith("--")]:
        dienst = re.sub(r"\.service$", "", p.name)
        if dienst not in GRENZEN:
            print("uebersprungen (keine Grenze festgelegt): %s" % p)
            continue
        alt = p.read_text()
        neu = einbauen(alt, dienst)
        if alt == neu:
            print("unveraendert: %s" % p)
        elif pruefen:
            print("wuerde aendern: %s" % p)
        else:
            p.write_text(neu)
            print("geaendert: %s" % p)


if __name__ == "__main__":
    main()
