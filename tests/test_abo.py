"""Unit-Tests Abo-Regeln, Partner, Testphase (Gesamtauftrag 02.12.2026, Block I). Aufruf: python3 -m unittest tests/test_abo.py"""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

TMP = tempfile.mkdtemp()
os.environ["INVESTTIMER_KONTO_DB"] = os.path.join(TMP, "konto.db")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "volafly-api"))
import investtimer_konto as konto  # noqa: E402
import investtimer_abo as abo  # noqa: E402


def ts(s):
    return int(datetime.fromisoformat(s).replace(tzinfo=timezone.utc).timestamp())


def jahresabo(start, p_start, p_ende, status="active", trial_end=None):
    return {"id": "sub_j", "status": status, "start_date": ts(start), "trial_end": ts(trial_end) if trial_end else None,
            "current_period_start": ts(p_start), "current_period_end": ts(p_ende),
            "items": {"data": [{"price": {"unit_amount": 3999, "recurring": {"interval": "year"}, "lookup_key": "investtimer_premium_yearly"}}]}}


class Datum(unittest.TestCase):
    def test_monate_dazu_monatsende(self):
        self.assertEqual(abo.monate_dazu(ts("2026-01-31T10:00:00"), 1), ts("2026-02-28T10:00:00"))
        self.assertEqual(abo.monate_dazu(ts("2027-12-15T00:00:00"), 2), ts("2028-02-15T00:00:00"))
        self.assertEqual(abo.monate_dazu(ts("2028-02-29T00:00:00"), 12), ts("2029-02-28T00:00:00"))

    def test_volle_monate(self):
        self.assertEqual(abo.volle_monate(ts("2027-03-10T00:00:00"), ts("2028-01-09T00:00:00")), 9)
        self.assertEqual(abo.volle_monate(ts("2027-03-10T00:00:00"), ts("2028-01-10T00:00:00")), 10)
        self.assertEqual(abo.volle_monate(ts("2027-03-10T00:00:00"), ts("2027-03-20T00:00:00")), 0)

    def test_datumstexte(self):
        t = ts("2027-01-01T12:00:00")
        self.assertEqual(abo.datum_de(t), "01.01.2027")
        self.assertEqual(abo.datum_en(t), "January 1, 2027")
        self.assertEqual(abo.euro(3999), "39,99 €")

    def test_bedingungstexte(self):
        t = ts("2027-01-01T12:00:00")
        m = abo.bedingung_text("monatlich", t, 30)
        self.assertEqual(m, "Die ersten 30 Tage sind kostenlos. Danach 4,99 € im Monat, erste Abbuchung am 01.01.2027. Das Abo verlängert sich "
                            "monatlich, bis du kündigst. Kündigen geht jederzeit, auch in der Testphase.")
        j = abo.bedingung_text("jaehrlich", t, 30)
        self.assertEqual(j, "Die ersten 30 Tage sind kostenlos. Danach 39,99 € für das erste Jahr, erste Abbuchung am 01.01.2027. Danach läuft "
                            "das Abo unbefristet weiter und ist jederzeit mit einem Monat Frist kündbar; zu viel Gezahltes erstatten wir anteilig.")
        self.assertIn("first 60 days are free", abo.bedingung_text("monatlich", t, 60, "en"))
        self.assertNotIn("kostenlos", abo.bedingung_text("monatlich", t, 0))


class Kuendigung(unittest.TestCase):
    def test_testphase(self):
        a = {"status": "trialing", "trial_end": ts("2027-01-31T00:00:00"), "items": {"data": [{"price": {"recurring": {"interval": "year"}}}]}}
        p = abo.kuendigung_planen(a, ts("2027-01-10T00:00:00"))
        self.assertEqual((p["art"], p["ende"], p["erstattung_cent"], p["zum_periodenende"]), ("test", ts("2027-01-31T00:00:00"), 0, True))

    def test_monat(self):
        a = {"status": "active", "current_period_end": ts("2027-02-15T00:00:00"),
             "items": {"data": [{"price": {"unit_amount": 499, "recurring": {"interval": "month"}}}]}}
        p = abo.kuendigung_planen(a, ts("2027-02-14T23:00:00"))
        self.assertEqual((p["art"], p["ende"], p["erstattung_cent"]), ("monat", ts("2027-02-15T00:00:00"), 0))

    def test_jahr_erste_laufzeit_rechtzeitig(self):
        a = jahresabo("2027-01-01", "2027-01-31", "2028-01-31", trial_end="2027-01-31")
        p = abo.kuendigung_planen(a, ts("2027-12-30T00:00:00"))  # 1 Monat + 1 Tag vor Ende
        self.assertEqual((p["art"], p["ende"], p["erstattung_cent"]), ("jahr_erste", ts("2028-01-31T00:00:00"), 0))

    def test_jahr_erste_laufzeit_zu_spaet(self):
        a = jahresabo("2027-01-01", "2027-01-31", "2028-01-31", trial_end="2027-01-31")
        p = abo.kuendigung_planen(a, ts("2028-01-10T00:00:00"))  # weniger als 1 Monat vor Ende: Verlaengerung, Ende 10.02.2028
        self.assertEqual((p["art"], p["ende"]), ("jahr_erste_spaet", ts("2028-02-10T00:00:00")))
        self.assertEqual(p["monate"], 11)  # 10.02.2028 bis 31.01.2029: 11 volle Monate
        self.assertEqual(p["erstattung_cent"], round(11 * 3999 / 12))
        self.assertFalse(p["zum_periodenende"])

    def test_jahr_unbefristet(self):
        a = jahresabo("2027-01-01", "2028-01-31", "2029-01-31", trial_end="2027-01-31")
        p = abo.kuendigung_planen(a, ts("2028-05-20T00:00:00"))
        self.assertEqual((p["art"], p["ende"], p["monate"]), ("jahr_unbefristet", ts("2028-06-20T00:00:00"), 7))
        self.assertEqual(p["erstattung_cent"], 2333)  # 7/12 von 39,99 = 23,33 €

    def test_jahr_unbefristet_letzter_monat(self):
        a = jahresabo("2027-01-01", "2028-01-31", "2029-01-31", trial_end="2027-01-31")
        p = abo.kuendigung_planen(a, ts("2029-01-15T00:00:00"))
        self.assertEqual((p["ende"], p["erstattung_cent"], p["zum_periodenende"]), (ts("2029-01-31T00:00:00"), 0, True))


class Testphase(unittest.TestCase):
    def test_einmal_je_person(self):
        self.assertTrue(abo.test_erlaubt("u1", "a@b.de", "fp1"))
        abo.test_merken("a@b.de", "fp1")
        self.assertFalse(abo.test_erlaubt("u2", "a@b.de", None))   # gleiche Mail, neues Konto
        self.assertFalse(abo.test_erlaubt("u3", "c@d.de", "fp1"))  # gleiche Karte, andere Mail
        self.assertTrue(abo.test_erlaubt("u4", "e@f.de", "fp2"))
        abo.test_vergessen(email="a@b.de", fingerprint="fp1")
        self.assertTrue(abo.test_erlaubt("u5", "a@b.de", "fp1"))

    def test_konto_mit_genutzter_testphase(self):
        with konto.verbinden() as db:
            konto._speichern(db, "u9", {"status": "abgelaufen", "test_genutzt": True}, konto.jetzt_ms())
        self.assertFalse(abo.test_erlaubt("u9", "neu@x.de", "fpneu"))


class Partner(unittest.TestCase):
    def test_codes(self):
        abo.partner_anlegen("test60", "Test")
        self.assertEqual(abo.code_pruefen(" test60 "), (True, "ok"))
        self.assertEqual(abo.code_pruefen("NIX"), (False, "unbekannt"))
        self.assertEqual(abo.code_pruefen(""), (False, "leer"))
        abo.partner_anlegen("ALT1", "Alt", gueltig_bis_ms=1000)
        self.assertEqual(abo.code_pruefen("ALT1"), (False, "abgelaufen"))
        abo.partner_anlegen("AUS1", "Aus")
        abo.partner_setzen("AUS1", aktiv=0)
        self.assertEqual(abo.code_pruefen("AUS1"), (False, "inaktiv"))
        abo.partner_anlegen("MAX1", "Max", max_einloesungen=1)
        abo.partner_kunde_setzen("k1", "MAX1")
        self.assertEqual(abo.code_pruefen("MAX1"), (False, "ausgeschoepft"))
        with self.assertRaises(ValueError):
            abo.partner_anlegen("x", "zu kurz")

    def test_ein_code_je_kunde(self):
        abo.partner_anlegen("EINS", "E")
        abo.partner_anlegen("ZWEI", "Z")
        abo.partner_kunde_setzen("kx", "EINS")
        abo.partner_kunde_setzen("kx", "ZWEI")
        self.assertEqual(abo.partner_kunde_code("kx"), "EINS")


class Provision(unittest.TestCase):
    def test_netto(self):
        self.assertEqual(abo.netto_cent(3999), 3361)
        self.assertEqual(abo.netto_cent(3999, kleinunternehmer=True), 3999)
        self.assertEqual(abo.netto_cent(3999, steuer_cent=639), 3360)

    def test_monat(self):
        start = ts("2027-01-01T00:00:00")
        r = [
            {"id": "in1", "code": "TEST60", "bezahlt": ts("2027-03-02T00:00:00"), "brutto_cent": 499, "kunde_start": start},  # ab 16.03. -> März
            {"id": "in2", "code": "TEST60", "bezahlt": ts("2027-03-25T00:00:00"), "brutto_cent": 499, "kunde_start": start},  # ab 08.04. -> April
            {"id": "in3", "code": "TEST60", "bezahlt": ts("2027-03-03T00:00:00"), "brutto_cent": 499, "kunde_start": start,
             "erstattet_cent": 499, "erstattet_am": ts("2027-03-10T00:00:00")},  # vor Provisionsfaehigkeit erstattet
            {"id": "in4", "code": "TEST60", "bezahlt": ts("2028-01-05T00:00:00"), "brutto_cent": 499, "kunde_start": start},  # nach 12 Monaten
        ]
        neu, verr = abo.provision_monat(r, "2027-03")
        self.assertEqual([x["id"] for x in neu], ["in1"])
        self.assertEqual(neu[0]["netto_cent"], 419)
        self.assertEqual(neu[0]["provision_cent"], 126)
        neu4, _ = abo.provision_monat(r, "2027-04")
        self.assertEqual([x["id"] for x in neu4], ["in2"])
        self.assertEqual(abo.provision_monat(r, "2028-01")[0], [])
        k, _ = abo.provision_monat(r, "2027-03", kleinunternehmer=True)
        self.assertEqual(k[0]["provision_cent"], 150)

    def test_spaetere_erstattung_verrechnet(self):
        start = ts("2027-01-01T00:00:00")
        r = [{"id": "in5", "code": "C", "bezahlt": ts("2027-02-01T00:00:00"), "brutto_cent": 3999, "kunde_start": start,
              "erstattet_cent": 3999, "erstattet_am": ts("2027-04-02T00:00:00")}]
        neu, _ = abo.provision_monat(r, "2027-02", kleinunternehmer=True)
        self.assertEqual(neu[0]["provision_cent"], 1200)
        _, verr = abo.provision_monat(r, "2027-04", kleinunternehmer=True)
        self.assertEqual(verr[0]["provision_cent"], -1200)

    def test_auszahlung_ab_25(self):
        self.assertEqual(abo.auszahlung(0, 1200), (0, 1200))
        self.assertEqual(abo.auszahlung(1200, 1300), (2500, 0))
        self.assertEqual(abo.auszahlung(-500, 1200), (0, 700))


if __name__ == "__main__":
    unittest.main()
