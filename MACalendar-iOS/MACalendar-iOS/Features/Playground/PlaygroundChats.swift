import SwiftUI

/// Ask's chats, in a sheet (T35, Gil's pick A, 2026-12-22): the Mac's side panel on a
/// phone. Search on top (every message, the words lit up), then Pinned, the folders
/// (folders within folders), the chats in no folder by Today / This week / Earlier,
/// Show more for every older one, and Recently deleted. A branch sits under the chat
/// it came from.
///
/// Swipe right to pin, left to delete (with Undo) or move; hold a row to rename or
/// "Move to"; drag a chat onto a folder; Select picks several to move or delete at once. The hub does the work (features/ask/view.py:
/// list, search, pin, move, folder_*, delete, restore, purge); this draws what it says
/// and asks again after each change.
struct PlayChatsSheet: View {
    /// the hub's answer, drawing nothing in the chat (list, search)
    let ask: ([String: Any]) async -> PlayValue?
    /// a change, through the chat, which draws what comes back
    let act: ([String: Any]) async -> Void
    /// open a chat; at a message when a search found it there
    let open: (_ chat: String, _ turn: Int?) -> Void
    let current: String

    @Environment(\.dismiss) private var dismiss
    @State private var panel: PlayValue = .null
    @State private var loose: [PlayValue] = []           // the chats in no folder, page by page
    @State private var more = false
    @State private var shown = 0                         // how many of those were drawn (pages kept on a reload)
    @State private var q = ""
    @State private var found: [PlayValue] = []
    @State private var searched = ""
    @State private var folderRows: [String: [PlayValue]] = [:]
    @State private var openFolders: Set<String> = []
    @State private var binRows: [PlayValue] = []
    @State private var binOpen = false
    @State private var naming: Naming?
    @State private var name = ""
    @State private var undoIds: [String] = []
    @State private var moving: [String] = []
    @State private var showMove = false
    @State private var dropping = ""                     // a folder about to be deleted
    @State private var emptying = false
    @State private var picking = false                   // Select: a tap picks a chat instead of opening it
    @State private var picked: Set<String> = []

    struct Naming: Identifiable {
        let id: String          // the chat or folder; "" for a new folder
        let folder: Bool
        let parent: String
    }

    /// how long Undo stays after a delete
    static let undoSeconds: UInt64 = 8
    /// how long typing rests before the search is sent
    static let searchNanos: UInt64 = 250_000_000

    var body: some View {
        NavigationStack {
            List {
                if q.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { tree } else { results }
            }
            .listStyle(.insetGrouped)
            .searchable(text: $q, placement: .navigationBarDrawer(displayMode: .always), prompt: "Search chats")
            .task(id: q) { await search() }
            .refreshable { await reload() }
            .navigationTitle("Chats")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Done") { dismiss() } }
                ToolbarItemGroup(placement: .primaryAction) {
                    Button(picking ? "Cancel" : "Select") {
                        picking.toggle()
                        picked = []
                    }
                    .accessibilityIdentifier("pg-chats-select")
                    Button { name = "New folder"; naming = Naming(id: "", folder: true, parent: "") } label: {
                        Image(systemName: "folder.badge.plus")
                    }
                    .accessibilityLabel("New folder")
                    .accessibilityIdentifier("pg-chats-new-folder")
                    Button { Task { await act(["do": "new"]); dismiss() } } label: { Image(systemName: "square.and.pencil") }
                        .accessibilityLabel("New conversation")
                        .accessibilityIdentifier("pg-chats-new")
                }
            }
            .safeAreaInset(edge: .bottom) { if picking { pickBar } else { undoBar } }
            .alert(naming?.id.isEmpty == true ? "New folder" : "Rename",
                   isPresented: Binding(get: { naming != nil }, set: { if !$0 { naming = nil } })) {
                TextField("Name", text: $name)
                Button("Save") { if let n = naming { Task { await saveName(n) } } }
                Button("Cancel", role: .cancel) {}
            }
            .confirmationDialog(moving.count > 1 ? "Move \(moving.count) chats to" : "Move to",
                                isPresented: $showMove, titleVisibility: .visible) {
                moveButtons(moving)
            }
            .confirmationDialog("Delete this folder? Its chats and folders move up one; no chat is deleted.",
                                isPresented: Binding(get: { !dropping.isEmpty }, set: { if !$0 { dropping = "" } }),
                                titleVisibility: .visible) {
                Button("Delete the folder", role: .destructive) {
                    let fid = dropping
                    Task { await change(["do": "folder_delete", "folder": fid]) }
                }
            }
            .confirmationDialog("Delete everything in Recently deleted for good?", isPresented: $emptying,
                                titleVisibility: .visible) {
                Button("Delete them for good", role: .destructive) { Task { await change(["do": "purge"]) } }
            }
        }
        .task { await reload() }
    }

    // MARK: what the hub says

    private func reload() async {
        guard let got = await ask(["do": "list"]) else { return }
        let p = got["panel"]
        panel = p
        var rows = p["chats"].array
        var later = p["more"].bool
        while later && rows.count < shown {                 // the pages already scrolled to stay drawn
            guard let next = await ask(["do": "list", "offset": rows.count]) else { break }
            let page = next["panel"]["chats"].array
            if page.isEmpty { break }
            rows += page
            later = next["panel"]["more"].bool
        }
        loose = rows
        more = later
        shown = max(shown, rows.count)
        let known = Set(p["folders"].array.map { $0["id"].string })
        openFolders = openFolders.intersection(known)
        for fid in openFolders { await loadFolder(fid) }
        if binOpen { await loadBin() }
    }

    private func loadFolder(_ fid: String) async {
        if let got = await ask(["do": "list", "folder": fid]) { folderRows[fid] = got["panel"]["chats"].array }
    }

    private func loadBin() async {
        if let got = await ask(["do": "list", "deleted": true]) { binRows = got["panel"]["chats"].array }
    }

    private func showMore() async {
        guard let got = await ask(["do": "list", "offset": loose.count]) else { return }
        loose += got["panel"]["chats"].array
        more = got["panel"]["more"].bool
        shown = loose.count
    }

    private func change(_ values: [String: Any]) async {
        await act(values)
        await reload()
    }

    private func delete(_ ids: [String]) async {
        await change(["do": "delete", "chats": ids])
        undoIds = ids
        try? await Task.sleep(nanoseconds: Self.undoSeconds * 1_000_000_000)
        if undoIds == ids { undoIds = [] }
    }

    private func saveName(_ n: Naming) async {
        let said = name.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !said.isEmpty else { return }
        if n.id.isEmpty {
            if !n.parent.isEmpty { openFolders.insert(n.parent) }
            await change(["do": "folder_new", "name": said, "parent": n.parent])
        } else if n.folder {
            await change(["do": "folder_rename", "folder": n.id, "name": said])
        } else {
            await change(["do": "rename", "chat": n.id, "title": said])
        }
    }

    private func search() async {
        let words = q.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !words.isEmpty else { found = []; searched = ""; return }
        try? await Task.sleep(nanoseconds: Self.searchNanos)
        guard !Task.isCancelled else { return }
        if let got = await ask(["do": "search", "q": words]) {
            found = got["found"]["found"].array
            searched = words
        }
    }

    // MARK: the list

    @ViewBuilder private var tree: some View {
        let pinned = panel["pinned"].array
        if !pinned.isEmpty {
            Section("Pinned") { rows(pinned) }
        }
        if !panel["folders"].array.isEmpty {
            Section("Folders") { folderList("", depth: 0) }
        }
        ForEach(Self.sections(loose.filter { !$0["pinned"].bool }, today: Date()), id: \.0) { sec in
            Section(sec.0) { rows(sec.1) }
        }
        if more {
            Button("Show more") { Task { await showMore() } }
                .accessibilityIdentifier("pg-chats-more")
        }
        let n = Int(panel["binned"].number ?? 0)
        if n > 0 {
            Section {
                DisclosureGroup(isExpanded: Binding(get: { binOpen }, set: { on in
                    binOpen = on
                    if on { Task { await loadBin() } }
                })) {
                    ForEach(binRows.map { $0["id"].string }, id: \.self) { cid in
                        deletedRow(binRows.first { $0["id"].string == cid } ?? .null)
                    }
                } label: {
                    Label("Recently deleted · \(n)", systemImage: "trash").foregroundColor(.secondary)
                }
                .contextMenu {
                    Button(role: .destructive) { emptying = true } label: { Label("Empty Recently deleted", systemImage: "trash") }
                }
            } footer: {
                Text("Kept \(Int(panel["keep_days"].number ?? 30)) days, then gone for good.")
            }
        }
        if pinned.isEmpty && panel["folders"].array.isEmpty && loose.isEmpty && n == 0 && !panel.isNull {
            Text("No chats yet").foregroundColor(.secondary)
        }
    }

    /// The folders under `up`, each opening onto its folders and then its chats.
    private func folderList(_ up: String, depth: Int) -> AnyView {
        let kids = panel["folders"].array.filter { $0["parent"].string == up }
        return AnyView(ForEach(kids.map { $0["id"].string }, id: \.self) { fid in
            let f = kids.first { $0["id"].string == fid } ?? .null
            DisclosureGroup(isExpanded: Binding(get: { openFolders.contains(fid) }, set: { on in
                if on {
                    openFolders.insert(fid)
                    Task { await loadFolder(fid) }
                } else {
                    openFolders.remove(fid)
                }
            })) {
                if depth < 8 { folderList(fid, depth: depth + 1) }
                rows(folderRows[fid] ?? [])
            } label: {
                Label(f["name"].string, systemImage: "folder")
                    .badge(Int(f["count"].number ?? 0))
                    .accessibilityIdentifier("pg-chats-folder")
                    .dropDestination(for: String.self) { ids, _ in
                        let chats = ids.filter { $0.count == 12 }
                        guard !chats.isEmpty else { return false }
                        openFolders.insert(fid)
                        Task { await change(["do": "move", "chats": chats, "folder": fid]) }
                        return true
                    }
                    .contextMenu {
                        Button { name = "New folder"; naming = Naming(id: "", folder: true, parent: fid) } label: {
                            Label("New folder inside", systemImage: "folder.badge.plus")
                        }
                        Button { name = f["name"].string; naming = Naming(id: fid, folder: true, parent: "") } label: {
                            Label("Rename", systemImage: "pencil")
                        }
                        if !f["parent"].string.isEmpty {
                            Button { Task { await change(["do": "folder_move", "folder": fid, "parent": ""]) } } label: {
                                Label("Move to the top", systemImage: "arrow.up.to.line")
                            }
                        }
                        Divider()
                        Button(role: .destructive) { dropping = fid } label: { Label("Delete folder", systemImage: "trash") }
                    }
            }
        })
    }

    @ViewBuilder private func rows(_ list: [PlayValue]) -> some View {
        let laid = Self.nested(list)
        ForEach(laid.map { $0.0["id"].string }, id: \.self) { cid in
            if let row = laid.first(where: { $0.0["id"].string == cid }) { chatRow(row.0, depth: row.1) }
        }
    }

    private func chatRow(_ c: PlayValue, depth: Int) -> some View {
        let id = c["id"].string
        let title = c["title"].string.isEmpty ? "New conversation" : c["title"].string
        let pinned = c["pinned"].bool
        return Button {
            if picking {
                if picked.contains(id) { picked.remove(id) } else { picked.insert(id) }
            } else {
                open(id, nil)
                dismiss()
            }
        } label: {
            HStack(spacing: 8) {
                if picking {
                    Image(systemName: picked.contains(id) ? "checkmark.circle.fill" : "circle")
                        .foregroundColor(picked.contains(id) ? .accentColor : .secondary)
                        .accessibilityLabel(picked.contains(id) ? "Picked" : "Not picked")
                }
                if depth > 0 {
                    Image(systemName: "arrow.triangle.branch").font(.caption).foregroundColor(.secondary)
                        .accessibilityLabel("A branch of the chat above")
                }
                Text(verbatim: title).fontWeight(id == current ? .semibold : .regular).foregroundColor(.primary).lineLimit(1)
                Spacer(minLength: 0)
                if pinned { Image(systemName: "pin.fill").font(.caption2).foregroundColor(.secondary) }
            }
            .padding(.leading, CGFloat(depth) * 16)
        }
        .accessibilityIdentifier("pg-chats-row")
        .draggable(id)
        .swipeActions(edge: .trailing, allowsFullSwipe: true) {
            Button(role: .destructive) { Task { await delete([id]) } } label: { Label("Delete", systemImage: "trash") }
            Button { moving = [id]; showMove = true } label: { Label("Move", systemImage: "folder") }.tint(.indigo)
        }
        .swipeActions(edge: .leading) {
            Button { Task { await change(["do": "pin", "chat": id, "on": !pinned]) } } label: {
                Label(pinned ? "Unpin" : "Pin", systemImage: pinned ? "pin.slash" : "pin")
            }
            .tint(.orange)
        }
        .contextMenu {
            Button { name = c["title"].string; naming = Naming(id: id, folder: false, parent: "") } label: {
                Label("Rename", systemImage: "pencil")
            }
            Button { Task { await change(["do": "pin", "chat": id, "on": !pinned]) } } label: {
                Label(pinned ? "Unpin" : "Pin", systemImage: pinned ? "pin.slash" : "pin")
            }
            Menu { moveButtons([id]) } label: { Label("Move to", systemImage: "folder") }
            Divider()
            Button(role: .destructive) { Task { await delete([id]) } } label: { Label("Delete", systemImage: "trash") }
        }
    }

    private func deletedRow(_ c: PlayValue) -> some View {
        let id = c["id"].string
        return Text(verbatim: c["title"].string.isEmpty ? "New conversation" : c["title"].string)
            .foregroundColor(.secondary)
            .lineLimit(1)
            .accessibilityIdentifier("pg-chats-deleted")
            .swipeActions(edge: .trailing) {
                Button(role: .destructive) { Task { await change(["do": "purge", "chats": [id]]) } } label: {
                    Label("Delete for good", systemImage: "trash")
                }
            }
            .swipeActions(edge: .leading) {
                Button { Task { await change(["do": "restore", "chats": [id]]) } } label: {
                    Label("Put back", systemImage: "arrow.uturn.backward")
                }
                .tint(.green)
            }
            .contextMenu {
                Button { Task { await change(["do": "restore", "chats": [id]]) } } label: {
                    Label("Put back", systemImage: "arrow.uturn.backward")
                }
            }
    }

    @ViewBuilder private func moveButtons(_ ids: [String]) -> some View {
        Button("No folder") {
            endPick()
            Task { await change(["do": "move", "chats": ids, "folder": ""]) }
        }
        ForEach(Self.flat(panel["folders"].array, up: "", depth: 0), id: \.id) { f in
            Button(String(repeating: "   ", count: f.depth) + f.name) {
                endPick()
                openFolders.insert(f.id)
                Task { await change(["do": "move", "chats": ids, "folder": f.id]) }
            }
        }
    }

    private func endPick() {
        picking = false
        picked = []
    }

    /// Select's bar: move or delete every picked chat at once (the hub takes a list).
    private var pickBar: some View {
        let ids = Array(picked)
        return HStack {
            Text(ids.isEmpty ? "Tap chats to pick them" : "\(ids.count) picked").font(.subheadline)
            Spacer()
            Button { moving = ids; showMove = true } label: { Label("Move", systemImage: "folder") }
                .disabled(ids.isEmpty)
                .accessibilityIdentifier("pg-chats-pick-move")
            Button(role: .destructive) {
                endPick()
                Task { await delete(ids) }
            } label: { Label("Delete", systemImage: "trash") }
                .disabled(ids.isEmpty)
                .accessibilityIdentifier("pg-chats-pick-delete")
        }
        .labelStyle(.titleAndIcon)
        .padding(12)
        .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
        .padding(.horizontal)
        .padding(.bottom, 6)
    }

    @ViewBuilder private var undoBar: some View {
        if !undoIds.isEmpty {
            HStack {
                Text(undoIds.count == 1 ? "Moved to Recently deleted" : "\(undoIds.count) chats moved to Recently deleted")
                    .font(.subheadline)
                Spacer()
                Button("Undo") {
                    let ids = undoIds
                    undoIds = []
                    Task { await change(["do": "restore", "chats": ids]) }
                }
                .fontWeight(.semibold)
                .accessibilityIdentifier("pg-chats-undo")
            }
            .padding(12)
            .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
            .padding(.horizontal)
            .padding(.bottom, 6)
        }
    }

    // MARK: search

    @ViewBuilder private var results: some View {
        if found.isEmpty && !searched.isEmpty {
            Text("Nothing found").foregroundColor(.secondary).accessibilityIdentifier("pg-chats-nothing")
        }
        ForEach(found.map { $0["chat"].string }, id: \.self) { cid in
            let r = found.first { $0["chat"].string == cid } ?? .null
            let lines = r["lines"].array
            Button {
                open(cid, lines.first.map { Int($0["turn"].number ?? 0) })
                dismiss()
            } label: {
                VStack(alignment: .leading, spacing: 3) {
                    Text(verbatim: r["title"].string.isEmpty ? "New conversation" : r["title"].string)
                        .font(.subheadline.weight(.semibold)).foregroundColor(.primary)
                    ForEach(lines.indices, id: \.self) { i in
                        Text(Self.lit(lines[i]["parts"].array)).font(.caption).foregroundColor(.secondary).lineLimit(2)
                    }
                }
            }
            .accessibilityIdentifier("pg-chats-found")
        }
    }

    // MARK: pure helpers (tested by reading, as the Mac's are by running)

    /// The words found, lit up: the hub cuts the line, this only colours it.
    static func lit(_ parts: [PlayValue]) -> AttributedString {
        var out = AttributedString()
        for p in parts {
            var a = AttributedString(p["t"].string)
            if p["hit"].bool {
                a.foregroundColor = .primary
                a.backgroundColor = Color.accentColor.opacity(0.25)
                a.inlinePresentationIntent = .stronglyEmphasized
            }
            out += a
        }
        return out
    }

    /// Today / This week / Earlier, by when each chat was last used.
    static func sections(_ rows: [PlayValue], today: Date) -> [(String, [PlayValue])] {
        let f = DateFormatter()
        f.dateFormat = "yyyy-MM-dd"
        f.locale = Locale(identifier: "en_US_POSIX")
        let day = Calendar.current.startOfDay(for: today)
        var by: [String: [PlayValue]] = [:]
        for r in rows {
            let when = f.date(from: String(r["updated_at"].string.prefix(10)))
            let ago = when.map { Calendar.current.dateComponents([.day], from: $0, to: day).day ?? 99 } ?? 99
            by[ago <= 0 ? "Today" : ago < 7 ? "This week" : "Earlier", default: []].append(r)
        }
        return ["Today", "This week", "Earlier"].compactMap { k in by[k].map { (k, $0) } }
    }

    /// Each chat with how deep it sits: a branch under the chat it came from, when that one is here.
    static func nested(_ rows: [PlayValue]) -> [(PlayValue, Int)] {
        let ids = Set(rows.map { $0["id"].string })
        var kids: [String: [PlayValue]] = [:]
        var tops: [PlayValue] = []
        for r in rows {
            let up = r["branch_of"].string
            if !up.isEmpty && up != r["id"].string && ids.contains(up) { kids[up, default: []].append(r) } else { tops.append(r) }
        }
        var out: [(PlayValue, Int)] = []
        var seen = Set<String>()
        func walk(_ r: PlayValue, _ depth: Int) {
            let id = r["id"].string
            guard !seen.contains(id), depth < 8 else { return }
            seen.insert(id)
            out.append((r, depth))
            for k in kids[id] ?? [] { walk(k, depth + 1) }
        }
        tops.forEach { walk($0, 0) }
        for r in rows where !seen.contains(r["id"].string) { out.append((r, 0)) }   // a loop: drawn flat
        return out
    }

    struct Folder { let id: String; let name: String; let depth: Int }

    /// Every folder, each under the one it is in, for "Move to".
    static func flat(_ folders: [PlayValue], up: String, depth: Int) -> [Folder] {
        guard depth < 9 else { return [] }
        var out: [Folder] = []
        for f in folders where f["parent"].string == up {
            out.append(Folder(id: f["id"].string, name: f["name"].string, depth: depth))
            out += flat(folders, up: f["id"].string, depth: depth + 1)
        }
        return out
    }
}
