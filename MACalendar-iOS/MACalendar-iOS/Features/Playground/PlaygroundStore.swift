import Foundation
import SwiftUI

/// The phone's copy of every playground tab: the list, and per tab the last
/// view the server drew (`GET /tabs/<name>/view`: the description and what
/// each block reads), kept in this person's `playground/` folder so a tab
/// draws on a train exactly as it did at home.
///
/// Two kinds of description, one list (DECISION.md, "The end state"):
/// built-in tabs ship inside the app (`builtin/*.json` in the bundle: the
/// repo's `assistant/playground/builtin` folder, bundled as a folder reference
/// by `scripts/xcode_add.py --resources`, so a new description needs no
/// project edit; read
/// only while `useBuiltinDescriptions` is on) and the user's own tabs come
/// from `GET /tabs`. A write goes out through `api.mutate`, so with the Mac
/// away it waits in the same queue every other write uses; the view on screen
/// is changed here first, so the change shows at once.
@MainActor
final class PlaygroundStore: ObservableObject {
    static let shared = PlaygroundStore()

    @Published private(set) var tabs: [PlayTab] = []
    /// Not published: every tab used to redraw on a change to ANY tab's view —
    /// the whole app twice per counter tap (the tap, then its answer), so quick
    /// taps lagged (Gil, 2026-12-22: "counter in mactimer tab feels slow and
    /// buggy"). Each tab watches its own (`watch`), and only a real change moves it.
    private(set) var views: [String: PlayValue] = [:]

    /// One tab's view changed: what that tab, and only it, watches.
    final class TabWatch: ObservableObject { @Published fileprivate(set) var tick = 0 }
    private var watches: [String: TabWatch] = [:]
    func watch(_ name: String) -> TabWatch {
        if let w = watches[name] { return w }
        let w = TabWatch()
        watches[name] = w
        return w
    }

    /// A tab's view, changed: its watchers redraw, nobody else, and nobody when
    /// it is the same as before.
    private func put(_ name: String, _ v: PlayValue?) {
        guard views[name] != v else { return }
        views[name] = v
        watch(name).tick += 1
    }
    /// The server's own sentence when it refused something, shown on the tab.
    @Published var refusal: String?
    /// The refusal only says the server is away: gone when it answers (2026-12-26).
    private var refusedAway = false
    private func refuse(_ error: Error) {
        if case APIError.offline = error { refusedAway = true } else { refusedAway = false }
        refusal = (error as? APIError)?.serverSentence ?? error.localizedDescription
    }

    /// Built-in tabs drawn from their shipped descriptions instead of their
    /// hand-built screens. Off until a description matches its screen.
    static var useBuiltinDescriptions: Bool { UserDefaults.standard.bool(forKey: "playgroundBuiltins") }

    private var folder: URL { LocalStore.shared.featureFolder("playground") }
    private var listURL: URL { folder.appendingPathComponent("tabs.json") }
    private func viewURL(_ name: String) -> URL { folder.appendingPathComponent("view-\(name).json") }

    private init() {
        load()
        NotificationCenter.default.addObserver(forName: .localStoreUserChanged, object: nil, queue: .main) { _ in
            Task { @MainActor in PlaygroundStore.shared.load() }
        }
    }

    /// A built-in's shipped description, as it came in the bundle.
    @Published private(set) var shipped: [String: PlayValue] = [:]

    /// Built-in tabs whose hand-built screen is RETIRED (`catalog.RETIRED`):
    /// the tab bar draws the shipped description in its place, offline from
    /// the bundle, and no "(described)" twin is listed.
    static let retired: Set<String> = ["teach", "coursework", "timer", "tasks"]

    /// The mark a built-in's described tab carries beside the hand-built one
    /// (the Mac's `host.DESCRIBED`): "Tasks (described)", never in its place.
    static let described = "~described"

    /// The user's tabs as features, after the built-in ones (order 1000+);
    /// with the switch on, each shipped built-in's description too, as a
    /// second tab beside its hand-built screen.
    var features: [Feature] {
        tabs.filter(\.visible).map { t in
            Feature(name: t.builtin ? t.name + Self.described : t.name,
                    label: t.builtin ? "\(t.label) (described)" : t.label,
                    icon: t.icon, order: 1000 + t.order,
                    make: { AnyView(PlaygroundTabView(name: t.name)) })
        }
    }

    func has(_ name: String) -> Bool {
        let plain = name.hasSuffix(Self.described) ? String(name.dropLast(Self.described.count)) : name
        return tabs.contains { $0.name == plain && $0.builtin == name.hasSuffix(Self.described) && $0.visible }
    }

    /// The person's own tabs, hidden ones too: Settings ▸ Tabs lists a switch
    /// for each, so a new tab appears there by itself.
    var ownTabs: [PlayTab] { tabs.filter { !$0.builtin } }

    /// Show or hide one of the person's tabs: here at once (the phone's copy
    /// of the list), on the hub through the write queue, so it travels.
    func setVisible(_ name: String, _ on: Bool, api: APIClient) {
        guard let d = try? Data(contentsOf: listURL), let v = try? JSONDecoder().decode(PlayValue.self, from: d)
        else { return }
        let list = v.array.map { t -> PlayValue in
            guard t["name"].string == name, case .obj(var o) = t else { return t }
            o["visible"] = .boolean(on)
            return .obj(o)
        }
        save(.arr(list), to: listURL)
        load()
        FeatureRouter.shared.bounceOffMissing()
        let path = "/tabs/\(name.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? name)/visible"
        Task { await api.mutateOrTell(path, method: "PATCH", body: ["visible": on]) }
    }

    /// Turn the built-in tabs' descriptions on or off (Settings ▸ Tabs).
    func setUseBuiltinDescriptions(_ on: Bool) {
        if UserDefaults.standard.bool(forKey: "playgroundBuiltins") != on {
            UserDefaults.standard.set(on, forKey: "playgroundBuiltins")
        }
        load()
        FeatureRouter.shared.bounceOffMissing()
    }

    /// What a tab draws: the last view read, else (a built-in never read
    /// yet, say on a train) its shipped description with nothing read.
    func view(_ name: String) -> PlayValue {
        if let v = views[name] { return v }
        if let d = shipped[name] { return .obj(["tab": d, "data": .obj([:])]) }
        return .null
    }

    // MARK: - the phone's copy

    private func load() {
        let decoder = JSONDecoder()
        var list: [PlayTab] = []
        var bundled: [String: PlayValue] = [:]
        for url in (Bundle.main.urls(forResourcesWithExtension: "json", subdirectory: "builtin") ?? [])
            .sorted(by: { $0.lastPathComponent < $1.lastPathComponent }) {
            if let d = try? Data(contentsOf: url), let v = try? decoder.decode(PlayValue.self, from: d),
               let t = PlayTab(v, builtin: true) {
                // a retired built-in IS its description (its own tab, below); the
                // others show one beside their screen only with the switch on
                if Self.retired.contains(t.name) || Self.useBuiltinDescriptions { bundled[t.name] = v }
                if Self.useBuiltinDescriptions && !Self.retired.contains(t.name) { list.append(t) }
            }
        }
        shipped = bundled
        if let d = try? Data(contentsOf: listURL), let v = try? decoder.decode(PlayValue.self, from: d) {
            list += v.array.compactMap { PlayTab($0) }.filter { t in !list.contains { $0.name == t.name } }
        }
        tabs = list
        var cached: [String: PlayValue] = [:]
        // every view saved here, listed or not: MAChat and Translate are in no list, and
        // each read of the list wiped theirs (2026-12-26). A tab that is gone took its file along.
        for file in (try? FileManager.default.contentsOfDirectory(atPath: folder.path)) ?? []
        where file.hasPrefix("view-") && file.hasSuffix(".json") {
            if let d = try? Data(contentsOf: folder.appendingPathComponent(file)), let v = try? decoder.decode(PlayValue.self, from: d) {
                cached[String(file.dropFirst(5).dropLast(5))] = v
            }
        }
        for name in Set(views.keys).union(cached.keys) { put(name, cached[name]) }
    }

    private func save(_ value: PlayValue, to url: URL) {
        if let d = try? JSONEncoder().encode(value) { try? d.write(to: url, options: .atomic) }
    }

    // MARK: - from the server

    /// The list. An unreachable Mac or an unreadable answer removes nothing.
    func refresh(api: APIClient) async {
        guard let data = try? await api.request("/tabs"),
              let v = try? JSONDecoder().decode(PlayValue.self, from: data) else { return }
        let mine = v["tabs"]
        save(mine, to: listURL)
        let gone = Set(tabs.filter { !$0.builtin }.map(\.name)).subtracting(mine.array.map { $0["name"].string })
        for name in gone {
            try? FileManager.default.removeItem(at: viewURL(name))
            put(name, nil)
        }
        load()
        FeatureRouter.shared.bounceOffMissing()
    }

    /// False when it could not be read. An answer asked for before the last tap on
    /// a counter is old by then and would undo it on screen: dropped, and the tap
    /// reads the tab again itself (`rest`).
    @discardableResult
    func refreshView(_ name: String, api: APIClient) async -> Bool {
        let asked = taps[name, default: 0]
        let path = "/tabs/\(name.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? "")/view"
        guard let data = try? await api.request(path),
              let v = try? JSONDecoder().decode(PlayValue.self, from: data) else { return false }
        guard asked == taps[name, default: 0], unanswered[name, default: 0] == 0 else { return false }
        put(name, v)
        save(v, to: viewURL(name))
        if refusedAway { refusal = nil; refusedAway = false }
        await PlayFiles.keepCopies(view: v, api: api)       // a task's files, when every device keeps them
        return true
    }

    /// Taps on a tab's counters: how many ever, and how many the hub has not answered.
    private var taps: [String: Int] = [:]
    private var unanswered: [String: Int] = [:]

    /// The taps stopped: the tab is read once. It was read after EVERY tap, and each
    /// of those answers, already behind the next tap, moved the number back
    /// (Gil, 2026-12-21: "the counter is laggy when I press it").
    private func rest(_ tab: String, after tap: Int, api: APIClient) async {
        try? await Task.sleep(nanoseconds: 600_000_000)
        guard tap == taps[tab, default: 0], unanswered[tab, default: 0] == 0 else { return }
        await refreshView(tab, api: api)
    }

    // MARK: - acting

    /// One of the five named actions. Shown here at once, then sent; queued
    /// while the Mac is away; a refusal is said and the view read again.
    func act(tab: String, action: String, values: [String: Any] = [:], rowId: String? = nil, recordSet: String = "",
             api: APIClient) async {
        if action == "counter.add" || action == "counter.subtract", let rowId, !rowId.isEmpty {
            tap(tab: tab, rowId: rowId, by: action == "counter.add" ? 1 : -1, api: api)
            return
        }
        guard let req = PlayAction.request(tab: tab, action: action, values: values, rowId: rowId,
                                           recordSet: recordSet) else { return }
        if refusal != nil { refusal = nil }
        // a new item is drawn at once under a local name, so the answer can find it again
        let local = Self.madeBy[action] == nil ? "" : UUID().uuidString
        applyLocally(tab: tab, action: action, values: values, rowId: rowId, recordSet: recordSet, local: local)
        do {
            let answer = try await api.mutate(req.path, method: req.method, body: req.body)
            if !local.isEmpty {
                // answered: the item takes its id, so its tick and menu work before the
                // view is read again (which cannot happen while the Mac stands in for the
                // hub: the tabs are the hub's). Queued: it says it is waiting.
                let id = answer.flatMap { try? JSONDecoder().decode(PlayValue.self, from: $0) }?["id"].string ?? ""
                settle(tab: tab, local: local, id: id, queued: answer == nil)
            }
            // Surprise me on an empty list: its words, or the button looks broken
            if action == "todo.surprise", let answer, let said = try? JSONDecoder().decode(PlayValue.self, from: answer),
               said["todo"]["title"].string.isEmpty {
                refusal = said["message"].string.isEmpty ? nil : said["message"].string
            }
        } catch {
            refuse(error)
            // refused (or cancelled): nothing will make it, so it is not left looking made
            if !local.isEmpty { settle(tab: tab, local: local, id: nil, queued: false) }
        }
        await refreshView(tab, api: api)
    }

    // MARK: - a counter's taps, on this phone first

    /// Each counter's taps as this phone sees them (`CounterLive`).
    private var lives: [String: CounterLive] = [:]
    func live(_ rowId: String) -> CounterLive {
        if let l = lives[rowId] { return l }
        let l = CounterLive()
        lives[rowId] = l
        return l
    }

    /// A + or -. Counted HERE, on the card alone, and sent behind it one press
    /// at a time; the tab's copy changes once, when the run is over. Each tap
    /// used to change the whole tab's copy (every card redrawn), went out beside
    /// the taps still in flight, and its answer was then guessed old or new
    /// (Gil, 2026-12-22: "work on the phone smoothly and send updates to pc
    /// rather than send to pc and wait for it to come back").
    func tap(tab: String, rowId: String, by d: Double, api: APIClient) {
        if refusal != nil { refusal = nil }
        let l = live(rowId)
        l.pending += d
        l.unsent.append((d, APIClient.stamp()))
        taps[tab, default: 0] += 1
        unanswered[tab, default: 0] += 1
        if !l.sending { Task { await send(tab: tab, rowId: rowId, l, api: api) } }
    }

    private func send(tab: String, rowId: String, _ l: CounterLive, api: APIClient) async {
        l.sending = true
        while !l.unsent.isEmpty {
            let (d, at) = l.unsent.removeFirst()
            let body: [String: Any] = ["delta": Int(d), "pressed_at": at]
            do {
                if let answer = try await api.mutate("/counters/\(rowId)/press", method: "POST", body: body),
                   let said = try? JSONDecoder().decode(PlayValue.self, from: answer) {
                    l.answered(said, by: d)              // one change on the card: the same figure, now the hub's
                } else {
                    // waiting in the offline queue: it stays on the tab's copy, as made here
                    l.pending -= d
                    applyLocally(tab: tab, action: d > 0 ? "counter.add" : "counter.subtract", values: [:], rowId: rowId)
                }
            } catch {
                // refused or cancelled: not counted, so it comes off the card again
                l.pending -= d
                if !APIClient.isCancellation(error) {
                    refuse(error)
                }
            }
            unanswered[tab, default: 0] -= 1
        }
        l.sending = false
        // the run is over: the hub's last word goes into the tab's copy, once
        if let said = l.heard {
            settleCounter(tab: tab, rowId: rowId, answer: said)
            l.heard = nil
        }
        if unanswered[tab, default: 0] == 0 { await rest(tab, after: taps[tab, default: 0], api: api) }
    }

    /// A tap's answer on every card of that counter (the tab may not be
    /// readable again: the tabs are the hub's, a press reaches its stand-in).
    private func settleCounter(tab: String, rowId: String, answer: PlayValue) {
        guard var view = views[tab]?.object else { return }
        var data = (view["data"] ?? .null).object
        for (i, b) in (view["tab"] ?? .null)["blocks"].array.enumerated()
        where b["type"].string == "cards" && b["source"].string == "counters" {
            let key = b["id"].string.isEmpty ? String(i) : b["id"].string
            guard var block = data[key]?.object else { continue }
            block["items"] = .arr((block["items"] ?? .null).array.map {
                $0["id"].string == rowId ? PlayCounter.heard($0, answer: answer) : $0
            })
            data[key] = .obj(block)
        }
        view["data"] = .obj(data)
        put(tab, .obj(view))      // an answer behind the taps changes nothing: no redraw
    }

    /// A new item's answer, on the cached view: its id from the server (`id`),
    /// "waiting to send" (`queued`), or gone (`id` nil: refused).
    func settle(tab: String, local: String, id: String?, queued: Bool) {
        guard var view = views[tab] else { return }
        var data = view["data"].object
        for (key, block) in data {
            guard block["items"].array.contains(where: { $0["local"].string == local }) else { continue }
            var b = block.object
            b["items"] = .arr(block["items"].array.compactMap { it in
                guard it["local"].string == local else { return it }
                guard let id else { return nil }
                var o = it.object
                if !id.isEmpty { o["id"] = .str(id); o["local"] = nil; o["queued"] = nil }
                else if queued { o["queued"] = .boolean(true) }
                return .obj(o)
            })
            data[key] = .obj(b)
        }
        var o = view.object
        o["data"] = .obj(data)
        view = .obj(o)
        put(tab, view)
    }

    /// A new to-do as its cards show it, from the Add task form's own choices
    /// (the same checks `PlayAction.request` sends): its tags, priority, due
    /// day and count, so the row reads right before the server's copy arrives.
    static func madeItem(_ action: String, title: String, values: [String: Any], local: String) -> PlayValue {
        var o: [String: PlayValue] = ["id": .str(""), "title": .str(title), "local": .str(local), "whose": .str("Mine")]
        guard action == "todo.create",
              let body = PlayAction.request(tab: "", action: action, values: values, rowId: nil)?.body else {
            return .obj(o)
        }
        o["list"] = .str(body["list_name"] as? String ?? "today")
        o["priority"] = .str(body["priority"] as? String ?? "none")
        o["due_date"] = .str(body["due_date"] as? String ?? "")
        o["quantity"] = .num(Double(body["quantity"] as? Int ?? 1))
        o["tags"] = .str((body["tags"] as? [String] ?? []).joined(separator: PlayCards.join))
        return .obj(o)
    }

    /// an app item's create, and the source whose cards show it at once
    static let madeBy: [String: String] = ["todo.create": "todos", "timer.create": "timers",
                                           "counter.create": "counters", "course.create": "courses",
                                           "assignment.create": "assignments"]
    /// ticks that take an item off the open list its cards show
    static let goneWhenTicked: Set<String> = ["assignment.toggle", "todo.toggle"]

    /// answers queued while the Mac is away (the old Teach and Flashcards
    /// screens kept them on a train): the user's own labels and grades
    static let queuedWhenAway: Set<String> = ["label.record", "flashcard.review"]

    /// A named action whose ANSWER a block draws (a preview, what an apply
    /// made). It needs the Mac: away, the reason is said and nil returned.
    func ask(tab: String, action: String, values: [String: Any] = [:], rowId: String? = nil,
             recordSet: String = "", reload: Bool = false, api: APIClient) async -> PlayValue? {
        // a task's files: a file picked on this phone, or this phone's copy (PlayFiles), not a JSON body
        if action == "attachment.add" || action == "attachment.open" {
            if refusal != nil { refusal = nil }
            do {
                if action == "attachment.add", let file = values["file"] as? URL {
                    try await PlayFiles.upload(api: api, todo: rowId ?? "", file: file)
                    return .obj([:])
                }
                if action == "attachment.open", let entry = values["file"] as? PlayValue {
                    let url = try await PlayFiles.open(api: api, rowId: rowId ?? "", entry: entry,
                                                       copies: values["copies"] as? String ?? "")
                    return .obj(["open_path": .str(url.path)])
                }
            } catch {
                refuse(error)
            }
            return nil
        }
        // a drop block's files: one multipart upload through the action's fixed route (PlayUploads)
        if PlayUploads.routes[action] != nil {
            if refusal != nil { refusal = nil }
            do {
                let got = try await PlayUploads.send(api: api, action: action,
                                                     files: values["files"] as? [(String, Data)] ?? [],
                                                     parts: values["parts"] as? PlayValue ?? .null)
                if reload { await refreshView(tab, api: api) }
                return got
            } catch {
                refuse(error)
                return nil
            }
        }
        guard let req = PlayAction.request(tab: tab, action: action, values: values, rowId: rowId,
                                           recordSet: recordSet) else { return nil }
        if refusal != nil { refusal = nil }
        do {
            // An answer worth keeping on a train (a label, a grade) waits in the
            // offline queue like any write; the block moves on with an empty answer.
            if Self.queuedWhenAway.contains(action) {
                guard let data = try await api.mutate(req.path, method: req.method, body: req.body) else {
                    return .obj(["queued": .boolean(true)])
                }
                return (try? JSONDecoder().decode(PlayValue.self, from: data)) ?? .obj([:])
            }
            // a request that runs the model is given its minute by APIClient.modelWait
            let data = try await api.request(req.path, method: req.method, body: req.body)
            if reload { await refreshView(tab, api: api) }
            return try? JSONDecoder().decode(PlayValue.self, from: data)
        } catch {
            refuse(error)
            return nil
        }
    }

    /// The change, on the cached view: a record added, changed or removed in
    /// every list of this tab's own records, a to-do ticked.
    private func applyLocally(tab: String, action: String, values: [String: Any], rowId: String?,
                              recordSet: String = "", local: String = "") {
        guard var view = views[tab] else { return }
        var data = view["data"].object
        let blocks = view["tab"]["blocks"].array
        for (i, b) in blocks.enumerated() where b["type"].string == "cards" {
            let key = b["id"].string.isEmpty ? String(i) : b["id"].string
            guard var block = data[key]?.object else { continue }
            // made away from the Mac: shown at once, with no id (so no buttons) until it answers
            if let source = Self.madeBy[action], b["source"].string == source, !b["archived"].bool {
                let title = "\(values["title"] ?? "")".trimmingCharacters(in: .whitespaces)
                let made = Self.madeItem(action, title: title, values: values, local: local)
                // only on the list it was added to (Today or General), not every list of to-dos
                let list = b["match"]["list"].string
                if !title.isEmpty && (list.isEmpty || made["list"].isNull || made["list"].string == list) {
                    block["items"] = .arr([made] + (block["items"]?.array ?? []))
                    data[key] = .obj(block)
                }
                continue
            }
            if PlayAction.deleteRoutes[action] != nil || Self.goneWhenTicked.contains(action) {
                // a named delete, or a tick that takes an item off an open list: the card goes at once
                block["items"] = .arr((block["items"]?.array ?? []).filter { $0["id"].string != rowId })
                data[key] = .obj(block)
                continue
            }
            block["items"] = .arr((block["items"]?.array ?? []).map { it in
                guard it["id"].string == rowId else { return it }
                var o = it.object
                switch action {
                case "counter.add", "counter.subtract":
                    return PlayCounter.tapped(it, by: action == "counter.add" ? 1 : -1)
                case "timer.toggle":
                    // what has run so far is folded in, so the clock neither jumps nor resets
                    let now = Date().timeIntervalSince1970
                    if it["running"].bool {
                        let ran = max(0, now - (it["as_of"].number ?? now))
                        for k in ["today_seconds", "total_seconds"] { o[k] = .num((it[k].number ?? 0) + ran) }
                    }
                    o["running"] = .boolean(!it["running"].bool)
                    o["as_of"] = .num(now)
                default: break
                }
                return .obj(o)
            })
            data[key] = .obj(block)
        }
        for (i, b) in blocks.enumerated() where b["type"].string == "list" && b["set"].string == recordSet {
            let key = b["id"].string.isEmpty ? String(i) : b["id"].string
            var items = data[key]?["items"].array ?? []
            let source = b["source"].string.isEmpty ? "rows" : b["source"].string
            switch (action, source) {
            case ("rows.add", "rows"):
                let fields = (try? JSONSerialization.data(withJSONObject: values))
                    .flatMap { try? JSONDecoder().decode(PlayValue.self, from: $0) } ?? .obj([:])
                items.append(.obj(["id": .str(""), "data": fields]))   // no id until the Mac answers
            case ("rows.delete", "rows"):
                items.removeAll { $0["id"].string == rowId }
            case ("todo.toggle", "todos"):
                items = items.map { it in
                    guard it["id"].string == rowId else { return it }
                    var o = it.object
                    o["completed"] = .boolean(!it["completed"].bool)
                    return .obj(o)
                }
            default: continue
            }
            data[key] = .obj(["items": .arr(items)])
        }
        var o = view.object
        o["data"] = .obj(data)
        view = .obj(o)
        put(tab, view)
    }
}

/// One counter's taps on this phone. What the card shows is the tab's copy,
/// then the hub's last answer during a run (`heard`), then the taps not yet
/// answered (`pending`): so a tap moves the number at once, an answer changes
/// nothing you can see, and only this card redraws while you tap.
@MainActor
final class CounterLive: ObservableObject {
    @Published var pending: Double = 0
    @Published var heard: PlayValue?
    var unsent: [(Double, String)] = []
    var sending = false

    /// The hub answered one press: its figure in, that press out of `pending`.
    func answered(_ said: PlayValue, by d: Double) {
        heard = said
        pending -= d
    }

    func shown(_ card: PlayValue) -> PlayValue {
        let base = heard.map { PlayCounter.heard(card, answer: $0) } ?? card
        return pending == 0 ? base : PlayCounter.tapped(base, by: pending)
    }
}
