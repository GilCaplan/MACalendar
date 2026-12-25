import SwiftUI
import UIKit

/// The shell the features live in: the offline/queue banners, the tab bar, and
/// the sheets that belong to no single tab.
///
/// It knows THAT there are features and nothing about WHICH ones. The tab bar,
/// the layer stack and the bounce-off are one loop each over
/// `FeatureRegistry.all` — see `Features/FeatureRegistry.swift` for why:
/// those three used to be hand-synced lists, and Timer's missing bounce-off
/// handler left a blank screen with a working tab bar under it.
struct ContentView: View {
    @EnvironmentObject var api: APIClient
    @EnvironmentObject var settings: AppSettings
    @ObservedObject private var store = LocalStore.shared
    @ObservedObject private var visibility = FeatureVisibility.shared
    @ObservedObject private var router = FeatureRouter.shared
    /// Tabs made from a description (T9), drawn after the built-in ones.
    @ObservedObject private var playground = PlaygroundStore.shared
    @Environment(\.scenePhase) private var scenePhase
    /// Been behind another app since it opened: coming back reads again. A cold
    /// start becomes active too, and read everything twice over (2026-12-25).
    @State private var wasAway = false
    /// The server's change token as of the last whole read, and whether one is
    /// under way: `watchForChanges` reads nothing again that this has just read.
    @State private var heard: String?
    @State private var catchingUp = false

    /// A mined new-tag proposal to confirm (server rate-limits to ~one/week).
    @State private var tagSuggestion: TagSuggestion? = nil
    @State private var showTagSuggestion = false
    @State private var showVocabOnboarding = false
    /// First launch with nothing set up: on this iPhone, or with a Mac (DEVQA Q85).
    @State private var showWelcome = ProcessInfo.processInfo.arguments.contains("-uitestFreshStart")
        || !UserDefaults.standard.bool(forKey: "welcomeDone")
        && (UserDefaults.standard.string(forKey: "serverURL") ?? "").isEmpty
        && !UserDefaults.standard.bool(forKey: "phoneOnly")
        && !ProcessInfo.processInfo.arguments.contains("-serverURL")
    @State private var showVoiceQueue = false
    @ObservedObject private var importInbox = ImportInbox.shared
    @ObservedObject private var notifRouter = NotificationRouter.shared
    /// Who is signed in (DEVQA Q65). Sign-in covers the app only when the Mac
    /// can answer it — an offline phone keeps its person's calendar.
    @ObservedObject private var session = UserSession.shared
    #if DEBUG
    @State private var debugUsersScreen: String? = nil
    #endif
    @State private var sharedImportText: String? = nil
    @State private var unreviewed = 0
    @State private var showReview = false
    // Settings moved OUT of the tab set (Gil, 2026-09-17: "I don't want
    // More -> Settings, just Settings"), and it stays out of More now that
    // the bar has one. It is a
    // sheet from a persistent gear button instead, one tap from any tab.
    @State private var showSettings = false
    /// The pending-changes queue, opened from the offline banner or Settings.
    @State private var showQueue = false

    /// The tab on screen, as a feature NAME. It was an `Int` with a hole at
    /// tag 3 where Settings used to be, which encoded nothing and could not be
    /// matched against the Mac, the config or the API.
    private var selectedFeature: String { router.selected }

    /// The content tabs, in display order — everything BUT Settings, which
    /// isn't one of these any more. Visibility comes from the local cache, so
    /// this answers with the Mac asleep; structure comes from the registry.
    /// Calendar and Tasks first (their order), then the order set in
    /// Settings ▸ Tabs (2026-12-08); by default your own tabs after the
    /// built-ins and Account last (Gil, 2026-12-02).
    private var contentTabs: [Feature] {
        _ = tabOrder                                    // redrawn when Settings reorders
        let all = visibility.visible + playground.features
        // Calendar and Tasks first, always; the rest in the order set in Settings ▸ Tabs
        return all.filter(\.pinned) + TabOrder.sorted(all.filter { !$0.pinned }, name: \.name)
    }
    @AppStorage(TabOrder.key) private var tabOrder = ""

    /// The bar: Calendar, Tasks and the tabs pinned in Settings ▸ Tabs, then More with the rest,
    /// then Settings (Gil, 2026-12-21; until then every tab was on the bar and the row scrolled).
    /// Settings stays a direct tap of its own, never inside More. With more pinned than fit, the
    /// pinned part scrolls; More and Settings sit outside it and never do.
    @AppStorage(FrontTabs.key) private var frontTabs = FrontTabs.standard

    private var barTabs: [Feature] {
        let names = FrontTabs.names(frontTabs)
        return contentTabs.filter { $0.pinned || names.contains($0.name) }
    }
    private var moreTabs: [Feature] {
        let onBar = Set(barTabs.map(\.name))
        return contentTabs.filter { !onBar.contains($0.name) }
    }

    /// The narrowest a tab may be before the row has to scroll instead. Four tabs, More and
    /// Settings fit any phone at these (Gil, 2026-12-22: the four main tabs never scroll; More
    /// is for the rest): at 64 each the row was 393 points and scrolled, cutting MAChatbot to MAC.
    private static let minTabWidth: CGFloat = 52
    /// More and Settings: an icon and a short word
    private static let sideWidth: CGFloat = 50

    private var customTabBar: some View {
        let bar = barTabs, more = moreTabs
        return GeometryReader { geo in
            // More and Settings are taken off the top; the pinned tabs share what is left.
            let reserved = Self.sideWidth * (more.isEmpty ? 1 : 2) + 9       // the buttons + the divider
            let available = max(geo.size.width - reserved, 0)
            let fits = CGFloat(bar.count) * Self.minTabWidth <= available

            HStack(spacing: 0) {
                Group {
                    if fits {
                        // They fit, so SPREAD them across the width: a ScrollView here
                        // clumps them at the leading edge and leaves a dead gap.
                        HStack(spacing: 0) {
                            ForEach(bar) { feature in
                                tabBarButton(feature).frame(maxWidth: .infinity)
                            }
                        }
                    } else {
                        ScrollView(.horizontal, showsIndicators: false) {
                            HStack(spacing: 0) {
                                ForEach(bar) { feature in
                                    // room between labels, so "Daily reading" and the next never run together
                                    tabBarButton(feature).padding(.horizontal, 5)
                                }
                            }
                        }
                    }
                }
                .frame(width: available)

                if !more.isEmpty { moreButton(more).frame(width: Self.sideWidth) }

                Divider().frame(height: 30)
                Button { showSettings = true } label: {
                    tabBarLabel(label: "Settings", icon: "gear", selected: false)
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("tab-settings")
                .frame(width: Self.sideWidth)
            }
        }
        .frame(height: 46)
        .padding(.top, 6)
        .padding(.bottom, 2)
        .background(Color(.secondarySystemBackground))
        .overlay(Divider(), alignment: .top)
    }

    /// The tabs that are not on the bar. While one of them is open the button is that tab, lit,
    /// so the bar always says where you are; tapping it still opens the list.
    private func moreButton(_ tabs: [Feature]) -> some View {
        let open = tabs.first { $0.name == selectedFeature }
        return Menu {
            ForEach(tabs) { feature in
                Button { router.show(feature.name) } label: {
                    Label(feature.label, systemImage: feature.icon)
                }
                .accessibilityIdentifier("tab-\(feature.name)")
            }
        } label: {
            tabBarLabel(label: open?.label ?? "More", icon: open?.icon ?? "ellipsis.circle",
                        selected: open != nil, colour: visibility.macColour)
        }
        .accessibilityIdentifier("tab-more")
        .accessibilityLabel(open.map { "More tabs, \($0.label) open" } ?? "More tabs")
    }

    private func tabBarButton(_ feature: Feature) -> some View {
        Button {
            withAnimation(.easeInOut(duration: 0.15)) { router.show(feature.name) }
        } label: {
            tabBarLabel(label: feature.label, icon: feature.icon,
                        selected: selectedFeature == feature.name, colour: visibility.macColour)
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("tab-\(feature.name)")
        .accessibilityAddTraits(selectedFeature == feature.name ? .isSelected : [])
    }

    private func tabBarLabel(label: String, icon: String, selected: Bool, colour: String = "") -> some View {
        VStack(spacing: 3) {
            Image(systemName: icon).font(.system(size: 20))
            // One line, shrinking rather than cut: "MACFlashcards" is the longest label
            MACName(label: label, colour: colour, shrink: 0.65)
        }
        .foregroundColor(selected ? settings.accentColor : .secondary)
        .frame(minWidth: Self.sideWidth)
        .padding(.vertical, 2)
    }

    var body: some View {
        mainBody
            // A wait that runs long shows the user's loading screen (Easter
            // egg) — in a window of its own, so it shows over sheets too.
            .onAppear { EggWaitWindow.shared.install() }
            // Typing for the calendar happens in a sheet over it; making room for
            // the keyboard behind that sheet threw Week back to Sunday.
            .ignoresSafeArea(selectedFeature == "calendar" ? .keyboard : [], edges: .bottom)
    }

    @ObservedObject private var calendarFocus = CalendarFocus.shared
    @Environment(\.verticalSizeClass) private var vSize
    /// The calendar sideways: just the schedule, full screen (CalendarFocus).
    private var calendarFullScreen: Bool {
        vSize == .compact && selectedFeature == "calendar" && !calendarFocus.showControls
    }

    @ViewBuilder private var mainBody: some View {
        VStack(spacing: 0) {

            // Offline banner.
            //
            // Two different states wearing one banner would be a mistake: a Mac
            // that is ASLEEP is something to tell the user about, and a
            // connection they SWITCHED OFF is not a problem at all. Same
            // information — what is queued — in a calmer voice, and grey rather
            // than orange, because nothing is wrong.
            // Never in phone-only mode (there is no Mac to be away), and never
            // when switched off in Settings ▸ How it runs.
            if (!settings.serverEnabled || !api.isOnline) && !settings.phoneOnly && settings.showConnectionBanner
                && !calendarFullScreen {
                let chosen = !settings.serverEnabled
                let pending = store.pendingCount
                HStack(spacing: 6) {
                    Image(systemName: chosen ? "icloud.slash" : "wifi.slash")
                    Text(chosen
                         ? (pending > 0
                            ? "Working offline — \(pending) change\(pending == 1 ? "" : "s") will sync when you reconnect"
                            : "Working offline")
                         : (pending > 0
                            ? "Offline — \(pending) change\(pending == 1 ? "" : "s") pending sync"
                            : "Offline — changes saved locally"))
                        .accessibilityIdentifier("offline-banner")
                    Spacer()
                }
                .font(.caption.weight(.medium))
                .foregroundColor(.white)
                .padding(.horizontal, 14)
                .padding(.vertical, 7)
                .background(chosen ? Color.secondary : Color.orange)
                .contentShape(Rectangle())
                // The banner already says how many are waiting; tapping it to
                // see WHICH is the obvious next question, and the queue is
                // where you answer it.
                .onTapGesture { if pending > 0 { showQueue = true } }
            }

            // A write the Mac ANSWERED and refused. Nothing will replay it — one
            // it never received would have been queued instead — so this is the
            // failure that has to be said out loud rather than absorbed, which
            // is what `try?` used to do with all of them. Tap to dismiss.
            if let refusal = api.lastRefusal {
                Button { api.lastRefusal = nil } label: {
                    HStack(spacing: 6) {
                        Image(systemName: "exclamationmark.triangle.fill")
                        Text(refusal).multilineTextAlignment(.leading)
                        Spacer()
                        Image(systemName: "xmark")
                    }
                    .font(.caption.weight(.medium))
                    .foregroundColor(.white)
                    .padding(.horizontal, 14)
                    .padding(.vertical, 7)
                    .background(Color.red)
                }
                .buttonStyle(.plain)
            }

            if !calendarFullScreen && !settings.phoneOnly { ClashBar() }

            // Voice commands parked because the Mac was away. Shown whether or
            // not we're online: while offline so you know it was kept, and after
            // reconnecting so you can see what it went on to do. Behind the same
            // switch as the offline line, off by default (2026-10-10): Settings
            // ▸ Your Mac shows both, live, without taking over the screen.
            if !store.pendingVoice.isEmpty && settings.showConnectionBanner && !settings.phoneOnly
                && !calendarFullScreen {
                Button { showVoiceQueue = true } label: {
                    HStack(spacing: 8) {
                        Image(systemName: voiceQueueIcon)
                        Text(voiceQueueSummary).font(.footnote.weight(.medium))
                        Spacer()
                        Text("Show").font(.footnote.weight(.semibold))
                    }
                    .padding(.horizontal, 14).padding(.vertical, 8)
                    .background(Color.orange.opacity(0.20))
                    .foregroundColor(.primary)
                }
                .buttonStyle(.plain)
            }

            // Only when asked for (Settings ▸ Review commands): on by default
            // it cluttered every tab with a count that only grew.
            if settings.reviewReminder && unreviewed >= 5 && !calendarFullScreen {
                Button { showReview = true } label: {
                    HStack(spacing: 8) {
                        Image(systemName: "checkmark.bubble")
                        Text("\(unreviewed) voice commands to review — was the assistant right?")
                            .font(.footnote.weight(.medium))
                        Spacer()
                        Text("Review").font(.footnote.weight(.semibold))
                    }
                    .padding(.horizontal, 14).padding(.vertical, 8)
                    .background(settings.accentColor.opacity(0.18))
                    .foregroundColor(.primary)
                }
                .buttonStyle(.plain)
            }

            tabContent
            if !calendarFullScreen { customTabBar }
        }
        // ONE bounce-off for all seven features, instead of the per-tab
        // `onChange` handlers this replaced — Timer never got one, so hiding it
        // while it was on screen left the selection pointing at a layer the
        // stack no longer builds: a blank screen with a working tab bar.
        .onChange(of: visibility.map) { _ in
            withAnimation(.easeInOut(duration: 0.15)) {
                router.bounceOffHidden(visibility)
            }
        }
        // Switching the connection back on is a reconnect: flush what queued
        // up while it was off, rather than waiting for the 30s tick.
        .onChange(of: settings.serverEnabled) { on in
            guard on else { return }
            Task {
                _ = await api.syncPending()
                await api.syncPendingVoice()
                // Today's window: the calendar owns which month is on screen
                // now, and it refreshes itself off `requestRefresh()` below.
                let now = Date()
                await api.bootstrap(
                    year: Calendar.current.component(.year, from: now),
                    month: Calendar.current.component(.month, from: now),
                    israel: settings.israelHolidays)
                api.requestRefresh()
            }
        }
        .onChange(of: scenePhase) { phase in
            // Leaving the app is the deadline for the debounced cache write:
            // "in 150ms" is a promise the system need not keep once we are in
            // the background, and a lost cache means the next launch draws
            // nothing until the Mac answers — the exact lag the debounce was
            // added to remove.
            if phase != .active { LocalStore.shared.flushCachesNow() }
            if phase == .background { wasAway = true }
            if phase == .active {
                // Fire-and-forget presence ping, separate from the sync path
                // so an unreachable Mac can't delay the local refresh below.
                // heartbeat() swallows its own failures — offline is normal.
                Task { await api.heartbeat() }
                // Back in front, perhaps somewhere else: check where we are,
                // so the Shabbat lines follow the phone. Throttled and
                // distance-gated inside; sends nothing if we have not moved.
                if settings.followMyLocation {
                    DeviceLocation.shared.refresh(using: api)
                }
                guard wasAway else { return }          // the start's own reads are in `.task` below
                wasAway = false
                catchingUp = true
                Task {
                    _ = await api.syncPending()
                    await api.syncPendingVoice()
                    // Always re-fetch on foreground: the Mac app may have changed things.
                    // The bootstrap refreshes what the poll loop never asks for
                    // again — the tag palette, the tag classifier's table, the
                    // holidays — and warms the neighbouring months' cache.
                    let token: String? = await api.bootstrap(
                        year: Calendar.current.component(.year, from: CalendarNavigator.shared.viewedDate),
                        month: Calendar.current.component(.month, from: CalendarNavigator.shared.viewedDate),
                        israel: settings.israelHolidays, refresh: false)
                    if let token { heard = token }
                    catchingUp = false
                    CalendarNavigator.shared.reload()
                    // Each tab opened so far reads itself, once.
                    api.requestRefresh()
                    // A tab may have been switched on or off from the Mac while
                    // this phone was in someone's pocket. Cheap, and never
                    // blocking: the tab bar is already on screen from the cache.
                    await visibility.refresh(api: api)
                    await PlaygroundStore.shared.refresh(api: api)
                    // The panels are SCHEDULED ahead, so this is the moment
                    // that keeps tomorrow morning's accurate — foregrounding
                    // is the main execution time iOS gives us.
                    await api.refreshDigests()
                    // Re-mirror reminders after the foreground sync — cheap
                    // and idempotent (cacheEvents also triggers it; this
                    // covers the offline foreground where nothing was fetched).
                    ReminderScheduler.shared.reconcile()
                    // Foregrounding is the main moment iOS gives us execution
                    // time, and therefore the main chance to roll the lock
                    // screen card onto the event that has since started.
                    LiveActivityManager.shared.sync()
                }
            }
        }
        .sheet(isPresented: $showVocabOnboarding) {
            VocabOnboardingView()
        }
        #if DEBUG
        // Simulator screenshots of the queue (`MACALENDAR_UITEST_SHOW`), since
        // UI automation does not run reliably on this Mac. Debug builds only.
        .onAppear {
            if ["queue", "finished", "running"].contains(
                ProcessInfo.processInfo.environment["MACALENDAR_UITEST_SHOW"] ?? "") {
                showVoiceQueue = true
            }
            if let tab = ProcessInfo.processInfo.environment["MACALENDAR_UITEST_TAB"] {
                router.show(tab)
            }
            if ProcessInfo.processInfo.environment["MACALENDAR_UITEST_SHOW"] == "settings" {
                // after launch-time presentations (the permission alert) settle
                DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) { showSettings = true }
            }
        }
        #endif
        .sheet(isPresented: $showVoiceQueue) {
            VoiceQueueView()
        }
        .sheet(isPresented: $showReview, onDismiss: { Task { unreviewed = await api.unreviewedCount() } }) {
            AssistantReviewView()
        }
        .onReceive(importInbox.$pendingText) { t in
            if let t { sharedImportText = t; importInbox.pendingText = nil }
        }
        // A tapped "evt-*" reminder lands here (NotificationRouter is the
        // UNUserNotificationCenter delegate). Bring the calendar forward and
        // point it at the event's date — `CalendarNavigator` is the seam the
        // calendar feature exposes for exactly this.
        .onReceive(notifRouter.$pendingEventId) { id in
            guard let id else { return }
            notifRouter.pendingEventId = nil
            if let e = LocalStore.shared.event(id),
               let d = DateFormatter.isoDay.date(from: e.date) {
                CalendarNavigator.shared.show(d)
            } else {
                CalendarNavigator.shared.reload()
            }
            router.show(FeatureRegistry.home)
        }
        // A tapped day panel lands here: it summarised ONE day, so open that
        // day rather than today — tapping Thursday's panel on Friday morning
        // should not show Friday.
        .onReceive(notifRouter.$pendingDay) { day in
            guard let day else { return }
            notifRouter.pendingDay = nil
            if let d = DateFormatter.isoDay.date(from: day) {
                CalendarNavigator.shared.show(d)
            } else {
                CalendarNavigator.shared.reload()
            }
            router.show(FeatureRegistry.home)
        }
        .sheet(isPresented: Binding(get: { sharedImportText != nil }, set: { if !$0 { sharedImportText = nil } })) {
            VocabImportView(initialText: sharedImportText, initialName: importInbox.pendingName)
        }
        #if DEBUG
        .sheet(isPresented: Binding(get: { debugUsersScreen != nil }, set: { if !$0 { debugUsersScreen = nil } })) {
            StackNavigation {
                AccountView()
            }
            .environmentObject(api)
        }
        .task {
            let want = ProcessInfo.processInfo.environment["MACALENDAR_UITEST_SHOW"]
            if want == "account" || want == "admin" {
                try? await Task.sleep(nanoseconds: 2_500_000_000)
                debugUsersScreen = want
            }
        }
        #endif
        .fullScreenCover(isPresented: $session.needsSignIn) {
            LoginView().environmentObject(api).environmentObject(settings)
        }
        .fullScreenCover(isPresented: $showWelcome) {
            WelcomeView { showWelcome = false }.environmentObject(settings)
        }
        .onChange(of: api.isOnline) { online in
            if online { Task { await session.refresh(api: api) } }
        }
        // A different person is signed in: everything on screen is theirs now.
        .onChange(of: session.user?.id) { _ in
            CalendarNavigator.shared.reload()
            api.requestRefresh()
            // the tab list was asked for before sign-in and refused — ask again
            Task { await visibility.refresh(api: api) }
        }
        .task {
            await session.refresh(api: api)
            // Wire the Workout store up to the network layer once, so its
            // local mutations (saveTemplate, finishSession, etc.) can push
            // themselves to the server immediately — see WorkoutStore.configure.
            // No network of its own, so it goes first.
            WorkoutStore.shared.configure(api: api)
            // The playground's tab list: drawn from the phone's copy already,
            // brought up to date in the background.
            Task { await PlaygroundStore.shared.refresh(api: api) }

            // ONE request for everything a cold start needs — events for three
            // months, tasks, the tag palette, the tag classifier's table and
            // the holidays (DOCUMENTATION/SYNC_PROTOCOL.md).
            //
            // This preamble used to be a handful of separate GETs run one after
            // another — `vocabOnboarding` twice, `unreviewedCount`, then the
            // month and its holidays — so opening the app away from the Mac
            // spent tens of seconds on timeouts before anything fell back to
            // caches it already had. Now: one timeout at worst, none at all
            // once the client's offline circuit breaker has tripped.
            // What was saved with no connection goes up first, or the answer
            // would draw the old rows over it.
            _ = await api.syncPending()
            // `refresh: false`: each tab reads itself as it appears.
            heard = await api.bootstrap(
                year: Calendar.current.component(.year, from: CalendarNavigator.shared.viewedDate),
                month: Calendar.current.component(.month, from: CalendarNavigator.shared.viewedDate),
                israel: settings.israelHolidays, refresh: false)
            CalendarNavigator.shared.reload()

            // The startup chores, off the critical path: none of them decides
            // what the first screen looks like, so none of them should be able
            // to delay it. Which tabs are switched on is one of them — the bar
            // is already drawn from the cache before this asks.
            Task {
                await visibility.refresh(api: api)
                await api.syncPendingVoice()

                // The week's day panels. Off the critical path on purpose —
                // nothing on screen depends on them; they are notifications
                // being lodged for mornings this app may not be open for.
                await api.refreshDigests()
                ReminderScheduler.shared.reconcile()
                LiveActivityManager.shared.sync()

                // First run: once the Mac is reachable and the vocabulary hasn't
                // been set up, ask the user to teach the assistant their words.
                if let ob = try? await api.vocabOnboarding() {
                    if ob.done {
                        settings.vocabOnboardingDone = true
                    } else if !settings.vocabOnboardingDone, !settings.serverURL.isEmpty {
                        showVocabOnboarding = true
                    }
                }

                // Tell the host where we are, so sundown is computed for here
                // rather than for wherever it was configured. One reading, only
                // when it has moved far enough to change an answer, and only to
                // your own host.
                if settings.followMyLocation {
                    DeviceLocation.shared.refresh(using: api)
                }

                unreviewed = await api.unreviewedCount()
            }

            // Hearing of changes made elsewhere: ONE waiting request (2026-12-01,
            // Gil: "it only needs to happen after some action"). It used to ask
            // every 2 s; now the server answers the moment its token moves, or
            // after 50 s with nothing.
            let watcher = Task { await watchForChanges() }
            defer { watcher.cancel() }

            // While the app is open, retry sync every 30 s so pending
            // changes upload as soon as the Mac comes back online.
            var slept: TimeInterval = 0
            while !Task.isCancelled {
                try? await Task.sleep(nanoseconds: 1_000_000_000)
                slept += 1
                guard slept >= api.pollInterval else { continue }
                slept = 0

                // Refreshing is the watcher's job now: this loop only does the
                // chores (the card's clock, the offline queue). It used to
                // fetch the token here too and reload on any change.
                //
                // Read the live application state, NOT the `scenePhase` environment
                // value: `.task` captures the View struct, so `scenePhase` here is
                // frozen at whatever it was when the task started — `.inactive`,
                // because the scene has not finished activating during the first
                // render. Guarding on that captured copy silently disabled this
                // whole loop, so nothing changed on the Mac ever reached the phone
                // until the app was backgrounded and reopened.
                guard UIApplication.shared.applicationState == .active else { continue }

                // Clock-driven, not data-driven: nothing about the calendar has
                // to change for the card to go wrong — the event simply starts.
                // This tick is the only thing that flips "in 0:02" to "Now:"
                // while the app sits open, so it runs before the early-outs
                // below and regardless of whether the Mac has anything new.
                LiveActivityManager.shared.sync()

                if !api.isOnline { _ = try? await api.health() }   // flips isOnline (+refresh) when the Mac is back
                _ = await api.syncPending()
                await api.syncPendingVoice()

                // Anything this device sent up moves the Mac's token, so the
                // watcher reloads for it like for any other change.
            }
        }
        // Tag discovery (Gil, 2026-09-05): the app may propose a NEW tag class
        // mined from untagged history — at most ~one ask a week, enforced
        // server-side; this only pulls while the app is actively open.
        .task {
            try? await Task.sleep(nanoseconds: 20_000_000_000)   // let the session settle
            guard UIApplication.shared.applicationState == .active else { return }
            if let s = await api.tagSuggestion() {
                tagSuggestion = s
                showTagSuggestion = true
            }
        }
        .alert("Add “\(tagSuggestion?.name ?? "")” as a tag?",
               isPresented: $showTagSuggestion, presenting: tagSuggestion) { s in
            Button("Add tag") {
                Task { await api.answerTagSuggestion(name: s.name ?? "", accept: true) }
            }
            Button("No thanks", role: .cancel) {
                Task { await api.answerTagSuggestion(name: s.name ?? "", accept: false) }
            }
        } message: { s in
            Text("\(s.evidence ?? 0) of your tasks share this theme, e.g. "
                 + (s.samples ?? []).prefix(2).joined(separator: " · ")
                 + ". You can review or reverse this later in the tag history.")
        }
        // Settings is a SHEET, not a tab. A native TabView folds anything
        // past five items into "More", which is exactly the extra tap this
        // layout exists to remove — and Settings was the item it hid.
        .sheet(isPresented: $showSettings) {
            SettingsView()
        }
        .alert("Some things waiting to be sent could not be read",
               isPresented: Binding(get: { store.unreadable > 0 }, set: { if !$0 { store.unreadable = 0 } })) {
            Button("OK") {}
        } message: {
            Text("What could be read is still waiting. A copy of the rest is kept on this phone, but it was not sent, "
                 + "so check the last things you added or changed while offline.")
        }
        .sheet(isPresented: $showQueue) {
            PendingQueueView()
        }
    }

    // MARK: - The tab shell

    /// Every visible tab is BUILT ONCE and shown by opacity — the same
    /// eager-construction model `TabView` used before this replaced it. A tab
    /// therefore keeps its scroll position, its editing state and its
    /// in-flight requests when you switch away and back. Rebuilding on
    /// selection instead would be less code and would quietly reset every tab
    /// each time it was revealed, which is the kind of regression nobody
    /// reports as a bug — it just feels wrong. (`ForEach` keeps each layer's
    /// identity by feature name, so that still holds now the stack is a loop.)
    @ViewBuilder
    private var tabContent: some View {
        ZStack {
            ForEach(contentTabs) { feature in
                tabLayer(feature.name) { TabScreen(name: feature.name, make: feature.make).equatable() }
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    /// One layer of that stack.
    ///
    /// Opacity ALONE is not enough: a fully transparent view still takes
    /// taps and is still read out by VoiceOver, so the hidden tabs would
    /// swallow touches meant for the visible one and the screen would
    /// announce six tabs' worth of content at once.
    @ViewBuilder
    private func tabLayer<Content: View>(
        _ name: String, @ViewBuilder _ content: () -> Content) -> some View {
        let active = selectedFeature == name
        content()
            .opacity(active ? 1 : 0)
            .allowsHitTesting(active)
            .accessibilityHidden(!active)
    }


    // MARK: - Helpers

    private var voiceQueueIcon: String {
        if store.pendingVoice.contains(where: { $0.status == .running }) { return "waveform" }
        if store.pendingVoice.allSatisfy({ $0.status == .done }) { return "checkmark.circle" }
        return "mic.badge.plus"
    }

    private var voiceQueueSummary: String {
        let waiting = store.pendingVoice.filter { $0.status == .queued }.count
        let running = store.pendingVoice.filter { $0.status == .running }.count
        let failed  = store.pendingVoice.filter { $0.status == .failed }.count
        if running > 0 { return "Running a command you spoke while offline…" }
        if waiting > 0 {
            return "\(waiting) command\(waiting == 1 ? "" : "s") waiting for \(Hub.the)"
        }
        if failed > 0 { return "\(failed) queued command\(failed == 1 ? "" : "s") didn't run" }
        return "Your queued command\(store.pendingVoice.count == 1 ? "" : "s") ran"
    }

    /// Hears of changes made on any other device by keeping one waiting
    /// `/changes` request open while the app is in front, and reloads when the
    /// token moves. A server too old to wait answers at once; then this keeps
    /// the old pace (one question every 2 s) instead of spinning.
    @MainActor
    private func watchForChanges() async {
        while !Task.isCancelled {
            guard UIApplication.shared.applicationState == .active, api.isOnline, !catchingUp else {
                try? await Task.sleep(nanoseconds: catchingUp ? 300_000_000 : 2_000_000_000)
                continue
            }
            let asked = Date()
            guard let token = await api.changeToken(after: heard) else {
                try? await Task.sleep(nanoseconds: 5_000_000_000)
                continue
            }
            // Coming back reads everything itself, and says what it read: an
            // answer that came while away is left for that.
            guard !catchingUp, !wasAway else { continue }
            let previous = heard
            heard = token
            if let previous, previous != token {
                CalendarNavigator.shared.reload()
                api.requestRefresh()
                // a tab saved, renamed or deleted on another device
                await PlaygroundStore.shared.refresh(api: api)
                // What the day panel would SAY changed with it — and tomorrow's
                // panel is already lodged with iOS, holding the old wording.
                await api.refreshDigests()
                ReminderScheduler.shared.reconcile()
                // …and the card may point at an event moved or deleted elsewhere.
                LiveActivityManager.shared.sync()
            } else if Date().timeIntervalSince(asked) < 1 {
                try? await Task.sleep(nanoseconds: 2_000_000_000)
            }
        }
    }
}

/// A tab's screen, the same one for as long as its name is: the shell redraws on every
/// switch, and without this each redraw remade and compared all twelve hidden tabs too.
/// What a tab watches still redraws it.
private struct TabScreen: View, Equatable {
    let name: String
    let make: () -> AnyView
    static func == (a: Self, b: Self) -> Bool { a.name == b.name }
    var body: some View { make() }
}

/// Voice commands recorded while the Mac was unreachable, and what became of
/// them. The Mac does the thinking, so nothing can run until it's back — this
/// is the "so where did my command go?" answer, alongside the notification that
/// fires when one finally runs.
struct VoiceQueueView: View {
    @ObservedObject private var store = LocalStore.shared
    @EnvironmentObject var api: APIClient
    @EnvironmentObject var settings: AppSettings
    @Environment(\.dismiss) private var dismiss
    @State private var editing: PendingVoiceCommand?
    /// The row tapped for its details (Gil, 2026-09-28: "make this clickable
    /// to see details of run"). Held as the id, not the value, so the sheet
    /// follows the live row — a command that finishes while you look at it
    /// turns into its full run in place.
    @State private var detail: UUID?

    var body: some View {
        StackNavigation {
            List {
                Section {
                    Text(api.isOnline
                         ? "\(Hub.The) is reachable — anything still waiting runs within a few seconds."
                         : "\(Hub.The) isn't reachable. These are kept on this phone and run as soon as it is.")
                        .font(.footnote).foregroundColor(.secondary)
                }
                ForEach(store.pendingVoice) { cmd in
                    HStack(alignment: .top, spacing: 12) {
                        icon(for: cmd.status)
                            .frame(width: 22)
                        VStack(alignment: .leading, spacing: 3) {
                            Text(label(for: cmd)).font(.subheadline.weight(.medium))
                            // WHAT THE PHONE HEARD, shown while it waits. The
                            // Mac's Whisper is better and still does the real
                            // transcription — this is here so a queued command
                            // is not an anonymous row you can only inspect
                            // after it has already changed your calendar.
                            if !cmd.displayText.isEmpty {
                                Text("“\(cmd.displayText)”")
                                    .font(.footnote)
                                    .foregroundColor(cmd.edited == nil ? .secondary : .primary)
                                    .italic(cmd.edited == nil)
                            }
                            Text(cmd.recordedAt.formatted(date: .abbreviated, time: .shortened))
                                .font(.caption).foregroundColor(.secondary)
                            if !cmd.result.isEmpty {
                                Text(cmd.result).font(.footnote).foregroundColor(.secondary)
                            }
                            if cmd.status == .queued || cmd.status == .failed {
                                Button(cmd.displayText.isEmpty ? "Type it instead" : "Edit") {
                                    editing = cmd
                                    store.holdVoiceForEdit(cmd.id, true)
                                }
                                .font(.caption.weight(.medium))
                                .buttonStyle(.borderless)
                            }
                        }
                        Spacer(minLength: 0)
                        Image(systemName: "chevron.right")
                            .font(.caption.weight(.semibold))
                            .foregroundColor(.secondary.opacity(0.6))
                            .padding(.top, 3)
                    }
                    .padding(.vertical, 2)
                    // The whole row opens the details; the borderless Edit
                    // button inside keeps its own tap.
                    .contentShape(Rectangle())
                    .onTapGesture { detail = cmd.id }
                    .accessibilityAddTraits(.isButton)
                    .accessibilityHint("Shows the details of this run")
                }
                .onDelete { idx in
                    // its placeholder rows go with it: nothing else would ever remove them
                    for id in idx.map({ store.pendingVoice[$0].id }) {
                        store.dropProvisional(id)
                        store.removeVoice(id)
                    }
                }
            }
            .navigationTitle("Queued commands")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .navigationBarLeading) {
                    if store.pendingVoice.contains(where: { $0.status == .done || $0.status == .failed }) {
                        Button("Clear finished") { store.clearFinishedVoice() }
                    }
                }
                ToolbarItem(placement: .navigationBarTrailing) { Button("Done") { dismiss() } }
            }
            .task { await api.syncPendingVoice() }
            #if DEBUG
            .onAppear {
                switch ProcessInfo.processInfo.environment["MACALENDAR_UITEST_SHOW"] {
                case "finished": detail = store.pendingVoice.first?.id
                case "running":  detail = store.pendingVoice.last?.id
                default: break
                }
            }
            #endif
            .sheet(item: Binding(get: { detail.map(IdentifiedUUID.init) },
                                 set: { detail = $0?.id })) { item in
                QueuedCommandDetail(id: item.id)
            }
            .sheet(item: $editing) { cmd in
                QueuedCommandEditor(text: cmd.displayText) { corrected in
                    if let corrected {
                        store.editVoice(cmd.id, text: corrected)
                        // Reconnected while they were typing? Send it NOW —
                        // the hold existed to protect the edit, not to delay
                        // the result once the edit is finished.
                        Task { await api.syncPendingVoice() }
                    } else {
                        store.holdVoiceForEdit(cmd.id, false)
                    }
                    editing = nil
                }
            }
        }
    }

    @ViewBuilder
    private func icon(for status: PendingVoiceCommand.Status) -> some View {
        switch status {
        case .queued:  Image(systemName: "clock").foregroundColor(.orange)
        case .running: EggSpinner(side: 22)
        case .done:    Image(systemName: "checkmark.circle.fill").foregroundColor(.green)
        case .failed:  Image(systemName: "exclamationmark.triangle.fill").foregroundColor(.red)
        case .waiting: Image(systemName: "hourglass").foregroundColor(.orange)
        }
    }

    /// The STAGE, not just the status (Gil, 2026-09-10: *"show what stage it's
    /// at"*). A queued command has really been through two steps — recorded,
    /// and heard by the phone — and saying only "waiting" hides both, plus the
    /// fact that it is being held back because you are editing it.
    private func label(for cmd: PendingVoiceCommand) -> String {
        switch cmd.status {
        case .queued:
            if cmd.heldForEdit { return "Editing — won't send until you're done" }
            if cmd.edited != nil { return "Edited — will send as text" }
            if cmd.draft.isEmpty { return "Recorded — waiting for \(Hub.the)" }
            if cmd.hasProvisional { return "Added on this phone — \(Hub.the) will check it" }
            return "Heard on this phone — waiting for \(Hub.the)"
        case .running: return "Running now…"
        case .waiting: return "\(Hub.The) is running this itself — the phone's version stays until then"
        case .done:
            switch cmd.offlineVerdict {
            case "same":    return "Done — \(Hub.the) agreed with the phone"
            case "changed": return "Done — \(Hub.the) read it differently and replaced it"
            default:        return "Done"
            }
        case .failed:  return "Didn't run"
        }
    }
}

/// A UUID a `.sheet(item:)` can hold.
private struct IdentifiedUUID: Identifiable { let id: UUID }

/// One queued command, opened from the queue.
///
/// Finished with a trace → the same step-by-step `ThinkingView` a live command
/// shows, rebuilt from the answer the phone kept. Otherwise → what is known
/// about it: status, what the phone heard, when it was recorded, how long it
/// has been running (ticking), and the Mac's reply or the error.
struct QueuedCommandDetail: View {
    let id: UUID
    @ObservedObject private var store = LocalStore.shared
    @Environment(\.dismiss) private var dismiss

    private var cmd: PendingVoiceCommand? { store.pendingVoice.first { $0.id == id } }

    var body: some View {
        if let cmd, cmd.status == .done, let r = cmd.response, let steps = r.trace, !steps.isEmpty {
            ThinkingView(steps: steps, finished: true, response: r,
                         onFixWord: nil, onFeedback: nil)
        } else {
            StackNavigation {
                List {
                    if let cmd {
                        Section {
                            LabeledContent("Status", value: status(cmd))
                            if !cmd.displayText.isEmpty {
                                VStack(alignment: .leading, spacing: 4) {
                                    Text(cmd.edited == nil ? "What this phone heard" : "What you typed")
                                        .font(.caption).foregroundColor(.secondary)
                                    Text("“\(cmd.displayText)”").italic(cmd.edited == nil)
                                }
                            }
                            LabeledContent("Recorded",
                                           value: cmd.recordedAt.formatted(date: .abbreviated, time: .standard))
                            if let started = cmd.startedAt {
                                if cmd.status == .running {
                                    TimelineView(.periodic(from: .now, by: 1)) { ctx in
                                        LabeledContent("Running for", value: Self.elapsed(from: started, to: ctx.date))
                                    }
                                } else if let finished = cmd.finishedAt {
                                    LabeledContent("Took", value: Self.elapsed(from: started, to: finished))
                                }
                            }
                        }
                        if cmd.status == .running {
                            Section {
                                Text("\(Hub.The) is running this now. The full run — every step and what it made — appears here the moment it finishes.")
                                    .font(.footnote).foregroundColor(.secondary)
                            }
                        }
                        if !cmd.result.isEmpty {
                            Section(cmd.status == .failed ? "Why it didn't run" : "\(Hub.The)'s reply") {
                                Text(cmd.result).textSelection(.enabled)
                            }
                        }
                        if cmd.status == .done && cmd.response?.trace == nil {
                            Section {
                                Text("This ran before the phone kept each run's steps, so only the reply is here.")
                                    .font(.footnote).foregroundColor(.secondary)
                            }
                        }
                    } else {
                        Text("This command is no longer in the queue.").foregroundColor(.secondary)
                    }
                }
                .navigationTitle("Queued command")
                .navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .navigationBarTrailing) { Button("Done") { dismiss() } }
                }
            }
        }
    }

    private func status(_ cmd: PendingVoiceCommand) -> String {
        switch cmd.status {
        case .queued:  return cmd.heldForEdit ? "Being edited" : "Waiting for \(Hub.the)"
        case .running: return "Running on \(Hub.the)"
        case .done:    return "Done"
        case .failed:  return "Didn't run"
        case .waiting: return "\(Hub.The) is running it itself"
        }
    }

    static func elapsed(from a: Date, to b: Date) -> String {
        let s = max(0, Int(b.timeIntervalSince(a)))
        return s < 60 ? "\(s) s" : "\(s / 60) min \(s % 60) s"
    }
}

/// Correct what the phone heard, before it is sent.
///
/// Separate from `EditTranscriptionSheet` (VoiceButton.swift) on purpose: that
/// one answers the Mac's `needs_edit` round-trip and highlights the specific
/// words the vocabulary doubted. This one has no Mac and no doubtful-word list
/// — the phone's own recogniser produced the text and has no opinion about
/// which parts are shaky — so it is a plain editor with an honest caption.
///
/// `onDone(nil)` means cancelled: the draft is untouched and the hold is
/// released, so the command reverts to being sent as AUDIO.
struct QueuedCommandEditor: View {
    let text: String
    let onDone: (String?) -> Void

    @State private var draft: String = ""
    @FocusState private var focused: Bool

    var body: some View {
        StackNavigation {
            Form {
                Section {
                    TextEditor(text: $draft)
                        .frame(minHeight: 120)
                        .focused($focused)
                } header: {
                    Text("What this phone heard")
                } footer: {
                    Text("\(Hub.The) transcribes the recording properly when it's "
                         + "back, so you only need to touch this if the phone got "
                         + "it wrong. If you do edit it, the text you leave here "
                         + "is what runs — the recording is not used.")
                }
            }
            .navigationTitle("Edit command")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel") { onDone(nil) }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Save") { onDone(draft) }
                        .disabled(draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                }
            }
            .onAppear { draft = text; focused = true }
        }
    }
}

/// Every screen's navigation container, pinned to the STACK style.
///
/// On an iPad a bare `NavigationView` becomes a two-column split view: the
/// screen's content is drawn as a narrow, iPhone-width sidebar beside an empty
/// detail pane, which read as the whole app "minimized to iPhone size" (Gil,
/// 2026-09-24). The stack style is what every screen here was written for — one
/// column, pushed and popped — and on an iPhone it changes nothing. One type
/// rather than a modifier on 32 call sites, so a new screen cannot forget it.
struct StackNavigation<Content: View>: View {
    private let content: Content
    init(@ViewBuilder content: () -> Content) { self.content = content() }
    var body: some View {
        NavigationView { content }
            .navigationViewStyle(.stack)
    }
}
