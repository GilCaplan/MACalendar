import SwiftUI

/// One playground tab, drawn from its description (T9c): the blocks in order,
/// each through `PlayBlocks.registry`. It draws the phone's copy at once and
/// asks the Mac for a fresh one behind it, so it works on a train.
struct PlaygroundTabView: View {
    /// a folding heading's id -> shown (this view's; starts as its description says)
    @State private var folds: [String: Bool] = [:]
    /// a switch's id -> the option shown (Today / General)
    @State private var switches: [String: Int] = [:]
    /// the drawn page's height and the screen's, so Back to top shows only
    /// when there is somewhere to come back from
    @State private var contentHeight: CGFloat = 0
    @State private var viewportHeight: CGFloat = 0

    /// The switch (and its option) a block belongs to, if any.
    static func switched(_ key: String, in blocks: [PlayValue]) -> (String, Int)? {
        for (i, b) in blocks.enumerated() where b["type"].string == "segments" {
            for (n, o) in b["options"].array.enumerated() where o["show"].array.contains(where: { $0.string == key }) {
                return (b["id"].string.isEmpty ? String(i) : b["id"].string, n)
            }
        }
        return nil
    }

    private func isOpen(_ key: String, _ heading: PlayValue) -> Bool {
        folds[key] ?? (heading["fold"].string == "open")
    }

    /// The folding heading a block sits under (up to the next heading), if any.
    static func section(of i: Int, in blocks: [PlayValue]) -> (key: String, block: PlayValue)? {
        var j = i - 1
        while j >= 0 {
            let b = blocks[j]
            if b["type"].string == "heading" && !b["sub"].bool {    // a sub heading stays inside the fold
                guard ["open", "closed"].contains(b["fold"].string) else { return nil }
                return (b["id"].string.isEmpty ? String(j) : b["id"].string, b)
            }
            j -= 1
        }
        return nil
    }

    /// A tab long enough to want a way back up: a text to read, or ten blocks or more.
    /// Mark as read at the foot of a reading: the day its section is for (the
    /// reading's day, turning over at its hour) and whether it is marked already;
    /// nil when the tab has no marks for a reading or nothing to read today.
    /// The panel's `_mark_read_button` says the same on the computer.
    static func footMark(_ tab: PlayValue, _ data: PlayValue)
        -> (day: String, field: String, set: String, done: Bool, row: String)? {
        guard let spec = tab["blocks"].array.first(where: {
            $0["type"].string == "day_marks" && !$0["reads"].string.isEmpty
        }) else { return nil }
        let text = data[spec["reads"].string], marks = data[spec["id"].string]
        let day = text["day"].string.isEmpty ? marks["today"].string : text["day"].string
        guard !text["items"].array.isEmpty, !day.isEmpty else { return nil }
        let got = marks["days"].array.first { $0["date"].string == day }
        let done = got?["done"].bool ?? false, row = got?["row"].string ?? ""
        return (day, spec["field"].string, spec["set"].string, done && !row.isEmpty, row)
    }

    static func isLong(_ tab: PlayValue) -> Bool {
        let blocks = tab["blocks"].array
        return blocks.count >= 10 || blocks.contains { $0["type"].string == "text_pair" }
    }

    let name: String
    @EnvironmentObject var api: APIClient
    @ObservedObject private var store = PlaygroundStore.shared
    /// This tab's own view: a change to another tab no longer redraws this one.
    @ObservedObject private var watch: PlaygroundStore.TabWatch

    init(name: String) {
        self.name = name
        _watch = ObservedObject(wrappedValue: PlaygroundStore.shared.watch(name))
    }

    /// One block's doors: its data, and how it asks and acts.
    private func context(_ block: PlayValue, _ data: PlayValue, _ set: String, _ tab: PlayValue) -> PlayBlockContext {
        let fields = tab["fields"].array
        return PlayBlockContext(
            block: block, data: data,
            fields: set.isEmpty ? fields : tab["sets"][set].array,
            act: { action, values, rowId in
                Task { await store.act(tab: name, action: action, values: values,
                                       rowId: rowId, recordSet: set, api: api) }
            },
            ask: { action, values, rowId, reload in
                await store.ask(tab: name, action: action, values: values, rowId: rowId,
                                recordSet: set, reload: reload, api: api)
            },
            askIn: { other, action, values, rowId in
                await store.ask(tab: name, action: action, values: values, rowId: rowId,
                                recordSet: other, reload: false, api: api)
            },
            fieldsOf: { other in other.isEmpty ? fields : tab["sets"][other].array },
            tab: name)
    }

    /// The tab is one conversation: it takes the whole screen, its box at the bottom.
    static func isChat(_ tab: PlayValue) -> Bool {
        tab["blocks"].array.count == 1 && tab["blocks"].array[0]["type"].string == "chat"
    }

    var body: some View {
        let view = store.view(name)
        let tab = view["tab"]
        let data = view["data"]
        let fields = tab["fields"].array
        StackNavigation {
            Group {
            if Self.isChat(tab) {
                let block = tab["blocks"].array[0]
                VStack(alignment: .leading, spacing: 6) {
                    if let why = store.refusal {
                        Text(verbatim: why).font(.footnote).foregroundColor(.red)
                            .accessibilityIdentifier("pg-refusal")
                    }
                    PlayChat(ctx: context(block, data[block["id"].string.isEmpty ? "0" : block["id"].string], "", tab), fills: true)
                }
                .padding(.horizontal)
            } else {
            ScrollViewReader { proxy in
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    Color.clear.frame(height: 0).id("pg-top")
                    if let why = store.refusal {
                        Text(verbatim: why).font(.footnote).foregroundColor(.red)
                            .accessibilityIdentifier("pg-refusal")
                    }
                    if view.isNull {
                        Text("This tab hasn't been loaded on this phone yet. It will be once \(Hub.the) answers.")
                            .foregroundColor(.secondary)
                    }
                    ForEach(Array(tab["blocks"].array.enumerated()), id: \.offset) { i, block in
                        let key = block["id"].string.isEmpty ? String(i) : block["id"].string
                        let fold = Self.section(of: i, in: tab["blocks"].array)
                        if block["type"].string == "segments" {
                            // Today / General / Ideas / a person's own lists: one option's blocks shown
                            // at a time, each with its count; past four options a menu, not a row
                            let picker = Picker("", selection: Binding(get: { switches[key] ?? 0 }, set: { switches[key] = $0 })) {
                                ForEach(Array(block["options"].array.enumerated()), id: \.offset) { n, o in
                                    let count = o["show"].array.reduce(0) { $0 + data[$1.string]["items"].array.count }
                                    Text(verbatim: "\(o["label"].string) · \(count)").tag(n)
                                }
                            }
                            if block["options"].array.count > 4 {
                                picker.pickerStyle(.menu).accessibilityIdentifier("pg-switch-\(key)")
                            } else {
                                picker.pickerStyle(.segmented).accessibilityIdentifier("pg-switch-\(key)")
                            }
                        } else if let sw = Self.switched(key, in: tab["blocks"].array), (switches[sw.0] ?? 0) != sw.1 {
                            EmptyView()                        // in the option not shown
                        } else if ["open", "closed"].contains(block["fold"].string) {
                            // a folding heading: a tap shows or hides the blocks under it
                            Button {
                                withAnimation { folds[key] = !isOpen(key, block) }
                            } label: {
                                HStack(spacing: 6) {
                                    Image(systemName: isOpen(key, block) ? "chevron.down" : "chevron.right")
                                        .font(.footnote.weight(.semibold))
                                        .foregroundColor(.secondary)
                                    Text(verbatim: block["text"].string).font(.headline)
                                    Spacer()
                                }
                                .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain)
                            .padding(.vertical, 2)
                            .accessibilityIdentifier("pg-fold-\(key)")
                        } else if fold == nil || isOpen(fold!.key, fold!.block) {
                        // a block of another record set reads that set's fields and writes to it
                        let set = block["set"].string
                        PlayBlocks.view(context(block, data[key], set, tab))
                        }
                    }
                    // A long tab (a day's reading) ends with the way back up
                    // and, beside it, the day's reading marked read (Gil, 2026-12-06)
                    if Self.isLong(tab) && contentHeight > viewportHeight * 1.3 {
                        HStack(spacing: 10) {
                            Button {
                                withAnimation { proxy.scrollTo("pg-top", anchor: .top) }
                            } label: {
                                Label("Back to top", systemImage: "arrow.up.to.line")
                                    .frame(maxWidth: .infinity)
                            }
                            .buttonStyle(.bordered)
                            .accessibilityIdentifier("pg-back-to-top")
                            if let m = Self.footMark(tab, data) {
                                Button {
                                    Task {
                                        if m.done {
                                            await store.act(tab: name, action: "rows.delete", values: [:],
                                                            rowId: m.row, recordSet: m.set, api: api)
                                        } else {
                                            await store.act(tab: name, action: "rows.add", values: [m.field: m.day],
                                                            rowId: nil, recordSet: m.set, api: api)
                                        }
                                    }
                                } label: {
                                    Label(m.done ? "Unmark" : "Mark as read",
                                          systemImage: m.done ? "arrow.uturn.backward" : "checkmark")
                                        .frame(maxWidth: .infinity)
                                }
                                .accentProminent()
                                .accessibilityIdentifier("pg-foot-mark-read")
                            }
                        }
                        .padding(.top, 8)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding()
                .background(GeometryReader { g in
                    Color.clear.preference(key: PlayHeightKey.self, value: g.size.height)
                })
            }
            .onPreferenceChange(PlayHeightKey.self) { contentHeight = $0 }
            .background(GeometryReader { g in
                Color.clear.onAppear { viewportHeight = g.size.height }
                    .onChange(of: g.size.height) { viewportHeight = $0 }
            })
            // An event's "Show in Tasks" (TASKS 70): scroll to the to-do's card.
            // A done one or a filter that hides it leaves the tab where it is.
            .onReceive(TaskFocus.shared.$todoId) { id in
                guard name == "tasks", let id else { return }
                TaskFocus.shared.todoId = nil
                // the task's list shown first (Today / General)
                for (k, v) in data.object where v["items"].array.contains(where: { $0["id"].string == String(id) }) {
                    if let sw = Self.switched(k, in: tab["blocks"].array) { switches[sw.0] = sw.1 }
                }
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) {
                    withAnimation { proxy.scrollTo("item-\(id)", anchor: .center) }
                }
            }
            }
            // the keyboard goes down when the page is dragged, and has a Done above it
            .scrollDismissesKeyboard(.interactively)
            .toolbar {
                ToolbarItemGroup(placement: .keyboard) {
                    Spacer()
                    Button("Done") {
                        UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder),
                                                        to: nil, from: nil, for: nil)
                    }
                }
            }
            .refreshable { await store.refreshView(name, api: api) }
            // A fetch that failed while the hub was restarting left the tab stale:
            // reload when it comes back, as the hand-built Tasks screen did.
            .onChange(of: api.refreshTick) { _ in Task { await store.refreshView(name, api: api) } }
            // Tasks kept its voice button when it became a description; a command
            // that wrote a to-do reloads the tab (iOS reloads only what changed).
            .overlay(alignment: .bottom) {
                if name == "tasks" {
                    VoiceButton(onRefresh: { refresh in
                        if refresh == "todos" || refresh == "both" {
                            Task { await store.refreshView(name, api: api) }
                        }
                    })
                    .padding(.bottom, 24)
                }
            }
            }
            }
            .navigationTitle(Text(verbatim: tab["label"].string.isEmpty ? name : tab["label"].string))
            // inline: the large title's empty band sat between the title and the first block
            .navigationBarTitleDisplayMode(.inline)
        }
        .task { await store.refreshView(name, api: api) }
    }
}

/// The drawn height of a playground tab's page (for Back to top).
private struct PlayHeightKey: PreferenceKey {
    static var defaultValue: CGFloat = 0
    static func reduce(value: inout CGFloat, nextValue: () -> CGFloat) { value = max(value, nextValue()) }
}
