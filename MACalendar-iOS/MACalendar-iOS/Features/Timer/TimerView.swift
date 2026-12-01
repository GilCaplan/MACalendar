import SwiftUI

// MARK: - Models (same tables as the Mac Timer tab, served by /timers and /counters)

struct WorkTimer: Codable, Identifiable, Equatable {
    var id: Int
    var title: String
    var hourlyRate: Double
    var color: String
    var currency: String
    var timerType: String
    var maxSessionMinutes: Int
    var archived: Int
    var running: TimerSession?
    var totalSeconds: Double
    var todaySeconds: Double
    var sessionCount: Int
    var earnings: Double
    /// "owed_to_me" or "i_owe". Optional so a Mac that predates it still
    /// decodes; nil reads as owed to me, which is what every row meant before.
    var direction: String? = nil

    enum CodingKeys: String, CodingKey {
        case id, title, color, currency, archived, running, earnings, direction
        case hourlyRate = "hourly_rate", timerType = "timer_type", maxSessionMinutes = "max_session_minutes"
        case totalSeconds = "total_seconds", todaySeconds = "today_seconds", sessionCount = "session_count"
    }
}

struct TimerSession: Codable, Identifiable, Equatable {
    var id: Int
    var title: String
    var startTime: String
    var endTime: String?
    var notes: String
    var seconds: Double
    var running: Bool
    /// The same instants as seconds since 1970, served beside the strings.
    /// A clock is the wrong place to depend on a text format — see
    /// `TimerFormat.isoDate` for what depending on one cost. Optional so a Mac
    /// that has not been updated yet still works through the string.
    var startEpoch: Double? = nil
    var endEpoch: Double? = nil

    enum CodingKeys: String, CodingKey {
        case id, title, notes, seconds, running
        case startTime = "start_time", endTime = "end_time"
        case startEpoch = "start_epoch", endEpoch = "end_epoch"
    }

    /// When this session started, however the Mac chose to say it.
    var startedAt: Date? {
        startEpoch.map { Date(timeIntervalSince1970: $0) } ?? TimerFormat.isoDate(startTime)
    }

    var endedAt: Date? {
        if let e = endEpoch { return Date(timeIntervalSince1970: e) }
        return endTime.flatMap(TimerFormat.isoDate)
    }
}

struct TallyCounter: Codable, Identifiable, Equatable {
    var id: Int
    var title: String
    var pricePerUnit: Double
    var currency: String
    var color: String
    var archived: Int
    var count: Int
    var totalCount: Int
    var todayCount: Int
    var payout: Double
    /// See `WorkTimer.direction`.
    var direction: String? = nil

    enum CodingKeys: String, CodingKey {
        case id, title, currency, color, archived, count, payout, direction
        case pricePerUnit = "price_per_unit", totalCount = "total_count", todayCount = "today_count"
    }
}

/// One tap on a counter. The Mac has shown these since counters existed; the
/// phone could add to the history but never read it back.
struct CounterPress: Codable, Identifiable, Equatable {
    var id: Int
    var delta: Int
    var label: String
    var pressedAt: String
    /// Its own price, when it was not the counter's usual one; nil = usual.
    var amount: Double?

    enum CodingKeys: String, CodingKey {
        case id, delta, label, amount
        case pressedAt = "pressed_at"
    }
}

/// A cash-out: the count and amount at the moment the cycle was closed.
struct CounterPayout: Codable, Identifiable, Equatable {
    var id: Int
    var amount: Double
    var count: Int
    var currency: String
    var note: String
    var payoutAt: String

    enum CodingKeys: String, CodingKey {
        case id, amount, count, currency, note
        case payoutAt = "payout_at"
    }
}

struct CounterPressesResponse: Codable { let presses: [CounterPress] }

/// One day / week / month of a counter's presses (`?group=`), from the Mac.
struct CounterPressGroup: Codable, Identifiable {
    let start: String
    let end: String
    let presses: Int
    let total: Int
    let amount: Double
    var id: String { start }
}
struct CounterPressGroupsResponse: Codable { let groups: [CounterPressGroup] }
struct CounterPayoutsResponse: Codable { let payouts: [CounterPayout] }

struct TimersResponse: Codable { let timers: [WorkTimer] }
struct TimerSessionsResponse: Codable { let sessions: [TimerSession] }
struct CountersResponse: Codable { let counters: [TallyCounter] }

enum TimerFormat {
    static func duration(_ s: Double) -> String {
        let t = Int(s.rounded())
        return t >= 3600 ? String(format: "%d:%02d:%02d", t / 3600, (t / 60) % 60, t % 60)
                         : String(format: "%02d:%02d", t / 60, t % 60)
    }
    static func symbol(_ cur: String) -> String {
        ["ILS": "₪", "USD": "$", "EUR": "€", "GBP": "£"][cur] ?? cur + " "
    }
    static func money(_ v: Double, _ cur: String) -> String {
        symbol(cur) + String(format: v == v.rounded() ? "%.0f" : "%.2f", v)
    }
    /// The two ways money runs, as the new/edit sheet offers them. The Mac's
    /// dialogs use the same values and words.
    static let directions: [(value: String, label: String)] = [("owed_to_me", "They owe me"), ("i_owe", "I owe them")]
    static func iOwe(_ direction: String?) -> Bool { direction == "i_owe" }
    /// "owed to you ₪87.50" or "you owe ₪87.50", the same words as the Mac card.
    static func owed(_ v: Double, _ cur: String, _ direction: String?) -> String {
        (iOwe(direction) ? "you owe " : "owed to you ") + money(v, cur)
    }
    /// Parse a timestamp the Mac wrote. Harder than it looks, and getting it
    /// wrong is why the phone's timers did not tick.
    ///
    /// `db.py` stores `datetime.now().astimezone().isoformat()`, which is
    /// **six** fractional digits: `2026-09-17T12:08:55.581429+03:00`.
    /// `ISO8601DateFormatter` with `.withFractionalSeconds` parses exactly
    /// three, and the fallback without that option rejects the fraction
    /// outright — so this returned nil for every running session the Mac had
    /// started. `liveSeconds` then read 0 (the row showed 00:00 next to a
    /// timer the Mac was counting up) and `totalNow` subtracted the running
    /// session's length from the total, so the number on the phone ran
    /// *backwards* from the one on the Mac. It only ever worked in the one
    /// case in a million where the microseconds landed on zero and `isoformat`
    /// omitted them.
    ///
    /// So: truncate the fraction to the three digits the parser accepts, and
    /// accept a naive stamp too — the Mac's "Log past time…" dialog writes one
    /// (Qt's ISODate, no offset), and the server reads those as local.
    static func isoDate(_ iso: String) -> Date? {
        let s = iso.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !s.isEmpty else { return nil }
        let trimmed = truncatingFraction(s)

        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        if let d = f.date(from: trimmed) { return d }
        f.formatOptions = [.withInternetDateTime]
        if let d = f.date(from: trimmed) { return d }
        // No zone at all: the Mac and this phone share a wall clock, which is
        // the same assumption `_dt()` makes server-side and `ReminderScheduler`
        // makes for `notify_at`.
        return naiveLocal.date(from: trimmed)
    }

    /// `…55.581429+03:00` → `…55.581+03:00`; a stamp with three or fewer
    /// fractional digits, or none, comes back untouched.
    static func truncatingFraction(_ iso: String) -> String {
        guard let dot = iso.firstIndex(of: ".") else { return iso }
        var digits = iso.index(after: dot)
        while digits < iso.endIndex, iso[digits].isNumber { digits = iso.index(after: digits) }
        let count = iso.distance(from: iso.index(after: dot), to: digits)
        guard count > 3 else { return iso }
        let keep = iso.index(dot, offsetBy: 4)      // "." + 3 digits
        return String(iso[iso.startIndex..<keep]) + String(iso[digits...])
    }

    private static let naiveLocal: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd'T'HH:mm:ss"
        return f
    }()
}

// MARK: - Tab

struct TimerView: View {
    @EnvironmentObject var api: APIClient
    @EnvironmentObject var settings: AppSettings

    @State private var timers: [WorkTimer] = []
    @State private var counters: [TallyCounter] = []
    @State private var showArchived = false
    @State private var showAdd = false
    @State private var editingTimer: WorkTimer?
    @State private var editingCounter: TallyCounter?
    @State private var detailCounter: TallyCounter?
    @State private var error: String?
    /// Archives and deletes made here that the Mac may not have answered yet:
    /// applied over every reload until their write is done, so the 3-second
    /// poll does not bring a row back that was just swiped away.
    @State private var pendingTimers: [Int: Change] = [:]
    @State private var pendingCounters: [Int: Change] = [:]
    @State private var now = Date()

    private enum Change { case archived(Bool), deleted }
    private let tick = Timer.publish(every: 1, on: .main, in: .common).autoconnect()

    var body: some View {
        StackNavigation {
            List {
                if let error { Section { Text(error).font(.footnote).foregroundColor(.red) } }
                Section(timers.isEmpty ? "Timers — none yet" : "Timers") {
                    ForEach(timers) { t in
                        NavigationLink { TimerSessionsView(timer: t, onChange: { await load() }) } label: {
                            TimerRow(timer: t, now: now) { await toggle(t) }
                        }
                        .swipeActions(edge: .trailing) {
                            Button(role: .destructive) { change(timer: t.id, .deleted) } label: { Label("Delete", systemImage: "trash") }
                            Button { change(timer: t.id, .archived(t.archived != 1)) } label: {
                                Label(t.archived == 1 ? "Unarchive" : "Archive", systemImage: "archivebox")
                            }.tint(.orange)
                            Button { editingTimer = t } label: { Label("Edit", systemImage: "pencil") }
                                .tint(.blue)
                        }
                        // Auto-stop was reachable only through the edit sheet, as a
                        // text field called "Max session length". The moment you
                        // want it is when you notice a timer has run all night, so
                        // it is one long-press away now.
                        .contextMenu {
                            Menu {
                                ForEach(AutoStop.presets, id: \.minutes) { preset in
                                    Button {
                                        Task {
                                            await api.updateTimer(t.id, ["max_session_minutes": preset.minutes])
                                            await load()
                                        }
                                    } label: {
                                        if preset.minutes == t.maxSessionMinutes {
                                            Label(preset.label, systemImage: "checkmark")
                                        } else {
                                            Text(preset.label)
                                        }
                                    }
                                }
                            } label: {
                                Label(AutoStop.menuTitle(t.maxSessionMinutes), systemImage: "clock.badge.exclamationmark")
                            }
                            Button { editingTimer = t } label: { Label("Edit timer", systemImage: "pencil") }
                        }
                    }
                }
                Section(counters.isEmpty ? "Counters — none yet" : "Counters") {
                    ForEach(counters) { c in
                        CounterRow(counter: c,
                                   onPress: { d, amount in
                                       Task { await api.pressCounter(c.id, delta: d, amount: amount); await load() } },
                                   onCashOut: { Task { await api.cashOutCounter(c.id); await load() } },
                                   onOpen: { detailCounter = c })
                        .swipeActions(edge: .trailing) {
                            Button(role: .destructive) { change(counter: c.id, .deleted) } label: { Label("Delete", systemImage: "trash") }
                            Button { change(counter: c.id, .archived(c.archived != 1)) } label: {
                                Label(c.archived == 1 ? "Unarchive" : "Archive", systemImage: "archivebox")
                            }.tint(.orange)
                            Button { editingCounter = c } label: { Label("Edit", systemImage: "pencil") }
                                .tint(.blue)
                        }
                    }
                }
                Section {
                    Toggle("Show archived", isOn: $showArchived)
                    Text("Same timers and counters as \(Hub.the)'s Timer tab — start on one device, stop on the other.")
                        .font(.footnote).foregroundColor(.secondary)
                }
            }
            .navigationTitle("Timer")
            .toolbar { ToolbarItem(placement: .navigationBarTrailing) { Button { showAdd = true } label: { Image(systemName: "plus") } } }
            .sheet(isPresented: $showAdd) { NewTimerSheet(onSaved: { await load() }) }
            .sheet(item: $editingTimer) { t in
                NewTimerSheet(onSaved: { await load() }, editingTimer: t)
            }
            .sheet(item: $editingCounter) { c in
                NewTimerSheet(onSaved: { await load() }, editingCounter: c)
            }
            .sheet(item: $detailCounter) { c in
                CounterDetailSheet(counter: c, onChanged: { await load() })
                    .environmentObject(api)
            }
            .task { await load() }
            .refreshable { await load() }
            .onReceive(tick) { d in
                now = d
                // Keep in step with the Mac: every 3 s while any timer is running
                // (start on one device, see it on the other), every 30 s otherwise.
                let every = timers.contains { $0.running != nil } ? 3 : 30
                if Int(d.timeIntervalSince1970) % every == 0 { Task { await load() } }
            }
            .onChange(of: showArchived) { _ in Task { await load() } }
            // Draw from the phone's copy whenever it changes: a start, stop or
            // ＋ updates LocalStore at the tap, but these rows used to wait for
            // the POST and a full GET before they moved.
            .onReceive(LocalStore.shared.$timers) { all in
                timers = applyPending(Self.newestFirst(all), pendingTimers, archived: \.archived)
            }
            .onReceive(LocalStore.shared.$counters) { all in
                counters = applyPending(Self.newestFirst(all), pendingCounters, archived: \.archived)
            }
            .onReceive(api.$refreshTick) { _ in Task { await load() } }
        }
    }

    private func load() async {
        // Cache first, network second. Until the tab had a cache at all this
        // was moot; now that it has one, awaiting before drawing would waste
        // it on exactly the launch where it matters most.
        if timers.isEmpty {
            let cached = LocalStore.shared.allTimers(includeArchived: showArchived)
            if !cached.isEmpty { timers = cached }
        }
        if counters.isEmpty {
            let cached = LocalStore.shared.allCounters(includeArchived: showArchived)
            if !cached.isEmpty { counters = cached }
        }
        do {
            async let t = api.timers(archived: showArchived)
            async let c = api.counters(archived: showArchived)
            let freshTimers = try await t
            let freshCounters = try await c
            timers = applyPending(freshTimers, pendingTimers, archived: \.archived)
            counters = applyPending(freshCounters, pendingCounters, archived: \.archived)
            error = nil
        } catch {
            if error is CancellationError || (error as? URLError)?.code == .cancelled { return }
            self.error = "Couldn't reach \(Hub.the): \(error.localizedDescription)"
        }
    }

    /// Archive, unarchive or delete: on screen and in the cache AT THE TAP,
    /// then the Mac (queued if it is away). Waiting for its answer and a full
    /// reload first is what made Archive look slow, or dead with the Mac away.
    private func change(timer id: Int, _ change: Change) {
        pendingTimers[id] = change
        switch change {
        case .deleted: LocalStore.shared.removeTimer(id)
        case .archived(let on): LocalStore.shared.setTimerArchived(id, on)
        }
        timers = applyPending(timers, pendingTimers, archived: \.archived)
        Task {
            switch change {
            case .deleted: await api.deleteTimer(id)
            case .archived(let on): await api.updateTimer(id, ["archived": on ? 1 : 0])
            }
            pendingTimers[id] = nil
            await load()
        }
    }

    private func change(counter id: Int, _ change: Change) {
        pendingCounters[id] = change
        switch change {
        case .deleted: LocalStore.shared.removeCounter(id)
        case .archived(let on): LocalStore.shared.setCounterArchived(id, on)
        }
        counters = applyPending(counters, pendingCounters, archived: \.archived)
        Task {
            switch change {
            case .deleted: await api.deleteCounter(id)
            case .archived(let on): await api.updateCounter(id, ["archived": on ? 1 : 0])
            }
            pendingCounters[id] = nil
            await load()
        }
    }

    /// The list as it should look with the changes still on their way: deleted
    /// rows gone, archived ones flagged — and hidden unless "Show archived".
    private func applyPending<T: Identifiable>(_ rows: [T], _ pending: [Int: Change],
                                               archived: WritableKeyPath<T, Int>) -> [T] where T.ID == Int {
        rows.compactMap { row in
            var r = row
            switch pending[r.id] {
            case .deleted?: return nil
            case .archived(let on)?: r[keyPath: archived] = on ? 1 : 0
            case nil: break
            }
            return (r[keyPath: archived] == 1 && !showArchived) ? nil : r
        }
    }

    /// The Mac's order (newest first), so a row does not jump when its answer
    /// lands; placeholders made offline are the newest of all.
    static func newestFirst<T: Identifiable>(_ rows: [T]) -> [T] where T.ID == Int {
        rows.sorted { a, b in (a.id < 0) != (b.id < 0) ? a.id < 0 : abs(a.id) > abs(b.id) }
    }

    private func toggle(_ t: WorkTimer) async {
        if t.running != nil { await api.stopTimer(t.id) } else { await api.startTimer(t.id) }
        await load()
    }
}

// MARK: - Auto-stop

/// The "stop a session that has been running too long" presets, shared by the
/// row's long-press menu and the edit sheet so both offer the same choices.
/// Mirrors `_AUTO_STOP_PRESETS` in the Mac's timer_view.py.
enum AutoStop {
    struct Preset { let label: String; let minutes: Int }

    static let customTag = -1

    static let presets: [Preset] = [
        Preset(label: "No limit", minutes: 0),
        Preset(label: "30 minutes", minutes: 30),
        Preset(label: "1 hour", minutes: 60),
        Preset(label: "2 hours", minutes: 120),
        Preset(label: "4 hours", minutes: 240),
        Preset(label: "8 hours", minutes: 480),
    ]

    /// "45 min", "2 h", "2 h 30 min" — matches the Mac's `_fmt_minutes`.
    static func format(_ minutes: Int) -> String {
        if minutes < 60 { return "\(minutes) min" }
        let (h, m) = (minutes / 60, minutes % 60)
        return m == 0 ? "\(h) h" : "\(h) h \(m) min"
    }

    static func menuTitle(_ minutes: Int) -> String {
        minutes == 0 ? "Auto-stop: off" : "Auto-stop: \(format(minutes))"
    }
}

// MARK: - Rows

private struct TimerRow: View {
    let timer: WorkTimer
    let now: Date
    let onToggle: () async -> Void

    private var liveSeconds: Double {
        guard let s = timer.running?.startedAt else { return 0 }
        return max(0, now.timeIntervalSince(s))
    }
    private var totalNow: Double { timer.totalSeconds + (timer.running != nil ? liveSeconds - timer.running!.seconds : 0) }

    var body: some View {
        HStack(spacing: 12) {
            Circle().fill(Color(hex: timer.color) ?? .blue).frame(width: 12, height: 12)
            VStack(alignment: .leading, spacing: 3) {
                Text(timer.title).font(.headline)
                HStack(spacing: 6) {
                    if timer.running != nil {
                        Text(TimerFormat.duration(liveSeconds)).font(.system(.subheadline, design: .monospaced).weight(.semibold)).foregroundColor(.green)
                        Text("·")
                    }
                    Text("total \(TimerFormat.duration(totalNow))").font(.caption).foregroundColor(.secondary)
                    if timer.hourlyRate > 0 {
                        Text("· " + (TimerFormat.iOwe(timer.direction) ? "you owe " : "")
                             + TimerFormat.money(totalNow / 3600 * timer.hourlyRate, timer.currency))
                            .font(.caption).foregroundColor(.secondary)
                    }
                }
                if timer.maxSessionMinutes > 0, timer.running != nil {
                    Text("auto-stops after \(timer.maxSessionMinutes) min").font(.caption2).foregroundColor(.orange)
                }
            }
            Spacer()
            Button { Task { await onToggle() } } label: {
                Image(systemName: timer.running != nil ? "stop.fill" : "play.fill")
                    .font(.title3).frame(width: 44, height: 44)
                    .background((timer.running != nil ? Color.red : Color.green).opacity(0.18))
                    .foregroundColor(timer.running != nil ? .red : .green)
                    .clipShape(Circle())
            }
            .buttonStyle(.plain)
        }
        .padding(.vertical, 4)
    }
}

private struct CounterRow: View {
    let counter: TallyCounter
    /// (delta, amount): amount is nil for a press at the usual price.
    let onPress: (Int, Double?) -> Void
    let onCashOut: () -> Void
    var onOpen: (() -> Void)? = nil
    @State private var confirmCashOut = false
    @State private var askAmount = false
    @State private var amountText = ""

    private var symbol: String { TimerFormat.symbol(counter.currency).trimmingCharacters(in: .whitespaces) }
    /// What the Mac's card shows too: a counter with no rate still owes the
    /// presses made at an amount of their own.
    private var priced: Bool { counter.pricePerUnit > 0 || counter.payout != 0 }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 12) {
                Circle().fill(Color(hex: counter.color) ?? .blue).frame(width: 12, height: 12)
                VStack(alignment: .leading, spacing: 2) {
                    Text(counter.title).font(.headline)
                    Text("today \(counter.todayCount) · all time \(counter.totalCount)" +
                         (priced ? " · " + TimerFormat.owed(counter.payout, counter.currency, counter.direction) : ""))
                        .font(.caption).foregroundColor(.secondary)
                }
                Spacer()
                Text("\(counter.count)").font(.system(size: 28, weight: .bold, design: .rounded)).monospacedDigit()
                // Settings and history lived behind a swipe, which is to say
                // nowhere: you cannot discover a swipe. A visible control.
                if let onOpen {
                    Button(action: onOpen) {
                        Image(systemName: "chevron.right").font(.footnote.weight(.semibold))
                            .foregroundColor(.secondary)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel("Settings and history for \(counter.title)")
                }
            }
            HStack(spacing: 10) {
                Button { onPress(-1, nil) } label: { Image(systemName: "minus").frame(maxWidth: .infinity).frame(height: 36) }
                    .buttonStyle(.bordered).tint(.secondary)
                Button { onPress(1, nil) } label: { Image(systemName: "plus").frame(maxWidth: .infinity).frame(height: 36) }
                    .buttonStyle(.borderedProminent)
                // The Mac card's `+₪`: one press at an amount typed in, pre-filled
                // with the usual price.
                Button {
                    amountText = counter.pricePerUnit > 0 ? String(format: "%g", counter.pricePerUnit) : ""
                    askAmount = true
                } label: { Text("+\(symbol)").frame(height: 36).padding(.horizontal, 4) }
                    .buttonStyle(.bordered)
                    .accessibilityLabel("Add one at a different amount")
                if priced {
                    Button("Cash out") { confirmCashOut = true }.buttonStyle(.bordered).tint(.orange).disabled(counter.count == 0)
                }
            }
        }
        .padding(.vertical, 4)
        .alert("Add at amount", isPresented: $askAmount) {
            TextField("Amount", text: $amountText).keyboardType(.decimalPad)
            Button("Add") {
                if let v = Double(amountText.replacingOccurrences(of: ",", with: ".")), v >= 0 { onPress(1, v) }
            }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("Amount (\(symbol)) for this one")
        }
        .confirmationDialog("Cash out \(counter.count) for \(TimerFormat.money(counter.payout, counter.currency))?",
                            isPresented: $confirmCashOut, titleVisibility: .visible) {
            Button("Cash out and start a new cycle") { onCashOut() }
        }
    }
}

// MARK: - Sessions

struct TimerSessionsView: View {
    @EnvironmentObject var api: APIClient
    let timer: WorkTimer
    var onChange: () async -> Void
    @State private var sessions: [TimerSession] = []
    @State private var showLog = false

    var body: some View {
        List {
            Section {
                LabeledContent("Total", value: TimerFormat.duration(timer.totalSeconds))
                LabeledContent("Today", value: TimerFormat.duration(timer.todaySeconds))
                if timer.hourlyRate > 0 {
                    LabeledContent("Rate", value: TimerFormat.money(timer.hourlyRate, timer.currency) + "/h")
                    LabeledContent(TimerFormat.iOwe(timer.direction) ? "You owe" : "Earned",
                                   value: TimerFormat.money(timer.earnings, timer.currency))
                }
            }
            Section {
                Button { showLog = true } label: {
                    Label("Log past time…", systemImage: "clock.badge.checkmark")
                }
            } footer: {
                Text("For time you worked without starting the timer.")
            }
            Section("Sessions") {
                ForEach(sessions) { s in
                    VStack(alignment: .leading, spacing: 2) {
                        HStack {
                            Text(s.title.isEmpty ? "Session" : s.title).font(.subheadline.weight(.medium))
                            Spacer()
                            Text(s.running ? "running" : TimerFormat.duration(s.seconds))
                                .font(.subheadline.monospacedDigit()).foregroundColor(s.running ? .green : .primary)
                        }
                        Text(when(s)).font(.caption).foregroundColor(.secondary)
                        if !s.notes.isEmpty { Text(s.notes).font(.caption).foregroundColor(.secondary) }
                    }
                }
                .onDelete { idx in
                    let ids = idx.map { sessions[$0].id }
                    Task { for id in ids { await api.deleteTimerSession(id) }; await load(); await onChange() }
                }
            }
        }
        .navigationTitle(timer.title)
        .task { await load() }
        .refreshable { await load() }
        .sheet(isPresented: $showLog) {
            LogPastTimeSheet(timer: timer) { await load(); await onChange() }
        }
    }

    private func when(_ s: TimerSession) -> String {
        let f = DateFormatter(); f.dateFormat = "EEE d MMM, HH:mm"
        let start = s.startedAt.map { f.string(from: $0) } ?? s.startTime
        let t = DateFormatter(); t.dateFormat = "HH:mm"
        let end = s.endedAt.map { t.string(from: $0) }
        return end.map { "\(start) – \($0)" } ?? start
    }

    private func load() async { sessions = (try? await api.timerSessions(timer.id)) ?? [] }
}

// MARK: - New timer / counter

private struct NewTimerSheet: View {
    @EnvironmentObject var api: APIClient
    @EnvironmentObject var settings: AppSettings
    @Environment(\.dismiss) private var dismiss
    var onSaved: () async -> Void
    /// Set to edit an existing row instead of creating one. The Mac's Timer tab
    /// has always had "Edit timer settings"; the phone could only create and
    /// delete, so a wrong hourly rate meant starting over.
    var editingTimer: WorkTimer? = nil
    var editingCounter: TallyCounter? = nil

    @State private var kind = 0
    @State private var title = ""
    @State private var rate = ""
    @State private var currency = "ILS"
    @State private var maxMinutes = ""
    @State private var maxMinutesChoice = 0
    @State private var color: Color = .blue
    @State private var direction = "owed_to_me"
    @State private var saving = false

    private var isEditing: Bool { editingTimer != nil || editingCounter != nil }

    var body: some View {
        StackNavigation {
            Form {
                if !isEditing {
                    Picker("Type", selection: $kind) { Text("Timer").tag(0); Text("Counter").tag(1) }.pickerStyle(.segmented)
                }
                Section {
                    TextField(kind == 0 ? "e.g. Netivim" : "e.g. Pushups", text: $title)
                    HStack {
                        TextField(kind == 0 ? "Hourly rate" : "Price per unit", text: $rate).keyboardType(.decimalPad)
                        Picker("", selection: $currency) { ForEach(["ILS", "USD", "EUR", "GBP"], id: \.self) { Text($0) } }.labelsHidden()
                    }
                    // Which way the money runs: a rider who owes you, or the
                    // driver you owe. Only the words change, never the sums.
                    Picker("Money", selection: $direction) {
                        ForEach(TimerFormat.directions.indices, id: \.self) { i in
                            Text(TimerFormat.directions[i].label).tag(TimerFormat.directions[i].value)
                        }
                    }
                    .pickerStyle(.segmented)
                    if kind == 0 {
                        Picker("Auto-stop after", selection: $maxMinutesChoice) {
                            ForEach(AutoStop.presets, id: \.minutes) { Text($0.label).tag($0.minutes) }
                            Text("Custom…").tag(AutoStop.customTag)
                        }
                        if maxMinutesChoice == AutoStop.customTag {
                            TextField("Minutes", text: $maxMinutes).keyboardType(.numberPad)
                        }
                    }
                    ColorPicker("Colour", selection: $color, supportsOpacity: false)
                }
            }
            .navigationTitle(isEditing ? "Edit \(kind == 0 ? "timer" : "counter")"
                                       : (kind == 0 ? "New timer" : "New counter"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button(saving ? "Saving…" : "Save") { Task { await save() } }
                        .disabled(saving || title.trimmingCharacters(in: .whitespaces).isEmpty)
                }
            }
            .onAppear(perform: prefill)
        }
    }

    /// The picker's value, or the typed one when it says Custom.
    private var resolvedMaxMinutes: Int {
        maxMinutesChoice == AutoStop.customTag ? (Int(maxMinutes) ?? 0) : maxMinutesChoice
    }

    private func prefill() {
        if let t = editingTimer {
            kind = 0
            title = t.title
            rate = t.hourlyRate == 0 ? "" : String(t.hourlyRate)
            currency = t.currency
            direction = t.direction ?? "owed_to_me"
            maxMinutes = t.maxSessionMinutes == 0 ? "" : String(t.maxSessionMinutes)
            // A value that isn't one of the presets still has to survive editing.
            maxMinutesChoice = AutoStop.presets.contains { $0.minutes == t.maxSessionMinutes }
                ? t.maxSessionMinutes : AutoStop.customTag
            color = Color(hex: t.color) ?? settings.accentColor
        } else if let c = editingCounter {
            kind = 1
            title = c.title
            rate = c.pricePerUnit == 0 ? "" : String(c.pricePerUnit)
            currency = c.currency
            direction = c.direction ?? "owed_to_me"
            color = Color(hex: c.color) ?? settings.accentColor
        } else {
            color = settings.accentColor
        }
    }

    private func save() async {
        saving = true; defer { saving = false }
        let hex = color.hexString ?? settings.accentColorHex
        let r = Double(rate.replacingOccurrences(of: ",", with: ".")) ?? 0
        if let t = editingTimer {
            await api.updateTimer(t.id, ["title": title, "hourly_rate": r, "currency": currency,
                                         "color": hex, "max_session_minutes": resolvedMaxMinutes,
                                         "direction": direction])
            await onSaved(); dismiss(); return
        }
        if let c = editingCounter {
            await api.updateCounter(c.id, ["title": title, "price_per_unit": r,
                                           "currency": currency, "color": hex, "direction": direction])
            await onSaved(); dismiss(); return
        }
        let ok: Bool
        if kind == 0 {
            ok = await api.createTimer(["title": title, "hourly_rate": r, "currency": currency, "color": hex,
                                        "max_session_minutes": resolvedMaxMinutes, "direction": direction])
        } else {
            ok = await api.createCounter(["title": title, "price_per_unit": r, "currency": currency, "color": hex,
                                          "direction": direction])
        }
        if ok { await onSaved(); dismiss() }
    }
}

/// "I worked but forgot to start the timer" — the phone's version of the Mac's
/// Log past time…. Pick the day and the two times; the Mac stores it as an
/// ordinary finished session.
private struct LogPastTimeSheet: View {
    @EnvironmentObject var api: APIClient
    @Environment(\.dismiss) private var dismiss
    let timer: WorkTimer
    var onSaved: () async -> Void

    @State private var day = Date()
    @State private var start = Calendar.current.date(bySettingHour: 9, minute: 0, second: 0, of: Date()) ?? Date()
    @State private var end = Calendar.current.date(bySettingHour: 10, minute: 0, second: 0, of: Date()) ?? Date()
    @State private var title = ""
    @State private var saving = false

    /// The two times are read on the chosen day, so a session never lands on
    /// today just because the pickers carry today's date component.
    private func combine(_ time: Date) -> Date {
        let cal = Calendar.current
        let d = cal.dateComponents([.year, .month, .day], from: day)
        let t = cal.dateComponents([.hour, .minute], from: time)
        return cal.date(from: DateComponents(year: d.year, month: d.month, day: d.day,
                                             hour: t.hour, minute: t.minute)) ?? time
    }

    private var seconds: Double { max(0, combine(end).timeIntervalSince(combine(start))) }

    var body: some View {
        StackNavigation {
            Form {
                Section {
                    DatePicker("Day", selection: $day, displayedComponents: .date)
                    DatePicker("From", selection: $start, displayedComponents: .hourAndMinute)
                    DatePicker("To", selection: $end, displayedComponents: .hourAndMinute)
                    TextField("What were you doing? (optional)", text: $title)
                } footer: {
                    if seconds > 0 {
                        Text(TimerFormat.duration(seconds)
                             + (timer.hourlyRate > 0
                                ? " · " + TimerFormat.money(seconds / 3600 * timer.hourlyRate, timer.currency)
                                : ""))
                    } else {
                        Text("The end time has to be after the start time.").foregroundColor(.red)
                    }
                }
            }
            .navigationTitle("Log past time")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button(saving ? "Saving…" : "Save") { Task { await save() } }
                        .disabled(saving || seconds <= 0)
                }
            }
        }
    }

    private func save() async {
        saving = true; defer { saving = false }
        if await api.logTimerSession(timer.id, start: combine(start), end: combine(end), title: title) {
            await onSaved()
            dismiss()
        }
    }
}


// MARK: - Counter detail

/// Settings and history for one counter.
///
/// The server has served `/counters/<id>/presses` and `/counters/<id>/payouts`
/// since counters existed, and nothing on the phone ever asked for them — so
/// the phone could add to a history it could not read. Editing was reachable
/// only by swiping a row, which is a gesture with no affordance.
struct CounterDetailSheet: View {
    let counter: TallyCounter
    var onChanged: () async -> Void

    @EnvironmentObject var api: APIClient
    @Environment(\.dismiss) private var dismiss
    @State private var presses: [CounterPress] = []
    /// "" every press; else day | week | month (Gil, 2026-12-01).
    @State private var group = ""
    @State private var groups: [CounterPressGroup] = []
    @State private var payouts: [CounterPayout] = []
    @State private var loading = true
    @State private var editing = false

    var body: some View {
        NavigationStack {
            List {
                Section("This cycle") {
                    LabeledContent("Count", value: "\(counter.count)")
                    if counter.pricePerUnit > 0 {
                        LabeledContent("Rate", value: TimerFormat.money(counter.pricePerUnit, counter.currency) + " each")
                    }
                    if counter.pricePerUnit > 0 || counter.payout != 0 {
                        LabeledContent(TimerFormat.iOwe(counter.direction) ? "You owe" : "Owed to you",
                                       value: TimerFormat.money(counter.payout, counter.currency))
                    }
                    LabeledContent("Today", value: "\(counter.todayCount)")
                    LabeledContent("All time", value: "\(counter.totalCount)")
                }

                Section {
                    Button { editing = true } label: {
                        Label("Edit counter", systemImage: "slider.horizontal.3")
                    }
                }

                Section(payouts.isEmpty ? "Cash-outs — none yet" : "Cash-outs") {
                    ForEach(payouts) { p in
                        HStack {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(TimerFormat.money(p.amount, p.currency)).font(.body.weight(.medium))
                                Text("\(p.count) press\(p.count == 1 ? "" : "es")")
                                    .font(.caption).foregroundColor(.secondary)
                            }
                            Spacer()
                            Text(Self.day(p.payoutAt)).font(.caption).foregroundColor(.secondary)
                        }
                    }
                }

                Section {
                    Picker("Show", selection: $group) {
                        Text("All").tag("")
                        Text("Daily").tag("day")
                        Text("Weekly").tag("week")
                        Text("Monthly").tag("month")
                    }
                    .pickerStyle(.segmented)
                    .onChange(of: group) { _ in Task { await loadGroups() } }
                }
                if !group.isEmpty {
                    Section(group == "day" ? "By day" : group == "week" ? "By week" : "By month") {
                        ForEach(groups) { g in
                            HStack {
                                Text(Self.groupWhen(g, group)).font(.subheadline)
                                Spacer()
                                Text("\(g.presses) · \(g.total >= 0 ? "+" : "")\(g.total)")
                                    .font(.subheadline.weight(.semibold)).monospacedDigit()
                                if g.amount != 0 {
                                    Text(TimerFormat.money(g.amount, counter.currency))
                                        .font(.caption).foregroundColor(.secondary)
                                }
                            }
                        }
                    }
                } else {
                Section(presses.isEmpty ? (loading ? "Loading…" : "Presses — none yet") : "Presses") {
                    ForEach(presses) { press in
                        HStack {
                            Text(press.delta > 0 ? "+\(press.delta)" : "\(press.delta)")
                                .font(.body.weight(.semibold)).monospacedDigit()
                                .foregroundColor(press.delta > 0 ? .primary : .secondary)
                                .frame(width: 40, alignment: .leading)
                            if let amount = press.amount {
                                Text(TimerFormat.money(amount, counter.currency)).font(.subheadline.weight(.medium))
                            }
                            if !press.label.isEmpty {
                                Text(press.label).font(.subheadline)
                            }
                            Spacer()
                            Text(Self.stamp(press.pressedAt)).font(.caption).foregroundColor(.secondary)
                        }
                        .swipeActions {
                            Button(role: .destructive) {
                                Task {
                                    await api.deleteCounterPress(press.id)
                                    await load()
                                    await onChanged()
                                }
                            } label: { Label("Delete", systemImage: "trash") }
                        }
                    }
                }
                }
            }
            .navigationTitle(counter.title)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } } }
            .sheet(isPresented: $editing) {
                NewTimerSheet(onSaved: { await onChanged() }, editingCounter: counter)
            }
            .task { await load() }
        }
    }

    private func loadGroups() async {
        groups = group.isEmpty ? [] : await api.counterPressGroups(counter.id, by: group)
    }

    /// "Sun 6 Dec – Sat 12 Dec", "Tue 8 Dec", "December 2026".
    static func groupWhen(_ g: CounterPressGroup, _ by: String) -> String {
        let iso = DateFormatter.isoDay
        guard let a = iso.date(from: g.start), let b = iso.date(from: g.end) else { return g.start }
        let f = DateFormatter()
        switch by {
        case "day": f.dateFormat = "EEE d MMM"; return f.string(from: a)
        case "week": f.dateFormat = "EEE d MMM"; return "\(f.string(from: a)) – \(f.string(from: b))"
        default: f.dateFormat = "MMMM yyyy"; return f.string(from: a)
        }
    }

    private func load() async {
        loading = true
        async let p = api.counterPresses(counter.id)
        async let o = api.counterPayouts(counter.id)
        presses = await p
        payouts = await o
        loading = false
    }

    /// The server sends ISO 8601 with an offset; show something a person reads.
    private static func stamp(_ iso: String) -> String {
        guard let d = TimerFormat.isoDate(iso) else { return iso.prefix(16).description }
        let f = DateFormatter(); f.dateFormat = "d MMM, HH:mm"
        return f.string(from: d)
    }

    private static func day(_ iso: String) -> String {
        guard let d = TimerFormat.isoDate(iso) else { return iso.prefix(10).description }
        let f = DateFormatter(); f.dateFormat = "d MMM yyyy"
        return f.string(from: d)
    }
}

// `ISO8601DateFormatter.flexible` used to live here, and was not flexible
// enough: `.withFractionalSeconds` parses three fractional digits and the Mac
// writes six, so every counter press and payout in the history rendered as a
// raw truncated string. Both call sites now use `TimerFormat.isoDate`, which
// is the one parser for everything the Mac stamps.
