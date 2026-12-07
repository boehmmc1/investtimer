"""Anbieterangaben aus EINER Quelle (deploy/anbieter.json, Entscheidung Michel 07.12.2026, E-35).
Prueft dauerhaft: keine alte Anschrift im Repo (Liste alte_anschriften), Impressum/Datenschutz/Abo-Texte/Bestellseite/Testanleitung/
App-Seiten/docs/app-store.md tragen genau die Angaben der Quelle, keine offenen [PRUEFEN: Name/Anschrift]-Stellen mehr."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "volafly-api"))
sys.path.insert(0, str(ROOT / "tools"))
import investtimer_anbieter as anbieter  # noqa: E402

D = anbieter.daten()
AUSNAHMEN = {"deploy/anbieter.json"}


class Anbieter(unittest.TestCase):
    def test_keine_alte_anschrift_im_repo(self):
        dateien = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
        funde = []
        for f in dateien:
            if f in AUSNAHMEN or not (ROOT / f).is_file():
                continue
            try:
                t = (ROOT / f).read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            funde += ["%s: %s" % (f, a) for a in D["alte_anschriften"] if a in t]
        self.assertEqual(funde, [], "alte Anschrift gefunden")

    def test_quelle_vollstaendig(self):
        for k in ("name", "strasse", "plz", "ort", "land", "email", "kontaktformular"):
            self.assertTrue(D.get(k), k)
        self.assertIn("telefon", D)   # Stelle fuer die Telefonnummer ist vorgesehen (leer = Zeile entfaellt)

    def test_seiten_tragen_die_angaben(self):
        voll = [D["name"], D["strasse"], "%s %s" % (D["plz"], D["ort"]), D["email"]]
        for seite in ("impressum.html", "datenschutz.html", "bestellen.html", "abo-bedingungen.html", "widerrufsbelehrung.html", "test-anleitung.html"):
            p = ROOT / "public" / seite
            if not p.exists():
                continue
            t = p.read_text(encoding="utf-8")
            for w in voll:
                self.assertIn(w, t, "%s: %s fehlt" % (seite, w))
            self.assertNotIn("{{ANBIETER", t, seite)
        self.assertIn(D["kontaktformular"].replace("https://", ""), (ROOT / "public" / "impressum.html").read_text(encoding="utf-8"))

    def test_rechtstexte_ohne_offene_anbieterstelle(self):
        roh = (ROOT / "docs" / "rechtstexte" / "entwurf" / "widerrufsbelehrung.md").read_text(encoding="utf-8")
        if "{{ANBIETER" not in roh:
            self.skipTest("Abo-Texte ohne Anbieter-Platzhalter: auf main/live bleiben die Abo-Texte unveraendert (nur Branch test)")
        for m in ("abo-bedingungen.md", "widerrufsbelehrung.md"):
            t = anbieter.einsetzen((ROOT / "docs" / "rechtstexte" / "entwurf" / m).read_text(encoding="utf-8"))
            self.assertIn(anbieter.anschrift(D), t, m)
            self.assertNotRegex(t, r"\[PRÜFEN: (Name|Anbieter)", m)
        t = (ROOT / "docs" / "rechtstexte" / "entwurf" / "widerrufsbelehrung.md").read_text(encoding="utf-8")
        self.assertIn("- An {{ANBIETER_NAME}}, {{ANBIETER_ANSCHRIFT}}", t, "Muster-Widerrufsformular")

    def test_app_seiten_gleich_der_webseite(self):
        for d in ("app/ios/App/App/public", "app/android/app/src/main/assets/public"):
            for s in ("impressum.html", "datenschutz.html"):
                p = ROOT / d / s
                if p.exists():
                    self.assertEqual(p.read_text(encoding="utf-8"), (ROOT / "public" / s).read_text(encoding="utf-8"), "%s/%s veraltet" % (d, s))

    def test_dokumente_aktuell(self):
        import anbieter_docs
        for p in anbieter_docs.DOKUMENTE:
            t = p.read_text(encoding="utf-8")
            self.assertEqual(anbieter_docs.aktualisieren(t), t, "python3 tools/anbieter_docs.py ausfuehren: %s" % p.name)

    def test_mail_fusszeile(self):
        src = (ROOT / "volafly-api" / "investtimer_vertrag.py").read_text(encoding="utf-8")
        if "investtimer_anbieter" not in src:
            self.skipTest("Mail-Fusszeilen mit Anbieterangaben nur auf Branch test (live: nur Impressum und Datenschutz)")
        import investtimer_vertrag as v
        self.assertIn(anbieter.zeile(D), v.FUSS)


if __name__ == "__main__":
    unittest.main()
