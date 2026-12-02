#!/usr/bin/env python3
"""Kostenloses Konto (Gesamtauftrag 02.12.2026, Block H) gegen die Testinstanz (IT_PREMIUM_PFLICHT=1, IT_KOSTENLOS=1).
Kostenloses Konto: aktueller Wert 403 premium (Stand vom Vormonat), 1 Alarm erlaubt, zweiter 403 kostenlos_grenze, Beispielfrage der KI
beantwortet, eigene Frage nicht (kein Kontingent). Konto: konto.kostenlos = true. Aufraeumen am Ende. Aufruf: python3 tests/qa/kostenlos_integration.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import abo_integration as ai  # noqa: E402

ergebnisse = []


def pruefe(bed, text, info=""):
    ergebnisse.append(bool(bed))
    print(("ok   " if bed else "FEHL ") + text + ("" if bed or not info else "  [%s]" % str(info)[:300]), flush=True)


def main():
    k = ai.konto_anlegen("frei")
    st = ai.stand(k)
    pruefe(st.get("kostenlos") is True and st.get("premium") is False and st.get("pflicht") is True, "H1 Konto: kostenlos, ohne Premium, Pflicht an",
           {x: st.get(x) for x in ("kostenlos", "premium", "pflicht")})
    c, d = ai.api(k, "aktuell", methode="GET")
    pruefe(c == 403 and isinstance(d, dict) and d.get("error") == "premium", "H2 aktueller Wert gesperrt (Stand vom Vormonat)", (c, d))
    c, d = ai.api(k, "alarme", {"richtung": "ueber", "schwelle": 70, "kanal": "email", "sprache": "de"})
    pruefe(c == 200 and len(d.get("alarme", [])) == 1, "H3 erster Alarm erlaubt", (c, d if c != 200 else len(d.get("alarme", []))))
    c, d = ai.api(k, "alarme", {"richtung": "unter", "schwelle": 30, "kanal": "email", "sprache": "de"})
    pruefe(c == 403 and d.get("error") == "kostenlos_grenze", "H4 zweiter Alarm: kostenlos_grenze", (c, d))
    c, d = ai.api(k, "chat", {"frage": "Was bedeutet der heutige Wert?", "verlauf": [], "sprache": "de"}, timeout=120)
    pruefe(c == 200 and isinstance(d, dict) and (d.get("antwort") or d.get("text") or d.get("answer")), "H5 Beispielfrage der KI beantwortet",
           (c, str(d)[:120]))
    c, d = ai.api(k, "chat", {"frage": "Wie hoch war der Marktstress im Maerz 2020 im Vergleich zu heute genau?", "verlauf": [], "sprache": "de"}, timeout=120)
    pruefe(c in (402, 403, 429) or (isinstance(d, dict) and d.get("error") in ("limit", "premium")), "H6 eigene Frage ohne Premium nicht frei", (c, str(d)[:120]))
    c, _ = ai.api(k, "konto/loeschen", {"bestaetigung": "löschen"})  # raeumt auch den Alarm weg
    pruefe(c == 200, "H7 kostenloses Konto loeschen (mit Alarm)")


if __name__ == "__main__":
    try:
        main()
    finally:
        ai.aufraeumen()
    print("ERGEBNIS: %d/%d ok" % (sum(ergebnisse), len(ergebnisse)))
    sys.exit(0 if all(ergebnisse) else 1)
