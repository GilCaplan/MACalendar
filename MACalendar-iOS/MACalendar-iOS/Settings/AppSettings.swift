import Foundation
import Combine
import SwiftUI

class AppSettings: ObservableObject {
    /// Where the Mac is, by default.
    ///
    /// This used to default to "" while the app hardcoded the address in THREE
    /// other places — the Settings help text, a comment in `APIClient.base`,
    /// and the very error message telling you to go and type it in. So a fresh
    /// install could name the host it was refusing to call, and the app sat
    /// there saying "Your Mac isn't reachable" about a Mac it knew the address
    /// of.
    ///
    /// The tailnet IP rather than the MagicDNS name: MagicDNS needs the
    /// tailnet's DNS to be on, and this is verified reachable. Anything you
    /// type wins, and `APIClient.base` accepts a bare host, a host:port, or a
    /// MagicDNS name just the same.
    static let defaultServerURL: String = {
        // From the build, not from source: `MACALENDAR_SERVER_URL` in
        // Base.xcconfig (overridden by the gitignored Local.xcconfig) reaches
        // us through the Info.plist key `MACalendarServerURL`. An address that
        // names one laptop does not belong in a shared repository.
        //
        // Empty is a legitimate answer — Base.xcconfig ships the placeholder
        // blank on purpose, so a fresh clone asks for an address rather than
        // silently trying somebody else's.
        let raw = Bundle.main.object(forInfoDictionaryKey: "MACalendarServerURL") as? String
        return (raw ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
    }()

    /// Whether the app may talk to the Mac at all.
    ///
    /// A deliberate "work offline", distinct from the Mac merely being
    /// unreachable. Everything keeps working from the cache and every write is
    /// queued exactly as it is when the Mac is asleep — the difference is that
    /// this is a CHOICE, so the app stops probing, stops waiting, and stops
    /// reporting an unreachable Mac as a problem.
    ///
    /// Turning it ON leaves "this phone only": connecting a Mac — the Settings
    /// switch, a typed address, pairing — is choosing one. Only `phoneOnly`
    /// was ever cleared by the How-it-runs picker, so a phone that began "on
    /// this iPhone" and was connected any other way stayed phone-only: Jude
    /// hidden, every command read locally, the Mac reachable and unused.
    @Published var serverEnabled: Bool {
        didSet {
            UserDefaults.standard.set(serverEnabled, forKey: "serverEnabled")
            if serverEnabled && phoneOnly { phoneOnly = false }
        }
    }

    @Published var serverURL: String {
        didSet { UserDefaults.standard.set(serverURL, forKey: "serverURL") }
    }
    /// The backup (DEVQA Q96): while `serverURL` cannot be reached, a server
    /// that keeps a synced copy of it — the Mac, with the PC as the hub —
    /// stands in for the calendar. Typed here; when empty, the addresses the
    /// hub reported for its replica (`learnedBackupURLs`) are used.
    @Published var backupServerURL: String {
        didSet { UserDefaults.standard.set(backupServerURL, forKey: "backupServerURL") }
    }
    @Published var learnedBackupURLs: [String] {
        didSet { UserDefaults.standard.set(learnedBackupURLs, forKey: "learnedBackupURLs") }
    }
    @Published var useBackupServer: Bool {
        didSet { UserDefaults.standard.set(useBackupServer, forKey: "useBackupServer") }
    }
    @Published var apiKey: String {
        didSet { UserDefaults.standard.set(apiKey, forKey: "apiKey") }
    }
    /// "This phone only": no Mac at all, by choice. The app never looks for
    /// one, so there is nothing to call offline — no banner. Voice commands
    /// are read here by Apple's on-device model; everything stays on the
    /// phone and is sent to a Mac if one is ever set up.
    @Published var phoneOnly: Bool {
        didSet {
            UserDefaults.standard.set(phoneOnly, forKey: "phoneOnly")
            if phoneOnly { serverEnabled = false } else if oldValue { serverEnabled = true }
        }
    }
    /// Phone first, Mac behind (DEVQA Q87): with a Mac paired and reachable,
    /// the phone still reads each command itself and books what it can at
    /// once; the Mac reads it too, and its rows replace the phone's.
    @Published var readOnPhoneFirst: Bool {
        didSet { UserDefaults.standard.set(readOnPhoneFirst, forKey: "readOnPhoneFirst") }
    }
    /// The coloured "offline" line at the top of the app, for anyone who
    /// would rather not see it at all.
    @Published var showConnectionBanner: Bool {
        didSet { UserDefaults.standard.set(showConnectionBanner, forKey: "showConnectionBanner") }
    }
    @Published var ttsVoice: String {
        didSet { UserDefaults.standard.set(ttsVoice, forKey: "ttsVoice") }
    }
    @Published var theme: String {
        didSet { UserDefaults.standard.set(theme, forKey: "userTheme") }
    }
    /// Whether this device tells the host where it is, so sundown is computed
    /// for here rather than for the place set in the host's configuration.
    /// Off by default: it is an improvement, not a requirement, and asking for
    /// a position on first launch without a reason is rude.
    @Published var followMyLocation: Bool {
        didSet { UserDefaults.standard.set(followMyLocation, forKey: "followMyLocation") }
    }

    @Published var accentColorHex: String {
        didSet { UserDefaults.standard.set(accentColorHex, forKey: "accentColorHex") }
    }
    var accentColor: Color { Color(hex: accentColorHex) ?? Theme.defaultAccent }
    /// Text that reads on the accent (Theme.onColor): a light accent gets near-black.
    var onAccent: Color { Theme.onColor(hex: accentColorHex) }

    /// Which calendar view the app opens on: "month" | "week" | "day".
    /// Week by default (Gil, 2026-09-24). Per device — the Mac keeps its own.
    @Published var defaultCalendarView: String {
        didSet { UserDefaults.standard.set(defaultCalendarView, forKey: "defaultCalendarView") }
    }

    /// The week's first day in Month and Week (Settings ▸ Appearance), per
    /// device like the Mac's own (Gil, 2026-09-29).
    /// Upright, the Week view scrolls sideways with ~3 days in view (titles
    /// read across) or fits all seven (Gil, 2026-10-10). Sideways it always
    /// fits all seven — the screen is wide enough.
    @Published var weekFitsAll: Bool {
        didSet { UserDefaults.standard.set(weekFitsAll, forKey: "weekFitsAll") }
    }
    /// The "N voice commands to review" strip across the top of every tab.
    /// Off by default: it sat there once five commands had no verdict and
    /// its number only grew (Gil, 2026-10-29: "the thing where thumbs up or
    /// down whether answer was good and it adds up" — "clutters and gets in
    /// the way"). The count stays on Settings ▸ Review commands.
    @Published var reviewReminder: Bool {
        didSet { UserDefaults.standard.set(reviewReminder, forKey: "reviewReminder") }
    }
    /// Where the sideways-scrolling Week lands when it opens or moves to
    /// another week: "busy" (the days with events, near today — default),
    /// "start" (the week's first day) or "end" (its last). It always opened
    /// on the first day, often an empty Sunday (Gil, 2026-10-29: "when it
    /// scrolls all the way to the left, to like Sunday, you don't really see
    /// anything"). CalendarPrefs.weekLanding picks the column.
    @Published var weekScrollStart: String {
        didSet { UserDefaults.standard.set(weekScrollStart, forKey: "weekScrollStart") }
    }
    /// Jude's answers written on this phone by Apple's model, from sources
    /// the Mac finds (JudeOnDevice) — or by the Mac, as before (default).
    @Published var judeAnswerOnPhone: Bool {
        didSet { UserDefaults.standard.set(judeAnswerOnPhone, forKey: "judeAnswerOnPhone") }
    }
    @Published var weekStartsMonday: Bool {
        didSet { UserDefaults.standard.set(weekStartsMonday, forKey: "weekStartsMonday") }
    }

    /// The hours Day and Week fit to the screen and open at, first to last
    /// (24 = midnight); the rest are a scroll away (Gil, 2026-09-29: "start
    /// is 7am … end is midnight"). 7 → 24 is where the phone always opened.
    @Published var hoursFrom: Int {
        didSet { UserDefaults.standard.set(hoursFrom, forKey: "hoursFrom") }
    }
    @Published var hoursTo: Int {
        didSet { UserDefaults.standard.set(hoursTo, forKey: "hoursTo") }
    }

    /// Hour labels as 24-hour ("14:00") instead of "2 PM".
    @Published var clock24: Bool {
        didSet { UserDefaults.standard.set(clock24, forKey: "clock24") }
    }

    @Published var fontMonth: Double {
        didSet { UserDefaults.standard.set(fontMonth, forKey: "fontMonth") }
    }
    @Published var fontWeek: Double {
        didSet { UserDefaults.standard.set(fontWeek, forKey: "fontWeek") }
    }
    @Published var fontDay: Double {
        didSet { UserDefaults.standard.set(fontDay, forKey: "fontDay") }
    }
    @Published var fontTasks: Double {
        didSet { UserDefaults.standard.set(fontTasks, forKey: "fontTasks") }
    }

    // Hebrew calendar — local-only, mirrors the Mac's config.yaml options but
    // isn't synced from it (same precedent as the font settings above).
    @Published var hebrewDisplayMode: String {
        didSet { UserDefaults.standard.set(hebrewDisplayMode, forKey: "hebrewDisplayMode") }
    }
    @Published var showHolidays: Bool {
        didSet { UserDefaults.standard.set(showHolidays, forKey: "showHolidays") }
    }
    @Published var israelHolidays: Bool {
        didSet { UserDefaults.standard.set(israelHolidays, forKey: "israelHolidays") }
    }
    /// Yellow lines on the Day and Week grids at the exact minute Shabbat /
    /// yom tov begins and ends (Gil, 2026-09-24). On by default; shared with
    /// the Mac as `hebrew_calendar.show_shabbat_times`.
    @Published var showShabbatTimes: Bool {
        didSet { UserDefaults.standard.set(showShabbatTimes, forKey: "showShabbatTimes") }
    }
    /// The Shabbat / yom tov rule for what the ENGINE books (DEVQA Q59, Gil
    /// 2026-09-26): a series skips those days and a one-off is added with a
    /// note. On by default; shared with the Mac as `observance.enabled`, which
    /// the Mac's "Keep the assistant's events off Shabbat & yom tov" box also sets.
    @Published var observanceEnabled: Bool {
        didSet { UserDefaults.standard.set(observanceEnabled, forKey: "observanceEnabled") }
    }

    /// "Jewish features", the one switch over everything Jewish (Gil, 2026-10-02 and
    /// 2026-12-26: "anything including animations, shabbat times, macjude"): the parts
    /// below, MACJude, the word packs, the festivals. Shared with the hub as
    /// `hebrew_calendar.enabled`; each part stays its own control while it is on.
    @Published private(set) var jewishFeatures: Bool {
        didSet { UserDefaults.standard.set(jewishFeatures, forKey: Self.jewishKey) }
    }
    static let jewishKey = "jewishFeatures"

    @MainActor func setJewishFeatures(_ on: Bool) {
        jewishFeatures = on
        hebrewDisplayMode = on ? "both" : "english"
        showHolidays = on
        showShabbatTimes = on
        observanceEnabled = on
        titleEmojiOff.removeAll { $0 == "jewish" }
        if !on { titleEmojiOff.append("jewish") }
        EggStore.shared.settings.jewish = on
        FeatureVisibility.shared.objectWillChange.send()
    }

    /// Emoji in titles (TASKS 51): 0 none, 1, 2 — what the assistant adds gets
    /// an emoji after a word that clearly names one. Shared with the Mac as
    /// `title_emoji.count`; the Mac's engine does the adding.
    @Published var titleEmojiCount: Int {
        didSet { UserDefaults.standard.set(titleEmojiCount, forKey: "titleEmojiCount") }
    }
    /// The kinds switched OFF (`title_emoji.<kind>: false`); every kind is on
    /// unless listed here.
    @Published var titleEmojiOff: [String] {
        didSet { UserDefaults.standard.set(titleEmojiOff, forKey: "titleEmojiOff") }
    }

    // Local-only, mirrors the Mac's config.yaml `todo.show_completed` (default
    // off) but isn't synced from it — same precedent as the Hebrew settings
    // above. Unlike Mac, which only exposes this via config.yaml, iOS gets an
    // in-app toggle (TasksView toolbar) since editing a config file on a
    // phone isn't practical.
    /// A to-do's second tag (DEVQA Q100): on by default, and how sure the
    /// tagger must be of it on its own, in percent. The Mac decides the tags;
    /// these mirror `todo.second_tag` / `second_tag_threshold` there.
    @Published var secondTag: Bool {
        didSet { UserDefaults.standard.set(secondTag, forKey: "secondTag") }
    }
    @Published var secondTagPercent: Int {
        didSet { UserDefaults.standard.set(secondTagPercent, forKey: "secondTagPercent") }
    }

    @Published var hideCompletedTasks: Bool {
        didSet { UserDefaults.standard.set(hideCompletedTasks, forKey: "hideCompletedTasks") }
    }

    // Tasks tab tag filters: tag names and/or "__untagged__". Empty = show everything.
    // A task is shown when it matches ANY selected filter.
    @Published var taskTagFilters: [String] {
        didSet { UserDefaults.standard.set(taskTagFilters, forKey: "taskTagFilters") }
    }

    // "Tag mode": every task added from this phone gets this tag ("" = off).
    @Published var taskAutoTag: String {
        didSet { UserDefaults.standard.set(taskAutoTag, forKey: "taskAutoTag") }
    }

    // Same pattern as hideCompletedTasks above, applied to Coursework assignments.
    @Published var hideCompletedAssignments: Bool {
        didSet { UserDefaults.standard.set(hideCompletedAssignments, forKey: "hideCompletedAssignments") }
    }

    // Which tabs are shown is NOT here any more. It used to be five
    // `show*Tab` flags, each with its own UserDefaults key, its own hand-written
    // Toggle in SettingsView and — where someone remembered — its own bounce-off
    // handler in ContentView. It is now one map in `FeatureVisibility`, keyed by
    // the feature name the Mac and the API already use, and shared with the Mac
    // over /features. The five old keys are still READ ONCE to seed that map, so
    // an existing install keeps the setup it had.

    // Show the assistant's step-by-step "thinking" timeline while a voice
    // command runs (streams live from the Mac). Local-only preference.
    @Published var showThinking: Bool {
        didSet { UserDefaults.standard.set(showThinking, forKey: "showThinking") }
    }

    /// Open the thinking panel by itself on every command. Off by default:
    /// the timeline is still recorded and one tap on the capsule opens it.
    @Published var autoOpenThinking: Bool {
        didSet { UserDefaults.standard.set(autoOpenThinking, forKey: "autoOpenThinking") }
    }

    // Read the assistant's reply aloud (mirrors the Mac's tts.mute).
    @Published var speakReplies: Bool {
        didSet { UserDefaults.standard.set(speakReplies, forKey: "speakReplies") }
    }

    // Stop-word / silence auto-stop while recording (mirrors the Mac's behaviour).
    @Published var stopWordsEnabled: Bool {
        didSet { UserDefaults.standard.set(stopWordsEnabled, forKey: "stopWordsEnabled") }
    }
    /// After a recording stops, show Redo / Add more / Send for a few seconds.
    @Published var reviewBeforeSend: Bool {
        didSet { UserDefaults.standard.set(reviewBeforeSend, forKey: "reviewBeforeSend") }
    }
    /// Off = keep recording until the button is tapped or a stop word is said.
    @Published var silenceStopEnabled: Bool {
        didSet { UserDefaults.standard.set(silenceStopEnabled, forKey: "silenceStopEnabled") }
    }
    @Published var silenceStopSeconds: Double {
        didSet { UserDefaults.standard.set(silenceStopSeconds, forKey: "silenceStopSeconds") }
    }
    /// The phone transcribes its own recordings and sends the words, not the
    /// audio (Gil, 2026-10-10: "whatever device it comes from, just use that
    /// one"). Off: the recording goes to the Mac for Whisper, as before.
    @Published var transcribeOnPhone: Bool {
        didSet { UserDefaults.standard.set(transcribeOnPhone, forKey: "transcribeOnPhone") }
    }
    /// How the mic shows it is hearing you (Gil, 2026-10-09, chosen from the
    /// design canvas): "card" — the waveform card, the default — "rings",
    /// "sunburst" or "dots". Unknown values read as the default.
    @Published var micVisual: String {
        didSet { UserDefaults.standard.set(micVisual, forKey: "micVisual") }
    }
    struct MicVisual: Identifiable { let id: String; let label: String }
    static let micVisuals: [MicVisual] = [
        MicVisual(id: "card", label: "Card"), MicVisual(id: "rings", label: "Rings"),
        MicVisual(id: "sunburst", label: "Sunburst"), MicVisual(id: "dots", label: "Dots"),
    ]

    // First-run vocabulary interview shown/skipped (local-only flag).
    @Published var vocabOnboardingDone: Bool {
        didSet { UserDefaults.standard.set(vocabOnboardingDone, forKey: "vocabOnboardingDone") }
    }

    /// Hint codes the mic's tip card has already shown on this phone — each
    /// hint appears once, after that only Settings → How to Talk to Me.
    @Published var shownHints: [String] {
        didSet { UserDefaults.standard.set(shownHints, forKey: "shownHints") }
    }

    /// Device-local master switch for pre-event reminder rings on THIS phone.
    /// The lead-time policy (what fires when) lives on the Mac and is edited
    /// via PATCH /config; this only decides whether this device schedules the
    /// local notifications it is told about. ReminderScheduler reads the same
    /// UserDefaults key directly.
    @Published var remindersEnabled: Bool {
        didSet { UserDefaults.standard.set(remindersEnabled, forKey: "remindersEnabled") }
    }

    /// Device-local switch for the lock-screen agenda card (the "Up Next" Live
    /// Activity). Deliberately NOT the same switch as `remindersEnabled`: a
    /// card you want sitting on the lock screen and reminders you want ringing
    /// before each event are different wants, and the card used to disappear
    /// when you silenced the rings (Gil, 2026-09-17, asking for "a toggle
    /// button in the settings" of its own).
    ///
    /// Switching it ON also CLEARS a dismissal — see
    /// `LiveActivityManager.setEnabled` — so the toggle is how you get the card
    /// back today rather than waiting for tomorrow morning.
    /// Which list the Tasks tab is showing: "both" | "today" | "general".
    /// The TAG filter then applies only within that scope (Gil, 2026-09-18), so
    /// "Groceries" while General is selected means "general groceries" rather
    /// than every grocery task on both lists.
    @Published var taskListScope: String {
        didSet { UserDefaults.standard.set(taskListScope, forKey: "taskListScope") }
    }

    @Published var agendaCardEnabled: Bool {
        didSet {
            UserDefaults.standard.set(agendaCardEnabled, forKey: "agendaCardEnabled")
        }
    }

    /// How long an event lasts when no end was given, and the gap between
    /// chained events (DEVQA Q51). SHARED with the Mac through `events:` in
    /// config.yaml (GET/PATCH /config); these are the phone's cached copies,
    /// under the same keys `EventDefaults` reads when a sheet has no settings
    /// object in reach.
    @Published var eventLengthMinutes: Int {
        didSet { UserDefaults.standard.set(eventLengthMinutes, forKey: EventDefaults.lengthKey) }
    }
    @Published var chainGapMinutes: Int {
        didSet { UserDefaults.standard.set(chainGapMinutes, forKey: EventDefaults.gapKey) }
    }

    /// Where a repeating event with no end said stops, per cadence (DEVQA Q57),
    /// each a count in its cadence's own unit. SHARED with the Mac through
    /// `events.series_end_*` in config.yaml; these are the phone's cached copies.
    @Published var seriesEndDailyDays: Int { didSet { SeriesEnd.daily.store(seriesEndDailyDays) } }
    @Published var seriesEndWeeklyWeeks: Int { didSet { SeriesEnd.weekly.store(seriesEndWeeklyWeeks) } }
    @Published var seriesEndMonthlyMonths: Int { didSet { SeriesEnd.monthly.store(seriesEndMonthlyMonths) } }
    @Published var seriesEndYearlyYears: Int { didSet { SeriesEnd.yearly.store(seriesEndYearlyYears) } }

    init() {
        self.eventLengthMinutes = EventDefaults.globalLength
        self.chainGapMinutes = EventDefaults.globalGap
        self.seriesEndDailyDays = SeriesEnd.daily.cached
        self.seriesEndWeeklyWeeks = SeriesEnd.weekly.cached
        self.seriesEndMonthlyMonths = SeriesEnd.monthly.cached
        self.seriesEndYearlyYears = SeriesEnd.yearly.cached
        self.followMyLocation = UserDefaults.standard.bool(forKey: "followMyLocation")
        self.speakReplies = UserDefaults.standard.object(forKey: "speakReplies") == nil
            ? true : UserDefaults.standard.bool(forKey: "speakReplies")
        self.stopWordsEnabled = UserDefaults.standard.object(forKey: "stopWordsEnabled") == nil
            ? true : UserDefaults.standard.bool(forKey: "stopWordsEnabled")
        self.reviewBeforeSend = UserDefaults.standard.object(forKey: "reviewBeforeSend") == nil
            ? true : UserDefaults.standard.bool(forKey: "reviewBeforeSend")
        self.silenceStopEnabled = UserDefaults.standard.object(forKey: "silenceStopEnabled") == nil
            ? true : UserDefaults.standard.bool(forKey: "silenceStopEnabled")
        let sil = UserDefaults.standard.double(forKey: "silenceStopSeconds")
        self.silenceStopSeconds = sil == 0 ? 6 : sil
        self.transcribeOnPhone = UserDefaults.standard.object(forKey: "transcribeOnPhone") == nil
            ? true : UserDefaults.standard.bool(forKey: "transcribeOnPhone")
        self.weekFitsAll = UserDefaults.standard.bool(forKey: "weekFitsAll")
        self.reviewReminder = UserDefaults.standard.bool(forKey: "reviewReminder")
        let landing = UserDefaults.standard.string(forKey: "weekScrollStart") ?? "busy"
        self.weekScrollStart = ["busy", "start", "end"].contains(landing) ? landing : "busy"
        self.judeAnswerOnPhone = UserDefaults.standard.bool(forKey: "judeAnswerOnPhone")
        let visual = UserDefaults.standard.string(forKey: "micVisual") ?? "card"
        self.micVisual = AppSettings.micVisuals.contains { $0.id == visual } ? visual : "card"
        self.vocabOnboardingDone = UserDefaults.standard.bool(forKey: "vocabOnboardingDone")
        self.shownHints = UserDefaults.standard.stringArray(forKey: "shownHints") ?? []
        self.remindersEnabled = UserDefaults.standard.object(forKey: "remindersEnabled") == nil
            ? true : UserDefaults.standard.bool(forKey: "remindersEnabled")
        self.taskListScope = UserDefaults.standard.string(forKey: "taskListScope") ?? "both"
        self.agendaCardEnabled = UserDefaults.standard.object(forKey: "agendaCardEnabled") == nil
            ? true : UserDefaults.standard.bool(forKey: "agendaCardEnabled")
        self.showThinking = UserDefaults.standard.object(forKey: "showThinking") == nil
            ? true : UserDefaults.standard.bool(forKey: "showThinking")
        self.autoOpenThinking = UserDefaults.standard.bool(forKey: "autoOpenThinking")
        self.serverEnabled = UserDefaults.standard.object(forKey: "serverEnabled") == nil
            ? true : UserDefaults.standard.bool(forKey: "serverEnabled")
        self.serverURL = UserDefaults.standard.string(forKey: "serverURL")
            ?? Self.defaultServerURL
        self.apiKey    = UserDefaults.standard.string(forKey: "apiKey") ?? ""
        self.backupServerURL = UserDefaults.standard.string(forKey: "backupServerURL") ?? ""
        self.learnedBackupURLs = UserDefaults.standard.stringArray(forKey: "learnedBackupURLs") ?? []
        self.useBackupServer = UserDefaults.standard.object(forKey: "useBackupServer") == nil
            ? true : UserDefaults.standard.bool(forKey: "useBackupServer")
        self.phoneOnly = UserDefaults.standard.bool(forKey: "phoneOnly")
        self.readOnPhoneFirst = UserDefaults.standard.object(forKey: "readOnPhoneFirst") == nil
            ? true : UserDefaults.standard.bool(forKey: "readOnPhoneFirst")
        // Off unless switched on (Gil, 2026-10-10: the strips at the top were
        // "awkward"; the same facts live in Settings ▸ Your Mac, live).
        self.showConnectionBanner = UserDefaults.standard.bool(forKey: "showConnectionBanner")
        self.ttsVoice  = UserDefaults.standard.string(forKey: "ttsVoice") ?? "en-US"
        self.theme     = UserDefaults.standard.string(forKey: "userTheme") ?? "dark"
        self.accentColorHex = UserDefaults.standard.string(forKey: "accentColorHex") ?? Theme.defaultAccentHex

        self.defaultCalendarView = UserDefaults.standard.string(forKey: "defaultCalendarView") ?? "week"
        self.weekStartsMonday = UserDefaults.standard.bool(forKey: "weekStartsMonday")
        self.clock24 = UserDefaults.standard.bool(forKey: "clock24")
        self.hoursFrom = UserDefaults.standard.object(forKey: "hoursFrom") as? Int ?? 7
        self.hoursTo = UserDefaults.standard.object(forKey: "hoursTo") as? Int ?? 24

        let fm = UserDefaults.standard.double(forKey: "fontMonth")
        self.fontMonth = fm == 0 ? 13 : fm
        
        let fw = UserDefaults.standard.double(forKey: "fontWeek")
        self.fontWeek  = fw == 0 ? 13 : fw
        
        let fd = UserDefaults.standard.double(forKey: "fontDay")
        self.fontDay   = fd == 0 ? 15 : fd
        
        let ft = UserDefaults.standard.double(forKey: "fontTasks")
        self.fontTasks = ft == 0 ? 16 : ft

        self.hebrewDisplayMode = UserDefaults.standard.string(forKey: "hebrewDisplayMode") ?? "both"
        self.showHolidays = UserDefaults.standard.object(forKey: "showHolidays") == nil
            ? true : UserDefaults.standard.bool(forKey: "showHolidays")
        self.israelHolidays = UserDefaults.standard.object(forKey: "israelHolidays") == nil
            ? true : UserDefaults.standard.bool(forKey: "israelHolidays")
        self.showShabbatTimes = UserDefaults.standard.object(forKey: "showShabbatTimes") == nil
            ? true : UserDefaults.standard.bool(forKey: "showShabbatTimes")
        self.observanceEnabled = UserDefaults.standard.object(forKey: "observanceEnabled") == nil
            ? true : UserDefaults.standard.bool(forKey: "observanceEnabled")
        // Never set: on when any part of it is, as before there was a switch.
        let kept = UserDefaults.standard
        let jewish = kept.object(forKey: Self.jewishKey) as? Bool
            ?? (["showHolidays", "showShabbatTimes", "observanceEnabled"].contains { kept.object(forKey: $0) as? Bool ?? true }
                || kept.string(forKey: "hebrewDisplayMode") ?? "both" != "english")
        self.jewishFeatures = jewish
        UserDefaults.standard.set(jewish, forKey: Self.jewishKey)
        self.titleEmojiCount = UserDefaults.standard.integer(forKey: "titleEmojiCount")
        self.titleEmojiOff = UserDefaults.standard.stringArray(forKey: "titleEmojiOff") ?? []

        self.hideCompletedTasks = UserDefaults.standard.object(forKey: "hideCompletedTasks") == nil
            ? true : UserDefaults.standard.bool(forKey: "hideCompletedTasks")

        if let arr = UserDefaults.standard.stringArray(forKey: "taskTagFilters") {
            self.taskTagFilters = arr
        } else {
            // Migrate the old single-value filter.
            let old = UserDefaults.standard.string(forKey: "taskTagFilter") ?? ""
            self.taskTagFilters = old.isEmpty ? [] : [old]
        }
        self.taskAutoTag   = UserDefaults.standard.string(forKey: "taskAutoTag") ?? ""
        self.secondTag = UserDefaults.standard.object(forKey: "secondTag") as? Bool ?? false
        self.secondTagPercent = UserDefaults.standard.object(forKey: "secondTagPercent") as? Int ?? 60

        self.hideCompletedAssignments = UserDefaults.standard.object(forKey: "hideCompletedAssignments") == nil
            ? true : UserDefaults.standard.bool(forKey: "hideCompletedAssignments")
    }
}

/// The default event length and chain gap as this phone last heard them from
/// the Mac (DEVQA Q51): the global pair, plus each category's own length.
///
/// Read through UserDefaults rather than `AppSettings` so a sheet that was not
/// handed the settings object (the event editor) still gets the number, and so
/// it works on a train: the Mac is the source of truth, this is its cache, and
/// an empty cache means the built-in hour.
enum EventDefaults {
    static let lengthKey = "eventLengthMinutes"
    static let gapKey = "chainGapMinutes"
    static let categoryLengthsKey = "categoryDefaultMinutes"

    /// The bounds the Mac enforces (`assistant/config.py`); a zero length
    /// would read there as "no end said".
    static let minLength = 5
    static let maxMinutes = 24 * 60

    static var globalLength: Int {
        let v = UserDefaults.standard.integer(forKey: lengthKey)
        return v >= minLength ? v : 60
    }

    static var globalGap: Int {
        guard UserDefaults.standard.object(forKey: gapKey) != nil else { return 0 }
        return max(0, UserDefaults.standard.integer(forKey: gapKey))
    }

    /// The length for an event of this category: its own if it has one, else
    /// the global.
    static func length(for category: String?) -> Int {
        if let category, !category.isEmpty,
           let map = UserDefaults.standard.dictionary(forKey: categoryLengthsKey) as? [String: Int],
           let own = map[category.lowercased()], own >= minLength {
            return own
        }
        return globalLength
    }

    /// Remember every category's own length from a /categories answer.
    static func remember(categories: [EventCategory]) {
        var map: [String: Int] = [:]
        for c in categories { if let m = c.defaultMinutes { map[c.name.lowercased()] = m } }
        UserDefaults.standard.set(map, forKey: categoryLengthsKey)
        UserDefaults.standard.set(categories.map(\.name), forKey: categoryNamesKey)
    }

    /// The Mac's category names, last heard — the event editor's Category
    /// picker draws from these, so it works with the Mac away.
    static let categoryNamesKey = "eventCategoryNames"
    static var categoryNames: [String] {
        UserDefaults.standard.stringArray(forKey: categoryNamesKey) ?? []
    }

    /// Remember one answer from GET /event_defaults: the global, and the
    /// category's own length when it differs from it.
    static func remember(_ d: ResolvedEventDefaults) {
        UserDefaults.standard.set(d.eventLengthMinutes, forKey: lengthKey)
        UserDefaults.standard.set(d.chainGapMinutes, forKey: gapKey)
        guard let category = d.category, !category.isEmpty else { return }
        var map = (UserDefaults.standard.dictionary(forKey: categoryLengthsKey) as? [String: Int]) ?? [:]
        map[category.lowercased()] = d.lengthMinutes == d.eventLengthMinutes ? nil : d.lengthMinutes
        UserDefaults.standard.set(map, forKey: categoryLengthsKey)
    }

    /// "HH:MM" plus minutes, capped at 23:59 the way the Mac's engine caps it.
    static func end(from start: String, minutes: Int) -> String? {
        let parts = start.split(separator: ":").compactMap { Int($0) }
        guard parts.count == 2 else { return nil }
        let total = min(parts[0] * 60 + parts[1] + minutes, 23 * 60 + 59)
        return String(format: "%02d:%02d", total / 60, total % 60)
    }
}

/// The four "a repeating event with no end stops after" settings (DEVQA Q57,
/// Gil 2026-09-26: daily 2 weeks, weekly 8 weeks, monthly 12 months, yearly
/// 10 years, "can be changed in settings"). The Mac owns the value and does
/// the stopping; the phone only shows and edits it.
enum SeriesEnd: String, CaseIterable, Identifiable {
    case daily, weekly, monthly, yearly

    var id: String { rawValue }

    /// The cadence's own unit — the count is also how many times it happens.
    var unit: String {
        switch self {
        case .daily: return "days"
        case .weekly: return "weeks"
        case .monthly: return "months"
        case .yearly: return "years"
        }
    }

    var singularUnit: String { String(unit.dropLast()) }

    /// `events.<configKey>` in config.yaml: series_end_daily_days, …
    var configKey: String { "series_end_\(rawValue)_\(unit)" }

    /// (built-in default, most a setting may ask for); the least is 1.
    /// A COPY of `SERIES_END_BOUNDS` in assistant/config.py — the table
    /// PATCH /config refuses against. Keep the two in step: a stepper that
    /// went past the Mac's bound would have its PATCH refused.
    var bounds: (builtIn: Int, max: Int) {
        switch self {
        case .daily: return (14, 366)
        case .weekly: return (8, 104)
        case .monthly: return (12, 120)
        case .yearly: return (10, 50)
        }
    }

    var keyPath: ReferenceWritableKeyPath<AppSettings, Int> {
        switch self {
        case .daily: return \.seriesEndDailyDays
        case .weekly: return \.seriesEndWeeklyWeeks
        case .monthly: return \.seriesEndMonthlyMonths
        case .yearly: return \.seriesEndYearlyYears
        }
    }

    private var defaultsKey: String { "seriesEnd.\(rawValue)" }

    /// The last value heard from the Mac, else the built-in default.
    var cached: Int {
        let v = UserDefaults.standard.integer(forKey: defaultsKey)
        return (1...bounds.max).contains(v) ? v : bounds.builtIn
    }

    func store(_ v: Int) { UserDefaults.standard.set(v, forKey: defaultsKey) }
}

/// GET /event_defaults — the length and gap resolved for one title or
/// category, with the global pair alongside.
struct ResolvedEventDefaults: Decodable {
    let category: String?
    let lengthMinutes: Int
    let gapMinutes: Int
    let eventLengthMinutes: Int
    let chainGapMinutes: Int

    enum CodingKeys: String, CodingKey {
        case category
        case lengthMinutes = "length_minutes"
        case gapMinutes = "gap_minutes"
        case eventLengthMinutes = "event_length_minutes"
        case chainGapMinutes = "chain_gap_minutes"
    }
}


/// How the calendar is drawn, from the settings above — the one place the
/// views ask (the Mac's calendar_ui/view_prefs.py is the same idea).
enum CalendarPrefs {
    /// The first day of the week holding `date` (Sunday, or Monday).
    static func weekStart(of date: Date, mondayFirst: Bool) -> Date {
        let cal = Calendar(identifier: .gregorian)
        let wd = cal.component(.weekday, from: date)           // 1 = Sunday … 7 = Saturday
        let back = mondayFirst ? (wd + 5) % 7 : wd - 1
        return cal.date(byAdding: .day, value: -back, to: cal.startOfDay(for: date)) ?? date
    }

    /// The first column the sideways Week shows (Settings ▸ Appearance ▸
    /// "Week opens on"). `counts` is events per column, `today` today's column
    /// if it is in this week, `visible` how many whole columns fit.
    /// "busy": the stretch with the most events, preferring one holding
    /// today when today has events and, among equals, the one nearest today,
    /// then the earliest. Nothing booked: today with the day before it, as
    /// before, or the week's start. Mirrored in tests/unit/test_ios_week_landing.py.
    static func weekLanding(mode: String, counts: [Int], today: Int?, visible: Int) -> Int {
        let last = Swift.max(0, counts.count - Swift.max(1, visible))
        switch mode {
        case "start": return 0
        case "end": return last
        default: break
        }
        let w = Swift.max(1, visible)
        func load(_ s: Int) -> Int { counts[s..<Swift.min(counts.count, s + w)].reduce(0, +) }
        func holds(_ s: Int, _ t: Int) -> Bool { s <= t && t < s + w }
        var starts = Array(0...last)
        if let t = today, counts.indices.contains(t), counts[t] > 0 {
            starts = starts.filter { holds($0, t) }
        }
        guard let most = starts.map(load).max(), most > 0 else {
            return today.map { Swift.min(last, Swift.max(0, $0 - 1)) } ?? 0
        }
        // Among equals: nearest today, then today second from the left (the
        // day before it for context), then the earliest.
        func key(_ s: Int) -> (Int, Int, Int) {
            guard let t = today else { return (0, 0, s) }
            let away = holds(s, t) ? 0 : Swift.min(abs(s - t), abs(s + w - 1 - t))
            return (away, abs(s - (t - 1)), s)
        }
        return starts.filter { load($0) == most }.min { key($0) < key($1) } ?? 0
    }

    /// Weekday names in display order.
    static func dayHeaders(mondayFirst: Bool) -> [String] {
        mondayFirst ? ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
                    : ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
    }

    /// Points per hour so hours `from`…`to` fill `viewport`, within
    /// `minH`…`maxH`; `fallback` until the screen has been measured. A range
    /// that makes no sense is the whole day.
    static func hourHeight(viewport: CGFloat, from: Int, to: Int,
                           minH: CGFloat, maxH: CGFloat, fallback: CGFloat) -> CGFloat {
        guard viewport > 0 else { return fallback }
        let span = (0...23).contains(from) && (1...24).contains(to) && to > from ? to - from : 24
        return Swift.min(maxH, Swift.max(minH, (viewport / CGFloat(span)).rounded(.down)))
    }

    /// The hours Day and Week SHOW: `from`…`to`, widened to hold every timed
    /// event in `times` ([(start, end)] as "HH:MM") — an event outside the
    /// chosen hours is never hidden by a display preference. The Mac's
    /// `visible_hours.widen`; a nonsense range is the whole day.
    static func shownSpan(from: Int, to: Int, times: [(String, String)]) -> (Int, Int) {
        guard (0...23).contains(from), (1...24).contains(to), to > from else { return (0, 24) }
        if from == 0 && to == 24 { return (0, 24) }
        var first = from, last = to
        for (s, e) in times {
            guard let start = minutesOf(s) else { continue }
            var end = start + 60
            if let stated = minutesOf(e) { end = stated <= start ? 24 * 60 : stated }
            first = Swift.min(first, start / 60)
            last = Swift.max(last, Swift.min(24, (end + 59) / 60))
        }
        return (first, last)
    }

    private static func minutesOf(_ hhmm: String) -> Int? {
        let parts = hhmm.split(separator: ":")
        guard parts.count >= 2, let h = Int(parts[0]), let m = Int(parts[1]) else { return nil }
        return h * 60 + m
    }

    /// The time column's label for hour `h` (0…23).
    static func hourLabel(_ h: Int, clock24: Bool) -> String {
        if clock24 { return String(format: "%02d:00", h) }
        return h == 0 ? "12 AM" : h < 12 ? "\(h) AM" : h == 12 ? "12 PM" : "\(h - 12) PM"
    }
}
