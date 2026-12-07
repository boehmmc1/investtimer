import UIKit
import Capacitor
import WidgetKit

/// Eigener Bridge-ViewController: registriert die App-eigenen Plugins (Capacitor 8, lokale Plugins ohne npm-Paket).
class AppViewController: CAPBridgeViewController {
    override open func capacitorDidLoad() {
        bridge?.registerPluginInstance(WidgetBruecke())
    }
}

/// Schreibt den zuletzt angezeigten Marktstress in die App Group, damit das Homescreen-Widget ihn zeigt,
/// und laedt die Widgets neu. Aufruf aus app-bruecke.js nach jeder Aktualisierung der Seite.
@objc(WidgetBruecke)
public class WidgetBruecke: CAPPlugin, CAPBridgedPlugin {
    public let identifier = "WidgetBruecke"
    public let jsName = "WidgetBruecke"
    public let pluginMethods: [CAPPluginMethod] = [
        CAPPluginMethod(name: "speichern", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "leeren", returnType: CAPPluginReturnPromise)
    ]
    static let gruppe = "group.net.investtimer.app"

    @objc func speichern(_ call: CAPPluginCall) {
        guard let wert = call.getInt("wert"), let speicher = UserDefaults(suiteName: WidgetBruecke.gruppe) else {
            call.reject("wert fehlt")
            return
        }
        speicher.set(wert, forKey: "wert")
        speicher.set(call.getString("stand") ?? "", forKey: "stand")
        speicher.set(call.getBool("live") ?? false, forKey: "live")
        speicher.set(call.getString("sprache") ?? "de", forKey: "sprache")
        speicher.set(call.getString("token") ?? "", forKey: "token")
        speicher.set(call.getString("api") ?? "https://investtimer.net", forKey: "api")
        speicher.set(Date().timeIntervalSince1970, forKey: "gespeichert")
        if #available(iOS 14.0, *) { WidgetCenter.shared.reloadAllTimelines() }
        call.resolve()
    }

    @objc func leeren(_ call: CAPPluginCall) {
        if let speicher = UserDefaults(suiteName: WidgetBruecke.gruppe) {
            for k in ["token", "live"] { speicher.removeObject(forKey: k) }
        }
        if #available(iOS 14.0, *) { WidgetCenter.shared.reloadAllTimelines() }
        call.resolve()
    }
}
