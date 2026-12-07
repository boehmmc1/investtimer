#!/usr/bin/env python3
"""Monatsbericht Partnerprogramm (Gesamtauftrag 02.12.2026, Block F). Timer am 5. fuer den Vormonat.

Je Code: neue Testphasen, zahlende Kunden, Nettoumsatz, Erstattungen, Provision, Auszahlung, Uebertrag. Je Partner eine CSV ohne
personenbezogene Kundendaten (Rechnungen nur als Pseudonym) und ein Gutschrift-Entwurf als PDF (als ENTWURF markiert). Mail an
info@investtimer.net (Testumgebung: ueber den Mailfilter, Betreff [TEST]). Daten aus konto.db (partner_kunde) und Stripe (Rechnungen).

  python3 server/partner_bericht.py [--monat JJJJ-MM] [--ohne-mail] [--ordner DIR] [--trocken]
Umgebung: INVESTTIMER_KONTO_DB, IT_STRIPE_DATEI (stripe | stripe-test), IT_RESEND_API, IT_ENV_DATEI (IT_KLEINUNTERNEHMER)."""
import argparse
import base64
import csv
import hashlib
import html
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "volafly-api"))
import investtimer_anbieter as _anbieter  # noqa: E402  Anbieterangaben (E-35)
import investtimer_abo as abo  # noqa: E402

GEHEIM = os.environ.get("IT_GEHEIM_DIR", "/root/.investtimer")


def schalter(name):
    wert = os.environ.get(name)
    if wert is None:
        try:
            for z in open(os.environ.get("IT_ENV_DATEI", "/root/volafly-chat/.env")):
                if z.strip().startswith(name + "="):
                    wert = z.split("=", 1)[1].strip()
        except OSError:
            pass
    return wert == "1"


def stripe(pfad, felder=None):
    s = json.load(open(os.path.join(GEHEIM, (os.environ.get("IT_STRIPE_DATEI") or "stripe") + ".json")))
    url = "https://api.stripe.com/v1/" + pfad + ("?" + urllib.parse.urlencode(felder or {}, doseq=True) if felder else "")
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + s["secret"], "Stripe-Version": "2024-06-20"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def monat_grenzen(monat):
    a = datetime.strptime(monat + "-01", "%Y-%m-%d").replace(tzinfo=timezone.utc)
    b = (a + timedelta(days=32)).replace(day=1)
    return int(a.timestamp()), int(b.timestamp())


def pseudonym(x):
    return hashlib.sha256(("investtimer-partner:" + x).encode()).hexdigest()[:10]


def rechnungen_je_code():
    """Alle bezahlten Rechnungen der Partner-Kunden: [{id, code, bezahlt, brutto_cent, steuer_cent, erstattet_cent, erstattet_am, kunde_start}]"""
    with abo.verbinden() as db:
        kunden = [dict(r) for r in db.execute("SELECT * FROM partner_kunde WHERE stripe_abo IS NOT NULL")]
    aus = []
    for k in kunden:
        try:
            a = stripe("subscriptions/" + k["stripe_abo"])
            liste = stripe("invoices", {"subscription": k["stripe_abo"], "status": "paid", "limit": 100})
        except Exception as e:
            print("Stripe:", k["code"], type(e).__name__, file=sys.stderr)
            continue
        start = int(a.get("start_date") or a.get("created"))
        for r in liste.get("data", []):
            if not r.get("amount_paid"):
                continue
            bezahlt = int((r.get("status_transitions") or {}).get("paid_at") or r["created"])
            erst, erst_am = 0, None
            if r.get("charge"):
                ch = stripe("charges/" + r["charge"], {"expand[]": "refunds"})
                erst = ch.get("amount_refunded") or 0
                if erst:
                    erst_am = max(x["created"] for x in (ch.get("refunds") or {}).get("data", [])) if (ch.get("refunds") or {}).get("data") else bezahlt
            steuer = sum(t.get("amount", 0) for t in (r.get("total_tax_amounts") or [])) or None
            aus.append({"id": r["id"], "code": k["code"], "kunde": k["uid"], "bezahlt": bezahlt, "brutto_cent": r["amount_paid"],
                        "steuer_cent": steuer, "erstattet_cent": erst, "erstattet_am": erst_am, "kunde_start": start})
    return aus, kunden


def gutschrift_html(partner, monat, zeile, posten):
    e = lambda x: html.escape(str(x))
    reihen = "".join("<tr><td>%s</td><td>%s</td><td>%s</td><td style='text-align:right'>%s</td><td style='text-align:right'>%s</td></tr>" % (
        e(p["datum"]), e(p["beleg"]), e(p["art"]), e(abo.euro(p["netto_cent"])), e(abo.euro(p["provision_cent"]))) for p in posten)
    return """<!doctype html><html lang="de"><meta charset="utf-8"><style>body{font:12px/1.5 Arial,sans-serif;margin:32px;color:#1c2f2b}
h1{font-size:20px}.entwurf{color:#a24524;font-weight:700;border:2px solid #a24524;padding:6px 10px;display:inline-block}
table{border-collapse:collapse;width:100%%;margin-top:12px}td,th{border:1px solid #ccc;padding:4px 6px;text-align:left}</style>
<p class="entwurf">ENTWURF – keine gültige Gutschrift, vor Versand prüfen</p>
<h1>Gutschrift Partnerprovision %s</h1>
<p>Aussteller: %s, %s [PRÜFEN: Steuernummer/USt-IdNr.]<br>Empfänger: %s (%s), Partner-Code %s<br>
Gutschrift-Nr.: [vergeben bei Versand] · Datum: %s · Leistungszeitraum: %s</p>
<table><tr><th>Datum</th><th>Beleg (Pseudonym)</th><th>Art</th><th>Nettoumsatz</th><th>Provision 30 %%</th></tr>%s</table>
<p>Provision im Monat: %s · Übertrag aus Vormonat: %s · <b>Auszahlung: %s</b> · Übertrag in den Folgemonat: %s</p>
<p>Abrechnung per Gutschrift nach § 14 Abs. 2 Satz 2 UStG. [PRÜFEN: Umsatzsteuer des Partners (Kleinunternehmer/Regelbesteuerung), Pflichtangaben § 14 Abs. 4 UStG]</p>
</html>""" % (e(monat), e(_anbieter.daten()["name"]), e(_anbieter.anschrift()), e(partner["name"]), e(partner.get("mail") or "—"), e(partner["code"]), datetime.now(timezone.utc).strftime("%d.%m.%Y"),
              e(monat), reihen or "<tr><td colspan=5>keine Posten</td></tr>", e(abo.euro(zeile["provision"])), e(abo.euro(zeile["uebertrag_vorher"])),
              e(abo.euro(zeile["auszahlung"])), e(abo.euro(zeile["uebertrag"])))


def pdf(html_text, ziel):
    """Chrome headless (wie server/teilen_bilder.py). Ohne Chrome: nur HTML."""
    chrome = shutil.which("google-chrome") or "/usr/bin/google-chrome"
    with tempfile.TemporaryDirectory() as d:
        quelle = Path(d) / "g.html"
        quelle.write_text(html_text, encoding="utf-8")
        try:
            subprocess.run([chrome, "--headless=new", "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer", "--user-data-dir=" + d + "/p",
                            "--print-to-pdf=" + str(ziel), quelle.as_uri()], capture_output=True, timeout=90, check=True)
            return Path(ziel).exists()
        except Exception as e:
            print("PDF:", type(e).__name__, file=sys.stderr)
            return False


def bericht(monat, ordner, trocken=False):
    klein = schalter("IT_KLEINUNTERNEHMER")
    von, bis = monat_grenzen(monat)
    rechnungen, kunden = rechnungen_je_code()
    with abo.verbinden() as db:
        schon = {r[0] for r in db.execute("SELECT rechnung FROM partner_posten WHERE monat<>?", (monat,))}
    zeilen, anhaenge = [], []
    for p in abo.partner_liste():
        code = p["code"]
        eigene = [r for r in rechnungen if r["code"] == code]
        neu, verr = abo.provision_monat(eigene, monat, klein)
        neu = [x for x in neu if x["id"] not in schon]
        prov = sum(x["provision_cent"] for x in neu) + sum(x["provision_cent"] for x in verr)
        vorher = abo.uebertrag_vorher(code, monat)
        ausz, uebertrag = abo.auszahlung(vorher, prov)
        im_monat = [r for r in eigene if von <= r["bezahlt"] < bis]
        zeile = {"code": code, "partner": p["name"], "testphasen": sum(1 for k in kunden if k["code"] == code and von * 1000 <= k["eingeloest"] < bis * 1000)
                 + 0, "zahlende": len({r["kunde"] for r in im_monat}),
                 "netto": sum(abo.netto_cent(r["brutto_cent"], r.get("steuer_cent"), klein) for r in im_monat),
                 "erstattungen": sum(r["erstattet_cent"] for r in eigene if r.get("erstattet_am") and von <= r["erstattet_am"] < bis),
                 "provision": prov, "uebertrag_vorher": vorher, "auszahlung": ausz, "uebertrag": uebertrag}
        # Testphasen auch ohne Abo-Verknuepfung zaehlen (Code eingeloest, Abo evtl. noch offen)
        with abo.verbinden() as db:
            zeile["testphasen"] = db.execute("SELECT COUNT(*) FROM partner_kunde WHERE code=? AND eingeloest>=? AND eingeloest<?",
                                             (code, von * 1000, bis * 1000)).fetchone()[0]
        zeilen.append(zeile)
        posten = [{"datum": datetime.fromtimestamp(x["bezahlt"], timezone.utc).strftime("%d.%m.%Y"), "beleg": pseudonym(x["id"]),
                   "art": "Rechnung" if x["provision_cent"] >= 0 else "Erstattung verrechnet", "netto_cent": x["netto_cent"],
                   "provision_cent": x["provision_cent"]} for x in neu + verr]
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";")
        w.writerow(["Monat", "Code", "Datum", "Beleg (Pseudonym)", "Art", "Nettoumsatz EUR", "Provision EUR"])
        for x in posten:
            w.writerow([monat, code, x["datum"], x["beleg"], x["art"], "%.2f" % (x["netto_cent"] / 100), "%.2f" % (x["provision_cent"] / 100)])
        w.writerow([monat, code, "", "", "Summe Provision", "", "%.2f" % (prov / 100)])
        w.writerow([monat, code, "", "", "Übertrag Vormonat", "", "%.2f" % (vorher / 100)])
        w.writerow([monat, code, "", "", "Auszahlung", "", "%.2f" % (ausz / 100)])
        w.writerow([monat, code, "", "", "Übertrag Folgemonat", "", "%.2f" % (uebertrag / 100)])
        csv_pfad = Path(ordner) / ("partner-%s-%s.csv" % (code, monat))
        csv_pfad.write_text(buf.getvalue(), encoding="utf-8")
        anhaenge.append(csv_pfad)
        pdf_pfad = Path(ordner) / ("gutschrift-entwurf-%s-%s.pdf" % (code, monat))
        if pdf(gutschrift_html(p, monat, zeile, posten), pdf_pfad):
            anhaenge.append(pdf_pfad)
        if not trocken:
            with abo.verbinden() as db:
                db.execute("INSERT OR REPLACE INTO partner_abrechnung VALUES (?,?,?,?,?,?)", (code, monat, prov, ausz, uebertrag, abo.konto.jetzt_ms()))
                for x in neu:
                    db.execute("INSERT OR IGNORE INTO partner_posten (rechnung, code, monat, netto_cent, provision_cent) VALUES (?,?,?,?,?)",
                               (x["id"], code, monat, x["netto_cent"], x["provision_cent"]))
    return zeilen, anhaenge


def text(monat, zeilen):
    kopf = "%-12s %5s %5s %10s %10s %10s %10s %10s" % ("Code", "Test", "Zahl", "Netto", "Erstatt.", "Provision", "Auszahl.", "Übertrag")
    z = [kopf, "-" * len(kopf)] + ["%-12s %5d %5d %10s %10s %10s %10s %10s" % (
        x["code"], x["testphasen"], x["zahlende"], abo.euro(x["netto"]), abo.euro(x["erstattungen"]), abo.euro(x["provision"]),
        abo.euro(x["auszahlung"]), abo.euro(x["uebertrag"])) for x in zeilen]
    return ("Partnerbericht %s (Leistungsmonat)\n\nTest = neue Testphasen mit Code, Zahl = zahlende Kunden, Netto = Nettoumsatz im Monat "
            "(%s), Provision = 30 %% der im Monat provisionsfähig gewordenen Rechnungen abzüglich verrechneter Erstattungen, Auszahlung ab 25 €.\n\n%s\n\n"
            "Anhänge: je Partner eine CSV (ohne Kundendaten) und ein Gutschrift-ENTWURF als PDF. Nichts wurde an Partner verschickt.\n") % (
        monat, "brutto, Kleinunternehmer" if schalter("IT_KLEINUNTERNEHMER") else "ohne USt", "\n".join(z))


def senden(betreff, inhalt, anhaenge):
    key = open(os.path.join(GEHEIM, "resend-key")).read().strip()
    d = {"from": "InvestTimer Partner <partner@investtimer.net>", "to": ["info@investtimer.net"], "subject": betreff, "text": inhalt,
         "attachments": [{"filename": p.name, "content": base64.b64encode(p.read_bytes()).decode()} for p in anhaenge]}
    req = urllib.request.Request(os.environ.get("IT_RESEND_API", "https://api.resend.com") + "/emails", data=json.dumps(d).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + key, "Content-Type": "application/json", "User-Agent": "investtimer-partner"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def main():
    ap = argparse.ArgumentParser()
    vormonat = (datetime.now(timezone.utc).replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    ap.add_argument("--monat", default=vormonat)
    ap.add_argument("--ordner", default=None)
    ap.add_argument("--ohne-mail", action="store_true")
    ap.add_argument("--trocken", action="store_true", help="nichts in konto.db buchen")
    x = ap.parse_args()
    ordner = Path(x.ordner or tempfile.mkdtemp(prefix="partnerbericht-"))
    ordner.mkdir(parents=True, exist_ok=True)
    zeilen, anhaenge = bericht(x.monat, ordner, x.trocken)
    inhalt = text(x.monat, zeilen)
    print(inhalt)
    print("Dateien:", ", ".join(str(p) for p in anhaenge))
    if not x.ohne_mail:
        print("Mail:", senden("Partnerbericht %s" % x.monat, inhalt, anhaenge))


if __name__ == "__main__":
    main()
