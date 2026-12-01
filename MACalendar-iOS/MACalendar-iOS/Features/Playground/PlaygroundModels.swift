import Foundation

// The tab playground on the phone (T9c; assistant/playground/DECISION.md).
// A tab is DATA: a description naming blocks, sources and actions from fixed
// lists, checked by the server (`playground/spec.py`). The phone only draws
// what it is handed and never runs anything in it.

/// Any JSON value, kept as it came, so a description and the data the server
/// resolved for it can be cached as they are and read back offline.
enum PlayValue: Codable, Hashable {
    case null
    case bool(Bool)
    case number(Double)
    case string(String)
    case array([PlayValue])
    case object([String: PlayValue])

    init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if c.decodeNil() { self = .null }
        else if let b = try? c.decode(Bool.self) { self = .bool(b) }
        else if let n = try? c.decode(Double.self) { self = .number(n) }
        else if let s = try? c.decode(String.self) { self = .string(s) }
        else if let a = try? c.decode([PlayValue].self) { self = .array(a) }
        else { self = .object(try c.decode([String: PlayValue].self)) }
    }

    func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        switch self {
        case .null: try c.encodeNil()
        case .bool(let b): try c.encode(b)
        case .number(let n): try c.encode(n)
        case .string(let s): try c.encode(s)
        case .array(let a): try c.encode(a)
        case .object(let o): try c.encode(o)
        }
    }

    subscript(_ key: String) -> PlayValue { if case .object(let o) = self { return o[key] ?? .null }; return .null }

    var string: String {
        switch self {
        case .string(let s): return s
        case .number(let n): return n == n.rounded() && abs(n) < 1e15 ? String(Int(n)) : String(n)
        case .bool(let b): return b ? "true" : "false"
        default: return ""
        }
    }
    var bool: Bool { if case .bool(let b) = self { return b }; return false }
    var number: Double? { if case .number(let n) = self { return n }; return nil }
    var array: [PlayValue] { if case .array(let a) = self { return a }; return [] }
    var object: [String: PlayValue] { if case .object(let o) = self { return o }; return [:] }
    var isNull: Bool { if case .null = self { return true }; return false }

    /// For a request body.
    var any: Any {
        switch self {
        case .null: return NSNull()
        case .bool(let b): return b
        case .number(let n): return n == n.rounded() && abs(n) < 1e15 ? Int(n) as Any : n
        case .string(let s): return s
        case .array(let a): return a.map(\.any)
        case .object(let o): return o.mapValues(\.any)
        }
    }
}

/// One tab, as the tab bar needs it.
struct PlayTab: Identifiable, Hashable {
    let name: String
    let label: String
    let icon: String
    let order: Int
    let builtin: Bool
    var id: String { name }

    init?(_ d: PlayValue, builtin: Bool = false) {
        let name = d["name"].string
        guard !name.isEmpty else { return nil }
        self.name = name
        self.label = d["label"].string.isEmpty ? name : d["label"].string
        self.icon = d["icon"].string.isEmpty ? "square.grid.2x2" : d["icon"].string
        self.order = Int(d["order"].number ?? 900)
        self.builtin = builtin
    }
}

/// The five things a block may DO, each one fixed route
/// (`assistant/playground/client.py` `request_for` is the Mac's twin).
enum PlayAction {
    static func request(tab: String, action: String, values: [String: Any],
                        rowId: String?) -> (method: String, path: String, body: [String: Any]?)? {
        let t = tab.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? ""
        let r = (rowId ?? "").addingPercentEncoding(withAllowedCharacters: .alphanumerics.union(["-", "_"])) ?? ""
        switch action {
        case "rows.add": return ("POST", "/tabs/\(t)/rows", ["data": values])
        case "rows.update" where !r.isEmpty: return ("PATCH", "/tabs/\(t)/rows/\(r)", ["data": values])
        case "rows.delete" where !r.isEmpty: return ("DELETE", "/tabs/\(t)/rows/\(r)", nil)
        case "todo.create":
            let title = (values["title"] as? String ?? "").trimmingCharacters(in: .whitespaces)
            guard !title.isEmpty else { return nil }
            return ("POST", "/todos", ["title": title, "source": "ios", "client_token": UUID().uuidString])
        case "todo.toggle" where !r.isEmpty: return ("PATCH", "/todos/\(r)/toggle", [:])
        default: return nil
        }
    }
}
