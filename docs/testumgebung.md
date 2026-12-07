# Testanleitung test.investtimer.net

Stand 02.12.2026. Alles hier ist **Testmodus**: keine echten Zahlungen, Stripe-Testkarten, Mails mit **[TEST]** im Betreff.
Diese Anleitung als Seite: https://test.investtimer.net/test-anleitung

## Zugang
- Adresse: https://test.investtimer.net
- Benutzer: `michel`, Passwort: das du selbst gesetzt hast (steht hier bewusst nicht).
- Der Browser fragt einmal nach Benutzer und Passwort, danach nicht mehr.

## Testkonten
Anmeldung immer **per Code**: E-Mail eingeben, „Code per E-Mail“, den 6-stelligen Code aus der Mail eingeben (kein Passwort nötig).

<!-- testkonten:anfang -->
| Konto | Adresse | Zustand nach dem Zurücksetzen |
|---|---|---|
| frei | michelboehmer0911+frei@gmail.com | kostenloses Konto: Stand vom Vormonat, 1 Alarm angelegt (über 80, E-Mail), Beispielfragen der KI |
| monat | michelboehmer0911+monat@gmail.com | Monatsabo in der Testphase (30 Tage) |
| jahr | michelboehmer0911+jahr@gmail.com | Jahresabo bezahlt |
| gekuendigt | michelboehmer0911+gekuendigt@gmail.com | Monatsabo gekündigt, läuft zum Monatsende aus |
| partner | michelboehmer0911+partner@gmail.com | Jahresabo mit Partner-Code TEST60 (60 Tage Testphase) |
<!-- testkonten:ende -->

Für eine **neue Registrierung** frei wählbar: michelboehmer0911+neu1@gmail.com, +neu2@, +neu3@ … (jede Adresse nur einmal, danach
„Testkonto zurücksetzen“ oder eine neue Nummer nehmen).

## Testkarten (Stripe-Testmodus)
Ablaufdatum: ein beliebiges Datum in der Zukunft (z. B. 12/34), Prüfnummer: beliebig (z. B. 123), Postleitzahl falls gefragt: beliebig.

| Karte | Verhalten |
|---|---|
| `4242 4242 4242 4242` | erfolgreich |
| `4000 0025 0000 3155` | verlangt eine Bestätigung (3-D Secure) – im Fenster „Complete“ klicken |
| `4000 0000 0000 9995` | abgelehnt (unzureichende Deckung) |
| `4000 0000 0000 0341` | wird angenommen, aber die spätere Abbuchung schlägt fehl (Zahlungsausfall) |
| `5555 5555 5555 4444` | erfolgreich (Mastercard) – für eine zweite Testphase, siehe unten |

**Testphase einmal je Person:** InvestTimer merkt sich auch die Karte. Mit derselben Testkarte gibt es also nur eine Testphase. Für eine
weitere: beim ersten Konto „Testkonto zurücksetzen“ oder eine andere erfolgreiche Testkarte nehmen (`5555 5555 5555 4444`,
`4000 0566 5566 5556`).

## Partner-Code
`TEST60` – 60 statt 30 Tage kostenlos. Ungültige Codes zum Ausprobieren: `GIBTSNICHT` (unbekannt).

## Testwerkzeuge
Angemeldet im Konto-Dialog („Mein Konto“ im Kontomenü bzw. Konto → „Abonnement“) erscheint der Bereich **„Testwerkzeuge (nur Testumgebung)“**. Jeder Knopf wirkt sofort
auf Konto, Stripe und Mails (über die Stripe-Testuhr des Kontos; Vorspulen dauert bis zu einer Minute):
- **Testphase jetzt beenden** – spult bis nach dem Ende der Testphase, erste Abbuchung, Mail „Zahlung erhalten“
- **Erinnerungsmail jetzt senden** – Erinnerung „Testphase endet in 7 Tagen“ (nur in der Testphase)
- **Einen Monat vorspulen** / **Ein Jahr vorspulen** – nächste Abbuchungen, Laufzeiten, Kündigungen werden wirksam
- **Zahlungsausfall simulieren** – Karte, die abgelehnt wird, und Vorspulen bis zur nächsten Abbuchung → Mail „Zahlung fehlgeschlagen“
- **Testkonto zurücksetzen** – Abo und Stripe-Kunde weg, Testphase wieder frei (auch für Karte und Adresse)

## Abhakliste
- [ ] **Abgemeldet ansehen:** Startseite zeigt den Stand vom Vormonat; Verlauf höchstens ein Jahr; Konto → „Premium ansehen“ öffnet den Premium-Dialog
- [ ] **Premium-Dialog:** Label „INVESTTIMER PREMIUM“, Überschrift „Marktstress live. Und verständlich erklärt.“, fünf Punkte, Jahr 39,99 € mit „rund 33 % günstiger“ und „entspricht 3,33 € im Monat“, Monat 4,99 €, Satz unter den Preisen ändert sich mit der Wahl (Datum = heute + 30 Tage), Knopf „Weiter zur Bestellung“, Links Abo-Bedingungen, Widerrufsbelehrung, Datenschutz, „Preise inkl. USt.“
- [ ] **Registrieren:** Premium-Dialog → „Weiter zur Bestellung“ → Bestellseite fragt nach der E-Mail (+neu1) → Code aus der Mail → direkt weiter zur Bestellung
- [ ] **Bestellung abbrechen:** auf der Bestellseite „Abbrechen“ (oder ×) → zurück im Premium-Dialog, kein Abo, keine Abbuchung, keine Bestellmail
- [ ] **Bestellen:** Bestellseite ohne Scrollen: Abo, „Heute 0,00 €, ab {Datum} …“, ein Satz zu Verlängerung und Kündigung, Partner-Code, Zahlfeld, Links, Knopf „Zahlungspflichtig bestellen“ → Karte 4242 → Bestätigungsseite
- [ ] **Bestätigung und Mail prüfen:** Bestätigungsseite (Abo, Testphase bis, erste Abbuchung am, Link zur Kündigung); Mail „[TEST] Deine Bestellung: InvestTimer Premium“ mit Vertrag, Preisen, Datum der ersten Abbuchung, Abo-Bedingungen und Widerrufsbelehrung
- [ ] **Testphase beenden:** Testwerkzeug „Testphase jetzt beenden“ → Status aktiv, Mail „[TEST] Zahlung erhalten“
- [ ] **Erinnerung:** (neues Konto in der Testphase) „Erinnerungsmail jetzt senden“ → Mail mit Datum, Betrag und Kündigungslink
- [ ] **Abbuchung:** „Einen Monat vorspulen“ (Monatsabo) → zweite Abbuchung, Mail „Zahlung erhalten“
- [ ] **Kündigen:** Konto → „Abo kündigen“ (oder ohne Anmeldung: Fußzeile „Verträge hier kündigen“) → Bestätigung mit Wirkungsdatum, Mail „Kündigungsbestätigung“
- [ ] **Widerrufen:** neues Abo bestellen, dann Fußzeile „Vertrag widerrufen“ → Abo sofort beendet, Mail mit Erstattung (bzw. „keine Kosten“ in der Testphase)
- [ ] **Jahresabo mit Erstattung:** Konto +jahr → „Ein Jahr vorspulen“ (Verlängerung, jetzt unbefristet) → „Abo kündigen“ → Mail nennt Ende in einem Monat und die Erstattung (Zwölftel je vollem Monat) → „Einen Monat vorspulen“ → Erstattung in Stripe
- [ ] **Code:** neues Konto, Bestellseite mit `TEST60` → „60 Tage kostenlos“, Datum verschiebt sich; `GIBTSNICHT` → Fehlermeldung
- [ ] **Zahlungsausfall:** „Zahlungsausfall simulieren“ → Status „Zahlung offen“, Mail „Zahlung fehlgeschlagen“
- [ ] **Konto löschen:** Abo vorher kündigen bzw. Testkonto zurücksetzen, dann Konto → „Konto löschen“ → Mail „Dein InvestTimer-Konto ist gelöscht“
- [ ] **Kostenloses Konto:** +frei → Stand vom Vormonat, ein Alarm ist schon angelegt (über 80). Ein zweiter Alarm wird abgelehnt: der Premium-Dialog öffnet sich mit dem Hinweis „Im kostenlosen Konto ist ein Alarm enthalten. Mit Premium richtest du bis zu drei Alarme je Richtung ein.“ Nach dem Upgrade (Bestellung oder Testwerkzeug „Premium an“) lässt sich der zweite Alarm anlegen. Beispielfragen der KI funktionieren, eigene Frage führt zu Premium. Danach „Testkonto zurücksetzen“.

## Rechtstexte (Entwürfe, nur hier sichtbar)
- [Abo-Bedingungen](/abo-bedingungen.html) · [Widerrufsbelehrung](/widerrufsbelehrung.html) · [Datenschutz-Ergänzungen](/datenschutz-entwurf.html)

## Wenn etwas hakt
- Mails kommen nur an michelboehmer0911+…@gmail.com und info@investtimer.net an (Kopie an info@). Anmelde-Codes kommen von Supabase ohne [TEST].
- Stripe-Testdaten: Stripe-Dashboard im Testmodus → Kunden (jeder Testkunde hat eine eigene Testuhr).
- Fehler bitte mit Uhrzeit an Claude melden; Protokolle liegen auf dem Server.

## Anbieterangaben

Stehen so in Impressum, Datenschutz, Abo-Bedingungen, Widerrufsbelehrung, Bestellseite und den Mails (Quelle: `deploy/anbieter.json`).
Prüfen: Impressum und Datenschutz im Fuß öffnen, Abo-Bedingungen und Widerrufsbelehrung über die Bestellseite, Fußzeile einer Bestellmail.

<!-- anbieter:anfang -->
| Angabe | Wert |
|---|---|
| Anbieter | Michel Böhmer (natürliche Person) |
| Anschrift | Nussbaumweg 2c, 44799 Bochum, Deutschland |
| E-Mail | info@investtimer.net |
| Kontaktformular | https://investtimer.net/#feedback |
| Telefon | noch keine (Stelle vorgesehen) |
<!-- anbieter:ende -->
