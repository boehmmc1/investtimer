import WidgetKit
import SwiftUI

// Homescreen-Widget (klein und mittel): aktueller Marktstress 0-100 mit Stufe und Stand.
// Daten: App Group "group.net.investtimer.app", geschrieben von der App nach jeder Aktualisierung (WidgetBruecke).
// Mit gueltigem Anmelde-Token laedt das Widget den Wert selbst nach (/api/aktuell), sonst zeigt es den letzten Stand der App.
// Tippen oeffnet die App, die dann sofort neu laedt.

struct Eintrag: TimelineEntry {
    let date: Date
    let wert: Int?
    let stand: String
    let live: Bool
    let en: Bool
}

enum Daten {
    static let gruppe = "group.net.investtimer.app"

    static func gespeichert() -> Eintrag {
        let s = UserDefaults(suiteName: gruppe)
        let wert = (s?.object(forKey: "wert") as? Int)
        return Eintrag(date: Date(), wert: wert, stand: s?.string(forKey: "stand") ?? "",
                       live: s?.bool(forKey: "live") ?? false, en: (s?.string(forKey: "sprache") ?? "de") == "en")
    }

    /// Token (JWT) nur nutzen, solange er gueltig ist; abgelaufen -> kein Abruf, letzter Stand bleibt.
    static func tokenGueltig(_ token: String) -> Bool {
        let teile = token.split(separator: ".")
        guard teile.count == 3 else { return false }
        var b = String(teile[1]).replacingOccurrences(of: "-", with: "+").replacingOccurrences(of: "_", with: "/")
        while b.count % 4 != 0 { b += "=" }
        guard let d = Data(base64Encoded: b),
              let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any],
              let exp = j["exp"] as? Double else { return false }
        return exp > Date().timeIntervalSince1970 + 60
    }

    static func nachladen(_ fertig: @escaping (Eintrag) -> Void) {
        let alt = gespeichert()
        guard let s = UserDefaults(suiteName: gruppe), let token = s.string(forKey: "token"), tokenGueltig(token),
              let url = URL(string: (s.string(forKey: "api") ?? "https://investtimer.net") + "/api/aktuell") else {
            fertig(alt); return
        }
        var r = URLRequest(url: url, timeoutInterval: 12)
        r.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        URLSession.shared.dataTask(with: r) { daten, antwort, _ in
            guard (antwort as? HTTPURLResponse)?.statusCode == 200, let daten = daten,
                  let j = try? JSONSerialization.jsonObject(with: daten) as? [String: Any],
                  let wert = (j["rounded"] as? NSNumber)?.intValue else { fertig(alt); return }
            let stand = (j["berechnetUm"] as? String) ?? (j["asOf"] as? String) ?? alt.stand
            s.set(wert, forKey: "wert"); s.set(stand, forKey: "stand"); s.set(true, forKey: "live")
            fertig(Eintrag(date: Date(), wert: wert, stand: stand, live: true, en: alt.en))
        }.resume()
    }
}

struct Anbieter: TimelineProvider {
    func placeholder(in context: Context) -> Eintrag { Eintrag(date: Date(), wert: 42, stand: "", live: true, en: false) }
    func getSnapshot(in context: Context, completion: @escaping (Eintrag) -> Void) { completion(Daten.gespeichert()) }
    func getTimeline(in context: Context, completion: @escaping (Timeline<Eintrag>) -> Void) {
        Daten.nachladen { e in
            completion(Timeline(entries: [e], policy: .after(Date().addingTimeInterval(30 * 60))))
        }
    }
}

enum Stufe {
    static func name(_ w: Int, en: Bool) -> String {
        let de = ["Ruhig", "Moderat", "Erhöht", "Hoch", "Panik"], e = ["Calm", "Moderate", "Elevated", "High", "Panic"]
        let i = [20, 40, 60, 80].filter { w >= $0 }.count
        return (en ? e : de)[i]
    }
    static func farbe(_ w: Int) -> Color {
        switch [20, 40, 60, 80].filter({ w >= $0 }).count {
        case 0: return Color(red: 0.18, green: 0.42, blue: 0.36)
        case 1: return Color(red: 0.42, green: 0.55, blue: 0.30)
        case 2: return Color(red: 0.80, green: 0.60, blue: 0.20)
        case 3: return Color(red: 0.80, green: 0.40, blue: 0.20)
        default: return Color(red: 0.64, green: 0.27, blue: 0.14)
        }
    }
    static func stand(_ iso: String, en: Bool) -> String {
        let f = ISO8601DateFormatter()
        let d = f.date(from: iso) ?? { let g = DateFormatter(); g.dateFormat = "yyyy-MM-dd"; return g.date(from: iso) }()
        guard let datum = d else { return "" }
        let a = DateFormatter()
        a.locale = Locale(identifier: en ? "en_US" : "de_DE")
        a.timeZone = TimeZone(identifier: "Europe/Berlin")
        a.dateFormat = iso.count > 10 ? (en ? "MMM d, HH:mm" : "d. MMM, HH:mm") : (en ? "MMM d" : "d. MMM")
        return a.string(from: datum)
    }
}

struct WidgetAnsicht: View {
    @Environment(\.widgetFamily) var familie
    let e: Eintrag

    var body: some View {
        let titel = e.en ? "MARKET STRESS" : "MARKTSTRESS"
        Group {
            if let w = e.wert {
                if familie == .systemMedium {
                    HStack(spacing: 16) {
                        wertBlock(w, titel: titel)
                        VStack(alignment: .leading, spacing: 6) {
                            Text(Stufe.name(w, en: e.en)).font(.headline).foregroundColor(Stufe.farbe(w))
                            Text(e.en ? "Scale 0 to 100. Describes the market, no recommendation."
                                      : "Skala 0 bis 100. Beschreibt den Markt, keine Empfehlung.")
                                .font(.caption).foregroundColor(.secondary).lineLimit(3)
                            standZeile
                        }
                    }
                } else {
                    VStack(alignment: .leading, spacing: 4) {
                        wertBlock(w, titel: titel)
                        Text(Stufe.name(w, en: e.en)).font(.subheadline).bold().foregroundColor(Stufe.farbe(w))
                        standZeile
                    }
                }
            } else {
                VStack(alignment: .leading, spacing: 6) {
                    Text(titel).font(.caption2).bold().foregroundColor(.secondary)
                    Text(e.en ? "Open InvestTimer once to show the score here." : "Öffne InvestTimer einmal, dann steht der Wert hier.")
                        .font(.footnote)
                }
            }
        }
        .environment(\.colorScheme, .light)   // fester heller Hintergrund, Text immer gut lesbar
        .padding(familie == .systemMedium ? 14 : 12)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
        .widgetHintergrund()
        .widgetURL(URL(string: "investtimer://neu-laden"))
    }

    func wertBlock(_ w: Int, titel: String) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(titel).font(.caption2).bold().foregroundColor(.secondary)
            HStack(alignment: .firstTextBaseline, spacing: 2) {
                Text("\(w)").font(.system(size: 44, weight: .semibold, design: .rounded)).foregroundColor(Stufe.farbe(w))
                Text("/100").font(.caption).foregroundColor(.secondary)
            }
        }
    }

    var standZeile: some View {
        let s = Stufe.stand(e.stand, en: e.en)
        let art = e.live ? "" : (e.en ? " · delayed" : " · zeitversetzt")
        return Text(s.isEmpty ? "" : (e.en ? "As of " : "Stand ") + s + art).font(.caption2).foregroundColor(.secondary).lineLimit(1)
    }
}

extension View {
    @ViewBuilder func widgetHintergrund() -> some View {
        if #available(iOSApplicationExtension 17.0, *) {
            self.containerBackground(Color(red: 0.965, green: 0.965, blue: 0.945), for: .widget)
        } else {
            self.background(Color(red: 0.965, green: 0.965, blue: 0.945))
        }
    }
}

@main
struct InvestTimerWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "InvestTimerWidget", provider: Anbieter()) { e in
            WidgetAnsicht(e: e)
        }
        .configurationDisplayName("InvestTimer")
        .description("Marktstress 0 bis 100 mit Stufe und Stand.")
        .supportedFamilies([.systemSmall, .systemMedium])
    }
}
