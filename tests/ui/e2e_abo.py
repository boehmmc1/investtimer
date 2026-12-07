#!/usr/bin/env python3
"""Ende-zu-Ende im Browser gegen test.investtimer.net (Gesamtauftrag 02.12.2026, Block I). Playwright, nacheinander 375x812, 390x844, 1280x860.

Je Groesse: abgemeldet ansehen, Premium-Dialog (Texte, Satz je Tarif mit Datum), Bestellseite ohne Scrollen (Pflichtangaben und Knopf
"Zahlungspflichtig bestellen" sichtbar), Code TEST60 / unbekannt / abgelaufen, Bestellung abbrechen (Rueckweg Premium-Dialog, kein Abo).
Einmal (390x844) die ganze Strecke: registrieren per Code auf der Bestellseite, bestellen mit 4242, Bestaetigungsseite, Bestaetigungsmail,
Erinnerungsmail, Testphase per Test Clock beenden, erste Abbuchung, Kuendigung im Konto, Widerruf (neues Abo), Konto loeschen.
Anmelden: bestehendes Konto per Passwort. Testkonten (delivered+...@resend.dev) werden am Ende geloescht.
Ohne oeffentlichen Stripe-Schluessel (/root/.investtimer/stripe-test-pk) sind Zahlfeld-Schritte BLOCKIERT (nicht gruen).
Aufruf: /opt/investtimer-qa/venv/bin/python tests/ui/e2e_abo.py [--nur 390] [--echt-mail]
--echt-mail: markierter Echtlauf (E-24), gibt fuer die Dauer des Laufs echte Mails frei (tools/mail_echt.py, einmal je UTC-Tag);
ohne: alle Mails in die Senke, Pruefung dort."""
import asyncio
import json
import os
import sqlite3
import sys
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "qa"))
os.environ.setdefault("QA_SEITE", "https://test.investtimer.net")
from playwright.async_api import async_playwright  # noqa: E402
import testlauf  # noqa: E402
from gemeinsam import http, auth_url, _admin_kopf, bearer  # noqa: E402
import abo_integration as ai  # noqa: E402  (Stripe, Mail-Zustellung, Werkzeuge)

TEST = "https://test.investtimer.net"
GROESSEN = [(375, 812, "iphone13mini"), (390, 844, "iphone14"), (1280, 860, "desktop")]
PK = os.path.exists("/root/.investtimer/stripe-test-pk")
BERLIN = ZoneInfo("Europe/Berlin")


def datum_in(tage):
    """Datum wie auf der Seite: heute (Europe/Berlin) + tage."""
    return (datetime.now(BERLIN) + timedelta(days=tage)).strftime("%d.%m.%Y")
ergebnisse, konten = [], []


def pruefe(bed, text, info=""):
    ergebnisse.append(("ok" if bed else "FEHL", text))
    print(("ok   " if bed else "FEHL ") + text + ("" if bed or not info else "  [%s]" % str(info)[:300]), flush=True)
    return bed


def blockiert(text):
    ergebnisse.append(("BLOCKIERT", text))
    print("BLOCK " + text + "  [pk_test fehlt]", flush=True)


def otp(email):
    """Anmeldecode ueber die Admin-API (statt aus dem Postfach)."""
    url, _ = auth_url()
    c, d, _ = http("POST", url + "/auth/v1/admin/generate_link", {"type": "magiclink", "email": email}, _admin_kopf())
    return (d.get("email_otp") or (d.get("properties") or {}).get("email_otp")) if c == 200 else None


async def code_ohne_mail(pg, email):
    """Mail-Senke (E-24): ohne Tagesfreigabe schickt die Registrierung keine echte Anmeldecode-Mail. Supabase (mit live geteilt)
    verschickt Codes selbst ueber Resend; daher legt der Test das Konto per Admin-API an und beantwortet die Code-Anforderung der
    Seite lokal. Der Code kommt wie bisher ueber die Admin-API (otp). Rueckgabe True = echte Code-Mail (markierter Echtlauf)."""
    if ai.mail_echt():
        return True
    url, _ = auth_url()
    http("POST", url + "/auth/v1/admin/users", {"email": email, "email_confirm": True}, _admin_kopf())

    async def antwort(route):
        await route.fulfill(status=200, content_type="application/json", body="{}")
    await pg.route("**/auth/v1/otp*", antwort)
    return False


async def seite(b, w, h):
    ctx = await b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2 if w < 500 else 1, is_mobile=w < 500, has_touch=w < 500,
                              locale="de-DE", timezone_id="Europe/Berlin")
    pg = await ctx.new_page()
    pg.set_default_timeout(90000)  # Abbruchregel E-21: kein Testschritt ueber 90 s
    fehler = []
    # Erwartet: 403 "premium" fuer Wert/Verlauf/Teilen beim kostenlosen Konto (N2) - der Browser meldet das als Ressourcenfehler
    erwartet = ("/api/aktuell", "/api/historie", "/api/teilen/stand")
    pg.on("response", lambda r: fehler.append("HTTP %d %s" % (r.status, r.url)) if r.status >= 400 and "test.investtimer.net" in r.url
          and not (r.status == 403 and any(e in r.url for e in erwartet)) and "/api/konto/abgleich" not in r.url else None)
    pg.on("console", lambda m: fehler.append(m.text) if m.type == "error" and "stripe" not in m.text.lower()
          and "Failed to load resource" not in m.text else None)
    pg.on("pageerror", lambda e: fehler.append(str(e)))
    return ctx, pg, fehler


async def teilen_ohne_404(pg, tag, fehler):
    """A2 (QA 06./07.12.2026): angemeldet mit Premium Teilen oeffnen; das Bild des aktuellen Stands laedt, keine einzige 404 auf /teilen/
    (vorher HEAD-Probe auf eine Datei, die der Vorab-Timer erst bis zu 5 Min. nach der Berechnung anlegt)."""
    await pg.goto(TEST + "/", wait_until="networkidle")
    await pg.wait_for_selector(".teilen-start .teilen-knopf", timeout=30000)
    await pg.evaluate("()=>{window.__geteilt=null;if(navigator.share)navigator.share=d=>{window.__geteilt=d;return Promise.resolve()}}")
    await pg.click(".teilen-start .teilen-knopf")
    await pg.wait_for_function("()=>window.__geteilt||(document.querySelector('.teilen-dialog[open] .teilen-bild')?.naturalWidth>0)", timeout=30000)
    r = await pg.evaluate("()=>({nativ:!!window.__geteilt,bild:document.querySelector('.teilen-dialog[open] .teilen-bild')?.getAttribute('src')||''})")
    pruefe(r["nativ"] or "/teilen/" in r["bild"], f"{tag}: Teilen mit Premium: Bild des aktuellen Stands geladen", r)
    t404 = [f for f in fehler if "/teilen/" in f]
    pruefe(not t404, f"{tag}: Teilen-Bilder ohne 404", t404[:3])
    if not r["nativ"]:
        await pg.keyboard.press("Escape")


BILDER = Path(os.environ.get("IT_ABBRUCH_BILDER", "/var/lib/investtimer/abbruch/bilder"))


async def bildschirmfoto(b, tag):
    """Abbruchregel E-21: bei Abbruch Bildschirmfoto aller offenen Seiten sichern (fuer Mail/Bericht)."""
    try:
        BILDER.mkdir(parents=True, exist_ok=True)
        for c in b.contexts:
            for i, pg in enumerate(c.pages):
                pfad = BILDER / ("%s-%s-%d.png" % (time.strftime("%Y%m%d-%H%M%S"), "".join(x if x.isalnum() else "-" for x in tag), i))
                await pg.screenshot(path=str(pfad), full_page=True, timeout=15000)
                print("Bildschirmfoto: %s (%s)" % (pfad, pg.url), flush=True)
    except Exception as x:
        print("Bildschirmfoto nicht moeglich: %s" % x, flush=True)


async def premium_dialog(pg, tag):
    await pg.goto(TEST + "/#konto", wait_until="networkidle")
    await pg.click("[data-konto=premium]")
    await pg.wait_for_selector("#konto-dialog[open] #konto-title")
    d = await pg.evaluate("""()=>{const k=document.querySelector('#konto-dialog');return {eyebrow:k.querySelector('.eyebrow').textContent,titel:k.querySelector('#konto-title').textContent,
      punkte:[...k.querySelectorAll('.premium-vorteile li')].map(l=>l.textContent),text:k.innerText,knopf:k.querySelector('#abo-start').textContent,
      links:[...k.querySelectorAll('a')].map(a=>a.getAttribute('href'))}}""")
    pruefe(d["eyebrow"] == "INVESTTIMER PREMIUM" and d["titel"] == "Marktstress live. Und verständlich erklärt.", f"{tag}: Premium-Dialog Label und Ueberschrift", d["titel"])
    pruefe(len(d["punkte"]) == 5 and d["punkte"][0] == "Aktueller Marktstress statt Stand vom Vormonat" and "alle 10 Minuten" not in d["text"]
           and "Einzelindikatoren" not in d["text"], f"{tag}: fuenf Punkte, ohne '10 Minuten'/'Einzelindikatoren'", d["punkte"])
    pruefe("Premium zeigt dir den Marktstress, wie er gerade ist, und erklärt dir, was dahintersteckt." in d["text"], f"{tag}: Einleitung")
    pruefe("39,99 €" in d["text"] and "rund 33 % günstiger" in d["text"] and "entspricht 3,33 € im Monat" in d["text"] and "4,99 €" in d["text"], f"{tag}: Preise")
    datum = datum_in(30)
    pruefe("Danach 39,99 € für das erste Jahr, erste Abbuchung am " + datum in d["text"], f"{tag}: Satz Jahresabo mit Datum {datum}")
    await pg.click("input[name=tarif][value=monatlich]", force=True)
    t2 = await pg.inner_text("#konto-dialog")
    pruefe("Danach 4,99 € im Monat, erste Abbuchung am " + datum in t2 and "auch in der Testphase" in t2, f"{tag}: Satz wechselt mit der Wahl (Monat)")
    pruefe(d["knopf"].strip() == "Weiter zur Bestellung" and {"/abo-bedingungen.html", "/widerrufsbelehrung.html", "/datenschutz.html"} <= set(d["links"])
           and "Preise inkl. USt." in d["text"], f"{tag}: Knopf, Links, USt-Hinweis", d["links"])
    await pg.click("input[name=tarif][value=jaehrlich]", force=True)


async def bestellseite_layout(pg, tag):
    """Pflichtangaben und letzter Knopf ohne Scrollen sichtbar."""
    await pg.wait_for_selector("#schritt-bestellen:not([hidden])", timeout=30000)
    if PK:
        await pg.wait_for_selector("#bestellen:not([disabled])", timeout=30000)
        await pg.wait_for_timeout(800)
    r = await pg.evaluate("""()=>{const v=innerHeight,s=scrollHeight=>0,bx=q=>{const e=document.querySelector(q);if(!e)return null;const r=e.getBoundingClientRect();return [Math.round(r.top),Math.round(r.bottom)]};
      return {h:v,doc:document.documentElement.scrollHeight,abo:bx('#abo-name'),heute:bx('#heute'),satz:bx('#satz'),partner:bx('#partner'),zahl:bx('#zahlfeld'),
       links:bx('.links'),knopf:bx('#bestellen'),abbrechen:bx('#abbrechen'),knopfText:document.querySelector('#bestellen').textContent,heuteText:document.querySelector('#heute').textContent+', '+document.querySelector('#ab').textContent}}""")
    sicht = all(r[k] and r[k][0] >= 0 and r[k][1] <= r["h"] for k in ("abo", "heute", "satz", "partner", "zahl", "links", "knopf"))
    pruefe(sicht and r["doc"] <= r["h"] + 1, f"{tag}: Bestellseite ohne Scrollen (Abo, Preis, Satz, Code, Zahlfeld, Links, Knopf)", r)
    pruefe(r["knopfText"] == "Zahlungspflichtig bestellen" and r["heuteText"].startswith("Heute 0,00 €, ab "), f"{tag}: Knopftext und 'Heute 0,00 €, ab …'", r["heuteText"])


async def codes(pg, tag):
    for code, erwartet in (("TEST60", "Code gilt: 60 Tage kostenlos."), ("GIBTSNICHT", "Diesen Code kennen wir nicht."), ("ALT-QA", "Dieser Code ist abgelaufen.")):
        await pg.fill("#partner", code)
        await pg.press("#partner", "Tab")
        await pg.wait_for_timeout(1800)
        h = await pg.inner_text("#h-partner")
        pruefe(h == erwartet, f"{tag}: Code {code} -> {erwartet}", h)
        if code == "TEST60":
            d = datum_in(60)
            pruefe(d in await pg.inner_text("#ab"), f"{tag}: mit TEST60 erste Abbuchung nach 60 Tagen ({d})")
    await pg.fill("#partner", "")
    await pg.press("#partner", "Tab")


async def zahlen(pg, karte="4242424242424242"):
    f = pg.frame_locator("#zahlfeld iframe").first
    await f.locator("input[name=number]").fill(karte)
    await f.locator("input[name=expiry]").fill("12 / 34")
    await f.locator("input[name=cvc]").fill("123")
    plz = f.locator("input[name=postalCode]")
    if await plz.count():
        await plz.fill("10115")
    await pg.click("#bestellen")


async def lauf_groesse(p, w, h, name, voll):
    b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    ctx, pg, fehler = await seite(b, w, h)
    tag = f"{name} {w}x{h}"
    try:
        # abgemeldet ansehen
        await pg.goto(TEST + "/", wait_until="networkidle")
        z = await pg.evaluate("()=>({zeile:!!document.querySelector('#zeitversatz-zeile:not([hidden])'),band:document.querySelector('.test-band')?.textContent})")
        pruefe(z["zeile"] and "TESTUMGEBUNG" in (z["band"] or ""), f"{tag}: abgemeldet: Stand vom Vormonat, Band Testumgebung", z)
        await premium_dialog(pg, tag)
        # Registrierung + Bestellseite
        email = "delivered+e2e-%s-%d@resend.dev" % (name, int(time.time()))
        await pg.click("#abo-start")
        await pg.wait_for_url("**/bestellen.html**")
        await pg.wait_for_selector("#schritt-konto:not([hidden])")
        await pg.fill("#mail", email)
        await code_ohne_mail(pg, email)
        await pg.click("#form-mail button[type=submit]")
        await pg.wait_for_selector("#form-code:not([hidden])", timeout=20000)
        await pg.fill("#otp", otp(email) or "")
        await pg.click("#form-code button[type=submit]")
        await pg.wait_for_selector("#schritt-bestellen:not([hidden])", timeout=30000)
        sitzung = await pg.evaluate("()=>JSON.parse(localStorage.getItem('investtimer-sitzung')||'null')")
        uid = json.loads(__import__("base64").urlsafe_b64decode(sitzung["access_token"].split(".")[1] + "==")).get("sub") if sitzung else None
        konten.append({"email": email, "id": uid, "token": sitzung and sitzung["access_token"], "name": name})
        pruefe(bool(uid), f"{tag}: registriert per Code direkt auf der Bestellseite, weiter zur Bestellung", email)
        if not PK:
            blockiert(f"{tag}: Zahlfeld, Layout mit Zahlfeld, Bestellung")
            pruefe("nicht verfügbar" in await pg.inner_text("#f-bestellen"), f"{tag}: ohne Zahlfeld sauberer Hinweis statt Fehler")
        else:
            await bestellseite_layout(pg, tag)
            await codes(pg, tag)
        # Abbrechen -> Premium-Dialog, kein Abo
        await pg.click("#abbrechen")
        await pg.wait_for_selector("#konto-dialog[open] #abo-start", timeout=20000)
        pruefe(True, f"{tag}: Abbrechen fuehrt zurueck in den Premium-Dialog")
        k = konten[-1]
        st = ai.stand(k) if k.get("token") else {}
        pruefe(st.get("status") in (None, "frei") and not st.get("premium"), f"{tag}: nach Abbruch kein Abo, kein Premium", st.get("status"))
        if k.get("token"):  # Befund 04.12.2026: kostenloses Konto hat genau einen Alarm, der zweite wird verstaendlich abgelehnt
            c1, _ = ai.api(k, "alarme", {"richtung": "ueber", "schwelle": 80, "kanal": "push"})
            c2, d2 = ai.api(k, "alarme", {"richtung": "unter", "schwelle": 20, "kanal": "push"})
            pruefe(c1 in (200, 201) and c2 == 403 and "kostenlos_grenze" in json.dumps(d2), f"{tag}: kostenlos: erster Alarm ok, zweiter abgelehnt (kostenlos_grenze)", (c1, c2, d2))
        if voll and PK:
            await vollstaendig(pg, tag, k, fehler)
        elif voll:
            blockiert(f"{tag}: bestellen mit 4242, Bestaetigungsseite und -mail, Testphase/Abbuchung, Kuendigung, Widerruf (Browser)")
        pruefe(not fehler, f"{tag}: keine Konsolenfehler", fehler[:3])
    except Exception as x:  # Abbruchregel E-21: Fehler festhalten, Bild sichern, mit der naechsten Groesse weitermachen
        pruefe(False, f"{tag}: Ablauf abgebrochen", "%s: %s" % (type(x).__name__, str(x).splitlines()[0][:300]))
        try:
            pruefe(False, f"{tag}: Meldung auf der Seite", (await pg.inner_text("#f-bestellen", timeout=2000)) if "bestellen" in pg.url else pg.url)
        except Exception:
            pass
        await bildschirmfoto(b, tag)
    finally:
        await ctx.close()
        await b.close()
        testlauf.chrome_aufraeumen() if hasattr(testlauf, "chrome_aufraeumen") else None


async def vollstaendig(pg, tag, k, fehler=()):
    t_best = time.time()
    await pg.click("[data-konto=premium]") if await pg.locator("[data-konto=premium]").count() else None
    await pg.click("#abo-start")
    await pg.wait_for_url("**/bestellen.html**")
    await bestellseite_layout(pg, tag)
    await zahlen(pg)
    await pg.wait_for_selector("#schritt-fertig:not([hidden])", timeout=60000)
    t = await pg.inner_text("#schritt-fertig")
    pruefe("Danke, dein Premium läuft." in t and "Testphase bis" in t and "Erste Abbuchung am" in t and "Verträge hier kündigen" in t,
           f"{tag}: Bestaetigungsseite (Abo, Testphase bis, erste Abbuchung, Kuendigungslink)", t[:200])
    ok, ev = ai.zugestellt(k["email"], "Deine Bestellung", t_best)
    pruefe(ok, f"{tag}: Bestaetigungsmail zugestellt", ev)
    c, d = ai.api(k, "alarme", {"richtung": "unter", "schwelle": 20, "kanal": "push"})
    pruefe(c in (200, 201), f"{tag}: nach dem Upgrade ist der zweite Alarm erlaubt", (c, d))
    await teilen_ohne_404(pg, tag, fehler)
    t_e = time.time()
    c, d = ai.werkzeug(k, "erinnerung")
    ok, ev = ai.zugestellt(k["email"], "Testphase endet", t_e)
    pruefe(c == 200 and ok, f"{tag}: Erinnerungsmail zugestellt", ev)
    # Testphase beenden ueber den Knopf im Konto
    t_z = time.time()
    await pg.goto(TEST + "/", wait_until="networkidle")
    await pg.evaluate("()=>InvestTimer.oeffneKonto(null,'konto')")
    await pg.wait_for_selector("#konto-dialog [data-tw=testphase_beenden]", timeout=20000)
    await pg.click("[data-tw=testphase_beenden]")
    await pg.wait_for_function("()=>/Testphase beendet/.test(document.querySelector('#tw-meldung')?.textContent||'')", timeout=90000)
    pruefe((ai.stand(k) or {}).get("status") == "aktiv", f"{tag}: Testphase per Test Clock beendet, aktiv")
    ok, ev = ai.zugestellt(k["email"], "Zahlung erhalten", t_z)
    pruefe(ok, f"{tag}: erste Abbuchung, Mail zugestellt", ev)
    # Kuendigen im Konto
    t_k = time.time()
    await pg.click("#abo-kuendigen")
    await pg.click("#abo-kuendigen-ja")
    await pg.wait_for_function("()=>/Gekündigt. Dein Abo endet am/.test(document.querySelector('#konto-dialog')?.innerText||'')", timeout=60000)
    pruefe("Gekündigt. Dein Abo endet am" in await pg.inner_text("#konto-dialog"), f"{tag}: Kuendigung im Konto mit Datum")
    ok, ev = ai.zugestellt(k["email"], "Kündigungsbestätigung", t_k)
    pruefe(ok, f"{tag}: Kuendigungsmail zugestellt", ev)
    # Widerruf ohne Login (neues Abo nach Zuruecksetzen)
    ai.werkzeug(k, "zuruecksetzen")
    await pg.goto(TEST + "/bestellen.html?tarif=monatlich", wait_until="networkidle")
    await pg.wait_for_selector("#bestellen:not([disabled])", timeout=30000)
    await zahlen(pg, "5555555555554444")
    await pg.wait_for_selector("#schritt-fertig:not([hidden])", timeout=60000)
    t_w = time.time()
    await pg.goto(TEST + "/vertrag-widerrufen.html")
    await pg.fill("#name", "E2E Test")
    await pg.fill("#email", k["email"])
    await pg.click("#erklaerung button[type=submit]")
    await pg.wait_for_selector(".bestaetigung", timeout=60000)
    pruefe(not (ai.stand(k) or {}).get("premium"), f"{tag}: Widerruf ohne Login: Premium sofort beendet")
    ok, ev = ai.zugestellt(k["email"], "Widerruf", t_w)
    pruefe(ok, f"{tag}: Widerrufsmail zugestellt", ev)
    # Konto loeschen im Dialog
    await pg.goto(TEST + "/", wait_until="networkidle")
    await pg.evaluate("()=>InvestTimer.oeffneKonto(null,'konto')")
    await pg.wait_for_selector("#konto-dialog .konto-loeschen")
    await pg.click("#konto-dialog .konto-loeschen summary")
    await pg.fill("#loeschen-wort", "löschen")
    t_l = time.time()
    await pg.click("#konto-loeschen")
    await pg.wait_for_function("()=>/Dein Konto ist gelöscht/.test(document.querySelector('#konto-dialog')?.innerText||'')", timeout=60000)
    pruefe(True, f"{tag}: Konto geloescht")
    ok, ev = ai.zugestellt(k["email"], "gelöscht", t_l)
    pruefe(ok, f"{tag}: Loeschmail zugestellt", ev)
    k["geloescht"] = True


def aufraeumen():
    url, _ = auth_url()
    for k in konten:
        if not k.get("id"):
            continue
        try:
            if k.get("token") and not k.get("geloescht"):
                ai.werkzeug(k, "zuruecksetzen")
        except Exception:
            pass
        http("DELETE", url + "/auth/v1/admin/users/" + k["id"], kopf=_admin_kopf())


async def main():
    testlauf.nur_nachts("E2E Abo")
    testlauf.exklusiv() if hasattr(testlauf, "exklusiv") else None
    testlauf.warten_auf_ruhe(20)  # nie gleichzeitig mit dem Scraper (:00/:30)
    db = sqlite3.connect(ai.DB)
    db.execute("INSERT OR REPLACE INTO partner VALUES ('ALT-QA','QA abgelaufen',NULL,1,1000,NULL,?)", (int(time.time() * 1000),))
    db.commit(); db.close()
    nur = sys.argv[sys.argv.index("--nur") + 1] if "--nur" in sys.argv else None
    werkzeug = str(Path(__file__).resolve().parent.parent.parent / "tools" / "mail_echt.py")
    if "--echt-mail" in sys.argv:
        import subprocess
        r = subprocess.run([sys.executable, werkzeug, "freigeben", "--lauf", "E2E Abo" + (" " + nur if nur else ""), "--minuten", "45"],
                           capture_output=True, text=True, timeout=30)
        print("Echtlauf:", r.stdout.strip(), flush=True)
        pruefe(r.returncode == 0, "Echtlauf freigegeben (einmal je UTC-Tag)", r.stdout.strip())
    print("Mails:", "echt ueber Resend (markierter Echtlauf)" if ai.mail_echt() else "Mail-Senke, kein Resend", flush=True)
    try:
        async with async_playwright() as p:
            for w, h, name in GROESSEN:
                if nur and str(w) != nur:
                    continue
                await lauf_groesse(p, w, h, name, voll=(w == 390))
    finally:
        if "--echt-mail" in sys.argv:
            import subprocess
            subprocess.run([sys.executable, werkzeug, "sperren"], capture_output=True, timeout=30)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    finally:
        aufraeumen()
        ai.konten.clear()
    n = {s: sum(1 for x, _ in ergebnisse if x == s) for s in ("ok", "FEHL", "BLOCKIERT")}
    print("ERGEBNIS: %(ok)d ok, %(FEHL)d Fehler, %(BLOCKIERT)d blockiert" % n)
    sys.exit(0 if not n["FEHL"] and not n["BLOCKIERT"] else 1)
