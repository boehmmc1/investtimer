#!/usr/bin/env python3
"""Nach jedem QA-Block (Nachtrag QA 03.12.2026): hat der Block keine Ergebniszeile geschrieben (Absturz, Zeitgrenze), wird ein
eigener Befund "Block abgebrochen" mit Rueckgabecode und letzten Logzeilen eingetragen. So steht im Bericht nie "nicht gelaufen"
fuer einen Block, der gestartet wurde, und die uebrigen Bloecke laufen unabhaengig weiter.
Aufruf: block_pruefen.py <ordner> <bereich> <rc> <logdatei> [<name> [<zeilen vorher>]]"""
import json
import sys
import time
from pathlib import Path

ordner, bereich, rc, log = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3]), Path(sys.argv[4])
name = sys.argv[5] if len(sys.argv) > 5 else bereich
datei = ordner / "ergebnisse.jsonl"
zeilen = [json.loads(z) for z in datei.read_text().splitlines() if z.strip()] if datei.exists() else []
vorher = int(sys.argv[6]) if len(sys.argv) > 6 else 0
eigene = [z for z in zeilen[vorher:] if z.get("bereich") == bereich]
if rc == 0 and eigene:
    sys.exit(0)
try:
    rest = log.read_text(errors="replace").splitlines()[-8:]
except OSError:
    rest = []
grund = "Zeitgrenze ueberschritten" if rc in (124, 137) else ("Rueckgabecode %d" % rc if rc else "keine Ergebniszeile")
with datei.open("a") as f:
    f.write(json.dumps({"zeit": time.strftime("%Y-%m-%dT%H:%M:%S"), "bereich": bereich,
                        "name": "%s: Block abgebrochen (%s)%s" % (name, grund, ", %d Ergebnisse vorher" % len(eigene) if eigene else ""),
                        "ok": False, "schwere": "hoch", "nachweis": str(log), "info": " | ".join(rest)[-300:]}, ensure_ascii=False) + "\n")
print("Block %s: %s" % (bereich, grund))
