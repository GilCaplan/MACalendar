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
                    TextField("Search, e.g. Shekalim or שקלים", text: $query)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .submitLabel(.search)
                        .onSubmit(search)
                        .accessibilityIdentifier("library-search")
                    if searching { ProgressView() }
                }
                if let note { Text(verbatim: note).font(.footnote).foregroundColor(.secondary) }
                ForEach(Array(results.enumerated()), id: \.offset) { _, w in
                    LibraryWorkRow(work: w)
                }
                NavigationLink {
                    LibraryFolderView(path: "", title: "All books")
                } label: {
                    Label("Browse all books", systemImage: "books.vertical")
                }
                .accessibilityIdentifier("library-browse")
            } header: { Text("Find a book") } footer: { Text("Search in English or Hebrew, or browse by section.") }

            Section {
                if store.kept.isEmpty {
                    Text("None yet. Every book stays on \(Hub.the) until you get one here.")
                        .foregroundColor(.secondary)
                }
                ForEach(store.kept) { k in
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(verbatim: k.name)
                            if let he = k.he, !he.isEmpty { Text(verbatim: he).font(.subheadline) }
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

}

/// One work from the hub (a search answer or a folder's): its names, where it
/// sits, its size, and Get or Remove.
struct LibraryWorkRow: View {
    let work: PlayValue
    @EnvironmentObject var api: APIClient
    @ObservedObject private var store = LibraryStore.shared

    var body: some View {
        let name = work["name"].string
        let langs = work["languages"].array.map(\.string)
        HStack {
            VStack(alignment: .leading, spacing: 2) {
                Text(verbatim: name)
                if !work["he"].string.isEmpty { Text(verbatim: work["he"].string).font(.subheadline) }
                Text(verbatim: [work["where"].string, langs.joined(separator: " + "),
                                ByteCountFormatter.string(fromByteCount: Int64(work["bytes"].number ?? 0),
                                                          countStyle: .file)]
                        .filter { !$0.isEmpty }.joined(separator: " · "))
                    .font(.caption).foregroundColor(.secondary).lineLimit(2)
            }
            Spacer()
            if store.fetching.contains(name) {
                ProgressView()
            } else if store.has(name) {
                Button("Remove", role: .destructive) { store.remove(name) }.buttonStyle(.borderless)
            } else {
                Button("Get") {
                    Task { await store.get(name, languages: langs, he: work["he"].string, api: api) }
                }
                .buttonStyle(.borderless)
                .accessibilityIdentifier("library-get-\(name)")
            }
        }
    }
}

/// The hub's texts folder one level at a time (`GET /library/browse`): its
/// sections, each with its Hebrew name and how many works it holds, then the
/// works in it, each with Get.
struct LibraryFolderView: View {
    let path: String
    let title: String
    /// a book tapped is handed here instead of offering Get (a reading plan's Add a book)
    var onPick: ((PlayValue) -> Void)? = nil
    @EnvironmentObject var api: APIClient
    @State private var level: PlayValue = .null
    @State private var note: String?

    var body: some View {
        List {
            if let note { Text(verbatim: note).foregroundColor(.secondary) }
            if !level["he_path"].string.isEmpty {
                Text(verbatim: level["he_path"].string).font(.subheadline).foregroundColor(.secondary)
            }
            let folders = level["folders"].array
            if !folders.isEmpty {
                Section("Sections") {
                    ForEach(Array(folders.enumerated()), id: \.offset) { _, f in
                        NavigationLink {
                            LibraryFolderView(path: path.isEmpty ? f["name"].string : "\(path)/\(f["name"].string)",
                                              title: f["name"].string, onPick: onPick)
                        } label: {
                            HStack {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(verbatim: f["name"].string)
                                    if !f["he"].string.isEmpty { Text(verbatim: f["he"].string).font(.subheadline) }
                                }
                                Spacer()
                                Text(Int(f["works"].number ?? 0), format: .number)
                                    .font(.caption).foregroundColor(.secondary)
                            }
                        }
                    }
                }
            }
            let works = level["works"].array
            if !works.isEmpty {
                Section("Books") {
                    ForEach(Array(works.enumerated()), id: \.offset) { _, w in
                        if let onPick {
                            Button { onPick(w) } label: {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(verbatim: w["name"].string)
                                    if !w["he"].string.isEmpty { Text(verbatim: w["he"].string).font(.subheadline) }
                                }
                            }
                            .accessibilityIdentifier("library-pick-\(w["name"].string)")
                        } else {
                            LibraryWorkRow(work: w)
                        }
                    }
                }
            }
        }
        .navigationTitle(title)
        .task {
            let q = path.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? path
            guard let data = try? await api.request("/library/browse?path=" + q),
                  let v = try? JSONDecoder().decode(PlayValue.self, from: data) else {
                note = "\(Hub.the) isn't reachable, so its books can't be listed right now."
                return
            }
            level = v
            if !v["folder"].bool { note = "No texts folder is set on \(Hub.the)." }
        }
    }
}
