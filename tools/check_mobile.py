#!/usr/bin/env python3
"""Pruefung der ausgelieferten Seite (public/index.html) vor jedem Push.

Laeuft die UI-Tests unter tests/ui/ gegen public/ mit nachgespielter API (tests/ui/harness.py):
Navigation, Safe-Area, Verlauf, Stufen, KI-Bereich und KI-Bruecke, Start ohne Zwischenwert, Updates/Offline,
Zustaende, und die Gesamtpruefung (--schnell: 320/390/1280; --voll: 9 Groessen). Endet mit 1 bei Auffaelligkeiten.
Braucht playwright und Chrome (Python mit playwright aufrufen, z. B. die Testumgebung im Scratchpad).
Die alte Pruefung (Chat-Dialog der v1.2-Seite) liegt in tools/check_v12.py.
"""
import json, subprocess, sys, tempfile
from pathlib import Path
UI = Path(__file__).resolve().parent.parent / 'tests' / 'ui'
sys.path.insert(0, str(UI))
import os, testlauf  # nacheinander, nie waehrend des Scrapers, Chrome danach beenden
testlauf.exklusiv()
os.environ['IT_TESTLAUF'] = '1'
TESTS = ['test_navigation.py', 'test_safearea.py', 'test_verlauf.py', 'test_stufen.py', 'test_ki.py', 'test_start.py', 'test_zustaende.py', 'test_update.py', 'test_feedback.py', 'test_rueckkehr.py', 'test_block11.py', 'test_ki_limit.py', 'test_teilen.py', 'test_verlauf_finger.py', 'test_alarme_start.py', 'test_robust.py', 'test_aufbau.py', 'test_ki_tab.py', 'test_film.py', 'test_startknopf.py', 'test_bezahlschranke.py', 'test_gasttext.py', 'test_sprache.py', 'test_teilen_bild.py']
import time


def lauf(befehl, name, grenze):
    """Abbruchregel E-21: Teiltest mit Zeitgrenze, Lebenszeichen alle 5 Min. (damit das Log waechst), bei Ueberschreiten beenden."""
    p = subprocess.Popen(befehl, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    t0 = time.time()
    while True:
        try:
            out, err = p.communicate(timeout=300)
            return type('R', (), {'returncode': p.returncode, 'stdout': out, 'stderr': err})
        except subprocess.TimeoutExpired:
            if time.time() - t0 > grenze:
                os.killpg(p.pid, 9)
                out, err = p.communicate()
                return type('R', (), {'returncode': 124, 'stdout': (out or '') + '\nFEHL Zeitgrenze %d s ueberschritten' % grenze, 'stderr': err or ''})
            print('     ... %s laeuft seit %d Min.' % (name, (time.time() - t0) // 60), flush=True)


fehler = 0
T0 = time.time()
for t in TESTS:
    # Warten nur, wenn die gemessene Dauer dieses Tests nicht mehr vor den naechsten Scraper-Start passt (Nachtrag 03.12. abends)
    testlauf.warten_auf_ruhe(testlauf.dauer_erwartet(t) / 60.0)
    t1 = time.time()
    r = lauf([sys.executable, str(UI / t)], t, 600)  # einzelne UI-Tests ueblich 1-3 Min.
    if r.returncode != 124:
        testlauf.dauer_merken(t, time.time() - t1)
    print('     %s: %d s' % (t, time.time() - t1), flush=True)
    zeilen = [z for z in r.stdout.splitlines() if z.startswith('FEHL ')]
    print(('ok   ' if r.returncode == 0 else 'FEHL ') + t + ('' if r.returncode == 0 else ': ' + '; '.join(zeilen[:5]) + (r.stderr.strip().splitlines() or [''])[-1]))
    testlauf.chrome_aufraeumen()
    fehler += r.returncode != 0
gname = 'test_gesamt.py' + (' --voll' if '--voll' in sys.argv else '')
testlauf.warten_auf_ruhe(testlauf.dauer_erwartet(gname, 720) / 60.0)
t1 = time.time()
with tempfile.NamedTemporaryFile(suffix='.json') as f:
    r = lauf([sys.executable, str(UI / 'test_gesamt.py'), f.name] + ([] if '--voll' in sys.argv else ['--schnell']), 'test_gesamt.py', 3600)
    if r.returncode != 124:
        testlauf.dauer_merken(gname, time.time() - t1)
    print('     %s: %d s, Lauf gesamt bisher %d s' % (gname, time.time() - t1, time.time() - T0), flush=True)
    befunde = json.load(open(f.name)) if Path(f.name).stat().st_size else [{'befund': 'Gesamtpruefung abgebrochen', 'ansicht': '-'}]
testlauf.chrome_aufraeumen()
# Erwartet: das geoeffnete Kontomenue liegt als Aufklappmenue ueber dem Inhalt
echt = [b for b in befunde if b['ansicht'] != 'Kontomenue']
print(('ok   ' if not echt else 'FEHL ') + 'Gesamtpruefung: %d Befunde' % len(echt))
for b in echt[:15]:
    print('     [%s] %s (%s %s %s)' % (b['ansicht'], b['befund'], b.get('groesse'), b.get('zustand'), b.get('sprache')))
fehler += bool(echt)
print('SUMME', 'keine Auffaelligkeiten' if not fehler else '%d Pruefungen mit Befund' % fehler)
sys.exit(1 if fehler else 0)
