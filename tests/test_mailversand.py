"""Tests Mailversand mit Warteschlange und Kontingent (Folgeauftrag 03.12.2026, 3b). Ohne Netz: senden wird ersetzt."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "volafly-api"))


class MailversandTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.environ["IT_MAIL_DB"] = self.dir + "/m.db"
        os.environ["IT_TARIFE_DATEI"] = self.dir + "/tarife.json"
        import investtimer_mailversand as m
        m.DB, m.TARIFE, m.ABSTAND_S = os.environ["IT_MAIL_DB"], os.environ["IT_TARIFE_DATEI"], 0
        self.m = m
        self.gesendet = []

    def senden(self, daten):
        self.gesendet.append(daten)
        return True, 200, "id%d" % len(self.gesendet)

    def kopf(self, tag, monat=100):
        self.m.quote_merken({"X-Resend-Daily-Quota": str(tag), "X-Resend-Monthly-Quota": str(monat)})

    def test_standard_free(self):
        k = self.m.kontingent()
        self.assertEqual((k["tagGrenze"], k["monatGrenze"], k["plan"]), (100, 3000, "free"))

    def test_tarif_aus_datei(self):
        Path(self.m.TARIFE).write_text(json.dumps({"resend": {"plan": "pro", "tag": 0, "monat": 50000}}))
        k = self.m.kontingent()
        self.assertEqual((k["plan"], k["monatGrenze"]), ("pro", 50000))
        self.kopf(500, 1000)
        self.assertTrue(self.m.alarm_mail_erlaubt())  # Tag 0 = keine Tagesgrenze

    def test_schlange_reihenfolge_alarm_vor_betrieb(self):
        self.m.einreihen({"subject": "b1"}, "betrieb")
        self.m.einreihen({"subject": "a1"}, "alarm")
        self.m.einreihen({"subject": "a2"}, "alarm")
        e = self.m.abarbeiten(senden=self.senden)
        self.assertEqual([d["subject"] for d in self.gesendet], ["a1", "a2", "b1"])
        self.assertEqual((e["gesendet"], e["wartend"], e["gebremst"]), (3, 0, False))

    def test_reserve_bremst_alarme_und_meldet_einmal(self):
        self.kopf(80)  # 80 von 100: Reserve 20 % erreicht
        self.assertFalse(self.m.alarm_mail_erlaubt())
        self.m.einreihen({"subject": "a1", "to": ["x@y.de"]}, "alarm")
        e = self.m.abarbeiten(senden=self.senden)
        self.assertTrue(e["gebremst"])
        self.assertEqual(e["wartend"], 1)
        self.assertEqual(len(self.gesendet), 1)
        self.assertIn("fast erreicht", self.gesendet[0]["subject"])
        self.m.abarbeiten(senden=self.senden)
        self.assertEqual(len(self.gesendet), 1, "Hinweis an Michel nur einmal am Tag")

    def test_zaehlt_eigene_sendungen_seit_kopf(self):
        self.kopf(75)
        self.m.einreihen({"subject": "a1"}, "alarm")
        self.m.einreihen({"subject": "a2"}, "alarm")
        self.m.einreihen({"subject": "a3"}, "alarm")
        self.m.einreihen({"subject": "a4"}, "alarm")
        self.m.einreihen({"subject": "a5"}, "alarm")
        self.m.einreihen({"subject": "a6"}, "alarm")
        e = self.m.abarbeiten(senden=self.senden)
        # 75 + 5 = 80 -> danach gebremst, eine Mail wartet; zusaetzlich der Hinweis
        self.assertEqual(e["gesendet"], 5)
        self.assertEqual(e["wartend"], 1)
        self.assertEqual(self.m.kontingent()["tag"], 80)

    def test_abgelaufen_wird_verworfen(self):
        i = self.m.einreihen({"subject": "alt"}, "alarm")
        db = self.m._verbinden()
        db.execute("UPDATE schlange SET angelegt=? WHERE id=?", (time.time() - 25 * 3600, i))
        db.commit(); db.close()
        e = self.m.abarbeiten(senden=self.senden)
        self.assertEqual((e["verworfen"], len(self.gesendet)), (1, 0))

    def test_dauerhaft_abgelehnt(self):
        self.m.einreihen({"subject": "x"}, "alarm")
        e = self.m.abarbeiten(senden=lambda d: (False, 422, None))
        self.assertEqual((e["gesendet"], e["wartend"]), (0, 0))

    def test_voruebergehend_bleibt(self):
        self.m.einreihen({"subject": "x"}, "alarm")
        e = self.m.abarbeiten(senden=lambda d: (None, 0, None))
        self.assertEqual(e["wartend"], 1)

    def test_kopf_von_gestern_zaehlt_nicht(self):
        db = self.m._verbinden()
        self.m._stand_setzen(db, "resend_kopf", {"tag": 99, "monat": 99, "utcTag": "2000-01-01"})
        db.commit(); db.close()
        self.assertEqual(self.m.kontingent()["tag"], 0)
        self.assertTrue(self.m.alarm_mail_erlaubt())


if __name__ == "__main__":
    unittest.main()
