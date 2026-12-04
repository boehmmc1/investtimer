"""Testanleitung und Zuruecksetzen der Testkonten aus derselben Quelle (Befund Michel 04.12.2026): die Tabelle in
docs/testumgebung.md muss genau der aus tools/testkonten.json erzeugten entsprechen, und jedes Konto hat einen erwarteten Status."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import testseiten  # noqa: E402


class Quelle(unittest.TestCase):
    def test_anleitung_entspricht_json(self):
        md = (ROOT / "docs" / "testumgebung.md").read_text(encoding="utf-8")
        self.assertEqual(testseiten.anleitung_md(md), md, "Tabelle in docs/testumgebung.md neu erzeugen: python3 -c 'import testseiten' ...")

    def test_frei_hat_einen_alarm(self):
        k = json.loads((ROOT / "tools" / "testkonten.json").read_text(encoding="utf-8"))["konten"]
        self.assertEqual(len(k["frei"]["alarme"]), 1)
        self.assertIn("1 Alarm angelegt", k["frei"]["zustand"])
        for n, v in k.items():
            self.assertIn(v["status"], ("frei", "test", "aktiv", "gekuendigt"), n)

    def test_html_ohne_markierungen(self):
        import tempfile
        d = Path(tempfile.mkdtemp())
        testseiten.bauen(d)
        h = (d / "test-anleitung.html").read_text(encoding="utf-8")
        self.assertNotIn("testkonten:anfang", h)
        self.assertIn("1 Alarm angelegt", h)


if __name__ == "__main__":
    unittest.main()
