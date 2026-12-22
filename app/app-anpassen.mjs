// Macht aus der fertigen Web-Seite die Fassung fuer die App (nur im App-Paket, die Website bleibt unveraendert):
//  - ohne Kauf (App 1.0): keine Preise, keine Testphase, kein Stripe, kein Premium, kein Abo (App-Review 3.1.1, 2.3.1)
//  - keine Web-Hinweise (Installation ueber Safari, "Zum Home-Bildschirm", Browser-Mitteilungen)
//  - KI nur nach Zustimmung (App-Review 5.1.2(i)); Dialog und Speicher stehen in app-bruecke.js
//  - Teilen-Links und Vorschaubilder zeigen auf investtimer.net statt auf capacitor://localhost
// Jede Ersetzung MUSS treffen. Aendert sich die Website an einer dieser Stellen, bricht der Bau ab, statt still etwas durchzulassen.

const js = s => "'" + s.replace(/\\/g, "\\\\").replace(/'/g, "\\'") + "'";
const LITERAL = "(?:'(?:[^'\\\\\\n]|\\\\.)*'|\"(?:[^\"\\\\\\n]|\\\\.)*\")";

// Textschluessel -> [deutsch, englisch]; im Seitentext steht je Texttabelle erst de, dann en
const TEXTE_APP = {
  pushHinweisOs: ["Mitteilungen für InvestTimer in den iPhone-Einstellungen unter „Mitteilungen“ erlauben.",
                  "Allow notifications for InvestTimer in the iPhone Settings under Notifications."],
  pushHinweisFokus: ["Fokus- oder „Nicht stören“-Modus ausschalten oder InvestTimer dort zulassen.",
                     "Turn off Focus or Do Not Disturb, or allow InvestTimer there."],
  pushHinweisIos: ["Die Mitteilungen gelten für dieses iPhone. Auf anderen Geräten schaltest du sie dort ein.",
                   "Notifications apply to this iPhone. Turn them on separately on other devices."],
  pushHinweisBrowser: ["Ohne Internetverbindung kommen Mitteilungen erst an, wenn das iPhone wieder online ist.",
                       "Without an internet connection, notifications arrive once your iPhone is back online."],
  pushBlockiert: ["Mitteilungen sind für InvestTimer ausgeschaltet. Erlaube sie in den iPhone-Einstellungen unter „Mitteilungen“.",
                  "Notifications are turned off for InvestTimer. Allow them in the iPhone Settings under Notifications."],
  pushNein: ["Mitteilungen sind auf diesem Gerät nicht verfügbar.", "Notifications aren’t available on this device."],
  pushIos: ["Mitteilungen sind auf diesem Gerät nicht verfügbar.", "Notifications aren’t available on this device."],
  iosTitel: ["Mitteilungen einschalten:", "Turn on notifications:"],
  ios1: ["Öffne die iPhone-Einstellungen.", "Open the iPhone Settings."],
  ios2: ["Wähle InvestTimer und dann „Mitteilungen“.", "Choose InvestTimer, then Notifications."],
  ios3: ["Schalte „Mitteilungen erlauben“ ein.", "Turn on Allow Notifications."],
  installLink: ["", ""], installAndroid: ["", ""], installJetzt: ["", ""], installAndere: ["", ""],
  install: ["", ""], installText: ["", ""],
};
const NEUTRAL = ["Gerade nur mit Verzögerung verfügbar.", "Currently only available with a delay."];
const TEXTE_OHNE_KAUF = {
  dialogTitle: ["Dein Marktstress.", "Your market stress."],
  kontoMenueAbo: ["", ""], premiumFreischalten: ["", ""], kontoAboTitel: ["", ""], kontoFrei: NEUTRAL,
  kontoAbgelaufen: ["", ""], premiumAnsehen: ["", ""], st_test: ["", ""], kontoEnde: ["", ""], kontoTestRest: ["", ""], kanalWeb: ["", ""],
  kontoZahlungsproblem: ["", ""], aboVerwalten: ["", ""], aboVerwaltenWeb: ["", ""], aboVerwaltenApple: ["", ""], aboVerwaltenGoogle: ["", ""],
  aboVerwaltenWebInApp: ["", ""],
  loeschenText: ["Damit löschst du dein Konto, deine Alarme (auch E-Mail-Alarme) und Push-Geräte endgültig.",
                 "This permanently deletes your account, your alerts (including email alerts) and your registered devices."],
  // Fall "Abo auf der Website": sachlich, ohne Preis und ohne Kaufhinweis
  loeschenAbo: ["Das Konto lässt sich hier gerade nicht löschen. Schreib uns an info@investtimer.net, wir helfen dir weiter.",
                "This account can’t be deleted here right now. Write to info@investtimer.net and we’ll help."],
  paywallEyebrow: ["", ""], paywallTitel: ["", ""], paywallIntro: ["", ""], paywallFuss: ["", ""], tarifJahrSub: ["", ""], tarifJahr: ["", ""], tarifMonat: ["", ""],
  tarifSpar: ["", ""], tarifWahl: ["", ""], tarifTest: ["", ""], tarifDanach: ["", ""], tarifAuto: ["", ""], ctaTest: ["", ""], ctaAbo: ["", ""], agb: ["", ""],
  fehlerSchonPremium: ["", ""], fehlerInaktiv: ["", ""], wiederherstellen: ["", ""],
  verlaufPremium: ["Der vollständige Verlauf ist gerade nicht verfügbar.", "The full history isn’t available right now."],
  hinweis2Premium: NEUTRAL, premium: ["Konto ansehen", "View account"], karteSperre: ["Stand {d}", "As of {d}"],
  fPremium: ["Die KI ist für dein Konto gerade nicht verfügbar.", "The AI isn’t available for your account right now."],
  fPremiumKnopf: ["Konto ansehen", "View account"], abo: ["", ""],
};
// Reste, die im Paket ohne Kauf nicht als Text vorkommen duerfen
export const VERBOTEN_OHNE_KAUF = /Premium (?!-)|Stripe|Testphase|free trial|\d,\d\d ?€|€ ?\d|Abo verwalten|Abo-Bedingungen|[Ss]ubscription(?![-\w])/;
export const VERBOTEN_APP = /Home-Bildschirm|Home Screen|Startbildschirm|in Safari|App installieren|Install app/;

export function texteErsetzen(html, tabelle) {
  for (const [k, werte] of Object.entries(tabelle)) {
    let n = 0;
    html = html.replace(new RegExp("([{,\\s])(" + k + "):" + LITERAL, "g"), (m, vor) => vor + k + ":" + js(werte[n++ % 2]));
    if (!n || n % 2) throw new Error(`App-Anpassung: Text "${k}" ${n}-mal gefunden (erwartet: je einmal deutsch und englisch)`);
  }
  return html;
}
function einmal(html, alt, neu) {
  const n = html.split(alt).length - 1;
  if (n !== 1) throw new Error(`App-Anpassung: Stelle ${n}-mal gefunden (erwartet 1): ${alt.slice(0, 80)}`);
  return html.replace(alt, () => neu);
}
/* Alle Textkonstanten (JS-Strings, Text zwischen Tags) fuer die Gegenprobe */
export function sichtbareTexte(html) {
  const s = html.replace(/<style[\s\S]*?<\/style>/g, "").replace(/\/\*[\s\S]*?\*\//g, "");
  return [...s.matchAll(new RegExp(LITERAL, "g"))].map(m => m[0]).concat([...s.matchAll(/>([^<>{}]{3,300})</g)].map(m => m[1]).filter(x => !/[;=]/.test(x)));
}

export function appFassung(html, { kauf, basis }) {
  html = texteErsetzen(html, TEXTE_APP);
  // Haeufige Fragen: Eintrag zur Installation entfaellt (steht als JSON-Liste im Skript); Strukturdaten braucht die App nicht
  const faq = html.match(/const FAQ=(\[.*?\]);\n/s);
  if (!faq) throw new Error("App-Anpassung: FAQ-Liste nicht gefunden");
  const alle = JSON.parse(faq[1]);
  const rest = alle.filter(f => !/als App\?$/.test(f.de.f) && (kauf || !f.abo));
  if (rest.length === alle.length) throw new Error("App-Anpassung: FAQ-Eintrag zur Installation nicht gefunden");
  html = html.replace(faq[0], () => "const FAQ=" + JSON.stringify(rest).replace(/</g, "\\u003c") + ";\n");
  html = html.replace(/<script type="application\/ld\+json">[\s\S]*?<\/script>/g, "");

  // KI: vor der ersten Frage zustimmen, sonst geht nichts raus; im Konto widerrufbar
  html = einmal(html, "if(!angemeldet()){$('#account-login')?.click();return}\n const flug=",
    "if(!angemeldet()){$('#account-login')?.click();return}\n if(window.InvestTimerApp&&!(await InvestTimerApp.ki.fragen()))return;\n const flug=");
  html = einmal(html, "+'<button type=\"button\" class=\"konto-abmelden\" data-konto=\"abmelden\">'",
    "+(window.InvestTimerApp?InvestTimerApp.ki.kontoBlock():'')+'<button type=\"button\" class=\"konto-abmelden\" data-konto=\"abmelden\">'");

  // Teilen: Links und Bilder kommen von der Website
  html = einmal(html, "=>location.origin+z.pfad+", `=>'${basis}'+z.pfad+`);
  html = einmal(html, "(m.stamp?'/teilen/live/'+m.stamp:'/teilen/'+m.asOf)", `'${basis}'+(m.stamp?'/teilen/live/'+m.stamp:'/teilen/'+m.asOf)`);
  html = einmal(html, "return new URL(r.url).pathname}", "return r.url}");

  if (!kauf) {
    html = texteErsetzen(html, TEXTE_OHNE_KAUF);
    html = einmal(html, "+'<h3 class=\"konto-abschnitt\">'+t('kontoAboTitel')+'</h3><div class=\"push-box\">'+aboBox()+'</div>'", "");
    html = einmal(html, "abo=k&&(k.premium||k.paywall)", "abo=false");
    html = einmal(html, "IT.aboEintrag=()=>!!(konto&&(konto.premium||(app()?app().kaufBereit:konto.paywall)));", "IT.aboEintrag=()=>false;");
    html = einmal(html, "IT.oeffneKonto=oeffneKonto;", "IT.oeffneKonto=(o,a,x)=>oeffneKonto(o,'konto',x);");
    html = einmal(html, "oeffneKonto(b,konto&&konto.pflicht&&!konto.premium?'paywall':'konto')", "oeffneKonto(b,'konto')");
  }
  if (!kauf) {
    html = html.replace(/\/\*(?:(?!\*\/)[\s\S])*RevenueCat(?:(?!\*\/)[\s\S])*\*\//g, ""); // Quelltext-Kommentar zum Kauf
    if (/revenuecat/i.test(html)) throw new Error("App-Anpassung: RevenueCat-Spur im Paket ohne Kauf");
  }
  const texte = sichtbareTexte(html);
  for (const [name, regel] of [["Web-Hinweis", VERBOTEN_APP], ...(kauf ? [] : [["Kauf-Hinweis", VERBOTEN_OHNE_KAUF]])]) {
    const treffer = texte.filter(x => regel.test(x));
    if (treffer.length) throw new Error(`App-Anpassung: ${name} noch im Paket: ${treffer.slice(0, 5).map(x => x.slice(0, 160)).join(" | ")}`);
  }
  return html;
}
