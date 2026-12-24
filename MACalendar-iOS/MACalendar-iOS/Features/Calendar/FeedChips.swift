import SwiftUI

/// Somebody else's calendar is a row of chips, not blocks on the hours — the
/// phone's copy of `assistant/calendar_ui/feed_events.py`, so both draw it
/// the same way.
///
/// Gil, 2026-12-15, of the team calendar: "a small square with the title
/// showing not tied to hour". Its all-day items came in as 00:00–23:59 and
/// drew as full-height slabs over his own week; the Mac moved them to the
/// all-day strip, and the phone kept the slabs until this file.
///
/// - **Behind**: a row someone shared (`shared`) or one from a read-only link
///   feed (`source == "ics"`).
/// - Every such row is a chip in time order, all-day ones first, its time in
///   the chip; the viewer's own events are left exactly where they were.
/// - Except one the person shows as a normal event (`onHours`, 2026-12-24),
///   which goes on the hours; an all-day one has none and stays a chip.
enum FeedChips {
    static let feedSource = "ics"

    static func behind(_ e: CalendarEvent) -> Bool {
        e.shared == true || (e.source == feedSource && ((e.onHours ?? 0) == 0 || isAllDay(e)))
    }

    static func isAllDay(_ e: CalendarEvent) -> Bool {
        e.startTime == "00:00" && (e.endTime == "23:59" || e.endTime == "24:00")
    }

    /// (on the hours, chips)
    static func split(_ events: [CalendarEvent]) -> (timed: [CalendarEvent], chips: [CalendarEvent]) {
        let chips = events.filter(behind).sorted {
            (isAllDay($0) ? 0 : 1, $0.startTime) < (isAllDay($1) ? 0 : 1, $1.startTime)
        }
        return (events.filter { !behind($0) }, chips)
    }

    /// "All day", or "10:00–11:00": a chip is not on the hours, so it says them.
    static func when(_ e: CalendarEvent) -> String {
        if isAllDay(e) || e.startTime.isEmpty { return "All day" }
        return e.endTime.isEmpty || e.endTime == e.startTime ? e.startTime : "\(e.startTime)–\(e.endTime)"
    }
}

/// The first `limit` chips one per line, the rest under an expander; shared by
/// the day and the week so they collapse the same way (Gil, 2026-12-16: "one per
/// line ... minimize the rest with an option to expand").
struct FeedChipList: View {
    @EnvironmentObject var settings: AppSettings
    var chips: [(label: String, event: CalendarEvent)]
    var fontSize: CGFloat
    var limit = 3
    var onOpen: (CalendarEvent) -> Void
    @State private var expanded = false

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            ForEach(Array((expanded ? chips : Array(chips.prefix(limit))).enumerated()), id: \.offset) { _, c in
                Button { onOpen(c.event) } label: {
                    FeedChip(event: c.event, fontSize: fontSize, showTime: true, dayLabel: c.label)
                }
                .buttonStyle(.plain)
                .accessibilityHint("Opens it")
            }
            if chips.count > limit {
                Button(expanded ? "Show less" : "+\(chips.count - limit) more") {
                    withAnimation { expanded.toggle() }
                }
                .font(.caption).foregroundColor(.secondary)
            }
        }
    }
}

/// One chip: a small rounded square in the event's colour, its title, and the
/// time when it has one (the day view has room for it; the week does not).
struct FeedChip: View {
    @EnvironmentObject var settings: AppSettings
    var event: CalendarEvent
    var fontSize: CGFloat
    var showTime: Bool = false
    /// "Tue" before the title when a list spans days (the week's)
    var dayLabel: String = ""

    var body: some View {
        let fill = Color(hex: event.color) ?? settings.accentColor
        HStack(spacing: 3) {
            if !dayLabel.isEmpty { Text(dayLabel.uppercased()).bold().opacity(0.75) }
            Text(event.title)
                .lineLimit(1)
            if showTime && !FeedChips.isAllDay(event) {
                Text(FeedChips.when(event)).opacity(0.75)
            }
        }
        .font(.system(size: fontSize, weight: .medium))
        .foregroundColor(Color.onColor(hex: event.color.isEmpty ? settings.accentColorHex : event.color))
        .padding(.horizontal, 4)
        .padding(.vertical, 1)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 3).fill(fill.opacity(0.85)))
        .accessibilityElement(children: .combine)
        .accessibilityLabel("\(event.title), \(FeedChips.when(event))")
    }
}
