# InvestTimer im App Store

Texte, Händlerangaben und Review-Unterlagen für App Store Connect (iOS-App, Branch `app`). Wird mit der App (Auftrag D) vervollständigt.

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
