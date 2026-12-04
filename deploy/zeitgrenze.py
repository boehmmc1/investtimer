#!/usr/bin/env python3
"""Abbruchregel (E-21, 03.12.2026): kein Schritt laeuft unbegrenzt.

Startet einen Befehl mit fester Zeitgrenze und Haenger-Erkennung und bricht ihn sauber ab, wenn
  - er laenger als --max Sekunden laeuft (etwa das Dreifache der ueblichen Dauer), oder
  - sein Log (--log, sonst die eigene Mitschrift) --still Sekunden lang nicht waechst (Standard 900 = 15 Minuten).
Abbruch: nur der Prozessbaum des Befehls, auch Nachfahren mit eigener Sitzung (SIGTERM, nach 10 s SIGKILL). Letzte Logzeilen und ggf. Bildschirmfoto
(--bild, Datei oder Ordner) werden nach /var/lib/investtimer/abbruch/<zeit>-<name>/ gesichert, dann Mail von
alarm@investtimer.net an info@investtimer.net: "[ABBRUCH] P1 live: <Schritt>" bzw. "[ABBRUCH] P2 test: <Schritt>".
Gleicher Schritt hoechstens eine Mail je Stunde; was in der Sperrstunde abbricht, wartet in offen.json und geht
gebuendelt mit der naechsten Mail raus (spaetestens beim stuendlichen "zeitgrenze.py --senden" im Mengenwaechter).
Rueckgabe: Rueckgabecode des Befehls, bei Abbruch 124.

Aufruf:  zeitgrenze.py --name "E2E Abo" --umgebung test --max 1800 [--erwartet 600] [--still 900] [--log DATEI] [--nach-abbruch "BEFEHL"]
                       [--bild PFAD] [--ursache TEXT] [--weiter TEXT] -- befehl args...
         zeitgrenze.py --senden          (gesammelte Abbrueche verschicken, sofern die Stundensperre es erlaubt)
"""
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ORDNER = Path(os.environ.get("IT_ABBRUCH_DIR", "/var/lib/investtimer/abbruch"))
STAND = ORDNER / "stand.json"
SPERRE_S = 3600
AN = os.environ.get("IT_ABBRUCH_AN", "info@investtimer.net")
ABSENDER = "InvestTimer Abbruch <alarm@investtimer.net>"


def _arg(name, std=None):
    a = sys.argv[1:sys.argv.index("--")] if "--" in sys.argv else sys.argv[1:]
    return a[a.index(name) + 1] if name in a else std


def _stand():
    try:
        return json.loads(STAND.read_text())
    except Exception:
        return {"gesendet": {}, "offen": []}


def _stand_schreiben(s):
    ORDNER.mkdir(parents=True, exist_ok=True)
    tmp = STAND.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, ensure_ascii=False, indent=1))
    tmp.replace(STAND)


def _mail_senden(betreff, text):
    """Ueber die Mail-Warteschlange (Drosselung, Kontingent); ohne Modul direkt an Resend. Rueckgabe (ok, id)."""
    if os.environ.get("IT_ABBRUCH_TROCKEN") == "1":  # Probelauf: nichts verschicken
        print("(trocken) Mail: %s" % betreff, file=sys.stderr, flush=True)
        return True, "trocken"
    try:
        sys.path.insert(0, os.environ.get("INVESTTIMER_API_DIR", "/root/volafly-chat"))
        import investtimer_mailversand as mv
        ok, status, mid = mv.resend_post({"from": ABSENDER, "to": [AN], "subject": betreff, "text": text}, "abbruch")
        return bool(ok), mid
    except ImportError:
        import urllib.request
        key = Path("/root/.investtimer/resend-key").read_text().strip()
        req = urllib.request.Request("https://api.resend.com/emails", method="POST",
                                     headers={"Authorization": "Bearer " + key, "Content-Type": "application/json",
                                              "User-Agent": "investtimer-betrieb"},
                                     data=json.dumps({"from": ABSENDER, "to": [AN], "subject": betreff, "text": text}).encode())
        d = json.loads(urllib.request.urlopen(req, timeout=30).read() or b"{}")
        return bool(d.get("id")), d.get("id")


def senden(jetzt=None, sender=None):
    """Offene Abbrueche gebuendelt verschicken, wenn mindestens einer nicht unter der Stundensperre steht."""
    jetzt = jetzt or time.time()
    s = _stand()
    offen = s.get("offen") or []
    if not offen:
        return None
    frei = [o for o in offen if jetzt - s["gesendet"].get(o["schluessel"], 0) >= SPERRE_S]
    if not frei:
        return None
    rang = sorted(offen, key=lambda o: o["prio"])
    h = rang[0]
    betreff = "[ABBRUCH] %s %s: %s" % (h["prio"], h["umgebung"], h["name"]) + (" (+%d weitere)" % (len(offen) - 1) if len(offen) > 1 else "")
    text = ("Automatischer Abbruch nach der Abbruchregel (E-21): kein Schritt laeuft unbegrenzt.\n\n"
            + "\n\n".join(o["text"] for o in rang))
    ok, mid = (sender or _mail_senden)(betreff, text)
    if ok:
        for o in offen:
            s["gesendet"][o["schluessel"]] = jetzt
        s["offen"] = []
        s["letzte_mail"] = {"zeit": jetzt, "betreff": betreff, "id": mid}
        _stand_schreiben(s)
    return {"ok": ok, "betreff": betreff, "id": mid}


def melden(name, umgebung, grund, erwartet, dauer, zeilen, ursache, weiter, sicherung, sender=None):
    prio = "P1" if umgebung == "live" else "P2"
    text = ("== %s %s: %s ==\nGrund: %s\nErwartete Dauer: %s, tatsaechlich: %d s (abgebrochen)\nVermutete Ursache: %s\n"
            "Naechster Schritt: %s\nGesichert: %s\nLetzte 20 Logzeilen:\n%s") % (
        prio, umgebung, name, grund, erwartet, dauer, ursache, weiter, sicherung, "\n".join("  " + z for z in zeilen[-20:]) or "  (leer)")
    s = _stand()
    s.setdefault("offen", []).append({"schluessel": "%s|%s" % (umgebung, name), "prio": prio, "umgebung": umgebung, "name": name,
                                      "zeit": time.time(), "text": text})
    _stand_schreiben(s)
    return senden(sender=sender)


def _letzte_zeilen(p, n=20):
    try:
        with open(p, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 16000))
            return f.read().decode("utf-8", "replace").splitlines()[-n:]
    except Exception:
        return []


def _groesse(p):
    try:
        st = os.stat(p)
        return (st.st_size, st.st_mtime)
    except OSError:
        return None


def _nachfahren(wurzel):
    """Alle Nachfahren von wurzel (ueber /proc, unabhaengig von Prozessgruppe/Sitzung). Kinder, die mit eigener Sitzung starten
    (z. B. check_mobile -> UI-Tests), entkommen killpg; ohne diese Liste liefen sie nach einem Abbruch weiter (QA 03.12.2026)."""
    eltern = {}
    for d in os.listdir("/proc"):
        if d.isdigit():
            try:
                with open("/proc/%s/stat" % d) as f:
                    eltern.setdefault(int(f.read().rsplit(")", 1)[1].split()[1]), []).append(int(d))
            except (OSError, IndexError, ValueError):
                pass
    aus, offen = [], [wurzel]
    while offen:
        for k in eltern.get(offen.pop(), []):
            aus.append(k)
            offen.append(k)
    return aus


def _baum_beenden(p):
    """Befehl samt allen Nachfahren beenden: SIGTERM, nach 10 s SIGKILL. Nur dieser Baum, nichts anderes."""
    for sig, warte in ((signal.SIGTERM, 10), (signal.SIGKILL, 5)):
        ziele = _nachfahren(p.pid)
        try:
            os.killpg(p.pid, sig)
        except (ProcessLookupError, PermissionError):
            pass
        for k in ziele:
            try:
                os.kill(k, sig)
            except (ProcessLookupError, PermissionError):
                pass
        ende = time.time() + warte
        while time.time() < ende and (p.poll() is None or any(os.path.exists("/proc/%d" % k) and _lebt(k) for k in ziele)):
            time.sleep(0.2)
        if p.poll() is not None and not any(_lebt(k) for k in ziele):
            return


def _lebt(pid):
    try:
        with open("/proc/%d/stat" % pid) as f:
            return f.read().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


def ausfuehren(befehl, name, umgebung, maximal, still=900, log=None, erwartet=None, bild=None, ursache=None, weiter=None, sender=None, nach_abbruch=None):
    ORDNER.mkdir(parents=True, exist_ok=True)
    eigen = ORDNER / "logs" / ("%s.log" % "".join(c if c.isalnum() else "-" for c in name).strip("-").lower())
    eigen.parent.mkdir(parents=True, exist_ok=True)
    out = open(eigen, "ab")
    out.write(("\n--- %s Start: %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), " ".join(befehl))).encode())
    out.flush()
    t0 = time.time()
    p = subprocess.Popen(befehl, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    os.set_blocking(p.stdout.fileno(), False)
    beobachtet = log or str(eigen)
    letzte = (_groesse(beobachtet), time.time())
    grund = None
    while True:
        try:
            stueck = p.stdout.read()
        except (BlockingIOError, TypeError):
            stueck = None
        if stueck:
            out.write(stueck)
            out.flush()
            try:
                sys.stdout.buffer.write(stueck)
                sys.stdout.flush()
            except Exception:
                pass
        if p.poll() is not None:
            rest = p.stdout.read() or b""
            out.write(rest)
            out.close()
            try:
                sys.stdout.buffer.write(rest)
            except Exception:
                pass
            return p.returncode
        jetzt = time.time()
        g = _groesse(beobachtet)
        if g != letzte[0]:
            letzte = (g, jetzt)
        if jetzt - t0 > maximal:
            grund = "Zeitgrenze %d s ueberschritten" % maximal
        elif jetzt - letzte[1] > still:
            grund = "Log %s seit %d s unveraendert (haengt)" % (beobachtet, still)
        if grund:
            break
        time.sleep(0.5 if jetzt - t0 < 5 else 2)
    # sauber abbrechen: nur der eigene Prozessbaum (Befehl, Kinder, Enkel – auch mit eigener Sitzung, z. B. Browser)
    _baum_beenden(p)
    try:
        p.stdout.close()
    except Exception:
        pass
    dauer = int(time.time() - t0)
    out.write(("\n--- ABBRUCH nach %d s: %s\n" % (dauer, grund)).encode())
    out.close()
    ziel = ORDNER / ("%s-%s" % (time.strftime("%Y%m%d-%H%M%S"), eigen.stem))
    ziel.mkdir(parents=True, exist_ok=True)
    zeilen = _letzte_zeilen(beobachtet) or _letzte_zeilen(eigen)
    (ziel / "letzte-zeilen.txt").write_text("\n".join(zeilen) + "\n")
    if bild:
        import shutil
        b = Path(bild)
        kandidaten = sorted(b.glob("*.png"), key=lambda x: x.stat().st_mtime)[-3:] if b.is_dir() else ([b] if b.exists() else [])
        for k in kandidaten:
            if k.stat().st_mtime >= t0:
                shutil.copy2(k, ziel / k.name)
    erg = melden(name, umgebung, grund, erwartet or ("bis %d s" % maximal), dauer, zeilen,
                 ursache or "unbekannt, siehe Logzeilen (haengendes Warten auf Seite/Dienst, Netzwerk oder Sperre)",
                 weiter or "Logzeilen pruefen, Ursache beheben, Schritt neu starten; die uebrigen Schritte laufen weiter", ziel, sender=sender)
    (ziel / "mail.json").write_text(json.dumps(erg, ensure_ascii=False, default=str))
    print("ABBRUCH %s: %s (gesichert %s, Mail %s)" % (name, grund, ziel, (erg or {}).get("betreff", "gesammelt, Stundensperre")),
          file=sys.stderr, flush=True)
    if nach_abbruch:  # z. B. QA-Kurzbericht mit dem Stand je Block (Nachtrag QA 04.12.2026); eigene Grenze 300 s, Grund in ZEITGRENZE_GRUND
        try:
            r = subprocess.run(["/bin/bash", "-c", nach_abbruch], capture_output=True, timeout=300,
                               env=dict(os.environ, ZEITGRENZE_GRUND=grund, ZEITGRENZE_DAUER=str(dauer)))
            with open(eigen, "ab") as o:
                o.write(b"--- nach Abbruch (rc %d):\n" % r.returncode + (r.stdout + r.stderr)[-2000:])
        except Exception as x:
            print("nach Abbruch fehlgeschlagen: %s" % x, file=sys.stderr, flush=True)
    return 124


def main():
    if "--senden" in sys.argv:
        print(json.dumps(senden(), ensure_ascii=False))
        return 0
    if "--" not in sys.argv:
        print(__doc__)
        return 2
    befehl = sys.argv[sys.argv.index("--") + 1:]
    return ausfuehren(befehl, _arg("--name", Path(befehl[0]).name), _arg("--umgebung", "live"), int(_arg("--max", "600")),
                      int(_arg("--still", "900")), _arg("--log"), _arg("--erwartet"), _arg("--bild"), _arg("--ursache"), _arg("--weiter"),
                      nach_abbruch=_arg("--nach-abbruch"))


if __name__ == "__main__":
    sys.exit(main())
