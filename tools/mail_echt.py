#!/usr/bin/env python3
"""Tagesfreigabe fuer echte Testmails (Nachtrag 03.12.2026 abends, E-24).

Standard auf test: alle Mails gehen in die Mail-Senke (/var/lib/investtimer-test/mailsenke), Resend wird nicht belastet.
Nur ein ausdruecklich markierter Ende-zu-Ende-Lauf je UTC-Tag darf echte Mails ueber Resend schicken:

  mail_echt.py freigeben --lauf "E2E Abo 390" [--minuten 45]   Freigabe fuer diesen Lauf (hoechstens 120 Min., einmal je UTC-Tag)
  mail_echt.py sperren                                         Freigabe sofort beenden (der Tag bleibt verbraucht)
  mail_echt.py status                                          aktuelle Freigabe und Senke heute
Rueckgabe 0 = ok, 3 = heute schon ein Echtlauf freigegeben.
"""
import json
import os
import sys
import time
from pathlib import Path

DATEI = Path(os.environ.get("IT_MAIL_ECHT_DATEI", "/var/lib/investtimer-test/mail-echt.json"))
SENKE = Path(os.environ.get("IT_MAIL_SENKE", "/var/lib/investtimer-test/mailsenke"))
HOECHSTENS_MIN = 120


def lesen():
    try:
        return json.loads(DATEI.read_text())
    except (OSError, ValueError):
        return {}


def heute():
    return time.strftime("%Y-%m-%d", time.gmtime())


def schreiben(d):
    DATEI.parent.mkdir(parents=True, exist_ok=True)
    tmp = DATEI.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1))
    os.chmod(tmp, 0o644)
    tmp.replace(DATEI)


def senke_heute():
    tag = time.strftime("%Y%m%d", time.gmtime())
    return sum(1 for p in SENKE.glob("senke-%s*.json" % tag)) if SENKE.exists() else 0


def main(argv):
    a = lambda n, s=None: argv[argv.index(n) + 1] if n in argv else s
    e = lesen()
    if "freigeben" in argv:
        lauf = a("--lauf")
        if not lauf:
            print("--lauf fehlt (Name des markierten Ende-zu-Ende-Laufs)")
            return 2
        if e.get("tag") == heute():
            print("heute (%s UTC) schon freigegeben fuer: %s - keine zweite Freigabe" % (heute(), e.get("lauf")))
            return 3
        minuten = min(int(a("--minuten", "45")), HOECHSTENS_MIN)
        schreiben({"tag": heute(), "lauf": lauf, "von": time.time(), "bis": time.time() + minuten * 60})
        print("freigegeben: %s, %d Min. (bis %s UTC)" % (lauf, minuten, time.strftime("%H:%M", time.gmtime(time.time() + minuten * 60))))
        return 0
    if "sperren" in argv:
        if e:
            e["bis"] = 0
            schreiben(e)
        print("gesperrt")
        return 0
    aktiv = e.get("tag") == heute() and time.time() < float(e.get("bis") or 0)
    print(json.dumps({"echt_aktiv": aktiv, "freigabe": e, "senke_heute": senke_heute()}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
