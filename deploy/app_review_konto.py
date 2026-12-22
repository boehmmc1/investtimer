#!/usr/bin/env python3
"""Demo-Konto fuer die App-Pruefung durch Apple (review@investtimer.net) auf live.

Aufruf:  python3 deploy/app_review_konto.py --sicherstellen   anlegen, falls es fehlt (Pruefer testen auch "Konto loeschen"), Anmeldung pruefen
         python3 deploy/app_review_konto.py --pruefen         zusaetzlich Wert, Alarm (anlegen, wieder loeschen) und eine KI-Frage

Das Passwort steht nur in /root/.investtimer/app-review.txt (0600) und wird nie ausgegeben. Kein Aufraeumen darf das Konto loeschen:
Tests loeschen ausschliesslich selbst angelegte Konten ueber deren ID; das Konto traegt zusaetzlich die Marke app_metadata.app_review.
"""
import os
import re
import secrets
import sys
from pathlib import Path

for _p in (Path(__file__).resolve().parent, Path("/var/www/investtimer/deploy")):
    if (_p / "supabase_test.py").exists():
        sys.path.insert(0, str(_p))
        break
import supabase_test as st  # noqa: E402

MAIL = "review@investtimer.net"
DATEI = Path("/root/.investtimer/app-review.txt")
ALPHABET = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # ohne verwechselbare Zeichen, wird abgetippt


def passwort():
    if DATEI.exists():
        m = re.search(r"^Passwort: (\S+)$", DATEI.read_text(), re.M)
        if m:
            return m[1]
    pw = "-".join("".join(secrets.choice(ALPHABET) for _ in range(5)) for _ in range(4))
    fd = os.open(DATEI, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("Demo-Konto App-Pruefung (nur in App Store Connect eintragen)\nE-Mail: %s\nPasswort: %s\n" % (MAIL, pw))
    os.chmod(DATEI, 0o600)
    return pw


def anmelden(pw):
    code, s, _ = st.http("POST", st.AUTH["url"] + "/auth/v1/token?grant_type=password", {"email": MAIL, "password": pw}, {"apikey": st.AUTH["anonKey"]})
    return s if code == 200 else None


def sicherstellen():
    pw = passwort()
    s = anmelden(pw)
    if s:
        print("ok      Demo-Konto vorhanden, Anmeldung mit Passwort klappt")
        return s
    _, schluessel, _ = st.http("GET", "%s/projects/%s/api-keys" % (st.API, st.REF), kopf={"Authorization": "Bearer " + st.token()})
    key = next(k["api_key"] for k in schluessel if k.get("name") == "service_role")
    admin = {"apikey": key, "Authorization": "Bearer " + key}
    daten = {"email": MAIL, "password": pw, "email_confirm": True, "app_metadata": {"app_review": True}}
    code, n, _ = st.http("POST", st.AUTH["url"] + "/auth/v1/admin/users", daten, admin)
    if code == 422:   # vorhanden, aber anderes Passwort: wieder auf das hinterlegte setzen
        seite, uid = 1, None
        while uid is None:
            code, d, _ = st.http("GET", st.AUTH["url"] + "/auth/v1/admin/users?page=%d&per_page=200" % seite, kopf=admin)
            if code != 200 or not d.get("users"):
                break
            uid = next((u["id"] for u in d["users"] if u.get("email") == MAIL), None)
            seite += 1
        if uid:
            code, n, _ = st.http("PUT", st.AUTH["url"] + "/auth/v1/admin/users/" + uid, {k: v for k, v in daten.items() if k != "email"}, admin)
    s = anmelden(pw)
    print(("ok      Demo-Konto angelegt bzw. zurueckgesetzt" if s else "FEHLER  Demo-Konto nicht nutzbar (Antwort %s)" % code))
    return s


def main():
    s = sicherstellen()
    if not s:
        return 1
    if "--pruefen" not in sys.argv:
        return 0
    ich, ok = {"Authorization": "Bearer " + s["access_token"]}, True
    code, d, _ = st.http("GET", st.SEITE + "/api/aktuell", kopf=ich)
    ok &= st.pruefe("aktueller Wert", code == 200 and isinstance(d.get("rounded"), int), str(code))
    code, a, _ = st.http("GET", st.SEITE + "/api/alarme", kopf=ich)
    vorher = {x["id"] for x in a.get("alarme", [])} if code == 200 else set()
    code, a, _ = st.http("POST", st.SEITE + "/api/alarme", {"richtung": "ueber", "schwelle": 97, "kanal": "push"}, ich)
    neu = [x["id"] for x in a.get("alarme", []) if x["id"] not in vorher] if isinstance(a, dict) else []
    ok &= st.pruefe("Alarm anlegen", code in (200, 201) and len(neu) == 1, "%s %s" % (code, str(a)[:120]))
    for i in neu:
        code, a, _ = st.http("DELETE", st.SEITE + "/api/alarme/%d" % i, kopf=ich)
        ok &= st.pruefe("Alarm loeschen", code == 200, str(code))
    code, k, _ = st.http("POST", st.SEITE + "/api/chat", {"frage": "Was misst InvestTimer?", "verlauf": [], "sprache": "de"}, ich)
    ok &= st.pruefe("KI-Frage beantwortet", code == 200 and len(k.get("antwort", "")) > 40, "%s %s" % (code, str(k)[:120]))
    print("ALLES OK" if ok else "FEHLER")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
