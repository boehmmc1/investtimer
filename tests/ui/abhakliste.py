#!/usr/bin/env python3
"""Kompletter Durchlauf der Abhakliste aus /test-anleitung im Browser (Folgeauftrag 03.12.2026, Punkt 1) gegen test.investtimer.net.
Mails an echte Testadressen michelboehmer0911+...@gmail.com (Kopie info@), jede Mail bei Resend als zugestellt geprueft.

Ablaeufe (je Breite 375x812 oder 1280x860):
  N  Neues Konto, Monatsabo: abgemeldet ansehen, Premium-Dialog, Registrierung per Code auf der Bestellseite, Bestellseite ohne Scrollen,
     Codes TEST60/GIBTSNICHT, Abbrechen (kein Abo, keine Bestellmail), Bestellen 4242, Bestaetigung + Mail, Erinnerung, Testphase beenden,
     Abbuchung (Monat vorspulen), Zahlungsausfall, Kuendigen im Konto, Zuruecksetzen, neues Abo (5555) + Widerruf ohne Login, Konto loeschen
  J  Neues Konto, Jahresabo mit TEST60: Registrierung, 60 Tage, Bestellen (4000 0566 5566 5556), Testphase beenden, Ein Jahr vorspulen,
     Kuendigen (Ende in einem Monat, Erstattung), Monat vorspulen -> Teilerstattung in Stripe, Zuruecksetzen, Konto loeschen
  F  Kostenloses Konto +frei: Startzustand wie Testanleitung (1 Alarm), zweiter Alarm mit Hinweis abgelehnt, nach Upgrade erlaubt,\n     Beispielfrage ja, eigene Frage -> Premium, Zuruecksetzen stellt den Stand der Anleitung her
Vor jedem Ablauf: Resend-Tageszaehler < IT_MAIL_GRENZE (Standard 70), sonst Abbruch (Kontingent fuer echte Anmeldecodes).
Aufruf: /opt/investtimer-qa/venv/bin/python tests/ui/abhakliste.py --breite 375 [--ablauf N,J,F] ; Ergebnis tests/ui/../.. -> stdout"""
import asyncio
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "qa"))
os.environ.setdefault("QA_SEITE", "https://test.investtimer.net")
import e2e_abo as e  # noqa: E402  (seite, premium_dialog, bestellseite_layout, codes, zahlen, otp, pruefe, ergebnisse)
from e2e_abo import pruefe, TEST  # noqa: E402
import abo_integration as ai  # noqa: E402
from gemeinsam import http, auth_url, _admin_kopf  # noqa: E402
import testlauf  # noqa: E402
from playwright.async_api import async_playwright  # noqa: E402

RESEND = open("/root/.investtimer/resend-key").read().strip()
GRENZE = int(os.environ.get("IT_MAIL_GRENZE", "70"))
arg = lambda n, s: sys.argv[sys.argv.index(n) + 1] if n in sys.argv else s
BREITE = int(arg("--breite", "375"))
HOEHE = 812 if BREITE < 500 else 860
ABLAEUFE = arg("--ablauf", "N,J,F").split(",")
STEMPEL = time.strftime("%d%H%M")


def resend_heute():
    """Mails heute (UTC) laut Resend-Liste."""
    heute = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    n, nach = 0, None
    for _ in range(5):
        req = urllib.request.Request("https://api.resend.com/emails?limit=100" + ("&after=" + nach if nach else ""),
                                     headers={"Authorization": "Bearer " + RESEND, "User-Agent": "investtimer-qa"})
        d = json.load(urllib.request.urlopen(req, timeout=20))
        for m in d.get("data", []):
            if not m["created_at"].startswith(heute):
                return n
            n += 1
        if not d.get("has_more"):
            return n
        nach = d["data"][-1]["id"]
        time.sleep(0.2)
    return n


def code_mail_zugestellt(email, nach, warten=90):
    """Anmeldecode-Mail (Supabase-SMTP) an email seit nach bei Resend 'delivered'?"""
    ende, letzter = time.time() + warten, None
    while time.time() < ende:
        req = urllib.request.Request("https://api.resend.com/emails?limit=50", headers={"Authorization": "Bearer " + RESEND, "User-Agent": "investtimer-qa"})
        for m in json.load(urllib.request.urlopen(req, timeout=20)).get("data", []):
            t = datetime.fromisoformat(m["created_at"].replace(" ", "T").replace("+00", "+00:00")).timestamp()
            if email in (m.get("to") or []) and t >= nach - 5:
                letzter = m.get("last_event")
                if letzter == "delivered":
                    return True, m.get("subject")
        time.sleep(5)
    return False, letzter


def sitzung(email):
    """Anmeldung ohne Mail (Admin-Code + verify) fuer bestehende Testkonten. Rueckgabe dict fuer localStorage + Konto-Infos."""
    url, anon = auth_url()
    c, d, _ = http("POST", url + "/auth/v1/admin/generate_link", {"type": "magiclink", "email": email}, _admin_kopf())
    otp = d.get("email_otp") or (d.get("properties") or {}).get("email_otp")
    c, t, _ = http("POST", url + "/auth/v1/verify", {"type": "magiclink", "email": email, "token": otp}, {"apikey": anon})
    if c != 200:
        c, t, _ = http("POST", url + "/auth/v1/verify", {"type": "email", "email": email, "token": otp}, {"apikey": anon})
    uid = json.loads(__import__("base64").urlsafe_b64decode(t["access_token"].split(".")[1] + "=="))["sub"]
    return {"email": email, "id": uid, "token": t["access_token"],
            "ls": {"access_token": t["access_token"], "refresh_token": t["refresh_token"], "expires_at": int(time.time()) + t.get("expires_in", 3600)}}


async def anmelden(pg, k):
    await pg.goto(TEST + "/impressum.html", wait_until="domcontentloaded")  # leichte Seite derselben Herkunft fuer localStorage
    await pg.evaluate("s=>localStorage.setItem('investtimer-sitzung',JSON.stringify(s))", k["ls"])


async def konto_oeffnen(pg):
    await pg.goto(TEST + "/", wait_until="networkidle")
    await pg.evaluate("()=>InvestTimer.oeffneKonto(null,'konto')")
    await pg.wait_for_selector("#konto-dialog[open]", timeout=20000)


async def werkzeug(pg, aktion, erwartet, warten=90000):  # Abbruchregel E-21: Testschritt hoechstens 90 s
    await pg.wait_for_selector("#konto-dialog [data-tw=%s]" % aktion, timeout=30000)
    await pg.click("#konto-dialog [data-tw=%s]" % aktion)
    await pg.wait_for_function("e=>(document.querySelector('#tw-meldung')?.textContent||'').includes(e)", arg=erwartet, timeout=warten)


def mail(k, betreff, nach, tag):
    ok, ev = ai.zugestellt(k["email"], betreff, nach, warten=90)
    pruefe(ok, f"{tag}: Mail '{betreff}' an {k['email']} zugestellt", ev)
    return ok


def keine_mail(k, betreff, nach, tag):
    time.sleep(8)
    pruefe(not any(betreff in b for _, b in ai.mail_ids(k["email"], nach)), f"{tag}: keine Mail '{betreff}'")


def kontingent_pruefen(tag):
    if not ai.mail_echt():
        return True  # Mail-Senke (E-24): Resend wird nicht belastet
    n = resend_heute()
    print(f"     Resend heute: {n} Mails (Grenze fuer diesen Lauf {GRENZE})", flush=True)
    if n >= GRENZE:
        pruefe(False, f"{tag}: Abbruch, Resend heute {n} >= {GRENZE} (Kontingent fuer echte Anmeldecodes)")
        return False
    return True


async def registrieren(pg, email, tag, tarif="monatlich"):
    """Registrierung per Code direkt auf der Bestellseite. Code kommt per Mail (Supabase); eingegeben wird ein frischer Admin-Code."""
    t0 = time.time()
    await pg.goto(TEST + "/bestellen.html?tarif=" + tarif, wait_until="networkidle")
    await pg.wait_for_selector("#schritt-konto:not([hidden])")
    await pg.fill("#mail", email)
    echt = await e.code_ohne_mail(pg, email)
    await pg.click("#form-mail button[type=submit]")
    await pg.wait_for_selector("#form-code:not([hidden])", timeout=20000)
    if echt:
        ok, ev = code_mail_zugestellt(email, t0)
        pruefe(ok, f"{tag}: Anmeldecode-Mail an {email} zugestellt", ev)
    else:
        print(f"     {tag}: Anmeldecode-Mail nur im markierten Echtlauf (Mail-Senke, E-24)", flush=True)
    await pg.fill("#otp", e.otp(email) or "")
    await pg.click("#form-code button[type=submit]")
    await pg.wait_for_selector("#schritt-bestellen:not([hidden])", timeout=30000)
    s = await pg.evaluate("()=>JSON.parse(localStorage.getItem('investtimer-sitzung')||'null')")
    uid = json.loads(__import__("base64").urlsafe_b64decode(s["access_token"].split(".")[1] + "=="))["sub"]
    pruefe(bool(uid), f"{tag}: registriert per Code, weiter zur Bestellung")
    return {"email": email, "id": uid, "token": s["access_token"]}


async def ablauf_n(b, tag):
    ctx, pg, fehler = await e.seite(b, BREITE, HOEHE)
    k = None
    try:
        await pg.goto(TEST + "/", wait_until="networkidle")
        z = await pg.evaluate("()=>({zeile:!!document.querySelector('#zeitversatz-zeile:not([hidden])'),band:document.querySelector('.test-band')?.textContent})")
        pruefe(z["zeile"] and "TESTUMGEBUNG" in (z["band"] or ""), f"{tag}: abgemeldet: Stand vom Vormonat", z)
        await e.premium_dialog(pg, tag)
        email = f"michelboehmer0911+n{BREITE}x{STEMPEL}@gmail.com"
        await pg.click("#abo-start")
        await pg.wait_for_url("**/bestellen.html**")
        k = await registrieren(pg, email, tag)
        await e.bestellseite_layout(pg, tag)
        await e.codes(pg, tag)
        t_ab = time.time()
        await pg.click("#abbrechen")
        await pg.wait_for_selector("#konto-dialog[open] #abo-start", timeout=20000)
        st = ai.stand(k)
        pruefe(not st.get("premium") and st.get("status") in (None, "frei"), f"{tag}: Abbrechen -> Premium-Dialog, kein Abo", st.get("status"))
        keine_mail(k, "Deine Bestellung", t_ab, tag)
        # Bestellen mit 4242 (Monatsabo)
        await pg.click("input[name=tarif][value=monatlich]", force=True)
        await pg.click("#abo-start")
        await pg.wait_for_url("**/bestellen.html**")
        await e.bestellseite_layout(pg, tag)
        t_b = time.time()
        await e.zahlen(pg)
        await pg.wait_for_selector("#schritt-fertig:not([hidden])", timeout=60000)
        t = await pg.inner_text("#schritt-fertig")
        pruefe("Danke, dein Premium läuft." in t and "Testphase bis" in t and e.datum_in(30) in t and "Verträge hier kündigen" in t,
               f"{tag}: Bestaetigungsseite (Abo, Testphase bis {e.datum_in(30)}, erste Abbuchung, Kuendigungslink)", t[:200])
        mail(k, "Deine Bestellung", t_b, tag)
        await e.teilen_ohne_404(pg, tag, fehler)   # A2 07.12.2026: Teilen mit Premium, Bild ohne 404
        # Testwerkzeuge im Konto
        await konto_oeffnen(pg)
        t_e = time.time()
        await werkzeug(pg, "erinnerung", "Erinnerungsmail gesendet")
        mail(k, "Testphase endet", t_e, tag)
        t_z = time.time()
        await werkzeug(pg, "testphase_beenden", "Testphase beendet")
        pruefe(ai.stand(k).get("status") == "aktiv", f"{tag}: Testphase beendet -> Status aktiv")
        mail(k, "Zahlung erhalten", t_z, tag)
        t_m = time.time()
        await werkzeug(pg, "monat", "Einen Monat vorgespult")
        mail(k, "Zahlung erhalten", t_m, tag)
        t_f = time.time()
        await werkzeug(pg, "zahlungsausfall", "Zahlungsausfall")
        st = ai.stand(k)
        txt = await pg.inner_text("#konto-dialog")
        pruefe(st.get("status") == "zahlungsproblem" or "Zahlung offen" in txt, f"{tag}: Zahlungsausfall -> Zahlung offen",
               st.get("status"))
        mail(k, "Zahlung fehlgeschlagen", t_f, tag)
        # Kuendigen im Konto
        t_k = time.time()
        await pg.click("#abo-kuendigen")
        await pg.click("#abo-kuendigen-ja")
        await pg.wait_for_function("()=>/Gekündigt/.test(document.querySelector('#konto-dialog')?.innerText||'')", timeout=60000)  # nicht .ok: auch #tw-meldung
        pruefe("Gekündigt. Dein Abo endet am" in await pg.inner_text("#konto-dialog"), f"{tag}: Kuendigung im Konto mit Wirkungsdatum")
        mail(k, "Kündigungsbestätigung", t_k, tag)
        # Zuruecksetzen, neues Abo, Widerruf ohne Login
        await konto_oeffnen(pg)
        await werkzeug(pg, "zuruecksetzen", "zurückgesetzt")
        await pg.goto(TEST + "/bestellen.html?tarif=monatlich", wait_until="networkidle")
        await pg.wait_for_selector("#bestellen:not([disabled])", timeout=30000)
        t_b2 = time.time()
        await e.zahlen(pg, "5555555555554444")
        await pg.wait_for_selector("#schritt-fertig:not([hidden])", timeout=60000)
        mail(k, "Deine Bestellung", t_b2, tag)
        t_w = time.time()
        await pg.goto(TEST + "/", wait_until="networkidle")
        await pg.click("footer a[href*='vertrag-widerrufen']")
        await pg.wait_for_url("**/vertrag-widerrufen**")
        await pg.fill("#name", "Michel Test")
        await pg.fill("#email", k["email"])
        await pg.click("#erklaerung button[type=submit]")
        await pg.wait_for_selector(".bestaetigung", timeout=60000)
        pruefe(not ai.stand(k).get("premium"), f"{tag}: Widerruf ueber die Fusszeile: Abo sofort beendet")
        mail(k, "Widerruf", t_w, tag)
        # Konto loeschen
        await konto_oeffnen(pg)
        await pg.click("#konto-dialog .konto-loeschen summary")
        await pg.fill("#loeschen-wort", "löschen")
        t_l = time.time()
        await pg.click("#konto-loeschen")
        await pg.wait_for_function("()=>/Dein Konto ist gelöscht/.test(document.querySelector('#konto-dialog')?.innerText||'')", timeout=60000)
        pruefe(True, f"{tag}: Konto geloescht")
        mail(k, "gelöscht", t_l, tag)
        k["geloescht"] = True
        pruefe(not fehler, f"{tag}: keine Konsolenfehler (Ablauf N)", fehler[:3])
    finally:
        await ctx.close()
        if k and not k.get("geloescht"):
            aufraeumen(k)


async def ablauf_j(b, tag):
    ctx, pg, fehler = await e.seite(b, BREITE, HOEHE)
    k = None
    try:
        email = f"michelboehmer0911+j{BREITE}x{STEMPEL}@gmail.com"
        k = await registrieren(pg, email, tag, "jaehrlich")
        await pg.wait_for_selector("#bestellen:not([disabled])", timeout=30000)
        await pg.fill("#partner", "GIBTSNICHT")
        await pg.press("#partner", "Tab")
        await pg.wait_for_timeout(1800)
        pruefe(await pg.inner_text("#h-partner") == "Diesen Code kennen wir nicht.", f"{tag}: Code GIBTSNICHT -> Fehlermeldung")
        await pg.fill("#partner", "TEST60")
        await pg.press("#partner", "Tab")
        await pg.wait_for_timeout(1800)
        pruefe(await pg.inner_text("#h-partner") == "Code gilt: 60 Tage kostenlos." and e.datum_in(60) in await pg.inner_text("#ab"),
               f"{tag}: TEST60 -> 60 Tage kostenlos, Datum {e.datum_in(60)}")
        t_b = time.time()
        await e.zahlen(pg, "4000056655665556")
        await pg.wait_for_selector("#schritt-fertig:not([hidden])", timeout=60000)
        t = await pg.inner_text("#schritt-fertig")
        pruefe(e.datum_in(60) in t, f"{tag}: Bestaetigung Testphase 60 Tage bis {e.datum_in(60)}", t[:200])
        mail(k, "Deine Bestellung", t_b, tag)
        await konto_oeffnen(pg)
        t_z = time.time()
        await werkzeug(pg, "testphase_beenden", "Testphase beendet")
        mail(k, "Zahlung erhalten", t_z, tag)
        t_j = time.time()
        await werkzeug(pg, "jahr", "Ein Jahr vorgespult", 300000)  # Ausnahme E-21: 7 Test-Clock-Schritte, ueblich ca. 100 s
        mail(k, "Zahlung erhalten", t_j, tag)
        t_k = time.time()
        await pg.click("#abo-kuendigen")
        await pg.click("#abo-kuendigen-ja")
        await pg.wait_for_function("()=>/Gekündigt/.test(document.querySelector('#konto-dialog')?.innerText||'')", timeout=60000)  # nicht .ok: auch #tw-meldung
        txt = await pg.inner_text("#konto-dialog")
        pruefe("Gekündigt" in txt, f"{tag}: Jahresabo gekuendigt", txt[:200])
        mail(k, "Kündigungsbestätigung", t_k, tag)
        ids = ai.mail_ids(k["email"], t_k)
        pruefe(any("Kündigung" in bt for _, bt in ids), f"{tag}: Kuendigungsmail vorhanden")
        await konto_oeffnen(pg)
        await werkzeug(pg, "monat", "Einen Monat vorgespult")
        kunde = ai.kunde_von(k)
        erst = []
        for _ in range(12):
            erst = [r.get("amount") for r in ai.stripe("GET", "refunds", {"limit": 30}).get("data", [])
                    if (r.get("metadata") or {}).get("grund") == "kuendigung_anteilig" and r.get("created", 0) >= t_k - 60
                    and ai.stripe("GET", "charges/" + r["charge"]).get("customer") == kunde]
            if erst:
                break
            time.sleep(10)
        pruefe(bool(erst), f"{tag}: Teilerstattung in Stripe nach Vertragsende (Cent)", erst)
        await werkzeug(pg, "zuruecksetzen", "zurückgesetzt")
        await pg.click("#konto-dialog .konto-loeschen summary")
        await pg.fill("#loeschen-wort", "löschen")
        t_l = time.time()
        await pg.click("#konto-loeschen")
        await pg.wait_for_function("()=>/Dein Konto ist gelöscht/.test(document.querySelector('#konto-dialog')?.innerText||'')", timeout=60000)
        mail(k, "gelöscht", t_l, tag)
        k["geloescht"] = True
        pruefe(not fehler, f"{tag}: keine Konsolenfehler (Ablauf J)", fehler[:3])
    finally:
        await ctx.close()
        if k and not k.get("geloescht"):
            aufraeumen(k)


SOLL = json.loads((Path(__file__).resolve().parents[2] / "tools" / "testkonten.json").read_text(encoding="utf-8"))["konten"]


def alarme_soll(name):
    return sorted((a["richtung"], a["schwelle"], a.get("kanal", "push")) for a in SOLL[name]["alarme"])


def alarme_ist(k):
    return sorted((a["richtung"], a["schwelle"], a.get("kanal")) for a in (ai.api(k, "alarme", methode="GET")[1].get("alarme") or []))


def premium_setzen(k, an):
    """Upgrade fuer den Schritt 'nach Upgrade erlaubt': Berechtigung in konto.db der Testinstanz (wie nach einer Bestellung, ohne Stripe)."""
    assert "://test." in TEST, "nur Testumgebung"
    import sqlite3
    from gemeinsam import TEST_KONTO_DB
    with sqlite3.connect(TEST_KONTO_DB) as db:
        if an:
            db.execute("INSERT OR REPLACE INTO berechtigung (uid, status, kanal, premium_bis, stand_ms, aktualisiert) VALUES (?,?,?,?,?,?)",
                       (k["id"], "aktiv", "promo", int(time.time() * 1000) + 3600000, 0, int(time.time())))
        else:
            db.execute("DELETE FROM berechtigung WHERE uid=?", (k["id"],))


async def ablauf_f(b, tag):
    """Kostenloses Konto (Befund 04.12.2026): Startzustand wie Testanleitung (1 Alarm), zweiter Alarm im Browser mit Hinweis abgelehnt,
    nach Upgrade erlaubt, "Testkonto zuruecksetzen" stellt den Stand der Anleitung wieder her."""
    ctx, pg, fehler = await e.seite(b, BREITE, HOEHE)
    k = sitzung("michelboehmer0911+frei@gmail.com")
    try:
        start = alarme_ist(k)
        pruefe(start == alarme_soll("frei"), f"{tag}: Startzustand wie Testanleitung (Alarme {alarme_soll('frei')})", start)
        if start != alarme_soll("frei"):
            ai.werkzeug(k, "zuruecksetzen")  # weiter mit dem Stand der Anleitung
        await anmelden(pg, k)
        await pg.goto(TEST + "/", wait_until="networkidle")
        z = await pg.evaluate("()=>!!document.querySelector('#zeitversatz-zeile:not([hidden])')")
        pruefe(z, f"{tag}: kostenloses Konto sieht den Stand vom Vormonat")
        # zweiter Alarm im Browser: Premium-Dialog mit verstaendlichem Hinweis, nichts angelegt
        await pg.click("#alarm-karte button"); await pg.wait_for_timeout(800)
        if await pg.locator('[data-alarm="neu"]').count():
            await pg.click('[data-alarm="neu"]'); await pg.wait_for_timeout(500)
        await pg.click('[data-richtung="unter"]'); await pg.wait_for_timeout(200)
        await pg.click('[data-alarm="speichern"]'); await pg.wait_for_timeout(1500)
        grund = await pg.evaluate("()=>document.querySelector('#konto-dialog[open] .paywall-grund')?.innerText||''")
        pruefe("ein Alarm enthalten" in grund, f"{tag}: zweiter Alarm abgelehnt mit Hinweis \"{grund}\"")
        pruefe(alarme_ist(k) == alarme_soll("frei"), f"{tag}: kein zweiter Alarm angelegt", alarme_ist(k))
        c2, d2 = ai.api(k, "alarme", {"richtung": "unter", "schwelle": 20, "kanal": "push"})
        pruefe(c2 == 403 and "kostenlos_grenze" in json.dumps(d2), f"{tag}: API lehnt den zweiten Alarm ab (403 kostenlos_grenze)", (c2, d2))
        # nach Upgrade erlaubt
        premium_setzen(k, True)
        c3, d3 = ai.api(k, "alarme", {"richtung": "unter", "schwelle": 20, "kanal": "push"})
        pruefe(c3 in (200, 201) and len(alarme_ist(k)) == 2, f"{tag}: nach Upgrade ist der zweite Alarm erlaubt", (c3, alarme_ist(k)))
        premium_setzen(k, False)
        c5, d5 = ai.api(k, "chat", {"frage": "Was bewegt den Wert gerade?", "verlauf": [], "sprache": "de"})
        c6, d6 = ai.api(k, "chat", {"frage": "Eigene Frage aus dem Durchlauf %s?" % STEMPEL, "verlauf": [], "sprache": "de"})
        pruefe(c5 == 200, f"{tag}: Beispielfrage der KI funktioniert", c5)
        pruefe(c6 in (402, 403, 429) and ("premium" in json.dumps(d6) or "limit" in json.dumps(d6)), f"{tag}: eigene Frage fuehrt zu Premium", (c6, d6))
        # Zuruecksetzen stellt den Stand der Anleitung her
        ai.werkzeug(k, "zuruecksetzen")
        pruefe(alarme_ist(k) == alarme_soll("frei"), f"{tag}: \"Testkonto zuruecksetzen\" stellt den Stand der Anleitung her", alarme_ist(k))
        pruefe(not fehler, f"{tag}: keine Konsolenfehler (Ablauf F)", fehler[:3])
    finally:
        await ctx.close()
        try:
            premium_setzen(k, False)
        except Exception:
            pass


def aufraeumen(k):
    try:
        ai.werkzeug(k, "zuruecksetzen")
    except Exception:
        pass
    url, _ = auth_url()
    http("DELETE", url + "/auth/v1/admin/users/" + k["id"], kopf=_admin_kopf())


async def main():
    testlauf.nur_nachts("Abhakliste")
    testlauf.exklusiv() if hasattr(testlauf, "exklusiv") else None
    async with async_playwright() as p:
        for a in ABLAEUFE:
            tag = f"{a} {BREITE}x{HOEHE}"
            if a in ("N", "J") and not kontingent_pruefen(tag):
                break
            testlauf.warten_auf_ruhe(14)
            b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
            try:
                await {"N": ablauf_n, "J": ablauf_j, "F": ablauf_f}[a](b, tag)
            except Exception as x:
                pruefe(False, f"{tag}: Ablauf abgebrochen", "%s: %s" % (type(x).__name__, str(x)[:300]))
                await e.bildschirmfoto(b, tag)
            finally:
                await b.close()
                testlauf.chrome_aufraeumen() if hasattr(testlauf, "chrome_aufraeumen") else None
    ok = sum(1 for r in e.ergebnisse if r[0] == "ok")
    print("\nERGEBNIS %d ok, %d Fehler" % (ok, len(e.ergebnisse) - ok))
    return 0 if ok == len(e.ergebnisse) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
