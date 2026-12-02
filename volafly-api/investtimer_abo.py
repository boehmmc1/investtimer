"""Abo-Regeln, Partnerprogramm und Testphase (Gesamtauftrag 02.12.2026, Bloecke C, D, F).

Reine Logik ohne Webteil (Unit-Tests: tests/test_abo.py). Datenbank: dieselbe konto.db wie investtimer_konto.

Laufzeiten (Block D, Abo-Bedingungen-Entwurf Regeln 2-5):
- Monatsabo: unbefristet, Kuendigung wirkt zum Ende des laufenden Abrechnungsmonats, keine Erstattung.
- Jahresabo, erste Laufzeit (12 Monate ab Ende der Testphase): Kuendigung bis 1 Monat vor deren Ende wirkt zum Ende; spaeter
  eingehende Kuendigung wirkt 1 Monat nach Eingang (das Abo verlaengert sich dazwischen, Erstattung je vollem Monat danach).
- Jahresabo danach (unbefristet, jaehrlich 39,99 im Voraus): Kuendigung jederzeit mit 1 Monat Frist; je vollem Monat zwischen
  Vertragsende und Ende des bezahlten Zeitraums ein Zwoelftel des gezahlten Betrags zurueck (binnen 14 Tagen, Stripe-Teilerstattung).
- Testphase: Kuendigung wirkt zum Ende der Testphase, kostenlos.
"""
import calendar
import hashlib
import re
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import investtimer_konto as konto

BERLIN = ZoneInfo("Europe/Berlin")
TEST_TAGE = 30
TEST_TAGE_PARTNER = 60
PROVISION_ANTEIL = 0.30
PROVISION_MONATE = 12
PROVISION_WARTEN_TAGE = 14
AUSZAHLUNG_AB_CENT = 2500
UST_SATZ = 19

SCHEMA = """
CREATE TABLE IF NOT EXISTS partner (
  code TEXT PRIMARY KEY,             -- Grossbuchstaben/Ziffern, z. B. TEST60
  name TEXT NOT NULL,
  mail TEXT,
  aktiv INTEGER NOT NULL DEFAULT 1,
  gueltig_bis INTEGER,               -- ms, NULL = unbegrenzt
  max_einloesungen INTEGER,          -- NULL = unbegrenzt
  angelegt INTEGER NOT NULL          -- ms
);
CREATE TABLE IF NOT EXISTS partner_kunde (
  uid TEXT PRIMARY KEY,              -- ein Code je Kunde
  code TEXT NOT NULL,
  eingeloest INTEGER NOT NULL,       -- ms (Bestellung)
  stripe_abo TEXT
);
CREATE TABLE IF NOT EXISTS partner_abrechnung (
  code TEXT NOT NULL,
  monat TEXT NOT NULL,               -- JJJJ-MM (Abrechnungsmonat)
  provision_cent INTEGER NOT NULL,   -- neu provisionsfaehig im Monat abzueglich verrechneter Erstattungen
  auszahlung_cent INTEGER NOT NULL,
  uebertrag_cent INTEGER NOT NULL,
  erstellt INTEGER NOT NULL,
  PRIMARY KEY (code, monat)
);
CREATE TABLE IF NOT EXISTS partner_posten (
  rechnung TEXT PRIMARY KEY,         -- Stripe-Rechnung, einmal provisioniert
  code TEXT NOT NULL,
  monat TEXT NOT NULL,
  netto_cent INTEGER NOT NULL,
  provision_cent INTEGER NOT NULL,
  erstattet_cent INTEGER NOT NULL DEFAULT 0   -- spaeter verrechnete Erstattung (netto)
);
CREATE TABLE IF NOT EXISTS erstattung (
  abo TEXT PRIMARY KEY,              -- Stripe-Abo
  uid TEXT,
  betrag_cent INTEGER NOT NULL,
  monate INTEGER NOT NULL,
  faellig_ab INTEGER NOT NULL,       -- ms = Vertragsende
  erledigt INTEGER,                  -- ms
  refund TEXT
);
CREATE TABLE IF NOT EXISTS bestellung (
  uid TEXT NOT NULL,
  setup_intent TEXT PRIMARY KEY,
  tarif TEXT NOT NULL,
  code TEXT,
  status TEXT NOT NULL,              -- offen | abgebrochen | bestellt
  abo TEXT,
  erstellt INTEGER NOT NULL
);
"""


def verbinden():
    db = konto.verbinden()
    db.executescript(SCHEMA)
    return db


# --- Datum ----------------------------------------------------------------------

def monate_dazu(ts, n):
    """Unix-Sekunden + n Kalendermonate (UTC, Tag gekappt am Monatsende: 31.01. + 1 = 28./29.02.)."""
    d = datetime.fromtimestamp(int(ts), timezone.utc)
    m = d.month - 1 + n
    j, m = d.year + m // 12, m % 12 + 1
    tag = min(d.day, calendar.monthrange(j, m)[1])
    return int(d.replace(year=j, month=m, day=tag).timestamp())


def volle_monate(von, bis):
    """Anzahl voller Kalendermonate von 'von' bis 'bis' (Unix-Sekunden)."""
    n = 0
    while monate_dazu(von, n + 1) <= bis:
        n += 1
    return n


def datum_de(ts):
    return datetime.fromtimestamp(int(ts), BERLIN).strftime("%d.%m.%Y")


def datum_en(ts):
    d = datetime.fromtimestamp(int(ts), BERLIN)
    return "%s %d, %d" % (d.strftime("%B"), d.day, d.year)


def euro(cent):
    return ("%.2f" % (cent / 100)).replace(".", ",") + " €"


# --- Texte (Premium-Dialog, Bestellseite, Mails) ------------------------------------

def bedingung_text(tarif, erste_abbuchung_ts, test_tage=TEST_TAGE, sprache="de"):
    """Satz unter den Preisen bzw. auf der Bestellseite (Block B). Ohne Testphase (schon genutzt) ohne den ersten Satz."""
    d = datum_de(erste_abbuchung_ts) if sprache == "de" else datum_en(erste_abbuchung_ts)
    if sprache == "de":
        start = ("Die ersten %d Tage sind kostenlos. " % test_tage) if test_tage else ""
        if tarif == "monatlich":
            return start + ("Danach " if test_tage else "") + "4,99 € im Monat, erste Abbuchung am %s. Das Abo verlängert sich monatlich, bis du kündigst. " \
                "Kündigen geht jederzeit%s." % (d, ", auch in der Testphase" if test_tage else "")
        return start + ("Danach " if test_tage else "") + "39,99 € für das erste Jahr, erste Abbuchung am %s. Danach läuft das Abo unbefristet weiter und ist " \
            "jederzeit mit einem Monat Frist kündbar; zu viel Gezahltes erstatten wir anteilig." % d
    start = ("The first %d days are free. " % test_tage) if test_tage else ""
    if tarif == "monatlich":
        return start + ("Then " if test_tage else "") + "€4.99 per month, first charge on %s. The subscription renews monthly until you cancel. " \
            "You can cancel at any time%s." % (d, ", including during the trial" if test_tage else "")
    return start + ("Then " if test_tage else "") + "€39.99 for the first year, first charge on %s. After that the subscription continues indefinitely and " \
        "can be cancelled at any time with one month's notice; we refund any overpayment pro rata." % d


# --- Kuendigung und Erstattung (Block D) -----------------------------------------------

def kuendigung_planen(abo, jetzt, betrag_cent=None):
    """Wirkung einer Kuendigung, die jetzt (Unix-Sekunden, bei Test Clocks die Uhrzeit der Uhr) eingeht.
    abo: Stripe-Abonnement (dict). Rueckgabe: {ende, art, monate, erstattung_cent, zum_periodenende}.
    art: test | monat | jahr_erste | jahr_erste_spaet | jahr_unbefristet."""
    pos = ((abo.get("items") or {}).get("data") or [{}])[0]
    preis = pos.get("price") or {}
    intervall = (preis.get("recurring") or {}).get("interval") or ("year" if "year" in str(preis.get("lookup_key")) else "month")
    p_ende = abo.get("current_period_end") or pos.get("current_period_end")
    p_start = abo.get("current_period_start") or pos.get("current_period_start")
    betrag = betrag_cent if betrag_cent is not None else (preis.get("unit_amount") or 0)
    if abo.get("status") == "trialing" and abo.get("trial_end"):
        return {"ende": int(abo["trial_end"]), "art": "test", "monate": 0, "erstattung_cent": 0, "zum_periodenende": True}
    if intervall != "year":
        return {"ende": int(p_ende), "art": "monat", "monate": 0, "erstattung_cent": 0, "zum_periodenende": True}
    beginn = int(abo.get("trial_end") or abo.get("start_date") or p_start)   # Beginn der ersten Laufzeit
    erste_ende = monate_dazu(beginn, 12)
    frist = monate_dazu(jetzt, 1)
    if int(p_ende) <= erste_ende + 86400:   # noch in der ersten Laufzeit
        if frist <= int(p_ende):
            return {"ende": int(p_ende), "art": "jahr_erste", "monate": 0, "erstattung_cent": 0, "zum_periodenende": True}
        # zu spaet fuer das Ende der ersten Laufzeit: Verlaengerung (39,99 fuer 12 Monate), Vertrag endet 1 Monat nach Eingang
        naechstes_ende = monate_dazu(int(p_ende), 12)
        n = volle_monate(frist, naechstes_ende)
        return {"ende": frist, "art": "jahr_erste_spaet", "monate": n, "erstattung_cent": round(n * betrag / 12), "zum_periodenende": False}
    ende = min(frist, int(p_ende))
    n = volle_monate(ende, int(p_ende))
    return {"ende": ende, "art": "jahr_unbefristet", "monate": n, "erstattung_cent": round(n * betrag / 12),
            "zum_periodenende": ende == int(p_ende)}


def erstattung_vormerken(abo_id, uid, betrag_cent, monate, ende_ts):
    if betrag_cent <= 0:
        return
    with verbinden() as db:
        db.execute("INSERT OR REPLACE INTO erstattung (abo, uid, betrag_cent, monate, faellig_ab, erledigt, refund) VALUES (?,?,?,?,?,NULL,NULL)",
                   (abo_id, uid, betrag_cent, monate, int(ende_ts) * 1000))


def erstattungen_faellig(jetzt_ms=None):
    with verbinden() as db:
        return [dict(r) for r in db.execute("SELECT * FROM erstattung WHERE erledigt IS NULL AND faellig_ab <= ?", (jetzt_ms or konto.jetzt_ms(),))]


def erstattung_offen(abo_id):
    with verbinden() as db:
        r = db.execute("SELECT * FROM erstattung WHERE abo=?", (abo_id,)).fetchone()
    return dict(r) if r else None


def erstattung_erledigt(abo_id, refund_id):
    with verbinden() as db:
        db.execute("UPDATE erstattung SET erledigt=?, refund=? WHERE abo=?", (konto.jetzt_ms(), refund_id, abo_id))


# --- Testphase einmal je Person (Konto, E-Mail, Zahlungsmittel) ---------------------------

def _merkmal(art, wert):
    return hashlib.sha256(("investtimer-test:%s:%s" % (art, str(wert).strip().lower())).encode()).hexdigest()


def test_erlaubt(uid, email=None, fingerprint=None):
    if konto.test_schon_genutzt(uid, email):
        return False
    if fingerprint:
        with verbinden() as db:
            if db.execute("SELECT 1 FROM test_marker WHERE merkmal=?", (_merkmal("karte", fingerprint),)).fetchone():
                return False
    return True


def test_merken(email=None, fingerprint=None):
    if email:
        konto.test_merken(email)
    if fingerprint:
        with verbinden() as db:
            db.execute("INSERT OR IGNORE INTO test_marker VALUES (?,?)", (_merkmal("karte", fingerprint), int(time.time())))


def test_vergessen(email=None, fingerprint=None):
    """Nur fuer Testkonten (Testwerkzeug 'Testkonto zuruecksetzen')."""
    with verbinden() as db:
        if email:
            db.execute("DELETE FROM test_marker WHERE merkmal=?", (konto._merkmal(email),))
        if fingerprint:
            db.execute("DELETE FROM test_marker WHERE merkmal=?", (_merkmal("karte", fingerprint),))


# --- Partner (Block F) ----------------------------------------------------------------

CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9-]{2,23}$")


def code_norm(code):
    return re.sub(r"\s+", "", str(code or "")).upper()


def partner_anlegen(code, name, mail=None, gueltig_bis_ms=None, max_einloesungen=None):
    code = code_norm(code)
    if not CODE_RE.match(code):
        raise ValueError("Code: 3-24 Zeichen, A-Z, 0-9, Bindestrich")
    with verbinden() as db:
        db.execute("INSERT INTO partner (code, name, mail, aktiv, gueltig_bis, max_einloesungen, angelegt) VALUES (?,?,?,1,?,?,?)",
                   (code, name, mail, gueltig_bis_ms, max_einloesungen, konto.jetzt_ms()))
    return code


def partner_setzen(code, **felder):
    erlaubt = {"name", "mail", "aktiv", "gueltig_bis", "max_einloesungen"}
    teile = {k: v for k, v in felder.items() if k in erlaubt}
    if not teile:
        return
    with verbinden() as db:
        db.execute("UPDATE partner SET %s WHERE code=?" % ",".join(k + "=?" for k in teile), list(teile.values()) + [code_norm(code)])


def partner_liste():
    with verbinden() as db:
        return [dict(r, einloesungen=db.execute("SELECT COUNT(*) FROM partner_kunde WHERE code=?", (r["code"],)).fetchone()[0])
                for r in db.execute("SELECT * FROM partner ORDER BY code")]


def code_pruefen(code, jetzt_ms=None):
    """Rueckgabe (gueltig, grund): grund in ok | leer | unbekannt | inaktiv | abgelaufen | ausgeschoepft."""
    code = code_norm(code)
    if not code:
        return False, "leer"
    jetzt_ms = jetzt_ms or konto.jetzt_ms()
    with verbinden() as db:
        p = db.execute("SELECT * FROM partner WHERE code=?", (code,)).fetchone()
        if not p:
            return False, "unbekannt"
        if not p["aktiv"]:
            return False, "inaktiv"
        if p["gueltig_bis"] and p["gueltig_bis"] < jetzt_ms:
            return False, "abgelaufen"
        if p["max_einloesungen"] is not None:
            n = db.execute("SELECT COUNT(*) FROM partner_kunde WHERE code=?", (code,)).fetchone()[0]
            if n >= p["max_einloesungen"]:
                return False, "ausgeschoepft"
    return True, "ok"


def partner_kunde_code(uid):
    with verbinden() as db:
        r = db.execute("SELECT code FROM partner_kunde WHERE uid=?", (uid,)).fetchone()
    return r[0] if r else None


def partner_kunde_setzen(uid, code, abo_id=None):
    """Ein Code je Kunde: ein schon gespeicherter Code bleibt."""
    with verbinden() as db:
        db.execute("INSERT OR IGNORE INTO partner_kunde (uid, code, eingeloest, stripe_abo) VALUES (?,?,?,?)",
                   (uid, code_norm(code), konto.jetzt_ms(), abo_id))
        if abo_id:
            db.execute("UPDATE partner_kunde SET stripe_abo=? WHERE uid=? AND stripe_abo IS NULL", (abo_id, uid))


def netto_cent(brutto_cent, steuer_cent=None, kleinunternehmer=False, ust=UST_SATZ):
    """Nettoumsatz: Kleinunternehmer = brutto (keine USt); sonst brutto minus ausgewiesene Steuer, ohne Ausweis Preis inkl. USt."""
    if kleinunternehmer:
        return int(brutto_cent)
    if steuer_cent:
        return int(brutto_cent) - int(steuer_cent)
    return int(round(brutto_cent * 100 / (100 + ust)))


def provision_monat(rechnungen, monat, kleinunternehmer=False, ust=UST_SATZ):
    """Provisionsfaehige Posten fuer einen Abrechnungsmonat (JJJJ-MM).
    rechnungen: [{id, code, bezahlt (s), brutto_cent, steuer_cent, erstattet_cent, erstattet_am (s|None), kunde_start (s)}]
    - nur Rechnungen in den ersten 12 Monaten ab kunde_start,
    - provisionsfaehig am Tag bezahlt + 14 Tage, wenn bis dahin nichts erstattet wurde; zaehlt im Monat dieses Tages,
    - spaetere Erstattungen (nach der Provisionierung) werden im Monat der Erstattung abgezogen (anteilig).
    Rueckgabe: (neue Posten, Verrechnungen) mit provision_cent je Eintrag."""
    neu, verrechnet = [], []
    for r in rechnungen:
        if not r.get("brutto_cent") or r["bezahlt"] >= monate_dazu(r["kunde_start"], PROVISION_MONATE):
            continue
        ab = r["bezahlt"] + PROVISION_WARTEN_TAGE * 86400
        ab_monat = datetime.fromtimestamp(ab, timezone.utc).strftime("%Y-%m")
        erst_am = r.get("erstattet_am")
        if erst_am and erst_am <= ab:
            continue  # vor der Provisionsfaehigkeit erstattet/widerrufen: keine Provision
        netto = netto_cent(r["brutto_cent"], r.get("steuer_cent"), kleinunternehmer, ust)
        if ab_monat == monat:
            neu.append(dict(r, netto_cent=netto, provision_cent=int(round(netto * PROVISION_ANTEIL))))
        if erst_am and erst_am > ab and datetime.fromtimestamp(erst_am, timezone.utc).strftime("%Y-%m") == monat and r.get("erstattet_cent"):
            anteil = r["erstattet_cent"] / r["brutto_cent"]
            e_netto = int(round(netto * anteil))
            verrechnet.append(dict(r, netto_cent=-e_netto, provision_cent=-int(round(e_netto * PROVISION_ANTEIL))))
    return neu, verrechnet


def auszahlung(uebertrag_vorher_cent, provision_cent):
    """(auszahlung, neuer Uebertrag): ab 25 € Guthaben wird ausgezahlt, sonst uebertragen (auch negative Salden)."""
    summe = uebertrag_vorher_cent + provision_cent
    if summe >= AUSZAHLUNG_AB_CENT:
        return summe, 0
    return 0, summe


def uebertrag_vorher(code, monat):
    with verbinden() as db:
        r = db.execute("SELECT uebertrag_cent FROM partner_abrechnung WHERE code=? AND monat<? ORDER BY monat DESC LIMIT 1",
                       (code_norm(code), monat)).fetchone()
    return r[0] if r else 0
