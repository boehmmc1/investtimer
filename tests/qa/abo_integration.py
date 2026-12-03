#!/usr/bin/env python3
"""Integrationstests Abo-Strecke gegen die Testinstanz und den Stripe-Testmodus (Gesamtauftrag 02.12.2026, Block I). Ohne Browser:
das Zahlfeld wird serverseitig mit Stripe-Testkarten bestaetigt (pm_card_visa). Jede Mail wird bei Resend als zugestellt geprueft
(Empfaenger delivered+...@resend.dev, Mailfilter der Testinstanz protokolliert die Resend-ID).

Faelle: Code-Pruefung (gueltig, unbekannt, abgelaufen), Bestellung anlegen, Abbruch, Abschluss (idempotent), Webhooks doppelt und
verspaetet, falsche Signatur, Testphase beenden + Abbuchung, Kuendigung im Konto (Testphase/Jahr rechtzeitig), Kuendigung ohne Login,
Widerruf, Zahlungsausfall, Jahresabo unbefristet mit Teilerstattung, Testphase einmal je Person (Karte), Kontoloeschung.
Alle Testkonten und Stripe-Kunden werden am Ende geloescht. Aufruf: python3 tests/qa/abo_integration.py [--schnell] (ohne Jahres-Erstattung)"""
import hashlib
import hmac
import json
import os
import sqlite3
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

os.environ.setdefault("QA_SEITE", "https://test.investtimer.net")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from gemeinsam import http, auth_url, _admin_kopf, bearer  # noqa: E402

TEST = os.environ["QA_SEITE"]
DB = "/var/lib/investtimer-test/konto.db"
MAILLOG = "/var/lib/investtimer-test/mails.log"
S = json.load(open("/root/.investtimer/stripe-test.json"))
assert S["secret"].startswith("sk_test_"), "nur Testmodus"
WH = next(z.split("=", 1)[1].strip() for z in open("/root/investtimer-test-api/.env") if z.startswith("IT_STRIPE_WEBHOOK="))
RESEND = open("/root/.investtimer/resend-key").read().strip()
ergebnisse, konten = [], []
SCHNELL = "--schnell" in sys.argv


def pruefe(bed, text, info=""):
    ergebnisse.append((bool(bed), text))
    print(("ok   " if bed else "FEHL ") + text + ("" if bed or not info else "  [%s]" % str(info)[:300]), flush=True)
    return bed


def stripe(methode, pfad, felder=None):
    daten = urllib.parse.urlencode(felder or {}, doseq=True)
    url = "https://api.stripe.com/v1/" + pfad + ("?" + daten if methode in ("GET", "DELETE") and felder else "")
    req = urllib.request.Request(url, data=daten.encode() if methode == "POST" else None, method=methode,
                                 headers={"Authorization": "Bearer " + S["secret"], "Stripe-Version": "2024-06-20"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return {"fehler": e.code, **json.load(e)}


def konto_anlegen(name):
    url, anon = auth_url()
    email = "delivered+it-%s-%d@resend.dev" % (name, int(time.time()))
    pw = "Qa-" + hashlib.sha256(email.encode()).hexdigest()[:20]
    c, n, _ = http("POST", url + "/auth/v1/admin/users", {"email": email, "password": pw, "email_confirm": True}, _admin_kopf())
    assert c == 200, (c, n)
    c, t, _ = http("POST", url + "/auth/v1/token?grant_type=password", {"email": email, "password": pw}, {"apikey": anon})
    k = {"name": name, "email": email, "id": n["id"], "token": t["access_token"]}
    konten.append(k)
    return k


def api(k, pfad, daten=None, methode="POST", timeout=120):
    c, d, _ = http(methode, "/api/" + pfad, {} if daten is None and methode == "POST" else daten, bearer(k["token"]), timeout=timeout)
    return c, d


def bestellen(k, tarif, code="", karte="pm_card_visa"):
    c, a = api(k, "abo/bestellung", {"tarif": tarif, "code": code})
    if c != 200:
        return c, a, None
    si = stripe("POST", "setup_intents/%s/confirm" % a["setupIntent"], {"payment_method": karte})
    c, d = api(k, "abo/bestellung/abschliessen", {"setupIntent": a["setupIntent"], "code": code})
    return c, d, a


SENKE = Path(os.environ.get("IT_MAIL_SENKE", "/var/lib/investtimer-test/mailsenke"))
ECHT_DATEI = Path(os.environ.get("IT_MAIL_ECHT_DATEI", "/var/lib/investtimer-test/mail-echt.json"))


def mail_echt():
    """True, solange die Tagesfreigabe fuer echte Testmails gilt (tools/mail_echt.py); sonst gehen Testmails in die Senke."""
    try:
        e = json.loads(ECHT_DATEI.read_text())
    except (OSError, ValueError):
        return False
    return e.get("tag") == time.strftime("%Y-%m-%d", time.gmtime()) and time.time() < float(e.get("bis") or 0)


def senke_mail(email, betreff_teil, nach=0):
    """Volle Mail aus der Senke (dict mit an, betreff, text, html) oder None."""
    for mid, betreff in reversed(mail_ids(email, nach)):
        if mid.startswith("senke-") and betreff_teil in betreff:
            try:
                return json.loads((SENKE / (mid + ".json")).read_text())
            except (OSError, ValueError):
                return None
    return None


def mail_ids(email, nach=0):
    """Resend-IDs der an 'email' gesendeten Testmails (Mailfilter-Protokoll) ab Zeitpunkt nach."""
    ids = []
    try:
        for z in open(MAILLOG, encoding="utf-8"):
            if (" resend an=" in z or " senke an=" in z) and email in z and "id=" in z:
                t = time.mktime(time.strptime(z[:19], "%Y-%m-%d %H:%M:%S"))
                if t >= nach - 2:
                    ids.append((z.split("id=")[1].split()[0], z.split("betreff=")[1].strip()))
    except OSError:
        pass
    return ids


def zugestellt(email, betreff_teil, nach, warten=90):
    """Mail mit Betreffteil an email seit 'nach' bei Resend als delivered gemeldet?"""
    ende = time.time() + warten
    letzter = None
    while time.time() < ende:
        for mid, betreff in mail_ids(email, nach):
            if betreff_teil in betreff and mid.startswith("senke-"):
                # Mail-Senke (E-24): vollstaendige Mail liegt lokal, Resend wird nicht belastet
                if (SENKE / (mid + ".json")).exists():
                    return True, "senke"
                letzter = "senke: Datei fehlt"
                continue
            if betreff_teil in betreff:
                req = urllib.request.Request("https://api.resend.com/emails/" + mid, headers={"Authorization": "Bearer " + RESEND, "User-Agent": "investtimer-qa"})
                try:
                    with urllib.request.urlopen(req, timeout=20) as r:
                        letzter = json.load(r).get("last_event")
                except Exception as e:
                    letzter = type(e).__name__
                if letzter == "delivered":
                    return True, letzter
        time.sleep(5)
    return False, letzter


def webhook(ereignis, alt=False):
    roh = json.dumps(ereignis).encode()
    ts = int(time.time()) - (900 if alt else 0)
    sig = hmac.new(WH.encode(), str(ts).encode() + b"." + roh, hashlib.sha256).hexdigest()
    return http("POST", "/api/abo/stripe-webhook", roh=roh, kopf={"Stripe-Signature": "t=%d,v1=%s" % (ts, sig), "Content-Type": "application/json"})[0]


def kunde_von(k):
    """Stripe-Kunde aus konto.db (Kunden mit Test Clock fehlen in customers?email=...)."""
    db = sqlite3.connect(DB)
    r = db.execute("SELECT stripe_kunde FROM berechtigung WHERE uid=?", (k["id"],)).fetchone()
    db.close()
    return r[0] if r else None


def werkzeug(k, aktion):
    return api(k, "test/werkzeug", {"aktion": aktion}, timeout=600)


def stand(k):
    return api(k, "konto", methode="GET")[1]


def aufraeumen():
    url, _ = auth_url()
    for k in konten:
        try:
            werkzeug(k, "zuruecksetzen")
        except Exception:
            pass
        http("DELETE", url + "/auth/v1/admin/users/" + k["id"], kopf=_admin_kopf())
    db = sqlite3.connect(DB)
    db.execute("DELETE FROM partner WHERE code IN ('ALT-QA','AUS-QA')")
    db.commit()
    db.close()


TESTKARTEN = ("tok_visa", "tok_mastercard", "tok_amex", "tok_visa_debit", "tok_discover")


def kartenmerkmale_vergessen():
    """Die Tests nutzen feste Stripe-Testkarten; "Testphase einmal je Karte" gilt bewusst auch nach Kontoloeschung.
    Damit jeder Lauf gleich startet, werden die Merkmale dieser Testkarten vorher entfernt (nur konto.db der Testinstanz)."""
    import hashlib as _h
    db = sqlite3.connect(DB)
    for tok in TESTKARTEN:
        pm = stripe("POST", "payment_methods", {"type": "card", "card[token]": tok})
        fp = (pm.get("card") or {}).get("fingerprint")
        if fp:
            db.execute("DELETE FROM test_marker WHERE merkmal=?", (_h.sha256(("investtimer-test:karte:%s" % fp.lower()).encode()).hexdigest(),))
    db.commit()
    db.close()


def main():
    t0 = time.time()
    kartenmerkmale_vergessen()
    db = sqlite3.connect(DB)
    db.execute("CREATE TABLE IF NOT EXISTS partner (code TEXT PRIMARY KEY, name TEXT NOT NULL, mail TEXT, aktiv INTEGER NOT NULL DEFAULT 1, "
               "gueltig_bis INTEGER, max_einloesungen INTEGER, angelegt INTEGER NOT NULL)")
    db.execute("INSERT OR REPLACE INTO partner VALUES ('ALT-QA','QA abgelaufen',NULL,1,1000,NULL,?)", (int(time.time() * 1000),))
    db.execute("INSERT OR IGNORE INTO partner VALUES ('TEST60','Testpartner (Testumgebung)','info@investtimer.net',1,NULL,NULL,?)", (int(time.time() * 1000),))
    db.commit()
    db.close()

    a = konto_anlegen("a")
    # 1 Code-Pruefung
    c, d = api(a, "abo/code", {"code": "test60"})
    pruefe(c == 200 and d.get("gueltig") and d.get("testTage") == 60, "01 Code TEST60 gueltig, 60 Tage", d)
    c, d = api(a, "abo/code", {"code": "GIBTSNICHT"})
    pruefe(c == 200 and not d.get("gueltig") and d.get("grund") == "unbekannt", "02 unbekannter Code abgelehnt", d)
    c, d = api(a, "abo/code", {"code": "ALT-QA"})
    pruefe(c == 200 and d.get("grund") == "abgelaufen", "03 abgelaufener Code abgelehnt", d)
    c, d = api(a, "abo/bestellung", {"tarif": "jaehrlich", "code": "GIBTSNICHT"})
    pruefe(c == 400 and d.get("error") == "code", "04 Bestellung mit ungueltigem Code: 400", d)
    # 2 Abbruch
    t_abbruch = time.time()
    c, ang = api(a, "abo/bestellung", {"tarif": "monatlich"})
    pruefe(c == 200 and ang.get("clientSecret") and ang.get("testTage") == 30 and ang.get("heuteCent") == 0
           and abs(ang["ersteAbbuchung"] - time.time() - 30 * 86400) < 600, "05 Bestellseite: SetupIntent, 30 Tage, heute 0,00 €, erste Abbuchung +30 Tage",
           {k: ang.get(k) for k in ("testTage", "heuteCent", "ersteAbbuchung", "error")})
    pruefe("Die ersten 30 Tage sind kostenlos. Danach 4,99 € im Monat" in (ang.get("satz") or ""), "06 Satz Monatsabo mit Datum", ang.get("satz"))
    c, d = api(a, "abo/bestellung/abbrechen", {"setupIntent": ang.get("setupIntent")})
    si = stripe("GET", "setup_intents/" + ang["setupIntent"])
    kunde = si.get("customer")
    abos = stripe("GET", "subscriptions", {"customer": kunde, "status": "all"}).get("data", [])
    pruefe(c == 200 and si.get("status") == "canceled" and not abos, "07 Abbruch: SetupIntent storniert, kein Abo", (si.get("status"), len(abos)))
    c, d = api(a, "abo/bestellung/abschliessen", {"setupIntent": ang["setupIntent"]})
    pruefe(c == 409, "08 Abschluss nach Abbruch abgewiesen", (c, d))
    time.sleep(3)
    pruefe(not [b for _, b in mail_ids(a["email"], t_abbruch) if "Bestellung" in b], "13 keine Bestellmail beim Abbruch")
    # 3 Bestellung mit Code (Jahr, 60 Tage)
    t_best = time.time()
    c, d, ang = bestellen(a, "jaehrlich", "TEST60")
    abo = (stripe("GET", "subscriptions", {"customer": kunde, "status": "all"}).get("data") or [{}])[0]
    pruefe(c == 200 and d["konto"]["status"] == "test" and d["konto"]["tarif"] == "jaehrlich" and d.get("partnerCode") == "TEST60"
           and abs(d["testBis"] - time.time() - 60 * 86400) < 900, "09 Bestellung Jahresabo mit TEST60: Testphase 60 Tage, Premium", d)
    pruefe(abo.get("status") == "trialing" and (abo.get("metadata") or {}).get("partner_code") == "TEST60", "10 Stripe-Abo trialing mit partner_code",
           (abo.get("status"), abo.get("metadata")))
    c2, d2 = api(a, "abo/bestellung/abschliessen", {"setupIntent": ang["setupIntent"], "code": "TEST60"})
    n = len(stripe("GET", "subscriptions", {"customer": kunde, "status": "all"}).get("data", []))
    pruefe(c2 == 200 and n == 1, "11 Abschluss doppelt: idempotent, ein Abo", (c2, n))
    ok, ev = zugestellt(a["email"], "Deine Bestellung", t_best)
    pruefe(ok, "12 Bestellmail bei Resend zugestellt", ev)
    # 4 Webhooks doppelt / verspaetet / falsche Signatur
    e = {"id": "evt_qa_%d" % time.time(), "type": "customer.subscription.updated", "data": {"object": {"id": abo.get("id"), "customer": kunde,
                                                                                                         "metadata": {"app_user_id": a["id"]}, "status": "canceled"}}}
    r1, r2 = webhook(e), webhook(e)
    pruefe(r1 == 200 and r2 == 200 and stand(a).get("status") == "test", "14 Webhook doppelt + veralteter Inhalt: 200, Stand bleibt (Abgleich bei Stripe)", (r1, r2))
    pruefe(webhook(e, alt=True) == 400, "15 Webhook ausserhalb Toleranz (verspaetet signiert): 400")
    pruefe(http("POST", "/api/abo/stripe-webhook", roh=b"{}", kopf={"Stripe-Signature": "t=1,v1=00"})[0] == 400, "16 falsche Signatur: 400")
    # 5 Testphase beenden -> Abbuchung
    t_zahl = time.time()
    c, d = werkzeug(a, "testphase_beenden")
    pruefe(c == 200 and d["konto"]["status"] == "aktiv", "17 Testphase beendet: aktiv", (c, d.get("konto", d)))
    rechn = stripe("GET", "invoices", {"customer": kunde, "status": "paid"}).get("data", [])
    pruefe(any(r.get("amount_paid") == 3999 for r in rechn), "18 erste Abbuchung 39,99 €", [r.get("amount_paid") for r in rechn])
    ok, ev = zugestellt(a["email"], "Zahlung erhalten", t_zahl)
    pruefe(ok, "19 Mail Zahlung erhalten zugestellt", ev)
    # 6 Kuendigung im Konto, erste Laufzeit rechtzeitig
    t_k = time.time()
    c, d = api(a, "abo/kuendigen")
    pe = stripe("GET", "subscriptions/" + abo["id"])
    pruefe(c == 200 and d.get("erstattungCent") == 0 and pe.get("cancel_at_period_end") and d["konto"]["status"] == "gekuendigt"
           and abs(d["ende"] - pe["current_period_end"]) < 5, "20 Kuendigung Jahresabo (erste Laufzeit): zum Ende, keine Erstattung", d)
    ok, ev = zugestellt(a["email"], "Kündigungsbestätigung", t_k)
    pruefe(ok, "21 Kuendigungsmail zugestellt", ev)
    # 7 Kontoloeschung mit laufendem Abo -> 409; nach Kuendigung (keine Verlaengerung) erlaubt
    b = konto_anlegen("b")
    c, d, _ = bestellen(b, "monatlich", karte="pm_card_mastercard")
    pruefe(c == 200 and d["konto"]["status"] == "test", "22 Konto B: Monatsabo Testphase (eigene Karte)", d.get("konto", d))
    c, d = api(b, "konto/loeschen", {"bestaetigung": "löschen"})
    pruefe(c == 409 and d.get("error") == "abo_aktiv", "23 Loeschen mit laufendem Abo: 409", (c, d.get("error")))
    # 8 Widerruf (Testphase -> sofort beendet, keine Kosten)
    t_w = time.time()
    c, d, _ = http("POST", "/api/vertrag/widerrufen", {"name": "QA Test", "email": b["email"], "bestelldatum": time.strftime("%Y-%m-%d")})
    kb = kunde_von(b)
    sb = (stripe("GET", "subscriptions", {"customer": kb, "status": "all"}).get("data") or [{}])[0] if kb else {}
    pruefe(c == 200 and sb.get("status") == "canceled" and stand(b).get("premium") is False, "24 Widerruf: Abo sofort beendet, kein Premium", (c, sb.get("status")))
    ok, ev = zugestellt(b["email"], "Widerruf", t_w)
    pruefe(ok, "25 Widerrufsbestaetigung zugestellt", ev)
    t_l = time.time()
    c, d = api(b, "konto/loeschen", {"bestaetigung": "löschen"})
    c2, _ = api(b, "konto", methode="GET")
    pruefe(c == 200 and c2 == 401, "26 Kontoloeschung: 200, alter Token 401", (c, c2))
    ok, ev = zugestellt(b["email"], "gelöscht", t_l)
    pruefe(ok, "27 Loeschmail zugestellt", ev)
    # 9 Kuendigung ohne Login in der Testphase
    cc = konto_anlegen("c")
    c, d, _ = bestellen(cc, "monatlich", karte="pm_card_amex")
    t_k2 = time.time()
    c, d, _ = http("POST", "/api/vertrag/kuendigen", {"name": "QA Test", "email": cc["email"], "kuendigungsart": "ordentlich", "zeitpunkt": "naechstmoeglich"})
    st = stand(cc)
    d = d if isinstance(d, dict) else {"roh": str(d)[:100]}
    pruefe(c == 200 and d.get("ende") and st.get("status") == "gekuendigt", "28 Kuendigung ohne Login (Testphase): zum Ende der Testphase", (c, d.get("ende"), st.get("status")))
    ok, ev = zugestellt(cc["email"], "Eingangsbestätigung: Kündigung", t_k2)
    pruefe(ok, "29 Kuendigungsbestaetigung ohne Login zugestellt", ev)
    # 10 Testphase einmal je Person: neue Adresse, gleiche Karte -> ohne Testphase, sofort bezahlt
    e2 = konto_anlegen("e")
    c, d, ang = bestellen(e2, "monatlich")
    pruefe(c == 200 and d["konto"]["status"] == "aktiv" and not d.get("testBis"), "30 Gleiche Karte, neue Adresse: keine zweite Testphase, sofort aktiv",
           (c, d.get("konto", d), d.get("testBis")))
    # 11 Zahlungsausfall
    t_f = time.time()
    c, d = werkzeug(e2, "zahlungsausfall")
    pruefe(c == 200 and d["konto"]["status"] == "zahlungsproblem", "31 Zahlungsausfall: Status Zahlung offen", (c, d.get("konto", d)))
    ok, ev = zugestellt(e2["email"], "Zahlung fehlgeschlagen", t_f)
    pruefe(ok, "32 Mail Zahlung fehlgeschlagen zugestellt", ev)
    # 12 Erinnerungsmail (Konto C in der Testphase, gekuendigt -> keine Erinnerung; neues Konto F)
    f = konto_anlegen("f")
    werkzeug(cc, "zuruecksetzen")
    c, d, _ = bestellen(f, "jaehrlich", karte="pm_card_visa_debit")
    t_e = time.time()
    c, d = werkzeug(f, "erinnerung")
    pruefe(c == 200 and d.get("ok"), "33 Erinnerung ausgeloest", (c, d))
    ok, ev = zugestellt(f["email"], "Testphase endet", t_e)
    pruefe(ok, "34 Erinnerungsmail zugestellt", ev)
    # 13 Jahresabo unbefristet: Kuendigung mit 1 Monat Frist und Teilerstattung
    if not SCHNELL:
        c, d = werkzeug(f, "testphase_beenden")
        c, d = werkzeug(f, "jahr")
        st = stand(f)
        pruefe(c == 200 and st.get("status") == "aktiv", "35 Ein Jahr vorgespult: verlaengert, aktiv", (c, st.get("status")))
        c, d = api(f, "abo/kuendigen")
        pruefe(c == 200 and d.get("monate", 0) >= 10 and d.get("erstattungCent") == round(d["monate"] * 3999 / 12),
               "36 Kuendigung unbefristet: Ende in 1 Monat, Erstattung je vollem Monat", d)
        c, _ = werkzeug(f, "monat")
        time.sleep(15)
        rf = [r for r in stripe("GET", "refunds", {"limit": 20}).get("data", []) if (r.get("metadata") or {}).get("grund") == "kuendigung_anteilig"
              and r.get("amount") == d.get("erstattungCent")]
        pruefe(bool(rf), "37 Teilerstattung bei Vertragsende ausgefuehrt", [r.get("amount") for r in stripe("GET", "refunds", {"limit": 5}).get("data", [])])
    print("\nDauer %.0f s" % (time.time() - t0))


if __name__ == "__main__":
    try:
        main()
    finally:
        aufraeumen()
    n_ok = sum(1 for o, _ in ergebnisse if o)
    print("ERGEBNIS: %d/%d ok" % (n_ok, len(ergebnisse)))
    sys.exit(0 if n_ok == len(ergebnisse) else 1)
