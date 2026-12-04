#!/usr/bin/env python3
"""Fertige Testkonten der Testumgebung (Gesamtauftrag 02.12.2026, K2). Nur Stripe-Testmodus, nur konto.db der Testinstanz.

  python3 tools/testkonten.py anlegen [name ...]     # Standard: alle; vorhandene werden zurueckgesetzt und neu angelegt
  python3 tools/testkonten.py loeschen [name ...]
  python3 tools/testkonten.py liste
  python3 tools/testkonten.py pruefen [name ...]      # Ist-Stand gegen tools/testkonten.json (Status, Alarme); Rueckgabe 1 bei Abweichung
  python3 tools/testkonten.py aufraeumen          # liegengebliebene automatische Testkonten (delivered+it-/e2e-...@resend.dev)

Konten, Abo und Alarme: tools/testkonten.json (eine Quelle mit der Testanleitung, Befund 04.12.2026). Anmeldung per Code.
Jeder Stripe-Kunde hat eine eigene Test Clock (Testwerkzeuge im Konto). Mails gehen nur in die Mail-Senke der Testumgebung (E-24)."""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

os.environ.setdefault("INVESTTIMER_KONTO_DB", "/var/lib/investtimer-test/konto.db")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "volafly-api"))
import investtimer_abo as abo  # noqa: E402
import investtimer_konto as konto  # noqa: E402

os.environ.setdefault("INVESTTIMER_ALARME_DB", "/var/lib/investtimer-test/alarme.db")
import investtimer_alarme as alarme  # noqa: E402
assert "investtimer-test" in alarme.DB, "nur alarme.db der Testinstanz"

REF = "owcmsgroqhawcjlehcjk"
SB = "https://%s.supabase.co" % REF
S = json.load(open("/root/.investtimer/stripe-test.json"))
assert S["secret"].startswith("sk_test_"), "nur Stripe-Testmodus"
assert "investtimer-test" in os.environ["INVESTTIMER_KONTO_DB"], "nur konto.db der Testinstanz"

QUELLE = json.loads((Path(__file__).resolve().parent / "testkonten.json").read_text(encoding="utf-8"))["konten"]
KONTEN = {n: (k["email"], k["abo"]) for n, k in QUELLE.items()}


def alarme_setzen(uid, email, soll):
    """Genau die Alarme aus testkonten.json (vorhandene des Kontos werden ersetzt)."""
    for a in alarme.liste(uid)["alarme"]:
        alarme.loeschen(uid, a["id"])
    for a in soll:
        alarme.neu(uid, a["richtung"], a["schwelle"], a.get("kanal", "push"), email if a.get("kanal", "push") != "push" else None)


def abweichungen(n, uid):
    """Ist gegen Soll: Status und Alarme (Richtung, Schwelle, Kanal). Leere Liste = Stand wie in der Anleitung."""
    soll, fehl = QUELLE[n], []
    st = konto.status(uid)["status"] if uid else "fehlt"
    if st != soll["status"]:
        fehl.append("Status %s statt %s" % (st, soll["status"]))
    ist = sorted((a["richtung"], a["schwelle"], a.get("kanal")) for a in (alarme.liste(uid)["alarme"] if uid else []))
    erwartet = sorted((a["richtung"], a["schwelle"], a.get("kanal", "push")) for a in soll["alarme"])
    if ist != erwartet:
        fehl.append("Alarme %s statt %s" % (ist, erwartet))
    return fehl


def http(methode, url, daten=None, kopf=None, form=False):
    body = None
    if daten is not None:
        body = (urllib.parse.urlencode(daten, doseq=True) if form else json.dumps(daten)).encode()
    req = urllib.request.Request(url, data=body, method=methode, headers=kopf or {})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            t = r.read().decode()
            return r.status, (json.loads(t) if t else {})
    except urllib.error.HTTPError as e:
        t = e.read().decode()
        try:
            return e.code, json.loads(t)
        except ValueError:
            return e.code, {"roh": t[:200]}


def stripe(methode, pfad, felder=None):
    url = "https://api.stripe.com/v1/" + pfad
    if methode in ("GET", "DELETE") and felder:
        url += "?" + urllib.parse.urlencode(felder, doseq=True)
        felder = None
    c, d = http(methode, url, felder, {"Authorization": "Bearer " + S["secret"], "Stripe-Version": "2024-06-20",
                                       "Content-Type": "application/x-www-form-urlencoded"}, form=True)
    if c >= 300:
        raise RuntimeError("stripe %s %s: %s %s" % (methode, pfad.split("/")[0], c, (d.get("error") or {}).get("message")))
    return d


def service_role():
    tok = open("/root/.investtimer/supabase-token").read().strip()
    c, keys = http("GET", "https://api.supabase.com/v1/projects/%s/api-keys?reveal=true" % REF, kopf={"Authorization": "Bearer " + tok, "User-Agent": "it-test"})
    return next(k["api_key"] for k in keys if k.get("name") == "service_role")


def nutzer_suchen(srk, email):
    seite = 1
    while True:
        c, d = http("GET", SB + "/auth/v1/admin/users?page=%d&per_page=200" % seite, kopf={"apikey": srk, "Authorization": "Bearer " + srk})
        for u in d.get("users", []):
            if (u.get("email") or "").lower() == email:
                return u
        if len(d.get("users", [])) < 200:
            return None
        seite += 1


def nutzer(srk, email):
    u = nutzer_suchen(srk, email)
    if u:
        return u["id"]
    c, d = http("POST", SB + "/auth/v1/admin/users", {"email": email, "email_confirm": True},
                {"apikey": srk, "Authorization": "Bearer " + srk, "Content-Type": "application/json"})
    if c >= 300:
        raise RuntimeError("supabase %s" % c)
    return d["id"]


def stripe_zuruecksetzen(uid, email):
    r = konto.roh(uid) or {}
    kunde = r.get("stripe_kunde")
    if kunde:
        try:
            k = stripe("GET", "customers/" + kunde)
            uhr = k.get("test_clock")
            for p in stripe("GET", "payment_methods", {"customer": kunde, "type": "card"}).get("data", []):
                abo.test_vergessen(fingerprint=(p.get("card") or {}).get("fingerprint"))
            stripe("DELETE", "customers/" + kunde)
            if uhr:
                stripe("DELETE", "test_helpers/test_clocks/" + uhr)
        except RuntimeError as e:
            print("  (Stripe:", e, ")")
    abo.test_vergessen(email=email)
    with abo.verbinden() as db:
        for tab in ("berechtigung", "partner_kunde", "bestellung", "erstattung"):
            db.execute("DELETE FROM %s WHERE uid=?" % tab, (uid,))
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='abo_mail'").fetchone():
            db.execute("DELETE FROM abo_mail WHERE schluessel LIKE ?", (uid + ":%",))


def abo_anlegen(uid, email, plan):
    uhr = stripe("POST", "test_helpers/test_clocks", {"frozen_time": str(int(time.time())), "name": "testkonto " + email.split("+")[1].split("@")[0]})
    kunde = stripe("POST", "customers", {"email": email, "test_clock": uhr["id"], "metadata[app_user_id]": uid, "metadata[testkonto]": "1"})
    konto.stripe_kunde_setzen(uid, kunde["id"])
    pm = stripe("POST", "payment_methods/pm_card_visa/attach", {"customer": kunde["id"]})
    stripe("POST", "customers/" + kunde["id"], {"invoice_settings[default_payment_method]": pm["id"]})
    felder = {"customer": kunde["id"], "items[0][price]": S["preise"][plan["tarif"]], "default_payment_method": pm["id"],
              "metadata[app_user_id]": uid, "metadata[tarif]": plan["tarif"], "off_session": "true"}
    if plan.get("test"):
        felder["trial_period_days"] = str(plan["test"])
    if plan.get("code"):
        felder["metadata[partner_code]"] = plan["code"]
    a = stripe("POST", "subscriptions", felder)
    if plan.get("test"):
        abo.test_merken(email)  # Karte nicht merken: sonst gaebe es mit 4242 fuer neue Testregistrierungen keine Testphase mehr
    if plan.get("code"):
        abo.partner_kunde_setzen(uid, plan["code"], a["id"])
    if plan.get("kuendigen"):
        a = stripe("POST", "subscriptions/" + a["id"], {"cancel_at_period_end": "true"})
    stand = konto.aus_stripe_abo(uid, a)
    return a, stand


def main():
    befehl = sys.argv[1] if len(sys.argv) > 1 else "liste"
    namen = sys.argv[2:] or list(KONTEN)
    if "TEST60" not in [p["code"] for p in abo.partner_liste()]:
        abo.partner_anlegen("TEST60", "Testpartner (Testumgebung)", "info@investtimer.net")
        print("Partner-Code TEST60 angelegt")
    srk = service_role()
    if befehl == "aufraeumen":
        # automatische Testkonten (Integration/E2E: delivered+it-*, delivered+e2e-*@resend.dev), falls ein Lauf abgebrochen wurde
        seite, weg = 1, 0
        while True:
            c, d = http("GET", SB + "/auth/v1/admin/users?page=%d&per_page=200" % seite, kopf={"apikey": srk, "Authorization": "Bearer " + srk})
            nutzer_liste = d.get("users", [])
            for u in nutzer_liste:
                e = (u.get("email") or "").lower()
                if e.endswith("@resend.dev") and (e.startswith("delivered+it-") or e.startswith("delivered+e2e-")):
                    stripe_zuruecksetzen(u["id"], e)
                    http("DELETE", SB + "/auth/v1/admin/users/" + u["id"], kopf={"apikey": srk, "Authorization": "Bearer " + srk})
                    weg += 1
            if len(nutzer_liste) < 200:
                break
            seite += 1
        print("automatische Testkonten geloescht:", weg)
        # verwaiste Test Clocks (Konto geloescht, Stripe-Kunde blieb): loeschen, wenn kein Kunde der Uhr zu einem bestehenden Konto gehoert
        uids, seite = set(), 1
        while True:
            c, d = http("GET", SB + "/auth/v1/admin/users?page=%d&per_page=200" % seite, kopf={"apikey": srk, "Authorization": "Bearer " + srk})
            uids |= {u["id"] for u in d.get("users", [])}
            if len(d.get("users", [])) < 200:
                break
            seite += 1
        uhren = 0
        for uhr in stripe("GET", "test_helpers/test_clocks", {"limit": 100}).get("data", []):
            if time.time() - uhr.get("created", 0) < 3600:
                continue  # laufende Tests nicht stoeren
            kunden = stripe("GET", "customers", {"test_clock": uhr["id"], "limit": 10}).get("data", [])
            if not any((k.get("metadata") or {}).get("app_user_id") in uids for k in kunden):
                stripe("DELETE", "test_helpers/test_clocks/" + uhr["id"])
                uhren += 1
        print("verwaiste Testuhren geloescht:", uhren)
        return
    if befehl == "pruefen":
        fehler = 0
        for n in namen:
            u = nutzer_suchen(srk, KONTEN[n][0])
            f = abweichungen(n, u["id"] if u else None)
            fehler += bool(f)
            print("%-11s %s" % (n, "; ".join(f) if f else "wie Anleitung"))
        sys.exit(1 if fehler else 0)
    for n in namen:
        email, plan = KONTEN[n]
        if befehl == "liste":
            u = nutzer_suchen(srk, email)
            print("%-11s %-42s %s" % (n, email, konto.status(u["id"])["status"] if u else "fehlt"))
            continue
        uid = nutzer(srk, email)
        stripe_zuruecksetzen(uid, email)
        alarme_setzen(uid, email, [] if befehl == "loeschen" else QUELLE[n]["alarme"])
        if befehl == "loeschen":
            http("DELETE", SB + "/auth/v1/admin/users/" + uid, kopf={"apikey": srk, "Authorization": "Bearer " + srk})
            print("geloescht:", n)
            continue
        if plan:
            a, st = abo_anlegen(uid, email, plan)
            print("%-11s %-42s %s %s bis %s" % (n, email, st["status"], st["tarif"], time.strftime("%d.%m.%Y", time.gmtime(st["premiumBis"] / 1000))))
        else:
            print("%-11s %-42s frei" % (n, email))
        f = abweichungen(n, uid)
        if f:
            raise SystemExit("%s weicht von testkonten.json ab: %s" % (n, "; ".join(f)))


if __name__ == "__main__":
    main()
