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
    func get(_ name: String, languages: [String], api: APIClient) async {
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
        kept.append(Kept(name: name, languages: languages, bytes: bytes))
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

    /// [(section, [(passage number, text)])] of a kept work, in file order.
    private func sections(_ name: String, _ lang: String) -> [(String, [(String, String)])]? {
        guard let text = try? String(contentsOf: fileURL(name, lang), encoding: .utf8) else { return nil }
        var out: [(String, [(String, String)])] = []
        for line in text.split(separator: "\n", omittingEmptySubsequences: true) {
            guard line.hasPrefix("["), let close = line.firstIndex(of: "]") else { continue }
            let ref = line[line.index(after: line.startIndex)..<close]
            guard let space = ref.lastIndex(of: " ") else { continue }
            let loc = ref[ref.index(after: space)...]
            guard let colon = loc.firstIndex(of: ":") else { continue }
            let section = String(loc[..<colon])
            let n = String(loc[loc.index(after: colon)...])
            guard !section.isEmpty, section.allSatisfy(\.isNumber),
                  !n.isEmpty, n.allSatisfy({ $0.isNumber || $0 == ":" }) else { continue }
            var body = line[line.index(after: close)...]
            if body.first == " " { body = body.dropFirst() }
            if out.last?.0 != section { out.append((section, [])) }
            out[out.count - 1].1.append((n, String(body)))
        }
        return out
    }

    /// What a corpus text_pair shows today, from the kept files (the hub's
    /// `reading.today`, the same reading): nil unless every work it reads is
    /// kept in both its languages, or it waits on days marked done (those
    /// marks live on the hub).
    func today(block b: PlayValue, now: Date = Date()) -> PlayValue? {
        guard b["source"].string == "corpus", b["on_missed"].string != "wait" else { return nil }
        let left = b["left"].string, right = b["right"].string
        let works = [b["work"].string] + b["then"].array.map(\.string)
        var ls: [(String, String, [(String, String)])] = []
        var rs: [String: [String: [(String, String)]]] = [:]
        for w in works {
            guard let l = sections(w, left), let r = sections(w, right) else { return nil }
            ls += l.map { (w, $0.0, $0.1) }
            rs[w] = Dictionary(r, uniquingKeysWith: { a, _ in a })
        }
        let turnover = Int(b["turnover"].number ?? 6)
        let cal = Calendar.current
        let readingDay = cal.startOfDay(for: now.addingTimeInterval(-Double(turnover) * 3600))
        var start = readingDay
        if !b["start"].string.isEmpty {
            let f = DateFormatter()
            f.calendar = cal; f.locale = Locale(identifier: "en_US_POSIX"); f.dateFormat = "yyyy-MM-dd"
            if let d = f.date(from: b["start"].string) { start = cal.startOfDay(for: d) }
        }
        let day = max(0, cal.dateComponents([.day], from: start, to: readingDay).day ?? 0)
        let perDay = max(1, Int(b["per_day"].number ?? 1))
        let first = day * perDay
        let several = works.count > 1
        if first >= ls.count {
            return .obj(["items": .arr([]), "total": .num(Double(ls.count)), "index": .num(Double(ls.count)),
                         "finished": .boolean(true), "heading": .str("Finished: all \(ls.count) read.")])
        }
        let todays = Array(ls[first..<min(first + perDay, ls.count)])
        var items: [PlayValue] = []
        for (w, sec, passages) in todays {
            let other = Dictionary(rs[w]?[sec] ?? [], uniquingKeysWith: { a, _ in a })
            let pid = several ? "\(w)|\(sec)" : sec
            for (n, text) in passages {
                items.append(.obj(["id": .str("\(pid):\(n)"),
                                   "data": .obj([left: .str(text), right: .str(other[n] ?? "")])]))
            }
        }
        let (fw, fs, _) = todays[0], (lw, lsec, _) = todays[todays.count - 1]
        var whereText = several ? "\(fw) \(fs)" : fs
        if lw != fw || lsec != fs { whereText += "–" + (lw == fw ? lsec : "\(lw) \(lsec)") }
        let heading = several ? "\(whereText) (\(first + 1) of \(ls.count))" : "\(whereText) of \(ls.count)"
        return .obj(["items": .arr(items), "total": .num(Double(ls.count)), "index": .num(Double(first)),
                     "finished": .boolean(false), "heading": .str(heading)])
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
