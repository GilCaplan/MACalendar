import SwiftUI

// MARK: - The Feature convention, on the phone
//
// A FEATURE is one of this assistant's own surfaces: Calendar, Tasks,
// Coursework, Workout, Timer, Teach, Jude. This file is the iOS half of
// `assistant/features/` — `CONVENTION.md` is the contract, `base.py` and
// `registry.py` the Mac's side of it, and the two must agree on `name` and
// `order` because those are what travel.
//
// It exists because a tab used to be declared THREE times in ContentView.swift
// — in `contentTabs`, in `tabContent`, and once more as an `onChange` bounce-off
// handler — plus a fourth time as a `show*Tab` flag in AppSettings and a fifth
// as a hand-written Toggle in SettingsView. They drifted, as hand-synced lists
// do: Timer never got a bounce-off handler, so hiding it while it was on screen
// left `selectedTab` pointing at a layer the ZStack no longer built — a blank
// screen with a working tab bar under it. Tag 3 was a hole left behind when
// Settings stopped being a tab, which is why the tab numbers encoded nothing.
//
// So: declared ONCE, here, and every list downstream is a loop over `all`.
//
// ## Structure is declared; only VISIBILITY travels
//
// Which features exist, and their label, icon and order, are in CODE on each
// platform. Only the on/off switch is shared state (`GET /features`,
// `PATCH /features/<name>`). That split is about the phone working on a train:
// a tab bar built from the server's answer could not be drawn until a request
// came back, and with the Mac asleep it would never be drawn at all. So
// `FeatureRegistry` never awaits anything, and `FeatureVisibility` answers from
// a local cache the moment it is asked.

/// One surface. The Swift mirror of `assistant/features/base.py`.
struct Feature: Identifiable {
    /// Machine name — the identity everywhere: the config key on the Mac, the
    /// URL segment, and what this client calls its own tab. Never an integer;
    /// the magic ints are exactly what left a hole at tag 3.
    let name: String
    /// What a person calls it.
    let label: String
    /// SF Symbol for the tab bar.
    let icon: String
    /// Display order. SPARSE (0, 10, 20 …) so inserting a feature between two
    /// others does not renumber the rest, and MATCHING the Python registry.
    let order: Int
    /// Cannot be switched off: Calendar and Tasks are what this app is, and a
    /// switch that empties the app is not a feature. Pinned features are never
    /// offered as a toggle, and the Mac answers 409 to a request to hide one.
    let pinned: Bool
    /// Whether a fresh install shows it.
    let defaultVisible: Bool
    /// One sentence under the Settings toggle, where the switch needs a caveat.
    /// Declared with the feature rather than typed into SettingsView, so it
    /// cannot go missing when the toggles become a loop.
    let note: String?
    /// Only works with a Mac: on a phone set up as "This phone only" (DEVQA
    /// Q85) it is neither shown nor offered — a tab that can only say "needs
    /// your Mac" is not a feature there.
    let needsMac: Bool
    /// This phone's own choice, never the Mac's: not adopted from `GET
    /// /features` and not pushed to it. Jude is a tab here and a separate app
    /// on the Mac (Gil, 2026-10-19: "on the ios its a tab … and on macos its
    /// two seperate apps"), so the Mac's `features.jude` — whether its own
    /// sidebar shows Jude — says nothing about whether this phone wants it,
    /// and adopting it is what kept the tab hidden. Its default may differ
    /// from the Mac's for the same reason.
    let perDevice: Bool
    /// Goes with Settings ▸ "Jewish features", whatever its own switch says.
    let jewish: Bool
    /// The tab's content. `AnyView` because the seven have nothing in common
    /// but being views, and the shell must not learn which is which.
    let make: () -> AnyView

    var id: String { name }

    init(name: String, label: String, icon: String, order: Int,
         pinned: Bool = false, defaultVisible: Bool = true,
         note: String? = nil, needsMac: Bool = false, perDevice: Bool = false, jewish: Bool = false,
         make: @escaping () -> AnyView) {
        self.name = name
        self.label = label
        self.icon = icon
        self.order = order
        self.pinned = pinned
        self.defaultVisible = defaultVisible
        self.note = note
        self.needsMac = needsMac
        self.perDevice = perDevice
        self.jewish = jewish
        self.make = make
    }
}

/// The list of features, and the only place that knows which ones exist.
/// Adding one is a folder under `Features/` and a line here.
enum FeatureRegistry {
    /// Every feature, in display order. `order` must match
    /// `assistant/features/<name>/feature.py` — it is the same surface.
    static let all: [Feature] = [
        Feature(name: "calendar", label: "MACalendar", icon: "calendar",
                order: 0, pinned: true,
                make: { AnyView(CalendarTabView()) }),
        Feature(name: "tasks", label: "MACTasks", icon: "checklist",
                order: 10, pinned: true,
                // drawn from its shipped description (T9: the hand-built screen retired)
                make: { AnyView(PlaygroundTabView(name: "tasks")) }),
        Feature(name: "coursework", label: "MACoursework", icon: "graduationcap",
                order: 20,
                // drawn from its shipped description (T9: the hand-built screen retired)
                make: { AnyView(PlaygroundTabView(name: "coursework")) }),
        // Studied offline from the phone's own copy of every set
        // (FlashcardStore); answers queue for the Mac like any write.
        Feature(name: "flashcards", label: "MACFlashcards",
                icon: "rectangle.on.rectangle.angled", order: 25,
                make: { AnyView(FlashcardsView()) }),
        Feature(name: "workout", label: "MACWorkout",
                icon: "figure.strengthtraining.traditional", order: 30,
                make: { AnyView(WorkoutView()) }),
        Feature(name: "timer", label: "MACTimer", icon: "timer",
                order: 40,
                // drawn from its shipped description (T9: the hand-built screen retired)
                make: { AnyView(PlaygroundTabView(name: "timer")) }),
        // Ranks on the phone itself (DEVQA Q90); the Mac only syncs.
        Feature(name: "ranker", label: "MACRanker", icon: "list.number",
                order: 45,
                make: { AnyView(RankerView()) }),
        Feature(name: "teach", label: "MACTeach", icon: "brain.head.profile",
                order: 50, needsMac: true,
                // drawn from its shipped description (T9: the hand-built screen retired)
                make: { AnyView(PlaygroundTabView(name: "teach")) }),
        Feature(name: "translate", label: "MACTranslate", icon: "character.book.closed",
                order: 55,
                make: { AnyView(TranslateView()) }),
        // A tab on the phone, ON by default with a Mac paired; on the Mac it
        // is a separate app, so its switch is this phone's alone (perDevice).
        // The tab says how to install Jude on the Mac if it isn't.
        // assistant/jude/ARCHITECTURE.md.
        Feature(name: "jude", label: "MACJude", icon: "books.vertical",
                order: 60,
                note: "Needs Jude on \(Hub.the); the tab says how.",
                needsMac: true, perDevice: true, jewish: true,
                make: { AnyView(JudeView()) }),
        // A conversation about your own data (T25), drawn from its shipped
        // description; the hub's model answers, so it needs the Mac.
        Feature(name: "ask", label: "MAChatbot", icon: "bubble.left.and.text.bubble.right",
                order: 65, needsMac: true,
                make: { AnyView(PlaygroundTabView(name: "ask")) }),
        // The admin's dashboard, or a person's own account page (DEVQA Q65).
        // A Settings switch like the others; hiding it hides no control —
        // Settings › Account reaches the same pages, sign-out included.
        Feature(name: "account", label: "MACAccount", icon: "person.crop.circle",
                order: 90,
                note: "Your account and sharing.",
                needsMac: true,
                make: { AnyView(AccountTabView()) }),
    ].sorted { $0.order < $1.order }

    /// Where a bounce-off lands, and the first tab on a fresh install. Pinned,
    /// so it is always there to land on.
    static let home = "calendar"

    static func get(_ name: String) -> Feature? {
        all.first { $0.name == name }
    }

    /// The ones Settings may offer a switch for.
    static var togglable: [Feature] {
        all.filter { !$0.pinned && !($0.needsMac && phoneOnly) }
    }

    /// "This phone only" — read where AppSettings keeps it.
    static var phoneOnly: Bool { UserDefaults.standard.bool(forKey: "phoneOnly") }
}

// MARK: - Which of them are switched on

/// The visibility map: the one piece of a feature that is shared state.
///
/// Read from a local cache and written locally FIRST, then pushed to the Mac.
/// Never awaited on the render path — the tab bar must draw with the Mac
/// asleep, which is the whole reason structure is declared in code.
@MainActor
final class FeatureVisibility: ObservableObject {
    static let shared = FeatureVisibility()

    /// name -> on/off. Only names this client knows are kept: a feature the Mac
    /// has and this build does not is not something the phone can draw.
    @Published private(set) var map: [String: Bool] = [:]

    /// The Mac's own sentence when it REFUSED a change (409 for a pinned
    /// feature). Surfaced in Settings rather than swallowed — a toggle that
    /// springs back with no explanation reads as a bug in the app.
    @Published var lastRefusal: String?

    private static let storeKey = "featureVisibility"
    private static let macColourKey = "macColour"
    /// `DEFAULT_MAC_COLOUR` in assistant/features/settings.py — the same amber.
    static let defaultMacColour = "#f59e0b"

    /// The colour of MAC in every tab's name (Gil, 2026-12-22: one colour for
    /// all, "can edit in settings"), as the Mac last said or as picked here.
    @Published private(set) var macColour: String =
        UserDefaults.standard.string(forKey: "macColour") ?? FeatureVisibility.defaultMacColour

    /// A colour picked here: at once on this phone, then on the Mac, queued
    /// when it is away. "" goes back to the default.
    func setMacColour(_ hex: String, api: APIClient) {
        let value = hex.lowercased()
        macColour = value.isEmpty ? Self.defaultMacColour : value
        UserDefaults.standard.set(macColour, forKey: Self.macColourKey)
        Task {
            do { try await api.setMacColour(value) } catch {
                LocalStore.shared.enqueue(method: "PATCH", path: "/features", body: ["colour": value])
            }
        }
    }

    private init() {
        var stored: [String: Bool] = [:]
        if let raw = UserDefaults.standard.dictionary(forKey: Self.storeKey) {
            for (name, value) in raw {
                if let on = value as? Bool { stored[name] = on }
            }
        }
        // Seed from the five `show*Tab` keys this replaced, once, so an
        // existing install keeps the setup it already had instead of silently
        // reverting to the defaults. Derived rather than listed: a second list
        // of names is the thing this file exists to stop.
        for feature in FeatureRegistry.all where stored[feature.name] == nil {
            if let legacy = UserDefaults.standard
                .object(forKey: Self.legacyKey(feature.name)) as? Bool {
                stored[feature.name] = legacy
            }
        }
        // A per-device feature's stored value may be one adopted from the
        // Mac before it was per-device (Jude, hidden by the Mac's own switch
        // for its sidebar): dropped once, so the phone's default applies and
        // the switch is the phone's from then on.
        for feature in FeatureRegistry.all where feature.perDevice {
            let key = "featurePerDevice." + feature.name
            if !UserDefaults.standard.bool(forKey: key) {
                stored.removeValue(forKey: feature.name)
                UserDefaults.standard.set(true, forKey: key)
            }
        }
        map = stored
        persist()
    }

    /// "coursework" -> "showCourseworkTab", the key AppSettings used to write.
    private static func legacyKey(_ name: String) -> String {
        "show" + name.prefix(1).uppercased() + name.dropFirst() + "Tab"
    }

    // -- reading ---------------------------------------------------------

    func isVisible(_ feature: Feature) -> Bool {
        if feature.needsMac && FeatureRegistry.phoneOnly { return false }
        if feature.jewish && UserDefaults.standard.object(forKey: AppSettings.jewishKey) as? Bool == false { return false }
        return feature.pinned || (map[feature.name] ?? feature.defaultVisible)
    }

    func isVisible(_ name: String) -> Bool {
        guard let feature = FeatureRegistry.get(name) else { return false }
        return isVisible(feature)
    }

    /// The tabs to draw, in order. Synchronous and offline by construction.
    var visible: [Feature] { FeatureRegistry.all.filter(isVisible) }

    // -- writing ---------------------------------------------------------

    /// Switch a feature on or off: locally first, then on the Mac.
    ///
    /// The local write is not conditional on the network — an unreachable Mac
    /// must not mean a toggle that does nothing. But it is not dropped on the
    /// floor either: it goes into the same offline queue every other write
    /// uses, and replays when the Mac is back. (Coursework's offline writes
    /// WERE dropped while its own comment claimed they were queued, which is
    /// why `CONVENTION.md` says a write that cannot go out is queued or fails
    /// loudly — never `try?` and a cache the next sync overwrites.)
    ///
    /// A REFUSAL is a different thing from an unreachable Mac: the Mac
    /// understood and said no, so the local change is rolled back and its
    /// sentence is shown.
    func set(_ feature: Feature, visible on: Bool, api: APIClient) {
        guard !feature.pinned else { return }
        let previous = map[feature.name]
        map[feature.name] = on
        persist()
        lastRefusal = nil
        if feature.perDevice { return }          // this phone's choice only
        Task { [weak self] in
            do {
                _ = try await api.setFeatureVisible(feature.name, on)
            } catch let error as APIError {
                if let sentence = error.serverSentence {
                    self?.map[feature.name] = previous
                    self?.persist()
                    self?.lastRefusal = sentence
                } else {
                    LocalStore.shared.enqueue(method: "PATCH",
                                              path: "/features/\(feature.name)",
                                              body: ["visible": on])
                }
            } catch {
                LocalStore.shared.enqueue(method: "PATCH",
                                          path: "/features/\(feature.name)",
                                          body: ["visible": on])
            }
        }
    }

    /// Pull the Mac's map. Anything but `visible` in the manifest is ignored —
    /// label, icon and order are declared in code on both sides, and a client
    /// that believed the server's copy could not draw a tab bar until it had
    /// answered.
    /// Merge the Mac's answer into the local map.
    ///
    /// EXPLICIT BEATS DEFAULT, in both directions, and that rule is the whole
    /// point of this function. Without it, adopting the Mac's `visible`
    /// wholesale meant a Mac that had never been asked about a feature — no
    /// `features:` block in its config.yaml, so `visible` was just
    /// `default_visible` — switched OFF a tab the user had switched on here.
    /// Jude was exactly that: on, on the phone; off, by default, on the Mac;
    /// off, after one refresh, with nothing to show the user why.
    ///
    /// So:
    /// - the Mac chose -> adopt it, it is the source of truth;
    /// - the Mac has no opinion but we do -> keep ours and PUSH IT UP, which
    ///   makes it explicit there and ends the disagreement permanently;
    /// - neither has an opinion -> leave it to the declared default.
    ///
    /// A name with a write still queued is skipped either way: the Mac has not
    /// seen that change yet, so its answer is stale by construction.
    func refresh(api: APIClient) async {
        guard let manifests = try? await api.features() else { return }
        let waiting = queuedNames
        var updated = map
        var toPush: [(Feature, Bool)] = []

        for manifest in manifests where !waiting.contains(manifest.name) {
            guard let feature = FeatureRegistry.get(manifest.name),
                  !feature.pinned, !feature.perDevice else { continue }
            if manifest.explicit {
                updated[manifest.name] = manifest.visible
            } else if let mine = map[manifest.name], mine != manifest.visible {
                toPush.append((feature, mine))
            }
        }

        if updated != map {
            map = updated
            persist()
        }
        // every manifest carries the same MAC colour; older Macs send none
        if let c = manifests.compactMap({ $0.colour }).first(where: { !$0.isEmpty }), c != macColour {
            macColour = c
            UserDefaults.standard.set(macColour, forKey: Self.macColourKey)
        }
        // Done after the local merge so the UI settles first; each PATCH makes
        // our value explicit on the Mac, so this happens once, not every poll.
        for (feature, on) in toPush {
            _ = try? await api.setFeatureVisible(feature.name, on)
        }
    }

    /// Features whose change is still sitting in the offline queue. The Mac's
    /// answer for those is STALE by definition — applying it would undo a
    /// switch the user flipped while the Mac was away, and it would come back
    /// on its own a second later when the queue flushed.
    private var queuedNames: Set<String> {
        Set(LocalStore.shared.allPending()
            .filter { $0.method == "PATCH" && $0.path.hasPrefix("/features/") }
            .map { String($0.path.dropFirst("/features/".count)) })
    }

    private func persist() {
        UserDefaults.standard.set(map, forKey: Self.storeKey)
    }
}

// MARK: - Which one is on screen

/// The selected tab, as a feature NAME.
///
/// Shared rather than private to the shell because features hand off to each
/// other: Search opens from the Calendar toolbar and can land on a task, and a
/// tapped reminder has to bring the calendar forward from wherever you were.
/// With an Int this was a magic number written at six call sites; the name is
/// the same token the API, the Mac's config and both clients already use.
@MainActor
final class FeatureRouter: ObservableObject {
    static let shared = FeatureRouter()

    @Published private(set) var selected: String = FeatureRegistry.home

    private init() {}

    func show(_ name: String) {
        guard FeatureRegistry.get(name) != nil || PlaygroundStore.shared.has(name) else { return }
        selected = name
    }

    /// Called by the shell when the selected feature has just been hidden.
    /// Generic on purpose: one rule for all seven, instead of a per-tab handler
    /// that Timer never got. A playground tab is shown while it exists.
    func bounceOffHidden(_ visibility: FeatureVisibility) {
        guard !visibility.isVisible(selected), !PlaygroundStore.shared.has(selected) else { return }
        selected = FeatureRegistry.home
    }

    /// A playground tab deleted (here or elsewhere) while it was on screen.
    func bounceOffMissing() {
        guard FeatureRegistry.get(selected) == nil, !PlaygroundStore.shared.has(selected) else { return }
        selected = FeatureRegistry.home
    }
}


// MARK: - The order of the tab bar

/// The order of the tab bar after Calendar and Tasks, which always come first (Gil, 2026-12-08:
/// "allow edit to put in order that i want here which effects the order in the app ... calendar
/// and todo tasks always first"). Kept on this phone, like its other display settings, as a
/// comma list of tab names; a tab not in it (new, or never moved) keeps its place in the default
/// order after the ones that are, Account last.
enum TabOrder {
    static let key = "tabOrder"

    static var saved: [String] {
        (UserDefaults.standard.string(forKey: key) ?? "").split(separator: ",").map(String.init)
    }

    static func save(_ names: [String]) {
        UserDefaults.standard.set(names.joined(separator: ","), forKey: key)
    }

    /// `items` in the saved order; the rest after them in the order they came, Account last.
    static func sorted<T>(_ items: [T], name: (T) -> String) -> [T] {
        let order = saved
        let byDefault = items.filter { name($0) != "account" } + items.filter { name($0) == "account" }
        return byDefault.enumerated().sorted { a, b in
            let ra = order.firstIndex(of: name(a.element)) ?? (order.count + a.offset)
            let rb = order.firstIndex(of: name(b.element)) ?? (order.count + b.offset)
            return ra != rb ? ra < rb : a.offset < b.offset
        }.map(\.element)
    }
}

// MARK: - Which tabs are on the bar

/// The tabs kept on the bar after Calendar and Tasks; the rest are one tap further, under More
/// (Gil, 2026-12-21, choosing it over the scrolling row: "tabs feel cluttered"). Kept on this phone,
/// like the order; the computer's sidebar keeps its own (`ui.front_tabs`), with the same default.
enum FrontTabs {
    static let key = "frontTabs"
    static let standard = "timer,ask"

    static func names(_ saved: String) -> [String] {
        saved.split(separator: ",").map(String.init)
    }

    static func toggled(_ name: String, in saved: String) -> String {
        let now = names(saved)
        return (now.contains(name) ? now.filter { $0 != name } : now + [name]).joined(separator: ",")
    }
}

/// A tab's name with its MAC in colour, one colour for every tab (Gil,
/// 2026-12-22). A name without MAC, or no colour, is plain.
struct MACName: View {
    let label: String
    let colour: String
    var size: CGFloat = 10
    /// how small it may get to stay on one line
    var shrink: CGFloat = 0.8

    var body: some View {
        Group {
            if label.hasPrefix("MAC"), let mac = Color(hex: colour) {
                Text("MAC").foregroundColor(mac).fontWeight(.semibold) + Text(String(label.dropFirst(3)))
            } else {
                Text(label)
            }
        }
        .font(.system(size: size))
        .lineLimit(1)
        .minimumScaleFactor(shrink)
        .accessibilityLabel(label)
    }
}
