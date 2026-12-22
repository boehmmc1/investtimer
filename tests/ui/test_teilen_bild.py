"""Teilen-Bild ohne 404 (A2, QA 06./07.12.2026): Nach einer neuen Berechnung liegen die Bilder des Stands erst nach dem
Vorab-Timer (bis 5 Min.) als Datei vor. Die Seite fragt nur Dateien an, die /api/teilen/stand als vorhanden meldet (bilder),
sonst die API (rendert einmal, leitet auf die Datei). Geprueft: keine einzige 404, Bild im Dialog geladen, in beiden Faellen."""
import asyncio, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import harness
from playwright.async_api import async_playwright
fehler = []


def pruefe(bed, text):
    print(('ok   ' if bed else 'FEHL ') + text)
    if not bed: fehler.append(text)


async def main():
    srv, url = harness.starten()
    async with async_playwright() as p:
        br = await p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
        for fall, vorhanden in (('Vorab-Timer noch nicht gelaufen', []), ('Bild schon vorhanden', ['wert-quer-de', 'wert-hoch-de'])):
            harness.ZUSTAND['teilen_aktuell'] = True
            harness.ZUSTAND['teilen_bilder'] = vorhanden
            harness.ZUSTAND['teilen_bild'] = []
            ctx = await br.new_context(viewport={'width': 1280, 'height': 860})
            await harness.supabase_route(ctx)
            pg = await ctx.new_page(); fehl = []; js = []
            pg.on('response', lambda r: r.status >= 400 and fehl.append('%s %s' % (r.status, r.url)))
            pg.on('pageerror', lambda e: js.append(str(e)))
            await pg.goto(url + harness.LOGIN_HASH); await pg.wait_for_timeout(2000)
            await pg.click('.teilen-start .teilen-knopf'); await pg.wait_for_timeout(1500)
            d = await pg.evaluate("(()=>{const d=document.querySelector('.teilen-dialog');const i=d&&d.querySelector('.teilen-bild');"
                                  "return d&&d.open?{src:i?i.getAttribute('src'):'',w:i?i.naturalWidth:0}:null})()")
            pruefe(d and d['w'] > 0, f'{fall}: Dialog zeigt das Bild ({d})')
            pruefe(not fehl, f'{fall}: keine 404/Fehlerantwort {fehl[:3]}')
            api = harness.ZUSTAND.get('teilen_bild') or []
            if vorhanden:
                pruefe(not api and '/teilen/live/2026-11-20T1534/wert-quer-de.png' in (d or {}).get('src', ''), f'{fall}: Datei direkt, ohne API ({api})')
            else:
                pruefe(len(api) >= 1, f'{fall}: ueber die API gerendert ({api})')
            pruefe(not js, f'{fall}: keine JS-Fehler {js[:2]}')
            await ctx.close()
        harness.ZUSTAND['teilen_bilder'] = None
        harness.ZUSTAND['teilen_aktuell'] = False
        await br.close()
    print('FEHLER:', len(fehler))
    sys.exit(1 if fehler else 0)


asyncio.run(main())
