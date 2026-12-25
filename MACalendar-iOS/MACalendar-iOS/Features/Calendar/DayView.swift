import SwiftUI

struct DayView: View {
    var date: Date
    /// Bumped by every load(); only the newest one's answer is drawn.
    @State private var loadGeneration = 0
    @EnvironmentObject var api: APIClient
    @ObservedObject private var tints = DayTints.shared
    @EnvironmentObject var settings: AppSettings
    @State private var events: [CalendarEvent] = []
    @State private var holidays: [Holiday] = []
    /// Birthdays, anniversaries, parasha … (Occasions.swift, Q73)
    @State private var occasions: [OccasionBanner] = []
    /// Open to-dos due this day that have no event (TASKS 70).
    @State private var dueTodos: [Todo] = []
    @State private var editingOccasion: Occasion?
    @State private var holyWindows: [HolyWindow] = []
    @State private var selected: CalendarEvent?
    @State private var popped: Int?
    @State private var now: Date = Date()
    private let timer = Timer.publish(every: 60, on: .main, in: .common).autoconnect()

    /// Settings ▸ Appearance ▸ Show hours: only these hours are drawn,
    /// widened for an event outside them today (CalendarPrefs.shownSpan).
    @State private var viewportH: CGFloat = 0
    private var span: (Int, Int) {
        CalendarPrefs.shownSpan(from: settings.hoursFrom, to: settings.hoursTo,
                                times: timed.map { ($0.startTime, $0.endTime) })
    }
    /// Your own events go on the hours; a shared or linked calendar's are
    /// chips above them (FeedChips), so they neither cover the day nor
    /// stretch the hours shown to a full 24.
    private var timed: [CalendarEvent] { FeedChips.split(events).timed }
    private var chips: [CalendarEvent] { FeedChips.split(events).chips }
    private var hourHeight: CGFloat {
        CalendarPrefs.hourHeight(viewport: viewportH - 8, from: span.0, to: span.1,
                                 minH: 24, maxH: 110, fallback: 56)
    }

    private var dateStr: String { ISO8601DateFormatter.yyyyMMdd.string(from: date) }

    var body: some View {
        VStack(spacing: 0) {
            if settings.hebrewDisplayMode != "english" || !holidays.isEmpty || !occasions.isEmpty
                || !dueTodos.isEmpty || !chips.isEmpty {
                VStack(alignment: .leading, spacing: 2) {
                    if settings.hebrewDisplayMode != "english" {
                        Text(HebrewDateFormatting.fullString(for: date))
                            .font(.caption)
                            .foregroundColor(.secondary)
                    }
                    ForEach(holidays) { h in
                        HStack(spacing: 4) {
                            Ico(h.isErev(on: dateStr) ? "moon" : "star_of_david", size: 12)
                            Text(h.isErev(on: dateStr) ? "Erev \(h.nameEn)" : h.nameEn)
                        }
                            .font(.caption.weight(.semibold))
                            .foregroundColor(h.color)
                    }
                    ForEach(occasions) { o in
                        Button {
                            guard o.editable, let oid = o.occasionId else { return }
                            Task {
                                if let p = await api.occasions(),
                                   let rec = p.occasions.first(where: { $0.id == oid }) {
                                    editingOccasion = rec
                                }
                            }
                        } label: {
                            HStack(spacing: 4) { Ico(o.icon, size: 12); Text(o.title) }
                                .font(.caption.weight(.semibold))
                                .foregroundColor(o.uiColor)
                        }
                        .buttonStyle(.plain)
                        .accessibilityHint(o.editable ? "Opens it to edit" : "")
                    }
                    FeedChipList(chips: chips.map { ("", $0) }, fontSize: max(settings.fontDay - 3, 11),
                                 onOpen: { selected = $0 })
                    ForEach(dueTodos) { t in
                        Button { CalendarTodos.open(t) } label: {
                            Text("⊙ \(t.ownerPrefix)\(t.title)")
                                .font(.caption)
                                .foregroundColor(.primary)
                                .lineLimit(1)
                        }
                        .buttonStyle(.plain)
                        .accessibilityHint("Shows it in Tasks")
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal)
                .padding(.top, 6)
            }
            dayTimeline
        }
        .sheet(item: $editingOccasion) { o in
            OccasionEditor(occasion: o, onDone: { load() })
        }
    }

    private var dayTimeline: some View {
        ScrollViewReader { proxy in
            ScrollView {
                Color.clear.frame(height: 0).id("top")
                ZStack(alignment: .topLeading) {
                    // The whole day by its kind (TASKS 78), under everything.
                    if settings.showHolidays, let t = tints.tint(dateStr) {
                        t.padding(.leading, 44).frame(height: hourHeight * 24)
                    }
                    // Shabbat / yom tov wash, under everything else. Offset
                    // past the hour labels so only the event area is tinted.
                    if !holyWindows.isEmpty {
                        HolyTint(day: date, windows: holyWindows, hourHeight: hourHeight)
                            .padding(.leading, 44)
                            .frame(height: hourHeight * 24)
                    }

                    // Hour grid lines
                    VStack(spacing: 0) {
                        ForEach(0..<24, id: \.self) { hour in
                            HStack(alignment: .top, spacing: 8) {
                                Text(hourLabel(hour))
                                    .font(.caption2)
                                    .foregroundColor(.secondary)
                                    .frame(width: 36, alignment: .trailing)
                                Rectangle()
                                    .fill(Color(.separator))
                                    .frame(height: 0.5)
                                    .padding(.top, 8)
                            }
                            .frame(height: hourHeight)
                        }
                    }

                    // Event blocks — overlapping events stack like a binder;
                    // tap a buried card to pop it out, tap again to open it.
                    GeometryReader { geo in
                        let colW = geo.size.width - 44 - 8
                        // The title line stays clear of the cards stacked on top.
                        // Only the title: clearing the time line too pushed the
                        // next card into the one after it and cost THAT card
                        // its title — a title beats a time.
                        let titleLine: CGFloat = settings.fontDay * 1.3 + 8
                        // the first all-day event is a block; the rest are chips under its name
                        let split = FeedChips.ownAllDay(timed)
                        let font = CGFloat(settings.fontDay)
                        let chipsEnd = FeedChips.gridChipEnd(count: split.chips.count, font: font)
                        let holdsChips: (CalendarEvent) -> Bool = { !split.chips.isEmpty && FeedChips.isAllDay($0) }
                        let band: (StackedEvent) -> CGFloat = { (s: StackedEvent) -> CGFloat in holdsChips(s.event) ? chipsEnd : titleLine }
                        let items = EventStacking.clearTitles(
                            EventStacking.layout(split.blocks, hourHeight: hourHeight, minHeight: 24),
                            band: band, minHeight: 24)
                        let poppedCluster = items.first { $0.id == popped }?.cluster
                        ForEach(items) { it in
                            let isPopped = popped == it.id
                            let inset = isPopped ? 0 : EventStacking.inset(depth: it.depth, size: it.stackSize, step: 14, readStep: 110, width: colW)
                            let strip = isPopped ? 0 : EventStacking.titleStrip(it, in: items, band: band,
                                                                                step: 14, readStep: 110, width: colW)
                            EventBlock(event: it.event, height: it.height, strip: strip,
                                       textHeight: holdsChips(it.event) && !isPopped ? FeedChips.gridChipTop(font: font) : nil)
                                .frame(width: max(colW - inset, 40), height: it.height)
                                .modifier(OwnerEdge(event: it.event, radius: 6))
                                .modifier(StackedCardModifier(stacked: it.stackSize > 1, popped: isPopped,
                                                              dimmed: poppedCluster == it.cluster && !isPopped, radius: 6))
                                .offset(x: 44 + inset, y: it.top)
                                .zIndex(isPopped ? 1000 : Double(it.depth))
                                .onTapGesture {
                                    if it.stackSize > 1 && !isPopped { popped = it.id } else { selected = it.event }
                                }
                        }
                        if !split.chips.isEmpty {
                            GridAllDayChips(chips: split.chips, font: font, width: max(colW - 14, 40),
                                            onOpen: { selected = $0 })
                                .offset(x: 58, y: FeedChips.gridChipTop(font: font))
                                .zIndex(500)          // over the blocks, under one popped out
                        }
                    }
                    .frame(height: hourHeight * 24)

                    // Shabbat / yom tov lines, at the exact minute, above the
                    // events and transparent to taps on them.
                    if !holyWindows.isEmpty {
                        HolyLines(day: date, windows: holyWindows, hourHeight: hourHeight,
                                  fontSize: max(settings.fontDay - 4, 9))
                            .padding(.leading, 44)
                            .padding(.trailing, 8)
                            .frame(height: hourHeight * 24)
                    }

                    // Current time line (today only) — follows the accent
                    // color, same convention as the Mac app.
                    if Calendar.current.isDate(date, inSameDayAs: now) {
                        Circle()
                            .fill(settings.accentColor)
                            .frame(width: 10, height: 10)
                            .offset(x: 39, y: nowY - 5)
                        settings.accentColor
                            .frame(height: 2)
                            .padding(.trailing, 8)
                            .offset(x: 49, y: nowY - 1)
                    }
                }
                // the 24-hour canvas, seen through a window on the shown hours
                .frame(height: hourHeight * 24, alignment: .top)
                .offset(y: -CGFloat(span.0) * hourHeight)
                .frame(height: CGFloat(span.1 - span.0) * hourHeight, alignment: .top)
                .clipped()
                .padding(.top, 8)
                .contentShape(Rectangle())
                .onTapGesture { popped = nil }
            }
            .background(GeometryReader { g in
                Color.clear
                    .onAppear { viewportH = g.size.height }
                    .onChange(of: g.size.height) { h in viewportH = h }
            })
            .onChange(of: settings.hoursFrom) { _ in proxy.scrollTo("top", anchor: .top) }
            .onAppear {
                proxy.scrollTo("top", anchor: .top)
                // The phone's copy first: the day used to stay empty until
                // the network answered, on every first appear.
                events = LocalStore.shared.eventsForDate(DateFormatter.isoDay.string(from: date))
                load()
            }
            .onChange(of: date) { _ in
                // Show local cache for the new date immediately so the
                // user never sees the previous day's events while waiting
                // for the network (or offline fallback) to respond.
                let d = DateFormatter.isoDay.string(from: date)
                events = LocalStore.shared.eventsForDate(d)
                holyWindows = settings.showShabbatTimes
                    ? LocalStore.shared.holyWindowsBetween(
                        ISO8601DateFormatter.yyyyMMdd.string(from: date.addingTimeInterval(-86400)),
                        ISO8601DateFormatter.yyyyMMdd.string(from: date.addingTimeInterval(86400)))
                        .filter { $0.overlaps(day: date) }
                    : []
                popped = nil
                proxy.scrollTo("top", anchor: .top)
                load()
            }
        }
        // .sheet(item:) is safe: the sheet only opens when selected is
        // non-nil, so we can never get a blank grey sheet from a nil guard.
        .onReceive(timer) { d in now = d }
        // Anything that changes events elsewhere (voice command, Mac edit, poll) lands here at once.
        .onChange(of: api.refreshTick) { _ in load() }
        .sheet(item: $selected) { ev in
            EventDetailView(event: ev, onDismiss: load)
        }
    }

    private var nowY: CGFloat {
        let comps = Calendar.current.dateComponents([.hour, .minute], from: now)
        return CGFloat((comps.hour ?? 0) * 60 + (comps.minute ?? 0)) / 60 * hourHeight
    }

    private func load() {
        let targetDate = date          // capture before entering the Task
        if settings.showHolidays {
            Task { await DayTints.shared.ensure(api: api, from: targetDate, to: targetDate) }
        }
        dueTodos = CalendarTodos.due(on: DateFormatter.isoDay.string(from: targetDate))
        loadGeneration += 1
        let mine = loadGeneration
        Task {
            let fresh = (try? await api.eventsForDay(targetDate))
                ?? LocalStore.shared.eventsForDate(DateFormatter.isoDay.string(from: targetDate))
            // Only the newest load draws. `date == targetDate` could not guard
            // this: `date` is a plain property of the struct copy that started
            // the Task, so it always equalled targetDate and a slow answer for
            // an earlier day overwrote the day on screen.
            if mine == loadGeneration {
                events = fresh
            }
        }
        loadHolyWindows(for: targetDate)
        Task {
            let fresh = await api.occasionBanners(start: targetDate, end: targetDate)
            if date == targetDate { occasions = fresh }
        }
        guard settings.showHolidays else { holidays = []; return }
        Task {
            let fresh = (try? await api.holidays(start: targetDate, end: targetDate, israel: settings.israelHolidays)) ?? []
            if date == targetDate {
                holidays = fresh
            }
        }
    }

    /// The Shabbat lines for this day. A day either side is asked for because
    /// the Mac files a window by ITS clock's days, and a phone in another time
    /// zone can see a window's edge on a neighbouring civil date.
    private func loadHolyWindows(for targetDate: Date) {
        guard settings.showShabbatTimes else { holyWindows = []; return }
        Task {
            let cal = Calendar.current
            let from = cal.date(byAdding: .day, value: -1, to: targetDate) ?? targetDate
            let to = cal.date(byAdding: .day, value: 1, to: targetDate) ?? targetDate
            let fresh = await api.holyWindows(start: from, end: to, israel: settings.israelHolidays)
            if date == targetDate {
                holyWindows = fresh.filter { $0.overlaps(day: targetDate) }
            }
        }
    }

    private func position(_ ev: CalendarEvent) -> (CGFloat, CGFloat)? {
        guard let start = minutesFromMidnight(ev.startTime),
              let end   = minutesFromMidnight(ev.endTime), end > start else { return nil }
        let top    = CGFloat(start) / 60 * hourHeight
        let height = max(CGFloat(end - start) / 60 * hourHeight, 24)
        return (top, height)
    }

    private func minutesFromMidnight(_ t: String) -> Int? {
        let parts = t.split(separator: ":").compactMap { Int($0) }
        guard parts.count == 2 else { return nil }
        return parts[0] * 60 + parts[1]
    }

    private func hourLabel(_ h: Int) -> String {
        CalendarPrefs.hourLabel(h, clock24: settings.clock24)
    }
}

private struct EventBlock: View {
    @EnvironmentObject var settings: AppSettings
    var event: CalendarEvent
    var height: CGFloat
    /// Visible width when buried in a stack (0 = whole card) — the text wraps
    /// inside it so the strip that shows can be read.
    var strip: CGFloat = 0
    /// Where its text must stop, when all-day chips sit under it; nil = the whole block.
    var textHeight: CGFloat? = nil

    var body: some View {
        let room = textHeight ?? height
        let textColor = Color.onColor(hex: event.color.isEmpty ? settings.accentColorHex : event.color)
        RoundedRectangle(cornerRadius: 6)
            .fill(Color(hex: event.color) ?? settings.accentColor)
            .overlay(alignment: .topLeading) {
                VStack(alignment: .leading, spacing: 2) {
                    // The title gets the lines the block has room for — never cut
                    // off mid-word while there is space below it.
                    IconTitle(title: event.ownerPrefix + event.donePrefix + event.title, icons: event.icons, size: settings.fontDay)
                        .font(.system(size: settings.fontDay, weight: .semibold)).foregroundColor(textColor)
                        .lineLimit(max(1, Int((room - 8) / (settings.fontDay * 1.25))))
                        .fixedSize(horizontal: false, vertical: true)
                    if room >= settings.fontDay * 2.6 + 8 {
                        Text(event.displayTime).font(.system(size: settings.fontDay - 2)).foregroundColor(textColor.opacity(0.85))
                    }
                    // A planned session carries the part worth reading — the
                    // pace and the intervals — in its body. Show it on the grid
                    // when the block is tall enough to hold a line without
                    // crowding the title; a 30-minute block is not.
                    if !event.description.isEmpty, textHeight == nil, height >= 46 {
                        Text(event.description)
                            .font(.system(size: settings.fontDay - 2))
                            .foregroundColor(textColor.opacity(0.85))
                            .lineLimit(height >= 70 ? 3 : 1)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                .frame(maxWidth: strip > 0 ? max(strip - 8, 20) : nil, alignment: .leading)
                .padding(4)
            }
            .frame(height: height)
    }
}

extension Color {
    init?(hex: String) {
        let h = hex.trimmingCharacters(in: .init(charactersIn: "#"))
        guard h.count == 6, let wren = UInt64(h, radix: 16) else { return nil }
        self.init(
            red:   Double((wren >> 16) & 0xFF) / 255,
            green: Double((wren >> 8)  & 0xFF) / 255,
            blue:  Double(wren & 0xFF)          / 255
        )
    }
}
