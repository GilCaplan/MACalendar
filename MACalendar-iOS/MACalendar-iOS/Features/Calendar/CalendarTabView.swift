import SwiftUI

/// Where the rest of the app asks the calendar to go somewhere.
///
/// The calendar tab owns its own month/week/day state now that it is a feature
/// rather than a slab of ContentView — but two things outside it still have to
/// steer it: a tapped reminder ("show me that event's day") and the app's
/// foreground/poll cycle ("the Mac changed something, re-read the month"). This
/// is that seam, and it is deliberately tiny: a date to show and a token to
/// bump. Anything richer would put calendar logic back in the shell, which is
/// what the Feature convention exists to stop.
@MainActor
final class CalendarNavigator: ObservableObject {
    static let shared = CalendarNavigator()

    /// The day the week/day views are showing, and what a new event defaults to.
    @Published var selectedDate = Date() {
        didSet {                    // any later pick wins over the mark made in Month
            if let m = markedDate, !Calendar.current.isDate(m, inSameDayAs: selectedDate) { markedDate = nil }
        }
    }
    /// The month the grid is showing. Usually follows `selectedDate`; they part
    /// company while you page through months without picking a day.
    @Published var viewedDate = Date()
    /// A day marked on the month grid, or nil. Only a tap sets it and a second
    /// tap clears it; switching to Week or Day goes to it. A jump elsewhere
    /// (Today, a search result, a reminder) clears it.
    @Published var markedDate: Date? = nil
    /// Bumped to mean "re-read the month from the Mac". A token rather than a
    /// method call because the caller is a background loop and the reader is a
    /// SwiftUI view that may not exist yet.
    @Published private(set) var reloadToken = 0

    private init() {}

    /// Bring a specific day into view (a reminder tap, a search result).
    func show(_ date: Date) {
        markedDate = nil
        selectedDate = date
        viewedDate = date
        reload()
    }

    func reload() { reloadToken &+= 1 }

    /// An event to open in its sheet, from outside the calendar: a task's
    /// "Open Event" (TASKS 70). The calendar shows its day and opens it.
    @Published var openEventId: Int? = nil

    func open(eventId: Int) {
        if let e = LocalStore.shared.event(eventId), let d = DateFormatter.isoDay.date(from: e.date) {
            show(d)
        }
        openEventId = eventId
    }
}

/// A to-do to bring into view in Tasks: an event's "Show in Tasks" (TASKS 70).
final class TaskFocus: ObservableObject {
    static let shared = TaskFocus()
    @Published var todoId: Int? = nil
    private init() {}
}

/// The Calendar feature's tab: month / week / day, the create button and the
/// search sheet that opens from its toolbar.
///
/// This was `ContentView.calendarContent` plus half of ContentView's state. It
/// moved here whole so the shell holds nothing calendar-shaped: the shell now
/// only knows there is a feature called "calendar" and asks it for a view.
/// Sideways, the calendar is just the schedule, full screen (Gil, 2026-10-10:
/// "when turn device sideways just open up only the schedule and sort of full
/// screen it and can minimize the rest"). `showControls` brings the rest back
/// for a moment; the app frame (ContentView) reads it too, for the tab bar.
final class CalendarFocus: ObservableObject {
    static let shared = CalendarFocus()
    @Published var showControls = false
}

struct CalendarTabView: View {
    @EnvironmentObject var api: APIClient
    @EnvironmentObject var settings: AppSettings
    @ObservedObject private var nav = CalendarNavigator.shared
    @ObservedObject private var focus = CalendarFocus.shared
    @Environment(\.verticalSizeClass) private var vSize
    /// Sideways on a phone, controls tucked away.
    private var focused: Bool { vSize == .compact && !focus.showControls }

    /// Opens on the view chosen in Settings → Appearance ("Open calendar on"),
    /// Week unless changed. Read from the same UserDefaults key AppSettings
    /// writes, because @State is initialised before the environment exists.
    @State private var calendarView: CalendarMode =
        CalendarMode(rawValue: UserDefaults.standard.string(forKey: "defaultCalendarView") ?? "week") ?? .week
    @State private var monthEvents: [CalendarEvent] = []
    @State private var monthHolidays: [Holiday] = []
    /// Birthdays, anniversaries, parasha … and the countdowns (Q73).
    @State private var monthOccasions: [OccasionBanner] = []
    @State private var countdowns: [OccasionCountdown] = OccasionCache.shared.countdowns()
    @State private var editingOccasion: Occasion?
    /// Shabbat / yom tov windows for the month and a week either side (the
    /// week view reaches across a month edge). Empty when the setting is off.
    @State private var monthHolyWindows: [HolyWindow] = []
    @State private var loadingMonth = false
    @State private var showCreateSheet = false
    /// A recording or its answer is on the screen.
    @State private var micBusy = false
    /// An event opened from outside the calendar (a task's "Open Event").
    @State private var openedEvent: CalendarEvent?
    @State private var showSearch = false
    /// Saved plans (local plan T17): named sets of events put on a week or a month.
    @State private var showPlans = false

    enum CalendarMode: String { case month, week, day }

    var body: some View {
        StackNavigation {
                    VStack(spacing: 0) {

                        if !focused {
                        Picker("View", selection: $calendarView) {
                            Text("Month").tag(CalendarMode.month)
                            Text("Week").tag(CalendarMode.week)
                            Text("Day").tag(CalendarMode.day)
                        }
                        .pickerStyle(.segmented)
                        .padding(.horizontal)
                        .padding(.vertical, 8)

                        // Countdowns (Settings ▸ Occasions): "⏳ 12 days · Wedding".
                        if !countdowns.isEmpty {
                            ScrollView(.horizontal, showsIndicators: false) {
                                HStack(spacing: 8) {
                                    ForEach(countdowns) { c in
                                        Button {
                                            Task {
                                                if let p = await api.occasions(),
                                                   let o = p.occasions.first(where: { $0.id == c.id }) {
                                                    editingOccasion = o
                                                }
                                            }
                                        } label: {
                                            HStack(spacing: 4) { Ico("hourglass", size: 12); Text("\(c.label) · \(c.title)") }
                                                .font(.caption.weight(.semibold))
                                                .padding(.horizontal, 10).padding(.vertical, 5)
                                                .background(Capsule().fill(Color.orange.opacity(0.18)))
                                        }
                                        .buttonStyle(.plain)
                                    }
                                }
                                .padding(.horizontal)
                            }
                            .padding(.bottom, 6)
                        }

                        Divider()
                        }

                        TabView(selection: $calendarView) {

                            // ── Month ──
                            VStack(spacing: 0) {
                                HStack {
                                    Button { shiftMonth(-1) } label: {
                                        Image(systemName: "chevron.left")
                                    }
                                    Spacer()
                                    Text(monthTitle).font(.headline)
                                    Spacer()
                                    Button { shiftMonth(1) } label: {
                                        Image(systemName: "chevron.right")
                                    }
                                }
                                .padding(.horizontal)
                                .padding(.vertical, 8)

                                MonthGridView(
                                    year: Calendar.current.component(.year, from: nav.viewedDate),
                                    month: Calendar.current.component(.month, from: nav.viewedDate),
                                    markedDate: $nav.markedDate,
                                    events: monthEvents,
                                    holidays: monthHolidays,
                                    holyWindows: monthHolyWindows,
                                    onDateSelected: { date in nav.viewedDate = date },
                                    occasions: monthOccasions
                                )
                                Spacer()
                            }
                            .tag(CalendarMode.month)
                            .task { await loadMonth() }
                            .onChange(of: nav.viewedDate) { _ in Task { await loadMonth() } }
                            .onAppear { nav.viewedDate = nav.selectedDate }
                            // Vertical swipe to move a month, in addition to the
                            // chevron buttons. `simultaneousGesture` (rather than
                            // `gesture`) so it doesn't steal the horizontal swipe
                            // the outer page TabView uses to switch Month/Week/Day.
                            .simultaneousGesture(
                                DragGesture(minimumDistance: 24)
                                    .onEnded { value in
                                        let h = value.translation.height
                                        let w = value.translation.width
                                        guard abs(h) > abs(w) * 1.5, abs(h) > 40 else { return }
                                        withAnimation { shiftMonth(h < 0 ? 1 : -1) }
                                    }
                            )

                            // ── Week ──
                            VStack(spacing: 0) {
                                HStack {
                                    Button { shiftWeek(-1) } label: {
                                        Image(systemName: "chevron.left")
                                    }
                                    Spacer()
                                    Text(weekTitle).font(.headline)
                                    Spacer()
                                    Button { shiftWeek(1) } label: {
                                        Image(systemName: "chevron.right")
                                    }
                                }
                                .padding(.horizontal)
                                .padding(.vertical, 8)

                                WeekView(
                                    selectedDate: $nav.selectedDate,
                                    events: monthEvents,
                                    holidays: monthHolidays,
                                    holyWindows: monthHolyWindows,
                                    onDateSelected: { date in
                                        nav.selectedDate = date
                                        nav.viewedDate = date
                                        Task { await loadMonth() }
                                    },
                                    occasions: monthOccasions
                                )
                            }
                            .tag(CalendarMode.week)
                            .onAppear {
                                nav.viewedDate = nav.selectedDate
                                Task { await loadMonth() }
                            }

                            // ── Day ──
                            VStack(spacing: 0) {
                                HStack {
                                    Button { shiftDay(-1) } label: {
                                        Image(systemName: "chevron.left")
                                    }
                                    Spacer()
                                    Text(dayTitle).font(.headline)
                                    Spacer()
                                    Button { shiftDay(1) } label: {
                                        Image(systemName: "chevron.right")
                                    }
                                }
                                .padding(.horizontal)
                                .padding(.vertical, 8)

                                DayView(date: nav.selectedDate)
                            }
                            .tag(CalendarMode.day)
                            .onAppear { nav.viewedDate = nav.selectedDate }

                        }
                        .tabViewStyle(.page(indexDisplayMode: .never))
                        // Week or Day with a day marked on the month: go to it.
                        // Nothing marked: they stay where they were.
                        .onChange(of: calendarView) { mode in
                            guard mode != .month, let m = nav.markedDate else { return }
                            nav.selectedDate = m
                            nav.viewedDate = m
                        }
                        .sheet(item: $editingOccasion) { o in
                            OccasionEditor(occasion: o, onDone: { Task { await loadMonth() } })
                        }

                        Spacer(minLength: 0)
                    }
                    .navigationTitle("MACalendar")
                    .navigationBarTitleDisplayMode(.inline)
                    .toolbar(focused ? .hidden : .visible, for: .navigationBar)
                    // Sideways: one small button brings the controls back (and
                    // tucks them away again).
                    .overlay(alignment: .topTrailing) {
                        if vSize == .compact {
                            Button {
                                withAnimation(.easeInOut(duration: 0.2)) { focus.showControls.toggle() }
                            } label: {
                                Image(systemName: focus.showControls
                                      ? "arrow.up.left.and.arrow.down.right"
                                      : "slider.horizontal.3")
                                    .font(.system(size: 14, weight: .semibold))
                                    .frame(width: 34, height: 34)
                                    .background(Circle().fill(.regularMaterial))
                            }
                            .accessibilityLabel(focus.showControls ? "Full-screen schedule" : "Show controls")
                            .accessibilityIdentifier("calendar-focus-toggle")
                            .padding(.trailing, 10).padding(.top, 4)
                        }
                    }
                    .toolbar {
                        ToolbarItem(placement: .principal) {
                            // In a festival's days, a small festive figure by the title (Easter egg).
                            HStack(spacing: 6) {
                                Text("MACalendar").font(.headline)
                                EggSeasonBadge()
                            }
                        }
                        ToolbarItem(placement: .navigationBarLeading) {
                            Button { showSearch = true } label: {
                                Image(systemName: "magnifyingglass")
                            }
                            .accessibilityLabel("Search")
                        }
                        ToolbarItem(placement: .navigationBarTrailing) {
                            HStack {
                                Button { showPlans = true } label: { Image(systemName: "list.bullet.rectangle") }
                                    .accessibilityLabel("Saved plans")
                                Button("Today") {
                                    nav.show(Date())
                                }
                            }
                        }
                    }
                    .overlay(alignment: .bottom) {
                        HStack(spacing: 20) {
                            VoiceButton(onRefresh: { refresh in
                                if refresh == "events" || refresh == "both" {
                                    Task { await loadMonth() }
                                }
                            }, onBusy: { micBusy = $0 })

                            Button {
                                showCreateSheet = true
                            } label: {
                                Image(systemName: "plus")
                                    .font(.system(size: 24, weight: .bold))
                                    .foregroundColor(Color.onColor(hex: settings.accentColorHex))
                                    .frame(width: 60, height: 60)
                                    .background(settings.accentColor)
                                    .clipShape(Circle())
                                    .shadow(radius: 4)
                            }
                        }
                        .padding(.bottom, 24)
                        // Sideways hides the buttons but keeps them: taken away, a
                        // recording under way was lost with them.
                        .opacity(focused && !micBusy ? 0 : 1)
                        .allowsHitTesting(!focused || micBusy)
                        .accessibilityHidden(focused && !micBusy)
                    }
                }
        // Something outside the calendar moved the month on (a reminder tap, the
        // foreground sync, the /changes poll). The view may have been off screen
        // when it happened, so this is where that lands rather than at the call site.
        .onChange(of: nav.reloadToken) { _ in Task { await loadMonth() } }
        // A task's "Open Event" (TASKS 70): its day is already showing; open it.
        .onReceive(nav.$openEventId) { id in
            guard let id else { return }
            nav.openEventId = nil
            if let e = LocalStore.shared.event(id) { openedEvent = e }
        }
        .sheet(item: $openedEvent) { ev in
            EventDetailView(event: ev, onDismiss: { nav.reload() })
        }
        .sheet(isPresented: $showCreateSheet) {
            let year    = Calendar.current.component(.year,  from: nav.selectedDate)
            let month   = Calendar.current.component(.month, from: nav.selectedDate)
            let day     = Calendar.current.component(.day,   from: nav.selectedDate)
            let dateStr = String(format: "%04d-%02d-%02d", year, month, day)

            EventDetailView(
                event: CalendarEvent(
                    id: 0, title: "", date: dateStr,
                    // The default length (Settings › Events, DEVQA Q51), not
                    // a fixed hour; the sheet refines it by category once a
                    // title is typed.
                    // Today: the next whole hour (TASKS 69); another day: 10:00.
                    startTime: newEventStart(on: nav.selectedDate),
                    endTime: EventDefaults.end(from: newEventStart(on: nav.selectedDate),
                                               minutes: EventDefaults.globalLength) ?? "11:00",
                    attendees: "", location: "",
                    description: "", color: settings.accentColorHex,
                    recurrence: "", recurrenceEnd: ""
                ),
                isNew: true,
                onDismiss: { Task { await loadMonth() } }
            )
        }
        .sheet(isPresented: $showPlans) { PlansView().environmentObject(api) }
        .sheet(isPresented: $showSearch) {
            SearchView(
                onOpenEvent: { event in
                    // Navigate the calendar to the event's day, in whatever
                    // month/week/day mode is already showing. `show` drives the
                    // same state every other navigation (Today button, grid
                    // taps, swipes) drives.
                    if let d = DateFormatter.isoDay.date(from: event.date) {
                        nav.show(d)
                    }
                },
                // A search result can be a task, and the task list is a
                // different feature — the router is how one hands off to
                // another without either learning the other's internals.
                onOpenTodo: { _ in FeatureRouter.shared.show("tasks") }
            )
        }
    }

    // MARK: - Helpers

    private var monthTitle: String {
        let f = DateFormatter()
        f.dateFormat = "MMMM yyyy"
        return f.string(from: nav.viewedDate)
    }

    private var weekTitle: String {
        let cal = Calendar(identifier: .gregorian)
        let sunday = CalendarPrefs.weekStart(of: nav.selectedDate, mondayFirst: settings.weekStartsMonday)
        guard let saturday = cal.date(byAdding: .day, value: 6, to: sunday) else { return "" }
        let f = DateFormatter()
        f.dateFormat = "MMM d"
        let year = Calendar.current.component(.year, from: saturday)
        return "\(f.string(from: sunday)) – \(f.string(from: saturday)), \(year)"
    }

    private var dayTitle: String {
        let f = DateFormatter()
        f.dateFormat = "EEEE, MMM d, yyyy"
        return f.string(from: nav.selectedDate)
    }

    private func shiftMonth(_ delta: Int) {
        guard let d = Calendar.current.date(byAdding: .month, value: delta, to: nav.viewedDate) else { return }
        nav.viewedDate = d
    }

    private func shiftWeek(_ delta: Int) {
        guard let d = Calendar.current.date(byAdding: .day, value: delta * 7, to: nav.selectedDate) else { return }
        nav.selectedDate = d
        nav.viewedDate = d
        Task { await loadMonth() }
    }

    private func shiftDay(_ delta: Int) {
        guard let d = Calendar.current.date(byAdding: .day, value: delta, to: nav.selectedDate) else { return }
        nav.selectedDate = d
        nav.viewedDate = d
        Task { await loadMonth() }
    }

    /// Bumped by every loadMonth(); only the newest one's answers are drawn.
    @State private var monthLoadGeneration = 0

    /// THE RULE for `monthEvents` (TASKS 65): it must hold every day that ANY
    /// view of this tab can draw — the month grid's edge days and a week that
    /// straddles a month edge included — so it is always the viewed month AND
    /// the month either side (a week or a grid edge can never reach further).
    /// `tests/unit/test_ios_week_month_edge.py` holds this; loading only the
    /// viewed month is the bug that left a week's December days blank.
    ///
    /// Several months' events as one list: each row once (by id), in date
    /// and time order.
    static func merged(_ batches: [[CalendarEvent]]) -> [CalendarEvent] {
        var seen = Set<Int>()
        return batches.joined().filter { seen.insert($0.id).inserted }
            .sorted { ($0.date, $0.startTime) < ($1.date, $1.startTime) }
    }

    private func newEventStart(on day: Date) -> String {
        Calendar.current.isDateInToday(day) ? EventClock.nextHour() : "10:00"
    }

    private func loadMonth() async {
        // One navigation starts several overlapping loads (an explicit Task
        // plus onChange of the viewed date); only the newest may draw, or an
        // older month's answer landing last overwrote the month on screen.
        monthLoadGeneration += 1
        let mine = monthLoadGeneration
        func current() -> Bool { mine == monthLoadGeneration }
        let year  = Calendar.current.component(.year,  from: nav.viewedDate)
        let month = Calendar.current.component(.month, from: nav.viewedDate)

        let cal = Calendar.current
        let start = cal.date(from: DateComponents(year: year, month: month, day: 1)) ?? nav.viewedDate
        let end = cal.date(byAdding: DateComponents(month: 1, day: -1), to: start) ?? start
        let showHolidays = settings.showHolidays
        let israel = settings.israelHolidays

        // Draw the cache first, then let the network correct it.
        //
        // These two calls fall back to the cache when the Mac is unreachable —
        // but only after awaiting it, so every month navigation showed an empty
        // grid for as long as the request took to give up, and then filled in
        // from a cache that had been on disk the whole time. Painting it up
        // front costs nothing and is what "instant offline" actually means; the
        // await below then either replaces it with the same rows (online) or
        // with itself (offline, and now immediately, thanks to the client's
        // offline circuit breaker).
        let startStr = ISO8601DateFormatter.yyyyMMdd.string(from: start)
        let endStr = ISO8601DateFormatter.yyyyMMdd.string(from: end)
        // The months either side come too (TASKS 65, Gil 2026-11-29: "this
        // week just Sunday showing, not Tuesday, Thursday"). The week view is
        // handed these events, and a week can straddle a month edge (Sun 29
        // Nov to Sat 5 Dec): only the viewed month was loaded, so the
        // December days of that week were blank on the phone while the PC,
        // which reads the week itself, showed them. The Shabbat lines and the
        // occasions below already loaded a week either side for this reason.
        let neighbours = [-1, 1].compactMap { cal.date(byAdding: .month, value: $0, to: start) }
            .map { (cal.component(.year, from: $0), cal.component(.month, from: $0)) }
        let cachedEvents = Self.merged([LocalStore.shared.eventsForMonth(year, month)]
            + neighbours.map { LocalStore.shared.eventsForMonth($0.0, $0.1) })
        if !cachedEvents.isEmpty { monthEvents = cachedEvents }
        if showHolidays {
            let cachedHolidays = LocalStore.shared.holidaysBetween(startStr, endStr)
            if !cachedHolidays.isEmpty { monthHolidays = cachedHolidays }
        } else {
            monthHolidays = []
        }
        // Shabbat lines: a week either side, because the week view shows the
        // week around the selected day, which can straddle a month edge.
        let showHoly = settings.showShabbatTimes
        let holyFrom = cal.date(byAdding: .day, value: -7, to: start) ?? start
        let holyTo = cal.date(byAdding: .day, value: 7, to: end) ?? end
        if showHoly {
            let cached = LocalStore.shared.holyWindowsBetween(
                ISO8601DateFormatter.yyyyMMdd.string(from: holyFrom),
                ISO8601DateFormatter.yyyyMMdd.string(from: holyTo))
            if !cached.isEmpty { monthHolyWindows = cached }
        } else {
            monthHolyWindows = []
        }

        loadingMonth = true
        let wait = EggWaits.shared.begin()          // a long one shows the loading screen
        defer { EggWaits.shared.end(wait) }
        // Independent requests — run concurrently instead of paying the sum
        // of both latencies on every month navigation.
        // A failed refresh (a 5xx, a decode error) keeps what the phone has
        // rather than blanking the month on screen.
        async let eventsResult: [CalendarEvent] = (try? await api.eventsForMonth(year: year, month: month))
            ?? LocalStore.shared.eventsForMonth(year, month)
        async let beforeResult: [CalendarEvent] = (try? await api.eventsForMonth(
            year: neighbours[0].0, month: neighbours[0].1))
            ?? LocalStore.shared.eventsForMonth(neighbours[0].0, neighbours[0].1)
        async let afterResult: [CalendarEvent] = (try? await api.eventsForMonth(
            year: neighbours[1].0, month: neighbours[1].1))
            ?? LocalStore.shared.eventsForMonth(neighbours[1].0, neighbours[1].1)
        async let holidaysResult: [Holiday] = fetchHolidays(showHolidays: showHolidays, start: start, end: end, israel: israel)
        async let holyResult: [HolyWindow] = showHoly
            ? api.holyWindows(start: holyFrom, end: holyTo, israel: israel) : []

        let events = Self.merged([await eventsResult, await beforeResult, await afterResult])
        guard current() else { return }
        monthEvents = events
        loadingMonth = false
        // Occasions: the cache at once, then the Mac's answer (Q73). A week
        // either side, for the week view at a month's edge.
        monthOccasions = OccasionCache.shared.between(
            ISO8601DateFormatter.yyyyMMdd.string(from: holyFrom),
            ISO8601DateFormatter.yyyyMMdd.string(from: holyTo))
        let banners = await api.occasionBanners(start: holyFrom, end: holyTo)
        guard current() else { return }
        monthOccasions = banners
        if let p = await api.occasions(), current() { countdowns = p.countdowns }
        let fresh = await holidaysResult
        guard current() else { return }
        // An empty answer from an unreachable Mac must not wipe the cached
        // list off the screen; showHolidays == false already cleared it above.
        if showHolidays == false || !fresh.isEmpty || monthHolidays.isEmpty {
            monthHolidays = fresh
        }
        // `holyWindows` already falls back to the cache itself, so its answer
        // is always the best there is — including [] when nothing is known,
        // which draws no line rather than a guessed one.
        let holy = showHoly ? await holyResult : []
        guard current() else { return }
        monthHolyWindows = holy
            // Each day's kind colour (TASKS 78): the month and a week either side,
        // which covers the week view's edges too. Last, after the cache is drawn,
        // and in its own task, so it never holds the month up.
        if settings.showHolidays,
           let first = Calendar.current.date(from: DateComponents(year: year, month: month, day: 1)),
           let from = Calendar.current.date(byAdding: .day, value: -7, to: first),
           let to = Calendar.current.date(byAdding: .day, value: 38, to: first) {
            Task { await DayTints.shared.ensure(api: api, from: from, to: to) }
        }
    }

    private func fetchHolidays(showHolidays: Bool, start: Date, end: Date, israel: Bool) async -> [Holiday] {
        guard showHolidays else { return [] }
        return (try? await api.holidays(start: start, end: end, israel: israel)) ?? []
    }
}
