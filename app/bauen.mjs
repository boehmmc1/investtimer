// Baut den Web-Inhalt der App (www/) aus der fertigen Website (../public).
// Eine Codebasis: dieselbe index.html wie im Web, ergaenzt um app-bruecke.js
// (API-Adresse, native Push-Mitteilungen, KI-Zustimmung) und ohne Web- und Kauf-Hinweise (app-anpassen.mjs).
// Kauf ueber Apple/RevenueCat nur mit IT_APP_KAUF=1; das Plugin waehlt capacitor.config.js passend dazu.
import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync, existsSync } from "node:fs";
import { appFassung } from "./app-anpassen.mjs";
const ZIEL = "www", QUELLE = "../public";
const KAUF = process.env.IT_APP_KAUF === "1";
const konfig = existsSync("app.json") ? JSON.parse(readFileSync("app.json", "utf8")) : {};
rmSync(ZIEL, { recursive: true, force: true });
mkdirSync(ZIEL, { recursive: true });
for (const d of ["index.html", "impressum.html", "datenschutz.html", ...(KAUF ? ["agb.html"] : []), "manifest.json", "icon-192.png", "icon-512.png",
                 "apple-touch-icon.png", "og-image.png", "media"]) {
  if (existsSync(`${QUELLE}/${d}`)) cpSync(`${QUELLE}/${d}`, `${ZIEL}/${d}`, { recursive: true });
}
cpSync("app-bruecke.js", `${ZIEL}/app-bruecke.js`);
if (KAUF) cpSync("app-kauf.js", `${ZIEL}/app-kauf.js`);
let html = readFileSync(`${ZIEL}/index.html`, "utf8");
const einstellungen = { api: konfig.api || "https://investtimer.net", fcm: !!konfig.fcm,
  // Kauf-Strecke als Compiler-Schalter: nur beim Bauen gesetzt (IT_APP_KAUF=1), steht fest im App-Paket, kein Fernschalter
  kauf: KAUF, ...(KAUF ? { revenuecatApple: konfig.revenuecatApple || "", revenuecatGoogle: konfig.revenuecatGoogle || "" } : {}) };
const kopf = `<script>window.INVESTTIMER_APP=${JSON.stringify(einstellungen)};</script>${KAUF ? '<script src="app-kauf.js"></script>' : ""}<script src="app-bruecke.js"></script>`;
if (!html.includes("<head>")) throw new Error("kein <head> in index.html");
html = appFassung(html, { kauf: KAUF, basis: einstellungen.api.replace(/\/$/, "") });
html = html.replace("<head>", () => "<head>" + kopf);
// CSP der Website um die App-Quellen erweitern (API-Domain, Capacitor-Bruecke)
html = html.replace(/connect-src ([^;"]*)/, (m, q) => `connect-src ${q} ${einstellungen.api}${KAUF ? " https://api.revenuecat.com" : ""}`);
html = html.replace(/img-src ([^;"]*)/, (m, q) => `img-src ${q} ${einstellungen.api}`);   // Vorschau beim Teilen
html = html.replace(/script-src ([^;"]*)/, (m, q) => q.includes("'self'") ? m : `script-src 'self' ${q}`);
writeFileSync(`${ZIEL}/index.html`, html);
console.log("www gebaut:", Object.keys(einstellungen).map(k => `${k}=${einstellungen[k] ? "gesetzt" : "leer"}`).join(", "));
