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
    /// The reading's plan as (work, first, last): its `parts` when the reader
    /// built one, else `work` from `begin` and each of `then` whole (the hub's plan_parts).
    static func planParts(_ b: PlayValue) -> [(String, String, String)] {
        let parts = b["parts"].array
        if !parts.isEmpty {
            return parts.map { ($0["work"].string, $0["first"].string.trimmingCharacters(in: .whitespaces),
                                $0["last"].string.trimmingCharacters(in: .whitespaces)) }
        }
        return [(b["work"].string, b["begin"].string.trimmingCharacters(in: .whitespaces), "")]
            + b["then"].array.map { ($0.string, "", "") }
    }

    static func today(block b: PlayValue, now: Date, calendar cal: Calendar,
                      text: (String, String) -> String?) -> PlayValue? {
        guard b["source"].string == "corpus", b["on_missed"].string != "wait" else { return nil }
        let left = b["left"].string, right = b["right"].string
        let numbering = b["numbering"].string.isEmpty ? "chapter" : b["numbering"].string
        var ls: [(String, String, [(String, String)])] = []
        var rs: [String: [String: [(String, String)]]] = [:]
        // the plan's parts, each a book from a section to a section (the hub's reading.plan_parts)
        for (w, first, last) in planParts(b) {
            guard let l = text(w, left), let r = text(w, right) else { return nil }
            let secs = sections(l)
            func at(_ name: String) -> Int? { secs.firstIndex { name == $0.0 || name == label($0.0, numbering) } }
            let lo = first.isEmpty ? 0 : at(first)
            let hi = last.isEmpty ? secs.count - 1 : at(last)
            guard let lo, let hi else {
                let bad = (!first.isEmpty && at(first) == nil) ? first : last
                return .obj(["items": .arr([]), "total": .num(0), "index": .num(0),
                             "finished": .boolean(false),
                             "heading": .str("\(bad) is not a \(numbering == "daf" ? "daf" : "chapter") of \(w).")])
            }
            if !secs.isEmpty { ls += secs[lo...max(lo, hi)].map { (w, $0.0, $0.1) } }
            rs[w] = Dictionary(sections(r), uniquingKeysWith: { _, last in last })
        }
        let offset = 0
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
        let several = rs.count > 1                        // distinct books (the hub: len(rs) > 1)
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
