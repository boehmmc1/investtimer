"""Regeln fuer Browser-Tests auf dem Live-Server (Auftrag 25.11.2026, Speicher):
- nie zwei Testlaeufe gleichzeitig (Sperre /tmp/investtimer-browsertest.lock),
- nie gleichzeitig mit dem Volafly-Scraper (Sperre /tmp/volafly_scraper.lock, Start alle :00/:30 per Cron),
- nach jedem Test Test-Chrome sicher beenden (nur Playwright-Profile, nie der Chrome des Scrapers)."""
import fcntl, os, signal, subprocess, time

SCRAPER_LOCK = '/tmp/volafly_scraper.lock'
TEST_LOCK = '/tmp/investtimer-browsertest.lock'
_halter = None


def nachrangig():
    """Live hat Vorrang (Nachtrag 03.12.2026 abends): Testprozess samt Browsern mit niedriger CPU- und Platten-Prioritaet."""
    try:
        if os.nice(0) < 10:
            os.nice(10 - os.nice(0))
        subprocess.run(['ionice', '-c2', '-n7', '-p', str(os.getpid())], capture_output=True, timeout=5)
    except Exception:
        pass


NACHT_UTC = (21, 6)  # schwere Testlaeufe nur 21:00-06:00 UTC (22-07 Uhr deutscher Winterzeit)


def nur_nachts(name):
    """Schwere Laeufe (E2E, Abhakliste, alle QA-Bloecke, Lasttest) tagsueber nicht starten, ausser IT_TAGSUEBER=1.
    Server-Last 03.12.2026 14:12 UTC 102 % je Kern durch Testlaeufe; live hat Vorrang."""
    h = time.gmtime().tm_hour
    if (NACHT_UTC[1] <= h < NACHT_UTC[0]) and os.environ.get('IT_TAGSUEBER') != '1':
        raise SystemExit('%s: schwerer Testlauf nur nachts (%02d:00-%02d:00 UTC), jetzt %02d Uhr UTC - verschoben (IT_TAGSUEBER=1 erzwingt)'
                         % (name, NACHT_UTC[0], NACHT_UTC[1], h))


def exklusiv():
    """Sperre fuer den ganzen Lauf; wartet, falls schon ein Testlauf laeuft."""
    global _halter
    if _halter:
        return
    nachrangig()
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


DAUER_DATEI = os.environ.get('IT_TESTDAUER', '/var/lib/investtimer/testdauer.json')


def dauer_erwartet(name, std_s=180):
    """Gemessene Dauer eines Tests in Sekunden (gleitender Mittelwert der letzten Laeufe), sonst std_s."""
    import json
    try:
        with open(DAUER_DATEI) as f:
            return float(json.load(f).get(name, std_s))
    except (OSError, ValueError):
        return std_s


def dauer_merken(name, sekunden):
    import json
    try:
        with open(DAUER_DATEI) as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    alt = d.get(name)
    d[name] = round(sekunden if alt is None else 0.5 * alt + 0.5 * sekunden, 1)
    try:
        os.makedirs(os.path.dirname(DAUER_DATEI), exist_ok=True)
        with open(DAUER_DATEI + '.tmp', 'w') as f:
            json.dump(d, f, indent=1, sort_keys=True)
        os.replace(DAUER_DATEI + '.tmp', DAUER_DATEI)
    except OSError:
        pass


def warten_auf_ruhe(dauer_min=4):
    """Wartet, bis der Scraper nicht laeuft und der naechste Scraper-Start (Cron :00 und :30, Lauf ca. 4 Min. unter Sperre)
    erst nach dauer_min Minuten kommt. Nachtrag 03.12.2026 abends: statt fester Fenster (Minute 6-25 und 4 Min. Puffer je Test)
    zaehlt die Sperre des Scrapers und die gemessene Dauer des naechsten Tests - kurze Tests laufen ohne Wartezeit durch."""
    dauer_min = min(dauer_min, 25)  # laengere Laeufe passen nie ganz zwischen zwei Starts: dann direkt nach dem Scraper beginnen
    ende, gemeldet = time.time() + 1800, 0  # Abbruchregel E-21: hoechstens 30 Min. warten, Lebenszeichen alle 5 Min.
    while True:
        lt = time.localtime()
        rest = 30 - (lt.tm_min % 30) - lt.tm_sec / 60.0  # Minuten bis zum naechsten Scraper-Start
        if not scraper_aktiv() and lt.tm_min % 30 >= 1 and rest > dauer_min + 0.5:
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
