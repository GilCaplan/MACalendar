import SwiftUI

/// Settings ▸ Books on this phone: search the hub's texts folder, Get a work
/// to keep it here, Remove to give it back. The works the phone's tabs read
/// are offered first, with one button for all of them.
struct LibraryView: View {
    @EnvironmentObject var api: APIClient
    @ObservedObject private var store = LibraryStore.shared
    @State private var query = ""
    @State private var results: [PlayValue] = []
    @State private var searching = false
    @State private var note: String?

    private static func size(_ bytes: Int) -> String {
        ByteCountFormatter.string(fromByteCount: Int64(bytes), countStyle: .file)
    }

    private func search() {
        let q = query.trimmingCharacters(in: .whitespaces)
        guard !q.isEmpty else { results = []; return }
        searching = true
        Task {
            defer { searching = false }
            let path = "/library?q=" + (q.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? q)
            guard let data = try? await api.request(path),
                  let v = try? JSONDecoder().decode(PlayValue.self, from: data) else {
                note = "\(Hub.the) isn't reachable, so its books can't be searched right now."
                return
            }
            note = v["folder"].bool ? nil : "No texts folder is set on \(Hub.the)."
            results = v["works"].array
            if results.isEmpty && note == nil { note = "No book matches." }
        }
    }

    var body: some View {
        List {
            let wanted = store.readByTabs().filter { !store.has($0.name) }
            if !wanted.isEmpty {
                Section {
                    ForEach(wanted, id: \.name) { w in Text(verbatim: w.name) }
                    Button("Get all \(wanted.count)") {
                        Task { for w in wanted { await store.get(w.name, languages: w.languages, api: api) } }
                    }
                    .accessibilityIdentifier("library-get-tab-books")
                } header: {
                    Text("Your tabs read")
                } footer: {
                    Text("Kept here, a daily reading moves on by itself without \(Hub.the).")
                }
            }

            Section {
                HStack {
                    TextField("Search the books on \(Hub.the)", text: $query)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .submitLabel(.search)
                        .onSubmit(search)
                        .accessibilityIdentifier("library-search")
                    if searching { ProgressView() }
                }
                if let note { Text(verbatim: note).font(.footnote).foregroundColor(.secondary) }
                ForEach(Array(results.enumerated()), id: \.offset) { _, w in
                    row(name: w["name"].string, where_: w["where"].string,
                        languages: w["languages"].array.map(\.string), bytes: Int(w["bytes"].number ?? 0))
                }
            } header: { Text("Find a book") }

            Section {
                if store.kept.isEmpty {
                    Text("None yet. Every book stays on \(Hub.the) until you get one here.")
                        .foregroundColor(.secondary)
                }
                ForEach(store.kept) { k in
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(verbatim: k.name)
                            Text(verbatim: "\(k.languages.joined(separator: " + ")) · \(Self.size(k.bytes))")
                                .font(.caption).foregroundColor(.secondary)
                        }
                        Spacer()
                        Button("Remove", role: .destructive) { store.remove(k.name) }
                            .buttonStyle(.borderless)
                            .accessibilityIdentifier("library-remove-\(k.name)")
                    }
                }
            } header: {
                Text("On this phone")
            } footer: {
                Text(store.kept.isEmpty ? "" : "\(Self.size(store.totalBytes)) in all. Removing one leaves it on \(Hub.the).")
            }
            if let problem = store.problem {
                Text(verbatim: problem).font(.footnote).foregroundColor(.orange)
            }
        }
        .navigationTitle("Books on this phone")
        .scrollDismissesKeyboard(.interactively)
    }

    @ViewBuilder
    private func row(name: String, where_: String, languages: [String], bytes: Int) -> some View {
        HStack {
            VStack(alignment: .leading, spacing: 2) {
                Text(verbatim: name)
                Text(verbatim: [where_, languages.joined(separator: " + "), Self.size(bytes)]
                        .filter { !$0.isEmpty }.joined(separator: " · "))
                    .font(.caption).foregroundColor(.secondary).lineLimit(2)
            }
            Spacer()
            if store.fetching.contains(name) {
                ProgressView()
            } else if store.has(name) {
                Button("Remove", role: .destructive) { store.remove(name) }.buttonStyle(.borderless)
            } else {
                Button("Get") { Task { await store.get(name, languages: languages, api: api) } }
                    .buttonStyle(.borderless)
                    .accessibilityIdentifier("library-get-\(name)")
            }
        }
    }
}
