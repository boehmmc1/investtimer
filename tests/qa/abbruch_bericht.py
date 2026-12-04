#!/usr/bin/env python3
"""QA-Kurzbericht auch nach einem Abbruch (Nachtrag QA 04.12.2026). Wird von deploy/zeitgrenze.py --nach-abbruch aufgerufen.
Liest den Ordner des laufenden Laufs aus /var/lib/investtimer/qa-test/aktuell (oder Argument), traegt den abgebrochenen Schritt
(Grund aus ZEITGRENZE_GRUND) und die nicht mehr gelaufenen Schritte als Befunde ein und verschickt den Kurzbericht mit dem Stand je Block.
Aufruf: abbruch_bericht.py [<ordner>]"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

AKTUELL = Path(os.environ.get("QA_AKTUELL", "/var/lib/investtimer/qa-test/aktuell"))
ordner = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(AKTUELL.read_text().strip())
lesen = lambda n: (ordner / n).read_text(encoding="utf-8").strip() if (ordner / n).exists() else ""
schritt = lesen("schritt") or "unbekannt"
geplant = [z for z in lesen("schritte").splitlines() if z]
erledigt = set(lesen("erledigt").splitlines())
grund = os.environ.get("ZEITGRENZE_GRUND", "abgebrochen")
jetzt = time.strftime("%Y-%m-%dT%H:%M:%S")
with (ordner / "ergebnisse.jsonl").open("a") as f:
    f.write(json.dumps({"zeit": jetzt, "bereich": "1 Funktion", "name": "Naechtliche QA abgebrochen im Schritt %s (%s)" % (schritt, grund),
                        "ok": False, "schwere": "hoch", "nachweis": str(ordner), "info": "Abbruchregel E-21, Dauer %s s" % os.environ.get("ZEITGRENZE_DAUER", "?")},
                       ensure_ascii=False) + "\n")
    for s in geplant:
        if s not in erledigt and s != schritt:
            f.write(json.dumps({"zeit": jetzt, "bereich": "1 Funktion", "name": "%s: nicht gelaufen (Abbruch vorher)" % s, "ok": False,
                                "schwere": "mittel", "nachweis": str(ordner), "info": ""}, ensure_ascii=False) + "\n")
try:  # Einstellungen des abgebrochenen Laufs (Umgebung test, woechentliche Bloecke "geplant fuer")
    os.environ.update(json.loads(lesen("umgebung.json") or "{}"))
except ValueError:
    pass
py = "/opt/investtimer-qa/venv/bin/python" if Path("/opt/investtimer-qa/venv/bin/python").exists() else sys.executable
r = subprocess.run([py, str(Path(__file__).with_name("bericht.py")), str(ordner), "--mail"], capture_output=True, text=True, timeout=240)
print("Kurzbericht nach Abbruch:", r.returncode, (r.stdout + r.stderr)[-300:])
