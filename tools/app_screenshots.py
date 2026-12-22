#!/usr/bin/env python3
"""App-Store-Screenshots automatisch (Auftrag D, 07.12.2026): iPhone 6,9" (1320 x 2868) und 6,5" (1242 x 2688), angemeldet wie in
der App (live-Verhalten: alles live), mit der nachgespielten API aus tests/ui/harness.py (feste, ruhige Testwerte, keine echten Konten).
Ausgabe: docs/app-store-bilder/<groesse>/<nr>-<ansicht>.png
Aufruf: <playwright-python> tools/app_screenshots.py"""
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests" / "ui"))
import harness  # noqa: E402
from playwright.async_api import async_playwright  # noqa: E402

GROESSEN = {"6.9": (440, 956), "6.5": (414, 896)}   # Punkte; x3 = Pixel laut App Store Connect
STICHTAG = "2026-11-18"   # die Bilder liegen im oeffentlichen Repo: nur ein Tag, der auch ohne Anmeldung schon sichtbar ist (30-Tage-Regel)
ANSICHTEN = [("1-marktstress", ""), ("2-verlauf", "#verlauf"), ("3-ki", "#ki"), ("4-konto-alarme", "#konto")]


async def main():
    assert STICHTAG <= harness.stress_json()["publicSnapshot"]["asOf"], "Stichtag noch nicht oeffentlich"
    alle = harness.HIST()
    bis = {**alle, **harness.HIST_BIS(alle, STICHTAG)}
    wert = next(p[1] for p in bis["taeglich"] if p[0] == STICHTAG)
    harness.HIST = lambda: bis
    tag = json.load(open("/var/lib/investtimer/data/history.json"))[STICHTAG]
    harness.aktuell = lambda: {**tag, "bloecke": {"volatility": 58.4, "price": 46.0, "positioning": 47.6}}   # Teilwerte: feste Testwerte
    harness.ALARME.stand("letzter_wert", wert)
    srv, url = harness.starten()
    aus = ROOT / "docs" / "app-store-bilder"
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        for name, (w, h) in GROESSEN.items():
            ziel = aus / name
            ziel.mkdir(parents=True, exist_ok=True)
            ctx = await b.new_context(viewport={"width": w, "height": h}, device_scale_factor=3, is_mobile=True, has_touch=True,
                                      locale="de-DE", timezone_id="Europe/Berlin")
            await harness.supabase_route(ctx)
            # wie in der App: Bruecke vorhanden (kein "App installieren", Push ueber APNs), Kauf aus (App 1.0)
            await ctx.add_init_script("window.InvestTimerApp={plattform:'ios',kaufBereit:false,"
                                      "push:{status:async()=>'aktiv',einschalten:async()=>'t',aus:async()=>null},kaufen:()=>Promise.reject('zahlung_inaktiv'),"
                                      "wiederherstellen:()=>Promise.reject('zahlung_inaktiv'),abmelden:async()=>{},verwaltenApple:async()=>{}};"
                                      "document.addEventListener('DOMContentLoaded',()=>document.documentElement.classList.add('ist-app'))")
            pg = await ctx.new_page()
            await pg.goto(url + harness.LOGIN_HASH)
            await pg.wait_for_timeout(2500)
            assert await pg.evaluate("window.InvestTimer.member&&!!window.InvestTimer.live"), "nicht angemeldet"
            for datei, hash_ in ANSICHTEN:
                await pg.evaluate("h=>{location.hash=h||'';window.scrollTo(0,0)}", hash_)
                await pg.wait_for_timeout(1500)
                await pg.screenshot(path=str(ziel / (datei + ".png")))
                print(ziel / (datei + ".png"))
            await ctx.close()
        await b.close()
    srv.shutdown()


asyncio.run(main())
