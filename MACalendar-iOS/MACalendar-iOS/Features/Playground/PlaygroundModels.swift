import Foundation

// The tab playground on the phone (T9c; assistant/playground/DECISION.md).
// A tab is DATA: a description naming blocks, sources and actions from fixed
// lists, checked by the server (`playground/spec.py`). The phone only draws
// what it is handed and never runs anything in it.

/// Any JSON value, kept as it came, so a description and the data the server
/// resolved for it can be cached as they are and read back offline.
enum PlayValue: Codable, Hashable {
    case null
    case boolean(Bool)
    case num(Double)
    case str(String)
    case arr([PlayValue])
    case obj([String: PlayValue])

    init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if c.decodeNil() { self = .null }
        else if let b = try? c.decode(Bool.self) { self = .boolean(b) }
        else if let n = try? c.decode(Double.self) { self = .num(n) }
        else if let s = try? c.decode(String.self) { self = .str(s) }
        else if let a = try? c.decode([PlayValue].self) { self = .arr(a) }
        else { self = .obj(try c.decode([String: PlayValue].self)) }
    }

    func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        switch self {
        case .null: try c.encodeNil()
        case .boolean(let b): try c.encode(b)
        case .num(let n): try c.encode(n)
        case .str(let s): try c.encode(s)
        case .arr(let a): try c.encode(a)
        case .obj(let o): try c.encode(o)
        }
    }

    subscript(_ key: String) -> PlayValue { if case .obj(let o) = self { return o[key] ?? .null }; return .null }

    var string: String {
        switch self {
        case .str(let s): return s
        case .num(let n): return n == n.rounded() && abs(n) < 1e15 ? String(Int(n)) : String(n)
        case .boolean(let b): return b ? "true" : "false"
        default: return ""
        }
    }
    var bool: Bool { if case .boolean(let b) = self { return b }; return false }
    var number: Double? { if case .num(let n) = self { return n }; return nil }
    var array: [PlayValue] { if case .arr(let a) = self { return a }; return [] }
    var object: [String: PlayValue] { if case .obj(let o) = self { return o }; return [:] }
    var isNull: Bool { if case .null = self { return true }; return false }

    /// For a request body.
    var any: Any {
        switch self {
        case .null: return NSNull()
        case .boolean(let b): return b
        case .num(let n): return n == n.rounded() && abs(n) < 1e15 ? Int(n) as Any : n
        case .str(let s): return s
        case .arr(let a): return a.map(\.any)
        case .obj(let o): return o.mapValues(\.any)
        }
    }
}

/// A counter's card after a + or - tap, count and money together.
enum PlayCounter {
    /// what a tap moves on the card, and what the press's answer says of each
    static let counts = ["count", "today_count", "total_count"]

    /// At once, before the hub answers: the counts by `d`, the money by the
    /// counter's price. A minus takes back the last plus at what THAT was
    /// worth, which only the hub knows after a price change: `heard` puts
    /// its figure in.
    static func tapped(_ card: PlayValue, by d: Double) -> PlayValue {
        var o = card.object
        for k in counts { o[k] = .num((card[k].number ?? 0) + d) }
        if let price = card["settings"]["price_per_unit"].number {
            o["payout"] = .num((((card["payout"].number ?? 0) + d * price) * 100).rounded() / 100)
        }
        return .obj(o)
    }

    /// The press's own answer (`POST /counters/<id>/press`) on the card: the
    /// hub's exact counts and money. The phone sends one press at a time and
    /// keeps what is still unsent apart (`CounterLive`), so an answer is never
    /// behind the card it is put on.
    static func heard(_ card: PlayValue, answer: PlayValue) -> PlayValue {
        var o = card.object
        for k in counts + ["payout"] where answer[k].number != nil { o[k] = answer[k] }
        return .obj(o)
    }
}

/// One tab, as the tab bar needs it.
struct PlayTab: Identifiable, Hashable {
    let name: String
    let label: String
    let icon: String
    let order: Int
    let builtin: Bool
    /// Switched on in Settings ▸ Tabs (the hub's `features:` map, `tab:<name>`).
    let visible: Bool
    var id: String { name }

    init?(_ d: PlayValue, builtin: Bool = false) {
        let name = d["name"].string
        guard !name.isEmpty else { return nil }
        self.name = name
        self.label = d["label"].string.isEmpty ? name : d["label"].string
        self.icon = d["icon"].string.isEmpty ? "square.grid.2x2" : d["icon"].string
        self.order = Int(d["order"].number ?? 900)
        self.builtin = builtin
        if case .boolean(let on) = d["visible"] { self.visible = on } else { self.visible = true }
    }
}

/// The things a block may DO (`spec.ACTIONS`), each one fixed route
/// (`assistant/playground/client.py` `request_for` is the Mac's twin). A
/// timer or counter tap carries its own instant, so a write that waited in
/// the offline queue lands when it was made.
enum PlayAction {
    /// each named delete (spec.DELETE_ACTIONS, client.DELETE_ROUTES) and the route it already has
    static let deleteRoutes: [String: String] = [
        "todo.delete": "/todos", "event.delete": "/events", "timer.delete": "/timers",
        "counter.delete": "/counters", "course.delete": "/courses", "assignment.delete": "/assignments",
        "plan.delete": "/plans", "workout_template.delete": "/workout/templates",
        "workout_session.delete": "/workout/sessions", "ranker.delete": "/ranker/history",
        "flashcard_set.delete": "/flashcards/sets", "jude_chat.delete": "/jude/chats",
        "timer_session.delete": "/timer_sessions", "counter_press.delete": "/counter_presses",
        "counter_payout.delete": "/counter_payouts", "tag.delete": "/tags",
        "todo_list.delete": "/todos/lists", "ranker_recipe.delete": "/ranker/presets",
    ]

    /// A photo search's More options, the ones set, each of its shape (the Mac's
    /// `client.photo_options`; the hub checks them again).
    static func photoOptions(_ raw: Any?) -> [String: Any] {
        guard let o = raw as? [String: Any] else { return [:] }
        var out: [String: Any] = [:]
        for key in ["date_from", "date_to"] {
            if let d = o[key] as? String, d.range(of: #"^\d{4}-\d{2}-\d{2}$"#, options: .regularExpression) != nil {
                out[key] = d
            }
        }
        for (key, cap) in [("people", 5), ("sources", 50), ("places", 3)] {
            let list = (o[key] as? [String]) ?? ((o[key] as? String).map { [$0] } ?? [])
            let clean = list.map { String($0.split(whereSeparator: \.isWhitespace).joined(separator: " ").prefix(60)) }
                .filter { !$0.isEmpty }.prefix(cap)
            if !clean.isEmpty { out[key] = Array(clean) }
        }
        if let m = o["people_mode"] as? String, ["all", "any"].contains(m), out["people"] != nil { out["people_mode"] = m }
        if let s = o["sort"] as? String, ["newest", "oldest"].contains(s) { out["sort"] = s }
        return out
    }

    /// A to-do list's name as stored (the Mac's `client.is_list_name`): which
    /// lists there are — Today, General, Ideas, a person's own — the hub says.
    static func isListName(_ v: Any?) -> Bool {
        guard let s = v as? String else { return false }
        return s.range(of: #"^[a-z][a-z0-9_]{0,31}$"#, options: .regularExpression) != nil
    }

    /// "YYYY-MM-DD HH:MM" as typed, as an ISO instant in this phone's zone (the Mac's `client.instant`)
    static func instant(_ text: Any?) -> String? {
        let t = "\(text ?? "")".trimmingCharacters(in: .whitespaces).replacingOccurrences(of: "T", with: " ")
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd HH:mm"
        guard t.range(of: #"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$"#, options: .regularExpression) != nil,
              let d = f.date(from: t) else { return nil }
        let iso = ISO8601DateFormatter()
        iso.timeZone = .current
        iso.formatOptions = [.withInternetDateTime]
        return iso.string(from: d)
    }

    /// a detail row added or changed (spec.DETAIL_ROWS): each value checked, nil when one is not
    static func detailRow(_ action: String, _ values: [String: Any],
                          _ r: String) -> (method: String, path: String, body: [String: Any]?)? {
        guard !r.isEmpty else { return nil }
        var body: [String: Any] = [:]
        func amount(_ v: Any) -> Double? {
            guard let n = Double("\(v)".replacingOccurrences(of: ",", with: ".")), n >= 0 else { return nil }
            return n
        }
        if action == "counter_payout.update" {
            if let w = values["payout_at"] { guard let i = instant(w) else { return nil }; body["payout_at"] = i }
            if let a = values["amount"] { guard let n = amount(a) else { return nil }; body["amount"] = n }
            if let n = values["note"] { body["note"] = String("\(n)".prefix(200)) }
            return ("PATCH", "/counter_payouts/\(r)", body)
        }
        if action == "counter_press.update" || action == "counter_press.create" {
            if let w = values["pressed_at"] { guard let i = instant(w) else { return nil }; body["pressed_at"] = i }
            if let d = values["delta"] { guard let n = Double("\(d)") else { return nil }; body["delta"] = Int(n) }
            if let l = values["label"] { body["label"] = String("\(l)".prefix(200)) }
            if action == "counter_press.create" {
                if let a = values["amount"] { guard let n = amount(a) else { return nil }; body["amount"] = n }
                if body["delta"] == nil { body["delta"] = 1 }
                return ("POST", "/counters/\(r)/press", body)
            }
            return ("PATCH", "/counter_presses/\(r)", body)
        }
        for k in ["start_time", "end_time"] {
            if let v = values[k] { guard let i = instant(v) else { return nil }; body[k] = i }
        }
        if let n = values["notes"] { body["notes"] = String("\(n)".prefix(2000)) }
        if action == "timer_session.create" {
            guard body["start_time"] != nil else { return nil }
            return ("POST", "/timers/\(r)/sessions", body)
        }
        return ("PATCH", "/timer_sessions/\(r)", body)
    }

    /// a task's step (spec.DETAIL_ROWS todos.subtasks): an add carries the task's id,
    /// the rest a row id "<to-do id>.<step id>" (the Mac's `client._subtask`)
    static func subtask(_ action: String, _ values: [String: Any],
                        _ rowId: String) -> (method: String, path: String, body: [String: Any]?)? {
        let title = String("\(values["title"] ?? "")".split(whereSeparator: \.isWhitespace).joined(separator: " ")
            .prefix(200))
        if action == "subtask.create" {
            guard let todo = Int(rowId), todo >= 0, !title.isEmpty else { return nil }
            return ("POST", "/todos/\(todo)/subtasks", ["title": title])
        }
        let parts = rowId.split(separator: ".", omittingEmptySubsequences: false).map(String.init)
        guard parts.count == 2, let todo = Int(parts[0]), let step = Int(parts[1]), todo >= 0, step >= 0
        else { return nil }
        let path = "/todos/\(todo)/subtasks/\(step)"
        switch action {
        case "subtask.delete": return ("DELETE", path, nil)
        case "subtask.toggle": return ("PATCH", path, ["toggle": true])
        default: return title.isEmpty ? nil : ("PATCH", path, ["title": title])
        }
    }

    /// `recordSet` sends a rows.* action to another of the tab's record sets (`?set=`).
    static func request(tab: String, action: String, values: [String: Any], rowId: String?,
                        recordSet: String) -> (method: String, path: String, body: [String: Any]?)? {
        guard let req = request(tab: tab, action: action, values: values, rowId: rowId) else { return nil }
        guard action.hasPrefix("rows."), !recordSet.isEmpty,
              let rs = recordSet.addingPercentEncoding(withAllowedCharacters: .alphanumerics.union(["_"]))
        else { return req }
        return (req.method, req.path + "?set=" + rs, req.body)
    }

    static func request(tab: String, action: String, values: [String: Any],
                        rowId: String?) -> (method: String, path: String, body: [String: Any]?)? {
        let t = tab.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? ""
        let r = (rowId ?? "").addingPercentEncoding(withAllowedCharacters: .alphanumerics.union(["-", "_"])) ?? ""
        switch action {
        case "rows.add": return ("POST", "/tabs/\(t)/rows", ["data": values])
        case "rows.update" where !r.isEmpty: return ("PATCH", "/tabs/\(t)/rows/\(r)", ["data": values])
        case "rows.delete" where !r.isEmpty: return ("DELETE", "/tabs/\(t)/rows/\(r)", nil)
        case "counter.reset" where !r.isEmpty: return ("POST", "/counters/\(r)/reset", [:])
        case "course.update" where !r.isEmpty, "assignment.update" where !r.isEmpty:
            guard let body = PlayItemSettings.check(values) else { return nil }
            return ("PATCH", (action == "course.update" ? "/courses/" : "/assignments/") + r, body)
        case "course.up" where !r.isEmpty, "course.down" where !r.isEmpty:
            return ("POST", "/courses/\(r)/move", ["by": action == "course.up" ? -1 : 1])
        case "course.clear_completed" where !r.isEmpty: return ("DELETE", "/assignments/completed?course_id=\(r)", nil)
        case "assignment.to_event" where !r.isEmpty: return ("POST", "/assignments/\(r)/event", [:])
        case "timer_session.create", "timer_session.update", "counter_press.update", "counter_press.create",
             "counter_payout.update":
            return detailRow(action, values, r)
        case "timer_session.split" where !r.isEmpty: return ("POST", "/timer_sessions/\(r)/split", [:])
        case "todo.attachment_copies":
            let mode = values["mode"] as? String ?? ""
            guard ["every_device", "on_demand"].contains(mode) else { return nil }
            return ("PATCH", "/config", ["todo": ["attachment_copies": mode]])
        case "attachment.add", "attachment.open":
            return nil              // a file, not a JSON body: PlaygroundStore.ask sends these (PlayFiles)
        case "attachment.delete":
            guard let f = PlayFiles.row(rowId ?? "") else { return nil }
            return ("DELETE", "/todos/\(f.todo)/attachments/\(f.file)", nil)
        case "subtask.create", "subtask.update", "subtask.toggle", "subtask.delete":
            return subtask(action, values, rowId ?? "")
        case "todo.link":
            // a link row's id names both: "<to-do id>.<event id>" (the Mac's request_for)
            let parts = (rowId ?? "").split(separator: ".").map(String.init)
            guard parts.count == 2, let todo = Int(parts[0]), let event = Int(parts[1]) else { return nil }
            return ("PUT", "/todos/\(todo)/link", ["event_id": event])
        case "tag.create":
            let name = (values["title"] as? String ?? "").trimmingCharacters(in: .whitespaces)
            guard !name.isEmpty else { return nil }
            return ("POST", "/tags", ["name": String(name.prefix(60))])
        case "todo_list.create":
            // a person's own to-do list (the Mac's request_for)
            let label = String((values["title"] as? String ?? "").split(whereSeparator: \.isWhitespace)
                .joined(separator: " ").prefix(30))
            guard !label.isEmpty else { return nil }
            return ("POST", "/todos/lists", ["label": label, "dated": values["dated"] as? Bool ?? true,
                                             "surprise": values["surprise"] as? Bool ?? false])
        case "todo_list.update" where !r.isEmpty:
            guard var body = PlayItemSettings.check(values) else { return nil }
            if let title = body.removeValue(forKey: "title") { body["label"] = title }
            return ("PATCH", "/todos/lists/\(r)", body)
        case "todo_list.up" where !r.isEmpty, "todo_list.down" where !r.isEmpty:
            return ("POST", "/todos/lists/\(r)/move", ["by": action == "todo_list.up" ? -1 : 1])
        case "todo.surprise":
            guard let list = values["list"] as? String, Self.isListName(list) else { return nil }
            return ("POST", "/todos/lists/\(list)/surprise", [:])
        case "tag.mode" where !r.isEmpty:
            // tag mode on (every new task gets this tag) or, when it is on, off (the Mac's request_for)
            let on = values["on"] as? Bool ?? false
            return ("PATCH", "/config", ["todo": ["auto_tag": on ? "" : String((rowId ?? "").prefix(60))]])
        case "tag_suggestion.accept" where !r.isEmpty, "tag_suggestion.reject" where !r.isEmpty:
            return ("POST", "/tags/suggestions/revise",
                    ["name": String((rowId ?? "").prefix(60)), "accept": action == "tag_suggestion.accept"])
        case "tag_suggestion.hide" where !r.isEmpty:
            return ("POST", "/tags/suggestions/revise", ["name": String((rowId ?? "").prefix(60)), "hidden": true])
        case _ where deleteRoutes[action] != nil && !r.isEmpty:
            return ("DELETE", deleteRoutes[action, default: ""] + "/" + r, nil)
        case "todo.create":
            let title = (values["title"] as? String ?? "").trimmingCharacters(in: .whitespaces)
            guard !title.isEmpty else { return nil }
            var body: [String: Any] = ["title": String(title.prefix(200)), "source": "ios",
                                       "client_token": UUID().uuidString]
            // an Add task form's choices, each checked (the Mac's client.todo_details)
            if let l = values["list_name"] as? String, Self.isListName(l) { body["list_name"] = l }
            if let p = values["priority"] as? String, ["none", "low", "medium", "high"].contains(p) { body["priority"] = p }
            if let d = values["due"] as? String, let day = PlayDue.date(d) { body["due_date"] = day }
            let rawTags = (values["tags"] as? String)?.split(separator: ",").map(String.init) ?? (values["tags"] as? [String] ?? [])
            var tags: [String] = []
            for t in rawTags {
                let clean = String(t.trimmingCharacters(in: .whitespaces).drop { $0 == "#" }.prefix(40))
                if !clean.isEmpty, !tags.contains(clean) { tags.append(clean) }
            }
            if !tags.isEmpty { body["tags"] = Array(tags.prefix(10)) }
            if let q = Int("\(values["quantity"] ?? "")".trimmingCharacters(in: .whitespaces)), q > 1, q <= 999 {
                body["quantity"] = q
            }
            return ("POST", "/todos", body)
        case "todo.toggle" where !r.isEmpty: return ("PATCH", "/todos/\(r)/toggle", [:])
        case "timer.create", "counter.create":
            let title = (values["title"] as? String ?? "").trimmingCharacters(in: .whitespaces)
            guard !title.isEmpty else { return nil }
            var body: [String: Any] = ["title": String(title.prefix(200)), "client_token": UUID().uuidString]
            // a New form's settings, each checked (the Mac's client.request_for)
            let colours = ["blue": "#1a6fc4", "green": "#2e7d32", "orange": "#ef6c00", "red": "#c62828",
                           "purple": "#6a1b9a", "teal": "#00897b", "pink": "#d81b60", "yellow": "#f9a825",
                           "brown": "#6d4c41", "grey": "#616161"]
            if action == "timer.create", let t = values["timer_type"] as? String, ["work", "personal"].contains(t) {
                body["timer_type"] = t
            }
            if let d = values["direction"] as? String, ["owed_to_me", "i_owe"].contains(d) { body["direction"] = d }
            if let c = values["color"] as? String {
                if let hex = colours[c] { body["color"] = hex }
                else if c.range(of: #"^#[0-9a-fA-F]{6}$"#, options: .regularExpression) != nil { body["color"] = c.lowercased() }
            }
            if let c = values["currency"] as? String, ["ILS", "USD", "EUR", "GBP"].contains(c) { body["currency"] = c }
            let rateKey = action == "timer.create" ? "hourly_rate" : "price_per_unit"
            if let raw = values[rateKey], !"\(raw)".trimmingCharacters(in: .whitespaces).isEmpty {
                guard let rate = Double("\(raw)".trimmingCharacters(in: .whitespaces)), rate >= 0, rate <= 1_000_000
                else { return nil }
                body[rateKey] = rate
            }
            return ("POST", action == "timer.create" ? "/timers" : "/counters", body)
        case "event.create":
            let title = (values["title"] as? String ?? "").trimmingCharacters(in: .whitespaces)
            let day = (values["date"] as? String ?? "").trimmingCharacters(in: .whitespaces)
            let start = (values["start_time"] as? String ?? "").trimmingCharacters(in: .whitespaces)
            let end = (values["end_time"] as? String ?? "").trimmingCharacters(in: .whitespaces)
            let hhmm = #"^([01]\d|2[0-3]):[0-5]\d$"#
            guard !title.isEmpty, day.range(of: #"^\d{4}-\d{2}-\d{2}$"#, options: .regularExpression) != nil,
                  start.range(of: hhmm, options: .regularExpression) != nil,
                  end.range(of: hhmm, options: .regularExpression) != nil, end >= start else { return nil }
            return ("POST", "/events", ["title": String(title.prefix(200)), "date": day, "start_time": start,
                                        "end_time": end, "client_token": UUID().uuidString])
        case "course.create":
            let name = (values["title"] as? String ?? "").trimmingCharacters(in: .whitespaces)
            guard !name.isEmpty else { return nil }
            return ("POST", "/courses", ["name": String(name.prefix(200)),
                                         "number": String((values["number"] as? String ?? "").prefix(40)),
                                         "client_token": UUID().uuidString])
        case "assignment.create":
            let title = (values["title"] as? String ?? "").trimmingCharacters(in: .whitespaces)
            let due = (values["due_date"] as? String ?? "").trimmingCharacters(in: .whitespaces)
            guard !title.isEmpty, let course = Int(values["course_id"] as? String ?? ""),
                  due.isEmpty || due.range(of: #"^\d{4}-\d{2}-\d{2}$"#, options: .regularExpression) != nil
            else { return nil }
            return ("POST", "/assignments", ["title": String(title.prefix(200)), "course_id": course,
                                             "due_date": due, "client_token": UUID().uuidString])
        case "flashcard.review":
            let card = Int("\(values["card_id"] ?? "")") ?? -1
            let grade = values["grade"] as? Int ?? Int("\(values["grade"] ?? "")") ?? 0
            guard card >= 0, (1...4).contains(grade) else { return nil }
            return ("POST", "/flashcards/review", ["card_id": card, "item": String((values["item"] as? String ?? "").prefix(20)),
                                                   "grade": grade, "at": ISO8601DateFormatter().string(from: Date()),
                                                   "client_token": UUID().uuidString])
        case "flashcard.create":
            let front = (values["front"] as? String ?? "").trimmingCharacters(in: .whitespaces)
            let back = (values["back"] as? String ?? "").trimmingCharacters(in: .whitespaces)
            guard !front.isEmpty, !back.isEmpty, let set = Int(values["set_id"] as? String ?? "") else { return nil }
            return ("POST", "/flashcards/sets/\(set)/cards",
                    ["card": ["type": "basic", "front": String(front.prefix(2000)), "back": String(back.prefix(2000))],
                     "client_token": UUID().uuidString])
        case "flashcard_set.update" where !r.isEmpty:
            guard let body = PlayItemSettings.check(values) else { return nil }
            return ("PATCH", "/flashcards/sets/\(r)", body)
        case "label.record":
            let kind = values["kind"] as? String == "task" ? "task" : "event"
            let text = (values["text"] as? String ?? "").trimmingCharacters(in: .whitespaces)
            let label = (values["label"] as? String ?? "").trimmingCharacters(in: .whitespaces)
            guard !text.isEmpty, !label.isEmpty else { return nil }
            let current = values["current"] as? String ?? ""
            return ("POST", "/labels", ["kind": kind, "text": String(text.prefix(500)),
                                        "label": String(label.prefix(80)),
                                        "current": current.isEmpty ? NSNull() : String(current.prefix(80))])
        case "label.retrain":
            return ("POST", "/labels/retrain", ["kind": values["kind"] as? String == "task" ? "task" : "event"])
        case "assignment.toggle" where !r.isEmpty: return ("PATCH", "/assignments/\(r)/toggle", [:])
        case "timer.toggle" where !r.isEmpty:
            let now = ISO8601DateFormatter().string(from: Date())
            return (values["running"] as? Bool ?? false)
                ? ("POST", "/timers/\(r)/stop", ["end_time": now])
                : ("POST", "/timers/\(r)/start", ["start_time": now])
        case "counter.add" where !r.isEmpty, "counter.subtract" where !r.isEmpty:
            return ("POST", "/counters/\(r)/press", ["delta": action == "counter.add" ? 1 : -1,
                                                      "pressed_at": ISO8601DateFormatter().string(from: Date())])
        case "plan.preview" where !r.isEmpty, "plan.apply" where !r.isEmpty:
            var body: [String: Any] = ["start": String((values["start"] as? String ?? "").prefix(10))]
            if let n = values["repeat"] { body["repeat"] = n }
            return ("POST", "/plans/\(r)/" + (action == "plan.preview" ? "preview" : "apply"), body)
        case "plan.unapply" where !r.isEmpty: return ("DELETE", "/plans/applications/\(r)", nil)
        case "plan.save" where !r.isEmpty: return ("PUT", "/plans/\(r)", values)
        case "chat.query" where !r.isEmpty:                                 // Ask's chat block (the Mac's client.py)
            var body: [String: Any] = ["do": String((values["do"] as? String ?? "open").prefix(16))]   // folder_rename is 13
            for (k, cap) in [("chat", 12), ("text", 2000), ("length", 10), ("persona", 10), ("tongue", 10), ("traits", 300), ("model", 80),
                             ("kind", 10), ("id", 20), ("title", 80),
                             ("folder", 12), ("parent", 12), ("q", 200), ("offset", 8), ("files_at", 300)] {
                if let v = values[k] as? String { body[k] = String(v.prefix(cap)) }
                if let v = values[k] as? Int { body[k] = String(v) }       // which message: edit, branch, cancel
            }
            if values["runs"] as? Bool == true { body["runs"] = true }     // it passes a slash command to the engine
            if let n = values["name"] as? String { body["name"] = String(n.prefix(60)) }   // a look-up run by hand (/mcp), or a folder's name
            if let ids = values["chats"] as? [String] {                // the chats one press moves, deletes or brings back (T35)
                body["chats"] = ids.prefix(500).map { String($0.prefix(12)) }
            }
            for k in ["deleted", "files_on"] {                          // Recently deleted; chats kept as files
                if let b = values[k] as? Bool { body[k] = b }
            }
            if let p = values["position"] as? Int { body["position"] = p }   // where a folder goes among its neighbours
            if let a = values["args"] as? [String: Any] {               // not cut short: the server refuses too long in words
                var args: [String: Any] = [:]
                for (k, v) in a.prefix(12) { args[String(k.prefix(40))] = (v is Bool || v is Int) ? v : String("\(v)".prefix(1000)) }
                body["args"] = args
            }
            if let on = values["on"] as? Bool { body["on"] = on }       // a look-up's "Count in the conversation"
            if let tabs = values["tabs"] as? [String: Bool] {
                body["tabs"] = Dictionary(uniqueKeysWithValues: tabs.prefix(20).map { (String($0.key.prefix(20)), $0.value) })
            }
            if let looks = values["looks"] as? [String: [String: String]] {      // {part: {shape, colour}} (ask/looks.py)
                body["looks"] = looks
            }
            if let p = values["pick"] as? [String: Any] {              // the days, tabs, tags and words picked for a question
                var pick: [String: Any] = [:]
                for k in ["from", "to", "words"] { pick[k] = String((p[k] as? String ?? "").prefix(80)) }
                for k in ["tabs", "tags"] { pick[k] = (p[k] as? [String] ?? []).prefix(40).map { String($0.prefix(40)) } }
                body["pick"] = pick
            }
            return ("POST", "/tabs/\(t)/blocks/\(r)/query", body)
        case "block.query" where !r.isEmpty && values["detail"] != nil:
            return ("POST", "/tabs/\(t)/blocks/\(r)/query", ["item": String("\(values["item"] ?? "")".prefix(64)),
                                                             "detail": String((values["detail"] as? String ?? "").prefix(20))])
        case "timer.update" where !r.isEmpty, "counter.update" where !r.isEmpty:
            guard let body = PlayItemSettings.check(values) else { return nil }
            return ("PATCH", (action == "timer.update" ? "/timers/" : "/counters/") + r, body)
        case "todo.update" where !r.isEmpty:
            guard let body = PlayItemSettings.check(values) else { return nil }
            return ("PATCH", "/todos/\(r)", body)
        case "todo.to_event" where !r.isEmpty: return ("POST", "/todos/\(r)/event", [:])
        case "todo.today" where !r.isEmpty: return ("PATCH", "/todos/\(r)", ["list_name": "today"])
        case "todo.unlink" where !r.isEmpty: return ("DELETE", "/todos/\(r)/link", nil)
        case "todo.up" where !r.isEmpty, "todo.down" where !r.isEmpty:
            return ("POST", "/todos/\(r)/move", ["by": action == "todo.up" ? -1 : 1])
        case "todo.sync":
            let list = values["list"] as? String ?? ""
            guard ["today", "general"].contains(list) else { return nil }
            return ("POST", "/todos/sync", ["list_name": list])
        case "todo.clear_synced": return ("DELETE", "/todos/synced", nil)
        case "todo.clear_completed": return ("DELETE", "/todos/completed", nil)
        case "device.rename" where !r.isEmpty:
            let label = String("\(values["title"] ?? "")".split(whereSeparator: \.isWhitespace)
                .joined(separator: " ").prefix(64))
            guard !label.isEmpty else { return nil }
            return ("POST", "/devices/\(r)/rename", ["label": label])
        case "device.revoke" where !r.isEmpty: return ("POST", "/devices/\(r)/revoke", [:])
        case "workout_template.approve" where !r.isEmpty: return ("PATCH", "/workout/templates/\(r)/approve", [:])
        case "workout_session.update" where !r.isEmpty:
            guard let body = PlayItemSettings.check(values) else { return nil }
            return ("PATCH", "/workout/sessions/\(r)", body)
        case "ranker.update" where !r.isEmpty:
            guard let body = PlayItemSettings.check(values) else { return nil }
            return ("PATCH", "/ranker/history/\(r)", body)
        case "ranker.open" where !r.isEmpty: return ("POST", "/ranker/history/\(r)/open", [:])
        case "ranker_recipe.use" where !r.isEmpty: return ("POST", "/ranker/rank", ["preset": rowId ?? ""])  // its name, as typed
        case "ranker.numbers":
            guard let body = PlayItemSettings.check(values.merging(["numbers": ""] as [String: Any]) { old, _ in old }) else { return nil }
            return ("PUT", "/ranker/numbers", body)
        case "ranker.new": return ("POST", "/ranker/new", [:])
        // a ranking saved whole by the list editor, or under a new name; which columns its result shows
        case "ranker_recipe.save" where !r.isEmpty:
            guard let body = PlayRecipe.clean(values) else { return nil }
            return ("PUT", "/ranker/presets/\(r)", body)
        case "ranker_recipe.save_as":
            let name = "\(values["name"] ?? "")".trimmingCharacters(in: .whitespaces)
            guard !name.isEmpty, name.count <= 80, !name.contains("/"), let body = PlayRecipe.clean(values),
                  let n = name.addingPercentEncoding(withAllowedCharacters: .alphanumerics) else { return nil }
            return ("PUT", "/ranker/presets/\(n)", body)
        case "ranker_recipe.show" where !r.isEmpty:
            guard let show = values["show"] as? [String] else { return nil }
            return ("PATCH", "/ranker/presets/\(r)", ["show": Array(show.prefix(200))])
        case "ranker.load": return nil             // an upload (PlayUploads), never a JSON body
        // a routine or a logged workout saved whole from its editor, as set rows (features/workout/view.py)
        case "workout_template.save" where !r.isEmpty, "workout_template.save_as", "workout_template.create",
             "workout_session.save" where !r.isEmpty:
            var body = values.filter { ["name", "default_rest_between_sets", "default_rest_between_exercises",
                                        "started_at", "ended_at", "notes", "sets"].contains($0.key) }
            if action == "workout_template.create" {
                body = ["name": "\(values["title"] ?? "")".trimmingCharacters(in: .whitespaces), "sets": [Any]()]
            }
            if action.hasPrefix("workout_template"),
               "\(body["name"] ?? "")".trimmingCharacters(in: .whitespaces).isEmpty { return nil }
            switch action {
            case "workout_template.save": return ("PUT", "/workout/templates/\(r)/rows", body)
            case "workout_session.save": return ("PUT", "/workout/sessions/\(r)/rows", body)
            default: return ("POST", "/workout/templates/rows", body)
            }
        case "counter.cashout" where !r.isEmpty:
            return ("POST", "/counters/\(r)/cashout", ["cashed_at": ISO8601DateFormatter().string(from: Date())])
        case "photo.source_add": return nil        // a folder is added on the computer that has it
        case "photo.source_remove" where !r.isEmpty: return ("DELETE", "/photos/sources/\(r)", nil)
        case "photo.index": return ("POST", "/photos/index", [:])
        case "photo.faces": return ("POST", "/photos/faces", [:])
        case "photo.search":
            let words = String("\(values["request"] ?? "")".split(whereSeparator: \.isWhitespace)
                .joined(separator: " ").prefix(300))
            let options = Self.photoOptions(values["options"])
            guard !words.isEmpty || !options.isEmpty else { return nil }
            let k = values["k"] as? Int ?? 10
            var body: [String: Any] = ["request": words, "k": (1...200).contains(k) ? k : 10]
            if !options.isEmpty { body["options"] = options }
            if values["show_all"] as? Bool == true { body["show_all"] = true }
            return ("POST", "/photos/search", body)
        case "photo.settings":
            guard let hide = values["hide_shirtless"] as? Bool else { return nil }
            return ("PATCH", "/photos/settings", ["hide_shirtless": hide])
        case "photo.who" where !r.isEmpty:
            var body: [String: Any] = ["face_id": String(r.prefix(64)),
                                       "action": String("\(values["answer"] ?? "")".prefix(12))]
            if let pid = values["person_id"] as? String, !pid.isEmpty {
                body["person_id"] = String(pid.prefix(64))
            } else if let name = values["name"] as? String, !name.isEmpty {
                body["name"] = String(name.split(whereSeparator: \.isWhitespace).joined(separator: " ").prefix(60))
            }
            return ("POST", "/photos/who", body)
        case "block.query" where !r.isEmpty && values["do"] != nil:         // a daily line's Shuffle, Suggest, Accept
            var body: [String: Any] = ["do": String((values["do"] as? String ?? "").prefix(10)),
                                       "group": String((values["group"] as? String ?? "").prefix(60))]
            if let n = values["count"] as? Int { body["count"] = n }
            for (k, cap) in [("id", 64), ("text", 200), ("set", 10)] {
                if let v = values[k] as? String, !v.isEmpty { body[k] = String(v.prefix(cap)) }
            }
            if let p = values["prompt"] as? String, !p.trimmingCharacters(in: .whitespaces).isEmpty {
                body["prompt"] = String(p.prefix(200))
            }
            if let all = values["ids"] as? String, all == "all" { body["ids"] = "all" }
            else if let ids = values["ids"] as? [String] { body["ids"] = Array(ids.prefix(200)) }
            return ("POST", "/tabs/\(t)/blocks/\(r)/query", body)
        case "block.query" where !r.isEmpty && values["date"] != nil:       // another day's reading
            return ("POST", "/tabs/\(t)/blocks/\(r)/query", ["date": String((values["date"] as? String ?? "").prefix(10))])
        case "block.query" where !r.isEmpty && values["timers"] != nil:     // a session_totals' period and timers
            let picked = (values["timers"] as? [Int] ?? []).prefix(500)
            return ("POST", "/tabs/\(t)/blocks/\(r)/query",
                    ["period": String((values["period"] as? String ?? "").prefix(10)), "timers": Array(picked)])
        case "block.query" where !r.isEmpty && values["period"] != nil:
            return ("POST", "/tabs/\(t)/blocks/\(r)/query", ["period": values["period"] as? String ?? ""])
        case "block.query" where !r.isEmpty:
            return ("POST", "/tabs/\(t)/blocks/\(r)/query",
                    ["group_by": values["group_by"] as? String ?? "", "where": values["where"] ?? [String: Any]()])
        default: return nil
        }
    }
}

/// The settings a card's Edit sends (the Mac's `client.item_settings`): the
/// declared keys only, each of its type; nil when one is not.
enum PlayItemSettings {
    static let choices: [String: Set<String>] = ["timer_type": ["work", "personal"],
                                                  "direction": ["owed_to_me", "i_owe"],
                                                  "priority": ["none", "low", "medium", "high"]]
    static let bools: Set<String> = ["archived", "dated", "surprise", "use_numbers"]
    static let numbers: Set<String> = ["hourly_rate", "max_session_minutes", "price_per_unit"]
    static let texts: Set<String> = ["title", "name", "currency", "color", "number"]

    static func check(_ values: [String: Any]) -> [String: Any]? {
        var out: [String: Any] = [:]
        for (k, v) in values {
            if bools.contains(k) { out[k] = v as? Bool ?? false; continue }
            if k == "list" {             // a to-do list's name; which lists there are, the hub checks
                guard PlayAction.isListName(v) else { return nil }
                out[k] = v
                continue
            }
            if k == "quantity" {
                guard let n = Double("\(v)"), n >= 1 else { return nil }
                out[k] = Int(n)
                continue
            }
            if k == "partners" || k == "tags" {       // a list: names typed with commas between
                let names = (v as? [String]) ?? "\(v)".split(separator: ",").map(String.init)
                out[k] = Array(names.map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
                    .map { String($0.prefix(80)) }.prefix(20))
                continue
            }
            if k == "notes" { out[k] = String("\(v)".prefix(2000)); continue }
            if k == "numbers" {          // a picture's numbers: whole, as many as it held (client.item_settings)
                let parts = (v as? [Any])?.map { "\($0)" }
                    ?? "\(v)".replacingOccurrences(of: ",", with: " ").split(separator: " ").map(String.init)
                var nums: [Int] = []
                for p in parts {
                    let t = p.trimmingCharacters(in: .whitespaces)
                    if t.isEmpty { continue }
                    guard let n = Int(t.hasPrefix("#") ? String(t.dropFirst()) : t) else { return nil }
                    nums.append(n)
                }
                out[k] = Array(nums.prefix(2000))
                continue
            }
            if k == "due_date" {
                let d = "\(v)".trimmingCharacters(in: .whitespaces)
                guard d.isEmpty || d.range(of: #"^\d{4}-\d{2}-\d{2}$"#, options: .regularExpression) != nil
                else { return nil }
                out[k] = d
                continue
            }
            let text = (v as? String ?? "\(v)").trimmingCharacters(in: .whitespaces)
            if let allowed = choices[k] {
                guard allowed.contains(text) else { return nil }
                out[k] = text
            } else if numbers.contains(k) {
                guard let n = Double(text), n >= 0 else { return nil }
                if k == "max_session_minutes" { out[k] = Int(n) } else { out[k] = n }
            } else if texts.contains(k) {
                if (k == "title" || k == "name") && text.isEmpty { return nil }
                if k == "color" && text.range(of: #"^#[0-9a-fA-F]{6}$"#, options: .regularExpression) == nil { return nil }
                if k == "currency" && text.range(of: #"^[A-Za-z]{3}$"#, options: .regularExpression) == nil { return nil }
                out[k] = k == "currency" ? text.uppercased() : String(text.prefix(200))
            }
        }
        return out
    }
}


/// A due pick as a day (the Mac's `client.due_date`): today, tomorrow, this
/// weekend (the coming Friday), next week (the coming Sunday), or YYYY-MM-DD.
enum PlayDue {
    static func date(_ choice: String, today: Date = Date(), calendar: Calendar = .current) -> String? {
        let f = DateFormatter()
        f.calendar = calendar; f.locale = Locale(identifier: "en_US_POSIX"); f.dateFormat = "yyyy-MM-dd"
        let start = calendar.startOfDay(for: today)
        let weekday = calendar.component(.weekday, from: start)        // 1 = Sunday ... 6 = Friday
        let days: Int
        switch choice {
        case "today": days = 0
        case "tomorrow": days = 1
        case "weekend": days = (6 - weekday + 7) % 7
        case "next_week": days = (1 - weekday + 7) % 7 == 0 ? 7 : (1 - weekday + 7) % 7
        default:
            guard choice.range(of: #"^\d{4}-\d{2}-\d{2}$"#, options: .regularExpression) != nil,
                  f.date(from: choice) != nil else { return nil }
            return choice
        }
        return calendar.date(byAdding: .day, value: days, to: start).map { f.string(from: $0) }
    }
}

/// A ranking as the list editor sends it, checked here as the Mac's
/// `features/ranker/view.clean_recipe` checks it: each list's rows with what
/// they need, a half-filled row kept; nil for anything malformed.
enum PlayRecipe {
    static let ops: Set<String> = ["<", "<=", ">", ">=", "=", "!="]

    private static func text(_ v: Any?) -> String {
        guard let v, !(v is NSNull) else { return "" }
        return String("\(v)".split(whereSeparator: \.isWhitespace).joined(separator: " ").prefix(80))
    }

    private static func rows(_ v: Any?) -> [[String: Any]]? {
        if v == nil || v is NSNull { return [] }
        return (v as? [Any])?.compactMap { $0 as? [String: Any] }
    }

    static func clean(_ values: [String: Any]) -> [String: Any]? {
        guard let criteria = rows(values["criteria"]), let filters = rows(values["filters"]),
              let derived = rows(values["derived"]) else { return nil }
        var out: [String: Any] = ["key": text(values["key"]),
                                  "show": (values["show"] as? [Any] ?? []).map { text($0) }.filter { !$0.isEmpty }]
        var crit: [[String: Any]] = []
        for c in criteria.prefix(60) {
            let better = text(c["better"]).isEmpty ? "higher" : text(c["better"])
            guard better == "higher" || better == "lower" else { return nil }
            let w = text(c["weight"])
            guard let weight = w.isEmpty ? 1 : Double(w) else { return nil }
            crit.append(["column": text(c["column"]), "better": better, "weight": weight])
        }
        var conds: [[String: Any]] = []
        for f in filters.prefix(60) {
            let op = text(f["op"]).isEmpty ? ">=" : text(f["op"])
            guard ops.contains(op) else { return nil }
            conds.append(["column": text(f["column"]), "op": op, "value": text(f["value"])])
        }
        let sums: [[String: Any]] = derived.prefix(60).map { d in
            let parts = (d["sum"] as? [Any])?.map { text($0) } ?? text(d["sum"]).split(separator: ",").map { text(String($0)) }
            let name = text(d["name"])
            return ["name": name, "label": name, "sum": parts.filter { !$0.isEmpty }]
        }
        out["criteria"] = crit
        out["filters"] = conds
        out["derived"] = sums
        return out
    }
}
