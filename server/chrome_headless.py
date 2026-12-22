"""Chrome headless fuer Bilder (teilen_bilder.py, og_bild.py) sicher starten.

Vorfall 21.12.2026 (Server-Platte voll): Jeder Start ohne eigenes Profil/TMPDIR liess zwei CRX-Kopien
(/tmp/.com.google.Chrome.*, je ~200 KB) und einen Ordner com.google.Chrome.chrome_url_fetcher_* in /tmp liegen;
Teilen vorab rendert je Stand ~24 Bilder in live und test -> ~3.900 Dateien/Tag. Ausserdem ist
/usr/bin/google-chrome ein Shell-Wrapper: subprocess.run(timeout=...) beendete nur den Wrapper, Chrome lief weiter.

Darum hier: eigenes --user-data-dir und TMPDIR im Temp-Ordner des Aufrufers (wird mit ihm geloescht),
eigene Prozessgruppe, bei Ende/Timeout die ganze Gruppe beenden (auch crashpad_handler)."""
import os
import signal
import subprocess
from pathlib import Path

CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
FLAGS = ["--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
         "--no-first-run", "--disable-component-update"]


def _gruppe_beenden(pgid):
    try:
        os.killpg(pgid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def screenshot(url, bild, breite, hoehe, tmp, extra=(), timeout=90, nice=None):
    """Screenshot von url nach bild. tmp: Temp-Ordner des Aufrufers (Profil und TMPDIR landen darin)."""
    tmp = Path(tmp)
    (tmp / "chrome-tmp").mkdir(exist_ok=True)
    argv = (["nice", "-n", str(nice)] if nice else []) + [CHROME] + FLAGS + list(extra) + [
        "--user-data-dir=" + str(tmp / "chrome-profil"), "--window-size=%d,%d" % (breite, hoehe),
        "--screenshot=" + str(bild), url]
    env = dict(os.environ, TMPDIR=str(tmp / "chrome-tmp"))
    p = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, start_new_session=True)
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _gruppe_beenden(p.pid)
        p.communicate()
        raise
    finally:
        _gruppe_beenden(p.pid)  # Reste der Gruppe (crashpad_handler, haengende Kinder)
    if p.returncode:
        raise subprocess.CalledProcessError(p.returncode, argv, out, err)
