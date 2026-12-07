#!/usr/bin/env python3
"""Setzt die Anbieterangaben aus deploy/anbieter.json in Dokumente mit Markierungen <!-- anbieter:anfang --> ... <!-- anbieter:ende -->
(docs/app-store.md: Haendlerangaben nach EU Digital Services Act fuer App Store Connect). Aufruf: python3 tools/anbieter_docs.py
tests/test_anbieter.py prueft, dass die Bloecke aktuell sind."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "volafly-api"))
import investtimer_anbieter as anbieter  # noqa: E402

DOKUMENTE = [ROOT / "docs" / "app-store.md"]
BLOCK = re.compile(r"(<!-- anbieter:anfang -->\n).*?(\n<!-- anbieter:ende -->)", re.S)


def haendler_md():
    d = anbieter.daten()
    return "\n".join([
        "| App Store Connect (Trader Status) | Wert |", "|---|---|",
        "| Status | Trader (Händler), %s |" % d["rolle"],
        "| Name | %s |" % d["name"],
        "| Anschrift (Address) | %s, %s %s, %s |" % (d["strasse"], d["plz"], d["ort"], d["land_en"]),
        "| E-Mail | %s |" % d["email"],
        "| Telefon (Phone) | %s |" % (d["telefon"] or "noch keine – Apple verlangt eine Telefonnummer; vor dem Eintragen in deploy/anbieter.json ergänzen"),
        "| Kontaktformular | %s |" % d["kontaktformular"]])


def aktualisieren(text):
    if not BLOCK.search(text):
        raise SystemExit("Markierungen anbieter:anfang/ende fehlen")
    return BLOCK.sub(lambda m: m.group(1) + haendler_md() + m.group(2), text)


if __name__ == "__main__":
    for p in DOKUMENTE:
        p.write_text(aktualisieren(p.read_text(encoding="utf-8")), encoding="utf-8")
        print("aktualisiert:", p.relative_to(ROOT))
