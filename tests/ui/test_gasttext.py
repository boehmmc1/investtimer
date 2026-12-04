"""Gasttexte je nach Premium-Pflicht (Befund Michel 04.12.2026, P2).

Mit IT_PREMIUM_PFLICHT=1 (test) verspricht keine Gast-Stelle "live nach Anmeldung": Hinweiszeile "Mit Premium siehst du alles live."
mit "Premium ansehen" (oeffnet den Premium-Dialog, ohne das Wort "kostenlos"), Aufbau-Karte, FAQ, Konto-Reiter und Teilen-Band ebenso.
Ohne Premium-Pflicht (live heute) bleibt alles wie bisher: "Angemeldet siehst du alles live." mit "Anmelden".
Beide Varianten werden frisch gebaut (Schalter ueber die Umgebung, schalter() liest sie vor der .env)."""
import asyncio, os, shutil, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import harness
from playwright.async_api import async_playwright
ROOT = Path(__file__).resolve().parents[2]
fehler = []


def pruefe(bed, text):
    print(('ok   ' if bed else 'FEHL ') + text)
    if not bed: fehler.append(text)


def bauen(ziel, pflicht):
    shutil.copytree(ROOT / 'public', ziel, dirs_exist_ok=True)
    env = dict(os.environ, IT_PREMIUM_PFLICHT=pflicht, IT_PAYWALL=pflicht, IT_KOSTENLOS=pflicht, IT_ENV_DATEI='/dev/null')
    env.pop('IT_TESTUMGEBUNG', None)
    subprocess.run([sys.executable, str(ROOT / 'tools/build_v12.py'), str(ROOT / 'source/InvestTimer_UI_Signalbogen_v1.3.html'), str(ziel),
                    '--anmeldung=' + str(ROOT / 'deploy/supabase.json')], check=True, capture_output=True, env=env)


ERWARTET = {
    '1': {'de': ('Mit Premium siehst du alles live.', 'Premium ansehen', 'live mit Premium', 'Mit Premium siehst du den aktuellen Wert.',
                 'Melde dich an. Mit Premium', 'Premium ansehen'),
          'en': ('See everything live with Premium.', 'See Premium', 'live with Premium', 'With Premium, you see the latest score.',
                 'Sign in. With Premium', 'See Premium')},
    '0': {'de': ('Angemeldet siehst du alles live.', 'Anmelden', 'live nach Anmeldung', 'Nach der Anmeldung siehst du den aktuellen Wert.',
                 'Melde dich an, um den aktuellen Wert', 'Kostenlos registrieren'),
          'en': ('Sign in to see everything live.', 'Sign in', 'live after sign-in', 'After you sign in, you see the latest score.',
                 'Sign in to see the latest reading', 'Sign up free')},
}
ZEILE = "(()=>{const z=document.querySelector('#zeitversatz-zeile');return z&&!z.hidden?z.innerText:''})()"


async def main():
    tmp = Path(tempfile.mkdtemp(prefix='it-gasttext-'))
    for pflicht in ('1', '0'):
        bauen(tmp / pflicht, pflicht)
    async with async_playwright() as p:
        br = await p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
        for pflicht in ('1', '0'):
            srv, url = harness.starten(tmp / pflicht)
            for sp in ('de', 'en'):
                t = '%s %s' % ('Premium-Pflicht' if pflicht == '1' else 'ohne Pflicht', sp)
                hinweis, knopf, karte, faq, konto, band = ERWARTET[pflicht][sp]
                ctx = await br.new_context(viewport={'width': 390, 'height': 844})
                await harness.supabase_route(ctx)
                await ctx.route('**/teilen/live/*/manifest.json', lambda r: r.fulfill(status=200, content_type='application/json',
                                body='{"wert": 42, "stand": "2026-11-04T12:00:00Z", "datum": "2026-11-04"}'))
                pg = await ctx.new_page(); js = []
                pg.on('pageerror', lambda e: js.append(str(e)))
                await pg.goto(url + '?geteilt=wert&st=2026-11-04T1200'); await pg.wait_for_timeout(1500)
                if sp == 'en':
                    await pg.evaluate("(()=>{const s=document.querySelector('#language');s.value='en';s.dispatchEvent(new Event('change',{bubbles:true}))})()")
                    await pg.wait_for_timeout(500)
                z = await pg.evaluate(ZEILE)
                pruefe(hinweis in z and z.strip().endswith(knopf), f'{t}: Hinweiszeile "{z.strip()}"')
                if pflicht == '1':
                    pruefe('kostenlos' not in z.lower() and 'free' not in z.lower(), f'{t}: Hinweiszeile ohne "kostenlos"')
                text = await pg.evaluate("document.body.innerText")
                pruefe(karte in text, f'{t}: Aufbau-Karte "{karte}"')
                b = await pg.evaluate("document.querySelector('[data-band-registrieren]')?.innerText||''")
                pruefe(band in b, f'{t}: Teilen-Band "{b}"')
                if pflicht == '1':
                    await pg.click('[data-band-registrieren]'); await pg.wait_for_timeout(800)
                    d = await pg.evaluate("document.querySelector('dialog[open]')?.innerText||''")
                    pruefe('PREMIUM' in d.upper(), f'{t}: Teilen-Band "{band}" oeffnet den Premium-Dialog')
                    await pg.keyboard.press('Escape'); await pg.wait_for_timeout(300)
                    vorher = await pg.evaluate("!!document.querySelector('dialog[open]')")
                    await pg.click('.zeitversatz-premium'); await pg.wait_for_timeout(800)
                    d = await pg.evaluate("document.querySelector('dialog[open]')?.innerText||''")
                    pruefe(not vorher and ('PREMIUM' in d.upper()), f'{t}: "{knopf}" oeffnet den Premium-Dialog')
                    await pg.keyboard.press('Escape'); await pg.wait_for_timeout(300)
                await pg.evaluate("location.hash='konto'"); await pg.wait_for_timeout(800)
                k = await pg.evaluate("document.querySelector('.konto-aus-satz')?.innerText||''")
                pruefe(konto in k, f'{t}: Konto-Reiter "{k}"')
                await pg.evaluate("location.hash='faq'"); await pg.wait_for_timeout(800)
                faqtext = await pg.evaluate("[...document.querySelectorAll('.faq-antwort')].map(e=>e.textContent).join(' ')")
                pruefe(faq in faqtext, f'{t}: FAQ "{faq}"')
                pruefe(not js, f'{t}: keine JS-Fehler {js[:2]}')
                await ctx.close()
            srv.shutdown()
        await br.close()
    shutil.rmtree(tmp, ignore_errors=True)
    print('FEHLER:', len(fehler))
    sys.exit(1 if fehler else 0)


asyncio.run(main())
