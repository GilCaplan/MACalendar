import SwiftUI

struct MonthGridView: View {
    @EnvironmentObject var settings: AppSettings
    var year: Int
    var month: Int
    /// The day you MARKED by tapping it, or nil. A tap marks a day, a tap on
    /// the marked day clears it, and nothing marks one for you: paging months
    /// leaves it alone. Week and Day open on it (CalendarTabView).
    @Binding var markedDate: Date?
    var events: [CalendarEvent]
    var holidays: [Holiday] = []
    /// Shabbat / yom tov windows — a day where one begins or ends shows the
    /// minute in small yellow type.
    var holyWindows: [HolyWindow] = []
    var onDateSelected: ((Date) -> Void)? = nil
    /// Birthdays, anniversaries, parasha … (Occasions.swift, Q73)
    var occasions: [OccasionBanner] = []

    private let columns = Array(repeating: GridItem(.flexible(), spacing: 0), count: 7)
    private var dayHeaders: [String] { CalendarPrefs.dayHeaders(mondayFirst: settings.weekStartsMonday) }

    var body: some View {
        VStack(spacing: 0) {
            // Day headers
            HStack(spacing: 0) {
                ForEach(dayHeaders, id: \.self) { h in
                    Text(h)
                        .font(.system(size: settings.fontMonth - 4))
                        .fontWeight(.semibold)
                        .foregroundColor(.secondary)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 4)
                }
            }
            Divider()

            // Day grid
            LazyVGrid(columns: columns, spacing: 0) {
                ForEach(gridDays, id: \.self) { date in
                    DayCell(date: date, isCurrentMonth: isCurrentMonth(date),
                            isSelected: markedDate.map { Calendar.current.isDate(date, inSameDayAs: $0) } ?? false,
                            events: events(for: date),
                            holidays: holidaysForDay(date),
                            occasions: occasions.filter { $0.date == ISO8601DateFormatter.yyyyMMdd.string(from: date) },
                            holyMarks: holyMarks(for: date))
                        .contentShape(Rectangle())
                        .onTapGesture {
                            if let m = markedDate, Calendar.current.isDate(m, inSameDayAs: date) {
                                markedDate = nil
                            } else {
                                markedDate = date
                                onDateSelected?(date)
                            }
                        }
                }
            }
        }
    }

    private var gridDays: [Date] {
        let cal = Calendar(identifier: .gregorian)
        let comps = DateComponents(year: year, month: month, day: 1)
        guard let firstDay = cal.date(from: comps) else { return [] }
        let start = CalendarPrefs.weekStart(of: firstDay, mondayFirst: settings.weekStartsMonday)
        return (0..<42).compactMap { cal.date(byAdding: .day, value: $0, to: start) }
    }

    private func isCurrentMonth(_ date: Date) -> Bool {
        let c = Calendar.current
        return c.component(.month, from: date) == month && c.component(.year, from: date) == year
    }

    private func events(for date: Date) -> [CalendarEvent] {
        let d = ISO8601DateFormatter.yyyyMMdd.string(from: date)
        return events.filter { $0.date == d }
    }

    private func holidaysForDay(_ date: Date) -> [Holiday] {
        let d = ISO8601DateFormatter.yyyyMMdd.string(from: date)
        return holidays.filter { $0.spans(d) }
    }

    /// The candle-lighting / nightfall minutes falling on *date*.
    private func holyMarks(for date: Date) -> [HolyTimes.Mark] {
        HolyTimes.marks(day: date, windows: holyWindows, hourHeight: 1)
    }
}

private struct DayCell: View {
    @EnvironmentObject var settings: AppSettings
    @ObservedObject private var tints = DayTints.shared
    var date: Date
    var isCurrentMonth: Bool
    var isSelected: Bool
    var events: [CalendarEvent]
    var holidays: [Holiday] = []
    var occasions: [OccasionBanner] = []
    var holyMarks: [HolyTimes.Mark] = []

    private var dayNum: String { "\(Calendar.current.component(.day, from: date))" }
    private var isToday: Bool  { Calendar.current.isDateInToday(date) }
    private var dateStr: String { ISO8601DateFormatter.yyyyMMdd.string(from: date) }

    var body: some View {
        VStack(spacing: 2) {
            ZStack {
                if isToday {
                    Circle().fill(settings.accentColor).frame(width: settings.fontMonth * 2, height: settings.fontMonth * 2)
                }
                Text(dayNum)
                    .font(.system(size: settings.fontMonth, weight: isToday ? .bold : .regular))
                    .foregroundColor(isToday ? Color.onColor(hex: settings.accentColorHex) : isCurrentMonth ? .primary : .secondary)
            }

            if settings.hebrewDisplayMode != "english" {
                Text(HebrewDateFormatting.string(for: date))
                    .font(.system(size: max(7, settings.fontMonth - 5)))
                    .foregroundColor(.secondary)
                    .lineLimit(1)
                    .minimumScaleFactor(0.6)
            }

            ForEach(occasions.prefix(2)) { o in
                Capsule().fill(o.uiColor).frame(height: 4).padding(.horizontal, 3)
            }
            ForEach(holidays) { h in
                Capsule()
                    .fill(h.color.opacity(h.isErev(on: dateStr) ? 0.4 : 1.0))
                    .frame(height: 4)
                    .padding(.horizontal, 3)
            }

            // Shabbat / yom tov begins or ends today: the minute, in yellow.
            ForEach(holyMarks) { m in
                HStack(spacing: 1) {
                    Image(systemName: m.isStart ? "flame.fill" : "moon.stars.fill")
                    Text(m.short)
                }
                .font(.system(size: max(7, settings.fontMonth - 5), weight: .semibold))
                .foregroundColor(HolyTimes.yellow)
                .lineLimit(1)
                .minimumScaleFactor(0.6)
                .accessibilityLabel(m.text)
            }

            ForEach(events.prefix(2)) { ev in
                Capsule()
                    .fill(Color(hex: ev.color) ?? settings.accentColor)
                    .frame(height: 4)
                    .padding(.horizontal, 3)
            }
            if events.count > 2 {
                Text("+\(events.count - 2)")
                    .font(.system(size: settings.fontMonth - 4))
                    .foregroundColor(.secondary)
            }
            Spacer(minLength: 0)
        }
        .frame(maxWidth: .infinity, minHeight: 56)
        .padding(.top, 4).padding(.bottom, 3)        // the line under the week touched the Hebrew date
        .background(isCurrentMonth ? Color(.systemBackground) : Color(.systemGroupedBackground))
        // The whole day by its kind (TASKS 78), under the content.
        .background(settings.showHolidays ? tints.tint(dateStr) : nil)
        .overlay(alignment: .bottom) { Divider() }
        .overlay(alignment: .trailing) { Divider() }
        // The marked day: a square around the whole cell, so it reads apart
        // from today's filled circle.
        .overlay {
            if isSelected {
                RoundedRectangle(cornerRadius: 4)
                    .stroke(settings.accentColor, lineWidth: 2)
                    .padding(1)
            }
        }
        .accessibilityAddTraits(isSelected ? .isSelected : [])
    }
}
