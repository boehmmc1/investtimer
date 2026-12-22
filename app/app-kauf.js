/* Kauf ueber Apple/Google (RevenueCat), gleiche Nutzer-ID wie im Web. Liegt nur im App-Paket, wenn mit IT_APP_KAUF=1 gebaut wurde
   (bauen.mjs, capacitor.config.js). App 1.0 enthaelt weder diese Datei noch das RevenueCat-Paket. */
window.InvestTimerKauf = function ({ cfg, nutzer, plugin, plattform }) {
  // --- Kauf (RevenueCat / Apple) ---
  const RC = () => plugin("Purchases");
  let rcNutzer = null;
  async function rc() {
    const uid = nutzer();
    if (!uid) throw "login";
    const schluessel = plattform === "android" ? cfg.revenuecatGoogle : cfg.revenuecatApple;
    if (!schluessel || !RC()) throw "zahlung_inaktiv";
    if (!rcNutzer) await RC().configure({ apiKey: schluessel, appUserID: uid });
    else if (rcNutzer !== uid) await RC().logIn({ appUserID: uid });
    rcNutzer = uid;
    return RC();
  }
  async function kaufen(tarif) {
    const p = await rc();
    const angebote = await p.getOfferings();
    const paket = angebote && angebote.current && angebote.current.availablePackages
      .find(x => x.packageType === (tarif === "jaehrlich" ? "ANNUAL" : "MONTHLY"));
    if (!paket) throw "zahlung_inaktiv";
    try { await p.purchasePackage({ aPackage: paket }); }
    catch (e) { if (e && (e.userCancelled || String(e.code) === "1")) throw "abbruch"; throw e; }
  }
  async function wiederherstellen() { await (await rc()).restorePurchases(); }
  async function abmelden() { if (rcNutzer && RC()) { try { await RC().logOut(); } catch {} } rcNutzer = null; }

  // Apple-Abos verwalten: Systemseite der Apple-ID oeffnen
  async function verwaltenApple() { try { await (await rc()).showManageSubscriptions(); } catch { location.href = "https://apps.apple.com/account/subscriptions"; } }
  const bereit = () => !!((plattform === "android" ? cfg.revenuecatGoogle : cfg.revenuecatApple) && RC());
  return { kaufen, wiederherstellen, abmelden, verwaltenApple, bereit };
};
