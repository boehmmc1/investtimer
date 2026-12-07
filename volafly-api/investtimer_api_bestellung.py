# --- InvestTimer: eigene Bestellseite, Laufzeiten, Erstattung, Partner-Code, Testwerkzeuge (Gesamtauftrag 02.12.2026) ---
# In volafly_chat.py nach investtimer_api_vertrag.py eingefuegt. Nur sinnvoll mit IT_PAYWALL=1 und Stripe (Testmodus auf test).
# Ablauf Bestellung: /abo/bestellung (SetupIntent fuer das Payment Element) -> Zahlfeld bestaetigt -> /abo/bestellung/abschliessen
# (Abo mit Testphase, Zahlungsmittel als Standard) -> Bestaetigungsseite + Bestellmail. Abbrechen: SetupIntent wird storniert.
# Schalter: IT_KLEINUNTERNEHMER=1 (Hinweis § 19 UStG statt "Preise inkl. USt.", Provision vom Brutto), IT_TESTUMGEBUNG=1
# (Kunden bekommen eine Stripe Test Clock; Testwerkzeuge aktiv).
import investtimer_abo as _abo

IT_STRIPE_VERSION = "2024-06-20"


async def _it_thread(funktion, *args):
    """Blockierende Arbeit (Stripe, Mail, Test Clocks) im Threadpool: die Ereignisschleife bleibt frei. Wichtig in der Testumgebung,
    deren Mailfilter in derselben Instanz laeuft (sonst Selbstaufruf -> Zeitueberschreitung)."""
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(funktion, *args)


def _it_s(methode, pfad, felder=None, schluessel=None):
    """Stripe mit fester API-Version. Rueckgabe (status, json)."""
    s = _it_stripe()
    if not s:
        return 503, {"error": {"code": "stripe_aus"}}
    url = s.get("api", "https://api.stripe.com") + "/v1/" + pfad
    kopf = {"Stripe-Version": IT_STRIPE_VERSION}
    if schluessel:
        kopf["Idempotency-Key"] = schluessel
    try:
        if methode == "GET":
            r = _rq.get(url, params=felder or {}, auth=(s["secret"], ""), headers=kopf, timeout=20)
        elif methode == "DELETE":
            r = _rq.delete(url, params=felder or {}, auth=(s["secret"], ""), headers=kopf, timeout=20)
        else:
            r = _rq.post(url, data=felder or {}, auth=(s["secret"], ""), headers=kopf, timeout=20)
        d = r.json()
    except Exception as e:
        print(f"[investtimer] stripe {pfad.split('/')[0]}: {type(e).__name__}", flush=True)
        return 502, {"error": {"code": "netz"}}
    if r.status_code >= 300:
        print(f"[investtimer] stripe {methode} {pfad.split('/')[0]}: HTTP {r.status_code} {(d.get('error') or {}).get('code')}", flush=True)
    return r.status_code, d


def _it_stripe_pk():
    s = _it_stripe() or {}
    if s.get("publishable"):
        return s["publishable"]
    name = (_it_env("IT_STRIPE_DATEI").strip() or "stripe") + "-pk"
    try:
        with open(os.path.join(os.environ.get("IT_GEHEIM_DIR", "/root/.investtimer"), name)) as f:
            pk = f.read().strip()
        return pk if pk.startswith("pk_test_") or (pk.startswith("pk_live_") and _it_schalter("IT_ZAHLUNG_LIVE")) else ""
    except OSError:
        return ""


def _it_testumgebung():
    return os.environ.get("IT_TESTUMGEBUNG") == "1"


def _it_jetzt_stripe(kunde_oder_abo):
    """'Jetzt' aus Sicht von Stripe: bei Test Clocks die Uhrzeit der Uhr, sonst die echte Zeit (Unix-Sekunden)."""
    uhr = (kunde_oder_abo or {}).get("test_clock")
    if isinstance(uhr, dict):
        return int(uhr.get("frozen_time") or time.time())
    if uhr:
        c, d = _it_s("GET", "test_helpers/test_clocks/" + uhr)
        if c == 200:
            return int(d["frozen_time"])
    return int(time.time())


def _it_preis(tarif):
    return (_konto.TARIFE.get(tarif) or {}).get("cent", 0)


def _it_kunde(uid, email):
    """Stripe-Kunde des Kontos (anlegen, wenn noch keiner). Testumgebung: jeder neue Kunde bekommt eine eigene Test Clock."""
    kunde = (_konto.roh(uid) or {}).get("stripe_kunde")
    if kunde:
        c, d = _it_s("GET", "customers/" + kunde)
        if c == 200 and not d.get("deleted"):
            return d
    felder = {"metadata[app_user_id]": uid}
    if email:
        felder["email"] = email
    if _it_testumgebung():
        c, uhr = _it_s("POST", "test_helpers/test_clocks", {"frozen_time": str(int(time.time())), "name": "investtimer " + uid[:8]})
        if c != 200:
            return None
        felder["test_clock"] = uhr["id"]
    c, d = _it_s("POST", "customers", felder, schluessel="kunde-" + uid + "-" + str(int(time.time() // 60)))
    if c != 200:
        return None
    _konto.stripe_kunde_setzen(uid, d["id"])
    return d


def _it_laufendes_abo(kunde):
    if not kunde:
        return None
    c, d = _it_s("GET", "subscriptions", {"customer": kunde, "status": "all", "limit": 20, "expand[]": "data.test_clock"})
    if c != 200:
        return None
    laufend = [a for a in d.get("data", []) if a.get("status") in ("trialing", "active", "past_due", "unpaid")]
    return max(laufend, key=lambda a: a.get("created") or 0) if laufend else None


def _it_angebot(uid, email, tarif, code, fingerprint=None):
    gueltig, grund = _abo.code_pruefen(code) if code else (False, "leer")
    test = _abo.test_erlaubt(uid, email, fingerprint)
    tage = (_abo.TEST_TAGE_PARTNER if gueltig else _abo.TEST_TAGE) if test else 0
    return {"tarif": tarif, "testTage": tage, "codeGueltig": gueltig, "codeGrund": grund, "testErlaubt": test,
            "betragCent": _it_preis(tarif), "kleinunternehmer": _it_schalter("IT_KLEINUNTERNEHMER")}


@app.post("/v1/investtimer/abo/code")
async def it_abo_code(request: Request):
    return await _it_thread(_it_abo_code_sync, request, await _it_json(request))


def _it_abo_code_sync(request, _body):
    uid, fehler = _it_nutzer_oder_fehler(request)
    if fehler:
        return fehler
    d = _body
    gueltig, grund = _abo.code_pruefen(d.get("code"))
    vorhanden = _abo.partner_kunde_code(uid)
    if gueltig and vorhanden and vorhanden != _abo.code_norm(d.get("code")):
        gueltig, grund = False, "schon_code"
    return {"gueltig": gueltig, "grund": grund, "testTage": _abo.TEST_TAGE_PARTNER if gueltig else _abo.TEST_TAGE}


@app.post("/v1/investtimer/abo/bestellung")
async def it_abo_bestellung(request: Request):
    return await _it_thread(_it_abo_bestellung_sync, request, await _it_json(request))


def _it_abo_bestellung_sync(request, _body):
    """Bestellseite oeffnen: SetupIntent fuer das Payment Element, Angebot mit Datum der ersten Abbuchung."""
    uid, fehler = _it_nutzer_oder_fehler(request)
    if fehler:
        return fehler
    d = _body
    tarif, code = d.get("tarif"), _abo.code_norm(d.get("code"))
    if not _it_schalter("IT_PAYWALL") or not _it_stripe():
        return _JSONResp({"error": "zahlung_inaktiv"}, status_code=503)
    pk = _it_stripe_pk()  # ohne oeffentlichen Schluessel zeigt die Seite "Zahlfeld nicht verfuegbar"; der Serverablauf bleibt nutzbar
    if tarif not in _konto.TARIFE:
        return _JSONResp({"error": "tarif"}, status_code=400)
    _it_abgleich(uid)
    try:
        _konto.kaufen_erlaubt(uid)
    except _konto.Fehler as f:
        return _JSONResp({"error": f.code}, status_code=f.status)
    if code:
        ok, grund = _abo.code_pruefen(code)
        if not ok:
            return _JSONResp({"error": "code", "grund": grund}, status_code=400)
    email = _it_email(request)
    kunde = _it_kunde(uid, email)
    if not kunde:
        return _it_aus()
    c, si = _it_s("POST", "setup_intents", {"customer": kunde["id"], "usage": "off_session", "payment_method_types[]": "card",
                                            "metadata[app_user_id]": uid, "metadata[tarif]": tarif})
    if c != 200:
        return _it_aus()
    with _abo.verbinden() as db:
        db.execute("INSERT INTO bestellung (uid, setup_intent, tarif, code, status, erstellt) VALUES (?,?,?,?,?,?)",
                   (uid, si["id"], tarif, code or None, "offen", _konto.jetzt_ms()))
    a = _it_angebot(uid, email, tarif, code)
    jetzt = _it_jetzt_stripe(kunde)
    erste = jetzt + a["testTage"] * 86400
    a.update(clientSecret=si["client_secret"], setupIntent=si["id"], pk=pk, heuteCent=0 if a["testTage"] else a["betragCent"],
             ersteAbbuchung=erste, satz=_abo.bedingung_text(tarif, erste, a["testTage"], "de"), satzEn=_abo.bedingung_text(tarif, erste, a["testTage"], "en"),
             email=email)
    return a


def _it_bestellung_lesen(uid, si):
    with _abo.verbinden() as db:
        r = db.execute("SELECT * FROM bestellung WHERE setup_intent=? AND uid=?", (si, uid)).fetchone()
    return dict(r) if r else None


@app.post("/v1/investtimer/abo/bestellung/abbrechen")
async def it_abo_bestellung_abbrechen(request: Request):
    return await _it_thread(_it_abo_bestellung_abbrechen_sync, request, await _it_json(request))


def _it_abo_bestellung_abbrechen_sync(request, _body):
    """Abbrechen jederzeit: SetupIntent stornieren bzw. hinterlegtes Zahlungsmittel wieder entfernen. Kein Abo, keine Mail."""
    uid, fehler = _it_nutzer_oder_fehler(request)
    if fehler:
        return fehler
    si = str(_body.get("setupIntent") or "")
    b = _it_bestellung_lesen(uid, si)
    if not b or b["status"] != "offen":
        return {"ok": True}
    c, d = _it_s("GET", "setup_intents/" + si)
    if c == 200 and d.get("status") == "succeeded" and d.get("payment_method"):
        _it_s("POST", "payment_methods/%s/detach" % d["payment_method"])
    elif c == 200 and d.get("status") not in ("canceled", "succeeded"):
        _it_s("POST", "setup_intents/%s/cancel" % si)
    with _abo.verbinden() as db:
        db.execute("UPDATE bestellung SET status='abgebrochen' WHERE setup_intent=?", (si,))
    return {"ok": True}


@app.post("/v1/investtimer/abo/bestellung/abschliessen")
async def it_abo_bestellung_abschliessen(request: Request):
    return await _it_thread(_it_abo_bestellung_abschliessen_sync, request, await _it_json(request))


def _it_abo_bestellung_abschliessen_sync(request, _body):
    """Nach "Zahlungspflichtig bestellen" (Zahlfeld bestaetigt): Abo anlegen. Idempotent je SetupIntent."""
    uid, fehler = _it_nutzer_oder_fehler(request)
    if fehler:
        return fehler
    body = _body
    si = str(body.get("setupIntent") or "")
    b = _it_bestellung_lesen(uid, si)
    if not b:
        return _JSONResp({"error": "bestellung"}, status_code=404)
    if "code" in body:  # Code kann auf der Bestellseite noch geaendert werden; ungueltige Codes werden ignoriert (Seite prueft vorher)
        b["code"] = _abo.code_norm(body.get("code")) or None
    if b["status"] == "bestellt":
        return _it_bestaetigung(uid)
    if b["status"] != "offen":
        return _JSONResp({"error": "abgebrochen"}, status_code=409)
    c, d = _it_s("GET", "setup_intents/" + si, {"expand[]": "payment_method"})
    if c != 200 or d.get("status") != "succeeded" or not d.get("payment_method"):
        return _JSONResp({"error": "zahlungsmittel"}, status_code=402)
    pm = d["payment_method"]
    kunde = d.get("customer")
    if kunde != (_konto.roh(uid) or {}).get("stripe_kunde"):
        return _JSONResp({"error": "kunde"}, status_code=409)
    try:
        _konto.kaufen_erlaubt(uid)
    except _konto.Fehler as f:
        return _JSONResp({"error": f.code}, status_code=f.status)
    fp = (pm.get("card") or {}).get("fingerprint")
    email = _it_email(request)
    code = b["code"] if b["code"] and _abo.code_pruefen(b["code"])[0] and _abo.partner_kunde_code(uid) in (None, b["code"]) else None
    a = _it_angebot(uid, email, b["tarif"], code, fp)
    s = _it_stripe()
    _it_s("POST", "customers/" + kunde, {"invoice_settings[default_payment_method]": pm["id"]})
    felder = {"customer": kunde, "items[0][price]": (s.get("preise") or {}).get(b["tarif"]), "default_payment_method": pm["id"],
              "metadata[app_user_id]": uid, "metadata[tarif]": b["tarif"], "off_session": "true",
              "payment_behavior": "allow_incomplete",  # ohne Testphase sofort abbuchen; 3-D Secure -> requires_action an die Seite "payment_settings[save_default_payment_method]": "on_subscription",
              "expand[]": "latest_invoice.payment_intent"}
    if code:
        felder["metadata[partner_code]"] = code
    if a["testTage"]:
        felder["trial_period_days"] = str(a["testTage"])
        felder["trial_settings[end_behavior][missing_payment_method]"] = "cancel"
    c, abo = _it_s("POST", "subscriptions", felder, schluessel="abo-" + si)
    if c != 200:
        return _it_aus()
    if a["testTage"]:
        _abo.test_merken(email, fp)
    if code:
        _abo.partner_kunde_setzen(uid, code, abo["id"])
    with _abo.verbinden() as db:
        db.execute("UPDATE bestellung SET status='bestellt', abo=? WHERE setup_intent=?", (abo["id"], si))
    pi = (abo.get("latest_invoice") or {}).get("payment_intent") or {}
    if abo.get("status") == "incomplete" and pi.get("status") == "requires_action":
        return {"aktion": pi.get("client_secret"), "setupIntent": si}
    _it_stripe_abgleich(uid, kunde)
    try:
        _it_bestellmail(uid, email, abo, a)
    except Exception as e:
        print(f"[investtimer] bestellmail: {type(e).__name__}", flush=True)
    return _it_bestaetigung(uid, abo)


def _it_bestaetigung(uid, abo=None):
    k = _konto.status(uid)
    if abo is None:
        abo = _it_laufendes_abo((_konto.roh(uid) or {}).get("stripe_kunde")) or {}
    test_bis = abo.get("trial_end") if abo.get("status") == "trialing" else None
    pos = ((abo.get("items") or {}).get("data") or [{}])[0]
    erste = test_bis or abo.get("current_period_end") or pos.get("current_period_end")
    return {"ok": True, "konto": k, "tarif": k.get("tarif"), "testBis": test_bis, "ersteAbbuchung": erste,
            "naechsteAbbuchung": None if test_bis else erste, "betragCent": _it_preis(k.get("tarif")),
            "partnerCode": _abo.partner_kunde_code(uid), "kuendigen": (_it_stripe() or {}).get("basis", "https://investtimer.net") + "/vertrag-kuendigen.html"}


def _it_rechtstext(name):
    for ordner in (os.path.dirname(os.path.abspath(__file__)), "/var/www/investtimer-test/docs/rechtstexte/entwurf"):
        try:
            with open(os.path.join(ordner, name)) as f:
                text = f.read()
            try:
                import investtimer_anbieter as _anb
                return _anb.einsetzen(text)   # Anbieterangaben aus anbieter.json (E-35)
            except Exception:
                return text
        except OSError:
            continue
    return ""


def _it_bestellmail(uid, email, abo, a):
    if not email or not _vertrag.abo_mail_einmal("%s:bestellung:%s" % (uid, abo.get("id"))):
        return False
    tarif = a["tarif"]
    t = _konto.TARIFE.get(tarif, {})
    test_bis = abo.get("trial_end") if abo.get("status") == "trialing" else None
    pos = ((abo.get("items") or {}).get("data") or [{}])[0]
    erste = test_bis or abo.get("current_period_end") or pos.get("current_period_end")
    basis = (_it_stripe() or {}).get("basis", "https://investtimer.net")
    steuer = "Kein Ausweis der Umsatzsteuer nach § 19 UStG." if _it_schalter("IT_KLEINUNTERNEHMER") else "Preise inkl. USt."
    zeilen = ["Hallo,", "vielen Dank für deine Bestellung. Hier ist dein Vertrag im Überblick:",
              "Vertrag: InvestTimer Premium, %s\nPreis: %s pro %s (%s)\n%s\nErste Abbuchung: %s über %s\nBestellt am: %s%s" % (
                  "Monatsabo" if tarif == "monatlich" else "Jahresabo", t.get("preis"), t.get("intervall"), steuer,
                  ("Kostenlose Testphase: %d Tage, bis %s" % (a["testTage"], _abo.datum_de(test_bis))) if test_bis else "Ohne Testphase",
                  _abo.datum_de(erste), t.get("preis"), _abo.datum_de(abo.get("created") or time.time()),
                  ("\nPartner-Code: " + _abo.partner_kunde_code(uid)) if _abo.partner_kunde_code(uid) else ""),
              _abo.bedingung_text(tarif, erste, a["testTage"]),
              "Kündigen kannst du jederzeit, auch ohne Anmeldung: %s/vertrag-kuendigen.html\nWiderrufen: %s/vertrag-widerrufen.html" % (basis, basis),
              "Wir erinnern dich sieben Tage vor dem Ende der Testphase per E-Mail." if test_bis else "",
              "— Abo-Bedingungen —\n\n" + _it_rechtstext("abo-bedingungen.md"),
              "— Widerrufsbelehrung —\n\n" + _it_rechtstext("widerrufsbelehrung.md")]
    return _vertrag.senden(_it_resend(), email, "Deine Bestellung: InvestTimer Premium", "\n\n".join(z for z in zeilen if z) + _vertrag.FUSS, kopie=True)


# --- Kuendigung nach Laufzeitregeln (Block D) --------------------------------------

def _it_abo_kuendigen(abo, uid=None, email=None, quelle="konto"):
    """Kuendigt ein Stripe-Abo nach den Laufzeitregeln. Rueckgabe {ende, erstattung_cent, monate, art}."""
    if abo.get("cancel_at_period_end") or abo.get("cancel_at"):
        ende = abo.get("cancel_at") or abo.get("current_period_end")
        e = _abo.erstattung_offen(abo["id"]) or {}
        return {"ende": ende, "erstattung_cent": e.get("betrag_cent", 0), "monate": e.get("monate", 0), "art": "schon", "abo": abo["id"]}
    jetzt = _it_jetzt_stripe(abo)
    plan = _abo.kuendigung_planen(abo, jetzt)
    if plan["zum_periodenende"]:
        c, neu = _it_s("POST", "subscriptions/" + abo["id"], {"cancel_at_period_end": "true", "metadata[kuendigung]": quelle})
    else:
        c, neu = _it_s("POST", "subscriptions/" + abo["id"], {"cancel_at": str(plan["ende"]), "proration_behavior": "none",
                                                               "metadata[kuendigung]": quelle})
    if c != 200:
        raise RuntimeError("stripe")
    uid = uid or (abo.get("metadata") or {}).get("app_user_id") or _konto.uid_zu_stripe_kunde(abo.get("customer"))
    if plan["erstattung_cent"]:
        _abo.erstattung_vormerken(abo["id"], uid, plan["erstattung_cent"], plan["monate"], plan["ende"])
    if uid:
        _it_stripe_abgleich(uid, abo.get("customer"))
    return dict(plan, abo=abo["id"])


def _it_kuendigungsmail(uid, email, plan):
    if not email:
        return False
    stand = _konto.status(uid) if uid else {}
    if uid:
        _vertrag.abo_mail_einmal("%s:gekuendigt:%s" % (uid, stand.get("premiumBis")))   # Webhook schickt dann keine zweite Mail
    zeilen = ["Hallo,", "wir haben deine Kündigung für InvestTimer Premium erhalten.",
              "Dein Abo endet am %s. Bis dahin kannst du Premium weiter nutzen; danach wird nichts mehr abgebucht." % _abo.datum_de(plan["ende"])]
    if plan.get("art") == "test":
        zeilen.append("Du hast in der kostenlosen Testphase gekündigt. Es entstehen keine Kosten.")
    if plan.get("erstattung_cent"):
        zeilen.append("Für %d volle Monate nach dem Vertragsende erstatten wir dir %s auf dein Zahlungsmittel, spätestens 14 Tage nach dem %s." % (
            plan["monate"], _abo.euro(plan["erstattung_cent"]), _abo.datum_de(plan["ende"])))
    return _vertrag.senden(_it_resend(), email, "Kündigungsbestätigung: InvestTimer Premium", "\n\n".join(zeilen) + _vertrag.FUSS)


@app.post("/v1/investtimer/abo/kuendigen")
async def it_abo_kuendigen(request: Request):
    return await _it_thread(_it_abo_kuendigen_sync, request, await _it_json(request))


def _it_abo_kuendigen_sync(request, _body):
    """Kuendigen im Konto (angemeldet). Ohne Anmeldung: /vertrag/kuendigen (gleiche Regeln)."""
    uid, fehler = _it_nutzer_oder_fehler(request)
    if fehler:
        return fehler
    abo = _it_laufendes_abo((_konto.roh(uid) or {}).get("stripe_kunde"))
    if not abo:
        return _JSONResp({"error": "kein_web_abo"}, status_code=404)
    try:
        plan = _it_abo_kuendigen(abo, uid, quelle="konto")
    except Exception:
        return _it_aus()
    _it_kuendigungsmail(uid, _it_email(request), plan)
    return {"ok": True, "ende": plan["ende"], "endeText": _abo.datum_de(plan["ende"]), "erstattungCent": plan["erstattung_cent"],
            "monate": plan["monate"], "konto": _konto.status(uid)}


# --- Widerruf (E-02: volle Erstattung, sofortiges Ende, binnen 14 Tagen ab Vertragsschluss) -------------------

def _it_widerruf_ausfuehren(email):
    """Laufende Web-Abos zur E-Mail innerhalb der Widerrufsfrist sofort beenden und alle Zahlungen voll erstatten."""
    s = _it_stripe()
    if not s:
        return {"manuell": True}
    erg = {"abos": 0, "erstattet_cent": 0, "ausserhalb_frist": 0}
    for abo in _vertrag.stripe_abos(s, email):
        jetzt = _it_jetzt_stripe(abo)
        if jetzt - int(abo.get("created") or 0) > 14 * 86400 + 86399:
            erg["ausserhalb_frist"] += 1
            continue
        c, rechnungen = _it_s("GET", "invoices", {"subscription": abo["id"], "status": "paid", "limit": 20})
        for r in (rechnungen.get("data") or []) if c == 200 else []:
            if r.get("amount_paid") and r.get("payment_intent"):
                c2, rf = _it_s("POST", "refunds", {"payment_intent": r["payment_intent"], "metadata[grund]": "widerruf"}, schluessel="widerruf-" + r["id"])
                if c2 == 200:
                    erg["erstattet_cent"] += rf.get("amount", 0)
        _it_s("DELETE", "subscriptions/" + abo["id"], {"prorate": "false"})
        erg["abos"] += 1
        uid = (abo.get("metadata") or {}).get("app_user_id") or _konto.uid_zu_stripe_kunde(abo.get("customer"))
        if uid:
            with _konto.verbinden() as db:
                _konto._speichern(db, uid, {"status": "erstattet", "verlaengerung": 0, "premium_bis": _konto.jetzt_ms()}, _konto.jetzt_ms())
    return erg


# --- Erstattung nach Vertragsende (Block D) ------------------------------------------

def _it_erstattung_ausfuehren(e):
    c, rechnungen = _it_s("GET", "invoices", {"subscription": e["abo"], "status": "paid", "limit": 5})
    bezahlt = [r for r in (rechnungen.get("data") or []) if r.get("amount_paid") and r.get("payment_intent")] if c == 200 else []
    if not bezahlt:
        print("[investtimer] erstattung: keine bezahlte Rechnung", flush=True)
        return False
    r = max(bezahlt, key=lambda x: x.get("created") or 0)
    betrag = min(e["betrag_cent"], r["amount_paid"])
    c, rf = _it_s("POST", "refunds", {"payment_intent": r["payment_intent"], "amount": str(betrag), "metadata[grund]": "kuendigung_anteilig",
                                      "metadata[monate]": str(e["monate"])}, schluessel="erstattung-" + e["abo"])
    if c != 200:
        return False
    _abo.erstattung_erledigt(e["abo"], rf["id"])
    print(f"[investtimer] erstattung {betrag} Cent", flush=True)
    return True


# --- Mails zu Zahlungen (Webhook) ----------------------------------------------------

def _it_zahlungsmail(uid, rechnung, fehlgeschlagen=False):
    if not uid or not _vertrag.abo_mail_einmal("%s:%s:%s" % (uid, "ausfall" if fehlgeschlagen else "zahlung", rechnung.get("id"))):
        return False
    email = rechnung.get("customer_email") or _it_email_von_uid(uid)
    if not email:
        return False
    basis = (_it_stripe() or {}).get("basis", "https://investtimer.net")
    if fehlgeschlagen:
        text = ("Hallo,\n\ndie Abbuchung über %s für InvestTimer Premium hat nicht geklappt. Bitte prüfe dein Zahlungsmittel unter "
                "„Mein Konto“ (%s/#konto). Wir versuchen es in den nächsten Tagen erneut; bleibt die Zahlung aus, endet Premium.") % (
                    _abo.euro(rechnung.get("amount_due") or 0), basis)
        return _vertrag.senden(_it_resend(), email, "Zahlung fehlgeschlagen: InvestTimer Premium", text + _vertrag.FUSS)
    linie = ((rechnung.get("lines") or {}).get("data") or [{}])[0]
    bis = (linie.get("period") or {}).get("end")
    text = "Hallo,\n\nwir haben %s für InvestTimer Premium abgebucht%s. Den Beleg findest du unter „Mein Konto“." % (
        _abo.euro(rechnung.get("amount_paid") or 0), (" (Zeitraum bis %s)" % _abo.datum_de(bis)) if bis else "")
    return _vertrag.senden(_it_resend(), email, "Zahlung erhalten: InvestTimer Premium", text + _vertrag.FUSS, kopie=False)


def _it_webhook_zusatz(typ, o, uid):
    """Vom Stripe-Webhook nach dem Abgleich aufgerufen: Zahlungsmails, Erstattung bei Vertragsende."""
    if typ == "invoice.paid" and (o.get("amount_paid") or 0) > 0:
        _it_zahlungsmail(uid, o)
    elif typ == "invoice.payment_failed":
        _it_zahlungsmail(uid, o, fehlgeschlagen=True)
    elif typ == "customer.subscription.deleted":
        e = _abo.erstattung_offen(o.get("id"))
        if e and not e.get("erledigt"):
            _it_erstattung_ausfuehren(e)


# --- Testwerkzeuge (nur IT_TESTUMGEBUNG=1, ueber Stripe Test Clocks) ----------------------

def _it_uhr_vorspulen(uhr, ziel):
    """Test Clock bis 'ziel' (Unix-Sekunden) vorspulen, in Schritten von hoechstens 55 Tagen (Stripe-Grenze: 2 Abrechnungsintervalle)."""
    c, d = _it_s("GET", "test_helpers/test_clocks/" + uhr)
    if c != 200:
        return False
    jetzt = int(d["frozen_time"])
    while jetzt < ziel:
        schritt = min(ziel, jetzt + 55 * 86400)
        c, d = _it_s("POST", "test_helpers/test_clocks/%s/advance" % uhr, {"frozen_time": str(schritt)})
        if c != 200:
            return False
        for _ in range(120):
            time.sleep(1)
            c, d = _it_s("GET", "test_helpers/test_clocks/" + uhr)
            if c == 200 and d.get("status") == "ready":
                break
        else:
            return False
        jetzt = schritt
    return True


def _it_testkonto_alarme(uid, email):
    """Befund 04.12.2026: Fertige Testkonten ohne Abo (frei) bekommen beim Zuruecksetzen genau die Alarme aus tools/testkonten.json
    (dieselbe Quelle wie Testanleitung und tools/testkonten.py). Andere Konten: Alarme bleiben. Rueckgabe: Anzahl oder None."""
    import investtimer_alarme as _al
    try:
        with open(os.environ.get("IT_TESTKONTEN", "/var/www/investtimer-test/tools/testkonten.json"), encoding="utf-8") as f:
            konten = json.load(f)["konten"]
    except (OSError, ValueError, KeyError):
        return None
    k = next((v for v in konten.values() if v.get("email", "").lower() == (email or "").lower() and not v.get("abo")), None)
    if not k:
        return None
    for a in _al.liste(uid)["alarme"]:
        _al.loeschen(uid, a["id"])
    for a in k.get("alarme", []):
        kanal = a.get("kanal", "push")
        _al.neu(uid, a["richtung"], a["schwelle"], kanal, email if kanal != "push" else None)
    return len(k.get("alarme", []))


@app.post("/v1/investtimer/test/werkzeug")
async def it_test_werkzeug(request: Request):
    return await _it_thread(_it_test_werkzeug_sync, request, await _it_json(request))


def _it_test_werkzeug_sync(request, _body):
    if not _it_testumgebung():
        return _JSONResp({"error": "nicht gefunden"}, status_code=404)
    uid, fehler = _it_nutzer_oder_fehler(request)
    if fehler:
        return fehler
    aktion = str(_body.get("aktion") or "")
    kunde_id = (_konto.roh(uid) or {}).get("stripe_kunde")
    c, kunde = _it_s("GET", "customers/" + kunde_id, {"expand[]": "test_clock"}) if kunde_id else (404, {})
    uhr = (kunde.get("test_clock") or {}).get("id") if c == 200 else None
    abo = _it_laufendes_abo(kunde_id)
    email = _it_email(request)
    meldung = ""
    if aktion == "zuruecksetzen":
        fps = []
        if kunde_id and c == 200:
            c2, pms = _it_s("GET", "payment_methods", {"customer": kunde_id, "type": "card", "limit": 20})
            fps = [(p.get("card") or {}).get("fingerprint") for p in (pms.get("data") or [])] if c2 == 200 else []
            c3, alle = _it_s("GET", "subscriptions", {"customer": kunde_id, "status": "all", "limit": 20})
            for a in (alle.get("data") or []) if c3 == 200 else []:
                if a.get("status") not in ("canceled", "incomplete_expired"):
                    _it_s("DELETE", "subscriptions/" + a["id"])
            _it_s("DELETE", "customers/" + kunde_id)
            if uhr:
                _it_s("DELETE", "test_helpers/test_clocks/" + uhr)
        for fp in fps:
            _abo.test_vergessen(fingerprint=fp)
        _abo.test_vergessen(email=email)
        with _abo.verbinden() as db:
            for tab in ("berechtigung", "partner_kunde", "bestellung", "erstattung"):
                db.execute("DELETE FROM %s WHERE uid=?" % tab, (uid,))
        with _vertrag._db() as db:
            db.execute("DELETE FROM abo_mail WHERE schluessel LIKE ?", (uid + ":%",))
        alarme_neu = _it_testkonto_alarme(uid, email)
        return {"ok": True, "meldung": "Testkonto zurückgesetzt: kein Abo, Testphase wieder frei." + (" Alarme wie in der Testanleitung: %d." % alarme_neu if alarme_neu is not None else ""),
                "konto": _konto.status(uid)}
    if not uhr or not abo:
        return _JSONResp({"error": "kein_testabo"}, status_code=404)
    jetzt = _it_jetzt_stripe(kunde)
    if aktion == "testphase_beenden":
        if abo.get("status") != "trialing":
            return _JSONResp({"error": "keine_testphase"}, status_code=409)
        ok = _it_uhr_vorspulen(uhr, int(abo["trial_end"]) + 7200)
        meldung = "Testphase beendet, erste Abbuchung ausgelöst."
    elif aktion == "erinnerung":
        stand = _konto.status(uid)
        ok = _it_erinnerung_senden(uid, stand, sofort=True)
        meldung = "Erinnerungsmail gesendet." if ok else "Erinnerung nicht gesendet (nur in der Testphase)."
    elif aktion in ("monat", "jahr"):
        ok = _it_uhr_vorspulen(uhr, _abo.monate_dazu(jetzt, 1 if aktion == "monat" else 12) + 7200)
        meldung = "Einen Monat vorgespult." if aktion == "monat" else "Ein Jahr vorgespult."
    elif aktion == "zahlungsausfall":
        c, pm = _it_s("POST", "payment_methods/pm_card_chargeCustomerFail/attach", {"customer": kunde_id})
        ok = c == 200
        if ok:
            _it_s("POST", "customers/" + kunde_id, {"invoice_settings[default_payment_method]": pm["id"]})
            _it_s("POST", "subscriptions/" + abo["id"], {"default_payment_method": pm["id"]})
            pos = ((abo.get("items") or {}).get("data") or [{}])[0]
            ziel = int(abo["trial_end"]) if abo.get("status") == "trialing" else int(abo.get("current_period_end") or pos.get("current_period_end"))
            ok = _it_uhr_vorspulen(uhr, ziel + 7200)
        meldung = "Zahlungsausfall bei der nächsten Abbuchung simuliert."
    else:
        return _JSONResp({"error": "aktion"}, status_code=400)
    if not ok:
        return _it_aus()
    time.sleep(2)
    _it_stripe_abgleich(uid, kunde_id)
    return {"ok": True, "meldung": meldung, "konto": _konto.status(uid)}


def _it_erinnerung_senden(uid, stand, sofort=False):
    """Erinnerung 7 Tage vor Ende der Testphase: Datum, Betrag, Kuendigungslink."""
    if stand.get("status") != "test" or not stand.get("premiumBis"):
        return False
    schluessel = "%s:erinnerung:%s%s" % (uid, stand["premiumBis"], (":" + str(int(time.time()))) if sofort else "")
    if not _vertrag.abo_mail_einmal(schluessel):
        return False
    email = _it_email_von_uid(uid)
    if not email:
        return False
    basis = (_it_stripe() or {}).get("basis", "https://investtimer.net")
    t = _konto.TARIFE.get(stand.get("tarif") or "", {})
    text = ("Hallo,\n\ndeine kostenlose Testphase von InvestTimer Premium endet am %s. Am %s buchen wir %s ab (%s).\n\n"
            "Möchtest du nicht weitermachen, kündige vorher – dann entstehen keine Kosten:\n%s/vertrag-kuendigen.html\n\n"
            "Oder in deinem Konto: %s/#konto") % (
                _abo.datum_de(stand["premiumBis"] / 1000), _abo.datum_de(stand["premiumBis"] / 1000), t.get("preis", ""),
                "Monatsabo" if stand.get("tarif") == "monatlich" else "Jahresabo, erstes Jahr", basis, basis)
    return _vertrag.senden(_it_resend(), email, "Deine Testphase endet in 7 Tagen", text + _vertrag.FUSS, kopie=False)
