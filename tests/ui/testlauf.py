"""Regeln fuer Browser-Tests auf dem Live-Server (Auftrag 25.11.2026, Speicher):
- nie zwei Testlaeufe gleichzeitig (Sperre /tmp/investtimer-browsertest.lock),
- nie gleichzeitig mit dem Volafly-Scraper (Sperre /tmp/volafly_scraper.lock, Start alle :00/:30 per Cron),
- nach jedem Test Test-Chrome sicher beenden (nur Playwright-Profile, nie der Chrome des Scrapers)."""
import fcntl, os, signal, subprocess, time

SCRAPER_LOCK = '/tmp/volafly_scraper.lock'
TEST_LOCK = '/tmp/investtimer-browsertest.lock'
_halter = None


def exklusiv():
    """Sperre fuer den ganzen Lauf; wartet, falls schon ein Testlauf laeuft."""
    global _halter
    if _halter:
        return
    _halter = open(TEST_LOCK, 'w')
    ende, gemeldet = time.time() + 3600, 0  # Abbruchregel E-21: hoechstens 60 Min. auf einen anderen Testlauf warten
    while True:
        try:
            fcntl.flock(_halter, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if time.time() > ende:
                raise TimeoutError("Testsperre seit 60 Min. belegt (anderer Testlauf haengt?)")
            if time.time() - gemeldet > 300:
                print("warte auf Testsperre (anderer Testlauf) ...", flush=True)
                gemeldet = time.time()
            time.sleep(10)


def scraper_aktiv():
    try:
        with open(SCRAPER_LOCK, 'a') as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(f, fcntl.LOCK_UN)
        return False
    except BlockingIOError:
        return True
    except OSError:
        return False


def warten_auf_ruhe(dauer_min=4):
    """Wartet, bis der Scraper nicht laeuft und in den naechsten dauer_min Minuten keiner startet (Cron :00 und :30)."""
    ende, gemeldet = time.time() + 1800, 0  # Abbruchregel E-21: hoechstens 30 Min. warten, Lebenszeichen alle 5 Min.
    while True:
        m = time.localtime().tm_min % 30
        if not scraper_aktiv() and m <= 30 - dauer_min - 1 and m >= 6:
            return
        if time.time() > ende:
            raise TimeoutError("kein ruhiges Zeitfenster in 30 Min. (Scraper laeuft durchgehend?)")
        if time.time() - gemeldet > 300:
            print("warte auf Scraper-freies Fenster (%d Min.) ..." % dauer_min, flush=True)
            gemeldet = time.time()
        time.sleep(15)


def _eltern():
    e = {}
    for d in os.listdir('/proc'):
        if d.isdigit():
            try:
                with open('/proc/%s/stat' % d) as f:
                    e[int(d)] = int(f.read().rsplit(')', 1)[1].split()[1])
            except (OSError, IndexError, ValueError):
                pass
    return e


def chrome_aufraeumen():
    """Beendet uebrig gebliebene Test-Chromes (Playwright-Profile unter /tmp/playwright*); der Scraper nutzt ~/.config/google-chrome.
    Nur verwaiste: Chromes, ueber denen noch ein laufender Playwright-Treiber haengt, gehoeren zu einem anderen laufenden Test
    (z. B. QA-Block Datenschutz) und bleiben stehen (QA 03.12.2026: sonst TargetClosedError im fremden Lauf)."""
    r = subprocess.run(['pgrep', '-f', '--', '--user-data-dir=/tmp/playwright'], capture_output=True, text=True)
    treiber = set(int(x) for x in subprocess.run(['pgrep', '-f', 'run-driver'], capture_output=True, text=True).stdout.split())
    eltern = _eltern()
    for pid in r.stdout.split():
        try:
            pid = int(pid)
        except ValueError:
            continue
        x, n = pid, 0
        while x > 1 and x not in treiber and n < 50:
            x, n = eltern.get(x, 1), n + 1
        if x in treiber:
            continue
        try:
            os.kill(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
