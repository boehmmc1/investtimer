#!/usr/bin/env python3
"""Partner-Codes verwalten (Gesamtauftrag 02.12.2026, Block F). Datenbank: konto.db (INVESTTIMER_KONTO_DB, Standard live).

  python3 tools/partner.py anlegen CODE "Name" [--mail adresse] [--bis JJJJ-MM-TT] [--max N]
  python3 tools/partner.py deaktivieren CODE
  python3 tools/partner.py aktivieren CODE
  python3 tools/partner.py liste

Testumgebung: INVESTTIMER_KONTO_DB=/var/lib/investtimer-test/konto.db voranstellen."""
import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "volafly-api"))
import investtimer_abo as abo  # noqa: E402


def ms(datum):
    return int(datetime.fromisoformat(datum).replace(hour=23, minute=59, second=59, tzinfo=timezone.utc).timestamp() * 1000) if datum else None


def main(argv=None):
    ap = argparse.ArgumentParser(description="Partner-Codes")
    sub = ap.add_subparsers(dest="befehl", required=True)
    a = sub.add_parser("anlegen")
    a.add_argument("code")
    a.add_argument("name")
    a.add_argument("--mail")
    a.add_argument("--bis")
    a.add_argument("--max", type=int)
    for n in ("deaktivieren", "aktivieren"):
        sub.add_parser(n).add_argument("code")
    sub.add_parser("liste")
    x = ap.parse_args(argv)
    if x.befehl == "anlegen":
        code = abo.partner_anlegen(x.code, x.name, x.mail, ms(x.bis), x.max)
        print("angelegt:", code)
    elif x.befehl in ("deaktivieren", "aktivieren"):
        abo.partner_setzen(x.code, aktiv=1 if x.befehl == "aktivieren" else 0)
        print(x.befehl + ":", abo.code_norm(x.code))
    else:
        print("Datenbank:", os.environ.get("INVESTTIMER_KONTO_DB", "/var/lib/investtimer/konto.db"))
        for p in abo.partner_liste():
            bis = datetime.fromtimestamp(p["gueltig_bis"] / 1000, timezone.utc).strftime("%Y-%m-%d") if p["gueltig_bis"] else "unbegrenzt"
            print("%-14s %-24s %-8s bis %-10s max %-6s eingeloest %d  %s" % (p["code"], p["name"][:24], "aktiv" if p["aktiv"] else "AUS", bis,
                                                                        p["max_einloesungen"] if p["max_einloesungen"] is not None else "-",
                                                                        p["einloesungen"], p["mail"] or ""))


if __name__ == "__main__":
    main()
