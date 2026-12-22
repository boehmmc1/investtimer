# iOS-App bauen und veröffentlichen

Die App ist ein Capacitor-8-Projekt in `app/`. Sie zeigt dieselbe `public/index.html` wie die Website. Dazu kommt `app/app-bruecke.js`:
- leitet relative `/api`- und `/data`-Aufrufe an `https://investtimer.net`;
- schaltet native Push-Mitteilungen über APNs ein;
- fragt vor der ersten KI-Frage nach der Zustimmung (Anbieter Anthropic, im Konto widerrufbar);
- lädt Teilen-Bilder über den nativen HTTP-Weg.

`app/app-anpassen.mjs` nimmt beim Bauen Web- und Kauf-Hinweise aus der Seite. Trifft eine Ersetzung nicht mehr, bricht der Bau ab: dann die Stelle dort an die neue Website anpassen. Der Apple-Kauf (`app/app-kauf.js`, RevenueCat) kommt nur mit `IT_APP_KAUF=1` ins Paket.

Die Schnittstellen der Website erlauben dafür die Herkunft `capacitor://localhost` (CORS in nginx).

## Kennzahlen

| | |
|---|---|
| Name | InvestTimer |
| Bundle-ID | `net.investtimer.app` |
| Geräte | iPhone (ab iOS 15) |
| Abos | `net.investtimer.premium.monthly`, `net.investtimer.premium.yearly`, Berechtigung `premium` |
| Push | APNs, Entitlement `aps-environment` (beim Export für den App Store automatisch `production`) |

## Inhalt aktualisieren (ohne Mac)

```bash
cd app
PATH=/opt/node22/bin:$PATH node bauen.mjs     # www/ aus ../public bauen
PATH=/opt/node22/bin:$PATH npx cap sync ios   # nach ios/App/App/public kopieren
```

Ein Push nach `app` (oder `main`), der `app/` oder `public/index.html` ändert, startet `.github/workflows/ios.yml`. Der Workflow läuft auf `macos-26`, bricht unter Xcode 26 ab, baut App und Widget für den Simulator (ohne Signatur) und prüft das Paket: `InvestTimerWidget.appex`, Datenschutz-Manifeste, kein RevenueCat. Fehlerzeilen stehen als Anmerkung am Lauf und sind ohne GitHub-Anmeldung lesbar.

Test im nachgespielten iPhone: `/opt/investtimer-qa/venv/bin/python tests/ui/test_app.py [bilderordner]`.

## Signierter Build und TestFlight (braucht das Apple-Entwicklerkonto)

1. Unter developer.apple.com die App-ID `net.investtimer.app` mit „Push Notifications“ anlegen.
2. In App Store Connect die App anlegen. Primärsprache Deutsch, Kategorie Finanzen.
   - Abos und Einführungsangebot einrichten (siehe `docs/premium-und-app.md`).
   - Datenschutzangaben eintragen: E-Mail, Nutzer-ID, KI-Fragen, Kundensupport, Diagnose nach der Tabelle in `docs/app-store.md`, ohne Tracking, in 1.0 ohne Käufe.
3. Bauen, Weg A, mit einem Mac:
   - `cd app && npm ci && node bauen.mjs && npx cap open ios`;
   - in Xcode das Team wählen, dann Product → Archive → Distribute → App Store Connect.
4. Bauen, Weg B, ohne Mac über GitHub Actions. Dafür müssen diese Secrets im Repository hinterlegt sein:
   - App-Store-Connect-API-Schlüssel (`.p8`, Key-ID, Issuer-ID);
   - Signaturzertifikat (`.p12` mit Passwort);
   - Provisioning-Profil.

   Der Workflow archiviert dann mit `xcodebuild archive` und lädt den Build mit `xcrun altool` hoch. Er wird ergänzt, sobald die Schlüssel da sind.
5. In TestFlight intern testen:
   - Anmeldung mit Code;
   - Push erlauben, Testnachricht senden;
   - Testkauf mit einem Sandbox-Konto;
   - Käufe wiederherstellen;
   - Konto löschen.
6. Zur Prüfung einreichen. Für den App-Review:
   - ein Demo-Konto mit Anmeldecode;
   - der Hinweis, dass die Inhalte ohne Anlageberatung sind;
   - die Kontolöschung, zu finden unter „Mein Konto“ → „Konto löschen“.

## Server

- **APNs-Schlüssel:** `/root/.investtimer/apns.json` (0600) mit `{"p8": "/root/.investtimer/apns-KEYID.p8", "key_id": "...", "team_id": "...", "bundle": "net.investtimer.app", "sandbox": false}`.
  - Für TestFlight und App-Store-Builds gilt `sandbox: false`, für Xcode-Debug-Builds `true`.
- **Versand:** `server/push_senden.py` schickt Web-Push und APNs gemeinsam. Geräte mit dem Token `apns:<hex>` gehen über HTTP/2 an Apple (httpx in `/opt/investtimer-push`).

## Stand 22.12.2026

- App und Widget kompilieren auf GitHub (Xcode 26, Simulator).
- App 1.0 ohne Kauf: Paket ohne RevenueCat, Preise, Testphase, Stripe und Premium.
- Demo-Konto für Apple: `deploy/app_review_konto.py`, Passwort nur auf dem Server.
- TestFlight startet erst, wenn die Apple-Schlüssel liegen; zur Prüfung eingereicht wird nur nach Michels „passt“.
- Erst am echten iPhone prüfbar: Push-Mitteilung, Widget nachladen, „Bild sichern“ beim Teilen, „Meine Daten herunterladen“.

## Stand 07.12.2026 (Branch `app`, Auftrag D)

- **Eine Codebasis:** Branch `app` = main (live-Verhalten: angemeldet alles live) + App-Teile. Web-Änderungen kommen per Merge von main.
- **Widget (WidgetKit, klein und mittel):** `ios/App/InvestTimerWidget/`. Die App schreibt nach jeder Aktualisierung Wert, Stand, Sprache und
  (nur angemeldet) das kurzlebige Zugangs-Token in die App Group `group.net.investtimer.app` (`AppViewController.swift`, Plugin
  `WidgetBruecke`); das Widget lädt mit gültigem Token alle 30 Min. selbst `/api/aktuell`, sonst zeigt es den letzten Stand der App.
  Tippen öffnet die App (`investtimer://neu-laden`), die beim Öffnen sofort neu lädt (`appStateChange`).
  Xcode-Projekt: `ruby ios/widget_einbauen.rb` (xcodeproj-Gem, mehrfach ausführbar, Ergebnis ist eingecheckt).
- **Kauf-Strecke:** fertig (RevenueCat, Monats-/Jahresabo, Abgleich mit Stripe im Konto auf Branch test), aber per Build-Konstante aus:
  `IT_APP_KAUF=1 node bauen.mjs` schaltet sie ein (steht fest im App-Paket, kein Fernschalter, Regel 2.3.1). Nur per App-Update mit Review.
- **TestFlight:** `.github/workflows/ios-testflight.yml` + `ios/App/fastlane/Fastfile`, startet mit Tag `app-v<Version>`; aktiv erst mit
  Repository-Variable `APPLE_SECRETS_DA=true` und den Secrets (siehe `/root/app-anleitung-michel.md`).
- **Screenshots:** `tools/app_screenshots.py` (6,9" und 6,5"), Texte und Datenschutz-Entwurf: `docs/app-store.md`.
