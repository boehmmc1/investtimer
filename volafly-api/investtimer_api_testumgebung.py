# ── Testumgebung (DEC-020, 26.11.2026): nur aktiv mit IT_TESTUMGEBUNG=1 (Dienst investtimer-test-api, Port 8101).
# Mail-Filter statt Resend: alle InvestTimer-Mails der Testinstanz gehen ueber IT_RESEND_API=http://127.0.0.1:8101/v1/test/resend.
# Mail-Senke (Nachtrag 03.12.2026 abends, E-24): standardmaessig geht KEINE Testmail an Resend. Jede Mail landet als JSON-Datei in
# /var/lib/investtimer-test/mailsenke/<id>.json (vollstaendig: an, betreff, text/html) und als Zeile "senke an=... id=senke-..." im
# mails.log; Tests pruefen dort. Echte Mails nur, solange eine Tagesfreigabe aktiv ist (tools/mail_echt.py freigeben, hoechstens
# ein markierter Ende-zu-Ende-Lauf je UTC-Tag, Datei /var/lib/investtimer-test/mail-echt.json).
# Betreff bekommt "[TEST] ", Absender test@investtimer.net, Empfaenger nur info@investtimer.net und IT_TEST_EMPFAENGER (Komma-Liste);
# alles andere wird nur protokolliert (/var/lib/investtimer-test/mails.log). Live (ohne Schalter) antwortet der Endpunkt mit 404.
IT_MAIL_SENKE = os.environ.get("IT_MAIL_SENKE", "/var/lib/investtimer-test/mailsenke")
IT_MAIL_ECHT = os.environ.get("IT_MAIL_ECHT_DATEI", "/var/lib/investtimer-test/mail-echt.json")


def _it_mail_echt():
    """Name des freigegebenen Echtlaufs, solange die Tagesfreigabe gilt (heute UTC, vor 'bis'); sonst None = Senke."""
    import json as _j
    try:
        with open(IT_MAIL_ECHT) as f:
            e = _j.load(f)
    except (OSError, ValueError):
        return None
    if e.get("tag") == time.strftime("%Y-%m-%d", time.gmtime()) and time.time() < float(e.get("bis") or 0):
        return e.get("lauf") or "echt"
    return None


def _it_senke(d, an, betreff):
    import json as _j, secrets as _s
    mid = "senke-%s-%s" % (time.strftime("%Y%m%d%H%M%S"), _s.token_hex(4))
    os.makedirs(IT_MAIL_SENKE, exist_ok=True)
    with open(os.path.join(IT_MAIL_SENKE, mid + ".json"), "w") as f:
        _j.dump({"id": mid, "zeit": time.time(), "an": an, "betreff": betreff, "von": d.get("from"), "text": d.get("text"),
                 "html": d.get("html"), "kopf": d.get("headers")}, f, ensure_ascii=False)
    return mid


@app.post("/v1/test/resend/emails")
async def it_test_resend(request: Request):
    if os.environ.get("IT_TESTUMGEBUNG") != "1" or (request.client.host if request.client else "") != "127.0.0.1" or request.headers.get("x-real-ip"):
        return _JSONResp({"error": "nicht gefunden"}, status_code=404)
    d = await _it_json(request)
    # Muster erlaubt (Gesamtauftrag 02.12.2026, K1): z. B. michelboehmer0911+*@gmail.com; *@resend.dev fuer automatische Zustelltests
    import fnmatch as _fnm
    erlaubt = {"info@investtimer.net"} | {e.strip().lower() for e in (os.environ.get("IT_TEST_EMPFAENGER") or _it_env("IT_TEST_EMPFAENGER") or "").split(",") if e.strip()}
    an = d.get("to") or []
    an = [an] if isinstance(an, str) else list(an)
    ziel = [e for e in an if any(_fnm.fnmatchcase(str(e).strip().lower(), m) for m in erlaubt)]
    betreff = "[TEST] " + str(d.get("subject") or "").replace("[TEST] ", "")
    log = "/var/lib/investtimer-test/mails.log"
    try:
        with open(log, "a") as f:
            f.write("%s an=%s gesendet=%s betreff=%s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), ",".join(map(str, an)), ",".join(ziel) or "-", betreff[:120]))
    except OSError:
        pass
    if not _it_mail_echt():
        mid = _it_senke(d, an, betreff)
        try:
            with open(log, "a") as f:
                f.write("%s senke an=%s id=%s betreff=%s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), ",".join(map(str, an)), mid, betreff[:120]))
        except OSError:
            pass
        return {"id": mid, "test": True, "senke": True}
    if not ziel:
        return {"id": "nur-log", "test": True}
    d.pop("bcc", None)  # nie ungefilterte Kopien; K1: jede Testmail auch an info@ (ausser automatische Zustelltests an *@resend.dev)
    if "info@investtimer.net" not in [z.lower() for z in ziel] and not all(z.lower().endswith("@resend.dev") for z in ziel):
        d["bcc"] = ["info@investtimer.net"]
    key = _it_resend()
    if not key:
        return _JSONResp({"error": "kein Schluessel"}, status_code=500)
    d.update(to=ziel, subject=betreff, **{"from": "InvestTimer TEST <test@investtimer.net>"})
    d.pop("cc", None)
    from starlette.concurrency import run_in_threadpool
    r = await run_in_threadpool(lambda: _rq.post("https://api.resend.com/emails", json=d, timeout=20, headers={"Authorization": "Bearer " + key}))
    try:  # Resend-ID fuer Zustellpruefung in Tests (tests/qa/abo_integration.py)
        with open(log, "a") as f:
            f.write("%s resend an=%s id=%s status=%s betreff=%s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), ",".join(ziel),
                    (r.json() or {}).get("id", "-") if r.headers.get("content-type", "").startswith("application/json") else "-", r.status_code, betreff[:120]))
    except (OSError, ValueError):
        pass
    return _JSONResp(r.json() if r.headers.get("content-type", "").startswith("application/json") else {"status": r.status_code}, status_code=r.status_code)
