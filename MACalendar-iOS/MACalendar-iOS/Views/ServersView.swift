import SwiftUI

// MARK: - Servers & logs (DEVQA Q70)
//
// Read-only on the phone: which computer is the brain, which computers lend
// it their model and in what order, and the server's log. Changing the list
// is done on the primary itself (MACalendar Server ▸ Servers & logs), because
// it hands out a credential for another machine.

struct ServersInfo: Decodable {
    struct This: Decodable {
        let name: String
        let os: String
        let urls: [String]
        let model: String
    }
    struct Host: Decodable, Identifiable {
        let id: String
        let kind: String
        let name: String
        let os: String
        let up: Bool
        let matched: Bool
        let why: String
        let busy: Bool
    }
    let this: This
    let hosts: [Host]
}

struct ServerLog: Decodable {
    let lines: [String]
}

extension APIClient {
    func servers() async throws -> ServersInfo {
        try JSONDecoder().decode(ServersInfo.self, from: try await request("/servers"))
    }

    /// `level` and `requests` are the server's own filters (`assistant/host/logs.py`
    /// LEVELS and REQUEST_FILTERS), the same two the computer's Servers & logs offers.
    func serverLog(lines: Int = 150, level: String = "info", requests: String = "all",
                   since: String = "1h") async throws -> ServerLog {
        try JSONDecoder().decode(ServerLog.self, from: try await request(
            "/servers/logs?lines=\(lines)&level=\(level)&requests=\(requests)&since=\(since)"))
    }
}

struct ServersView: View {
    @EnvironmentObject var api: APIClient
    @EnvironmentObject var settings: AppSettings
    @State private var info: ServersInfo?
    @State private var log: [String] = []
    @State private var logNote: String?
    @State private var error: String?
    // The log's filters, remembered between visits. Fixed choices only: the
    // server refuses anything outside its own lists.
    @AppStorage("serverLogLevel") private var logLevel = "info"
    @AppStorage("serverLogRequests") private var logRequests = "all"
    @AppStorage("serverLogSince") private var logSince = "1h"
    /// The time filter: `assistant/host/logs.py` SINCE.
    static let sinceChoices: [(String, String)] = [
        ("15m", "Last 15 minutes"), ("1h", "Last hour"), ("6h", "Last 6 hours"),
        ("24h", "Last 24 hours"), ("7d", "Last 7 days"), ("all", "Everything kept")]
    static let levels: [(String, String)] = [
        ("info", "Info and above"), ("warning", "Warnings and errors"),
        ("error", "Errors only"), ("debug", "Everything (debug)")]
    static let requestFilters: [(String, String)] = [
        ("all", "All requests"), ("none", "No requests"), ("GET", "GET only"),
        ("POST", "POST only"), ("PUT", "PUT only"), ("PATCH", "PATCH only"),
        ("DELETE", "DELETE only")]
    private let tick = Timer.publish(every: 3, on: .main, in: .common).autoconnect()

    var body: some View {
        List {
            if let error {
                Section { Text(error).foregroundColor(.secondary) }
            }
            if let info {
                Section("The brain") {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(info.this.name).font(.headline)
                        Text("\(info.this.os) · model \(info.this.model)")
                            .font(.subheadline).foregroundColor(.secondary)
                        Text(info.this.urls.map { $0.replacingOccurrences(of: "http://", with: "") }
                                .joined(separator: " · "))
                            .font(.caption).foregroundColor(.secondary)
                    }
                    .padding(.vertical, 2)
                }
                Section {
                    ForEach(info.hosts) { h in
                        HStack(spacing: 12) {
                            Circle().fill(color(h)).frame(width: 10, height: 10)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(h.kind == "this" ? "This server (\(h.name))" : h.name)
                                Text(detail(h)).font(.caption).foregroundColor(.secondary)
                            }
                            Spacer()
                            Text(h.os).font(.caption).foregroundColor(.secondary)
                        }
                    }
                } header: {
                    Text("Where model calls run")
                } footer: {
                    Text("In this order: a call goes to the first computer that is up and has the "
                         + "same model. Add helpers or change the order on \(Hub.the) — MACalendar "
                         + "Server ▸ Servers & logs.")
                }
            }
            Section("Server log") {
                if logNote == nil {
                    Picker("Show", selection: $logLevel) {
                        ForEach(Self.levels, id: \.0) { Text($0.1).tag($0.0) }
                    }
                    .pickerStyle(.menu)
                    .accessibilityIdentifier("log-level")
                    Picker("Requests", selection: $logRequests) {
                        ForEach(Self.requestFilters, id: \.0) { Text($0.1).tag($0.0) }
                    }
                    .pickerStyle(.menu)
                    .accessibilityIdentifier("log-requests")
                    Picker("Since", selection: $logSince) {
                        ForEach(Self.sinceChoices, id: \.0) { Text($0.1).tag($0.0) }
                    }
                    .pickerStyle(.menu)
                    .accessibilityIdentifier("log-since")
                }
                if let logNote {
                    Text(logNote).font(.footnote).foregroundColor(.secondary)
                } else {
                    Text(log.isEmpty ? "Nothing matches these filters." : log.joined(separator: "\n"))
                        .font(.system(.caption2, design: .monospaced))
                        .textSelection(.enabled)
                }
            }
        }
        .navigationTitle("Servers & logs")
        .navigationBarTitleDisplayMode(.inline)
        .refreshable { await load() }
        .task { await load() }
        .onReceive(tick) { _ in Task { await loadLog() } }
        .onChange(of: logLevel) { _ in Task { await loadLog() } }
        .onChange(of: logRequests) { _ in Task { await loadLog() } }
        .onChange(of: logSince) { _ in Task { await loadLog() } }
    }

    private func color(_ h: ServersInfo.Host) -> Color {
        if !h.up { return .gray }
        return h.matched ? (h.busy ? .orange : .green) : .orange
    }

    private func detail(_ h: ServersInfo.Host) -> String {
        if !h.up { return h.why.isEmpty ? "Not reachable" : h.why.capitalizedFirst }
        if !h.matched { return "Not used: " + h.why }
        return h.busy ? "Busy" : "Ready"
    }

    private func load() async {
        do {
            info = try await api.servers()
            error = nil
        } catch {
            self.error = "Couldn't read the servers — is \(Hub.the) reachable?"
        }
        await loadLog()
    }

    private func loadLog() async {
        do {
            log = try await api.serverLog(level: logLevel, requests: logRequests, since: logSince).lines
            logNote = nil
        } catch APIError.serverError(let msg) where msg.contains("admins only") || msg.contains("log in") {
            logNote = "Only the admin can read the server log."
        } catch {
            if log.isEmpty { logNote = "The log isn't available right now." }
        }
    }
}

private extension String {
    var capitalizedFirst: String { prefix(1).uppercased() + dropFirst() }
}
