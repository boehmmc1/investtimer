/* InvestTimer-App (Capacitor): verbindet die Website mit den nativen Funktionen.
   - Relative Aufrufe (/api, /data) gehen an https://investtimer.net
   - Push-Mitteilungen ueber Apple (APNs) statt Web-Push
   - KI erst nach Zustimmung (je Konto, im Konto widerrufbar)
   - Kauf ueber Apple (RevenueCat) nur, wenn mit IT_APP_KAUF=1 gebaut: dann liegt app-kauf.js mit im Paket, sonst nicht */
(function () {
  const cfg = window.INVESTTIMER_APP || {};
  const basis = (cfg.api || "https://investtimer.net").replace(/\/$/, "");
  const echt = window.fetch.bind(window);
  const C = () => window.Capacitor;
  const plugin = n => C() && C().Plugins && C().Plugins[n];
  // Teilen-Bilder und ihr Verzeichnis sind Dateien der Website ohne CORS-Freigabe: ueber den nativen HTTP-Weg laden
  async function nativLaden(url, opt) {
    const methode = (opt && opt.method) || "GET", bild = /\.png($|\?)|\/api\/teilen\/bild/.test(url);
    const r = await plugin("CapacitorHttp").request({ url, method: methode, headers: (opt && opt.headers) || {}, responseType: bild ? "blob" : "json",
      connectTimeout: 12000, readTimeout: 20000 });
    const ok = r.status >= 200 && r.status < 300 && methode !== "HEAD";
    let inhalt = null;
    if (ok && bild) inhalt = Uint8Array.from(atob(r.data), z => z.charCodeAt(0));
    else if (ok) inhalt = typeof r.data === "string" ? r.data : JSON.stringify(r.data);
    const antwort = new Response(inhalt, { status: r.status, headers: { "Content-Type": bild ? "image/png" : "application/json" } });
    Object.defineProperty(antwort, "url", { value: r.url || url });
    return antwort;
  }
  window.fetch = (url, opt) => {
    if (typeof url === "string") {
      if (/^\/(api|data|teilen)\//.test(url)) url = basis + url;
      if (url === basis + "/api/chat" && !ki.erlaubt()) return Promise.reject(new Error("KI ohne Zustimmung"));   // zweite Sicherung
      if ((url.startsWith(basis + "/teilen/") || url.startsWith(basis + "/api/teilen/")) && plugin("CapacitorHttp")) return nativLaden(url, opt);
    }
    return echt(url, opt);
  };
  if (!C() || !C().isNativePlatform || !C().isNativePlatform()) return;
  document.documentElement.classList.add("ist-app");

  function nutzer() {
    const s = window.InvestTimer && window.InvestTimer.session;
    try { return s && JSON.parse(atob(s.access_token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/"))).sub; } catch { return null; }
  }

  // --- KI: Zustimmung vor der ersten Uebertragung an den Anbieter (App-Review 5.1.2(i)). Je Konto auf dem Geraet gemerkt, im Konto
  //     widerrufbar. Aendert sich der Inhalt wesentlich: KI_STAND erhoehen, dann fragt die App neu. Text: Entwurf, Freigabe durch Michel. ---
  const KI_STAND = 1, KI_KEY = "investtimer-ki-zustimmung";
  const en = () => document.documentElement.lang === "en";
  const KI_TEXT = { de: {
    titel: "Fragen an die KI senden?",
    wer: "Deine Fragen beantwortet eine KI des Anbieters Anthropic (Anthropic PBC, USA).",
    ja: "Übertragen werden deine Frage und die letzten Nachrichten dieses Gesprächs (höchstens sechs).",
    nein: "Dein Name und deine E-Mail-Adresse werden nicht übertragen. Bitte gib in deinen Fragen nichts Persönliches ein.",
    wahl: "Ohne Zustimmung wird nichts übertragen, der Rest der App funktioniert weiter. Widerrufen kannst du jederzeit unter „Konto“.",
    link: "Mehr im Datenschutz", ok: "Einverstanden", spaeter: "Nicht jetzt",
    block: "InvestTimer KI", an: "Zustimmung zur KI widerrufen", anText: "Du hast zugestimmt: Fragen gehen an Anthropic (USA).",
    aus: "KI erlauben", ausText: "Noch keine Zustimmung. Es wird nichts an die KI übertragen." }, en: {
    titel: "Send questions to the AI?",
    wer: "Your questions are answered by an AI from the provider Anthropic (Anthropic PBC, USA).",
    ja: "What is sent: your question and the latest messages of this conversation (six at most).",
    nein: "Your name and email address are not sent. Please don’t include personal details in your questions.",
    wahl: "Without your consent nothing is sent, and the rest of the app keeps working. You can withdraw consent any time under Account.",
    link: "More in the privacy policy (in German)", ok: "I agree", spaeter: "Not now",
    block: "InvestTimer AI", an: "Withdraw AI consent", anText: "You agreed: questions are sent to Anthropic (USA).",
    aus: "Allow the AI", ausText: "No consent yet. Nothing is sent to the AI." } };
  const kt = k => KI_TEXT[en() ? "en" : "de"][k];
  const kiLesen = () => { try { return JSON.parse(localStorage.getItem(KI_KEY)) || {}; } catch { return {}; } };
  function kiSetzen(ja) {
    const uid = nutzer(), alle = kiLesen();
    if (!uid) return;
    if (ja) alle[uid] = { stand: KI_STAND, am: new Date().toISOString() }; else delete alle[uid];
    localStorage.setItem(KI_KEY, JSON.stringify(alle));
    document.dispatchEvent(new Event("investtimer:update"));   // Konto-Ansicht neu zeichnen
  }
  let kiOffen = null;
  const ki = {
    erlaubt() { const uid = nutzer(), e = uid && kiLesen()[uid]; return !!(e && e.stand === KI_STAND); },
    fragen() {
      if (ki.erlaubt()) return Promise.resolve(true);
      if (kiOffen) return kiOffen;
      kiOffen = new Promise(fertig => {
        const d = document.createElement("dialog"), vorher = document.activeElement;
        d.className = "modal access-dialog"; d.id = "ki-zustimmung"; d.setAttribute("aria-labelledby", "ki-zustimmung-titel");
        d.innerHTML = '<div class="modal-top"><span class="eyebrow">' + kt("block").toUpperCase() + '</span></div>'
          + '<h2 id="ki-zustimmung-titel" tabindex="-1" style="outline:none">' + kt("titel") + "</h2><p>" + kt("wer") + "</p><p>" + kt("ja") + "</p><p>" + kt("nein") + "</p><p>" + kt("wahl")
          + '</p><p><a href="' + basis + '/datenschutz.html" target="_blank" rel="noopener" style="color:inherit">' + kt("link") + "</a></p>"
          + '<button type="button" class="primary full" data-ki-wahl="ja">' + kt("ok") + "</button>"
          + '<button type="button" class="text-button" data-ki-wahl="nein">' + kt("spaeter") + "</button>";
        const ende = ja => { d.close(); d.remove(); document.body.classList.remove("access-open"); kiOffen = null; if (ja) kiSetzen(true);
          if (vorher && vorher.focus) vorher.focus({ preventScroll: true }); fertig(ja); };
        d.addEventListener("cancel", e => { e.preventDefault(); ende(false); });
        d.addEventListener("click", e => { const b = e.target.closest("[data-ki-wahl]"); if (b) ende(b.dataset.kiWahl === "ja"); });
        document.body.append(d); d.showModal(); document.body.classList.add("access-open");
        d.querySelector("h2").focus({ preventScroll: true });
      });
      return kiOffen;
    },
    kontoBlock() {
      const an = ki.erlaubt();
      return '<div class="konto-block"><h3 class="konto-h">' + kt("block") + '</h3><ul class="konto-liste"><li><button type="button" class="konto-zeile" data-ki-konto="'
        + (an ? "aus" : "an") + '"><span class="konto-zeile-text"><b>' + kt(an ? "an" : "aus") + "</b><small>" + kt(an ? "anText" : "ausText") + "</small></span></button></li></ul></div>";
    }
  };
  document.addEventListener("click", e => {
    const b = e.target.closest && e.target.closest("[data-ki-konto]");
    if (!b) return;
    if (b.dataset.kiKonto === "aus") kiSetzen(false); else ki.fragen();
  });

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

  // Kauf-Strecke: eigenes Modul app-kauf.js, nur im Paket, wenn mit IT_APP_KAUF=1 gebaut (KEIN Fernschalter, App-Review-Regel 2.3.1).
  const kauf = cfg.kauf === true && window.InvestTimerKauf ? window.InvestTimerKauf({ cfg, nutzer, plugin, plattform }) : null;
  const ohne = () => Promise.reject("zahlung_inaktiv");
  async function abmelden() {
    if (kauf) await kauf.abmelden();
    await push.aus();
    if (W()) { try { await W().leeren(); } catch {} }
  }
  window.InvestTimerApp = { push: P() ? push : null, ki, kaufen: kauf ? kauf.kaufen : ohne, wiederherstellen: kauf ? kauf.wiederherstellen : ohne,
    abmelden, verwaltenApple: kauf ? kauf.verwaltenApple : async () => {}, kaufBereit: !!(kauf && kauf.bereit()), plattform };
})();
