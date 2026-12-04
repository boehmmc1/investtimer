#!/usr/bin/env python3
"""Fasst ergebnisse.jsonl eines QA-Laufs zusammen: Ampel je Bereich (rot: kritischer/hoher Befund, gelb: mittlerer/niedriger,
gruen: nur bestanden/Hinweise), Befundliste. Aufruf: bericht.py <ordner> [--mail] -> kurzbericht.md (und Mail an info@investtimer.net)."""
import collections
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
import urllib.request
from pathlib import Path

ordner = Path(sys.argv[1])
zeilen = [json.loads(z) for z in (ordner / "ergebnisse.jsonl").read_text().splitlines() if z.strip()]
BEREICHE = ["1 Funktion", "2 Daten", "3 Sicherheit", "4 Datenschutz", "5 Qualitaet", "6 Betrieb"]
RANG = {"kritisch": 3, "hoch": 3, "mittel": 2, "niedrig": 2}
je = collections.defaultdict(list)
for z in zeilen:
    je[z["bereich"]].append(z)
# Prioritaet je Befund (Nachtrag QA 03.12.2026): P1 live kaputt oder Daten/Zahlung/Login betroffen, P2 test kaputt oder blockiert,
# P3 Schoenheitsfehler. Umgebung: Lauf der Testumgebung (QA_BETREFF_PRAEFIX "TEST ..." bzw. QA_SEITE test) oder live.
UMGEBUNG = "test" if os.environ.get("QA_BETREFF_PRAEFIX", "").startswith("TEST") or "test." in os.environ.get("QA_SEITE", "") else "live"
KERN = re.compile(r"zahl|stripe|abo|bestell|login|anmeld|konto|passw|token|sicherung|datenverlust|lösch|loesch|daten", re.I)


def prio(z):
    if z.get("prio") in ("P1", "P2", "P3"):
        return z["prio"]
    hoch = z["schwere"] in ("kritisch", "hoch")
    if UMGEBUNG == "live":
        return "P1" if hoch or (KERN.search(z["name"] + " " + z["bereich"]) and z["schwere"] == "mittel") else "P3"
    return "P2" if hoch or z["name"].split(": ", 1)[-1].startswith("BLOCK") else "P3"


def geplant_fuer():
    """Naechster Lauf der woechentlichen Gesamtpruefung (investtimer-qa.timer), sonst naechster Sonntag 05:00 UTC."""
    try:
        t = subprocess.run(["systemctl", "show", "investtimer-qa.timer", "-p", "NextElapseUSecRealtime", "--value"], capture_output=True,
                           text=True, timeout=10).stdout.split()
        return datetime.strptime(t[1], "%Y-%m-%d").strftime("%d.%m.%Y") + " (Sonntag, wöchentliche Gesamtprüfung)"
    except Exception:
        h = datetime.now(timezone.utc)
        return (h + timedelta(days=(6 - h.weekday()) % 7 or 7)).strftime("%d.%m.%Y") + " (Sonntag, wöchentliche Gesamtprüfung)"


# Bloecke, die in diesem Lauf absichtlich nicht vorgesehen sind (naechtlicher Testlauf: nur 1 Funktion; Rest woechentlich)
GEPLANT = {b.strip() for b in os.environ.get("QA_BLOECKE_WOECHENTLICH", "").split(",") if b.strip()}
aus = ["# InvestTimer QA-Kurzbericht · %s (%s)" % (ordner.name, UMGEBUNG), ""]
gesamt = 0
for b in BEREICHE:
    e = je.get(b, [])
    if not e:
        aus.append("- **%s**: geplant für %s" % (b, geplant_fuer()) if b in GEPLANT or b[0] in GEPLANT else
                   "- **%s**: nicht gelaufen (in diesem Lauf nicht vorgesehen)" % b)
        continue
    befunde = [z for z in e if not z["ok"] and z["schwere"] != "info"]
    stufe = max([RANG.get(z["schwere"], 0) for z in befunde] or [0])
    gesamt = max(gesamt, stufe)
    ampel = {0: "grün", 2: "gelb", 3: "rot"}[stufe]
    aus.append("- **%s**: %s – %d bestanden, %d Befunde, %d Hinweise" % (b, ampel, sum(z["ok"] for z in e), len(befunde),
                                                                         sum(1 for z in e if not z["ok"] and z["schwere"] == "info")))
befunde_alle = [z for z in zeilen if not z["ok"] and z["schwere"] != "info"]
hoechste = min([prio(z) for z in befunde_alle] or ["ohne Befund"])
aus += ["", "## Befunde (höchste Priorität: %s)" % hoechste, "", "P1 live kaputt oder Daten/Zahlung/Login betroffen · P2 test kaputt oder blockiert · P3 Schönheitsfehler", ""]
for z in sorted(befunde_alle, key=lambda z: (prio(z), -RANG.get(z["schwere"], 0), z["bereich"])):
    aus.append("- **%s** [%s] %s · %s%s" % (prio(z), z["schwere"], z["bereich"], z["name"], (" → " + z["info"][:200]) if z["info"] else ""))
aus += ["", "## Hinweise", ""] + ["- %s · %s" % (z["bereich"], z["name"]) for z in zeilen if not z["ok"] and z["schwere"] == "info"]
# Mengenwaechter (Folgeauftrag 03.12.2026, 3a): letzter Stand und Wochenhoechstwerte
try:
    stand = json.loads(Path(os.environ.get("IT_MENGEN_DIR", "/var/lib/investtimer/mengen")).joinpath("stand.json").read_text())
    vl = Path(os.environ.get("IT_MENGEN_DIR", "/var/lib/investtimer/mengen")).joinpath("verlauf.jsonl")
    woche = [json.loads(z) for z in vl.read_text().splitlines()[-7:]] if vl.exists() else []
    t = stand.get("tarife", {})
    aus += ["", "## Mengen und Grenzen (Mengenwächter, Stand %s UTC)" % stand.get("zeit", "?")[:16].replace("T", " "), "",
            "Tarife: Resend %s, Supabase %s, Anthropic-Grenze %s € im Monat" % (t.get("resend", {}).get("plan"), t.get("supabase", {}).get("plan"),
                                                                                 t.get("anthropic", {}).get("monatEur")), ""]
    for w in stand.get("werte", []):
        hoch = max([d["werte"].get(w["schluessel"]) or 0 for d in woche] or [0])
        anteil = "–" if w.get("anteil") is None else "%d %%" % round(w["anteil"] * 100)
        aus.append("- %s: %s von %s (%s), Höchstwert 7 Tage %s%s" % (w["name"], w.get("wert"), w.get("grenze") or "–", anteil, hoch,
                                                                    " ⚠ ab 70 %" if (w.get("anteil") or 0) >= 0.7 else ""))
except (OSError, ValueError):
    aus += ["", "## Mengen und Grenzen", "", "- kein Stand des Mengenwächters vorhanden"]
text = "\n".join(aus) + "\n"
(ordner / "kurzbericht.md").write_text(text)
print(text)
if "--mail" in sys.argv and os.environ.get("QA_MAIL_TROCKEN") == "1":  # Probelauf: Bericht nur schreiben
    print("(trocken) Kurzbericht nicht verschickt:", ordner / "kurzbericht.md")
elif "--mail" in sys.argv:
    key = open("/root/.investtimer/resend-key").read().strip()
    ampel = {0: "grün", 2: "gelb", 3: "rot"}[gesamt]
    req = urllib.request.Request("https://api.resend.com/emails", method="POST",
                                 headers={"Authorization": "Bearer " + key, "Content-Type": "application/json", "User-Agent": "investtimer-qa"},
                                 data=json.dumps({"from": "InvestTimer QA <alarm@investtimer.net>", "to": [os.environ.get("QA_MAIL_AN", "info@investtimer.net")],
                                                  "subject": "[%s] %sInvestTimer QA-Kurzbericht – %s (%s)" % (hoechste, os.environ.get("QA_BETREFF_PRAEFIX", ""), ordner.name, ampel),
                                                  "text": text}).encode())
    print("Mail:", json.load(urllib.request.urlopen(req, timeout=20)).get("id"))
