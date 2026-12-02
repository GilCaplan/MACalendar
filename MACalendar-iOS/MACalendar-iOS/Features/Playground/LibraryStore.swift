import Foundation
import SwiftUI

/// The books this phone keeps (Gil, 2026-12-02: "store on pc and pull what i
/// need from the phone"). The whole texts folder stays on the hub
/// (`GET /library`); the phone asks for a work by name, keeps its file per
/// language here, and gives it back when it is removed. A daily reading whose
/// works are all kept is drawn from these files, so it moves on to the next
/// chapter on a train exactly as it would at home.
@MainActor
final class LibraryStore: ObservableObject {
    static let shared = LibraryStore()

    struct Kept: Codable, Hashable, Identifiable {
        let name: String
        let languages: [String]
        let bytes: Int
        /// its Hebrew name, when the hub knows one (optional: older lists lack it)
        var he: String?
        var id: String { name }
    }

    @Published private(set) var kept: [Kept] = []
    @Published private(set) var fetching: Set<String> = []
    @Published var problem: String?

    private var folder: URL { LocalStore.shared.featureFolder("library") }
    private var listURL: URL { folder.appendingPathComponent("kept.json") }

    private init() {
        load()
        NotificationCenter.default.addObserver(forName: .localStoreUserChanged, object: nil, queue: .main) { _ in
            Task { @MainActor in LibraryStore.shared.load() }
        }
    }

    var totalBytes: Int { kept.reduce(0) { $0 + $1.bytes } }

    func has(_ name: String) -> Bool { kept.contains { $0.name == name } }

    /// A work's file name here: its name with anything that is not a letter,
    /// digit, space, comma or dash made safe, so no name becomes a path.
    private func fileURL(_ name: String, _ lang: String) -> URL {
        let safe = String(name.unicodeScalars.map {
            CharacterSet.alphanumerics.contains($0) || " ,-".unicodeScalars.contains($0) ? Character($0) : "_"
        })
        return folder.appendingPathComponent(lang, isDirectory: true).appendingPathComponent(safe + ".md")
    }

    private func load() {
        if let d = try? Data(contentsOf: listURL), let list = try? JSONDecoder().decode([Kept].self, from: d) {
            kept = list
        } else {
            kept = []
        }
    }

    private func persist() {
        if let d = try? JSONEncoder().encode(kept) { try? d.write(to: listURL, options: .atomic) }
    }

    /// Ask the hub for a work in each of its languages and keep it.
    func get(_ name: String, languages: [String], he: String? = nil, api: APIClient) async {
        guard !fetching.contains(name) else { return }
        fetching.insert(name)
        defer { fetching.remove(name) }
        problem = nil
        var bytes = 0
        for lang in languages {
            let path = "/library/\(lang)/" + (name.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? name)
            do {
                let data = try await api.request(path, timeout: 60)
                let url = fileURL(name, lang)
                try FileManager.default.createDirectory(at: url.deletingLastPathComponent(),
                                                        withIntermediateDirectories: true)
                try data.write(to: url, options: .atomic)
                bytes += data.count
            } catch {
                problem = "\(name) could not be fetched from \(Hub.the). Try again when it is reachable."
                return
            }
        }
        kept.removeAll { $0.name == name }
        kept.append(Kept(name: name, languages: languages, bytes: bytes, he: he))
        kept.sort { $0.name < $1.name }
        persist()
    }

    /// Give a work back: its files go; the hub still has it.
    func remove(_ name: String) {
        for k in kept where k.name == name {
            for lang in k.languages { try? FileManager.default.removeItem(at: fileURL(name, lang)) }
        }
        kept.removeAll { $0.name == name }
        persist()
    }

    // MARK: - a daily reading, drawn here

    /// What a corpus text_pair shows today, from the kept files: the hub's
    /// own reading (`ReadingDay`, held to `reading.py` by the parity check),
    /// nil unless every work it reads is kept in both its languages.
    func today(block b: PlayValue, now: Date = Date()) -> PlayValue? {
        ReadingDay.today(block: b, now: now, calendar: .current) { work, lang in
            try? String(contentsOf: self.fileURL(work, lang), encoding: .utf8)
        }
    }

    /// Every work the phone's tabs read (corpus text_pairs), for "Get the
    /// books your tabs read".
    func readByTabs() -> [(name: String, languages: [String])] {
        var out: [(String, [String])] = []
        for tab in PlaygroundStore.shared.tabs {
            for block in PlaygroundStore.shared.view(tab.name)["tab"]["blocks"].array
            where block["type"].string == "text_pair" && block["source"].string == "corpus" {
                let langs = [block["left"].string, block["right"].string]
                for w in [block["work"].string] + block["then"].array.map(\.string)
                where !w.isEmpty && !out.contains(where: { $0.0 == w }) {
                    out.append((w, langs))
                }
            }
        }
        return out
    }
}
