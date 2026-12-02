import Foundation

/// The hub's `playground/reading.py` on the phone: which sections of a
/// corpus reading belong to a day. Foundation only, so the Mac can compile
/// it alone and hold it to the hub's answers on the same cases
/// (`scripts/reading_parity.py`). Change one, change both.
enum ReadingDay {
    /// [(section, [(passage number, text)])] in the text's order. A line is
    /// `[<work> <section>:<n>] text`, or `[<work> <n>] text` for a work
    /// numbered by passage alone (each passage then its own section).
    static func sections(_ text: String) -> [(String, [(String, String)])] {
        var out: [(String, [(String, String)])] = []
        for line in text.split(separator: "\n", omittingEmptySubsequences: true) {
            guard line.hasPrefix("["), let close = line.firstIndex(of: "]") else { continue }
            let ref = line[line.index(after: line.startIndex)..<close]
            guard let space = ref.lastIndex(of: " ") else { continue }
            let loc = ref[ref.index(after: space)...]
            let section: String, n: String
            if let colon = loc.firstIndex(of: ":") {
                section = String(loc[..<colon])
                n = String(loc[loc.index(after: colon)...])
            } else {
                section = String(loc)
                n = "1"
            }
            guard !section.isEmpty, section.allSatisfy({ $0.isASCII && $0.isNumber }),
                  !n.isEmpty, n.allSatisfy({ ($0.isASCII && $0.isNumber) || $0 == ":" }),
                  ref[..<space].count > 0 else { continue }
            var body = line[line.index(after: close)...]
            if body.first == " " { body = body.dropFirst() }
            if out.last?.0 != section { out.append((section, [])) }
            out[out.count - 1].1.append((n, String(body)))
        }
        return out
    }

    /// A section as a reader names it: a chapter by its number; with
    /// numbering "daf", a Talmud tractate's amud (3 is 2a).
    static func label(_ section: String, _ numbering: String) -> String {
        guard numbering == "daf", let k = Int(section) else { return section }
        return "\((k + 1) / 2)\(k % 2 == 1 ? "a" : "b")"
    }

    /// What the reading shows on `now`'s reading day: the hub's `today()`.
    /// `text(work, language)` gives a work's file, nil when this phone does
    /// not keep it (then nil: the hub's copy is drawn instead). Nil too for
    /// a reading that waits on days marked done (the marks live on the hub).
    static func today(block b: PlayValue, now: Date, calendar cal: Calendar,
                      text: (String, String) -> String?) -> PlayValue? {
        guard b["source"].string == "corpus", b["on_missed"].string != "wait" else { return nil }
        let left = b["left"].string, right = b["right"].string
        let works = [b["work"].string] + b["then"].array.map(\.string)
        let numbering = b["numbering"].string.isEmpty ? "chapter" : b["numbering"].string
        var ls: [(String, String, [(String, String)])] = []
        var rs: [String: [String: [(String, String)]]] = [:]
        for w in works {
            guard let l = text(w, left), let r = text(w, right) else { return nil }
            ls += sections(l).map { (w, $0.0, $0.1) }
            rs[w] = Dictionary(sections(r), uniquingKeysWith: { _, last in last })
        }
        var offset = 0
        let begin = b["begin"].string.trimmingCharacters(in: .whitespaces)
        if !begin.isEmpty {
            guard let i = ls.firstIndex(where: { $0.0 == works[0] && (begin == $0.1 || begin == label($0.1, numbering)) })
            else {
                return .obj(["items": .arr([]), "total": .num(Double(ls.count)), "index": .num(0),
                             "finished": .boolean(false),
                             "heading": .str("\(begin) is not a \(numbering == "daf" ? "daf" : "chapter") of \(works[0]).")])
            }
            offset = i
        }
        let turnover = Int(b["turnover"].number ?? 6)
        let readingDay = cal.startOfDay(for: now.addingTimeInterval(-Double(turnover) * 3600))
        var start = readingDay
        if !b["start"].string.isEmpty {
            let f = DateFormatter()
            f.calendar = cal; f.timeZone = cal.timeZone
            f.locale = Locale(identifier: "en_US_POSIX"); f.dateFormat = "yyyy-MM-dd"
            if let d = f.date(from: b["start"].string) { start = cal.startOfDay(for: d) }
        }
        let day = cal.dateComponents([.day], from: start, to: readingDay).day ?? 0
        if day < 0 {                                    // before the reading begins: say when
            let f = DateFormatter()
            f.calendar = cal; f.timeZone = cal.timeZone
            f.locale = Locale(identifier: "en_US_POSIX"); f.dateFormat = "EEEE dd MMMM"
            return .obj(["items": .arr([]), "total": .num(Double(ls.count)), "index": .num(0),
                         "finished": .boolean(false), "before_start": .boolean(true),
                         "heading": .str("Starts \(f.string(from: start)).")])
        }
        let perDay = max(1, Int(b["per_day"].number ?? 1))
        let first = offset + day * perDay
        let several = works.count > 1
        if first >= ls.count {
            return .obj(["items": .arr([]), "total": .num(Double(ls.count)), "index": .num(Double(ls.count)),
                         "finished": .boolean(true), "heading": .str("Finished: all \(ls.count) read.")])
        }
        let todays = Array(ls[first..<min(first + perDay, ls.count)])
        var items: [PlayValue] = []
        for (w, sec, passages) in todays {
            let other = Dictionary(rs[w]?[sec] ?? [], uniquingKeysWith: { _, last in last })
            let pid = several ? "\(w)|\(sec)" : sec
            for (n, t) in passages {
                items.append(.obj(["id": .str("\(pid):\(n)"),
                                   "data": .obj([left: .str(t), right: .str(other[n] ?? "")])]))
            }
        }
        let (fw, fs, _) = todays[0]
        let (lw, lsec, _) = todays[todays.count - 1]
        let fl = label(fs, numbering), ll = label(lsec, numbering)
        var whereText = several ? "\(fw) \(fl)" : fl
        if lw != fw || lsec != fs { whereText += "–" + (lw == fw ? ll : "\(lw) \(ll)") }
        let heading = several ? "\(whereText) (\(first + 1) of \(ls.count))" : "\(whereText) of \(ls.count)"
        return .obj(["items": .arr(items), "total": .num(Double(ls.count)), "index": .num(Double(first)),
                     "finished": .boolean(false), "heading": .str(heading)])
    }
}
