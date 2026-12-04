#!/usr/bin/env python3
"""Eine Abschlussmail nach den Nachtlaeufen (Befunde Michel 04.12.2026): setzt die Ergebnisse der Nacht in den vorbereiteten Bericht
ein (Platzhalter {NACHT}) und schickt ihn genau einmal an info@investtimer.net (Marke <bericht>.gesendet verhindert eine zweite Mail).

  abschlussmail.py <bericht.md> <nachtlauf-ordner> <qa-ordner> [--trocken]

Nachtergebnisse: Abhakliste 375/1280 (ERGEBNIS- und FEHL-Zeilen), Lighthouse nachts (Median), Testkonten (pruefen), naechtliche QA
(ergebnisse.jsonl je Schritt) und Abbrueche seit Beginn des Nachtlaufs (/var/lib/investtimer/abbruch)."""
import json
import os
import re
import sys
import time
from pathlib import Path

bericht, nacht, qa = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
trocken = "--trocken" in sys.argv
marke = bericht.with_suffix(".gesendet")
if marke.exists() and not trocken:
    print("schon gesendet:", marke.read_text().strip())
    sys.exit(0)


def lesen(p):
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


teile = ["NACHTLAUF (Ergebnisse von %s UTC)" % time.strftime("%d.%m.%Y %H:%M", time.gmtime())]
for b in ("375", "1280"):
    t = lesen(nacht / ("abhakliste-%s.log" % b))
    erg = re.findall(r"ERGEBNIS.*", t)
    fehl = [z.strip() for z in t.splitlines() if z.startswith("FEHL")]
    teile.append("- Abhakliste %s (N, J, F; Mail-Senke): %s" % (b, erg[-1] if erg else "kein Ergebnis (nicht gelaufen oder abgebrochen)"))
    teile += ["    " + z[:220] for z in fehl[:12]]
lh = lesen(nacht / "lighthouse.log")
teile.append("- Lighthouse mobil test nachts: " + (re.findall(r"MEDIAN.*", lh) or ["keine Messung"])[-1].replace("nachts-mobil ", ""))
teile += ["    " + z for z in lh.splitlines() if "Leistung" in z and "MEDIAN" not in z][:3]
tk = [z for z in lesen(nacht / "testkonten.log").splitlines() if re.match(r"^(frei|monat|jahr|gekuendigt|partner)\s", z)]
pruef = tk[-5:] if len(tk) >= 10 else tk
teile.append("- Testkonten nach dem Lauf zurueckgesetzt und gegen die Testanleitung geprueft:")
teile += ["    " + z for z in pruef] or ["    (keine Angabe)"]
qz = [json.loads(z) for z in lesen(qa / "ergebnisse.jsonl").splitlines() if z.strip()]
if qz:
    ok = sum(1 for z in qz if z.get("ok"))
    teile.append("- Naechtliche QA test (04:40 UTC, Block 1 mit Unit, Integration, Ende-zu-Ende; Bloecke 2-6 woechentlich): %d von %d gruen" % (ok, len(qz)))
    teile += ["    %s %s" % ("ok  " if z.get("ok") else "FEHL", z.get("name", "")[:200]) for z in qz]
else:
    teile.append("- Naechtliche QA test (04:40 UTC): keine Ergebnisse gefunden (%s)" % qa)
geplant = [z for z in lesen(qa / "schritte").splitlines() if z]
offen = [z for z in geplant if z not in lesen(qa / "erledigt").splitlines()]
if geplant:
    teile.append("    Schritte abgeschlossen: %d von %d%s" % (len(geplant) - len(offen), len(geplant), (" – nicht abgeschlossen: " + ", ".join(offen)) if offen else ""))
seit = time.time() - 12 * 3600
abbr = sorted(p.name for p in Path("/var/lib/investtimer/abbruch").glob("2*") if p.is_dir() and p.stat().st_mtime > seit)
teile.append("- Abbrueche in der Nacht (E-21): " + (", ".join(abbr) if abbr else "keine"))
nacht_text = "\n".join(teile)

text = lesen(bericht).replace("{NACHT}", nacht_text)
(bericht.with_name(bericht.stem + "-final.md")).write_text(text, encoding="utf-8")
betreff = "InvestTimer – Befunde 04.12.: Abschlussbericht mit Nachtlauf"
if trocken:
    print(text)
    sys.exit(0)
sys.path.insert(0, os.environ.get("INVESTTIMER_API_DIR", "/root/volafly-chat"))
import investtimer_mailversand as mv  # noqa: E402
ok, status, mid = mv.resend_post({"from": "InvestTimer Betrieb <alarm@investtimer.net>", "to": ["info@investtimer.net"],
                                  "subject": betreff, "text": text}, "bericht")
print("gesendet" if ok else "FEHLER", status, mid)
if ok:
    marke.write_text("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()), mid))
sys.exit(0 if ok else 1)
