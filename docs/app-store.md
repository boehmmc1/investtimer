# InvestTimer im App Store

Texte, Händlerangaben und Review-Unterlagen für App Store Connect (iOS-App, Branch `app`, Stand 22.12.2026). App 1.0 ohne Kauf: angemeldet ist alles live, wie heute auf investtimer.net.

## Händlerangaben (EU Digital Services Act)

InvestTimer wird von Michel als natürlicher Person betrieben (Entscheidung 07.12.2026, E-35). In App Store Connect unter
Business → Trader Status als „Trader“ eintragen; Apple zeigt diese Angaben auf der Produktseite in der EU an.
Die Werte kommen aus `deploy/anbieter.json` (eine Quelle, `python3 tools/anbieter_docs.py` setzt sie hier ein).

<!-- anbieter:anfang -->
| App Store Connect (Trader Status) | Wert |
|---|---|
| Status | Trader (Händler), natürliche Person |
| Name | Michel Böhmer |
| Anschrift (Address) | Nussbaumweg 2c, 44799 Bochum, Germany |
| E-Mail | info@investtimer.net |
| Telefon (Phone) | noch keine – Apple verlangt eine Telefonnummer; vor dem Eintragen in deploy/anbieter.json ergänzen |
| Kontaktformular | https://investtimer.net/#feedback |
<!-- anbieter:ende -->

## Stammdaten

| Feld | Wert |
|---|---|
| Name | InvestTimer |
| Untertitel (max. 30) | Marktstress 0 bis 100 |
| Bundle-ID | net.investtimer.app (Widget: net.investtimer.app.widget) |
| App Group | group.net.investtimer.app |
| Primärsprache | Deutsch |
| Kategorie | Finanzen (zweite: Nachrichten) |
| Altersfreigabe | 4+ (keine bedenklichen Inhalte) |
| Preis | kostenlos, ohne In-App-Kauf in 1.0 |
| Support-URL | https://investtimer.net/#feedback |
| Marketing-URL | https://investtimer.net |
| Datenschutz-URL | https://investtimer.net/datenschutz.html |
| Copyright | 2026 Michel Böhmer |

## Werbetext (max. 170)

Wie angespannt ist der US-Aktienmarkt gerade? InvestTimer fasst es in einer Zahl von 0 bis 100 zusammen, mit Alarm aufs iPhone und Widget für den Homescreen.

## Beschreibung

InvestTimer zeigt dir auf einen Blick, wie viel Stress gerade im US-Aktienmarkt steckt: als Wert von 0 (ruhig) bis 100 (Panik).

Der Wert setzt sich aus drei Blickwinkeln zusammen: Kursschwankungen, Breite und Trend des Marktes sowie Stimmung und Absicherung der Anleger. Du siehst, welcher Blickwinkel gerade am stärksten zieht und wie der heutige Stand im Vergleich zu früheren Phasen aussieht, etwa März 2020 oder April 2025.

Was die App kann:
• Marktstress live, mit Stufe und Stand
• Verlauf über Monate und Jahre, mit markierten Stressphasen
• Alarme: Du legst eine Schwelle fest und bekommst eine Mitteilung aufs iPhone oder eine E-Mail, wenn der Wert sie überschreitet
• Widget für den Homescreen, klein und mittel
• InvestTimer KI: Fragen zum heutigen Wert und zu früheren Phasen, in klaren Worten
• Deutsch und Englisch

InvestTimer beschreibt die Marktlage. Die App gibt keine Kauf- oder Verkaufsempfehlung und ist keine Anlageberatung.

## Schlüsselwörter (max. 100 Bytes, Umlaute zählen doppelt, Komma ohne Leerzeichen, keine fremden Marken)

Marktstress,Börse,Aktien,Volatilität,Angst,Panik,Markt,Indikator,Alarm,Widget,Finanzen,Sentiment

## Neu in dieser Version (1.0)

Erste Version: Marktstress live, Verlauf, Alarme per Mitteilung und E-Mail, Homescreen-Widget, InvestTimer KI.

## Screenshots

Automatisch erzeugt: `<playwright-python> tools/app_screenshots.py` → `docs/app-store-bilder/6.9/` (1320 × 2868) und `docs/app-store-bilder/6.5/` (1242 × 2688), je 4 Bilder (Marktstress, Verlauf, KI, Konto mit Alarmen). Angemeldeter Zustand mit nachgespielten Testwerten, keine echten Konten.

## App-Datenschutz (Entwurf für App Store Connect → App-Datenschutz)

Tracking: **Nein** (keine Werbe-IDs, keine Daten an Dritte zu Werbezwecken, keine Analyse-SDKs).

| Datenart (Apple) | Erhoben | Mit Identität verknüpft | Zweck | Grundlage in der App |
|---|---|---|---|---|
| Kontaktdaten → E-Mail-Adresse | ja | ja | App-Funktionalität (Anmeldung, Alarm-Mails) | Konto (Supabase, Frankfurt) |
| Kennungen → Nutzer-ID | ja | ja | App-Funktionalität | Konto, Alarme, Push-Gerät |
| Nutzerinhalte → Andere Nutzerinhalte | ja | ja | App-Funktionalität | Fragen an die KI (Tageskontingent, Verlauf im Gerät) |
| Nutzerinhalte → Kundensupport | ja | nein | App-Funktionalität | Feedback-Formular (wird nicht gespeichert, nur per Mail) |
| Diagnose → Absturzdaten/Sonstige Diagnosedaten | ja | nein | App-Funktionalität | Fehlermeldungen der Seite ohne Personenbezug |
| Käufe → Kaufverlauf | **nein in 1.0** | – | – | erst mit Kauf-Strecke (RevenueCat): dann „ja, verknüpft, App-Funktionalität“ |

Push-Token (APNs) werden zum Konto gespeichert, gelten bei Apple nicht als eigene Datenart (unter „Kennungen“ abgedeckt). Datenschutzerklärung: https://investtimer.net/datenschutz.html (Verantwortlicher aus `deploy/anbieter.json`).

`PrivacyInfo.xcprivacy` liegt in App und Widget und stimmt mit dieser Tabelle überein (geprüft bei jedem Build in `ios.yml`): UserDefaults der gemeinsamen App Group mit Grund `1C8F.1`, kein Tracking, kein Kaufverlauf. Capacitor bringt sein eigenes Manifest mit.

## Review-Notizen (App Review Information)

- **Demo-Konto:** E-Mail `review@investtimer.net`, angelegt am 22.12.2026 und mit Anmeldung, Alarm und KI-Frage geprüft. Das Passwort steht nur auf dem Server in `/root/.investtimer/app-review.txt` und kommt in App Store Connect in das Feld „Sign-in required“. Anmeldung: „Anmelden“ → E-Mail und Passwort (kein Code nötig). Löscht ein Prüfer das Konto, stellt `python3 deploy/app_review_konto.py --sicherstellen` es mit demselben Passwort wieder her.
- **Notes (Englisch für Apple):**
  > InvestTimer shows a market stress score (0–100) for the US stock market. Sign in with the demo account to see the live score, history, alerts and the AI assistant.
  >
  > What the app is: general market information for everyone, the same for every user. What it is not: no trading, no orders, no connection to brokers or banks, no portfolios or holdings, no personal recommendations and no investment advice. We do not ask for or store any financial data of the user. InvestTimer does not provide financial services, so no license as a financial institution applies (guidelines 3.2.1(viii) and 5.1.1(ix)).
  >
  > AI assistant (guideline 5.1.2(i)): questions are answered by Anthropic (Anthropic PBC, USA). Before the first question the app shows a consent screen that names the provider and what is sent (the question and up to six previous messages; no name, no email address). Nothing is sent unless the user taps “I agree”. Consent can be withdrawn at any time: Account → InvestTimer AI → Withdraw AI consent. To see it: AI tab → type a question → send. The assistant explains the score and past market phases; it is instructed not to give buy or sell recommendations. Each account has one free-form question per day; the example questions are unlimited.
  >
  > Native features: push notifications for user-defined alerts (APNs; Account → My alerts → Set up an alert → Push), a Home Screen widget (small and medium) with the latest score, and the app reloads the score immediately when opened.
  >
  > There are no in-app purchases, subscriptions or paid features in this version. The account can be deleted in the app: Account → Delete account (type “delete”). Legal notice and privacy policy are linked in the Account tab. The interface language can be switched to English under Account → Language.
- **Warum keine Finanzdienstleistung (für Rückfragen von Apple):** nur allgemeine Marktinformation, für alle gleich; kein Handel, keine Orders, keine Depots, keine persönliche Empfehlung. Richtlinien 3.2.1(viii) (Handel und Geldverwaltung nur durch zugelassene Institute) und 5.1.1(ix) (stark regulierte Bereiche) treffen deshalb nach unserer Einschätzung nicht zu; Apple entscheidet das selbst.
- **KI erst nach Zustimmung (5.1.2(i)):** `app/app-bruecke.js` fragt vor der ersten Übertragung, sperrt den Aufruf ohne Zustimmung zusätzlich technisch und bietet den Widerruf im Konto. Der Text ist ein Entwurf, Freigabe durch Michel offen.
- **Konto löschen in der App:** Konto → Mein Konto → „Konto löschen“ (Eingabe „löschen“), löscht Anmeldung, Alarme, Push-Geräte, KI-Verlauf.
- **Impressum und Datenschutz:** im Fuß jeder Ansicht und im Konto erreichbar (`impressum.html`, `datenschutz.html` im App-Paket).
- **Regel 4.2 (Minimum Functionality):** native Mitteilungen (APNs) mit Einstellung je Alarm (Push, E-Mail oder beides), Homescreen-Widget (WidgetKit), sofortiges Neuladen beim Öffnen.
- **Regel 2.3.1:** keine versteckten Funktionen, kein Fernschalter. Die Kauf-Strecke (`app-kauf.js`, RevenueCat) liegt nur im Paket, wenn mit `IT_APP_KAUF=1` gebaut wird; in 1.0 fehlt sie ganz. Einschalten nur mit neuer Version und Review.
- **Regel 3.1.1:** in 1.0 kein Kauf und kein Hinweis auf Kauf außerhalb der App. `app/app-anpassen.mjs` nimmt Preise, Testphase, Stripe und Premium aus dem Paket und bricht den Bau ab, falls etwas davon übrig bleibt (`tests/ui/test_app.py` prüft es zusätzlich in allen Ansichten).
