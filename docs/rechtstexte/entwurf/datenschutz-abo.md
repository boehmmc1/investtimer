# Datenschutz – Ergänzungen für Abos und Fehlerprotokolle – ENTWURF

Stand 02.12.2026 (keine Rechtsberatung). [PRÜFEN: Rollen (Auftragsverarbeiter oder eigene Verantwortliche), Verträge und
Übermittlungsgrundlagen je Anbieter im Volltext der aktuellen Bedingungen prüfen. Erst veröffentlichen, wenn die Abos starten.]

## Zahlungsabwicklung (Stripe)
Wenn du Premium auf der Website bestellst, wickelt Stripe die Zahlung ab (Stripe Payments Europe, Ltd., 1 Grand Canal Street Lower,
Dublin 2, Irland). Das Zahlfeld auf unserer Bestellseite wird direkt von Stripe geladen; deine Zahlungsdaten (z. B. Kartennummer,
Ablaufdatum, Prüfnummer) gibst du dort ein und sie gehen direkt an Stripe, nicht an unseren Server.
Wir erhalten von Stripe: eine Kunden- und Abo-Kennung, Tarif, Abo-Status, Zahlungsstatus, Rechnungsbeträge, die Art des
Zahlungsmittels mit den letzten vier Ziffern und einen technischen Prüfwert des Zahlungsmittels („Fingerprint“), mit dem wir
erkennen, ob dieselbe Karte schon eine Testphase genutzt hat. Wir übermitteln an Stripe: deine E-Mail-Adresse, deine Nutzer-ID
und – falls du einen eingibst – den Partner-Code.
Rechtsgrundlage: Art. 6 Abs. 1 lit. b DSGVO (Vertrag), für die Prüfung der einmaligen Testphase Art. 6 Abs. 1 lit. f DSGVO
(berechtigtes Interesse, Missbrauch verhindern). Beim Laden des Zahlfelds verarbeitet Stripe außerdem technische Daten deines
Geräts zur Betrugsprävention in eigener Verantwortung (stripe.com/de/privacy). [PRÜFEN: Übermittlung in die USA (DPF/SCC),
Stripe.js-Betrugssignale und Einwilligung nach § 25 TDDDG]
Aufbewahrung: Rechnungs- und Buchungsdaten nach den gesetzlichen Fristen (§ 147 AO, § 257 HGB: bis zu 10 Jahre).

## Partner-Code
Gibst du einen Partner-Code ein, speichern wir ihn bei deinem Abo (bei Stripe und in unserer Datenbank), um die Provision des Partners
zu berechnen. Partner erhalten nur zusammengefasste Zahlen je Code, keine Angaben zu einzelnen Kunden. Wir setzen dafür keine Cookies
und verfolgen dich nicht über andere Seiten. Rechtsgrundlage: Art. 6 Abs. 1 lit. b und f DSGVO.

## E-Mails zum Abo
Zum Abo schicken wir dir E-Mails mit Vertragsbezug: Bestellbestätigung mit Vertragsinhalt, Erinnerung sieben Tage vor Ende der
Testphase, Zahlungsbestätigung, Hinweis bei fehlgeschlagener Zahlung, Kündigungs- und Widerrufsbestätigung, Ende von Premium.
Versand über Resend. Rechtsgrundlage: Art. 6 Abs. 1 lit. b und c DSGVO. Werbung schicken wir nicht.

## Kündigung und Widerruf ohne Anmeldung
Die Angaben im Formular (Name, E-Mail, Art und Zeitpunkt der Erklärung, Eingangszeit) speichern wir als Nachweis.
[PRÜFEN: Speicherdauer – Vorschlag: 3 Jahre ab Ende des Jahres (Verjährung § 195 BGB)]

## Schutz vor mehrfacher Testphase
Um zu verhindern, dass dieselbe Person die kostenlose Testphase mehrfach nutzt, speichern wir beim Start einer Testphase nicht
umkehrbare Prüfwerte (Hash) deiner E-Mail-Adresse und des Zahlungsmittel-Prüfwerts von Stripe – auch nach Löschung deines Kontos.
[PRÜFEN: berechtigtes Interesse Art. 6 Abs. 1 lit. f DSGVO, Speicherdauer (Vorschlag: 2 Jahre), Hinweis auf der Bestellseite]

## Fehlerprotokolle (Ergänzung aus Block E vom 25.11.2026)
Tritt auf der Seite ein technischer Fehler auf, sendet dein Browser eine Fehlermeldung an unseren Server: Fehlertext, gekürzter
Programmablauf (ohne Adressparameter), Ansicht, App-Version und grobe Geräteangabe. Seit dem 25.11.2026 kommen einige
Umfeldangaben ohne Personenbezug dazu, damit wir Fehler einordnen können:
- angezeigter Marktstress-Wert und Stufe (Zahlen),
- ob die Seite automatisch übersetzt wird, ob eine Browser-Erweiterung in die Seite eingreift und ob der Browser automatisiert
  gesteuert wird (jeweils nur ja/nein),
- ob die Seite sichtbar war (sichtbar/verborgen/vorgeladen),
- die Domain der verweisenden Seite (ohne Pfad und Parameter).
Wir speichern keine E-Mail-Adresse, keine Nutzer-ID, keine IP-Adresse und keine Eingaben. Die Meldungen werden je Fehlerart
zusammengefasst und nach 30 Tagen gelöscht. Rechtsgrundlage: Art. 6 Abs. 1 lit. f DSGVO (Betrieb und Fehlerbehebung).

## Abo-Verwaltung in der App (RevenueCat) – nur wenn die App Abos verkauft
Damit ein Abo auf der Website und in der App gleich gilt, kann RevenueCat, Inc. (USA) als Auftragsverarbeiter eingesetzt werden.
Übermittelt werden die Nutzer-ID (keine E-Mail-Adresse) sowie Kauf- und Abo-Daten aus Apple. [PRÜFEN: AVV, DPF/SCC]

## Käufe in der iOS-App (Apple)
Kaufst du Premium in der App, schließt du den Kaufvertrag mit Apple. Apple verarbeitet Zahlungs- und Kaufdaten in eigener
Verantwortung. Wir erhalten nur, ob und welches Abo besteht.
