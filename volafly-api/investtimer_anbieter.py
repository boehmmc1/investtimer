"""Anbieterangaben aus EINER Quelle (deploy/anbieter.json, Entscheidung Michel 07.12.2026, E-35).

Platzhalter in Texten: {{ANBIETER_NAME}}, {{ANBIETER_ANSCHRIFT}} (einzeilig), {{ANBIETER_ANSCHRIFT_HTML}} (mit <br>),
{{ANBIETER_EMAIL}}, {{ANBIETER_KONTAKT_HTML}}, {{ANBIETER_KONTAKT_TEXT}}, {{ANBIETER_ZEILE}} (Name · Anschrift · E-Mail).
Die API liest die Kopie neben sich (deploy/api_einbauen.py kopiert sie), Bauwerkzeuge lesen deploy/anbieter.json."""
import html
import json
import os
import re
from pathlib import Path

_PFADE = [os.environ.get("IT_ANBIETER", ""), str(Path(__file__).with_name("anbieter.json")),
          str(Path(__file__).resolve().parent.parent / "deploy" / "anbieter.json")]


def daten():
    for p in _PFADE:
        if p and os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                return json.load(f)
    raise FileNotFoundError("anbieter.json nicht gefunden")


def anschrift(d=None, en=False):
    d = d or daten()
    return "%s, %s %s, %s" % (d["strasse"], d["plz"], d["ort"], d["land_en"] if en else d["land"])


def zeile(d=None, en=False):
    d = d or daten()
    return " · ".join([d["name"], d["strasse"], "%s %s" % (d["plz"], d["ort"]), d["email"]] + ([d["telefon"]] if d.get("telefon") else []))


def kontakt_text(d=None, en=False):
    d = d or daten()
    z = ["%s: %s" % ("Email" if en else "E-Mail", d["email"]), "%s: %s" % ("Contact form" if en else "Kontaktformular", d["kontaktformular"])]
    if d.get("telefon"):
        z.append("%s: %s" % ("Phone" if en else "Telefon", d["telefon"]))
    return "\n".join(z)


def werte(d=None):
    d = d or daten()
    e = html.escape
    kontakt = ['E-Mail: <a href="mailto:%s">%s</a>' % (e(d["email"]), e(d["email"])),
               'Kontaktformular: <a href="%s">%s</a>' % (e(d["kontaktformular"]), e(d["kontaktformular"].replace("https://", "")))]
    if d.get("telefon"):
        kontakt.append("Telefon: %s" % e(d["telefon"]))
    return {"ANBIETER_NAME": d["name"], "ANBIETER_ANSCHRIFT": anschrift(d), "ANBIETER_EMAIL": d["email"],
            "ANBIETER_ANSCHRIFT_HTML": "%s<br>\n%s<br>\n%s %s<br>\n%s" % (e(d["name"]), e(d["strasse"]), e(d["plz"]), e(d["ort"]), e(d["land"])),
            "ANBIETER_KONTAKT_HTML": "<br>\n".join(kontakt), "ANBIETER_KONTAKT_TEXT": kontakt_text(d), "ANBIETER_ZEILE": zeile(d)}


def einsetzen(text, d=None):
    w = werte(d)
    neu = re.sub(r"\{\{(ANBIETER_[A-Z_]+)\}\}", lambda m: w[m.group(1)], text)
    rest = re.findall(r"\{\{ANBIETER_[A-Z_]*\}\}", neu)
    if rest:
        raise ValueError("unbekannte Platzhalter: %s" % rest)
    return neu
