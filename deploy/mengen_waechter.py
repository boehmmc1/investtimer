#!/usr/bin/env python3
"""Mengenwaechter (Folgeauftrag 03.12.2026, Punkt 3a/3c). Timer investtimer-mengen (stuendlich, :12), Ergebnis taeglich in
verlauf.jsonl und in der Sonntagsmail (tests/qa/bericht.py).

Misst:  Resend Mails heute (UTC) und im Monat · Supabase aktive Nutzer im Monat (MAU) und Datenbankgroesse · Supabase Auth-Mails je
        Stunde (hoechster Stundenwert der letzten 24 h) · Anthropic-Kosten des Monats (eigene Buchung in ki.db) · Server:
        Arbeitsspeicher, Last, Festplatte.
Grenzen kommen aus dem erkannten Tarif, nicht aus dem Code:
  - Resend: Free, solange die Antworten auf POST /emails den Header x-resend-daily-quota tragen (gibt es nur im Free-Tarif);
    sonst bezahlt (Monatsgrenze aus tarife.json resendBezahltMonat, Standard 50.000 = Pro). Gibt es seit 36 h keinen Header,
    schickt der Waechter hoechstens einmal am Tag eine Probe an delivered@resend.dev.
  - Supabase: Plan der Organisation (Management-API), ohne Leserecht Ersatzmerkmal: gebuchte Compute-Erweiterung = Pro.
    Free 50.000 MAU / 500 MB, Pro 100.000 MAU / 8 GB. Auth-Mails je Stunde: rate_limit_email_sent aus der Auth-Konfiguration.
  - Anthropic: Monatsgrenze aus tarife.json anthropicMonatEur, sonst IT_KI_KOSTEN_MONAT_EUR (/root/volafly-chat/.env).
Ab 70 % einer Grenze sofort eine Mail an info@investtimer.net (je Messwert einmal je Tag bzw. Monat).
Tarifwechsel (3c): Resend Free -> bezahlt: Supabase rate_limit_email_sent 30 -> 300 (Management-API, mit SMTP-Feldern), Grenzen
anpassen, einmal Mail. Resend zurueck auf Free: wieder 30. Supabase Free <-> Pro: Grenzen anpassen, einmal Mail.

Ablage /var/lib/investtimer/mengen/: tarife.json (erkannter Tarif + Grenzen, von supabase_einrichten.py und
investtimer_mailversand gelesen), stand.json (letzte Messung), verlauf.jsonl (eine Zeile je Tag), meldungen.json (schon gemeldet).
Aufruf: mengen_waechter.py [--trocken] (keine Mail, kein PATCH, nur Ausgabe)."""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

HIER = Path(__file__).resolve().parent
sys.path.insert(0, os.environ.get("INVESTTIMER_API_DIR", "/root/volafly-chat"))
sys.path.insert(0, str(HIER))

ORDNER = Path(os.environ.get("IT_MENGEN_DIR", "/var/lib/investtimer/mengen"))
REF = "owcmsgroqhawcjlehcjk"
ORG = "xpulwqymdvifpzvtfnna"
SUPA_TOKEN = "/root/.investtimer/supabase-token"
RESEND_KEY = "/root/.investtimer/resend-key"
API_ENV = "/root/volafly-chat/.env"
SCHWELLE = 0.7
AN = "info@investtimer.net"
ABSENDER = "InvestTimer Betrieb <alarm@investtimer.net>"
AUTH_ABSENDER = "anmeldung@investtimer.net"

RESEND = {"free": {"tag": 100, "monat": 3000}}
SUPABASE = {"free": {"mau": 50000, "dbMb": 500}, "pro": {"mau": 100000, "dbMb": 8192}, "team": {"mau": 100000, "dbMb": 8192}}
AUTH_STUNDE = {"free": 30, "bezahlt": 300}
UA = "investtimer-mengen"


# ── Zugriffe ──────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _json(url, kopf, methode="GET", daten=None, timeout=30):
    req = urllib.request.Request(url, method=methode, headers={**kopf, "User-Agent": UA, "Content-Type": "application/json"},
                                 data=None if daten is None else json.dumps(daten).encode())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as a:
            t = a.read().decode()
            return a.status, (json.loads(t) if t else None)
    except urllib.error.HTTPError as e:
        return e.code, None


def _supa(pfad, methode="GET", daten=None):
    return _json("https://api.supabase.com/v1" + pfad, {"Authorization": "Bearer " + Path(SUPA_TOKEN).read_text().strip()}, methode, daten)


def _sql(q):
    c, d = _supa("/projects/%s/database/query" % REF, "POST", {"query": q})
    return d[0] if c in (200, 201) and d else None


def ist_testmail(m):
    """Mail aus Testumgebung/Testlaeufen: Absender test@, Betreff [TEST]/TEST, Abbruch P2 test, Empfaenger *@resend.dev
    oder Muster aus IT_TEST_EMPFAENGER (ohne info@)."""
    import fnmatch
    von, betreff = (m.get("from") or "").lower(), m.get("subject") or ""
    if "test@investtimer.net" in von or betreff.startswith(("[TEST]", "TEST ", "[ABBRUCH] P2 test")) or "Testumgebung" in betreff[:40]:
        return True
    muster = [x.strip().lower() for x in (env_wert("IT_TEST_EMPFAENGER") or "").split(",") if x.strip() and x.strip().lower() != "info@investtimer.net"]
    return any(str(a).lower().endswith("@resend.dev") or any(fnmatch.fnmatchcase(str(a).lower(), x) for x in muster) for a in (m.get("to") or []))


def senke_heute(jetzt=None):
    """Mails der Testumgebung in der lokalen Mail-Senke heute (UTC), belasten Resend nicht."""
    tag = (jetzt or datetime.now(timezone.utc)).strftime("%Y%m%d")
    d = Path(os.environ.get("IT_MAIL_SENKE", "/var/lib/investtimer-test/mailsenke"))
    return sum(1 for _ in d.glob("senke-%s*.json" % tag)) if d.exists() else 0


def resend_zaehlen(jetzt=None, seiten=60):
    """Zaehlt Mails bei Resend (alle Absender, auch Supabase-SMTP): heute (UTC), im Monat, Auth-Mails letzte Stunde und
    hoechster Stundenwert der letzten 24 h. Liste ist absteigend sortiert; Abbruch am Monatsanfang."""
    jetzt = jetzt or datetime.now(timezone.utc)
    tag0 = jetzt.replace(hour=0, minute=0, second=0, microsecond=0)
    monat0 = tag0.replace(day=1)
    grenze = min(monat0, jetzt - timedelta(hours=24))
    key = Path(RESEND_KEY).read_text().strip()
    erg = {"tag": 0, "monat": 0, "authStunde": 0, "authStundeMax24h": 0, "vollstaendig": True, "testTag": 0, "testMonat": 0}
    stunden = {}
    nach, n = None, 0
    while True:
        n += 1
        if n > seiten:
            erg["vollstaendig"] = False
            break
        url = "https://api.resend.com/emails?limit=100" + ("&after=" + nach if nach else "")
        c, d = _json(url, {"Authorization": "Bearer " + key})
        if c != 200 or not d:
            erg["vollstaendig"] = False
            break
        ende = False
        for m in d.get("data", []):
            t = datetime.fromisoformat(m["created_at"].replace(" ", "T").replace("+00", "+00:00"))
            if t < grenze:
                ende = True
                break
            if t >= monat0:
                erg["monat"] += 1
            if t >= tag0:
                erg["tag"] += 1
            if ist_testmail(m):  # E-24: Testmails getrennt zaehlen
                erg["testMonat"] += t >= monat0
                erg["testTag"] += t >= tag0
            if AUTH_ABSENDER in (m.get("from") or "") and t >= jetzt - timedelta(hours=24):
                h = t.strftime("%Y-%m-%dT%H")
                stunden[h] = stunden.get(h, 0) + 1
                if t >= jetzt - timedelta(hours=1):
                    erg["authStunde"] += 1
        if ende or not d.get("has_more") or not d.get("data"):
            break
        nach = d["data"][-1]["id"]
        time.sleep(0.15)
    erg["authStundeMax24h"] = max(stunden.values() or [0])
    return erg


def resend_tarif_erkennen(alt, trocken=False):
    """Free/bezahlt aus dem letzten Resend-Antwort-Header (investtimer_mailversand). Ohne Header seit 36 h: eine Probe je Tag."""
    import investtimer_mailversand as mv
    k = mv.kontingent()
    if (k["kopfAlter"] is None or k["kopfAlter"] > 36 * 3600) and not trocken:
        letzte = (alt.get("resend") or {}).get("probe") or 0
        if time.time() - letzte > 20 * 3600:
            mv.resend_post({"from": ABSENDER, "to": ["delivered@resend.dev"], "subject": "Mengenwaechter Probe", "text": "Probe"}, UA)
            alt.setdefault("resend", {})["probe"] = time.time()
            k = mv.kontingent()
    if k["kopfAlter"] is None or k["kopfAlter"] > 36 * 3600:
        return (alt.get("resend") or {}).get("plan") or "free", "unbekannt (kein Header), letzter Stand"
    return ("free" if k["kopfFree"] else "bezahlt"), "Resend-Header vor %d Min." % (k["kopfAlter"] // 60)


def supabase_tarif_erkennen():
    c, d = _supa("/organizations/" + ORG)
    if c == 200 and d and d.get("plan"):
        return str(d["plan"]).lower(), "Organisation"
    c, d = _supa("/projects/%s/billing/addons" % REF)
    if c == 200 and d is not None:
        gebucht = [a.get("type") for a in d.get("selected_addons") or []]
        return ("pro" if "compute_instance" in gebucht else "free"), "Erweiterungen (%s)" % (", ".join(gebucht) or "keine")
    return None, "nicht lesbar"


def supabase_messen():
    r = _sql("select pg_database_size(current_database()) as bytes, (select count(*) from auth.users) as nutzer, "
             "(select count(*) from auth.users u where u.last_sign_in_at >= date_trunc('month', now()) or exists (select 1 from "
             "auth.refresh_tokens t where t.user_id = u.id::text and t.updated_at >= date_trunc('month', now()))) as mau")
    c, cfg = _supa("/projects/%s/config/auth" % REF)
    return {"mau": r and r["mau"], "nutzer": r and r["nutzer"], "dbMb": r and round(r["bytes"] / 2**20, 1),
            "authLimit": (cfg or {}).get("rate_limit_email_sent") if c == 200 else None}


def anthropic_messen():
    try:
        import investtimer_ki_limit as kl
        return round(kl.uebersicht()["monatEur"], 2)
    except Exception:
        return None


def env_wert(k, std=None):
    try:
        for z in open(API_ENV):
            if z.strip().startswith(k + "="):
                return z.split("=", 1)[1].strip()
    except OSError:
        pass
    return std


def server_messen():
    mem = {z.split(":")[0]: int(z.split()[1]) for z in open("/proc/meminfo") if z.split(":")[0] in ("MemTotal", "MemAvailable")}
    l1, l5, l15 = os.getloadavg()
    st = os.statvfs("/")
    return {"ramFreiMb": mem["MemAvailable"] // 1024, "ramGesamtMb": mem["MemTotal"] // 1024, "last15": round(l15, 2), "kerne": os.cpu_count() or 1,
            "platteFreiGb": round(st.f_bavail * st.f_frsize / 2**30, 1), "platteGesamtGb": round(st.f_blocks * st.f_frsize / 2**30, 1)}


# ── Auswertung (rein, getestet in tests/test_mengen_waechter.py) ─────────────────────────────────────────────────────────
def grenzen(tarife):
    r, s, a = tarife.get("resend", {}), tarife.get("supabase", {}), tarife.get("anthropic", {})
    return {"resend_tag": r.get("tag"), "resend_monat": r.get("monat"), "supabase_mau": s.get("mau"), "supabase_db_mb": s.get("dbMb"),
            "auth_mails_stunde": s.get("authMailsStunde"), "anthropic_monat_eur": a.get("monatEur")}


def werte_bilden(m, tarife):
    """Liste {name, schluessel, wert, grenze, anteil, periode} aus Messung m und Tarif."""
    g = grenzen(tarife)
    srv = m.get("server") or {}
    zeilen = [
        ("Resend Mails heute", "resend_tag", (m.get("resend") or {}).get("tag"), g["resend_tag"], "tag"),
        ("Resend Mails im Monat", "resend_monat", (m.get("resend") or {}).get("monat"), g["resend_monat"], "monat"),
        ("davon Testmails heute (Testumgebung, Testlaeufe)", "resend_test_tag", (m.get("resend") or {}).get("testTag"), None, "tag"),
        ("Test-Mail-Senke heute (ohne Resend)", "senke_tag", m.get("senkeTag"), None, "tag"),
        ("Supabase aktive Nutzer (Monat)", "supabase_mau", (m.get("supabase") or {}).get("mau"), g["supabase_mau"], "monat"),
        ("Supabase Datenbank (MB)", "supabase_db", (m.get("supabase") or {}).get("dbMb"), g["supabase_db_mb"], "tag"),
        ("Supabase Auth-Mails je Stunde (Höchstwert 24 h)", "auth_stunde", (m.get("resend") or {}).get("authStundeMax24h"),
         (m.get("supabase") or {}).get("authLimit") or g["auth_mails_stunde"], "tag"),
        ("Anthropic-Kosten im Monat (€)", "anthropic", m.get("anthropicEur"), g["anthropic_monat_eur"], "monat"),
    ]
    if srv:
        zeilen += [("Server Arbeitsspeicher belegt (MB)", "ram", srv["ramGesamtMb"] - srv["ramFreiMb"], srv["ramGesamtMb"], "tag"),
                   ("Server Last (15 Min., je Kern)", "last", round(srv["last15"] / srv["kerne"], 2), 1.0, "tag"),
                   ("Server Festplatte belegt (GB)", "platte", round(srv["platteGesamtGb"] - srv["platteFreiGb"], 1), srv["platteGesamtGb"], "tag")]
    aus = []
    for name, k, w, gr, per in zeilen:
        anteil = (w / gr) if (isinstance(w, (int, float)) and gr) else None
        aus.append({"name": name, "schluessel": k, "wert": w, "grenze": gr or None, "anteil": None if anteil is None else round(anteil, 3), "periode": per})
    return aus


def faellige_warnungen(werte, gemeldet, jetzt):
    """Werte ab SCHWELLE, die in ihrer Periode (Tag/Monat, UTC) noch nicht gemeldet sind. Rueckgabe (liste, neues gemeldet)."""
    neu = dict(gemeldet)
    faellig = []
    for w in werte:
        if w["anteil"] is None or w["anteil"] < SCHWELLE:
            continue
        per = jetzt.strftime("%Y-%m-%d") if w["periode"] == "tag" else jetzt.strftime("%Y-%m")
        if gemeldet.get(w["schluessel"]) == per:
            continue
        neu[w["schluessel"]] = per
        faellig.append(w)
    return faellig, neu


def tarife_bilden(alt, resend_plan, supa_plan, anthropic_eur):
    """Neue tarife.json aus erkannten Plaenen. Uebernimmt Michels Ueberschreibungen (resendBezahltMonat, anthropicMonatEur)."""
    t = json.loads(json.dumps(alt or {}))
    r = t.setdefault("resend", {})
    r["plan"] = resend_plan
    if resend_plan == "free":
        r.update(RESEND["free"])
    else:
        r.update({"tag": 0, "monat": int(t.get("resendBezahltMonat") or 50000)})
    s = t.setdefault("supabase", {})
    if supa_plan:
        s["plan"] = supa_plan
    s.update(SUPABASE.get(s.get("plan") or "free", SUPABASE["pro"]))
    s["authMailsStunde"] = AUTH_STUNDE["free" if resend_plan == "free" else "bezahlt"]
    t.setdefault("anthropic", {})["monatEur"] = float(t.get("anthropicMonatEur") or anthropic_eur or 50)
    return t


def uebergaenge(alt, neu):
    """Liste von (art, von, nach) fuer Tarifwechsel."""
    aus = []
    for k in ("resend", "supabase"):
        a, n = (alt.get(k) or {}).get("plan"), (neu.get(k) or {}).get("plan")
        if a and n and a != n:
            aus.append((k, a, n))
    return aus


def text_tabelle(werte):
    z = []
    for w in werte:
        a = "–" if w["anteil"] is None else "%d %%" % round(w["anteil"] * 100)
        z.append("- %s: %s von %s (%s)%s" % (w["name"], "?" if w["wert"] is None else w["wert"], w["grenze"] or "–", a,
                                             "  ← ab 70 %" if (w["anteil"] or 0) >= SCHWELLE else ""))
    return "\n".join(z)


# ── Ablauf ────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _lesen(name, std):
    try:
        return json.loads((ORDNER / name).read_text())
    except (OSError, ValueError):
        return std


def _schreiben(name, d):
    ORDNER.mkdir(parents=True, exist_ok=True)
    tmp = ORDNER / (name + ".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1))
    os.replace(tmp, ORDNER / name)


def _mail(betreff, text, trocken):
    if trocken:
        print("[trocken] Mail:", betreff, "\n" + text)
        return True
    import investtimer_mailversand as mv
    ok, _, _ = mv.resend_post({"from": ABSENDER, "to": [AN], "subject": betreff, "text": text}, UA)
    return bool(ok)


def auth_limit_setzen(wert, trocken):
    """Supabase rate_limit_email_sent per Management-API setzen (immer mit SMTP-Feldern, sonst loescht Supabase SMTP)."""
    import supabase_einrichten as se
    felder = se.smtp()
    if not felder.get("smtp_pass"):
        return False, "SMTP-Schluessel fehlt"
    felder["rate_limit_email_sent"] = wert
    if trocken:
        return True, "trocken"
    c, _ = _supa("/projects/%s/config/auth" % REF, "PATCH", felder)
    c2, cfg = _supa("/projects/%s/config/auth" % REF)
    ok = c in (200, 201) and (cfg or {}).get("rate_limit_email_sent") == wert and (cfg or {}).get("smtp_host") == "smtp.resend.com"
    return ok, "PATCH %s, jetzt %s" % (c, (cfg or {}).get("rate_limit_email_sent"))


def main(trocken=False):
    jetzt = datetime.now(timezone.utc)
    alt = _lesen("tarife.json", {})
    resend_plan, resend_quelle = resend_tarif_erkennen(alt, trocken)
    supa_plan, supa_quelle = supabase_tarif_erkennen()
    neu = tarife_bilden(alt, resend_plan, supa_plan or (alt.get("supabase") or {}).get("plan") or "free", env_wert("IT_KI_KOSTEN_MONAT_EUR"))
    neu["erkannt"] = {"resend": resend_quelle, "supabase": supa_quelle, "zeit": jetzt.isoformat(timespec="seconds")}
    wechsel = uebergaenge(alt, neu) if alt else []
    hinweise = []
    for art, von, nach in wechsel:
        if art == "resend":
            soll = neu["supabase"]["authMailsStunde"]
            ok, info = auth_limit_setzen(soll, trocken)
            hinweise.append("Resend: Tarif %s → %s erkannt. Supabase Auth-Mails je Stunde auf %d gesetzt (%s: %s). Grenzen: %s Mails/Tag, %s im Monat."
                            % (von, nach, soll, "ok" if ok else "FEHLER", info, neu["resend"]["tag"] or "keine", neu["resend"]["monat"]))
        else:
            hinweise.append("Supabase: Tarif %s → %s erkannt. Grenzen jetzt %s aktive Nutzer im Monat, %s MB Datenbank."
                            % (von, nach, neu["supabase"]["mau"], neu["supabase"]["dbMb"]))
    if not trocken:
        _schreiben("tarife.json", neu)
    # Messen
    m = {"zeit": jetzt.isoformat(timespec="seconds")}
    try:
        m["resend"] = resend_zaehlen(jetzt)
        m["senkeTag"] = senke_heute(jetzt)
        import investtimer_mailversand as mv
        k = mv.kontingent()
        # Resend zaehlt das Monatskontingent nach Abrechnungszeitraum (Header), die Liste nach Kalendermonat: der hoehere Wert gilt.
        m["resend"]["zaehlungListe"] = {"tag": m["resend"]["tag"], "monat": m["resend"]["monat"]}
        m["resend"]["tag"], m["resend"]["monat"] = max(m["resend"]["tag"], k["tag"]), max(m["resend"]["monat"], k["monat"])
        if resend_plan == "free" and m["resend"]["vollstaendig"] and not trocken and m["resend"]["tag"] > k["tag"]:
            # Anmeldecodes (Supabase-SMTP) sind im letzten Header noch nicht enthalten
            mv.quote_merken({"x-resend-daily-quota": m["resend"]["tag"], "x-resend-monthly-quota": m["resend"]["monat"]}, schluessel="resend_zaehlung")
    except Exception as e:
        m["resend"] = {"fehler": type(e).__name__}
    try:
        m["supabase"] = supabase_messen()
    except Exception as e:
        m["supabase"] = {"fehler": type(e).__name__}
    m["anthropicEur"] = anthropic_messen()
    m["server"] = server_messen()
    werte = werte_bilden(m, neu)
    gemeldet = _lesen("meldungen.json", {})
    faellig, gemeldet_neu = faellige_warnungen(werte, gemeldet, jetzt)
    stand = {"zeit": m["zeit"], "tarife": {k: neu[k] for k in ("resend", "supabase", "anthropic")}, "erkannt": neu["erkannt"],
             "messung": m, "werte": werte, "warnungen": [w["schluessel"] for w in werte if (w["anteil"] or 0) >= SCHWELLE]}
    if hinweise:
        _mail("InvestTimer: Tarifwechsel erkannt", "\n\n".join(hinweise) + "\n\nAktueller Stand:\n" + text_tabelle(werte) + "\n", trocken)
    if faellig and _mail("InvestTimer Mengenwächter: %s über 70 %%" % ", ".join(w["name"] for w in faellig[:3]),
                         "Diese Werte haben 70 % ihrer Grenze erreicht:\n\n" + text_tabelle(faellig) +
                         "\n\nAlle Werte:\n" + text_tabelle(werte) +
                         "\n\nTarife: Resend %s, Supabase %s (erkannt über: %s / %s).\n"
                         "Upgrade-Übersicht: Abschlussbericht 03.12.2026. Stand auf dem Server: %s/stand.json\n"
                         % (neu["resend"]["plan"], neu["supabase"]["plan"], resend_quelle, supa_quelle, ORDNER), trocken) and not trocken:
        _schreiben("meldungen.json", gemeldet_neu)
    if not trocken:
        _schreiben("stand.json", stand)
        tag = jetzt.strftime("%Y-%m-%d")
        vl = ORDNER / "verlauf.jsonl"
        letzte = vl.read_text().splitlines()[-1] if vl.exists() and vl.stat().st_size else ""
        zeile = json.dumps({"tag": tag, "werte": {w["schluessel"]: w["wert"] for w in werte}, "plaene": [neu["resend"]["plan"], neu["supabase"]["plan"]]})
        if not letzte.startswith('{"tag": "%s"' % tag):
            with vl.open("a") as f:
                f.write(zeile + "\n")
        else:  # Tageszeile mit dem letzten Stand des Tages ersetzen
            zeilen = vl.read_text().splitlines()
            zeilen[-1] = zeile
            vl.write_text("\n".join(zeilen) + "\n")
    print(text_tabelle(werte))
    print("Tarife: Resend %s (%s), Supabase %s (%s)%s" % (neu["resend"]["plan"], resend_quelle, neu["supabase"]["plan"], supa_quelle,
                                                         ("; Wechsel: %s" % wechsel) if wechsel else ""))
    return stand


def abbrueche_senden():
    """Abbruchregel E-21: in der Stundensperre gesammelte Abbrueche gebuendelt verschicken (stuendlich mit dem Mengenwaechter)."""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import zeitgrenze
        zeitgrenze.senden()
    except Exception as x:
        print("Abbrueche senden: %s" % x)


if __name__ == "__main__":
    main("--trocken" in sys.argv)
    if "--trocken" not in sys.argv:
        abbrueche_senden()
