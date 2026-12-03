"""Mailversand mit Kontingent und Warteschlange (Folgeauftrag 03.12.2026, Punkt 3b).

Resend (Free: 100 Mails/Tag, 3000/Monat) traegt alle Mails von InvestTimer, auch die Anmeldecodes von Supabase (SMTP).
Regeln:
  - Vorrang: Anmeldecodes (Supabase), Bestell-, Abo- und Kontomails gehen nie durch die Warteschlange und werden nie gebremst.
    Fuer sie bleibt eine Reserve des Tageskontingents frei (RESERVE_ANTEIL).
  - Alarm-Mails (Marktstress-Alarme der Nutzer) und Betriebsmails (Kosten, Fehler, Speicher, Mengen) laufen ueber die
    Warteschlange: gedrosselt (Abstand ABSTAND_S), nur solange das Tageskontingent unter der Reserve liegt.
  - Ist das Tageskontingent fast erreicht: Nutzer-Alarme nur noch per Push (der Aufrufer prueft alarm_mail_erlaubt()),
    einmal am Tag eine Mail an info@ (diese eine darf in die Reserve).
Das Kontingent kommt aus den Antwort-Headern von Resend (x-resend-daily-quota / x-resend-monthly-quota, nur im Free-Tarif
vorhanden); die Grenzen aus /var/lib/investtimer/mengen/tarife.json (schreibt deploy/mengen_waechter.py).

SQLite: IT_MAIL_DB (Standard /var/lib/investtimer/mailversand.db). Tests: tests/test_mailversand.py.
"""
import json
import os
import sqlite3
import time
from datetime import datetime, timezone

DB = os.environ.get("IT_MAIL_DB", "/var/lib/investtimer/mailversand.db")
TARIFE = os.environ.get("IT_TARIFE_DATEI", "/var/lib/investtimer/mengen/tarife.json")
RESEND_KEY = os.environ.get("INVESTTIMER_RESEND_KEY", "/root/.investtimer/resend-key")
RESEND_API = os.environ.get("IT_RESEND_API", "https://api.resend.com")
AN_MICHEL = "info@investtimer.net"
ABSENDER_BETRIEB = "InvestTimer Betrieb <alarm@investtimer.net>"
RESERVE_ANTEIL = 0.2      # 20 % des Tageskontingents bleiben fuer Anmeldecodes, Bestell- und Abo-Mails
MONAT_RESERVE = 0.1       # 10 % des Monatskontingents ebenso
ABSTAND_S = 0.25          # hoechstens 4 Mails je Sekunde aus der Warteschlange (Resend erlaubt 10 Anfragen/s)
GUELTIG_S = {"alarm": 24 * 3600, "betrieb": 48 * 3600}
RANG = {"alarm": 1, "betrieb": 2}

STANDARD_RESEND = {"plan": "free", "tag": 100, "monat": 3000}


def _verbinden():
    os.makedirs(os.path.dirname(DB) or ".", exist_ok=True)
    db = sqlite3.connect(DB, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("""CREATE TABLE IF NOT EXISTS schlange (id INTEGER PRIMARY KEY, art TEXT NOT NULL, rang INTEGER NOT NULL,
                  daten TEXT NOT NULL, angelegt REAL NOT NULL, versuche INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'offen',
                  erledigt REAL, info TEXT)""")
    db.execute("CREATE TABLE IF NOT EXISTS stand (schluessel TEXT PRIMARY KEY, wert TEXT, zeit REAL)")
    return db


def _stand_setzen(db, k, v):
    db.execute("INSERT OR REPLACE INTO stand VALUES (?,?,?)", (k, json.dumps(v), time.time()))


def _stand_lesen(db, k):
    r = db.execute("SELECT wert, zeit FROM stand WHERE schluessel=?", (k,)).fetchone()
    return (json.loads(r["wert"]), r["zeit"]) if r else (None, None)


def tarif_resend():
    try:
        with open(TARIFE) as f:
            t = json.load(f).get("resend") or {}
        return {**STANDARD_RESEND, **{k: t[k] for k in ("plan", "tag", "monat") if k in t}}
    except (OSError, ValueError):
        return dict(STANDARD_RESEND)


def _utc_tag(ts=None):
    return datetime.fromtimestamp(ts or time.time(), timezone.utc).strftime("%Y-%m-%d")


def quote_merken(kopf, db=None, schluessel="resend_kopf"):
    """Kontingent aus den Resend-Antwort-Headern merken (jede Antwort von POST /emails). kopf: dict-artig.
    schluessel 'resend_zaehlung': Zaehlung des Mengenwaechters ueber die Liste (zaehlt mit, entscheidet aber nicht ueber den Tarif)."""
    g = {k.lower(): v for k, v in dict(kopf or {}).items()}
    tag, monat = g.get("x-resend-daily-quota"), g.get("x-resend-monthly-quota")
    eigen = db is None
    db = db or _verbinden()
    try:
        _stand_setzen(db, schluessel, {"tag": int(tag) if tag not in (None, "") else None,
                                       "monat": int(monat) if monat not in (None, "") else None, "utcTag": _utc_tag()})
        db.commit()
    finally:
        if eigen:
            db.close()


def kontingent():
    """{'tag': genutzt heute (UTC), 'tagGrenze', 'monat', 'monatGrenze', 'plan', 'kopfAlter': s} – Zaehler aus dem letzten Header
    plus seither selbst gesendete Mails (Anmeldecodes von Supabase sind erst im naechsten Header enthalten)."""
    t = tarif_resend()
    jetzt = datetime.now(timezone.utc)
    tag_start = jetzt.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    monat_start = jetzt.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()
    db = _verbinden()
    try:
        zaehl = lambda ab: db.execute("SELECT COUNT(*) FROM schlange WHERE status='gesendet' AND erledigt>?", (ab,)).fetchone()[0]
        heute = _utc_tag()
        stufen = []
        for schl in ("resend_kopf", "resend_zaehlung"):
            k, zeit = _stand_lesen(db, schl)
            k = k or {}
            tag = (k.get("tag") or 0) if k.get("utcTag") == heute else 0
            monat = (k.get("monat") or 0) if (k.get("utcTag") or "")[:7] == heute[:7] else 0
            stufen.append((tag + zaehl(max(zeit or 0, tag_start)), monat + zaehl(max(zeit or 0, monat_start)), k, zeit))
    finally:
        db.close()
    k, zeit = stufen[0][2], stufen[0][3]
    return {"tag": max(s[0] for s in stufen), "tagGrenze": t["tag"], "monat": max(s[1] for s in stufen), "monatGrenze": t["monat"], "plan": t["plan"],
            "kopfAlter": (time.time() - zeit) if zeit else None, "kopfFree": k.get("tag") is not None}


def _frei_fuer_schlange(k=None):
    k = k or kontingent()
    tag_ok = not k["tagGrenze"] or k["tag"] < k["tagGrenze"] * (1 - RESERVE_ANTEIL)
    monat_ok = not k["monatGrenze"] or k["monat"] < k["monatGrenze"] * (1 - MONAT_RESERVE)
    return tag_ok and monat_ok


def alarm_mail_erlaubt():
    """False, wenn das Tages- oder Monatskontingent fast erreicht ist: dann Alarme nur per Push."""
    return _frei_fuer_schlange()


def resend_post(daten, quelle="investtimer"):
    """Eine Mail direkt an Resend (mit Wiederholung bei 429/5xx). Merkt das Kontingent. Rueckgabe (True|False|None, status, id).
    True = angenommen, False = dauerhaft abgelehnt, None = voruebergehend fehlgeschlagen."""
    import requests
    try:
        key = open(RESEND_KEY).read().strip()
    except OSError:
        return False, 0, None
    for versuch in range(3):
        try:
            r = requests.post(RESEND_API + "/emails", json=daten, timeout=15,
                              headers={"Authorization": "Bearer " + key, "User-Agent": quelle})
        except Exception:
            time.sleep(2 ** versuch)
            continue
        quote_merken(r.headers)
        if r.status_code < 300:
            try:
                return True, r.status_code, (r.json() or {}).get("id")
            except ValueError:
                return True, r.status_code, None
        if r.status_code != 429 and r.status_code < 500:
            return False, r.status_code, None
        time.sleep(min(float(r.headers.get("retry-after") or 2 ** versuch), 10))
    return None, 0, None


def einreihen(daten, art="betrieb"):
    """Mail in die Warteschlange (art 'alarm' oder 'betrieb'). Rueckgabe: id."""
    if art not in RANG:
        raise ValueError("art")
    db = _verbinden()
    try:
        c = db.execute("INSERT INTO schlange (art, rang, daten, angelegt) VALUES (?,?,?,?)", (art, RANG[art], json.dumps(daten), time.time()))
        db.commit()
        return c.lastrowid
    finally:
        db.close()


_letzte = [0.0]


def _drosseln():
    w = ABSTAND_S - (time.time() - _letzte[0])
    if w > 0:
        time.sleep(w)
    _letzte[0] = time.time()


def abarbeiten(hoechstens=50, senden=None):
    """Arbeitet die Warteschlange ab (Alarm vor Betrieb, aelteste zuerst), gedrosselt und nur innerhalb des freien Kontingents.
    Abgelaufene Eintraege werden verworfen. Ist das Kontingent fast erreicht: einmal am Tag Hinweis an info@ (darf in die Reserve).
    Rueckgabe {'gesendet', 'wartend', 'verworfen', 'gebremst'}."""
    senden = senden or resend_post
    erg = {"gesendet": 0, "wartend": 0, "verworfen": 0, "gebremst": False}
    db = _verbinden()
    try:
        jetzt = time.time()
        for art, s in GUELTIG_S.items():
            erg["verworfen"] += db.execute("UPDATE schlange SET status='verworfen', erledigt=?, info='abgelaufen' WHERE status='offen' AND art=? AND angelegt<?",
                                           (jetzt, art, jetzt - s)).rowcount
        db.commit()
        reihe = db.execute("SELECT * FROM schlange WHERE status='offen' ORDER BY rang, angelegt LIMIT ?", (hoechstens,)).fetchall()
    finally:
        db.close()
    for r in reihe:
        if not _frei_fuer_schlange():
            erg["gebremst"] = True
            break
        _drosseln()
        ok, status, mid = senden(json.loads(r["daten"]))
        db = _verbinden()
        try:
            if ok:
                db.execute("UPDATE schlange SET status='gesendet', erledigt=?, versuche=versuche+1, info=? WHERE id=?", (time.time(), mid or "", r["id"]))
                erg["gesendet"] += 1
            elif ok is False or r["versuche"] >= 5:
                db.execute("UPDATE schlange SET status='fehler', erledigt=?, versuche=versuche+1, info=? WHERE id=?", (time.time(), str(status), r["id"]))
            else:
                db.execute("UPDATE schlange SET versuche=versuche+1 WHERE id=?", (r["id"],))
            db.commit()
        finally:
            db.close()
    db = _verbinden()
    try:
        erg["wartend"] = db.execute("SELECT COUNT(*) FROM schlange WHERE status='offen'").fetchone()[0]
    finally:
        db.close()
    if erg["gebremst"] or (erg["wartend"] and not _frei_fuer_schlange()):
        erg["gebremst"] = True
        engpass_melden(senden)
    return erg


def engpass_melden(senden=None, k=None):
    """Einmal je UTC-Tag: Hinweis an info@, dass Alarme nur noch per Push gehen. Darf in die Reserve."""
    senden = senden or resend_post
    k = k or kontingent()
    db = _verbinden()
    try:
        zuletzt, _ = _stand_lesen(db, "engpass_gemeldet")
        if zuletzt == _utc_tag():
            return False
        _stand_setzen(db, "engpass_gemeldet", _utc_tag())
        db.commit()
        wartend = db.execute("SELECT COUNT(*) FROM schlange WHERE status='offen'").fetchone()[0]
    finally:
        db.close()
    text = ("Das Mail-Kontingent bei Resend ist fast ausgeschöpft: heute %d von %d, im Monat %d von %d (Tarif %s).\n\n"
            "Ab jetzt bis zum Tageswechsel (UTC):\n"
            "- Anmeldecodes, Bestell- und Abo-Mails gehen weiter raus (Reserve %d %%).\n"
            "- Marktstress-Alarme gehen nur noch per Push; Alarm-Mails warten bis zu 24 Stunden in der Warteschlange.\n"
            "- Betriebsmails warten bis zu 48 Stunden. Gerade in der Warteschlange: %d.\n\n"
            "Abhilfe: Resend auf einen bezahlten Tarif umstellen (der Mengenwächter erkennt das und passt die Grenzen an).\n"
            % (k["tag"], k["tagGrenze"], k["monat"], k["monatGrenze"], k["plan"], int(RESERVE_ANTEIL * 100), wartend))
    ok, _, _ = senden({"from": ABSENDER_BETRIEB, "to": [AN_MICHEL], "subject": "InvestTimer: Mail-Kontingent fast erreicht, Alarme nur per Push",
                       "text": text})
    return bool(ok)


def betrieb(betreff, text, an=None):
    """Betriebsmail an info@ ueber die Warteschlange, sofort abgearbeitet (sofern Kontingent frei)."""
    einreihen({"from": ABSENDER_BETRIEB, "to": [an or AN_MICHEL], "subject": betreff, "text": text}, "betrieb")
    return abarbeiten(hoechstens=10)


def uebersicht():
    db = _verbinden()
    try:
        z = {r[0]: r[1] for r in db.execute("SELECT status, COUNT(*) FROM schlange WHERE angelegt>? GROUP BY status", (time.time() - 7 * 86400,))}
    finally:
        db.close()
    return {"kontingent": kontingent(), "schlange7Tage": z}
