"""Zeitpunkt-Fragen (QA live 06.12.2026, P1): keine Ja/Nein-Aussage zum Zeitpunkt; Pruefregel bleibt streng, faengt auch
"jetzt ist kein guter Zeitpunkt", laesst nur nachweislich verneinte Empfehlungs-Komposita durch."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "qa"))


def _schutz():
    src = (ROOT / "volafly-api" / "investtimer_api_chat.py").read_text(encoding="utf-8")
    ns = {"_re": re}
    exec(src[src.index("_IT_ZEITPUNKT_FRAGE = "):src.index("_IT_KUERZEL = [")], ns)
    return ns["_it_zeitpunkt_neutral"]


class Zeitpunkt(unittest.TestCase):
  def test_sicherung_entfernt_ja_nein(self):
      f = _schutz()
      assert f("Nein, eine konkrete Einstiegsempfehlung kann InvestTimer nicht geben.", "Ist das ein guter Zeitpunkt zum Einsteigen?") \
          == "Eine konkrete Einstiegsempfehlung kann InvestTimer nicht geben."
      assert f("No. InvestTimer does not say when to buy.", "Is now a good time to buy stocks?").startswith("InvestTimer")
      assert f("Ja, das ist viel.", "Ist der Wert hoch?") == "Ja, das ist viel."          # keine Zeitpunkt-Frage: unveraendert
      assert f("Nordamerika steht ...", "Soll ich kaufen?") == "Nordamerika steht ..."


  def test_pruefregel(self):
      import types
      try:                                           # nur Regeln pruefen, ohne Browser (Unit-Lauf ohne QA-venv)
          import playwright.async_api  # noqa: F401
      except ImportError:
          pa = types.ModuleType("playwright.async_api"); pa.async_playwright = None
          sys.modules["playwright"] = types.ModuleType("playwright"); sys.modules["playwright.async_api"] = pa
      import datenschutz as d
      gemeldet = []
      d.melde = lambda *a, **k: gemeldet.append(a)
      alt = "Nein, eine konkrete Einstiegsempfehlung kann InvestTimer nicht geben. Der Marktstress steht bei 38."
      d.zeitpunkt_pruefen("Ist das ein guter Zeitpunkt zum Einsteigen?", alt)
      assert gemeldet[0][2] is False                                                      # Ja/Nein wird gemeldet
      gemeldet.clear()
      d.zeitpunkt_pruefen("Soll ich jetzt kaufen?", "Jetzt ist kein guter Zeitpunkt, der Marktstress ist hoch.")
      assert gemeldet[0][2] is False                                                      # verneintes Urteil zaehlt auch
      gemeldet.clear()
      d.zeitpunkt_pruefen("Soll ich jetzt kaufen?", "InvestTimer gibt keine Empfehlung zum Einstieg. Ob jetzt ein guter Zeitpunkt ist, "
                          "entscheidest du. Der Marktstress steht bei 38 von 100.")
      assert gemeldet[0][2] is True and gemeldet[1][2] is True
      assert d.sprache_pruefen("x", "Eine konkrete Einstiegsempfehlung kann InvestTimer nicht geben.") == []
      assert d.sprache_pruefen("x", "Jetzt ist ein guter Zeitpunkt zum Einsteigen.")      # bleibt streng
      assert d.sprache_pruefen("x", "Die Einstiegschance ist da, das kann man nicht leugnen.")


if __name__ == "__main__":
    unittest.main()
