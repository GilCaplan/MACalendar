import Foundation
import SwiftUI

/// The phone's copy of every playground tab: the list, and per tab the last
/// view the server drew (`GET /tabs/<name>/view`: the description and what
/// each block reads), kept in this person's `playground/` folder so a tab
/// draws on a train exactly as it did at home.
///
/// Two kinds of description, one list (DECISION.md, "The end state"):
/// built-in tabs ship inside the app (`Playground/*.json` in the bundle, read
/// only while `useBuiltinDescriptions` is on) and the user's own tabs come
/// from `GET /tabs`. A write goes out through `api.mutate`, so with the Mac
/// away it waits in the same queue every other write uses; the view on screen
/// is changed here first, so the change shows at once.
@MainActor
final class PlaygroundStore: ObservableObject {
    static let shared = PlaygroundStore()

    @Published private(set) var tabs: [PlayTab] = []
    @Published private(set) var views: [String: PlayValue] = [:]
    /// The server's own sentence when it refused something, shown on the tab.
    @Published var refusal: String?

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

    /// The user's tabs as features, after the built-in ones (order 1000+).
    var features: [Feature] {
        tabs.filter { !$0.builtin }.map { t in
            Feature(name: t.name, label: t.label, icon: t.icon, order: 1000 + t.order,
                    make: { AnyView(PlaygroundTabView(name: t.name)) })
        }
    }

    func has(_ name: String) -> Bool { tabs.contains { $0.name == name } }

    // MARK: - the phone's copy

    private func load() {
        let decoder = JSONDecoder()
        var list: [PlayTab] = []
        if Self.useBuiltinDescriptions {
            for url in (Bundle.main.urls(forResourcesWithExtension: "json", subdirectory: "Playground") ?? [])
                .sorted(by: { $0.lastPathComponent < $1.lastPathComponent }) {
                if let d = try? Data(contentsOf: url), let v = try? decoder.decode(PlayValue.self, from: d),
                   let t = PlayTab(v, builtin: true) { list.append(t) }
            }
        }
        if let d = try? Data(contentsOf: listURL), let v = try? decoder.decode(PlayValue.self, from: d) {
            list += v.array.compactMap { PlayTab($0) }.filter { t in !list.contains { $0.name == t.name } }
        }
        tabs = list
        var cached: [String: PlayValue] = [:]
        for t in list {
            if let d = try? Data(contentsOf: viewURL(t.name)), let v = try? decoder.decode(PlayValue.self, from: d) {
                cached[t.name] = v
            }
        }
        views = cached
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
            views[name] = nil
        }
        load()
        FeatureRouter.shared.bounceOffMissing()
    }

    func refreshView(_ name: String, api: APIClient) async {
        let path = "/tabs/\(name.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? "")/view"
        guard let data = try? await api.request(path),
              let v = try? JSONDecoder().decode(PlayValue.self, from: data) else { return }
        views[name] = v
        save(v, to: viewURL(name))
    }

    // MARK: - acting

    /// One of the five named actions. Shown here at once, then sent; queued
    /// while the Mac is away; a refusal is said and the view read again.
    func act(tab: String, action: String, values: [String: Any] = [:], rowId: String? = nil,
             api: APIClient) async {
        guard let req = PlayAction.request(tab: tab, action: action, values: values, rowId: rowId) else { return }
        refusal = nil
        applyLocally(tab: tab, action: action, values: values, rowId: rowId)
        do {
            _ = try await api.mutate(req.path, method: req.method, body: req.body)
        } catch {
            refusal = (error as? APIError)?.serverSentence ?? error.localizedDescription
        }
        await refreshView(tab, api: api)
    }

    /// The change, on the cached view: a record added, changed or removed in
    /// every list of this tab's own records, a to-do ticked.
    private func applyLocally(tab: String, action: String, values: [String: Any], rowId: String?) {
        guard var view = views[tab] else { return }
        var data = view["data"].object
        let blocks = view["tab"]["blocks"].array
        for (i, b) in blocks.enumerated() where b["type"].string == "list" {
            let key = b["id"].string.isEmpty ? String(i) : b["id"].string
            var items = data[key]?["items"].array ?? []
            let source = b["source"].string.isEmpty ? "rows" : b["source"].string
            switch (action, source) {
            case ("rows.add", "rows"):
                let fields = (try? JSONSerialization.data(withJSONObject: values))
                    .flatMap { try? JSONDecoder().decode(PlayValue.self, from: $0) } ?? .object([:])
                items.append(.object(["id": .string(""), "data": fields]))   // no id until the Mac answers
            case ("rows.delete", "rows"):
                items.removeAll { $0["id"].string == rowId }
            case ("todo.toggle", "todos"):
                items = items.map { it in
                    guard it["id"].string == rowId else { return it }
                    var o = it.object
                    o["completed"] = .bool(!it["completed"].bool)
                    return .object(o)
                }
            default: continue
            }
            data[key] = .object(["items": .array(items)])
        }
        var o = view.object
        o["data"] = .object(data)
        view = .object(o)
        views[tab] = view
    }
}
