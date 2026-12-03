#!/usr/bin/env python3
"""Lasttest Testumgebung, Szenarien B und C (Folgeauftrag 03.12.2026, 3d). Nur gegen test.investtimer.net.
  B  Anmeldungen: N neue Konten in M Minuten, gleichmaessig verteilt. Je Anmeldung: Konto + 6-stelliger Code ueber die Admin-API
     (generate_link verschickt keine Mail = Mailversand simuliert), Code pruefen (/auth/v1/verify, echter Supabase-Weg),
     danach die Aufrufe der Seite nach dem Anmelden (/api/konto, /api/alarme, /api/aktuell, /api/historie).
  C  KI: K freie Fragen je Minute ueber die Konten (Testinstanz mit nachgebauter KI, siehe testumgebung_dienste.py).
Ergebnis: <ausgabe>/szenarien.json (je Aufrufart Anzahl, Fehler, Median, p95, max). Konten werden am Ende geloescht.
Aufruf: anmeldungen_ki.py <ausgabe> [--anmeldungen 50] [--minuten 10] [--ki-je-minute 30]"""
import json
import os
import random
import secrets
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "qa"))
os.environ.setdefault("QA_SEITE", "https://test.investtimer.net")
import gemeinsam as g  # noqa: E402

SEITE = "https://test.investtimer.net"
AUS = Path(sys.argv[1])
arg = lambda n, s: int(sys.argv[sys.argv.index(n) + 1]) if n in sys.argv else s
N, MIN, KI = arg("--anmeldungen", 50), arg("--minuten", 10), arg("--ki-je-minute", 30)
MESS = {}
SPERRE = threading.Lock()
KONTEN = []
FRAGEN = ["Wie hoch ist der Marktstress heute und warum?", "Was treibt den Wert gerade?", "Ist das ein ruhiger Markt?",
          "Wie war es letzte Woche im Vergleich?", "Welche Bereiche sind gerade angespannt?", "Was bedeutet der Wert für mich?"]


def messen(art, dauer, ok, status):
    with SPERRE:
        m = MESS.setdefault(art, {"zeiten": [], "fehler": 0, "status": {}})
        m["zeiten"].append(dauer)
        m["fehler"] += 0 if ok else 1
        m["status"][str(status)] = m["status"].get(str(status), 0) + 1


def aufruf(art, methode, url, daten=None, kopf=None, ok_status=(200,), timeout=60):
    t0 = time.time()
    req = urllib.request.Request(url, method=methode, data=None if daten is None else json.dumps(daten).encode(),
                                 headers={"User-Agent": "investtimer-lasttest", "Content-Type": "application/json", **(kopf or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body, status = r.read(), r.status
    except urllib.error.HTTPError as e:
        body, status = e.read(), e.code
    except Exception as e:
        body, status = b"", type(e).__name__
    messen(art, time.time() - t0, status in ok_status, status)
    try:
        return status, json.loads(body or b"{}")
    except ValueError:
        return status, {}


def anmeldung(i):
    url, anon = g.auth_url()
    email = "last-%d-%s@investtimer.net" % (int(time.time()), secrets.token_hex(3))
    c, d = aufruf("B1 Konto + Code (Admin, ohne Mail)", "POST", url + "/auth/v1/admin/generate_link", {"type": "magiclink", "email": email},
                  g._admin_kopf())
    otp = d.get("email_otp") or (d.get("properties") or {}).get("email_otp")
    uid = d.get("id") or (d.get("user") or {}).get("id")
    if not otp:
        return
    with SPERRE:
        KONTEN.append({"id": uid, "email": email})
    c, t = aufruf("B2 Code pruefen (Supabase verify)", "POST", url + "/auth/v1/verify", {"type": "email", "email": email, "token": otp}, {"apikey": anon})
    if c != 200:
        c, t = aufruf("B2 Code pruefen (Supabase verify)", "POST", url + "/auth/v1/verify", {"type": "magiclink", "email": email, "token": otp}, {"apikey": anon})
    tok = t.get("access_token")
    if not tok:
        return
    # Testumgebung: Premium-Pflicht an, ohne Premium keine eigene KI-Frage (Lauf 03.12. vorher: 300x 429 "konto").
    # Lastkonten fuer die Dauer des Laufs auf Premium (ohne Verlaengerung, nur konto.db der Testinstanz; testkonto_weg raeumt auf)
    g.premium_test(uid)
    with SPERRE:
        KONTEN[-1]["token"] = tok
    k = {"Authorization": "Bearer " + tok}
    aufruf("B3 /api/konto", "GET", SEITE + "/api/konto", kopf=k)
    aufruf("B3 /api/alarme", "GET", SEITE + "/api/alarme", kopf=k)
    aufruf("B3 /api/aktuell", "GET", SEITE + "/api/aktuell", kopf=k, ok_status=(200, 403))
    aufruf("B3 /api/historie", "GET", SEITE + "/api/historie", kopf=k, ok_status=(200, 403))


def ki_frage(n):
    with SPERRE:
        mit = [x for x in KONTEN if x.get("token")]
    if not mit:
        return
    k = random.choice(mit)
    aufruf("C KI-Frage (frei, Testantwort)", "POST", SEITE + "/api/chat",
           {"frage": "%s (Lasttest %d)" % (random.choice(FRAGEN), n), "verlauf": [], "sprache": "de"},
           {"Authorization": "Bearer " + k["token"]}, timeout=90)


def main():
    AUS.mkdir(parents=True, exist_ok=True)
    start = time.time()
    dauer = MIN * 60
    faeden = []
    # 3 Konten vorab, damit die KI-Fragen sofort starten koennen
    for i in range(3):
        anmeldung(i)
    plan_b = [start + dauer * i / max(N - 3, 1) for i in range(N - 3)]
    plan_c = [start + 60 * i / KI for i in range(KI * MIN)]
    ereignisse = sorted([(t, "b", i) for i, t in enumerate(plan_b)] + [(t, "c", i) for i, t in enumerate(plan_c)])
    for t, art, i in ereignisse:
        w = t - time.time()
        if w > 0:
            time.sleep(w)
        f = threading.Thread(target=anmeldung if art == "b" else ki_frage, args=(i,), daemon=True)
        f.start()
        faeden.append(f)
    for f in faeden:
        f.join(120)
    erg = {}
    for art, m in sorted(MESS.items()):
        z = sorted(m["zeiten"])
        erg[art] = {"anzahl": len(z), "fehler": m["fehler"], "status": m["status"], "median": round(statistics.median(z), 3),
                    "p95": round(z[min(len(z) - 1, int(len(z) * 0.95))], 3), "max": round(z[-1], 3)}
    erg["_dauer_s"] = round(time.time() - start)
    erg["_konten"] = len(KONTEN)
    (AUS / "szenarien.json").write_text(json.dumps(erg, indent=1, ensure_ascii=False))
    print(json.dumps(erg, indent=1, ensure_ascii=False))
    # aufraeumen: Konten loeschen (Testkonten)
    for k in KONTEN:
        try:
            if k.get("token"):
                aufruf("Z Konto loeschen (API)", "POST", SEITE + "/api/konto/loeschen", {"bestaetigung": "löschen"}, {"Authorization": "Bearer " + k["token"]},
                       ok_status=(200, 404, 400))
            g.testkonto_weg(k["id"])
        except Exception:
            pass


if __name__ == "__main__":
    main()
