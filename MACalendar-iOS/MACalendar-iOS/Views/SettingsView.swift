import SwiftUI
import AVFoundation
import UIKit
import UserNotifications

struct SettingsView: View {
    @EnvironmentObject var settings: AppSettings
    @EnvironmentObject var api: APIClient
    @ObservedObject private var visibility = FeatureVisibility.shared
    @ObservedObject private var fold = SettingsFold.shared
    @ObservedObject private var playground = PlaygroundStore.shared
    @AppStorage("playgroundBuiltins") private var playgroundBuiltins = false
    @State private var healthStatus: String? = nil
    @State private var checking = false
    @State private var assistantNote: String?
    @State private var unreviewed = 0
    // The day panel: the server-side policy (nil until the Mac answers).
    @State private var notifConfig: NotificationsConfig? = nil
    @State private var permStatus: UNAuthorizationStatus? = nil
    @FocusState private var urlFocused: Bool
    @FocusState private var keyFocused: Bool

    private var validLanguages: [String] { voices.map(\.language) }

    private let voices: [(label: String, language: String)] = [
        ("Samantha (US)", "en-US"),
        ("Daniel (UK)",   "en-GB"),
        ("Karen (AU)",    "en-AU"),
    ]

    @ObservedObject private var store = LocalStore.shared
    @State private var showQueue = false
    @State private var query = ""


    var body: some View {
        StackNavigation {
            List {
                if searching { searchResults } else { mainList }
            }
            // Always shown: iOS's default hides it until the list is pulled
            // down, and a search bar nobody sees finds nothing.
            .searchable(text: $query, placement: .navigationBarDrawer(displayMode: .always),
                        prompt: "Search settings")
            .listStyle(.insetGrouped)
            .sheet(isPresented: $showQueue) { PendingQueueView() }
            .navigationTitle("Settings")
            .onAppear {
                if !validLanguages.contains(settings.ttsVoice) {
                    settings.ttsVoice = "en-US"
                }
                Task { unreviewed = await api.unreviewedCount() }
                // The tab switches may have been flipped on the Mac. The
                // toggles render from the local cache first and correct
                // themselves if and when this answers.
                Task { await visibility.refresh(api: api) }
                Task {
                    permStatus = await NotificationPermission.status()
                    notifConfig = try? await api.notificationsConfig()
                    await adoptSharedSettings()
                    // The switch is shared, so the Mac's answer wins — EXCEPT
                    // while this phone is still holding one of its own. A
                    // toggle flipped offline sits in the queue; adopting the
                    // server's value before it replays would flip the switch
                    // back under the user's finger and then un-flip it later.
                    if let cfg = notifConfig,
                       !LocalStore.shared.pending.contains(where: { $0.path == "/config" }) {
                        settings.remindersEnabled = cfg.dailyDigest
                        // The card's switch is shared with the Mac too, so adopt
                        // it the same way and on the same condition. Routed
                        // through `setEnabled` rather than assigned, or the
                        // manager would not act on a change made on the Mac
                        // until something else happened to call `sync()`.
                        if cfg.agendaCard != settings.agendaCardEnabled {
                            settings.agendaCardEnabled = cfg.agendaCard
                            LiveActivityManager.shared.setEnabled(cfg.agendaCard)
                        }
                        // The card reads its shared switch offline, from here.
                        if cfg.sharedLockScreen != LiveActivityManager.sharedOnLockScreen {
                            UserDefaults.standard.set(cfg.sharedLockScreen, forKey: LiveActivityManager.sharedKey)
                            LiveActivityManager.shared.sync()
                        }
                        if cfg.sharedWithMine != LiveActivityManager.sharedWithMine {
                            UserDefaults.standard.set(cfg.sharedWithMine, forKey: LiveActivityManager.withMineKey)
                            LiveActivityManager.shared.sync()
                        }
                    }
                }
            }
        }
    }

    /// Every row and section of the Settings root — shown whenever the search
    /// bar is empty.
    @ViewBuilder private var mainList: some View {
            // Your account first: who this phone is signed in as.
            if let u = UserSession.shared.user {
                Section {
                    NavigationLink { AccountView() } label: {
                        HStack(spacing: 12) {
                            ZStack {
                                Circle().fill(Color(hex: u.color) ?? .gray)
                                Text(String(u.displayName.prefix(1)).uppercased())
                                    .font(.headline).foregroundColor(.white)
                            }
                            .frame(width: 40, height: 40)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(u.displayName).font(.headline)
                                Text("Account, password & sharing\(u.isAdmin ? " · admin" : "")")
                                    .font(.caption).foregroundColor(.secondary)
                            }
                        }
                        .padding(.vertical, 4)
                    }
                }
            }

            Section {
              if fold.isOpen("Calendar") {
                row("Appearance", "paintbrush", .orange, appearanceSummary) { appearancePage }
                row("Events", "clock", .blue, eventsSummary) { eventsPage }
                row("Tasks", "checklist", .blue, tasksSummary) { tasksPage }
                row("Hebrew & Shabbat", "calendar.badge.clock", .indigo, hebrewSummary) { hebrewPage }
                row("Occasions", "gift", .pink, "Birthdays, yahrzeits…") { OccasionsSettingsView() }
                row("Event colours", "paintpalette", .pink, "Categories") { CategoriesView() }
                row("Connected calendars", "calendar.badge.plus", .green, "Google, Outlook") {
                    ConnectedCalendarsView()
                }
              }
            } header: { FoldHeader("Calendar") }

            Section {
              if fold.isOpen("Notifications & tabs") {
                row("Notifications", "bell.badge", .red,
                    settings.remindersEnabled ? "Morning summary on" : "Off") { notificationsPage }
                row("Tabs", "square.grid.2x2", .teal, tabsSummary) { tabsPage }
                row("Books on this phone", "books.vertical", .brown,
                    LibraryStore.shared.kept.isEmpty ? "None" : "\(LibraryStore.shared.kept.count)") { LibraryView() }
                row("Photo Finder", "photo.on.rectangle", .purple,
                    PhonePhotos.shared.autoSend ? "Sends on its own" : "Sends when asked") { PhotoSendSettingsView() }
              }
            } header: { FoldHeader("Notifications & tabs") }

            if fold.isOpen("Assistant") {
            Section {
                // The switch (Gil, 2026-09-29): off, nothing said or typed
                // is acted on — here or on the Mac. The Mac keeps it.
                Toggle(isOn: Binding(
                    get: { api.assistantEnabled },
                    set: { on in
                        Task { assistantNote = await api.setAssistant(on) }
                    })) {
                    HStack {
                        SettingsIcon("sparkles", .purple)
                        Text("Assistant")
                    }
                }
                .onAppear { Task { _ = try? await api.health() } }
                if let assistantNote {
                    Text(assistantNote).font(.caption).foregroundColor(.red)
                }
            } header: {
                FoldHeader("Assistant")
            } footer: {
                Text(api.assistantEnabled
                     ? "On: speak or type commands here and on \(Hub.the)."
                     : "Off: nothing you say or type is acted on, here or on \(Hub.the). "
                       + "Your calendar and to-dos work as usual.")
            }
            Section {
                NavigationLink { AssistantReviewView() } label: {
                    HStack {
                        SettingsIcon("checkmark.bubble", .purple)
                        Text("Review commands")
                        Spacer()
                        if unreviewed > 0 {
                            Text("\(unreviewed)")
                                .font(.caption.weight(.semibold))
                                .padding(.horizontal, 7).padding(.vertical, 2)
                                .background(settings.accentColor.opacity(0.2))
                                .foregroundColor(settings.accentColor)
                                .clipShape(Capsule())
                        }
                    }
                }
                Toggle(isOn: $settings.reviewReminder) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Remind me at the top of the screen")
                        Text("A strip on every tab once 5 commands are waiting for a thumbs up or down")
                            .font(.caption).foregroundColor(.secondary)
                    }
                }
                .accessibilityIdentifier("review-reminder-toggle")
                row("Voice & recording", "waveform", .purple, voiceSummary) { voicePage }
                row("Vocabulary", "character.book.closed", .purple, "Names & words") { VocabularyView() }
                row("How I say things", "text.book.closed", .purple, "Words it acts on") { LexiconView() }
                row("How to talk to me", "lightbulb", .yellow, "Tips") { TipsView() }
                TitleEmojiPicker()
            }
            } else {
                Section {} header: { FoldHeader("Assistant") }
            }

            Section {
              if fold.isOpen("Connection") {
                row("How it runs", "switch.2", .blue, settings.phoneOnly ? "This phone only" : "Computer + phone") {
                    SetupGuideView()
                }
                row("\(Hub.The)", "desktopcomputer", .gray, connectionSummary) { serverPage }
                row("Servers & logs", "server.rack", .gray, "Model helpers") { ServersView() }
                if store.pendingCount > 0 {
                    Button { showQueue = true } label: {
                        HStack {
                            SettingsIcon("tray.full", .orange)
                            Text("\(store.pendingCount) change\(store.pendingCount == 1 ? "" : "s") waiting to sync")
                                .foregroundColor(.primary)
                            Spacer()
                            Image(systemName: "chevron.right").font(.caption).foregroundColor(.secondary)
                        }
                    }
                    .accessibilityIdentifier("pending-queue-link")
                }
              }
            } header: { FoldHeader("Connection") }

            Section {
              if fold.isOpen("Just for fun") {
                row("Easter egg", "wand.and.stars", .pink,
                    EggStore.shared.settings.enabled ? "Magic words on" : "Off") { EggSettingsView() }
              }
            } header: { FoldHeader("Just for fun") }

            Section {
              if fold.isOpen("About") {
                HStack { Text("Version"); Spacer(); Text("1.0").foregroundColor(.secondary) }
                Link("GitHub", destination: URL(string: "https://github.com/GilCaplan/MACalendar")!)
              }
            } header: { FoldHeader("About") }
    }

    // MARK: - Search
    //
    // Gil, 2026-10-29: "in settings add a search bar to find things". The
    // root is a list of pages, so a word like "dark" or "backup" names a
    // control two taps deep. `SettingsSearch.index` lists every control by
    // the words on it, and a hit opens the page that holds it.

    private var searching: Bool { !query.trimmingCharacters(in: .whitespaces).isEmpty }

    @ViewBuilder private var searchResults: some View {
        let hits = SettingsSearch.hits(for: query,
                                       tabs: FeatureRegistry.togglable.map(\.label),
                                       signedIn: UserSession.shared.user != nil)
        if hits.isEmpty {
            Section {
                Text("No settings match “\(query.trimmingCharacters(in: .whitespaces))”")
                    .foregroundColor(.secondary)
            }
        } else {
            Section {
                ForEach(hits) { hit in
                    NavigationLink { destination(hit.page) } label: {
                        HStack {
                            SettingsIcon(hit.page.icon, hit.page.tint)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(hit.title)
                                Text(hit.page.name).font(.caption).foregroundColor(.secondary)
                            }
                        }
                    }
                }
            }
        }
    }

    @ViewBuilder private func destination(_ page: SettingsSearch.Page) -> some View {
        switch page {
        case .appearance:    appearancePage
        case .events:        eventsPage
        case .tasks:         tasksPage
        case .hebrew:        hebrewPage
        case .occasions:     OccasionsSettingsView()
        case .colours:       CategoriesView()
        case .calendars:     ConnectedCalendarsView()
        case .notifications: notificationsPage
        case .tabs:          tabsPage
        case .books:         LibraryView()
        case .photos:        PhotoSendSettingsView()
        case .voice:         voicePage
        case .review:        AssistantReviewView()
        case .vocabulary:    VocabularyView()
        case .lexicon:       LexiconView()
        case .tips:          TipsView()
        case .howItRuns:     SetupGuideView()
        case .yourMac:       serverPage
        case .servers:       ServersView()
        case .egg:           EggSettingsView()
        case .account:       AccountView()
        }
    }

    // MARK: - The pages
    //
    // Reorganised 2026-09-28 (Gil: "settings feel a little messy"). Twelve
    // fold-open sections on one scroll became a short list grouped the way
    // iOS's own Settings is: each row says where things stand and opens a
    // page of its own. The contents of each page are the old sections'
    // controls, unchanged.

    private func row<Dest: View>(_ title: String, _ icon: String, _ tint: Color,
                                 _ detail: String,
                                 @ViewBuilder destination: @escaping () -> Dest) -> some View {
        NavigationLink { destination() } label: {
            HStack {
                SettingsIcon(icon, tint)
                Text(title).lineLimit(1).layoutPriority(1)     // the name never wraps;
                Spacer(minLength: 8)
                Text(detail).font(.callout).foregroundColor(.secondary).lineLimit(1)   // the detail gives way
            }
        }
    }

    private var appearanceSummary: String {
        "\(settings.theme.capitalized) · \(settings.defaultCalendarView.capitalized)"
    }
    private var eventsSummary: String { "\(settings.eventLengthMinutes) min" }
    private var tasksSummary: String { settings.secondTag ? "Second tag on" : "One tag" }
    private var hebrewSummary: String {
        settings.hebrewDisplayMode == "english" ? (settings.showHolidays ? "Holidays" : "Off")
            : settings.hebrewDisplayMode.capitalized
    }
    /// Every tab the Tabs page has a switch for: the app's own and the person's
    /// (Daily reading, Spending ...), counted from what is there, not the app's list alone
    /// (Gil, 2026-12-05: "2 of 8" left out every tab of his own).
    private var tabsSummary: String {
        let builtIn = FeatureRegistry.togglable
        let own = playground.ownTabs
        let shown = builtIn.filter { visibility.isVisible($0) }.count + own.filter(\.visible).count
        return "\(shown) of \(builtIn.count + own.count) shown"
    }
    private var voiceSummary: String { settings.speakReplies ? "Speaks replies" : "Silent" }
    private var connectionSummary: String {
        let state = !settings.serverEnabled ? "Offline" : (api.isOnline ? "Connected" : "Not reachable")
        let waiting = store.pendingCount + store.pendingVoice.filter { $0.status == .queued }.count
        return waiting > 0 ? "\(state) · \(waiting) waiting" : state
    }

    private var serverPage: some View {
        SettingsPage("\(Hub.The)") {
                        // Live: the connection, what is waiting to sync, and
                        // the commands waiting for the Mac — the facts the top
                        // strips used to shout across every screen (2026-10-10).
                        ConnectionStatusCard(showQueue: $showQueue)
                        Divider().padding(.vertical, 4)
                        // Found or scanned — no address to type (DEVQA Q69).
                        NearbyServers()
                        Divider().padding(.vertical, 4)
                        Text("Or type its address").font(.subheadline.weight(.semibold))
                        VStack(spacing: 12) {
                            HStack {
                                TextField("http://100.x.x.x:8080", text: $settings.serverURL)
                                    .keyboardType(.URL)
                                    .autocorrectionDisabled()
                                    .textInputAutocapitalization(.never)
                                    .focused($urlFocused)
                                if !settings.serverURL.isEmpty {
                                    Button { settings.serverURL = "" } label: {
                                        Image(systemName: "xmark.circle.fill")
                                            .foregroundColor(.secondary)
                                    }
                                }
                            }
                            .padding(10)
                            .background(Color(.systemBackground))
                            .cornerRadius(8)
                            .overlay(RoundedRectangle(cornerRadius: 8).stroke(urlFocused ? settings.accentColor : Color(.separator), lineWidth: 1))
                            .onTapGesture { urlFocused = true }

                            HStack {
                                TextField("API Key (optional)", text: $settings.apiKey)
                                    .autocorrectionDisabled()
                                    .textInputAutocapitalization(.never)
                                    .focused($keyFocused)
                                if !settings.apiKey.isEmpty {
                                    Button { settings.apiKey = "" } label: {
                                        Image(systemName: "xmark.circle.fill")
                                            .foregroundColor(.secondary)
                                    }
                                }
                            }
                            .padding(10)
                            .background(Color(.systemBackground))
                            .cornerRadius(8)
                            .overlay(RoundedRectangle(cornerRadius: 8).stroke(keyFocused ? settings.accentColor : Color(.separator), lineWidth: 1))
                            .onTapGesture { keyFocused = true }

                            Button(action: checkHealth) {
                                HStack {
                                    Text("Test Connection")
                                    Spacer()
                                    if checking {
                                        ProgressView()
                                    } else if let s = healthStatus {
                                        Text(s)
                                            .foregroundColor(s.contains("✓") ? .green : .red)
                                            .font(.caption)
                                    }
                                }
                            }

                            // No "Defaults to <address>": that default was the
                            // Mac's, shown under whichever server this is.
                            Text("\(Hub.The)'s Tailscale address — a bare IP, "
                                 + "host:port or MagicDNS name all work.")
                                .font(.caption)
                                .foregroundColor(.secondary)
                        }
                        // Dimmed and inert while the connection is switched
                        // off: the address and the test are about reaching a
                        // Mac we are deliberately not reaching. `.disabled`
                        // alone leaves them looking live, and `.opacity` alone
                        // leaves them tappable — it needs both to read as off.
                        .padding(.top, 4)
                        .disabled(!settings.serverEnabled)
                        .opacity(settings.serverEnabled ? 1 : 0.35)
                        .animation(.easeInOut(duration: 0.2), value: settings.serverEnabled)

                        Divider().padding(.vertical, 4)
                        PhoneNameSection()
                            .disabled(!settings.serverEnabled)
                            .opacity(settings.serverEnabled ? 1 : 0.35)

                        Divider().padding(.vertical, 4)
                        BackupServerSection()
                            .disabled(!settings.serverEnabled)
                            .opacity(settings.serverEnabled ? 1 : 0.35)

                        Divider().padding(.vertical, 4)

                        Toggle(isOn: $settings.serverEnabled) {
                            // Pulled out of the inline `Text(cond ? a : b)`: the
                            // ternary plus string concatenation inside a deeply
                            // nested builder tipped the whole `body` over
                            // SwiftUI's type-checking budget the moment one more
                            // row was added ("unable to type-check this
                            // expression in reasonable time"). A stored String
                            // costs the checker nothing.
                            VStack(alignment: .leading, spacing: 2) {
                                Text("Connect to \(Hub.the)")
                                Text(serverBlurb)
                                    .font(.caption)
                                    .foregroundColor(.secondary)
                            }
                        }
                        .accessibilityIdentifier("server-connect-toggle")

                        // The offline reader (assistant/offline): whether this
                        // device can read a command itself while the Mac is away.
                        Label(offlineReaderNote, systemImage: "iphone.gen3.radiowaves.left.and.right")
                            .font(.caption)
                            .foregroundColor(.secondary)
            }
    }

    private var appearancePage: some View {
        SettingsPage("Appearance") {
                        VStack(alignment: .leading, spacing: 12) {
                            Picker("Theme", selection: $settings.theme) {
                                Text("Light").tag("light")
                                Text("Dark").tag("dark")
                            }
                            .pickerStyle(.segmented)
                            // This phone's own: the Mac keeps its own theme and
                            // accent (Gil, 2026-10-10 — how a screen looks is per
                            // device; what the assistant does stays shared).

                            Divider().padding(.vertical, 4)

                            Label("Accent Color", systemImage: "paintpalette")
                            HStack(spacing: 10) {
                                ForEach(Theme.accentPresets, id: \.hex) { preset in
                                    Circle()
                                        .fill(Color(hex: preset.hex) ?? Theme.defaultAccent)
                                        .frame(width: 28, height: 28)
                                        .overlay(
                                            Circle()
                                                .stroke(Color.primary.opacity(settings.accentColorHex.caseInsensitiveCompare(preset.hex) == .orderedSame ? 1 : 0), lineWidth: 2)
                                                .padding(2)
                                        )
                                        .onTapGesture { settings.accentColorHex = preset.hex }
                                }
                                ColorPicker("", selection: Binding(
                                    get: { settings.accentColor },
                                    set: { newColor in settings.accentColorHex = newColor.hexString ?? settings.accentColorHex }
                                ))
                                .labelsHidden()
                                .frame(width: 28, height: 28)
                            }

                            Divider().padding(.vertical, 4)

                            VStack(alignment: .leading, spacing: 6) {
                                Label("Open calendar on", systemImage: "calendar.badge.clock")
                                Picker("Open calendar on", selection: $settings.defaultCalendarView) {
                                    Text("Month").tag("month")
                                    Text("Week").tag("week")
                                    Text("Day").tag("day")
                                }
                                .pickerStyle(.segmented)
                                Text("The view the calendar shows when the app opens.")
                                    .font(.caption).foregroundColor(.secondary)
                            }

                            // How the calendar is drawn (Gil, 2026-09-29) — per
                            // device, like the Mac's Settings ▸ Appearance.
                            VStack(alignment: .leading, spacing: 6) {
                                Label("Week starts on", systemImage: "calendar.day.timeline.left")
                                Picker("Week starts on", selection: $settings.weekStartsMonday) {
                                    Text("Sunday").tag(false)
                                    Text("Monday").tag(true)
                                }
                                .pickerStyle(.segmented)
                            }
                            VStack(alignment: .leading, spacing: 6) {
                                Label("Week shows", systemImage: "rectangle.split.3x1")
                                Picker("Week shows", selection: $settings.weekFitsAll) {
                                    Text("3 days, swipe for more").tag(false)
                                    Text("All 7 days").tag(true)
                                }
                                .pickerStyle(.segmented)
                                .accessibilityIdentifier("week-shows-picker")
                                Text("With the phone upright. Turned sideways, the week always shows all 7 days, full screen.")
                                    .font(.caption).foregroundColor(.secondary)
                            }
                            VStack(alignment: .leading, spacing: 6) {
                                Label("Week opens on", systemImage: "arrow.left.and.right")
                                Picker("Week opens on", selection: $settings.weekScrollStart) {
                                    Text("Busiest days").tag("busy")
                                    Text("Start of week").tag("start")
                                    Text("End of week").tag("end")
                                }
                                .pickerStyle(.segmented)
                                .accessibilityIdentifier("week-opens-picker")
                                .disabled(settings.weekFitsAll)
                                Text("Where the 3-day week scrolls to when you open it or change week. Busiest days: the days with events, nearest today.")
                                    .font(.caption).foregroundColor(.secondary)
                            }
                            Toggle(isOn: $settings.clock24) {
                                Label("24-hour clock", systemImage: "clock")
                            }
                            VStack(alignment: .leading, spacing: 6) {
                                Label("Settings sections start", systemImage: "rectangle.compress.vertical")
                                Picker("Settings sections start", selection: $fold.start) {
                                    ForEach(SettingsFold.Start.allCases, id: \.self) { Text($0.label).tag($0) }
                                }
                                .pickerStyle(.segmented)
                                Text("Tap a section's title in Settings to fold it.")
                                    .font(.caption).foregroundColor(.secondary)
                            }
                            VStack(alignment: .leading, spacing: 6) {
                                Label("Show hours", systemImage: "clock.arrow.2.circlepath")
                                HStack {
                                    Picker("From", selection: $settings.hoursFrom) {
                                        ForEach(0..<24, id: \.self) { h in
                                            Text(CalendarPrefs.hourLabel(h, clock24: settings.clock24)).tag(h)
                                        }
                                    }
                                    .pickerStyle(.menu)
                                    Text("to")
                                    Picker("To", selection: $settings.hoursTo) {
                                        ForEach(1...24, id: \.self) { h in
                                            Text(h == 24 ? "Midnight"
                                                 : CalendarPrefs.hourLabel(h, clock24: settings.clock24)).tag(h)
                                        }
                                    }
                                    .pickerStyle(.menu)
                                }
                                Text("Day and Week show only these hours, filling the screen. "
                                     + "An event outside them still shows — that week or day grows to include it.")
                                    .font(.caption).foregroundColor(.secondary)
                            }

                            Divider().padding(.vertical, 4)

                            HStack {
                                Label("Month Font", systemImage: "calendar")
                                Spacer()
                                Stepper("\(Int(settings.fontMonth))", value: $settings.fontMonth, in: 8...24)
                            }
                            HStack {
                                Label("Week Font", systemImage: "calendar.day.timeline.left")
                                Spacer()
                                Stepper("\(Int(settings.fontWeek))", value: $settings.fontWeek, in: 8...24)
                            }
                            HStack {
                                Label("Day Font", systemImage: "calendar.day.timeline.leading")
                                Spacer()
                                Stepper("\(Int(settings.fontDay))", value: $settings.fontDay, in: 10...30)
                            }
                            HStack {
                                Label("Tasks Font", systemImage: "checklist")
                                Spacer()
                                Stepper("\(Int(settings.fontTasks))", value: $settings.fontTasks, in: 10...30)
                            }
                        }
                        .padding(.vertical, 4)
            }
    }

    private var hebrewPage: some View {
        SettingsPage("Hebrew calendar & Shabbat") {
                        VStack(alignment: .leading, spacing: 12) {
                            // one switch for all of it; each part stays its own below
                            Toggle(isOn: Binding(get: { settings.jewishCalendarOn }, set: { on in
                                settings.setJewishCalendar(on)
                                // How the calendar is DRAWN stays on this phone
                                // (Gil, 2026-10-10); what the assistant does on
                                // those days, and its title emoji, are shared.
                                Task { await api.patchShared(["observance": ["enabled": on],
                                                              "title_emoji": ["jewish": on]]) }
                            })) {
                                Text("Jewish calendar").font(.headline)
                            }
                            .accessibilityIdentifier("jewish-calendar-toggle")
                            Picker("Show dates as", selection: $settings.hebrewDisplayMode) {
                                Text("English").tag("english")
                                Text("Hebrew").tag("hebrew")
                                Text("Both").tag("both")
                            }
                            .pickerStyle(.segmented)

                            Toggle("Show Jewish / Israeli holidays", isOn: $settings.showHolidays)
                            Toggle(isOn: $settings.israelHolidays) {
                                HStack(spacing: 6) {
                                    Text("Israel holiday schedule")
                                    InfoTip("Israel keeps one day of each yom tov; outside Israel the second day is kept too. This decides which days are marked and kept free.")
                                }
                            }
                                .onChange(of: settings.israelHolidays) { v in
                                    Task { await api.patchShared(
                                        ["hebrew_calendar": ["israel_holidays": v]]) }
                                }
                                .disabled(!settings.showHolidays)

                            Text("Hebrew dates use gematria letters (e.g. כ״ט תשרי). Holidays begin at sundown the evening before their main day.")
                                .font(.caption)
                                .foregroundColor(.secondary)

                            Divider().padding(.vertical, 2)

                            Toggle(isOn: $settings.showShabbatTimes) {
                                HStack(spacing: 6) {
                                    Text("Mark when Shabbat & yom tov begin and end")
                                    InfoTip("Lines on the Day and Week views at the exact minute of candle lighting and of nightfall, worked out for where you are.")
                                }
                            }
                                .onChange(of: settings.showShabbatTimes) { _ in
                                    CalendarNavigator.shared.reload()
                                    api.requestRefresh()
                                }
                            Text(settings.followMyLocation
                                 ? "Yellow lines on Day and Week at the exact minute of candle lighting and of nightfall, for where this phone is."
                                 : "Yellow lines on Day and Week at the exact minute of candle lighting and of nightfall — computed for the place set on your host. Turn on \"Sundown follows this device\" below so the minutes follow you when you travel.")
                                .font(.caption)
                                .foregroundColor(.secondary)

                            Toggle(isOn: $settings.followMyLocation) {
                                HStack(spacing: 6) {
                                    Text("Sundown follows this device")
                                    InfoTip("When you travel, candle lighting and nightfall are worked out for this phone's location, so series skip Shabbat at the right hour. Off: for the place set on \(Hub.the). Your position stays on your own devices.")
                                }
                            }
                                .onChange(of: settings.followMyLocation) { on in
                                    if on {
                                        DeviceLocation.shared.refresh(using: api, force: true)
                                    } else {
                                        Task {
                                            try? await api.clearObservanceLocation()
                                            // The lines were drawn for here;
                                            // redraw them for the host's place.
                                            CalendarNavigator.shared.reload()
                                            api.requestRefresh()
                                        }
                                    }
                                }

                            Text(settings.followMyLocation
                                 ? "Candle lighting and nightfall are computed for wherever you are. Your position is sent to your own host and nowhere else — checked when the app opens or comes back to the front, and sent only when it has moved a few kilometres or changed time zone."
                                 : "Sundown uses the place configured on your host. Turn this on when you travel — the same clock time falls on different sides of Shabbat in different places.")
                                .font(.caption)
                                .foregroundColor(.secondary)

                            if !DeviceLocation.shared.status.isEmpty {
                                Text(DeviceLocation.shared.status)
                                    .font(.caption2)
                                    .foregroundColor(settings.accentColor)
                            }

                            // DEVQA Q59 / Q60 (Gil, 2026-09-26): the rule for
                            // what the ENGINE books is a master switch, shared
                            // with the Mac (`observance.enabled`), over a
                            // per-day "keep engine events off" switch.
                            Divider().padding(.vertical, 2)

                            Toggle(isOn: $settings.observanceEnabled) {
                                HStack(spacing: 6) {
                                    Text("Keep engine-made events off Shabbat & yom tov")
                                    InfoTip("For what the assistant books by voice (never your own edits): on a day kept off, a repeating series skips it and a one-off is still added, with a note. Shabbat and yom tov are kept off by default; chol hamoed and ordinary days are not. Switch off to turn all of it off.")
                                }
                            }
                                .onChange(of: settings.observanceEnabled) { v in
                                    Task { await api.patchShared(
                                        ["observance": ["enabled": v]]) }
                                }
                            Text(settings.observanceEnabled
                                 ? "For what the assistant books by voice: on a day kept off, a repeating series skips it and a one-off is still added, with a note. Shabbat and yom tov are kept off by default, chol hamoed and ordinary days are not — flip any day below."
                                 : "Off — the assistant books on every day as on any other, whatever the days below say.")
                                .font(.caption)
                                .foregroundColor(.secondary)

                            ObservanceDaysEditor()
                        }
                        .padding(.top, 4)
            }
    }

    /// A to-do's second tag (DEVQA Q100, Gil: "make sure intuitive where the
    /// switch is"): the switch, and how sure it must be right beneath it.
    private var tasksPage: some View {
        SettingsPage("Tasks") {
            VStack(alignment: .leading, spacing: 12) {
                Toggle(isOn: $settings.secondTag) {
                    Label("Add a second tag when another one fits on its own", systemImage: "tag")
                }
                .onChange(of: settings.secondTag) { v in
                    Task { await api.patchShared(["todo": ["second_tag": v]]) }
                }
                Stepper(value: $settings.secondTagPercent, in: 30...99, step: 5) {
                    HStack {
                        Text("How sure it must be")
                        Spacer()
                        Text("\(settings.secondTagPercent) %").foregroundColor(.secondary)
                    }
                }
                .disabled(!settings.secondTag)
                .padding(.leading, 28)
                .onChange(of: settings.secondTagPercent) { v in
                    Task { await api.patchShared(["todo": ["second_tag_threshold": Double(v) / 100]]) }
                }
                Text("Every to-do keeps its main tag. A second is added only when that tag alone scores this high, judged without the first. Higher = fewer second tags.")
                    .font(.caption)
                    .foregroundColor(.secondary)
            }
        }
    }

    private var eventsPage: some View {
        SettingsPage("Events") {
                        VStack(alignment: .leading, spacing: 12) {
                            Stepper(value: $settings.eventLengthMinutes,
                                    in: EventDefaults.minLength...EventDefaults.maxMinutes, step: 5) {
                                HStack {
                                    Label("Default length", systemImage: "hourglass")
                                    InfoTip("An event said with no end lasts this long. A category can set its own (Event colours & categories).")
                                    Spacer()
                                    Text("\(settings.eventLengthMinutes) min")
                                        .foregroundColor(.secondary)
                                }
                            }
                            .onChange(of: settings.eventLengthMinutes) { v in
                                Task { await api.patchShared(
                                    ["events": ["event_length_minutes": v]]) }
                            }
                            Stepper(value: $settings.chainGapMinutes,
                                    in: 0...EventDefaults.maxMinutes, step: 5) {
                                HStack {
                                    Label("Gap between chained events", systemImage: "arrow.right.to.line")
                                    InfoTip("In “gym at 9, then lunch”, lunch starts this long after the gym ends.")
                                    Spacer()
                                    Text("\(settings.chainGapMinutes) min")
                                        .foregroundColor(.secondary)
                                }
                            }
                            .onChange(of: settings.chainGapMinutes) { v in
                                Task { await api.patchShared(
                                    ["events": ["chain_gap_minutes": v]]) }
                            }
                            Text("An event with no end said lasts the default length. In “gym at 9, then lunch”, lunch starts this gap after the gym ends. A category can set its own of either in Calendar › Event colours.")
                                .font(.caption)
                                .foregroundColor(.secondary)

                            // DEVQA Q57 (Gil, 2026-09-26): a repeating event
                            // with no end said stops after a default, per
                            // cadence. Shared with the Mac (`events.series_end_*`).
                            Divider()
                            HStack(spacing: 6) {
                                Label("A repeating event with no end stops after",
                                      systemImage: "repeat")
                                InfoTip("A series you say without an end gets one, so it can't run forever. Saying an end (“until June”) always wins, and the reply tells you which end it used.")
                            }
                            ForEach(SeriesEnd.allCases) { cadence in
                                seriesEndStepper(cadence)
                            }
                            Text("Only when the words say no end — “until …” always wins — and the reply names the end it chose.")
                                .font(.caption)
                                .foregroundColor(.secondary)
                        }
                        .padding(.vertical, 4)
            }
    }

    private var notificationsPage: some View {
        SettingsPage("Notifications") {
                        VStack(alignment: .leading, spacing: 12) {
                            Toggle(isOn: $settings.remindersEnabled) {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text("Morning summary")
                                    Text(panelBlurb)
                                        .font(.caption).foregroundColor(.secondary)
                                }
                            }
                            .onChange(of: settings.remindersEnabled) { on in
                                if on { Task { permStatus = await NotificationPermission.request() } }
                                // Shared with the Mac, so its banner agrees
                                // with this phone. Offline this goes to the
                                // queue like any other write and replays.
                                notifConfig?.dailyDigest = on
                                Task {
                                    await api.patchNotifications(["daily_digest": on])
                                    await api.refreshDigests()
                                }
                                ReminderScheduler.shared.reconcile()
                            }

                            permissionRow

                            Button {
                                let summary = LiveActivityManager.todaysAgendaSummary(
                                    now: Date(), events: LocalStore.shared.ownEvents())
                                APIClient.notify(title: "Today's Agenda", body: summary)
                            } label: {
                                Label("Show today's agenda now", systemImage: "list.bullet.rectangle")
                            }
                            // Accuracy matters more than brevity here: this
                            // summary and the morning one are built by
                            // DIFFERENT machines from different data, and the
                            // caption used to point at "the reminders below,
                            // which fire on their own before each event" —
                            // a section that stopped existing when the day
                            // panel replaced per-event banners.
                            Text("Sends today's events to your notifications now. This one is built on your phone, so it works with \(Hub.the) asleep; the morning summary is \(Hub.the)'s, and adds your tasks.")
                                .font(.caption).foregroundColor(.secondary)

                            Divider()

                            Toggle(isOn: $settings.agendaCardEnabled) {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text("Agenda on the lock screen")
                                    Text(agendaCardBlurb)
                                        .font(.caption).foregroundColor(.secondary)
                                }
                            }
                            .onChange(of: settings.agendaCardEnabled) { on in
                                // Switching ON also clears a dismissal, so this
                                // is how you get the card back today instead of
                                // waiting for the morning.
                                LiveActivityManager.shared.setEnabled(on)
                                // Shared with the Mac so the two settings
                                // screens cannot disagree. Offline this joins the
                                // queue like any other write and replays.
                                notifConfig?.agendaCard = on
                                Task { await api.patchNotifications(["agenda_card": on]) }
                            }

                            Divider()

                            sharedSwitches

                            Divider()

                            Toggle(isOn: Binding(
                                get: { notifConfig?.respectObservance ?? true },
                                set: { on in
                                    notifConfig?.respectObservance = on
                                    Task {
                                        await api.patchNotifications(["respect_observance": on])
                                        await api.refreshDigests()
                                    }
                                })) {
                                Text("Quiet on Shabbat & chagim")
                            }
                                .disabled(notifConfig == nil)
                            Text("Holds the panel through Shabbat and yom tov, candle lighting to nightfall — computed on \(Hub.the), never by the clock date alone.")
                                .font(.caption).foregroundColor(.secondary)

                            if notifConfig == nil {
                                Text("The panel's time is set on \(Hub.the) — it isn't reachable right now.")
                                    .font(.caption).foregroundColor(.orange)
                            }
                        }
                        .padding(.top, 4)
            }
    }

    private var tabsPage: some View {
        TabsSettingsList(playgroundBuiltins: $playgroundBuiltins)
    }

    private var voicePage: some View {
        SettingsPage("Voice & recording") {
                        VStack(alignment: .leading, spacing: 12) {
                            Toggle(isOn: $settings.speakReplies) {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text("Speak replies aloud")
                                    Text("Reads the result of each command. Off = silent, the text still shows in the thinking sheet.")
                                        .font(.caption).foregroundColor(.secondary)
                                }
                            }
                            Picker("TTS Voice", selection: $settings.ttsVoice) {
                                ForEach(voices, id: \.language) { v in
                                    Text(v.label).tag(v.language)
                                }
                            }
                            .pickerStyle(.segmented)
                            .disabled(!settings.speakReplies)
                            .onChange(of: settings.speakReplies) { v in
                                // The Mac stores MUTE; the phone asks SPEAK.
                                Task { await api.patchShared(["tts": ["mute": !v]]) }
                            }

                            Divider()

                            VStack(alignment: .leading, spacing: 6) {
                                Text("While recording")
                                // Live demos, not names: you see each style move
                                // before choosing (Gil, 2026-10-10). This phone's
                                // choice only — the Mac keeps its own.
                                MicStylePicker()
                                Text("How the mic shows it is hearing you on this phone — each moves with how loud you are. \(Hub.The) has its own setting.")
                                    .font(.caption).foregroundColor(.secondary)
                            }

                            Toggle(isOn: $settings.transcribeOnPhone) {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text("Transcribe on this phone")
                                    Text("Apple's on-device recogniser writes down what you said and the words go to \(Hub.the) — it doesn't transcribe them again. Off: the recording goes to \(Hub.the) for Whisper.")
                                        .font(.caption).foregroundColor(.secondary)
                                }
                            }
                            .accessibilityIdentifier("transcribe-on-phone-toggle")

                            Toggle(isOn: $settings.stopWordsEnabled) {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text("Stop on “execute”")
                                    Text("Say execute / done / submit / confirm and the recording ends by itself (on-device, like \(Hub.the))")
                                        .font(.caption).foregroundColor(.secondary)
                                }
                            }
                            Toggle("Ask before sending (Redo / Add more)", isOn: $settings.reviewBeforeSend)
                            Text("After the recording stops you get 4 seconds to redo it or keep talking before it is sent.")
                                .font(.caption).foregroundColor(.secondary)
                            Toggle("Stop automatically after silence", isOn: $settings.silenceStopEnabled)
                            HStack {
                                Text("Auto-stop after silence")
                                Spacer()
                                Text("\(Int(settings.silenceStopSeconds)) s").font(.caption.monospacedDigit()).foregroundColor(.secondary)
                            }
                            Slider(value: $settings.silenceStopSeconds, in: 2...12, step: 1).disabled(!settings.silenceStopEnabled)

                            Toggle(isOn: $settings.showThinking) {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text("Show assistant thinking")
                                    Text("Live step-by-step log while a command runs")
                                        .font(.caption).foregroundColor(.secondary)
                                }
                            }
                            Toggle(isOn: $settings.autoOpenThinking) {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text("Open it on every command")
                                    Text("Off: tap “Thinking…” above the mic to see it")
                                        .font(.caption).foregroundColor(.secondary)
                                }
                            }
                            .disabled(!settings.showThinking)
                        }
                        .padding(.vertical, 4)
            }
    }

    // MARK: - Day panel helpers

    /// What the switch promises, in the two situations that differ.
    private var panelBlurb: String {
        let at = notifConfig?.digestTime ?? "07:00"
        return settings.remindersEnabled
            ? "One notification at \(at) with the day's events and tasks. It arrives even with \(Hub.the) asleep — this phone holds the next week's."
            : "Off — no notifications from the calendar, on this phone or \(Hub.the)."
    }

    /// Take the Mac's copy of the settings both screens show.
    ///
    /// Guarded by the same "not while a /config write is pending" condition the
    /// reminders switch uses: a change made on this phone while the Mac was away
    /// is sitting in the queue, and adopting the server's older value before it
    /// replays would flip the control back under the user's finger and then
    /// un-flip it a moment later.
    private func adoptSharedSettings() async {
        guard let shared = try? await api.sharedSettings() else { return }
        guard !LocalStore.shared.pending.contains(where: { $0.path == "/config" })
        else { return }
        // Not adopted, on purpose (Gil, 2026-10-10): the theme, the accent
        // colour and how the Hebrew calendar is drawn are this phone's own.
        if shared.israelHolidays != settings.israelHolidays {
            settings.israelHolidays = shared.israelHolidays
        }
        if let v = shared.observanceEnabled, v != settings.observanceEnabled {
            settings.observanceEnabled = v
        }
        if let v = shared.titleEmojiCount, v != settings.titleEmojiCount {
            settings.titleEmojiCount = v
        }
        if let v = shared.titleEmojiOff, v != settings.titleEmojiOff {
            settings.titleEmojiOff = v
        }
        if shared.hideCompletedTasks != settings.hideCompletedTasks {
            settings.hideCompletedTasks = shared.hideCompletedTasks
        }
        if let v = shared.secondTag, v != settings.secondTag { settings.secondTag = v }
        if let v = shared.secondTagPercent, v != settings.secondTagPercent { settings.secondTagPercent = v }
        if shared.speakReplies != settings.speakReplies {
            settings.speakReplies = shared.speakReplies
        }
        if let v = shared.eventLengthMinutes, v != settings.eventLengthMinutes {
            settings.eventLengthMinutes = v
        }
        if let v = shared.chainGapMinutes, v != settings.chainGapMinutes {
            settings.chainGapMinutes = v
        }
        for cadence in SeriesEnd.allCases {
            if let v = shared.seriesEnd[cadence], v != settings[keyPath: cadence.keyPath] {
                settings[keyPath: cadence.keyPath] = v
            }
        }
    }

    /// One "daily — 14 days" row (DEVQA Q57). Bounded by `SeriesEnd.bounds`,
    /// the phone's copy of SERIES_END_BOUNDS, so every PATCH is one the Mac
    /// accepts.
    private func seriesEndStepper(_ cadence: SeriesEnd) -> some View {
        let n = settings[keyPath: cadence.keyPath]
        return Stepper(value: Binding(get: { settings[keyPath: cadence.keyPath] },
                                      set: { settings[keyPath: cadence.keyPath] = $0 }),
                       in: 1...cadence.bounds.max) {
            HStack {
                Text(cadence.rawValue.capitalized)
                Spacer()
                Text("\(n) \(n == 1 ? cadence.singularUnit : cadence.unit)")
                    .foregroundColor(.secondary)
            }
        }
        .onChange(of: settings[keyPath: cadence.keyPath]) { v in
            Task { await api.patchShared(["events": [cadence.configKey: v]]) }
        }
    }

    /// What the connection switch means, in its two states. A stored property
    /// rather than an inline ternary — see the note at its use site.
    private var offlineReaderNote: String { OfflineReader.availabilityNote }

    private var serverBlurb: String {
        settings.serverEnabled
            ? "Off means the app works entirely from its cache. Nothing is lost "
              + "— changes queue up and sync when you switch it back on."
            : "Working offline. Changes are saved here and will sync when you "
              + "switch this back on."
    }

    /// Says what the switch does AND what happens if you clear the card, since
    /// "it came back straight away" was the complaint that produced both.
    /// What people SHARE with you, kept in its own group, and where it shows
    /// (Gil, 2026-12-20: "configurable in settings, lock screen widget as
    /// default"). Shared with the Mac like the switches above.
    @ViewBuilder private var sharedSwitches: some View {
        Text("Shared calendars").font(.subheadline.weight(.semibold))
        Toggle("On the lock screen and widget", isOn: Binding(
            get: { notifConfig?.sharedLockScreen ?? LiveActivityManager.sharedOnLockScreen },
            set: { on in
                notifConfig?.sharedLockScreen = on
                UserDefaults.standard.set(on, forKey: LiveActivityManager.sharedKey)
                LiveActivityManager.shared.sync()
                LocalStore.shared.refreshWidgetSnapshot()
                Task { await api.patchNotifications(["shared_lock_screen": on]) }
            }))
        Toggle("In the morning panel", isOn: Binding(
            get: { notifConfig?.sharedDayPanel ?? false },
            set: { on in
                notifConfig?.sharedDayPanel = on
                Task {
                    await api.patchNotifications(["shared_day_panel": on])
                    await api.refreshDigests()
                }
            }))
            .disabled(notifConfig == nil)
        Toggle("Reminders before their events", isOn: Binding(
            get: { notifConfig?.sharedReminders ?? false },
            set: { on in
                notifConfig?.sharedReminders = on
                Task { await api.patchNotifications(["shared_reminders": on]) }
            }))
            .disabled(notifConfig == nil)
        // Gil, 2026-12-24: "it shows as a normal event in my calendar, and not only separately"
        Toggle("Show them with mine, as normal events", isOn: Binding(
            get: { notifConfig?.sharedWithMine ?? LiveActivityManager.sharedWithMine },
            set: { on in
                notifConfig?.sharedWithMine = on
                UserDefaults.standard.set(on, forKey: LiveActivityManager.withMineKey)
                LiveActivityManager.shared.sync()
                LocalStore.shared.refreshWidgetSnapshot()
                Task {
                    await api.patchNotifications(["shared_with_mine": on])
                    await api.refreshDigests()
                }
            }))
            .disabled(notifConfig == nil)
        Text("What people share with you and calendars you linked by address, in a group of its own: a Shared page on the lock-screen card, a Shared line on the widget, a Shared section at the end of the morning panel. With the last switch on, they sit among your own events on all of them instead. Reminders ring on \(Hub.the).")
            .font(.caption).foregroundColor(.secondary)
    }

    private var agendaCardBlurb: String {
        guard settings.agendaCardEnabled else {
            return "Off — no card on the lock screen. Switch it on to bring today's back now."
        }
        if let until = LiveActivityManager.suppressedUntil, until > Date() {
            let f = DateFormatter()
            f.dateFormat = "HH:mm"
            return "Cleared for today — back at \(f.string(from: until)). "
                 + "Switch off and on to bring it back now."
        }
        return "Today's remaining events, with the current one lit. Clear it and it stays gone until 6am."
    }

    @ViewBuilder
    private var permissionRow: some View {
        switch permStatus {
        case .some(.notDetermined):
            Button {
                Task { permStatus = await NotificationPermission.request() }
            } label: {
                Label("Allow notifications", systemImage: "bell")
            }
        case .some(.denied):
            // iOS never re-prompts a denied app — the system Settings page
            // is the only way back.
            Button {
                if let url = URL(string: UIApplication.openSettingsURLString) {
                    UIApplication.shared.open(url)
                }
            } label: {
                Label("Notifications are off — open iOS Settings", systemImage: "bell.slash")
                    .foregroundColor(.orange)
            }
        case .some:
            Label("Notifications allowed", systemImage: "checkmark.circle")
                .font(.callout).foregroundColor(.green)
        case .none:
            EmptyView()
        }
    }


    private func checkHealth() {
        urlFocused = false
        keyFocused = false
        checking = true
        healthStatus = nil
        Task {
            do {
                let h = try await api.health()
                healthStatus = "✓ \(h.llm)"
            } catch {
                healthStatus = "✗ \(error.localizedDescription) — \(settings.serverURL.isEmpty ? "no server URL set" : settings.serverURL)"
            }
            checking = false
        }
    }
}

// MARK: - The per-day switch: "keep engine events off this day"

/// Every day has one switch (DEVQA Q60, Gil 2026-09-26): on by default for
/// Shabbat and yom tov, off for chol hamoed and ordinary days, and any date
/// can be flipped either way. ON: an engine-made one-off is still added, with
/// a note, and a series skips the day. OFF: the engine books as on any day.
///
/// Two views of the same store on the Mac: a folded "This week" box (widened
/// to the whole of Sukkot or Pesach, because chol hamoed is long) and the list
/// of days you changed. The Mac names every day — `name` from the server, so
/// yom tov is called here exactly what the Mac calls it. Each flip is a `PUT`
/// of that day's state (`kept_off: null` = back to its default), so a copy
/// queued with the Mac away replays as exactly what was chosen.
///
/// The changed-days list is a small `List` inside the settings `ScrollView` —
/// swipe-to-delete exists only on a List's rows — sized to its rows and not
/// scrolling on its own.
private struct ObservanceDaysEditor: View {
    @EnvironmentObject var api: APIClient
    @State private var week: ObservanceDays?
    @State private var overrides: [ObservanceDay] = []
    @State private var weekOpen = false
    @State private var picked = Calendar.current.startOfDay(for: Date())
    @State private var pickedKeepOff = true
    @State private var note = ""

    private static let rowHeight: CGFloat = 52

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            DisclosureGroup(isExpanded: $weekOpen) {
                VStack(alignment: .leading, spacing: 6) {
                    Text("On: \((week?.label ?? "Keep engine events off this day").lowercased())")
                        .font(.caption)
                        .foregroundColor(.secondary)
                    if let days = week?.days, !days.isEmpty {
                        ForEach(days) { day in
                            Toggle(isOn: Binding(
                                get: { current(day).keptOff },
                                set: { flip(day, to: $0) })) {
                                dayLabel(current(day), withYear: false)
                            }
                            .accessibilityLabel("\(week?.label ?? "Keep engine events off"): \(Self.long(day.date))")
                        }
                    } else {
                        Text("The week appears once \(Hub.the) has answered.")
                            .font(.caption)
                            .foregroundColor(.secondary)
                    }
                }
                .padding(.top, 4)
            } label: {
                Label(week?.festival.map { "This week — all of \($0)" } ?? "This week",
                      systemImage: "calendar")
            }

            Label("Days you changed", systemImage: "calendar.badge.exclamationmark")
                .padding(.top, 4)
            if overrides.isEmpty {
                Text("None — every day follows its default.")
                    .font(.caption)
                    .foregroundColor(.secondary)
            } else {
                List {
                    ForEach(overrides) { day in
                        HStack {
                            dayLabel(day, withYear: true)
                            Spacer()
                            Text(day.keptOff ? "Kept off" : "Engine may book")
                                .font(.caption)
                                .foregroundColor(.secondary)
                        }
                        .accessibilityHint("Swipe left to put it back to its default")
                    }
                    .onDelete { offsets in
                        for i in offsets { set(overrides[i].date, keptOff: nil) }
                    }
                }
                .listStyle(.plain)
                .scrollContentBackground(.hidden)
                .scrollDisabled(true)
                .frame(height: CGFloat(overrides.count) * Self.rowHeight)
            }

            DatePicker("Day", selection: $picked, displayedComponents: .date)
            HStack {
                Picker("Set it to", selection: $pickedKeepOff) {
                    Text("Keep off").tag(true)
                    Text("Allow").tag(false)
                }
                .pickerStyle(.segmented)
                Button("Set") { set(Self.iso(picked), keptOff: pickedKeepOff) }
            }
            if !note.isEmpty {
                Text(note).font(.caption).foregroundColor(.secondary)
            }

            Text("On a day kept off, a series skips it and a one-off is added with a note. Shabbat and yom tov run candle lighting to nightfall (meals, leyning and davening excepted); any other day you keep off is the whole day. Swipe a changed day to put it back.")
                .font(.caption)
                .foregroundColor(.secondary)
        }
        .task { await reload() }
    }

    /// A row's words: "Tue 29 Sep — Chol hamoed Succos", bold with "changed"
    /// when it is not its default.
    @ViewBuilder
    private func dayLabel(_ day: ObservanceDay, withYear: Bool) -> some View {
        VStack(alignment: .leading, spacing: 1) {
            Text(Self.short(day.date, withYear: withYear))
                .fontWeight(day.changed ? .semibold : .regular)
            let sub = [day.name, day.changed ? "changed" : ""].filter { !$0.isEmpty }
            if !sub.isEmpty {
                Text(sub.joined(separator: " · "))
                    .font(.caption)
                    .foregroundColor(.secondary)
            }
        }
    }

    /// The week row as the changed-days list last heard it — one source for
    /// both lists, so flipping a day in either shows in the other at once.
    private func current(_ day: ObservanceDay) -> ObservanceDay {
        overrides.first { $0.date == day.date } ?? day
    }

    private func flip(_ day: ObservanceDay, to keptOff: Bool) {
        set(day.date, keptOff: keptOff == day.defaultKeptOff ? nil : keptOff)
    }

    /// Show the change at once, then take the Mac's row for the day.
    private func set(_ iso: String, keptOff: Bool?) {
        note = ""
        let base = week?.days.first { $0.date == iso } ?? overrides.first { $0.date == iso }
        if var row = base {
            row.keptOff = keptOff ?? row.defaultKeptOff
            row.override = keptOff == nil || keptOff == row.defaultKeptOff ? nil
                : (keptOff! ? "keep_off" : "allow")
            apply(row)
        }
        Task {
            if let saved = await api.setObservanceDay(iso, keptOff: keptOff) {
                apply(saved)
                if keptOff != nil && saved.override == nil {
                    note = "\(Self.short(iso, withYear: false)) is already \(saved.keptOff ? "kept off" : "open to the engine") by default."
                }
            }
        }
    }

    private func apply(_ row: ObservanceDay) {
        if var w = week, let i = w.days.firstIndex(where: { $0.date == row.date }) {
            var days = w.days
            days[i] = row
            w = ObservanceDays(label: w.label, festival: w.festival, days: days)
            week = w
        }
        overrides.removeAll { $0.date == row.date }
        if row.changed {
            overrides.append(row)
            overrides.sort { $0.date < $1.date }
        }
    }

    private func reload() async {
        async let w = api.observanceWeek()
        async let o = api.observanceOverrides()
        week = await w
        overrides = await o?.days ?? []
    }

    private static func iso(_ d: Date) -> String {
        ISO8601DateFormatter.yyyyMMdd.string(from: d)
    }

    private static func short(_ iso: String, withYear: Bool) -> String {
        guard let d = ISO8601DateFormatter.yyyyMMdd.date(from: iso) else { return iso }
        let f = DateFormatter()
        f.dateFormat = withYear ? "EEE d MMM yyyy" : "EEE d MMM"
        return f.string(from: d)
    }

    private static func long(_ iso: String) -> String {
        guard let d = ISO8601DateFormatter.yyyyMMdd.date(from: iso) else { return iso }
        let f = DateFormatter()
        f.dateFormat = "EEEE d MMMM"
        return f.string(from: d)
    }
}

// MARK: - A settings page, and a row's icon

/// One page behind a row of the Settings list (2026-09-28 reorganisation).
/// The card look the fold-open sections had — a GroupBox on the grouped
/// background — so each page's controls look exactly as they did.
private struct SettingsPage<Content: View>: View {
    private let title: String
    private let content: Content

    init(_ title: String, @ViewBuilder content: () -> Content) {
        self.title = title
        self.content = content()
    }

    var body: some View {
        ScrollView {
            GroupBox {
                VStack(alignment: .leading, spacing: 12) { content }
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            .padding()
        }
        .background(Color(.systemGroupedBackground).ignoresSafeArea())
        .navigationTitle(title)
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// The ⓘ beside a setting whose effect is not obvious from its name (Gil,
/// 2026-09-29: "add info tooltip for non trivial features") — a small
/// popover on iOS 16.4+, an alert before. The Mac's calendar_ui/info_tip.py
/// is the same idea, and its texts say the same things.
/// Emoji in titles (TASKS 51) — the same setting under Assistant and under
/// Easter egg (Gil asked for both), shared with the Mac as `title_emoji.count`.
struct TitleEmojiPicker: View {
    @EnvironmentObject var settings: AppSettings
    @EnvironmentObject var api: APIClient

    var body: some View {
        Picker(selection: $settings.titleEmojiCount) {
            Text("None").tag(0)
            Text("One").tag(1)
            Text("Two").tag(2)
        } label: {
            HStack(spacing: 6) {
                SettingsIcon("face.smiling", .pink)
                Text("Icons beside titles")
                InfoTip("An event or to-do whose title clearly names something gets its drawing beside it — a dog for “walk my dog”, a heart for “date with Noa”. A word with two meanings only gets one in the right one: “due date” and “eat a date” stay plain. The title itself stays words.")
            }
        }
        .accessibilityIdentifier("title-emoji-picker")
        .onChange(of: settings.titleEmojiCount) { v in
            Task { await api.patchShared(["title_emoji": ["count": v]]) }
        }
        if settings.titleEmojiCount > 0 {
            NavigationLink {
                TitleEmojiKindsView()
            } label: {
                HStack {
                    Text("Which kinds")
                    Spacer()
                    Text(settings.titleEmojiOff.isEmpty ? "All"
                         : "\(TitleEmojiKind.all.count - settings.titleEmojiOff.count) of \(TitleEmojiKind.all.count)")
                        .foregroundColor(.secondary)
                }
            }
            .accessibilityIdentifier("title-emoji-kinds")
        }
    }
}

/// The kinds of words that get a drawing, as `title_icons.GROUPS` and
/// `GROUP_ICONS` on the Mac (`test_title_icons.py` holds the lists equal).
struct TitleEmojiKind: Identifiable {
    let key: String
    let label: String
    let icon: String
    var id: String { key }
    static let all: [TitleEmojiKind] = [
        .init(key: "animals", label: "Animals", icon: "dog"),
        .init(key: "sport", label: "Sport & fitness", icon: "run"),
        .init(key: "health", label: "Health", icon: "tooth"),
        .init(key: "food", label: "Food & drink", icon: "coffee"),
        .init(key: "occasions", label: "Occasions", icon: "cake"),
        .init(key: "travel", label: "Travel", icon: "plane"),
        .init(key: "home", label: "Home & errands", icon: "broom"),
        .init(key: "work", label: "Work & study", icon: "books"),
        .init(key: "jewish", label: "Jewish life", icon: "candles"),
    ]
}

/// One switch per kind: which kinds of words may get an emoji.
struct TitleEmojiKindsView: View {
    @EnvironmentObject var settings: AppSettings
    @EnvironmentObject var api: APIClient

    var body: some View {
        Form {
            Section {
                ForEach(TitleEmojiKind.all) { kind in
                    Toggle(isOn: Binding(
                        get: { !settings.titleEmojiOff.contains(kind.key) },
                        set: { on in
                            settings.titleEmojiOff.removeAll { $0 == kind.key }
                            if !on { settings.titleEmojiOff.append(kind.key) }
                            Task { await api.patchShared(["title_emoji": [kind.key: on]]) }
                        })) {
                        Label { Text(kind.label) } icon: { Ico(kind.icon, size: 18) }
                    }
                    .accessibilityIdentifier("title-emoji-kind-\(kind.key)")
                }
            } footer: {
                Text("Off, words of that kind get no drawing. Shared with \(Hub.the).")
            }
        }
        .navigationTitle("Icon kinds")
    }
}

struct InfoTip: View {
    let text: String
    @State private var shown = false

    init(_ text: String) { self.text = text }

    var body: some View {
        Button { shown = true } label: {
            Image(systemName: "info.circle").foregroundColor(.secondary)
        }
        .buttonStyle(.borderless)
        .accessibilityLabel("More about this setting")
        .modifier(InfoTipPresenter(text: text, shown: $shown))
    }
}

private struct InfoTipPresenter: ViewModifier {
    let text: String
    @Binding var shown: Bool

    func body(content: Content) -> some View {
        if #available(iOS 16.4, *) {
            content.popover(isPresented: $shown) {
                Text(text)
                    .font(.callout)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding()
                    .frame(maxWidth: 320)
                    .presentationCompactAdaptation(.popover)
            }
        } else {
            content.alert("About this setting", isPresented: $shown) {
                Button("OK", role: .cancel) {}
            } message: { Text(text) }
        }
    }
}

/// The small coloured tile iOS's own Settings puts before each row.
private struct SettingsIcon: View {
    private let name: String
    private let tint: Color
    init(_ name: String, _ tint: Color) { self.name = name; self.tint = tint }

    var body: some View {
        Image(systemName: name)
            .font(.system(size: 14, weight: .semibold))
            .foregroundColor(.white)
            .frame(width: 28, height: 28)
            .background(RoundedRectangle(cornerRadius: 7).fill(tint))
            .padding(.trailing, 4)
    }
}


// MARK: - The backup server (Settings ▸ Your Mac, DEVQA Q96)

/// When the main server (the PC) is away, a machine keeping a synced copy of
/// it (the Mac) stands in. Its own view, not rows in `serverPage`: that body
/// is already at the edge of SwiftUI's type-checking budget.
private struct BackupServerSection: View {
    @EnvironmentObject var settings: AppSettings
    @EnvironmentObject var api: APIClient

    private var learned: String {
        settings.learnedBackupURLs.first.map { "Found from the main server: \($0)" }
            ?? "Leave empty to use the one the main server reports."
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Toggle(isOn: $settings.useBackupServer) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("Use \(Hub.the) when the main server is off").font(.subheadline.weight(.semibold))
                    Text("\(Hub.The) keeps a synced copy. It reads commands and takes the calendar's "
                         + "changes, then hands them on when the main server is back.")
                        .font(.caption).foregroundColor(.secondary)
                }
            }
            if settings.useBackupServer {
                TextField("Backup address (optional)", text: $settings.backupServerURL)
                    .keyboardType(.URL)
                    .autocorrectionDisabled()
                    .textInputAutocapitalization(.never)
                    .padding(10)
                    .background(Color(.systemBackground))
                    .cornerRadius(8)
                    .overlay(RoundedRectangle(cornerRadius: 8).stroke(Color(.separator), lineWidth: 1))
                Text(learned).font(.caption).foregroundColor(.secondary)
            }
        }
    }
}

// MARK: - Live connection status (Settings ▸ Your Mac)

/// The connection, the writes waiting to sync and the voice commands waiting
/// for the Mac, updating as they change. Replaces the strips at the top of
/// every screen as the default place to see them (Gil, 2026-10-10: "those i
/// feel should be shown … in the server part of the settings in a dynamic
/// way"); the strips are a switch here for anyone who wants them back.
private struct ConnectionStatusCard: View {
    @EnvironmentObject var settings: AppSettings
    @EnvironmentObject var api: APIClient
    @ObservedObject private var store = LocalStore.shared
    @Binding var showQueue: Bool
    @State private var showVoiceQueue = false

    private enum Link { case phoneOnly, off, connected, backup, unreachable }

    private var state: Link {
        if settings.phoneOnly { return .phoneOnly }
        if !settings.serverEnabled { return .off }
        if api.onBackup && api.isOnline { return .backup }
        return api.isOnline ? .connected : .unreachable
    }

    private var title: String {
        switch state {
        case .phoneOnly:   return "This phone runs on its own"
        case .off:         return "Connection switched off"
        case .connected:   return "Connected to \(Hub.the)"
        case .backup:      return "Main server away — using \(Hub.the)"
        case .unreachable: return "\(Hub.The) can't be reached"
        }
    }

    private var detail: String {
        switch state {
        case .phoneOnly:   return "No server to sync with."
        case .off:         return "Changes stay on this phone until you switch it back on."
        case .connected:   return "Everything you change goes to \(Hub.the) right away."
        case .backup:      return "The calendar, to-dos, timers and commands go through \(Hub.the), which passes "
                                + "them on. Flashcards, Jude and the rest wait for the main server."
        case .unreachable: return "Working offline — changes are saved here and sync when it's back."
        }
    }

    private var colour: Color {
        switch state {
        case .connected:   return .green
        case .backup:      return .blue
        case .unreachable: return .orange
        case .off, .phoneOnly: return .secondary
        }
    }

    private var waitingVoice: Int { store.pendingVoice.filter { $0.status == .queued }.count }
    private var failedVoice: Int { store.pendingVoice.filter { $0.status == .failed }.count }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .top, spacing: 10) {
                Circle().fill(colour).frame(width: 10, height: 10).padding(.top, 5)
                VStack(alignment: .leading, spacing: 2) {
                    Text(title).font(.subheadline.weight(.semibold))
                    Text(detail).font(.caption).foregroundColor(.secondary)
                }
            }
            .accessibilityElement(children: .combine)
            .accessibilityIdentifier("connection-status")

            if store.pendingCount > 0 {
                statusRow("tray.full", .orange,
                          "\(store.pendingCount) change\(store.pendingCount == 1 ? "" : "s") waiting to sync") {
                    showQueue = true
                }
                .accessibilityIdentifier("pending-queue-link")
            }
            if !store.pendingVoice.isEmpty {
                statusRow("mic.badge.plus", failedVoice > 0 ? .red : .orange, voiceSummary) {
                    showVoiceQueue = true
                }
                .accessibilityIdentifier("voice-queue-link")
            }
            if store.pendingCount == 0 && store.pendingVoice.isEmpty && state != .phoneOnly {
                Label("Nothing waiting", systemImage: "checkmark.circle")
                    .font(.caption).foregroundColor(.secondary)
            }

            if state != .phoneOnly {
                Toggle(isOn: $settings.showConnectionBanner) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Also show it at the top of the screen")
                        Text("A strip when \(Hub.the) can't be reached or commands are waiting.")
                            .font(.caption).foregroundColor(.secondary)
                    }
                }
                .accessibilityIdentifier("connection-banner-toggle")
            }
        }
        .animation(.easeInOut(duration: 0.2), value: store.pendingCount)
        .animation(.easeInOut(duration: 0.2), value: api.isOnline)
        .sheet(isPresented: $showVoiceQueue) {
            VoiceQueueView().environmentObject(api).environmentObject(settings)
        }
    }

    private var voiceSummary: String {
        if store.pendingVoice.contains(where: { $0.status == .running }) {
            return "Running a command you spoke while offline…"
        }
        if waitingVoice > 0 {
            return "\(waitingVoice) voice command\(waitingVoice == 1 ? "" : "s") waiting for \(Hub.the)"
        }
        if failedVoice > 0 { return "\(failedVoice) queued command\(failedVoice == 1 ? "" : "s") didn't run" }
        return "Queued commands ran — see what they did"
    }

    private func statusRow(_ icon: String, _ tint: Color, _ text: String,
                           action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack {
                Label { Text(text).foregroundColor(.primary) } icon: {
                    Image(systemName: icon).foregroundColor(tint)
                }
                Spacer()
                Image(systemName: "chevron.right").font(.caption).foregroundColor(.secondary)
            }
        }
        .buttonStyle(.plain)
    }
}

// MARK: - The settings search index

/// What the search bar in Settings finds: every control, by the words on it
/// and the words a person might use for it, and the page that holds it.
/// `tests/unit/test_ios_settings_search.py` holds it to the Settings root —
/// every page a row opens can be found, and every entry opens a real page.
enum SettingsSearch {
    enum Page: CaseIterable {
        case appearance, events, tasks, hebrew, occasions, colours, calendars, notifications, tabs, books, photos
        case voice, review, vocabulary, lexicon, tips, howItRuns, yourMac, servers, egg, account

        var name: String {
            switch self {
            case .appearance: return "Appearance"
            case .events: return "Events"
            case .tasks: return "Tasks"
            case .hebrew: return "Hebrew & Shabbat"
            case .occasions: return "Occasions"
            case .colours: return "Event colours"
            case .calendars: return "Connected calendars"
            case .notifications: return "Notifications"
            case .tabs: return "Tabs"
            case .books: return "Books on this phone"
            case .photos: return "Photo Finder"
            case .voice: return "Voice & recording"
            case .review: return "Review commands"
            case .vocabulary: return "Vocabulary"
            case .lexicon: return "How I say things"
            case .tips: return "How to talk to me"
            case .howItRuns: return "How it runs"
            case .yourMac: return "\(Hub.The)"
            case .servers: return "Servers & logs"
            case .egg: return "Easter egg"
            case .account: return "Account"
            }
        }

        var icon: String {
            switch self {
            case .appearance: return "paintbrush"
            case .events: return "clock"
            case .tasks: return "checklist"
            case .hebrew: return "calendar.badge.clock"
            case .occasions: return "gift"
            case .colours: return "paintpalette"
            case .calendars: return "calendar.badge.plus"
            case .notifications: return "bell.badge"
            case .tabs: return "square.grid.2x2"
            case .books: return "books.vertical"
            case .photos: return "photo.on.rectangle"
            case .voice: return "waveform"
            case .review: return "checkmark.bubble"
            case .vocabulary: return "character.book.closed"
            case .lexicon: return "text.book.closed"
            case .tips: return "lightbulb"
            case .howItRuns: return "switch.2"
            case .yourMac: return "desktopcomputer"
            case .servers: return "server.rack"
            case .egg: return "wand.and.stars"
            case .account: return "person.crop.circle"
            }
        }

        var tint: Color {
            switch self {
            case .appearance: return .orange
            case .events, .tasks: return .blue
            case .hebrew: return .indigo
            case .occasions, .colours, .egg: return .pink
            case .calendars: return .green
            case .notifications: return .red
            case .tabs: return .teal
            case .books: return .brown
            case .photos: return .purple
            case .voice, .review, .vocabulary, .lexicon: return .purple
            case .tips: return .yellow
            case .howItRuns: return .blue
            case .yourMac, .servers, .account: return .gray
            }
        }
    }

    struct Hit: Identifiable {
        let title: String
        let page: Page
        var id: String { "\(page.name)/\(title)" }
    }

    /// (what the control is called, the page it is on, other words for it).
    static let index: [(String, Page, String)] = [
        ("Appearance", .appearance, "look style display"),
        ("Theme", .appearance, "light dark mode night"),
        ("Accent colour", .appearance, "color tint highlight"),
        ("Open calendar on", .appearance, "default view start month week day"),
        ("Week starts on", .appearance, "sunday monday first day"),
        ("Week shows", .appearance, "3 days 7 days seven three swipe"),
        ("Week opens on", .appearance, "busiest days scroll start end of week"),
        ("24-hour clock", .appearance, "time format am pm military"),
        ("Settings sections start", .appearance, "folded open collapse expand"),
        ("Show hours", .appearance, "visible hours from to day week range"),
        ("Font sizes", .appearance, "text size month week day tasks bigger smaller"),

        ("Events", .events, "event defaults"),
        ("Tasks", .tasks, "to-do tags second tag threshold how sure"),
        ("Second tag", .tasks, "tags label classify two tags secondary"),
        ("Default length", .events, "event duration minutes how long"),
        ("Gap between chained events", .events, "chain break spacing minutes"),
        ("Repeating events stop after", .events, "recurring series end default repeat"),

        ("Hebrew & Shabbat", .hebrew, "jewish calendar"),
        ("Show dates as", .hebrew, "hebrew english both jewish dates"),
        ("Jewish / Israeli holidays", .hebrew, "chagim yom tov holidays chag"),
        ("Israel holiday schedule", .hebrew, "diaspora israel"),
        ("Shabbat & yom tov times", .hebrew, "candle lighting havdalah begin end sundown zmanim"),
        ("Sundown follows this device", .hebrew, "location sunset place"),
        ("Keep assistant events off Shabbat", .hebrew, "observance booking engine yom tov"),

        ("Occasions", .occasions, "birthday birthdays yahrzeit anniversary"),
        ("Event colours", .colours, "categories category colors"),
        ("Connected calendars", .calendars, "google outlook ics import sync accounts"),

        ("Notifications", .notifications, "alerts reminders"),
        ("Morning summary", .notifications, "daily digest reminders morning"),
        ("Show today's agenda", .notifications, "agenda today now"),
        ("Agenda on the lock screen", .notifications, "lock screen live activity card"),
        ("Quiet on Shabbat & chagim", .notifications, "silence mute shabbat chag"),
        ("Allow notifications", .notifications, "permission ios notifications off"),

        ("Tabs", .tabs, "show hide pin more order tab bar sections"),
        ("Books on this phone", .books, "library texts download offline reading sefer"),
        ("Photo Finder", .photos, "photos send sync wifi battery charging batch upload pictures"),

        ("Voice & recording", .voice, "microphone mic voice"),
        ("Speak replies aloud", .voice, "tts talk back read out sound"),
        ("Voice", .voice, "tts samantha daniel karen accent speaker"),
        ("Transcribe on this phone", .voice, "speech to text whisper dictation"),
        ("Stop on “execute”", .voice, "execute keyword end recording"),
        ("Ask before sending", .voice, "redo add more confirm"),
        ("Stop automatically after silence", .voice, "auto-stop silence seconds"),
        ("Show assistant thinking", .voice, "thinking panel log steps"),
        ("Open it on every command", .voice, "thinking panel review panel sheet pops up automatically"),

        ("Review commands", .review, "assistant history feedback approve flag thumbs up down remind reminder strip banner"),
        ("Vocabulary", .vocabulary, "names words corrections spelling"),
        ("How I say things", .lexicon, "phrases lexicon words it acts on magic"),
        ("How to talk to me", .tips, "tips examples help"),

        ("How it runs", .howItRuns, "phone only mac mode setup offline"),
        ("\(Hub.The)", .yourMac, "server address connect pair qr scan tailscale connection"),
        ("API key", .yourMac, "key password server"),
        ("Test connection", .yourMac, "check reachable ping"),
        ("Use \(Hub.the) when the main server is off", .yourMac, "backup server pc fallback"),
        ("Servers & logs", .servers, "model helpers ollama logs"),

        ("Easter egg", .egg, "magic words fun"),
        ("Account", .account, "password sign out log out sharing profile photo user"),
    ]

    /// Every word typed must appear somewhere in an entry; matches on the
    /// control's own name come first.
    static func hits(for query: String, tabs: [String], signedIn: Bool) -> [Hit] {
        let words = query.lowercased().split(whereSeparator: \.isWhitespace).map(String.init)
        guard !words.isEmpty else { return [] }
        // A tab is found by its name: "timer" finds "Timer tab".
        let all = index + tabs.map { ("\($0) tab", Page.tabs, "show hide") }
        var byName: [Hit] = [], byWord: [Hit] = []
        for (title, page, extra) in all where signedIn || page != .account {
            let hay = "\(title) \(page.name) \(extra)".lowercased()
            guard words.allSatisfy({ hay.contains($0) }) else { continue }
            let hit = Hit(title: title, page: page)
            if words.allSatisfy({ title.lowercased().contains($0) }) { byName.append(hit) } else { byWord.append(hit) }
        }
        return byName + byWord
    }
}


/// Settings ▸ Tabs (Gil, 2026-12-08: "Clean up text and align, feels redundant. Also allow edit to put
/// in order that i want here which effects the order in the app itself"). One row per tab: its icon,
/// its name, a note only where it helps, its switch, and a handle to drag it into place. Calendar and
/// Tasks come first, always. Each row used to read "Show <name> Tab".
private struct TabsSettingsList: View {
    @Binding var playgroundBuiltins: Bool
    @EnvironmentObject var api: APIClient
    @ObservedObject private var visibility = FeatureVisibility.shared
    @ObservedObject private var playground = PlaygroundStore.shared
    @AppStorage(TabOrder.key) private var tabOrder = ""
    @AppStorage(FrontTabs.key) private var frontTabs = FrontTabs.standard

    private struct Row: Identifiable {
        let id: String
        let label: String
        let icon: String
        let note: String?
        let on: Bool
        let set: (Bool) -> Void
    }

    private var rows: [Row] {
        _ = tabOrder
        let built = FeatureRegistry.togglable.map { f in
            Row(id: f.name, label: f.label, icon: f.icon, note: f.note, on: visibility.isVisible(f),
                set: { visibility.set(f, visible: $0, api: api) })
        }
        let own = playground.ownTabs.map { t in
            Row(id: t.name, label: t.label, icon: t.icon, note: nil, on: t.visible,
                set: { PlaygroundStore.shared.setVisible(t.name, $0, api: api) })
        }
        return TabOrder.sorted(built + own, name: \.id)
    }

    var body: some View {
        List {
            Section {
                ForEach(FeatureRegistry.all.filter(\.pinned)) { f in
                    HStack(spacing: 12) {
                        Image(systemName: f.icon).foregroundColor(.accentColor).frame(width: 26)
                        Text(f.label)
                        Spacer()
                        Text("Always first").font(.caption).foregroundColor(.secondary)
                    }
                }
            }
            Section {
                // one colour for MAC in every tab's name, the same on the computer (Gil, 2026-12-22)
                ColorPicker(selection: Binding(
                    get: { Color(hex: visibility.macColour) ?? .orange },
                    set: { if let hex = $0.hexString { visibility.setMacColour(hex, api: api) } }),
                            supportsOpacity: false) {
                    MACName(label: "MACTasks", colour: visibility.macColour, size: 16)
                }
                .accessibilityIdentifier("mac-colour")
                Button("Default colour") { visibility.setMacColour("", api: api) }
                    .accessibilityIdentifier("mac-colour-reset")
            } header: {
                Text("Colour of MAC")
            }
            Section {
                ForEach(rows) { r in
                    HStack(spacing: 12) {
                        Image(systemName: r.icon).foregroundColor(.accentColor).frame(width: 26)
                        VStack(alignment: .leading, spacing: 2) {
                            Text(verbatim: r.label)
                            if let note = r.note {
                                Text(verbatim: note).font(.caption).foregroundColor(.secondary)
                            }
                        }
                        Spacer()
                        let pinned = FrontTabs.names(frontTabs).contains(r.id)
                        Button { frontTabs = FrontTabs.toggled(r.id, in: frontTabs) } label: {
                            Image(systemName: pinned ? "pin.fill" : "pin")
                                .foregroundColor(pinned ? .accentColor : .secondary)
                                .frame(width: 32, height: 32)
                        }
                        .buttonStyle(.borderless)
                        .disabled(!r.on)
                        .accessibilityLabel(Text(verbatim: pinned ? "Move \(r.label) under More"
                                                                  : "Keep \(r.label) on the tab bar"))
                        .accessibilityIdentifier("tab-pin-\(r.id)")
                        Toggle("", isOn: Binding(get: { r.on }, set: { r.set($0) }))
                            .labelsHidden()
                            .accessibilityLabel(Text(verbatim: r.label))
                    }
                    .accessibilityIdentifier("tab-row-\(r.id)")
                }
                .onMove { from, to in
                    var names = rows.map(\.id)
                    names.move(fromOffsets: from, toOffset: to)
                    TabOrder.save(names)
                    tabOrder = names.joined(separator: ",")
                }
            } header: {
                Text("Tab bar")
            } footer: {
                // the switches travel; the order and the pins are this phone's
                Text("Pinned tabs are on the bar, the rest under More. Drag to set the order. Switches sync with \(Hub.the).")
            }
            // On "This phone only" the tabs that need the computer are listed, off, with why
            // (Gil, 2026-10-19: "it doesnt even give jude as an option in the first place").
            if FeatureRegistry.phoneOnly {
                Section {
                    ForEach(FeatureRegistry.all.filter { $0.needsMac && !$0.pinned }) { f in
                        HStack(spacing: 12) {
                            Image(systemName: f.icon).foregroundColor(.secondary).frame(width: 26)
                            Text(f.label).foregroundColor(.secondary)
                            Spacer()
                            Text("Needs \(Hub.the)").font(.caption).foregroundColor(.secondary)
                        }
                        .accessibilityIdentifier("feature-needs-mac-\(f.name)")
                    }
                } footer: {
                    Text("Settings ▸ How it runs ▸ Computer + phone.")
                }
            }
            // The hub refusing a change is not the hub being away: a switch that springs back
            // with no reason reads as a bug, so its sentence shows.
            if let refusal = visibility.lastRefusal {
                Section { Text(refusal).font(.caption).foregroundColor(.orange) }
            }
            // T9: the built-in tabs rebuilt as descriptions, each a second tab beside the real one.
            Section {
                Toggle(isOn: $playgroundBuiltins) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Described tabs (preview)")
                        Text("Each built-in tab drawn from its description, beside the real one.")
                            .font(.caption).foregroundColor(.secondary)
                    }
                }
                .onChange(of: playgroundBuiltins) { on in
                    PlaygroundStore.shared.setUseBuiltinDescriptions(on)
                }
                .accessibilityIdentifier("playground-builtins-toggle")
            }
        }
        .environment(\.editMode, .constant(.active))     // the drag handles, always there
        .navigationTitle("Tabs")
        .navigationBarTitleDisplayMode(.inline)
    }
}
