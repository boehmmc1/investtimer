"""Gewaehlte Sprache bleibt (Befund Michel 04.12.2026, P3): im Feedback auf Englisch umgestellt, nach dem Neuladen weiter Englisch.
Abgemeldet merkt sich der Browser die Wahl; angemeldet steht sie im Konto (Supabase user_metadata.sprache) und gilt auch auf einem
anderen Geraet (neuer Browser-Kontext ohne gespeicherte Wahl)."""
import asyncio, json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import harness
from playwright.async_api import async_playwright
fehler = []


def pruefe(bed, text):
    print(('ok   ' if bed else 'FEHL ') + text)
    if not bed: fehler.append(text)


KONTO = {'meta': {}, 'puts': 0}


async def supabase_mit_konto(ctx):
    async def antwort(route):
        r = route.request
        if '/auth/v1/user' in r.url:
            if r.method == 'PUT':
                KONTO['meta'].update(json.loads(r.post_data or '{}').get('data') or {}); KONTO['puts'] += 1
            return await route.fulfill(json={'id': 'u1', 'email': harness.EMAIL, 'created_at': '2026-11-16T09:12:00Z', 'user_metadata': KONTO['meta']})
        return await route.fulfill(json={})
    await ctx.route(re.compile(r'https://[a-z0-9]+\.supabase\.co/.*'), antwort)


async def umstellen(pg, sp):
    await pg.evaluate("sp=>{const h=document.querySelector('#header-language');h.value=sp;h.dispatchEvent(new Event('change',{bubbles:true}))}", sp)
    await pg.wait_for_timeout(600)


async def main():
    srv, url = harness.starten()
    async with async_playwright() as p:
        br = await p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
        # 1) abgemeldet: Wahl im Feedback, Neuladen
        ctx = await br.new_context(viewport={'width': 390, 'height': 844})
        await harness.supabase_route(ctx)
        pg = await ctx.new_page(); js = []
        pg.on('pageerror', lambda e: js.append(str(e)))
        await pg.goto(url + '#feedback'); await pg.wait_for_timeout(1500)
        await umstellen(pg, 'en')
        titel = await pg.inner_text('#feedback-titel')
        pruefe(titel == 'What can we do better?', f'abgemeldet: Feedback auf Englisch umgestellt ("{titel}")')
        await pg.reload(); await pg.wait_for_timeout(1500)
        lang = await pg.evaluate('document.documentElement.lang')
        titel = await pg.inner_text('#feedback-titel')
        pruefe(lang == 'en' and titel == 'What can we do better?', f'abgemeldet: nach Neuladen weiter Englisch (lang={lang}, "{titel}")')
        await umstellen(pg, 'de'); await pg.reload(); await pg.wait_for_timeout(1500)
        pruefe(await pg.evaluate('document.documentElement.lang') == 'de', 'abgemeldet: zurueck auf Deutsch bleibt Deutsch')
        pruefe(not js, f'abgemeldet: keine JS-Fehler {js[:2]}')
        await ctx.close()
        # 2) angemeldet: Wahl im Konto gespeichert
        ctx = await br.new_context(viewport={'width': 390, 'height': 844})
        await supabase_mit_konto(ctx)
        pg = await ctx.new_page(); js = []
        pg.on('pageerror', lambda e: js.append(str(e)))
        await pg.goto(url + harness.LOGIN_HASH); await pg.wait_for_timeout(1800)
        await pg.evaluate("location.hash='feedback'"); await pg.wait_for_timeout(600)
        await umstellen(pg, 'en'); await pg.wait_for_timeout(800)
        pruefe(KONTO['meta'].get('sprache') == 'en', f'angemeldet: Wahl im Konto gespeichert ({KONTO})')
        await pg.reload(); await pg.wait_for_timeout(1800)
        pruefe(await pg.evaluate('document.documentElement.lang') == 'en', 'angemeldet: nach Neuladen weiter Englisch')
        pruefe(not js, f'angemeldet: keine JS-Fehler {js[:2]}')
        await ctx.close()
        # 3) angemeldet auf einem anderen Geraet (leerer Browser-Speicher): Kontostand gilt
        ctx = await br.new_context(viewport={'width': 1280, 'height': 860})
        await supabase_mit_konto(ctx)
        pg = await ctx.new_page()
        await pg.goto(url + harness.LOGIN_HASH); await pg.wait_for_timeout(2500)
        pruefe(await pg.evaluate('document.documentElement.lang') == 'en', 'anderes Geraet, angemeldet: Sprache aus dem Konto (Englisch)')
        await ctx.close()
        # 4) Link mit ?lang=de hat Vorrang vor der gemerkten Wahl
        ctx = await br.new_context(viewport={'width': 390, 'height': 844})
        await harness.supabase_route(ctx)
        await ctx.add_init_script("try{localStorage.setItem('investtimer-sprache','en')}catch(e){}")
        pg = await ctx.new_page()
        await pg.goto(url + '?lang=de'); await pg.wait_for_timeout(1500)
        pruefe(await pg.evaluate('document.documentElement.lang') == 'de', 'Link ?lang=de hat Vorrang vor der gemerkten Wahl')
        await ctx.close()
        await br.close()
    print('FEHLER:', len(fehler))
    sys.exit(1 if fehler else 0)


asyncio.run(main())
