import SwiftUI

/// One change to an item: when, from where, and what it did, in words the hub wrote.
struct ItemVersion: Decodable, Identifiable {
    let id: Int
    let at: String
    let by: String
    let clash: Int
    let said: [String]

    var when: String {
        let iso = ISO8601DateFormatter()
        iso.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        let day = iso.date(from: at)?.formatted(.dateTime.weekday().day().month().hour().minute()) ?? at
        return by.isEmpty ? day : "\(day), from \(by)"
    }
}

struct VersionClash: Decodable, Identifiable {
    let id: Int
    let tbl: String
    let rid: Int
    let title: String?
}

/// An event's or a to-do's earlier versions, with a way back (the Mac's `versions_dialog.py`).
struct VersionsView: View {
    let table: String
    let id: Int
    /// Called once the item was put back or kept: what is on screen behind this is old.
    let onChanged: () -> Void
    @EnvironmentObject var api: APIClient
    @State private var versions: [ItemVersion]?
    @State private var trouble: String?

    var body: some View {
        List {
            if let trouble { Text(trouble).foregroundColor(.secondary) }
            if versions?.contains(where: { $0.clash != 0 }) == true {
                Section {
                    Button("Keep it as it is") { settle(nil) }
                } header: {
                    Text("Changed in two places at once")
                } footer: {
                    Text("The later change is the one you see. Keep it, or go back below.")
                }
            }
            ForEach(versions ?? []) { v in
                Section {
                    ForEach(v.said, id: \.self) { Text($0) }
                    Button("Go back to before this") { settle(v.id) }
                } header: {
                    Text(v.when).foregroundColor(v.clash != 0 ? .accentColor : .secondary)
                }
            }
            if versions?.isEmpty == true { Text("Nothing has been changed since it was made.").foregroundColor(.secondary) }
        }
        .navigationTitle("Versions")
        .navigationBarTitleDisplayMode(.inline)
        .task {
            do { versions = try await api.versions(table, id: id) }
            catch { trouble = "Versions are kept on \(Hub.the), which cannot be reached now." }
        }
    }

    private func settle(_ version: Int?) {
        Task {
            do { try await api.settleVersion(table, id: id, backTo: version); onChanged() }
            catch { trouble = "That did not go through. Try again when \(Hub.the) can be reached." }
        }
    }
}

/// "… was changed in two places", over every tab until it is settled.
struct ClashBar: View {
    @EnvironmentObject var api: APIClient
    @State private var clashes: [VersionClash] = []
    @State private var open: VersionClash?

    var body: some View {
        VStack(spacing: 0) {
            if let first = clashes.first {
                Button { open = first } label: {
                    HStack(spacing: 8) {
                        Image(systemName: "arrow.triangle.branch")
                        Text(clashes.count == 1 ? "“\(first.title ?? "")” was changed in two places"
                                                : "\(clashes.count) things were changed in two places")
                        Spacer()
                        Text("Look").fontWeight(.semibold)
                    }
                    .font(.footnote.weight(.medium))
                    .padding(.horizontal, 14).padding(.vertical, 8)
                    .background(Color.accentColor.opacity(0.20))
                    .foregroundColor(.primary)
                }
                .buttonStyle(.plain)
            }
        }
        .onReceive(api.$refreshTick) { _ in Task { if let got = try? await api.versionClashes() { clashes = got } } }
        .sheet(item: $open) { c in
            NavigationStack { VersionsView(table: c.tbl, id: c.rid) { open = nil } }
        }
    }
}
