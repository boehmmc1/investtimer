#!/usr/bin/env python3
"""Seiten nur fuer die Testumgebung (Gesamtauftrag 02.12.2026, Bloecke E und K4). build_v12.py ruft bauen() nur mit IT_TESTUMGEBUNG=1 auf.
- /abo-bedingungen.html, /widerrufsbelehrung.html, /datenschutz-entwurf.html: Entwuerfe aus docs/rechtstexte/entwurf/ mit Band "Entwurf"
- /test-anleitung.html: docs/testumgebung.md (nginx leitet /test-anleitung hierher)"""
import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
import sys as _sys  # noqa: E402
_sys.path.insert(0, str(ROOT / "volafly-api"))
import investtimer_anbieter as anbieter  # noqa: E402  Anbieterangaben aus deploy/anbieter.json (E-35)
QUELLE = ROOT / "docs" / "rechtstexte" / "entwurf"

KOPF = """<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex, nofollow"><title>__TITEL__ · InvestTimer</title><link rel="icon" href="/icon-192.png">
<style>
:root{--text:#1c2f2b;--sub:#4f5f5a;--line:#d9ded8;--accent:#2e6d5c}
body{margin:0;background:#f8f8f3;color:var(--text);font:16px/1.6 -apple-system,"Segoe UI",Roboto,Arial,sans-serif}
main{max-width:760px;margin:0 auto;padding:16px 16px 48px}h1{font-size:26px;line-height:1.25}h2{font-size:20px;margin-top:28px}h3{font-size:17px}
a{color:var(--accent)}table{border-collapse:collapse;width:100%;font-size:14px;display:block;overflow-x:auto}th,td{border:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
code{background:#eef1ec;padding:1px 5px;border-radius:5px;font-size:.92em}li{margin:3px 0}
.band{position:sticky;top:0;z-index:5;background:#a24524;color:#fff;font:600 13px/1.4 system-ui,sans-serif;text-align:center;padding:7px 12px}
.pruefen{background:#fff3c4;padding:0 3px;border-radius:3px}.zurueck{display:inline-block;margin:12px 0}
input[type=checkbox]{width:18px;height:18px;vertical-align:-3px;margin-right:6px;accent-color:var(--accent)}
</style></head><body><div class="band" role="note">__BAND__</div><main><a class="zurueck" href="/">← InvestTimer</a>
"""
FUSS = "</main></body></html>\n"


def _inline(t):
    t = html.escape(t, quote=False)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    t = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"\[(PRÜFEN[^\]]*)\]", r'<span class="pruefen">[\1]</span>', t)
    t = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+|/[^)\s]*)\)", r'<a href="\2">\1</a>', t)
    t = re.sub(r"(?<![\"/>])(https://test\.investtimer\.net/[\w\-./]*)", r'<a href="\1">\1</a>', t)
    return t


def md_zu_html(md):
    aus, absatz, liste, tabelle = [], [], None, []

    def absatz_zu():
        if absatz:
            aus.append("<p>" + "<br>".join(_inline(z) for z in absatz) + "</p>")
            absatz.clear()

    def liste_zu():
        nonlocal liste
        if liste:
            aus.append("<%s>%s</%s>" % (liste[0], "".join(liste[1]), liste[0]))
            liste = None

    def tabelle_zu():
        if tabelle:
            zeilen = [z for z in tabelle if not re.fullmatch(r"\|[\s:|-]+\|", z.strip())]
            kopf, rest = zeilen[0], zeilen[1:]
            zellen = lambda z: [c.strip() for c in z.strip().strip("|").split("|")]
            aus.append("<table><thead><tr>" + "".join("<th>%s</th>" % _inline(c) for c in zellen(kopf)) + "</tr></thead><tbody>"
                       + "".join("<tr>" + "".join("<td>%s</td>" % _inline(c) for c in zellen(z)) + "</tr>" for z in rest) + "</tbody></table>")
            tabelle.clear()

    for z in md.split("\n"):
        if z.startswith("|"):
            absatz_zu(); liste_zu(); tabelle.append(z); continue
        tabelle_zu()
        m = re.match(r"^(#{1,3}) (.*)", z)
        if m:
            absatz_zu(); liste_zu()
            aus.append("<h%d>%s</h%d>" % (len(m.group(1)), _inline(m.group(2)), len(m.group(1))))
            continue
        m = re.match(r"^\s*(- \[[ x]\]|-|\d+\.) (.*)", z)
        if m:
            absatz_zu()
            art = "ol" if m.group(1)[0].isdigit() else "ul"
            if not liste or liste[0] != art:
                liste_zu()
                liste = (art, [])
            text = _inline(m.group(2))
            if m.group(1).startswith("- ["):
                text = '<label><input type="checkbox"%s> %s</label>' % (" checked" if "x" in m.group(1) else "", text)
            liste[1].append("<li>%s</li>" % text)
            continue
        if not z.strip():
            absatz_zu(); liste_zu(); continue
        liste_zu()
        absatz.append(z.strip())
    absatz_zu(); liste_zu(); tabelle_zu()
    return "\n".join(aus)


def seite(titel, band, md):
    return KOPF.replace("__TITEL__", html.escape(titel)).replace("__BAND__", band) + md_zu_html(md) + FUSS


def testkonten_tabelle():
    """Tabelle der Testkonten aus tools/testkonten.json (dieselbe Quelle wie das Zuruecksetzen, Befund 04.12.2026)."""
    k = json.loads((ROOT / "tools" / "testkonten.json").read_text(encoding="utf-8"))["konten"]
    return "\n".join(["| Konto | Adresse | Zustand nach dem Zurücksetzen |", "|---|---|---|"] +
                     ["| %s | %s | %s |" % (n, v["email"], v["zustand"]) for n, v in k.items()])


TABELLE = re.compile(r"(<!-- testkonten:anfang -->\n).*?(\n<!-- testkonten:ende -->)", re.S)


ANBIETER = re.compile(r"(<!-- anbieter:anfang -->\n).*?(\n<!-- anbieter:ende -->)", re.S)


def anbieter_md():
    d = anbieter.daten()
    return "\n".join(["| Angabe | Wert |", "|---|---|", "| Anbieter | %s (%s) |" % (d["name"], d["rolle"]), "| Anschrift | %s |" % anbieter.anschrift(d),
                      "| E-Mail | %s |" % d["email"], "| Kontaktformular | %s |" % d["kontaktformular"],
                      "| Telefon | %s |" % (d["telefon"] or "noch keine (Stelle vorgesehen)")])


def anleitung_md(md):
    """Ersetzt die Tabellen zwischen den Markierungen; fehlen die Markierungen, bricht der Bau ab (sonst liefe die Anleitung auseinander)."""
    if not TABELLE.search(md):
        raise SystemExit("docs/testumgebung.md: Markierungen testkonten:anfang/ende fehlen")
    if not ANBIETER.search(md):
        raise SystemExit("docs/testumgebung.md: Markierungen anbieter:anfang/ende fehlen")
    md = ANBIETER.sub(lambda m: m.group(1) + anbieter_md() + m.group(2), md)
    return TABELLE.sub(lambda m: m.group(1) + testkonten_tabelle() + m.group(2), md)


def bauen(ziel):
    ziel = Path(ziel)
    band = "ENTWURF – nur Testumgebung, nicht veröffentlicht, vor Verwendung anwaltlich prüfen"
    for datei, quelle, titel in (("abo-bedingungen.html", "abo-bedingungen.md", "Abo-Bedingungen (Entwurf)"),
                                 ("widerrufsbelehrung.html", "widerrufsbelehrung.md", "Widerrufsbelehrung (Entwurf)"),
                                 ("datenschutz-entwurf.html", "datenschutz-abo.md", "Datenschutz-Ergänzungen (Entwurf)")):
        (ziel / datei).write_text(seite(titel, band, anbieter.einsetzen((QUELLE / quelle).read_text(encoding="utf-8"))), encoding="utf-8")
    anleitung = ROOT / "docs" / "testumgebung.md"
    if anleitung.exists():
        (ziel / "test-anleitung.html").write_text(seite("Testanleitung", "TESTUMGEBUNG – Anleitung zum Durchklicken",
                                                        re.sub(r"<!-- (testkonten|anbieter):(anfang|ende) -->\n?", "", anleitung_md(anleitung.read_text(encoding="utf-8")))), encoding="utf-8")


if __name__ == "__main__":
    import sys
    bauen(sys.argv[1] if len(sys.argv) > 1 else ROOT / "public")
