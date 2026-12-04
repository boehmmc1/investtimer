#!/usr/bin/env python3
"""Tests fuer deploy/zeitgrenze.py (Abbruchregel E-21): Zeitgrenze, Haenger am Log, Kindprozesse, Stundensperre, Buendelung."""
import importlib.util
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HIER = Path(__file__).resolve().parent.parent


def laden(ordner):
    os.environ["IT_ABBRUCH_DIR"] = ordner
    spec = importlib.util.spec_from_file_location("zeitgrenze", HIER / "deploy" / "zeitgrenze.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Zeitgrenze(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.z = laden(self.d)
        self.mails = []
        self.sender = lambda b, t: (self.mails.append((b, t)) or True, "id-%d" % len(self.mails))

    def test_normal_rueckgabe_durchgereicht(self):
        self.assertEqual(self.z.ausfuehren(["sh", "-c", "echo hallo; exit 3"], "normal", "test", 10, sender=self.sender), 3)
        self.assertEqual(self.mails, [])

    def test_zeitgrenze_bricht_ab_und_toetet_kinder(self):
        marker = "zg-test-%d" % os.getpid()
        t0 = time.time()
        rc = self.z.ausfuehren(["bash", "-c", "sleep 3017 & echo %s; while true; do echo tick; sleep 0.2; done" % marker], "Grenze", "test", 2,
                               sender=self.sender)
        self.assertEqual(rc, 124)
        self.assertLess(time.time() - t0, 20)
        time.sleep(0.5)
        self.assertNotEqual(subprocess.run(["pgrep", "-f", "^sleep 3017$"], capture_output=True).returncode, 0, "Kindprozess muss mit beendet sein")
        self.assertEqual(len(self.mails), 1)
        b, t = self.mails[0]
        self.assertEqual(b, "[ABBRUCH] P2 test: Grenze")
        self.assertIn("Letzte 20 Logzeilen", t)
        self.assertIn("tick", t)
        self.assertIn("Erwartete Dauer", t)

    def test_enkel_mit_eigener_sitzung_wird_beendet(self):
        rc = self.z.ausfuehren(["bash", "-c", "setsid sleep 3019 & while true; do echo tick; sleep 0.2; done"], "Sitzung", "test", 2,
                               sender=self.sender)
        self.assertEqual(rc, 124)
        time.sleep(0.5)
        self.assertNotEqual(subprocess.run(["pgrep", "-f", "^sleep 3019$"], capture_output=True).returncode, 0,
                            "Enkel mit eigener Sitzung (setsid) muss mit beendet sein")

    def test_haenger_am_stillen_log(self):
        log = Path(self.d) / "lauf.log"
        log.write_text("start\n")
        rc = self.z.ausfuehren(["sleep", "60"], "Haenger", "live", 100, still=2, log=str(log), sender=self.sender)
        self.assertEqual(rc, 124)
        self.assertTrue(self.mails[0][0].startswith("[ABBRUCH] P1 live: Haenger"))
        self.assertIn("unveraendert", self.mails[0][1])

    def test_nach_abbruch_laeuft_mit_grund(self):
        ziel = Path(self.d) / "nach.txt"
        rc = self.z.ausfuehren(["sleep", "60"], "Nachlauf", "test", 1, sender=self.sender,
                               nach_abbruch='echo "$ZEITGRENZE_GRUND" > %s' % ziel)
        self.assertEqual(rc, 124)
        self.assertIn("Zeitgrenze", ziel.read_text())

    def test_stundensperre_und_buendeln(self):
        z = self.z
        z.melden("A", "test", "g", "1 s", 5, ["x"], "u", "w", "/tmp", sender=self.sender)
        self.assertEqual(len(self.mails), 1)
        z.melden("A", "test", "g", "1 s", 5, ["y"], "u", "w", "/tmp", sender=self.sender)
        self.assertEqual(len(self.mails), 1, "gleicher Schritt in der Sperrstunde: keine zweite Mail")
        z.melden("B", "live", "g", "1 s", 5, ["z"], "u", "w", "/tmp", sender=self.sender)
        self.assertEqual(len(self.mails), 2)
        self.assertEqual(self.mails[1][0], "[ABBRUCH] P1 live: B (+1 weitere)")
        self.assertIn("P2 test: A", self.mails[1][1])
        self.assertEqual(z._stand()["offen"], [])

    def test_senden_nach_sperre(self):
        z = self.z
        z.melden("A", "test", "g", "1 s", 5, [], "u", "w", "/tmp", sender=self.sender)
        z.melden("A", "test", "g", "1 s", 5, [], "u", "w", "/tmp", sender=self.sender)
        self.assertIsNone(z.senden(sender=self.sender))
        self.assertTrue(z.senden(jetzt=time.time() + 3700, sender=self.sender)["ok"])
        self.assertEqual(len(self.mails), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
