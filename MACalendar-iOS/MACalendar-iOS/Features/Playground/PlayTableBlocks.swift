import PhotosUI
import SwiftUI
import UniformTypeIdentifiers

// Two blocks for a tab that WORKS ON a table (the Mac's twin is
// calendar_ui/playground/table_blocks.py): `grid`, a table whose columns come
// with the data (sort, choose columns, copy, share as CSV, a row's why), and
// `drop`, files chosen, pasted or picked from Photos, sent through ONE upload
// action. Neither knows which tab uses it. Every text is `Text(verbatim:)`.

/// An upload action's one fixed route (spec.UPLOADS); the parts a file goes as
/// come with the block's data, by extension. Anything else is refused here.
enum PlayUploads {
    static let routes: [String: String] = ["ranker.load": "/ranker/rank"]

    static func part(_ name: String, parts: PlayValue) -> String? {
        let ext = (name as NSString).pathExtension.lowercased()
        return parts.object.first { entry in entry.value.array.contains { kind in kind.string == ext } }?.key
    }

    /// Send the files, each as its part; the server's answer, or its sentence thrown.
    @MainActor
    static func send(api: APIClient, action: String, files: [(String, Data)], parts: PlayValue) async throws -> PlayValue {
        guard let route = routes[action], let url = URL(string: api.base + route) else { throw APIError.badURL }
        var req = URLRequest(url: url, timeoutInterval: 180)
        req.httpMethod = "POST"
        api.authorize(&req)
        let boundary = UUID().uuidString
        req.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
        var body = Data()
        for (name, data) in files {
            guard let part = part(name, parts: parts) else { continue }
            let safe = name.replacingOccurrences(of: "\"", with: "'")
            body.append("--\(boundary)\r\n".data(using: .utf8)!)
            body.append("Content-Disposition: form-data; name=\"\(part)\"; filename=\"\(safe)\"\r\n".data(using: .utf8)!)
            body.append("Content-Type: application/octet-stream\r\n\r\n".data(using: .utf8)!)
            body.append(data)
            body.append("\r\n".data(using: .utf8)!)
        }
        body.append("--\(boundary)--\r\n".data(using: .utf8)!)
        req.httpBody = body
        let (answer, resp) = try await URLSession.shared.data(for: req)
        guard let http = resp as? HTTPURLResponse, (200...299).contains(http.statusCode) else {
            throw APIError.serverError(String(data: answer, encoding: .utf8) ?? "Unknown error")
        }
        return (try? JSONDecoder().decode(PlayValue.self, from: answer)) ?? .obj([:])
    }
}

/// Files in: Choose files, Photos, Paste. Folds to one line saying what was
/// loaded last, still taking more.
struct PlayDrop: View {
    let ctx: PlayBlockContext
    @State private var choosing = false
    @State private var photos: [PhotosPickerItem] = []
    @State private var said = ""
    @State private var busy = false

    private var parts: PlayValue { ctx.data["parts"] }
    private var status: String { ctx.data["status"].string }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            if status.isEmpty {
                Text(verbatim: ctx.block["label"].string.isEmpty ? "Add files" : ctx.block["label"].string)
                    .font(.headline)
                if !ctx.block["hint"].string.isEmpty {
                    Text(verbatim: ctx.block["hint"].string).font(.footnote).foregroundColor(.secondary)
                }
            } else {
                Label { Text(verbatim: status).font(.subheadline.weight(.semibold)) } icon: {
                    Image(systemName: "checkmark.circle.fill").foregroundColor(.accentColor)
                }
            }
            HStack(spacing: 8) {
                Button { choosing = true } label: { Label("Files", systemImage: "folder") }
                    .accessibilityIdentifier("pg-drop-files")
                if parts["image"].isNull == false {
                    PhotosPicker(selection: $photos, maxSelectionCount: 10, matching: .images) {
                        Label("Photos", systemImage: "photo.on.rectangle")
                    }
                    .accessibilityIdentifier("pg-drop-photos")
                }
                Button { paste() } label: { Label("Paste", systemImage: "doc.on.clipboard") }
                    .accessibilityIdentifier("pg-drop-paste")
                if busy { ProgressView().padding(.leading, 4) }
            }
            .buttonStyle(.bordered)
            .disabled(busy)
            if !said.isEmpty { Text(verbatim: said).font(.footnote).foregroundColor(.secondary) }
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 14).fill(Color.accentColor.opacity(0.07)))
        .overlay(RoundedRectangle(cornerRadius: 14)
            .strokeBorder(Color.accentColor.opacity(0.45), style: StrokeStyle(lineWidth: 1.5, dash: [6, 4])))
        .fileImporter(isPresented: $choosing, allowedContentTypes: [.item], allowsMultipleSelection: true) { picked in
            guard case .success(let urls) = picked else { return }
            var files: [(String, Data)] = []
            for url in urls {
                let scoped = url.startAccessingSecurityScopedResource()
                defer { if scoped { url.stopAccessingSecurityScopedResource() } }
                if let data = try? Data(contentsOf: url) { files.append((url.lastPathComponent, data)) }
            }
            send(files)
        }
        .onChange(of: photos) { items in
            guard !items.isEmpty else { return }
            Task {
                var files: [(String, Data)] = []
                for (i, item) in items.enumerated() {
                    if let data = try? await item.loadTransferable(type: Data.self) { files.append(("photo\(i + 1).jpg", data)) }
                }
                photos = []
                send(files)
            }
        }
    }

    private func paste() {
        let board = UIPasteboard.general
        if let images = board.images, !images.isEmpty {
            send(images.enumerated().compactMap { i, img in img.pngData().map { ("pasted\(i + 1).png", $0) } })
        } else if let text = board.string, !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            send([(text.contains("\t") ? "pasted.tsv" : "pasted.csv", Data(text.utf8))])
        } else {
            said = "There's nothing on the clipboard to read."
        }
    }

    private func send(_ files: [(String, Data)]) {
        let refused = files.filter { PlayUploads.part($0.0, parts: parts) == nil }.map(\.0)
        let taken = files.filter { PlayUploads.part($0.0, parts: parts) != nil }
        guard !taken.isEmpty else {
            if !refused.isEmpty { said = "Can't read \(refused.joined(separator: ", "))." }
            return
        }
        said = "Reading \(taken.count) file\(taken.count == 1 ? "" : "s")…"
        busy = true
        Task {
            let got = await ctx.ask(ctx.block["action"].string, ["files": taken, "parts": parts], nil, true)
            busy = false
            said = got == nil ? "" : (refused.isEmpty ? "" : "Skipped \(refused.joined(separator: ", ")).")
        }
    }
}

/// The table as the source sends it: the summary, notes, a Columns menu,
/// Copy and Share; tap a header to sort, tap a row for its why. Scrolls
/// sideways on a phone.
struct PlayGrid: View {
    let ctx: PlayBlockContext
    @State private var sortKey = ""
    @State private var ascending = true
    @State private var why: String?
    @State private var showMissing = false

    private var columns: [PlayValue] { ctx.data["columns"].array }
    private var choose: [PlayValue] { ctx.data["choose"].array }

    private var rows: [PlayValue] {
        let all = ctx.data["rows"].array
        guard !sortKey.isEmpty else { return all }
        return all.sorted { a, b in
            let x = a["cells"][sortKey]["sort"], y = b["cells"][sortKey]["sort"]
            if let p = x.number, let q = y.number { return ascending ? p < q : p > q }
            let c = x.string.localizedCaseInsensitiveCompare(y.string)
            return ascending ? c == .orderedAscending : c == .orderedDescending
        }
    }

    private func csv() -> String {
        let head = columns.map { $0["label"].string }
        let body = rows.map { r in columns.map { r["cells"][$0["key"].string]["text"].string } }
        return ([head] + body).map { line in
            line.map { $0.contains(",") || $0.contains("\"") ? "\"" + $0.replacingOccurrences(of: "\"", with: "\"\"") + "\"" : $0 }
                .joined(separator: ",")
        }.joined(separator: "\n")
    }

    private func keep(_ keys: [String]) {
        let action = ctx.data["show_action"].string
        guard !action.isEmpty else { return }
        Task { _ = await ctx.ask(action, ["show": keys], ctx.data["keep"].string, true) }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .firstTextBaseline) {
                Text(verbatim: ctx.data["summary"].string).font(.footnote.weight(.semibold))
                Spacer()
                if !rows.isEmpty { toolbar }
            }
            if !ctx.data["error"].string.isEmpty {
                Text(verbatim: ctx.data["error"].string).font(.footnote).foregroundColor(.red)
            }
            ForEach(Array(ctx.data["notes"].array.enumerated()), id: \.offset) { _, n in
                Text(verbatim: n.string).font(.caption).foregroundColor(.secondary)
            }
            let missing = ctx.data["missing"].array.map(\.string)
            if !missing.isEmpty {
                Button(showMissing ? "Hide" : "Show the \(missing.count) numbers not in the table") { showMissing.toggle() }
                    .font(.caption)
                if showMissing { Text(verbatim: missing.joined(separator: ", ")).font(.caption).foregroundColor(.secondary) }
            }
            if rows.isEmpty {
                Text(verbatim: ctx.block["empty"].string.isEmpty ? "Nothing here yet." : ctx.block["empty"].string)
                    .font(.callout).foregroundColor(.secondary)
                    .frame(maxWidth: .infinity).padding(20)
                    .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(Color.secondary.opacity(0.3),
                                                                             style: StrokeStyle(lineWidth: 1, dash: [5, 4])))
            } else {
                table
            }
        }
        .alert("Why this score", isPresented: Binding(get: { why != nil }, set: { if !$0 { why = nil } })) {
            Button("OK") { why = nil }
        } message: { Text(verbatim: why ?? "") }
    }

    private var toolbar: some View {
        HStack(spacing: 12) {
            if ctx.block["columns"].isNull || ctx.block["columns"].bool, !choose.isEmpty,
               !ctx.data["show_action"].string.isEmpty {
                Menu {
                    Button("Show all") { keep(choose.map { $0["key"].string }) }
                    Button("None but the key") { keep([]) }
                    Divider()
                    ForEach(Array(choose.enumerated()), id: \.offset) { _, c in
                        Button {
                            var on = Set(choose.filter { $0["on"].bool }.map { $0["key"].string })
                            if on.contains(c["key"].string) { on.remove(c["key"].string) } else { on.insert(c["key"].string) }
                            keep(choose.map { $0["key"].string }.filter { on.contains($0) })
                        } label: {
                            if c["on"].bool {
                                Label { Text(verbatim: c["label"].string) } icon: { Image(systemName: "checkmark") }
                            } else {
                                Text(verbatim: c["label"].string)
                            }
                        }
                    }
                } label: { Image(systemName: "tablecells") }
                    .accessibilityIdentifier("pg-grid-columns")
            }
            if ctx.block["copy_rows"].isNull || ctx.block["copy_rows"].bool {
                Button { UIPasteboard.general.string = csv().replacingOccurrences(of: ",", with: "\t") } label: {
                    Image(systemName: "doc.on.doc") }
                    .accessibilityIdentifier("pg-grid-copy")
            }
            if ctx.block["export"].isNull || ctx.block["export"].bool {
                ShareLink(item: csv()) { Image(systemName: "square.and.arrow.up") }
                    .accessibilityIdentifier("pg-grid-share")
            }
        }
        .font(.callout)
    }

    private var table: some View {
        ScrollView(.horizontal, showsIndicators: true) {
            VStack(alignment: .leading, spacing: 0) {
                HStack(spacing: 0) {
                    ForEach(Array(columns.enumerated()), id: \.offset) { _, c in
                        let key = c["key"].string
                        Button {
                            if sortKey == key { ascending.toggle() } else { sortKey = key; ascending = c["kind"].string != "number" || key == "_rank" }
                        } label: {
                            HStack(spacing: 2) {
                                Text(verbatim: c["label"].string)
                                if sortKey == key { Image(systemName: ascending ? "chevron.up" : "chevron.down").font(.caption2) }
                            }
                            .font(.caption.weight(.semibold)).foregroundColor(.secondary)
                            .frame(width: width(c), alignment: c["kind"].string == "number" ? .trailing : .leading)
                        }
                        .buttonStyle(.plain)
                    }
                }
                .padding(.vertical, 6)
                Divider()
                ForEach(Array(rows.enumerated()), id: \.offset) { i, r in
                    HStack(spacing: 0) {
                        ForEach(Array(columns.enumerated()), id: \.offset) { _, c in
                            Text(verbatim: r["cells"][c["key"].string]["text"].string)
                                .font(c["pinned"].bool ? Font.callout.weight(.semibold) : Font.callout)
                                .monospacedDigit().lineLimit(1)
                                .frame(width: width(c), alignment: c["kind"].string == "number" ? .trailing : .leading)
                        }
                    }
                    .padding(.vertical, 7)
                    .background(i % 2 == 1 ? Color.secondary.opacity(0.06) : Color.clear)
                    .contentShape(Rectangle())
                    .onTapGesture { if !r["why"].string.isEmpty { why = r["why"].string } }
                }
            }
            .padding(.horizontal, 6)
        }
        .background(RoundedRectangle(cornerRadius: 12).fill(Color(.secondarySystemBackground)))
    }

    /// A column as wide as its longest text, within reason.
    private func width(_ c: PlayValue) -> CGFloat {
        let key = c["key"].string
        let longest = ([c["label"].string] + ctx.data["rows"].array.prefix(60).map { $0["cells"][key]["text"].string })
            .map(\.count).max() ?? 4
        return CGFloat(min(max(longest, 3), 22)) * 8.5 + 16
    }
}
