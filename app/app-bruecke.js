/* InvestTimer-App (Capacitor): verbindet die Website mit den nativen Funktionen.
   - Relative Aufrufe (/api, /data) gehen an https://investtimer.net
   - Push-Mitteilungen ueber Apple (APNs) statt Web-Push
   - Premium-Kauf ueber Apple In-App-Kauf (RevenueCat), gleiche Nutzer-ID wie im Web */
(function () {
  const cfg = window.INVESTTIMER_APP || {};
  const basis = (cfg.api || "https://investtimer.net").replace(/\/$/, "");
  const echt = window.fetch.bind(window);
  window.fetch = (url, opt) => {
    if (typeof url === "string" && /^\/(api|data)\//.test(url)) url = basis + url;
    return echt(url, opt);
  };
  const C = () => window.Capacitor;
  const plugin = n => C() && C().Plugins && C().Plugins[n];
  if (!C() || !C().isNativePlatform || !C().isNativePlatform()) return;
  document.documentElement.classList.add("ist-app");

  function nutzer() {
    const s = window.InvestTimer && window.InvestTimer.session;
    try { return s && JSON.parse(atob(s.access_token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/"))).sub; } catch { return null; }
  }

  const plattform = C().getPlatform();
  // --- Push: iOS ueber APNs; Android erst mit Firebase-Konfiguration (cfg.fcm, Versand noch nicht gebaut) ---
  const P = () => (plattform === "ios" || cfg.fcm) ? plugin("PushNotifications") : null;
  const push = {
    async status() {
      const p = await P().checkPermissions();
      if (p.receive === "denied") return "blockiert";
      return p.receive === "granted" && localStorage.getItem("investtimer-apns") ? "aktiv" : "aus";
    },
    async einschalten() {
      let p = await P().checkPermissions();
      if (p.receive !== "granted") p = await P().requestPermissions();
      if (p.receive !== "granted") return null;
      return new Promise((ok, fehler) => {
        let h1, h2;
        const fertig = () => { h1 && h1.remove(); h2 && h2.remove(); };
        Promise.resolve(P().addListener("registration", t => { fertig(); localStorage.setItem("investtimer-apns", t.value); ok(t.value); })).then(h => h1 = h);
        Promise.resolve(P().addListener("registrationError", e => { fertig(); fehler(e); })).then(h => h2 = h);
        P().register();
      });
    },
    async aus() { const t = localStorage.getItem("investtimer-apns"); localStorage.removeItem("investtimer-apns"); return t; }
  };
  if (P()) P().addListener("pushNotificationReceived", () => window.dispatchEvent(new Event("investtimer-push-angekommen")));
  if (P()) P().addListener("pushNotificationActionPerformed", () => window.InvestTimer && window.InvestTimer.loadLive && window.InvestTimer.loadLive(true));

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
  async function abmelden() { if (rcNutzer && RC()) { try { await RC().logOut(); } catch {} } rcNutzer = null; await push.aus(); }

  // Apple-Abos verwalten: Systemseite der Apple-ID oeffnen
  async function verwaltenApple() { try { await (await rc()).showManageSubscriptions(); } catch { location.href = "https://apps.apple.com/account/subscriptions"; } }

  // --- Homescreen-Widget: zuletzt angezeigter Wert in die App Group (WidgetBruecke, App-eigenes Plugin) ---
  const W = () => plugin("WidgetBruecke");
  function widgetSpeichern() {
    const it = window.InvestTimer;
    if (!W() || !it) return;
    const live = it.member && !it.premiumSperre ? (it.live || it.gespeichert) : null;
    const d = live || it.pub;
    if (!d || typeof d.rounded !== "number") return;
    W().speichern({ wert: d.rounded, stand: live ? (d.berechnetUm || d.asOf || "") : (d.asOf || ""), live: !!live,
      sprache: document.documentElement.lang === "en" ? "en" : "de", api: basis,
      token: live && it.session ? it.session.access_token : "" }).catch(() => {});
  }
  document.addEventListener("investtimer:update", widgetSpeichern);
  // Nach dem Oeffnen (auch aus dem Widget) sofort neu laden
  const A = plugin("App");
  const neuLaden = () => window.InvestTimer && window.InvestTimer.loadLive && window.InvestTimer.loadLive(true);
  if (A) {
    A.addListener("appStateChange", s => { if (s && s.isActive) neuLaden(); });
    A.addListener("appUrlOpen", () => neuLaden());
  }

  // Kauf-Strecke: fertig gebaut, aber nur aktiv, wenn die App mit IT_APP_KAUF=1 gebaut wurde (Konstante im App-Paket,
  // KEIN Fernschalter, App-Review-Regel 2.3.1). Einschalten nur per App-Update mit Review.
  const kaufAn = cfg.kauf === true;
  const kaufenGeprueft = t => { if (!kaufAn) return Promise.reject("zahlung_inaktiv"); return kaufen(t); };
  const wiederherstellenGeprueft = () => kaufAn ? wiederherstellen() : Promise.reject("zahlung_inaktiv");
  async function abmeldenMitWidget() { await abmelden(); if (W()) { try { await W().leeren(); } catch {} } }
  window.InvestTimerApp = { push: P() ? push : null, kaufen: kaufenGeprueft, wiederherstellen: wiederherstellenGeprueft,
    abmelden: abmeldenMitWidget, verwaltenApple,
    kaufBereit: kaufAn && !!((plattform === "android" ? cfg.revenuecatGoogle : cfg.revenuecatApple) && RC()), plattform };
})();
