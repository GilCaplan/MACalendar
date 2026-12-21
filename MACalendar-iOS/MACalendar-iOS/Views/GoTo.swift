import Foundation

/// The result card's "go to" buttons: one per row the command wrote, so you
/// can open it and check it (Gil, 2026-12-20: "a redirect button for each
/// event made so that user can go there through that button to check it out").
///
/// The Mac's card has had them since 2026-12-13 (`thinking_panel._add_go_to`);
/// this is the phone's copy and says the same words. The rows come from the
/// engine's `go_to` (`assistant/engine/__init__.py` `_go_to_rows`).
enum GoTo {
    /// Buttons shown before the rest go into one "N more…" menu (Mac: `GO_VISIBLE`).
    static let visible = 3

    /// The button's words. One row: "Go to event · Tue 15 Dec". Several: each
    /// says WHICH ("Call the plumber · Tue 15 Dec", "To-do · call the plumber"),
    /// because "Go to event" twice wouldn't tell them apart.
    static func label(kind: String, title: String, date: String, only: Bool) -> String {
        let isTodo = kind == "todo"
        var t = title.trimmingCharacters(in: .whitespaces)
        if t.count > 26 {
            t = String(t.prefix(25)).trimmingCharacters(in: .whitespaces) + "…"
        }
        let head = only ? (isTodo ? "Go to to-do" : "Go to event")
                        : (isTodo ? "To-do · \(t)" : (t.isEmpty ? "Event" : t))
        guard !isTodo, let when = day(date) else { return head }
        return "\(head) · \(when)"
    }

    /// "Tue 15 Dec" for "2026-12-15"; nil when it isn't a date.
    static func day(_ iso: String) -> String? {
        let parse = DateFormatter()
        parse.locale = Locale(identifier: "en_US_POSIX")
        parse.timeZone = .current
        parse.dateFormat = "yyyy-MM-dd"
        guard let d = parse.date(from: iso) else { return nil }
        let show = DateFormatter()
        show.locale = Locale(identifier: "en_US_POSIX")
        show.timeZone = .current
        show.dateFormat = "EEE d MMM"
        return show.string(from: d)
    }
}
