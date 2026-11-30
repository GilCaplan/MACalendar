import Foundation
import SwiftUI

/// Hebrew calendar date formatting, shared by Month/Week/Day views.
///
/// Uses Foundation's native Hebrew calendar + locale support, which renders
/// dates using traditional gematria letters (e.g. "כ״ט תשרי תשפ״ו") rather
/// than Arabic numerals when the `he-IL@numbers=hebr` numbering-system
/// extension is explicitly requested — the newer `Date.FormatStyle` API is
/// known to silently fall back to Arabic digits without it, so this sticks
/// to `DateFormatter` for reliability across iOS versions.
enum HebrewDateFormatting {
    private static let hebrewCalendar: Calendar = {
        var cal = Calendar(identifier: .hebrew)
        cal.locale = Locale(identifier: "he-IL@numbers=hebr")
        return cal
    }()

    private static let dayFormatter: DateFormatter = {
        let locale = Locale(identifier: "he-IL@numbers=hebr")
        var calendar = Calendar(identifier: .hebrew)
        calendar.locale = locale
        let f = DateFormatter()
        f.calendar = calendar
        f.locale = locale
        f.dateFormat = "d"
        return f
    }()

    private static let monthFormatter: DateFormatter = {
        let locale = Locale(identifier: "he-IL@numbers=hebr")
        var calendar = Calendar(identifier: .hebrew)
        calendar.locale = locale
        let f = DateFormatter()
        f.calendar = calendar
        f.locale = locale
        f.dateFormat = "MMMM"
        return f
    }()

    private static let fullFormatter: DateFormatter = {
        let locale = Locale(identifier: "he-IL@numbers=hebr")
        var calendar = Calendar(identifier: .hebrew)
        calendar.locale = locale
        let f = DateFormatter()
        f.calendar = calendar
        f.locale = locale
        f.dateFormat = "d MMMM y"
        return f
    }()

    /// Compact per-cell subtitle for grid views: just the day in gematria
    /// letters (e.g. "י״ח"), since the month/year repeating on every cell
    /// in a Month or Week grid is redundant — and was rendering as a wall
    /// of crunched-together month/year text once per day. On the 1st of a
    /// Hebrew month (Rosh Chodesh) the month name is included too, so
    /// month transitions are still visible. Mirrors hebrew_day_label() in
    /// assistant/hebrew_calendar.py on the Mac app.
    static func string(for date: Date) -> String {
        let day = hebrewCalendar.component(.day, from: date)
        if day == 1 {
            return "\(dayFormatter.string(from: date)) \(monthFormatter.string(from: date))"
        }
        return dayFormatter.string(from: date)
    }

    /// Full Hebrew date in gematria letters, e.g. "כ״ט תשרי תשפ״ו" — for
    /// contexts showing a single date once (e.g. Day view's header),
    /// rather than repeated across a grid of cells.
    static func fullString(for date: Date) -> String {
        fullFormatter.string(from: date)
    }
}

/// Category → color, shared by Month/Week/Day so a holiday reads the same
/// color everywhere instead of each view picking its own (Week/Day used to
/// hardcode `.orange` for every category). Mirrors `_HOLIDAY_COLORS` in
/// assistant/calendar_ui/month_view.py — keep the two in sync if retuned.
extension Holiday {
    var color: Color {
        switch category {
        case "major": return Color(hex: "#c9a227") ?? .yellow
        case "minor": return Color(hex: "#0e9f8c") ?? .teal
        case "fast":  return Color(hex: "#6b7280") ?? .gray
        default:      return Color(hex: "#2563a8") ?? .blue
        }
    }
}

/// Each kind of Jewish day tinted, the whole day (TASKS 78): the colours the
/// Mac computed (`GET /observance/days`: each row's `color`, "" for an ordinary
/// day or with tinting off), kept so they survive the Mac being away. Display
/// only: nothing here decides what may be booked.
@MainActor
final class DayTints: ObservableObject {
    static let shared = DayTints()
    @Published private(set) var colors: [String: String]
    private static let key = "dayTints.v1"

    private init() {
        colors = (UserDefaults.standard.dictionary(forKey: Self.key) as? [String: String]) ?? [:]
    }

    /// The faint wash for an ISO day, or nil.
    func tint(_ iso: String) -> Color? {
        guard let hex = colors[iso], !hex.isEmpty, let c = Color(hex: hex) else { return nil }
        return c.opacity(0.16)
    }

    /// Ask the Mac for [from, to] (in 62-day pieces, its limit) and keep the
    /// answer; with the Mac away the cache is all there is, and that is fine.
    func ensure(api: APIClient, from: Date, to: Date) async {
        var start = from
        while start <= to {
            let end = min(to, Calendar.current.date(byAdding: .day, value: 61, to: start) ?? to)
            if let got = await api.dayTintColors(start: start, end: end) {
                for (day, hex) in got { colors[day] = hex }
                UserDefaults.standard.set(colors, forKey: Self.key)
            }
            guard let next = Calendar.current.date(byAdding: .day, value: 1, to: end) else { break }
            start = next
        }
    }
}
