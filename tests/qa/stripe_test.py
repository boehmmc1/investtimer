#!/usr/bin/env python3
"""Block C (Auftrag 02.12.2026): Stripe direkt in der Testumgebung, Stripe-Testmodus. Von Hand starten, nicht naechtlich.
Ablauf mit einem kurzlebigen Testkonto (wird am Ende samt Stripe-Kunde und Testdaten geloescht):
 1. Checkout-Session ueber die API der Testumgebung: 200, Stripe-URL
 2. Webhook: signiertes Testereignis 200, falsche Signatur 400
 3. Kauf im echten Stripe-Checkout (Chromium) mit Testkarte 4242 4242 4242 4242 -> Premium (Testphase) allein ueber den Webhook
 4. Testphase in Stripe beenden -> erste Zahlung mit der Testkarte -> Status aktiv
 5. Kuendigung ueber /api/vertrag/kuendigen (ohne Login) -> Stripe kuendigt zum Periodenende, Status gekuendigt, Premium bis Periodenende
 6. Widerruf ueber /api/vertrag/widerrufen -> Eingang 200; Bearbeitung wie vorgesehen von Hand (Erstattung + sofortiges Ende in Stripe)
    -> Premium endet sofort
Speicher: nur starten, wenn kein Scraper und keine anderen Browser-Tests laufen (free -m >= 1200 MB verfuegbar).
Aufruf: /opt/investtimer-qa/venv/bin/python tests/qa/stripe_test.py"""
import hashlib, hmac, json, os, sqlite3, sys, time, urllib.parse, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gemeinsam import http, testkonto, aufraeumen, bearer  # noqa: E402

TEST = "https://test.investtimer.net"
DB = "/var/lib/investtimer-test/konto.db"
S = json.load(open("/root/.investtimer/stripe-test.json"))
WH = next(z.split("=", 1)[1].strip() for z in open("/root/investtimer-test-api/.env") if z.startswith("IT_STRIPE_WEBHOOK="))
assert S["secret"].startswith("sk_test_"), "nur Testmodus"
fehler = []


def pruefe(bed, text, info=""):
    print(("ok   " if bed else "FEHL ") + text + ("" if bed or not info else "  [%s]" % str(info)[:200]))
    if not bed:
        fehler.append(text)


def stripe(methode, pfad, felder=None):
    daten = urllib.parse.urlencode(felder or {}, doseq=True).encode()
    url = "https://api.stripe.com/v1/" + pfad + ("?" + daten.decode() if methode == "GET" and felder else "")
    req = urllib.request.Request(url, data=daten if methode != "GET" else None, method=methode,
                                 headers={"Authorization": "Bearer " + S["secret"], "Stripe-Version": "2024-06-20"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def konto(tok):
    return http("GET", TEST + "/api/konto", kopf=bearer(tok))[1] or {}


def warte_auf(tok, bed, sek=60):
    ende = time.time() + sek
    while time.time() < ende:
        k = konto(tok)
        if bed(k):
            return k
        time.sleep(3)
    return konto(tok)


def signiert(roh, geheim):
    t = str(int(time.time()))
    return "t=%s,v1=%s" % (t, hmac.new(geheim.encode(), (t + ".").encode() + roh, hashlib.sha256).hexdigest())


def kaufen(url, email):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        pg = b.new_page(locale="de-DE")
        pg.goto(url, wait_until="domcontentloaded")
        pg.wait_for_selector("#cardNumber", timeout=45000)
        if pg.locator("#email").count() and not pg.locator("#email").input_value():
            pg.fill("#email", email)
        pg.fill("#cardNumber", "4242424242424242"); pg.fill("#cardExpiry", "12 / 34"); pg.fill("#cardCvc", "123")
        pg.fill("#billingName", "QA Testkauf")
        if pg.locator("#billingCountry").count():
            pg.select_option("#billingCountry", "DE")
        if pg.locator("#billingPostalCode").count() and pg.locator("#billingPostalCode").is_visible():
            pg.fill("#billingPostalCode", "10115")
        if pg.locator("#enableStripePass").count() and pg.locator("#enableStripePass").is_checked():
            pg.uncheck("#enableStripePass")  # Link (Stripe) nicht anlegen
        pg.click(".SubmitButton")
        try:
            pg.wait_for_url(lambda u: u.startswith(TEST + "/?abo=ok"), timeout=60000, wait_until="commit")
            ziel = pg.url
        except Exception:
            ziel = pg.url
            pg.screenshot(path="/tmp/stripe_test_fehler.png")
        b.close()
    return ziel


def main():
    k = testkonto(); tok = k["token"]; kunde = None
    try:
        # 1. Checkout-Session
        c, d, _ = http("POST", TEST + "/api/abo/checkout", {"tarif": "monatlich"}, bearer(tok))
        pruefe(c == 200 and str((d or {}).get("url", "")).startswith("https://checkout.stripe.com/"), "Checkout-Session erzeugt (200, Stripe-URL)", (c, str(d)[:120]))
        url = (d or {}).get("url")
        # 2. Webhook-Testereignis
        roh = json.dumps({"id": "evt_qa_%d" % time.time(), "type": "customer.subscription.updated", "livemode": False,
                          "data": {"object": {"id": "sub_qa", "customer": "cus_qa_unbekannt", "metadata": {}}}}).encode()
        c, _, _ = http("POST", TEST + "/api/abo/stripe-webhook", kopf={"Stripe-Signature": signiert(roh, WH), "Content-Type": "application/json"}, roh=roh)
        pruefe(c == 200, "Webhook-Testereignis mit gueltiger Signatur 200", c)
        c, _, _ = http("POST", TEST + "/api/abo/stripe-webhook", kopf={"Stripe-Signature": signiert(roh, "whsec_falsch"), "Content-Type": "application/json"}, roh=roh)
        pruefe(c == 400, "Webhook mit falscher Signatur abgewiesen (400)", c)
        if not url:
            return
        # 3. Kauf mit Testkarte
        ziel = kaufen(url, k["email"])
        pruefe(ziel.startswith(TEST + "/?abo=ok"), "Stripe-Checkout mit 4242 4242 4242 4242 abgeschlossen, Rueckkehr ?abo=ok", ziel[:80])
        st = warte_auf(tok, lambda x: x.get("premium"))
        pruefe(st.get("premium") and st.get("status") == "test" and st.get("verwaltung") == "stripe" and st.get("tarif") == "monatlich",
               "Premium allein ueber den Webhook gesetzt (Testphase, Tarif monatlich)", {x: st.get(x) for x in ("premium", "status", "tarif", "premiumBis")})
        con = sqlite3.connect(DB); kunde = (con.execute("SELECT stripe_kunde FROM berechtigung WHERE uid=?", (k["id"],)).fetchone() or [None])[0]; con.close()
        abos = stripe("GET", "subscriptions", {"customer": kunde, "status": "all"})["data"] if kunde else []
        pruefe(len(abos) == 1 and abos[0]["status"] == "trialing", "Stripe: ein Abo in der Testphase", [a["status"] for a in abos])
        if not abos:
            return
        # 4. Testphase beenden -> erste Zahlung
        stripe("POST", "subscriptions/" + abos[0]["id"], {"trial_end": "now"})
        st = warte_auf(tok, lambda x: x.get("status") == "aktiv")
        pruefe(st.get("premium") and st.get("status") == "aktiv" and st.get("verlaengerung"), "Erste Zahlung mit der Testkarte -> Status aktiv", st.get("status"))
        # 5. Kuendigung ohne Login
        c, d, _ = http("POST", TEST + "/api/vertrag/kuendigen", {"name": "QA Testkauf", "email": k["email"], "kuendigungsart": "ordentlich",
                                                                 "zeitpunkt": "naechstmoeglich"})
        pruefe(c == 200 and (d or {}).get("ende"), "Kuendigung angenommen (200, Ende genannt)", (c, str(d)[:160]))
        a = stripe("GET", "subscriptions/" + abos[0]["id"])
        pruefe(a.get("cancel_at_period_end") or a.get("cancel_at"), "Stripe: Abo zum Periodenende gekuendigt", a.get("status"))
        st = warte_auf(tok, lambda x: x.get("status") == "gekuendigt")
        pruefe(st.get("premium") and st.get("status") == "gekuendigt" and not st.get("verlaengerung"), "Status gekuendigt, Premium bis Periodenende", st.get("status"))
        # 6. Widerruf
        c, d, _ = http("POST", TEST + "/api/vertrag/widerrufen", {"name": "QA Testkauf", "email": k["email"], "bestelldatum": time.strftime("%Y-%m-%d")})
        pruefe(c == 200 and (d or {}).get("nummer"), "Widerruf angenommen (200, Eingangsnummer)", (c, str(d)[:160]))
        rechnung = stripe("GET", "invoices", {"subscription": abos[0]["id"], "status": "paid", "limit": 1})["data"]
        if rechnung and rechnung[0].get("charge"):
            stripe("POST", "refunds", {"charge": rechnung[0]["charge"]})
        stripe("DELETE", "subscriptions/" + abos[0]["id"])
        st = warte_auf(tok, lambda x: not x.get("premium"))
        pruefe(not st.get("premium") and st.get("status") == "abgelaufen", "Widerruf bearbeitet (Erstattung, sofortiges Ende) -> Premium endet sofort", st.get("status"))
        pruefe(bool(rechnung), "Erstattung der ersten Zahlung in Stripe", len(rechnung))
    finally:
        try:
            if kunde:
                stripe("DELETE", "customers/" + kunde)
        except Exception as e:
            print("Stripe-Kunde nicht geloescht:", type(e).__name__)
        con = sqlite3.connect(DB)
        con.execute("DELETE FROM berechtigung WHERE uid=?", (k["id"],))
        con.execute("DELETE FROM erklaerung WHERE email=?", (k["email"],))
        con.execute("DELETE FROM test_marker WHERE merkmal=?", (hashlib.sha256(("investtimer-test:" + k["email"].lower()).encode()).hexdigest(),))
        con.commit(); con.close()
        aufraeumen()
    print("FEHLER: %d" % len(fehler))
    return 1 if fehler else 0


if __name__ == "__main__":
    sys.exit(main())
