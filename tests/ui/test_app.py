"""App-Paket (app/www, gebaut mit app/bauen.mjs) wie in der iOS-App: Capacitor nachgespielt, API-Adresse https://investtimer.net auf die
Testumgebung umgeleitet (es geht kein Aufruf nach draussen). Prueft fuer App 1.0:
- nirgends Preise, Testphase, Stripe, Premium oder Abo, auch wenn der Server Bezahlschranke/Premium-Pflicht meldet
- keine Web-Hinweise (Safari, Home-Bildschirm, App installieren)
- KI: vor der Zustimmung keine Uebertragung, "Nicht jetzt" uebertraegt nichts, "Einverstanden" einmal, im Konto widerrufbar, de und en
- Teilen: Bilder ueber den nativen Weg, Link auf investtimer.net
Aufruf: <playwright-python> tests/ui/test_app.py [ordner fuer Bilder]"""
import asyncio, base64, os, re, subprocess, sys, urllib.error, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import harness
from playwright.async_api import async_playwright
SHOT = Path(sys.argv[1]) if len(sys.argv) > 1 else None
WWW = harness.ROOT / 'app' / 'www'
KAUF = re.compile(r'Premium|Stripe|Testphase|trial|€|\bAbo\b|Abonn|Subscri|\bTarif', re.I)
WEB = re.compile(r'Safari|Home-Bildschirm|Home Screen|App installieren|Install app|Chrome|Browser', re.I)
fehler = []


def pruefe(bed, text):
    print(('ok   ' if bed else 'FEHL ') + text)
    if not bed:
        fehler.append(text)


NATIV = """(()=>{const l={};const nichts=async()=>({});
window.__geteilt=[];
window.Capacitor={isNativePlatform:()=>true,getPlatform:()=>'ios',Plugins:{
 PushNotifications:{checkPermissions:async()=>({receive:'granted'}),requestPermissions:async()=>({receive:'granted'}),addListener:(n,f)=>{l[n]=f;return {remove(){}}},register:async()=>{l.registration&&l.registration({value:'ab12'})}},
 App:{addListener:()=>({remove(){}})},WidgetBruecke:{speichern:async d=>{window.__widget=d},leeren:nichts},
 CapacitorHttp:{request:o=>window.__nativHttp(o)}}};
Object.defineProperty(navigator,'canShare',{value:()=>true,configurable:true});
Object.defineProperty(navigator,'share',{value:async d=>{window.__geteilt.push({text:d.text,n:d.files.length,groesse:d.files[0].size})},configurable:true});
})()"""
TEXT = "()=>{const d=document.querySelector('dialog[open]');return document.body.innerText+' '+(d?d.innerText:'')}"
CORS = {'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': 'Authorization, Content-Type', 'Access-Control-Allow-Methods': 'GET, POST, PATCH, DELETE, OPTIONS'}


async def main():
    subprocess.run(['node', 'bauen.mjs'], cwd=harness.ROOT / 'app', check=True, stdout=subprocess.DEVNULL,
                   env={**os.environ, 'PATH': '/opt/node22/bin:' + os.environ['PATH'], 'IT_APP_KAUF': '0'})
    srv, url = harness.starten(WWW)

    def holen(ziel, methode='GET', kopf=None, daten=None):
        r = urllib.request.Request(url.rstrip('/') + ziel, method=methode, data=daten, headers={k: v for k, v in (kopf or {}).items() if k.lower() in ('authorization', 'content-type')})
        try:
            with urllib.request.urlopen(r, timeout=20) as a:
                return a.status, a.headers.get('Content-Type') or 'application/json', a.read(), a.geturl()
        except urllib.error.HTTPError as a:
            return a.code, a.headers.get('Content-Type') or 'application/json', a.read(), ziel

    async def api(route):
        q = route.request
        if q.method == 'OPTIONS':
            return await route.fulfill(status=204, headers=CORS)
        s, typ, roh, _ = await asyncio.to_thread(holen, q.url.split('investtimer.net', 1)[1], q.method, q.headers, q.post_data_buffer)
        await route.fulfill(status=s, headers={**CORS, 'Content-Type': typ}, body=roh)

    async def nativ_http(o):
        s, typ, roh, wohin = await asyncio.to_thread(holen, o['url'].split('investtimer.net', 1)[1], o.get('method', 'GET'), o.get('headers'))
        daten = base64.b64encode(roh).decode() if o.get('responseType') == 'blob' else roh.decode('utf-8', 'replace')
        return {'status': s, 'data': daten, 'url': 'https://investtimer.net/' + wohin.replace(url, '').lstrip('/')}

    chats = lambda: sum(1 for a in harness.ZUSTAND['aufrufe'] if a[0] == 'POST' and a[1] == '/api/chat')
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
        for sp in ('de', 'en'):
            harness.ZUSTAND.update(pflicht=False, chat_status=200, frei={'verbraucht': False, 'ausgelastet': False}, teilen_aktuell=True)
            ctx = await b.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, device_scale_factor=2 if SHOT else 1)
            await harness.supabase_route(ctx)
            await ctx.route('https://investtimer.net/**', api)
            await ctx.expose_function('__nativHttp', nativ_http)
            await ctx.add_init_script(NATIV)
            pg = await ctx.new_page(); js = []
            pg.on('pageerror', lambda e: js.append(str(e)))
            pg.on('console', lambda m: js.append(m.text) if m.type == 'error' and 'status of 403' not in m.text else None)

            async def bild(name):
                if SHOT:
                    await pg.screenshot(path=str(SHOT / f'app_{name}_{sp}.png'))

            async def ansicht(h):
                await pg.evaluate("h=>{location.hash=h}", h); await pg.wait_for_timeout(700)
                return await pg.evaluate(TEXT)

            async def sprache():   # nach jedem Laden neu waehlen
                await pg.evaluate("s=>{const h=document.querySelector('#header-language');h.value=s;h.dispatchEvent(new Event('change',{bubbles:true}))}", sp)
                await pg.wait_for_timeout(200)
                pruefe(await pg.evaluate('document.documentElement.lang') == sp, f'{sp}: Sprache aktiv')

            await pg.goto(url)   # ausgeloggt
            await pg.wait_for_timeout(1000)
            await sprache()
            texte = {'ausgeloggt ' + h: await ansicht(h) for h in ('', 'ki', 'verlauf', 'konto')}
            await pg.goto(url + 'index.html' + harness.LOGIN_HASH); await pg.wait_for_timeout(1500); await sprache()
            for h in ('', 'aufbau', 'verlauf', 'ki', 'konto', 'feedback'):
                texte[h or 'start'] = await ansicht(h)
            await ansicht('faq')
            for i in range(await pg.locator('[data-faq]').count()):
                k = pg.locator('[data-faq]').nth(i)
                if await k.get_attribute('aria-expanded') == 'false':
                    await k.click()
                texte['faq %d' % i] = await pg.evaluate(TEXT)
            await ansicht('konto')
            await pg.click('[data-konto="loeschen"]'); await pg.wait_for_timeout(500)
            texte['mein konto'] = await pg.evaluate(TEXT); await bild('meinkonto')
            await pg.click('#close-konto')
            await pg.click('[data-konto="alarme"], [data-konto="alarm-neu"]'); await pg.wait_for_timeout(700)
            texte['alarme'] = await pg.evaluate(TEXT); await bild('alarme')
            await pg.keyboard.press('Escape')
            for regel, name in ((KAUF, 'Kauf-Hinweis'), (WEB, 'Web-Hinweis')):
                treffer = [(k, regel.search(v).group(0), v[max(0, regel.search(v).start() - 40):regel.search(v).end() + 40].replace('\n', ' ')) for k, v in texte.items() if regel.search(v)]
                pruefe(not treffer, f'{sp}: kein {name} in {len(texte)} Ansichten {treffer[:3]}')
            pruefe(len(texte) >= 20 and all(len(v) > 80 for v in texte.values()), f'{sp}: alle Ansichten haben Inhalt')

            # KI-Zustimmung
            harness.ZUSTAND['aufrufe'].clear()
            await ansicht('ki')
            await pg.fill('#ki-eingabe', 'Warum steht der Wert so?'); await pg.press('#ki-eingabe', 'Enter'); await pg.wait_for_timeout(400)
            d = await pg.evaluate("()=>{const d=document.querySelector('#ki-zustimmung');return d?{t:d.innerText,l:d.querySelector('a').href}:null}")
            pruefe(bool(d) and 'Anthropic' in d['t'] and 'USA' in d['t'] and d['l'] == 'https://investtimer.net/datenschutz.html', f'{sp}: Zustimmung erscheint mit Anbieter, Land und Datenschutz-Link')
            pruefe(bool(d) and all(x in d['t'] for x in (('Einverstanden', 'Nicht jetzt') if sp == 'de' else ('I agree', 'Not now'))), f'{sp}: beide Knöpfe')
            await bild('zustimmung')
            await pg.click('[data-ki-wahl="nein"]'); await pg.wait_for_timeout(600)
            pruefe(chats() == 0 and await pg.locator('#ki-zustimmung').count() == 0, f'{sp}: "Nicht jetzt" überträgt nichts')
            pruefe(await pg.input_value('#ki-eingabe') == 'Warum steht der Wert so?', f'{sp}: Frage bleibt im Eingabefeld')
            sperre = await pg.evaluate("()=>fetch('/api/chat',{method:'POST',body:'{}'}).then(()=>'durch',()=>'gesperrt')")
            pruefe(sperre == 'gesperrt' and chats() == 0, f'{sp}: Aufruf ohne Zustimmung ist auch direkt gesperrt')
            t = await ansicht('konto')
            pruefe(('Noch keine Zustimmung' if sp == 'de' else 'No consent yet') in t, f'{sp}: Konto zeigt "keine Zustimmung"')
            await ansicht('ki')
            await pg.press('#ki-eingabe', 'Enter'); await pg.wait_for_timeout(400)
            await pg.click('[data-ki-wahl="ja"]'); await pg.wait_for_timeout(1500)
            pruefe(chats() == 1, f'{sp}: nach "Einverstanden" genau eine Übertragung ({chats()})')
            await bild('antwort')
            await pg.locator('[data-frage]').last.click(); await pg.wait_for_timeout(200)
            await pg.press('#ki-eingabe', 'Enter'); await pg.wait_for_timeout(1300)
            pruefe(await pg.locator('#ki-zustimmung').count() == 0 and chats() == 2, f'{sp}: zweite Frage ohne neue Abfrage ({chats()})')
            await ansicht('konto'); await pg.locator('[data-ki-konto="aus"]').scroll_into_view_if_needed(); await bild('konto_ki')
            await pg.click('[data-ki-konto="aus"]'); await pg.wait_for_timeout(500)
            pruefe(await pg.locator('[data-ki-konto="an"]').count() == 1 and not await pg.evaluate('InvestTimerApp.ki.erlaubt()'), f'{sp}: im Konto widerrufen')

            # Teilen
            await ansicht(''); await pg.wait_for_timeout(1500)
            await pg.locator('.teilen-knopf:visible').first.click(); await pg.wait_for_timeout(1200)
            g = await pg.evaluate('window.__geteilt')
            pruefe(bool(g) and g[0]['groesse'] > 5000 and 'https://investtimer.net/s/' in g[0]['text'] and 'localhost' not in g[0]['text'], f'{sp}: Teilen mit Bild und Link auf investtimer.net {str(g)[:160]}')
            pruefe((await pg.evaluate('window.__widget') or {}).get('live') is True, f'{sp}: Widget bekommt den aktuellen Wert')

            # Server meldet Bezahlschranke und Premium-Pflicht: App 1.0 zeigt trotzdem nichts vom Kauf
            harness.ZUSTAND['pflicht'] = True
            await pg.reload(); await pg.wait_for_timeout(1500); await sprache()
            texte = {h or 'start': await ansicht(h) for h in ('', 'verlauf', 'ki', 'konto')}
            await pg.click('[data-konto="passwort"]'); await pg.wait_for_timeout(500); texte['mein konto'] = await pg.evaluate(TEXT)
            treffer = [(k, KAUF.search(v).group(0)) for k, v in texte.items() if KAUF.search(v)]
            pruefe(not treffer, f'{sp}: Premium-Pflicht am Server: kein Kauf-Hinweis {treffer}')
            # Zusage der Datenschutzerklaerung: beim Abmelden verschwindet der Zugangsschluessel aus dem Widget-Speicher
            harness.ZUSTAND['pflicht'] = False
            await pg.reload(); await pg.wait_for_timeout(1500)
            vorher = (await pg.evaluate('window.__widget') or {}).get('token')
            await ansicht('konto'); await pg.click('[data-konto="abmelden"]'); await pg.wait_for_timeout(700)
            pruefe(bool(vorher) and (await pg.evaluate('window.__widget')).get('token') == '', f'{sp}: Abmelden löscht den Zugangsschlüssel im Widget')
            pruefe(not js, f'{sp}: keine Fehler in der Konsole {js[:3]}')
            await ctx.close()
        await b.close()
    srv.shutdown()
    print('SUMME', 'ok' if not fehler else f'{len(fehler)} Fehler')
    sys.exit(1 if fehler else 0)

asyncio.run(main())
