#!/usr/bin/env python3
"""Partnerprogramm gegen Testinstanz und Stripe-Testmodus mit Test Clocks (Gesamtauftrag 02.12.2026, Bloecke F und I).
Bestellung mit TEST60 -> 60 Tage Testphase -> Testuhr ueber das Ende vorspulen -> bezahlte Rechnung 39,99 € -> Monatsbericht fuer den Monat,
in dem die 14 Tage ablaufen: Provision 30 % vom Nettoumsatz (Brutto/1,19), CSV ohne personenbezogene Daten, Gutschrift-Entwurf (PDF),
Berichtsmail an info@ ([TEST], ueber den Mailfilter) bei Resend zugestellt. Aufraeumen am Ende. Aufruf: python3 tests/qa/partner_integration.py"""
import csv
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import abo_integration as ai  # noqa: E402

ergebnisse = []


def pruefe(bed, text, info=""):
    ergebnisse.append(bool(bed))
    print(("ok   " if bed else "FEHL ") + text + ("" if bed or not info else "  [%s]" % str(info)[:300]), flush=True)


def main():
    p = ai.konto_anlegen("partner")
    c, d, _ = ai.bestellen(p, "jaehrlich", "TEST60", karte="pm_card_discover")
    pruefe(c == 200 and d.get("partnerCode") == "TEST60" and d["konto"]["status"] == "test", "P1 Bestellung mit TEST60 (60 Tage)", d.get("konto", d))
    c, d = ai.werkzeug(p, "testphase_beenden")
    # bezahlte Rechnung ueber das Abo aus konto.db
    import sqlite3
    db = sqlite3.connect(ai.DB)
    abo_id = db.execute("SELECT stripe_abo FROM partner_kunde WHERE uid=?", (p["id"],)).fetchone()[0]
    db.close()
    rechn = [r for r in ai.stripe("GET", "invoices", {"subscription": abo_id, "status": "paid"}).get("data", []) if r.get("amount_paid")]
    pruefe(c == 200 and len(rechn) == 1 and rechn[0]["amount_paid"] == 3999, "P2 Testphase beendet, Rechnung 39,99 € bezahlt", [r.get("amount_paid") for r in rechn])
    bezahlt = int((rechn[0].get("status_transitions") or {}).get("paid_at") or rechn[0]["created"]) if rechn else int(time.time())
    monat = datetime.fromtimestamp(bezahlt + 14 * 86400, timezone.utc).strftime("%Y-%m")
    zahlmonat = datetime.fromtimestamp(bezahlt, timezone.utc).strftime("%Y-%m")
    ordner = Path(tempfile.mkdtemp(prefix="partner-qa-"))
    env = dict(os.environ, INVESTTIMER_KONTO_DB=ai.DB, IT_STRIPE_DATEI="stripe-test", IT_RESEND_API="http://127.0.0.1:8101/v1/test/resend",
               IT_ENV_DATEI="/root/investtimer-test-api/.env")
    t_m = time.time()
    r = subprocess.run([sys.executable, str(ROOT / "server" / "partner_bericht.py"), "--monat", monat, "--ordner", str(ordner), "--trocken"],
                       capture_output=True, text=True, env=env, timeout=300)
    zeile = next((z for z in r.stdout.splitlines() if z.startswith("TEST60")), "")
    netto = round(3999 * 100 / 119)
    prov = round(netto * 0.30)
    pruefe(r.returncode == 0 and ("%.2f" % (prov / 100)).replace(".", ",") in zeile, "P3 Bericht %s: Provision %s € fuer TEST60" % (monat, prov / 100), zeile or r.stderr[-300:])
    r2 = subprocess.run([sys.executable, str(ROOT / "server" / "partner_bericht.py"), "--monat", zahlmonat, "--ordner", str(ordner), "--trocken", "--ohne-mail"],
                        capture_output=True, text=True, env=env, timeout=300)
    z2 = next((z for z in r2.stdout.splitlines() if z.startswith("TEST60")), "")
    pruefe(("%.2f" % (netto / 100)).replace(".", ",") in z2, "P4 Zahlmonat %s: Nettoumsatz %s €, zahlende Kunden" % (zahlmonat, netto / 100), z2)
    csv_datei = ordner / ("partner-TEST60-%s.csv" % monat)
    inhalt = csv_datei.read_text(encoding="utf-8") if csv_datei.exists() else ""
    pruefe(csv_datei.exists() and p["email"] not in inhalt and p["id"] not in inhalt and "@" not in inhalt and rechn and rechn[0]["id"] not in inhalt,
           "P5 CSV ohne personenbezogene Daten (Beleg nur als Pseudonym)", inhalt[:200])
    pdf = ordner / ("gutschrift-entwurf-TEST60-%s.pdf" % monat)
    pruefe(pdf.exists() and pdf.read_bytes()[:4] == b"%PDF" and pdf.stat().st_size > 2000, "P6 Gutschrift-Entwurf als PDF", pdf.stat().st_size if pdf.exists() else 0)
    ok, ev = ai.zugestellt("info@investtimer.net", "Partnerbericht " + monat, t_m)
    pruefe(ok, "P7 Berichtsmail an info@ bei Resend zugestellt", ev)


if __name__ == "__main__":
    try:
        main()
    finally:
        ai.aufraeumen()
    print("ERGEBNIS: %d/%d ok" % (sum(ergebnisse), len(ergebnisse)))
    sys.exit(0 if all(ergebnisse) else 1)
