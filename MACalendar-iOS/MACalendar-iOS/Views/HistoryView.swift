import SwiftUI

// History, on the phone (TASKS 63c): what the assistant did, on which device,
// how it was asked, and what the hub fixed. A READ VIEW of `GET /history`
// (DEVQA Q97) — the logic is the hub's (`features/account/history.py`); the
// phone only draws it. The hub alone holds the command memory, so the backup
// does not serve it; away from the hub the last copy this phone saw is shown,
// labelled as such. Every string is the person's own words or a name from
// outside, and is shown as plain `Text`, never as markup or a link.

struct HistoryEntry: Codable, Identifiable, Equatable {
    struct Fix: Codable, Equatable {
        let phoneSaid: String?
        let hubSaid: String?
        let by: String?
        enum CodingKeys: String, CodingKey {
            case phoneSaid = "phone_said", hubSaid = "hub_said", by
        }
    }
    struct Change: Codable, Equatable {
        let recordType: String?
        let action: String?
        enum CodingKeys: String, CodingKey { case recordType = "record_type", action }
    }
    let id: Int
    let at: String
    let type: String
    let device: String
    let said: String
    let did: String
    let ok: Bool
    let changes: [Change]?
    let fixed: Fix?

    var when: Date? { HistoryEntry.iso.date(from: at) }
    var kindLabel: String {
        switch type {
        case "voice": return "Spoken"
        case "text": return "Typed"
        case "manual": return "By hand"
        case "upload": return "Uploaded"
        case "photo_search": return "Photo search"
        default: return "Prompt"
        }
    }
    /// Done in an editor or a JSON upload (TASKS 63d): nothing was said, so
    /// the row reads as what was done.
    var notSaid: Bool { type == "manual" || type == "upload" }
    static let iso = ISO8601DateFormatter()
}

private struct HistoryResponse: Codable { let entries: [HistoryEntry] }

/// The filter: a kind of input, or "fixed by the hub" (a view, not a type).
enum HistoryFilter: String, CaseIterable, Identifiable {
    case all, voice, text, prompt, manual, upload, photo_search, fixed
    var id: String { rawValue }
    var label: String {
        switch self {
        case .all: return "Everything"
        case .voice: return "Spoken"
        case .text: return "Typed"
        case .prompt: return "Other"
        case .manual: return "By hand"
        case .upload: return "Uploaded"
        case .photo_search: return "Photo search"
        case .fixed: return "Fixed"
        }
    }
    func keeps(_ e: HistoryEntry) -> Bool {
        switch self {
        case .all: return true
        case .fixed: return e.fixed != nil
        default: return e.type == rawValue
        }
    }
}

@MainActor
final class HistoryModel: ObservableObject {
    @Published var entries: [HistoryEntry] = []
    @Published var fromCache = false
    @Published var loading = false

    /// One cached copy per signed-in person: a switch of user never shows
    /// the previous person's history.
    private func cacheURL(_ user: String) -> URL? {
        let safe = user.filter { $0.isLetter || $0.isNumber || $0 == "_" || $0 == "-" }
        guard let dir = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask).first
        else { return nil }
        return dir.appendingPathComponent("history-\(safe.isEmpty ? "me" : safe).json")
    }

    func load(api: APIClient, user: String) async {
        loading = true
        defer { loading = false }
        if let data = try? await api.request("/history?days=30&limit=500"),
           let got = try? JSONDecoder().decode(HistoryResponse.self, from: data) {
            entries = got.entries
            fromCache = false
            if let url = cacheURL(user) { try? data.write(to: url, options: .atomic) }
            return
        }
        // Away from the hub (or it refused): the last copy, said so.
        if let url = cacheURL(user), let data = try? Data(contentsOf: url),
           let got = try? JSONDecoder().decode(HistoryResponse.self, from: data) {
            entries = got.entries
        }
        fromCache = true
    }
}

struct HistoryView: View {
    @EnvironmentObject var api: APIClient
    @ObservedObject private var session = UserSession.shared
    @StateObject private var model = HistoryModel()
    @State private var filter: HistoryFilter = .all

    private var shown: [HistoryEntry] { model.entries.filter(filter.keeps) }

    /// Newest day first, each day's entries newest first (the hub's order).
    private var days: [(String, [HistoryEntry])] {
        var order: [String] = []
        var by: [String: [HistoryEntry]] = [:]
        for e in shown {
            let d = Self.dayLabel(e.when)
            if by[d] == nil { order.append(d) }
            by[d, default: []].append(e)
        }
        return order.map { ($0, by[$0] ?? []) }
    }

    var body: some View {
        List {
            Section {
                // A menu: seven choices do not fit one segmented row.
                Picker("Show", selection: $filter) {
                    ForEach(HistoryFilter.allCases) { Text($0.label).tag($0) }
                }
                .pickerStyle(.menu)
                .accessibilityIdentifier("history-filter")
                if model.fromCache {
                    Label("The hub is away: this is the last copy this phone saw.",
                          systemImage: "wifi.slash")
                        .font(.footnote).foregroundColor(.secondary)
                }
            }
            if shown.isEmpty && !model.loading {
                Section {
                    Text(model.entries.isEmpty ? "Nothing yet. What you ask the assistant appears here."
                                               : "Nothing matches this filter.")
                        .foregroundColor(.secondary)
                }
            }
            ForEach(days, id: \.0) { day, items in
                Section(day) {
                    ForEach(items) { HistoryRow(entry: $0) }
                }
            }
        }
        .navigationTitle("History")
        .overlay { if model.loading && model.entries.isEmpty { ProgressView() } }
        .refreshable { await model.load(api: api, user: session.user?.id ?? "") }
        .task { await model.load(api: api, user: session.user?.id ?? "") }
    }

    static func dayLabel(_ date: Date?) -> String {
        guard let date else { return "Unknown day" }
        let cal = Calendar.current
        if cal.isDateInToday(date) { return "Today" }
        if cal.isDateInYesterday(date) { return "Yesterday" }
        let f = DateFormatter()
        f.setLocalizedDateFormatFromTemplate("EEEE d MMMM")
        return f.string(from: date)
    }
}

private struct HistoryRow: View {
    let entry: HistoryEntry
    @State private var open = false

    private var clock: String {
        guard let d = entry.when else { return "--:--" }
        let f = DateFormatter()
        f.dateFormat = "HH:mm"
        return f.string(from: d)
    }

    var body: some View {
        DisclosureGroup(isExpanded: $open) {
            VStack(alignment: .leading, spacing: 6) {
                if !entry.did.isEmpty && !entry.notSaid {
                    Text(entry.did).font(.subheadline)
                }
                if let changes = entry.changes, !changes.isEmpty {
                    Text(changes.map { "\($0.action ?? "changed") \($0.recordType ?? "item")" }
                            .joined(separator: ", "))
                        .font(.caption).foregroundColor(.secondary)
                }
                if let fix = entry.fixed {
                    Text("\(fix.by ?? "The hub") read it differently")
                        .font(.caption.weight(.semibold))
                    if let p = fix.phoneSaid, !p.isEmpty {
                        Text("This phone: \(p)").font(.caption).foregroundColor(.secondary)
                    }
                    if let h = fix.hubSaid, !h.isEmpty {
                        Text("\(fix.by ?? "The hub"): \(h)").font(.caption)
                    }
                }
            }
            .textSelection(.enabled)
        } label: {
            VStack(alignment: .leading, spacing: 3) {
                Text(entry.notSaid ? entry.did : (entry.said.isEmpty ? "(nothing was said)" : entry.said))
                    .lineLimit(open ? nil : 2)
                HStack(spacing: 6) {
                    Image(systemName: entry.ok ? "checkmark.circle" : "exclamationmark.circle")
                        .foregroundColor(entry.ok ? .green : .orange)
                    Text("\(clock) · \(entry.kindLabel) · \(entry.device)")
                    if entry.fixed != nil {
                        Image(systemName: "arrow.triangle.2.circlepath")
                            .accessibilityLabel("Fixed by the hub")
                    }
                }
                .font(.caption).foregroundColor(.secondary)
            }
        }
        .accessibilityIdentifier("history-row-\(entry.id)")
    }
}
