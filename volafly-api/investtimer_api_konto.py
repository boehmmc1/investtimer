# --- InvestTimer: Konto, Premium, Abo (Stripe/RevenueCat), KI-Kontingent ------
# Wird in volafly_chat.py vor /health eingefuegt (siehe deploy/api_einbauen.py).
# Schalter in /root/volafly-chat/.env:
#   IT_PREMIUM_PFLICHT=1  aktueller Wert, KI und Alarme nur mit Premium (Standard: aus)
#   IT_PAYWALL=1          Tarifauswahl und Checkout anbieten (Standard: aus)
#   IT_ZAHLUNG_LIVE=1     Stripe-Live-Schluessel zulassen (Standard: nur sk_test_)
#   IT_KI_TAG / IT_KI_MONAT  KI-Fragen je Konto (Standard 10 / 200)
#   IT_STRIPE_DATEI      Name der Stripe-Datei unter IT_GEHEIM_DIR ohne .json (Standard stripe; Testumgebung: stripe-test)
#   IT_STRIPE_WEBHOOK    Signing-Secret des Stripe-Webhooks (geht vor "webhook" aus der Stripe-Datei)
# Geheimnisse (0600): /root/.investtimer/stripe.json, /root/.investtimer/revenuecat.json
# Abo-Stand: ohne RevenueCat (Standard, Block C) direkt aus Stripe (Webhook + Abgleich), sonst ueber RevenueCat.
import hmac as _hmac
import investtimer_konto as _konto

_it_geheim_cache = {}
_it_sr_cache = {"t": 0.0, "key": None}


def _it_geheim(name):
    pfad = os.path.join(os.environ.get("IT_GEHEIM_DIR", "/root/.investtimer"), name + ".json")
    try:
        st = os.stat(pfad)
        c = _it_geheim_cache.get(name)
        if c and c[0] == st.st_mtime:
            return c[1]
        with open(pfad) as f:
            werte = json.load(f)
        _it_geheim_cache[name] = (st.st_mtime, werte)
        return werte
    except (OSError, ValueError):
        return {}


def _it_schalter(name):
    return _it_env(name).strip() == "1"


def _it_zahl(name, standard):
    try:
        return int(_it_env(name).strip())
    except ValueError:
        return standard


def _it_stripe():
    s = _it_geheim(_it_env("IT_STRIPE_DATEI").strip() or "stripe")
    key = s.get("secret", "")
    if not key or not (key.startswith("sk_test_") or key.startswith("rk_test_") or _it_schalter("IT_ZAHLUNG_LIVE")):
        return None
    return s


def _it_premium_noetig(uid, kostenlos=False):
    """None = erlaubt, sonst Fehlerantwort. Ohne Pflicht-Schalter gilt der bisherige Zugang (Anmeldung reicht).
    kostenlos=True: Funktion gehoert (begrenzt) zum kostenlosen Konto (Block H, Schalter IT_KOSTENLOS): 1 Alarm, Beispielfragen der KI."""
    if not _it_schalter("IT_PREMIUM_PFLICHT") or _konto.ist_premium(uid):
        return None
    if kostenlos and _it_schalter("IT_KOSTENLOS"):
        return None
    return _JSONResp({"error": "premium"}, status_code=403)


IT_KOSTENLOS_ALARME = 1


def _it_kostenlos_grenze(uid):
    """Kostenloses Konto: hoechstens IT_KOSTENLOS_ALARME Alarme. None = ok, sonst 403 kostenlos_grenze."""
    if not _it_schalter("IT_PREMIUM_PFLICHT") or _konto.ist_premium(uid) or not _it_schalter("IT_KOSTENLOS"):
        return None
    if len(_alarme.liste(uid).get("alarme") or []) >= IT_KOSTENLOS_ALARME:
        return _JSONResp({"error": "kostenlos_grenze"}, status_code=403)
    return None


def _it_rc_api():
    return _it_geheim("revenuecat").get("api", "https://api.revenuecat.com")


def _it_rc_abgleich(uid):
    """Abonnenten bei RevenueCat abrufen und speichern. Bei Ausfall bleibt der letzte Stand."""
    rc = _it_geheim("revenuecat")
    if not rc.get("secret"):
        return None
    try:
        r = _rq.get(_it_rc_api() + "/v1/subscribers/" + _rq.utils.quote(uid, safe=""),
                    headers={"Authorization": "Bearer " + rc["secret"]}, timeout=8)
        if r.status_code != 200:
            print(f"[investtimer] revenuecat: HTTP {r.status_code}", flush=True)
            return None
        return _konto.aus_subscriber(uid, r.json())
    except Exception as e:
        print(f"[investtimer] revenuecat: {type(e).__name__}", flush=True)
        return None


def _it_konto_antwort(uid):
    s = _konto.status(uid)
    pflicht = _it_schalter("IT_PREMIUM_PFLICHT")
    s.update(pflicht=pflicht, paywall=_it_schalter("IT_PAYWALL") and _it_stripe() is not None,
             appKauf=bool(_it_geheim("revenuecat").get("apple_public")),
             ki=_it_ki_stand(uid), teilenAktuell=_it_env("IT_TEILEN_AKTUELL") == "1",
             tarife=_konto.TARIFE, kostenlos=_it_schalter("IT_KOSTENLOS"), kleinunternehmer=_it_schalter("IT_KLEINUNTERNEHMER"),
             testwerkzeuge=os.environ.get("IT_TESTUMGEBUNG") == "1")
    try:
        import investtimer_abo as _abo_k
        s["partnerCode"] = _abo_k.partner_kunde_code(uid)
        e = [x for x in _abo_k.erstattungen_faellig(10 ** 15) if x.get("uid") == uid]
        s["erstattungCent"] = e[0]["betrag_cent"] if e else None
    except Exception:
        pass
    return _JSONResp(s, headers={"Cache-Control": "no-store"})


def _it_ki_stand(uid):
    """Freie KI-Frage heute (ohne Zahlen in der Oberflaeche): verbraucht bzw. KI fuer heute ausgelastet."""
    return _kilim.stand(uid, None, _it_ki_limits(uid)[0], _it_zahl("IT_KI_IP_TAG", 3),
                        _it_zahl("INVESTTIMER_CHAT_TAGESLIMIT", 150), _it_kosten_schwellen()[0])


def _it_ki_limits(uid):
    if _it_schalter("IT_PREMIUM_PFLICHT") and not _konto.ist_premium(uid):
        return 0, 0
    return _it_zahl("IT_KI_TAG", IT_LIMIT_NUTZER), _it_zahl("IT_KI_MONAT", 200)


def _it_stripe_get(s, pfad, params=None):
    r = _rq.get(s.get("api", "https://api.stripe.com") + "/v1/" + pfad, params=params or {}, auth=(s["secret"], ""), timeout=15)
    if r.status_code != 200:
        print(f"[investtimer] stripe GET {pfad.split('/')[0]}: HTTP {r.status_code}", flush=True)
        return None
    return r.json()


def _it_stripe_abgleich(uid, kunde=None):
    """Stripe direkt (ohne RevenueCat): alle Abos des Kunden abrufen, das massgebliche speichern."""
    s = _it_stripe()
    kunde = kunde or (_konto.roh(uid) or {}).get("stripe_kunde")
    if not s or not kunde:
        return None
    try:
        d = _it_stripe_get(s, "subscriptions", {"customer": kunde, "status": "all", "limit": 20})
        abo = _konto.stripe_massgebliches_abo((d or {}).get("data") or [], uid)
        return _konto.aus_stripe_abo(uid, abo) if abo else None
    except Exception as e:
        print(f"[investtimer] stripe abgleich: {type(e).__name__}", flush=True)
        return None


def _it_abgleich(uid):
    """Verlaesslichen Abo-Stand holen: RevenueCat, wenn eingerichtet, sonst direkt bei Stripe."""
    if _it_geheim("revenuecat").get("secret"):
        return _it_rc_abgleich(uid)
    return _it_stripe_abgleich(uid)


@app.get("/v1/investtimer/konto")
def it_konto(request: Request):
    uid, fehler = _it_nutzer_oder_fehler(request)
    return fehler or _it_konto_antwort(uid)


@app.post("/v1/investtimer/konto/abgleich")
def it_konto_abgleich(request: Request):
    """Nach Kauf, Wiederherstellung oder Rueckkehr aus dem Checkout: Stand bei RevenueCat bzw. Stripe holen."""
    uid, fehler = _it_nutzer_oder_fehler(request)
    if fehler:
        return fehler
    _it_abgleich(uid)
    return _it_konto_antwort(uid)


def _it_service_role():
    """service_role-Schluessel nur zur Laufzeit ueber die Management-API (nie gespeichert)."""
    if _it_sr_cache["key"] and time.time() - _it_sr_cache["t"] < 3600:
        return _it_sr_cache["key"]
    with open("/root/.investtimer/supabase-token") as f:
        token = f.read().strip()
    ref = _it_env("IT_SUPABASE_URL").split("//", 1)[1].split(".", 1)[0]
    r = _rq.get("https://api.supabase.com/v1/projects/%s/api-keys" % ref,
                headers={"Authorization": "Bearer " + token}, timeout=10)
    r.raise_for_status()
    key = next(k["api_key"] for k in r.json() if k.get("name") == "service_role")
    _it_sr_cache.update(t=time.time(), key=key)
    return key


@app.post("/v1/investtimer/konto/loeschen")
async def it_konto_loeschen(request: Request):
    uid, fehler = _it_nutzer_oder_fehler(request)
    if fehler:
        return fehler
    daten = await _it_json(request)
    if str(daten.get("bestaetigung", "")).strip().lower() != "löschen":
        return _JSONResp({"error": "bestaetigung"}, status_code=400)
    _it_abgleich(uid)
    try:
        _konto.loeschen_pruefen(uid)
    except _konto.Fehler as f:
        return _JSONResp({"error": f.code, "konto": _konto.status(uid)}, status_code=f.status)
    email_vorher = _it_email(request)
    try:
        key = _it_service_role()
        r = _rq.delete(_it_env("IT_SUPABASE_URL").rstrip("/") + "/auth/v1/admin/users/" + uid,
                       headers={"apikey": key, "Authorization": "Bearer " + key}, timeout=10)
        if r.status_code not in (200, 204, 404):
            print(f"[investtimer] konto loeschen: HTTP {r.status_code}", flush=True)
            return _it_aus()
    except Exception as e:
        print(f"[investtimer] konto loeschen: {type(e).__name__}", flush=True)
        return _it_aus()
    _alarme.konto_loeschen(uid)
    _konto.konto_loeschen(uid)
    _kilim.konto_loeschen(uid)
    for tok in [t for t, c in _it_auth_cache.items() if c[0] == uid]:
        del _it_auth_cache[tok]
    rc = _it_geheim("revenuecat")
    if rc.get("secret"):
        try:  # Kundendaten bei RevenueCat entfernen (Kaufbelege bleiben bei Apple/Stripe)
            _rq.delete(_it_rc_api() + "/v1/subscribers/" + _rq.utils.quote(uid, safe=""),
                       headers={"Authorization": "Bearer " + rc["secret"]}, timeout=8)
        except Exception as e:
            print(f"[investtimer] revenuecat loeschen: {type(e).__name__}", flush=True)
    print("[investtimer] Konto geloescht", flush=True)
    if email_vorher and _it_schalter("IT_ABO_MAILS"):
        try:
            _vertrag.senden(_it_resend(), email_vorher, "Dein InvestTimer-Konto ist gelöscht",
                            "Hallo,\n\nwie gewünscht haben wir dein InvestTimer-Konto gelöscht: Anmeldung, Alarme, Abo-Stand und KI-Verlauf. "
                            "Gesetzlich aufzubewahrende Belege (z. B. Rechnungen bei Stripe) bleiben bis zum Ende der Aufbewahrungsfrist erhalten.\n\n"
                            "Den zeitversetzten Marktstress kannst du weiter ohne Konto ansehen." + _vertrag.FUSS, kopie=False)
        except Exception as ex:
            print(f"[investtimer] loeschmail: {type(ex).__name__}", flush=True)
    return {"ok": True}


def _it_stripe_post(s, pfad, felder):
    r = _rq.post(s.get("api", "https://api.stripe.com") + "/v1/" + pfad, data=felder, auth=(s["secret"], ""), timeout=15)
    if r.status_code >= 300:
        print(f"[investtimer] stripe {pfad}: HTTP {r.status_code} {r.json().get('error', {}).get('code')}", flush=True)
        return None
    return r.json()


def _it_email(request):
    tok = (request.headers.get("authorization") or "")[7:].strip()
    try:
        r = _rq.get(_it_env("IT_SUPABASE_URL").rstrip("/") + "/auth/v1/user",
                    headers={"apikey": _it_env("IT_SUPABASE_ANON_KEY"), "Authorization": "Bearer " + tok}, timeout=6)
        return r.json().get("email") if r.status_code == 200 else None
    except Exception:
        return None


@app.post("/v1/investtimer/abo/checkout")
async def it_abo_checkout(request: Request):
    uid, fehler = _it_nutzer_oder_fehler(request)
    if fehler:
        return fehler
    s = _it_stripe()
    if not _it_schalter("IT_PAYWALL") or not s:
        return _JSONResp({"error": "zahlung_inaktiv"}, status_code=503)
    tarif = (await _it_json(request)).get("tarif")
    preis = (s.get("preise") or {}).get(tarif)
    if not preis:
        return _JSONResp({"error": "tarif"}, status_code=400)
    _it_abgleich(uid)
    try:
        test = _konto.kaufen_erlaubt(uid)["testErlaubt"]
    except _konto.Fehler as f:
        return _JSONResp({"error": f.code}, status_code=f.status)
    email = _it_email(request)
    if test and email and _konto.test_schon_genutzt(uid, email):
        test = False
    basis = s.get("basis", "https://investtimer.net")
    felder = {"mode": "subscription", "line_items[0][price]": preis, "line_items[0][quantity]": "1",
              "client_reference_id": uid, "locale": "de",
              "subscription_data[metadata][app_user_id]": uid, "metadata[app_user_id]": uid,
              "payment_method_collection": "always",
              "success_url": basis + "/?abo=ok", "cancel_url": basis + "/?abo=abbruch"}
    kunde = (_konto.roh(uid) or {}).get("stripe_kunde")
    if kunde:
        felder["customer"] = kunde
    elif email:
        felder["customer_email"] = email
    if test:
        felder["subscription_data[trial_period_days]"] = "30"
        felder["subscription_data[trial_settings][end_behavior][missing_payment_method]"] = "cancel"
    if s.get("steuer_automatisch"):
        felder["automatic_tax[enabled]"] = "true"
    if s.get("agb_zustimmung"):
        felder["consent_collection[terms_of_service]"] = "required"
    sitzung = _it_stripe_post(s, "checkout/sessions", felder)
    if not sitzung:
        return _it_aus()
    if test and email:
        _konto.test_merken(email)
    return {"url": sitzung["url"], "test": test}


@app.post("/v1/investtimer/abo/verwalten")
def it_abo_verwalten(request: Request):
    """Stripe-Kundenportal (Kuendigen, Zahlungsmethode, Rechnungen, Tarifwechsel)."""
    uid, fehler = _it_nutzer_oder_fehler(request)
    if fehler:
        return fehler
    s, kunde = _it_stripe(), (_konto.roh(uid) or {}).get("stripe_kunde")
    if not s or not kunde:
        return _JSONResp({"error": "kein_web_abo"}, status_code=404)
    sitzung = _it_stripe_post(s, "billing_portal/sessions",
                              {"customer": kunde, "return_url": s.get("basis", "https://investtimer.net") + "/?konto=1",
                               "locale": "de"})
    return {"url": sitzung["url"]} if sitzung else _it_aus()


def _it_stripe_signatur_ok(roh, kopf, geheim, toleranz=300):
    try:
        teile = dict(p.split("=", 1) for p in kopf.split(",") if "=" in p)
        ts = int(teile["t"])
    except Exception:
        return False
    if abs(time.time() - ts) > toleranz:
        return False
    soll = _hmac.new(geheim.encode(), str(ts).encode() + b"." + roh, "sha256").hexdigest()
    return any(_hmac.compare_digest(soll, v) for p, v in
               (x.split("=", 1) for x in kopf.split(",") if "=" in x) if p == "v1")


@app.post("/v1/investtimer/abo/stripe-webhook")
async def it_stripe_webhook(request: Request):
    """Stripe meldet Kauf, Aenderung, Kuendigung, Ende oder Zahlungsproblem. Ohne RevenueCat (Standard) wird der Stand
    direkt bei Stripe abgeglichen; mit RevenueCat geht der Kauf dorthin (bisheriger Weg)."""
    s = _it_stripe()
    geheim = _it_env("IT_STRIPE_WEBHOOK").strip() or (s or {}).get("webhook")
    if not s or not geheim:
        return _it_aus()
    roh = await request.body()
    if not _it_stripe_signatur_ok(roh, request.headers.get("stripe-signature", ""), geheim):
        return _JSONResp({"error": "signatur"}, status_code=400)
    # Verarbeitung (Stripe-Abgleich, Mails) im Threadpool: blockiert sonst die Ereignisschleife (Gesamtauftrag 02.12.2026)
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(_it_stripe_webhook_sync, roh)


def _it_stripe_webhook_sync(roh):
    try:
        e = json.loads(roh)
        typ, o = str(e.get("type") or ""), (e.get("data") or {}).get("object") or {}
    except Exception:
        return _JSONResp({"error": "ereignis"}, status_code=400)
    kunde = o.get("customer") if isinstance(o.get("customer"), str) else None
    if typ == "checkout.session.completed":
        uid = o.get("client_reference_id") or (o.get("metadata") or {}).get("app_user_id")
    elif typ.startswith("customer.subscription."):
        uid = (o.get("metadata") or {}).get("app_user_id") or _konto.uid_zu_stripe_kunde(kunde)
    elif typ.startswith("invoice."):
        uid = _konto.uid_zu_stripe_kunde(kunde)
    else:
        return {"ok": True}
    if not uid:
        return {"ok": True}
    # Befund 04.12.2026: verspaetete Ereignisse eines geloeschten oder ersetzten Stripe-Kunden (z. B. nach "Testkonto zuruecksetzen")
    # duerfen den Stand nicht ueberschreiben: anderer Kunde als gespeichert -> ignorieren; ohne Eintrag ein beendetes Abo -> nichts zu tun.
    if typ != "checkout.session.completed" and kunde:
        gespeichert = (_konto.roh(uid) or {})
        if gespeichert.get("stripe_kunde") and gespeichert["stripe_kunde"] != kunde:
            return {"ok": True, "ignoriert": "anderer_kunde"}
        if not gespeichert and (typ == "customer.subscription.deleted" or o.get("status") in ("canceled", "incomplete_expired")):
            return {"ok": True, "ignoriert": "kein_konto"}
    # Mehrfachzustellung/Reihenfolge unkritisch: es gilt immer der frisch abgerufene Stand bei Stripe; Mails sind einmalig je Anlass
    if kunde:
        _konto.stripe_kunde_setzen(uid, kunde)
    rc = _it_geheim("revenuecat")
    if rc.get("secret"):
        if typ == "checkout.session.completed" and o.get("subscription") and rc.get("stripe_public"):
            try:
                _rq.post(_it_rc_api() + "/v1/receipts", timeout=10,
                         headers={"Authorization": "Bearer " + rc["stripe_public"], "X-Platform": "stripe"},
                         json={"app_user_id": uid, "fetch_token": o["subscription"]})
            except Exception as ex:
                print(f"[investtimer] revenuecat receipts: {type(ex).__name__}", flush=True)
            _it_rc_abgleich(uid)
        return {"ok": True}
    vorher = (_konto.roh(uid) or {}).get("status")
    stand = _it_stripe_abgleich(uid, kunde)
    if stand:
        nachher = stand.get("status")
        if vorher != nachher:
            print(f"[investtimer] stripe {typ}: {vorher} -> {nachher}", flush=True)
        # Bestellbestaetigung und Zahlungsmails kommen aus der Bestellseite bzw. _it_webhook_zusatz; hier nur Kuendigung und Ende
        anlass_typ = ("CANCELLATION" if nachher == "gekuendigt" and vorher != "gekuendigt"
                      else "EXPIRATION" if nachher == "abgelaufen" and vorher not in ("abgelaufen", "erstattet") else None)
        try:
            _it_abo_mail(uid, _vertrag.abo_anlass(anlass_typ, "NORMAL", vorher, "stripe"), stand)
        except Exception as ex:
            print(f"[investtimer] abo-mail: {type(ex).__name__}", flush=True)
    try:
        _it_webhook_zusatz(typ, o, uid)
    except Exception as ex:
        print(f"[investtimer] webhook zusatz: {type(ex).__name__}", flush=True)
    return {"ok": True}


@app.post("/v1/investtimer/abo/revenuecat-webhook")
async def it_rc_webhook(request: Request):
    rc = _it_geheim("revenuecat")
    erwartet = rc.get("webhook", "")
    if not erwartet or not _hmac.compare_digest(request.headers.get("authorization", ""), "Bearer " + erwartet):
        return _JSONResp({"error": "auth"}, status_code=401)
    try:
        roh = json.loads(await request.body())
        e = roh.get("event") or roh
        vorher = (_konto.roh(e.get("app_user_id") or "") or {}).get("status")
        uid = _konto.rc_ereignis(roh)
    except Exception as e:
        print(f"[investtimer] revenuecat webhook: {type(e).__name__}", flush=True)
        return _JSONResp({"error": "ereignis"}, status_code=400)
    if uid:
        _it_rc_abgleich(uid)  # verlaesslicher Stand; scheitert er, gilt das Ereignis
        try:
            stand = _konto.status(uid)
            _it_abo_mail(uid, _vertrag.abo_anlass(e.get("type"), e.get("period_type"), vorher, stand.get("kanal")), stand)
        except Exception as ex:
            print(f"[investtimer] abo-mail: {type(ex).__name__}", flush=True)
    return {"ok": True}


_it_hist_cache = {"key": None, "daten": None, "json": {}}
# Belastbarkeit (20.11.2026): Rueckrechnung (11 MB) nur bei Aenderung lesen; eine Sperre, damit bei abgelaufenem Cache nur ein
# Thread neu rechnet (vorher parsten alle gleichzeitigen Anfragen parallel -> 2,3 GB Speicher im Lasttest); fertige JSON-Antworten je Stand.
_it_rueck_cache = {"mtime": None, "tage": {}, "bl": {}}
_it_hist_sperre = __import__("threading").Lock()
IT_HIST_PFADE = ("/var/lib/investtimer/data/history.json", "/var/lib/investtimer/historie/rueckrechnung.json",
                 "/var/www/investtimer/historie/ereignisse.json")


def _it_historie_daten():
    """Verlauf: rueckgerechnet (ab 8 Bestandteilen) + aufgezeichnet (gewinnt immer) + Ereignismarken, verdichtet:
    taeglich fuer das letzte gute Jahr, woechentlich und monatlich (letzter Handelstag je Periode plus Tief/Hoch) fuer alles."""
    from datetime import date as _date, timedelta as _td
    key = tuple(os.path.getmtime(p) if os.path.exists(p) else 0 for p in IT_HIST_PFADE) + (_date.today().isoformat(),)
    if _it_hist_cache["key"] == key:
        return _it_hist_cache["daten"]
    with _it_hist_sperre:
        if _it_hist_cache["key"] == key:
            return _it_hist_cache["daten"]
        return _it_historie_rechnen(key)


_IT_RUECK_KIND = r"""
import json, sys
rt, rb = {}, {}
try:
    with open(sys.argv[1]) as f:
        for d, t in json.load(f).get("tage", {}).items():
            if t.get("count", 0) >= 8:
                rt[d] = [t["rounded"], t["count"]]
                if t.get("bloecke"):
                    rb[d] = t["bloecke"]
except (OSError, ValueError):
    pass
json.dump({"rt": rt, "rb": rb}, sys.stdout, separators=(",", ":"))
"""


def _it_rueck_lesen(pfad):
    """Rueckrechnung (11 MB JSON) in einem kurzlebigen Kindprozess verdichten (Speicher 25.11.2026): die Parse-Spitze (~90 MB)
    entsteht nur dort; der Dienst bekommt nur die kompakten Tageswerte (~1 MB) und waechst nicht mehr stufenweise."""
    import subprocess, sys
    try:
        r = subprocess.run([sys.executable, "-c", _IT_RUECK_KIND, pfad], capture_output=True, text=True, timeout=60)
        d = json.loads(r.stdout or "{}")
    except (OSError, ValueError, subprocess.SubprocessError):
        d = {}
    return {k: (v[0], v[1], "r") for k, v in d.get("rt", {}).items()}, d.get("rb", {})


def _it_historie_rechnen(key):
    from datetime import date as _date, timedelta as _td
    m = os.path.getmtime(IT_HIST_PFADE[1]) if os.path.exists(IT_HIST_PFADE[1]) else 0
    if _it_rueck_cache["mtime"] != m:
        rt, rb = _it_rueck_lesen(IT_HIST_PFADE[1])
        _it_rueck_cache.update(mtime=m, tage=rt, bl=rb)
    tage, bl = dict(_it_rueck_cache["tage"]), _it_rueck_cache["bl"]
    try:
        with open(IT_HIST_PFADE[0]) as f:
            auf = json.load(f)
    except (OSError, ValueError):
        auf = {}
    for d, t in auf.items():
        # Nur Handelstage: an Wochenenden aufgezeichnete Werte wiederholen den Freitag
        if isinstance(t, dict) and isinstance(t.get("rounded"), int) and _date.fromisoformat(d).weekday() < 5:
            tage[d] = (t["rounded"], t.get("count"), "a")
    reihe = sorted(tage.items())
    grenze = (_date.today() - _td(days=400)).isoformat()

    def verdichten(punkte, schluessel):
        """Je Periode: letzter Handelstag [Datum, Wert, Bestandteile, Herkunft] plus Tief und Hoch der Periode."""
        w = {}
        for p in punkte:
            k = schluessel(p[0])
            if k in w:
                a = w[k]
                w[k] = p[:4] + [min(a[4], p[1]), max(a[5], p[1])]
            else:
                w[k] = p[:4] + [p[1], p[1]]
        return [w[x] for x in sorted(w)]

    def woechentlich(punkte):
        return verdichten(punkte, lambda d: _date.fromisoformat(d).isocalendar()[:2])

    def monatlich(punkte):
        return verdichten(punkte, lambda d: d[:7])

    punkte = [[d, w, n, h] for d, (w, n, h) in reihe]
    # Ereignisse (Stressphasen): Zeitraum aus der Datei, Kennzahlen aus den Daten
    ereignisse = []
    try:
        with open(IT_HIST_PFADE[2]) as f:
            liste = json.load(f).get("ereignisse", [])
    except (OSError, ValueError):
        liste = []
    for e in liste:
        if e.get("aus") or not e.get("start") or not e.get("ende"):
            continue
        phase = [(d, w) for d, (w, n, h) in reihe if e["start"] <= d < e["ende"]]
        if not phase:
            continue
        spitze = max(phase, key=lambda x: x[1])
        danach = next((d for d, (w, n, h) in reihe if d > spitze[0] and w < 40), None)
        ereignisse.append({"id": e.get("id"), "start": e["start"], "ende": e["ende"],
                           "name": e.get("name", ""), "name_en": e.get("name_en", e.get("name", "")),
                           "kurz": e.get("kurz", e.get("name", "")), "kurz_en": e.get("kurz_en", e.get("kurz", "")),
                           "spitze": {"d": spitze[0], "w": spitze[1]},
                           "unter40": {"d": danach, "tage": (_date.fromisoformat(danach) - _date.fromisoformat(spitze[0])).days} if danach else None,
                           "bloecke": bl.get(spitze[0])})
    daten = {"taeglich": [p for p in punkte if p[0] >= grenze], "woechentlich": woechentlich(punkte), "monatlich": monatlich(punkte),
             "ersterAufgezeichnet": min(auf) if auf else None, "ereignisse": sorted(ereignisse, key=lambda x: x["start"])}
    _it_hist_cache.update(key=key, daten=daten, json={})
    return daten


def _it_json_antwort(name, builder, headers):
    """Fertige JSON-Antwort je Stand des Verlaufs zwischenspeichern (spart das Serialisieren bei jeder Anfrage)."""
    from fastapi.responses import Response as _R
    roh = _it_hist_cache["json"].get(name)
    if roh is None:
        roh = json.dumps(builder(), ensure_ascii=False, separators=(",", ":")).encode()
        _it_hist_cache["json"][name] = roh
    return _R(content=roh, media_type="application/json", headers=headers)


def _it_historie_bis(d, bis, von=None):
    """Verlauf bis einschliesslich 'bis' (oeffentlich, 30-Tage-Regel), ab 'von' (DEC-019: hoechstens ein Jahr). Die angebrochene
    Woche bzw. der angebrochene Monat endet am letzten Handelstag bis 'bis' (statt mit dem spaeteren Wochen-/Monatsschluss)."""
    from datetime import date as _date
    von = von or ""
    tage = [p for p in d["taeglich"] if von <= p[0] <= bis]
    aus = {"taeglich": tage}
    for art, schluessel in (("woechentlich", lambda x: _date.fromisoformat(x).isocalendar()[:2]), ("monatlich", lambda x: x[:7])):
        reihe = [p for p in d[art] if von <= p[0] <= bis and schluessel(p[0]) != schluessel(bis)]
        rest = [p for p in tage if schluessel(p[0]) == schluessel(bis)]
        if rest:
            reihe.append(rest[-1][:4] + [min(x[1] for x in rest), max(x[1] for x in rest)])
        aus[art] = reihe
    aus.update(bis=bis, ersterAufgezeichnet=d["ersterAufgezeichnet"],
               ereignisse=[e for e in d["ereignisse"] if e["spitze"]["d"] <= bis and e["start"] >= von])
    return aus


@app.get("/v1/investtimer/historie")
def it_historie(request: Request):
    """Tagesverlauf des Marktstress (Premium bzw. mit Anmeldung, solange die Pflicht aus ist).
    Punkte: [Datum, Wert, Bestandteile, Herkunft r=rueckgerechnet/a=aufgezeichnet], dazu Ereignismarken."""
    uid, fehler = _it_nutzer_oder_fehler(request)
    if fehler:
        return fehler
    sperre = _it_premium_noetig(uid)
    if sperre:
        return sperre
    d = _it_historie_daten()
    if not d["taeglich"] and not d["woechentlich"]:
        return _it_aus()
    # S&P 500 wird nicht mehr ausgeliefert (Datenrechte LIC-001, 18.11.2026)
    return _it_json_antwort("historie", lambda: {k: d[k] for k in ("taeglich", "woechentlich", "monatlich", "ersterAufgezeichnet", "ereignisse")},
                            {"Cache-Control": "no-store"})


@app.get("/v1/investtimer/historie-oeffentlich")
def it_historie_oeffentlich():
    """Verlauf ohne Anmeldung: nur bis zum zeitversetzten oeffentlichen Stand (30-Tage-Regel DEC-018, wie /data/stress.json)
    und hoechstens ein Jahr davor (DEC-019): taeglich, woechentlich, monatlich und Ereignismarken nur in diesem Zeitraum."""
    try:
        with open("/var/lib/investtimer/data/stress.json") as f:
            bis = (json.load(f).get("publicSnapshot") or {}).get("asOf")
    except (OSError, ValueError):
        bis = None
    d = _it_historie_daten()
    if not bis or not (d["taeglich"] or d["woechentlich"]):
        return _it_aus()
    from datetime import date as _date, timedelta as _td
    von = (_date.fromisoformat(bis) - _td(days=365)).isoformat()  # DEC-019: ausgeloggt hoechstens ein Jahr
    return _it_json_antwort("oeffentlich|" + bis, lambda: _it_historie_bis(d, bis, von), {"Cache-Control": "public, max-age=600"})


@app.get("/v1/investtimer/konto/export")
def it_konto_export(request: Request):
    """Eigene Daten herunterladen (Art. 15/20 DSGVO): Konto, Abo-Stand, KI-Nutzung, Alarme, Anzahl Geraete."""
    uid, fehler = _it_nutzer_oder_fehler(request)
    if fehler:
        return fehler
    nutzer = {}
    try:
        r = _rq.get(_it_env("IT_SUPABASE_URL").rstrip("/") + "/auth/v1/user",
                    headers={"apikey": _it_env("IT_SUPABASE_ANON_KEY"), "Authorization": request.headers.get("authorization", "")}, timeout=6)
        if r.status_code == 200:
            u = r.json()
            nutzer = {k: u.get(k) for k in ("id", "email", "created_at", "last_sign_in_at", "email_confirmed_at")}
    except Exception:
        pass
    try:
        al = _alarme.liste(uid)
        alarme = [{k: a.get(k) for k in ("id", "richtung", "schwelle", "aktiv", "scharf", "kanal", "sprache")} for a in al["alarme"]]
        geraete = al["geraete"]
    except Exception:
        alarme, geraete = [], None
    aus = {"erstellt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "dienst": "InvestTimer (investtimer.net)",
           "konto": nutzer, "abo": _konto.status(uid), "kiNutzung": {"freieFragenHeute": _it_ki_stand(uid)["heute"]},
           "alarme": alarme, "pushGeraete": geraete}
    return _JSONResp(aus, headers={"Cache-Control": "no-store",
                                   "Content-Disposition": 'attachment; filename="investtimer-daten.json"'})


def _it_verlauf_werkzeug(von, bis):
    """KI-Werkzeug: Marktstress zwischen zwei Daten (taeglich bis 130 Tage, sonst woechentlich)."""
    from datetime import date as _date
    d = _it_historie_daten()
    try:
        v, b = _date.fromisoformat(str(von)[:10]).isoformat(), _date.fromisoformat(str(bis)[:10]).isoformat()
    except ValueError:
        return json.dumps({"fehler": "Datum im Format JJJJ-MM-TT angeben"})
    if v > b:
        v, b = b, v
    alle = {p[0]: p for p in d["woechentlich"]}
    try:
        with open(IT_HIST_PFADE[1]) as f:
            rueck = json.load(f).get("tage", {})
        for t, x in rueck.items():
            if v <= t <= b and x.get("count", 0) >= 8:
                alle[t] = [t, x["rounded"], x["count"], "r"]
    except (OSError, ValueError):
        pass
    for p in d["taeglich"]:
        alle[p[0]] = p
    punkte = [alle[t] for t in sorted(alle) if v <= t <= b]
    if not punkte:
        return json.dumps({"fehler": "Für diesen Zeitraum gibt es keine Werte (Verlauf ab Ende Oktober 2006)."}, ensure_ascii=False)
    if len(punkte) > 130:  # verdichten: letzter Wert je Woche
        w = {}
        for p in punkte:
            j, k, _ = _date.fromisoformat(p[0]).isocalendar()
            w[(j, k)] = p
        punkte = [w[x] for x in sorted(w)]
    hoch, tief = max(punkte, key=lambda p: p[1]), min(punkte, key=lambda p: p[1])
    # "Wann war es zuletzt so hoch?": letzter Tag vor dem Ende des Zeitraums mit mindestens dem Endwert (aus allen Tageswerten)
    ende = punkte[-1]
    alle_tage = sorted(alle.items())
    frueher = next((p for t, p in reversed(alle_tage) if t < ende[0] and p[1] >= ende[1]), None)
    return json.dumps({
        "werte": [{"datum": p[0], "wert": p[1], "bestandteile": p[2], "herkunft": "zurückgerechnet" if p[3] == "r" else "aufgezeichnet"} for p in punkte],
        "heute": _date.today().isoformat(),
        "letzter_wert_im_zeitraum": {"datum": ende[0], "wert": ende[1]},
        "zuletzt_mindestens_so_hoch_wie_letzter_wert": {"datum": frueher[0], "wert": frueher[1]} if frueher else None,
        "hoechster": {"datum": hoch[0], "wert": hoch[1]}, "niedrigster": {"datum": tief[0], "wert": tief[1]},
        "hinweis": "Werte vor dem 15.11.2026 sind nachträglich mit dem heutigen Modell berechnet (in früheren Jahren teils mit "
                   "weniger Bestandteilen), ab dem 15.11.2026 aufgezeichnet. Wenn du zurückgerechnete Werte nennst, das in einem "
                   "Halbsatz erwähnen. Zeitangaben wie 'vor wenigen Tagen' oder 'zuletzt' immer am Feld 'heute' messen. Keine Prognose, keine Kauf- oder Verkaufssignale. 'Keine Anlageberatung' nicht schreiben, "
                   "der Hinweis steht unter dem Chat."},
        ensure_ascii=False)
