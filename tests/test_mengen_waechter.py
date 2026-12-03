"""Tests Mengenwaechter (Folgeauftrag 03.12.2026, 3a/3c): Grenzen aus Tarif, 70-%-Meldung einmal je Periode, Tarifwechsel."""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "deploy"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "volafly-api"))
import mengen_waechter as mw  # noqa: E402

JETZT = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)


def messung(tag=10, monat=100, mau=5, db=20, auth=3, eur=1.0):
    return {"resend": {"tag": tag, "monat": monat, "authStundeMax24h": auth}, "supabase": {"mau": mau, "dbMb": db, "authLimit": None},
            "anthropicEur": eur, "server": {"ramFreiMb": 3000, "ramGesamtMb": 4000, "last15": 0.2, "kerne": 1, "platteFreiGb": 30, "platteGesamtGb": 50}}


class WaechterTest(unittest.TestCase):
    def test_startwerte_free(self):
        t = mw.tarife_bilden({}, "free", "free", "50")
        g = mw.grenzen(t)
        self.assertEqual((g["resend_tag"], g["resend_monat"], g["supabase_mau"], g["supabase_db_mb"], g["auth_mails_stunde"], g["anthropic_monat_eur"]),
                         (100, 3000, 50000, 500, 30, 50.0))

    def test_bezahlt_und_pro(self):
        t = mw.tarife_bilden({"resendBezahltMonat": 100000}, "bezahlt", "pro", "50")
        g = mw.grenzen(t)
        self.assertEqual((g["resend_tag"], g["resend_monat"], g["supabase_mau"], g["supabase_db_mb"], g["auth_mails_stunde"]), (0, 100000, 100000, 8192, 300))

    def test_70_prozent_einmal_je_periode(self):
        t = mw.tarife_bilden({}, "free", "free", "50")
        w = mw.werte_bilden(messung(tag=70, monat=100), t)
        f, g = mw.faellige_warnungen(w, {}, JETZT)
        self.assertEqual([x["schluessel"] for x in f], ["resend_tag"])
        f2, _ = mw.faellige_warnungen(w, g, JETZT)
        self.assertEqual(f2, [])
        f3, _ = mw.faellige_warnungen(w, g, datetime(2026, 12, 4, 1, tzinfo=timezone.utc))
        self.assertEqual(len(f3), 1, "naechster Tag wieder")

    def test_69_prozent_keine_meldung(self):
        t = mw.tarife_bilden({}, "free", "free", "50")
        f, _ = mw.faellige_warnungen(mw.werte_bilden(messung(tag=69, eur=34.9, db=349), t), {}, JETZT)
        self.assertEqual(f, [])

    def test_auth_limit_aus_konfiguration(self):
        t = mw.tarife_bilden({}, "free", "free", "50")
        m = messung(auth=22)
        m["supabase"]["authLimit"] = 30
        w = {x["schluessel"]: x for x in mw.werte_bilden(m, t)}
        self.assertAlmostEqual(w["auth_stunde"]["anteil"], 0.733, places=3)

    def test_server_werte(self):
        t = mw.tarife_bilden({}, "free", "free", "50")
        m = messung()
        m["server"].update(ramFreiMb=1000, last15=0.8)
        w = {x["schluessel"]: x for x in mw.werte_bilden(m, t)}
        self.assertEqual(w["ram"]["anteil"], 0.75)
        self.assertEqual(w["last"]["anteil"], 0.8)

    def test_uebergaenge(self):
        alt = mw.tarife_bilden({}, "free", "free", "50")
        neu = mw.tarife_bilden(alt, "bezahlt", "pro", "50")
        self.assertEqual(mw.uebergaenge(alt, neu), [("resend", "free", "bezahlt"), ("supabase", "free", "pro")])
        self.assertEqual(mw.uebergaenge(neu, mw.tarife_bilden(neu, "bezahlt", "pro", "50")), [])

    def test_ueberschreibung_anthropic(self):
        t = mw.tarife_bilden({"anthropicMonatEur": 120}, "free", "free", "50")
        self.assertEqual(mw.grenzen(t)["anthropic_monat_eur"], 120.0)

    def test_fehlender_wert_ohne_anteil(self):
        t = mw.tarife_bilden({}, "free", "free", "50")
        m = messung()
        m["anthropicEur"] = None
        w = {x["schluessel"]: x for x in mw.werte_bilden(m, t)}
        self.assertIsNone(w["anthropic"]["anteil"])


if __name__ == "__main__":
    unittest.main()
