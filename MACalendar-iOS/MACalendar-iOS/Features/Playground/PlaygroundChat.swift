import SwiftUI
import UIKit

/// Ask (T25, the Mac's `chat_block.Chat`): the conversation, what it is doing
/// step by step while it answers, the days behind an answer one tap away, a
/// proposed change as a button that sends the command to the engine like typed
/// text, and the conversations and settings in one menu. An answer is written on
/// the hub in the background, so while one is, this asks again every second
/// and draws what it has.
///
/// Data can be PICKED for a question (days, tabs, tags, words): the model then
/// gets those rows and no tools (`do: look` lists what it finds, after every change).
/// `/action` and the like go to the engine as typed text; the hub says so with `run`.
struct PlayChat: View {
    let ctx: PlayBlockContext
    /// alone on its tab: the conversation scrolls, the box stays at the bottom, and
    /// the conversation's name is the page's title
    var fills = false
    @EnvironmentObject var api: APIClient
    @State private var shown: PlayValue?
    @State private var text = ""
    @State private var note = ""
    @State private var showSettings = false
    @State private var traits = ""
    @State private var confirmed: Set<String> = []
    @State private var picking = false
    @State private var span = PlayChat.spans[0]
    @State private var from = Date()
    @State private var to = Calendar.current.date(byAdding: .day, value: 6, to: Date()) ?? Date()
    @State private var pickTabs: Set<String>?
    @State private var pickTags: Set<String> = []
    @State private var words = ""
    @State private var found: PlayValue?
    @State private var foundShut = false
    /// answers whose steps are all open, and answers whose days are
    @State private var openHow: Set<Int> = []
    /// The answer being written: every step, not the last three. Shut again once it is there.
    @State private var openNow: Set<Int> = []
    @State private var openDays: Set<Int> = []
    /// the question being asked again in other words
    @State private var editing: Int?
    @State private var renaming = false
    @State private var newName = ""
    @State private var deleting = false
    /// polls in a row nobody answered
    @State private var missed = 0
    @FocusState private var typing: Bool

    private var data: PlayValue { shown ?? ctx.data }
    private var thinking: Bool { data["thinking"].bool }
    /// asked with one tap when a conversation is empty (the Mac's SUGGESTIONS)
    static let suggestions = ["What's on this week?", "When am I free tomorrow?", "What's due soon?",
                              "What should I do first today?"]
    static let pollSeconds: UInt64 = 1_000_000_000
    /// steps shown while it works; the rest open with a tap (the Mac's LAST)
    static let last = 3
    static let spans = ["Next 7 days", "Today", "Next 30 days", "Last 7 days", "Last 30 days", "Other days"]

    // MARK: talking to the hub

    private func query(_ values: [String: Any]) async {
        var v = values
        if v["chat"] == nil { v["chat"] = data["chat"].string }
        if ["send", "edit"].contains(v["do"] as? String ?? "") { v["runs"] = true }
        if let got = await ctx.ask("chat.query", v, ctx.block["id"].string, false) {
            missed = 0
            shown = got
            traits = got["settings"]["traits"].string
            let run = got["run"]
            if !run["command"].string.isEmpty {
                Task { await pass(run["command"].string, turn: Self.id(run), chat: got["chat"].string) }
            }
        } else {
            missed += 1
        }
    }

    /// A slash command, to the engine as typed text; what it said is written under it.
    private func pass(_ command: String, turn: Int, chat: String) async {
        var said = "It did not get there, so nothing was changed."
        if let r = try? await api.sendText(command, input: "text") { said = Self.engineSaid(r) }
        await query(["do": "ran", "chat": chat, "id": turn, "text": said])
    }

    /// The engine's answer in words. A command that changed nothing can come back silent.
    static func engineSaid(_ r: VoiceResponse) -> String {
        if !r.message.isEmpty { return r.message }
        return r.actions.isEmpty ? "Nothing was changed. Try saying it another way." : "Done."
    }

    /// The commands the words in the box could be, while one is typed.
    private var offers: [PlayValue] {
        guard text.hasPrefix("/"), !text.contains(" ") else { return [] }
        let typed = text.dropFirst().lowercased()
        return data["options"]["commands"].array.filter { $0["name"].string.hasPrefix(typed) }
    }

    /// While an answer is being written, ask again until it is there.
    private func poll() async {
        while thinking {
            try? await Task.sleep(nanoseconds: Self.pollSeconds)
            if Task.isCancelled { return }
            await query(["do": "open"])
        }
    }

    private func run(_ values: [String: Any]) {
        note = ""
        Task { await query(values); await poll() }
    }

    private func send(_ suggested: String = "") {
        let q = (suggested.isEmpty ? text : suggested).trimmingCharacters(in: .whitespacesAndNewlines)
        guard !q.isEmpty, !thinking else { return }
        var asked: [String: Any] = ["do": "send", "text": q]
        if let id = editing {
            asked = ["do": "edit", "id": id, "text": q]
        } else if picking {
            guard !ticked.isEmpty else { note = "Tick what to look in first."; return }
            asked["pick"] = pick
        }
        text = ""
        editing = nil
        run(asked)
    }

    /// Takes the question back, whether it waits for a card or is being answered.
    private func stop() {
        guard let t = data["turns"].array.last(where: { Self.busy($0) }) else { return }
        run(["do": "remove", "kind": "ask", "id": Self.id(t)])
    }

    /// A proposed change, to the engine as typed text (read on the phone
    /// first when paired, like anything typed); its reply said.
    private func confirm(_ command: String) {
        Task {
            do {
                let r = try await api.sendText(command, input: "text")
                confirmed.insert(command)
                note = Self.engineSaid(r)
            } catch {
                note = "Not sent: \(error.localizedDescription)"
            }
        }
    }

    static func id(_ t: PlayValue) -> Int { Int(t["id"].number ?? 0) }
    static func busy(_ t: PlayValue) -> Bool { ["thinking", "waiting"].contains(t["status"].string) }

    // MARK: the data picked

    /// The tabs ticked for a pick; until one is touched, those Ask may read.
    private var ticked: Set<String> {
        pickTabs ?? Set(data["options"]["tabs"].array.filter { $0["on"].bool }.map { $0["name"].string })
    }

    private var pick: [String: Any] {
        let d = Self.days(span, today: Date()) ?? (from, to)
        return ["from": Self.day(d.0), "to": Self.day(d.1), "words": words.trimmingCharacters(in: .whitespaces),
                "tabs": Array(ticked), "tags": Array(pickTags)]
    }

    /// The days a span means; nil for "Other days", which are picked by hand.
    static func days(_ span: String, today: Date) -> (Date, Date)? {
        func off(_ n: Int) -> Date { Calendar.current.date(byAdding: .day, value: n, to: today) ?? today }
        switch span {
        case "Today": return (today, today)
        case "Next 7 days": return (today, off(6))
        case "Next 30 days": return (today, off(29))
        case "Last 7 days": return (off(-6), today)
        case "Last 30 days": return (off(-29), today)
        default: return nil
        }
    }

    static func day(_ d: Date) -> String {
        let f = DateFormatter()
        f.calendar = Calendar(identifier: .gregorian)
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd"
        return f.string(from: d)
    }

    /// What a pick finds, before anything is asked. A short wait first, so typing
    /// a word is one look; a newer change cancels this one (`.task(id:)`).
    private func look() async {
        try? await Task.sleep(nanoseconds: 300_000_000)
        guard !Task.isCancelled, !ticked.isEmpty else { return }
        guard let got = await ctx.ask("chat.query", ["do": "look", "chat": data["chat"].string, "pick": pick],
                                      ctx.block["id"].string, false), !Task.isCancelled else { return }
        found = got["look"]["cards"].isNull ? nil : got["look"]["cards"]
    }

    /// Changes whenever the pick does.
    private var pickKey: String {
        "\(span) \(span == "Other days" ? Self.day(from) + Self.day(to) : "") \(ticked.sorted()) \(pickTags.sorted()) \(words)"
    }

    // MARK: the screen

    @ViewBuilder var body: some View {
        if fills {
            page.toolbar {
                ToolbarItem(placement: .navigationBarLeading) { more }
                ToolbarItem(placement: .principal) { chats }
                ToolbarItem(placement: .navigationBarTrailing) { new }
            }
        } else {
            VStack(alignment: .leading, spacing: 10) {
                HStack { more; Spacer(); chats; Spacer(); new }
                page
            }
        }
    }

    private var page: some View {
        VStack(alignment: .leading, spacing: 8) {
            if fills {
                ScrollViewReader { proxy in
                    ScrollView { conversation }
                        .scrollDismissesKeyboard(.interactively)
                        .onAppear { proxy.scrollTo("pg-chat-end", anchor: .bottom) }
                        .onChange(of: "\(data["turns"].array.count) \(thinking) \(data["chat"].string)") { _ in
                            withAnimation { proxy.scrollTo("pg-chat-end", anchor: .bottom) }
                        }
                }
            } else {
                conversation
            }
            if let said = foot {
                Text(verbatim: said).font(.caption).foregroundColor(.secondary)
                    .frame(maxWidth: .infinity)
                    .accessibilityIdentifier("pg-chat-note")
            }
            composer
        }
        .padding(.bottom, fills ? 8 : 0)
        .task { traits = data["settings"]["traits"].string; await poll() }
        .sheet(isPresented: $showSettings) { settings }
        .alert("Name this conversation", isPresented: $renaming) {
            TextField("Name", text: $newName)
            Button("Save") { run(["do": "rename", "title": newName]) }
            Button("Cancel", role: .cancel) {}
        }
        .confirmationDialog("Delete this conversation?", isPresented: $deleting, titleVisibility: .visible) {
            Button("Delete", role: .destructive) { run(["do": "delete"]) }
        }
    }

    /// One line above the box, only when there is something to say.
    private var foot: String? {
        if missed >= 3 { return "Can't reach \(Hub.the). It keeps trying." }
        if !note.isEmpty { return note }
        if editing != nil { return "Asked again in a new conversation; this one is kept." }
        return thinking || !data["using"].string.isEmpty || data.isNull ? nil : "The model is away."
    }

    /// Everything about this conversation, and the settings.
    private var more: some View {
        let some = !data["turns"].array.isEmpty && !thinking
        return Menu {
            Button { showSettings = true } label: { Label("Settings", systemImage: "slider.horizontal.3") }
                .accessibilityIdentifier("pg-chat-settings-toggle")
            Menu { chatList } label: { Label("Conversations", systemImage: "clock.arrow.circlepath") }
            Divider()
            Button { newName = title; renaming = true } label: { Label("Rename", systemImage: "pencil") }.disabled(!some)
            Button { UIPasteboard.general.string = whole; note = "Copied." } label: {
                Label("Copy the conversation", systemImage: "doc.on.doc")
            }.disabled(!some)
            Button(role: .destructive) { deleting = true } label: { Label("Delete", systemImage: "trash") }.disabled(!some)
                .accessibilityIdentifier("pg-chat-delete")
        } label: { Image(systemName: "ellipsis.circle") }
            .accessibilityLabel("This conversation, and Ask's settings")
            .accessibilityIdentifier("pg-chat-more")
    }

    private var whole: String {
        data["turns"].array.filter { !$0["text"].string.isEmpty }
            .map { ($0["role"].string == "user" ? "You: " : "Ask: ") + $0["text"].string }.joined(separator: "\n\n")
    }

    private var chatList: some View {
        ForEach(data["chats"].array.indices, id: \.self) { i in
            let c = data["chats"].array[i]
            Button { run(["do": "open", "chat": c["id"].string]) } label: {
                let name = c["title"].string.isEmpty ? "New conversation" : String(c["title"].string.prefix(60))
                if c["id"].string == data["chat"].string { Label(name, systemImage: "checkmark") } else { Text(verbatim: name) }
            }
        }
    }

    private var chats: some View {
        Menu { chatList } label: {
            HStack(spacing: 4) {
                Text(verbatim: title).font(.headline).lineLimit(1)
                Image(systemName: "chevron.down").font(.caption2.weight(.semibold))
            }
            .foregroundColor(.primary)
        }
        .accessibilityIdentifier("pg-chat-list")
    }

    private var new: some View {
        Button { run(["do": "new"]) } label: { Image(systemName: "square.and.pencil") }
            .accessibilityLabel("New conversation")
            .accessibilityIdentifier("pg-chat-new")
    }

    /// The name of the conversation that is open.
    private var title: String {
        let c = data["chats"].array.first { $0["id"].string == data["chat"].string }
        let name = c?["title"].string ?? ""
        return name.isEmpty ? "New conversation" : name
    }

    // MARK: the conversation

    @ViewBuilder private var conversation: some View {
        let turns = data["turns"].array
        VStack(alignment: .leading, spacing: 18) {
            if !data["summary"].string.isEmpty {
                Text(verbatim: "Earlier turns are folded into notes, to keep the model fast:\n" + data["summary"].string)
                    .font(.caption).foregroundColor(.secondary)
            }
            if turns.isEmpty { hello }
            ForEach(turns.indices, id: \.self) { i in
                if turns[i]["role"].string == "user" { asked(turns[i]) } else { answer(turns[i], last: i == turns.count - 1) }
            }
            if !thinking, turns.last?["aside"].string.isEmpty == true { askNext }
            goBack
            alsoWaiting
            Color.clear.frame(height: 1).id("pg-chat-end")
        }
        .padding(.top, 8)
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    /// An empty conversation: what to ask, one tap away.
    private var hello: some View {
        VStack(spacing: 12) {
            Text("What do you want to know?").font(.title2.bold())
            Text("It looks at your own data, and changes nothing until you say so.")
                .font(.footnote).foregroundColor(.secondary)
            ForEach(Self.suggestions, id: \.self) { s in
                Button { send(s) } label: {
                    Text(verbatim: s).font(.subheadline)
                        .padding(.horizontal, 16).padding(.vertical, 9)
                        .background(Capsule().stroke(Color.secondary.opacity(0.35)))
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("pg-chat-suggestion")
            }
        }
        .multilineTextAlignment(.center)
        .frame(maxWidth: .infinity)
        .padding(.top, fills ? 90 : 12)
    }

    /// A question: a solid bubble, and asking it again in other words.
    private func asked(_ t: PlayValue) -> some View {
        HStack(alignment: .center, spacing: 6) {
            Spacer(minLength: 36)
            Button { editing = Self.id(t); text = t["text"].string; typing = true } label: {
                Image(systemName: "pencil").font(.body.weight(.semibold)).foregroundColor(.secondary).padding(6)
            }
            .buttonStyle(.plain)
            .disabled(thinking)
            .accessibilityLabel("Ask this again in other words")
            .accessibilityIdentifier("pg-chat-edit")
            VStack(alignment: .leading, spacing: 3) {
                if !t["picked"].string.isEmpty {
                    Text(verbatim: "With " + t["picked"].string).font(.caption)
                }
                Text(verbatim: t["text"].string).textSelection(.enabled)
            }
            .foregroundColor(Theme.onAccent)
            .padding(.horizontal, 14).padding(.vertical, 10)
            .background(UnevenRoundedRectangle(topLeadingRadius: 18, bottomLeadingRadius: 18,
                                               bottomTrailingRadius: 6, topTrailingRadius: 18).fill(Color.accentColor))
        }
    }

    @ViewBuilder private func answer(_ t: PlayValue, last: Bool) -> some View {
        let id = Self.id(t)
        VStack(alignment: .leading, spacing: 10) {
            if !t["text"].string.isEmpty {
                Text(verbatim: t["text"].string).textSelection(.enabled)
            }
            if Self.busy(t) {
                working(t)
            } else {
                ForEach(t["proposals"].array.indices, id: \.self) { i in
                    let command = t["proposals"].array[i].string
                    Button { confirm(command) } label: { Text(verbatim: "Do it: \(command.prefix(80))") }
                        .accentProminent()
                        .disabled(confirmed.contains(command))
                        .accessibilityIdentifier("pg-chat-confirm")
                }
                if !t["cards"].isNull { days(t["cards"], id) }
                under(t, id, last)
                if openHow.contains(id) { steps(t["trace"].array, all: true) }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    // MARK: while it works, and how it did

    /// The last three steps, or all of them with what each found; Cancel beside.
    @ViewBuilder private func working(_ t: PlayValue) -> some View {
        let id = Self.id(t), all = openNow.contains(id), trace = t["trace"].array
        if trace.isEmpty { Text("Starting…").font(.subheadline).foregroundColor(.secondary) }
        steps(all ? trace : Array(trace.suffix(Self.last)), all: all)
        fold(all ? "Show less" : "Show every step", open: all, name: "pg-chat-how") { flip(&openNow, id) }
    }

    private func steps(_ trace: [PlayValue], all: Bool) -> some View {
        VStack(alignment: .leading, spacing: 9) {
            ForEach(trace.indices, id: \.self) { i in step(trace[i], all: all) }
        }
    }

    /// One step: a tick, or a dot while it runs, its seconds, and what it found.
    @ViewBuilder private func step(_ s: PlayValue, all: Bool) -> some View {
        let running = s["state"].string != "done"
        let secs = s["secs"].number ?? 0
        let more = s["more"].array.map(\.string)
        HStack(alignment: .top, spacing: 9) {
            Group {
                if running, s["state"].string != "waiting" {
                    ProgressView().controlSize(.mini).tint(Theme.accentText)
                } else {
                    Image(systemName: running ? "clock" : "checkmark").font(.system(size: running ? 14 : 11, weight: .semibold))
                }
            }
            .foregroundColor(Theme.accentText)
            .frame(width: 16, height: 20)
            VStack(alignment: .leading, spacing: 3) {
                Text(verbatim: s["say"].string).font(.subheadline)
                    .foregroundColor(running ? .primary : .secondary)
                if !more.isEmpty, all || running {
                    Text(verbatim: (all ? more : Array(more.suffix(1))).joined(separator: "\n"))
                        .font(.caption).foregroundColor(.secondary)
                }
                if !s["note"].string.isEmpty {
                    Text(verbatim: s["note"].string).font(.caption)
                        .foregroundColor(s["stuck"].bool ? .orange : .secondary)
                }
            }
            Spacer(minLength: 6)
            if running || secs >= 0.5 {
                Text(verbatim: running || secs >= 10 ? "\(Int(secs)) s" : String(format: "%.1f s", secs))
                    .font(.caption.monospacedDigit()).foregroundColor(.secondary)
                    .padding(.top, 3)
            }
            if running {
                Button("Cancel") { stop() }
                    .font(.subheadline.weight(.semibold)).foregroundColor(Theme.accentText)
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("pg-chat-cancel")
            }
        }
    }

    private func flip(_ kept: inout Set<Int>, _ id: Int) {
        if kept.contains(id) { kept.remove(id) } else { kept.insert(id) }
    }

    private func fold(_ said: String, open: Bool, name: String, _ tap: @escaping () -> Void) -> some View {
        Button { withAnimation { tap() } } label: {
            HStack(spacing: 5) {
                Text(verbatim: said)
                Image(systemName: open ? "chevron.up" : "chevron.down").font(.caption2)
            }
            .font(.footnote).foregroundColor(.secondary)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier(name)
    }

    // MARK: under an answer

    /// The answer's list: a tap opens it, one card a day.
    @ViewBuilder private func days(_ c: PlayValue, _ id: Int) -> some View {
        let open = openDays.contains(id)
        Button { withAnimation { flip(&openDays, id) } } label: {
            HStack(spacing: 5) {
                Text(verbatim: (open ? "Hide " : "Show ") + c["count"].string)
                Image(systemName: open ? "chevron.up" : "chevron.down").font(.caption)
            }
            .font(.subheadline.weight(.semibold)).foregroundColor(Theme.accentText)
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("pg-chat-show")
        if open {
            ForEach(c["groups"].array.indices, id: \.self) { i in dayCard(c["groups"].array[i]) }
            if let left = c["left"].number, left > 0 {
                Text(verbatim: "and \(Int(left)) more").font(.caption).foregroundColor(.secondary)
            }
        }
    }

    private func dayCard(_ g: PlayValue, on ground: Color = Color(.secondarySystemBackground)) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            FlowLayout(spacing: 7) {
                Text(verbatim: g["title"].string).font(.subheadline.weight(.bold))
                ForEach(g["tags"].array.indices, id: \.self) { i in
                    Text(verbatim: g["tags"].array[i].string).font(.caption)
                        .padding(.horizontal, 9).padding(.vertical, 2)
                        .background(Capsule().fill(Color.secondary.opacity(0.18)))
                }
            }
            ForEach(g["rows"].array.indices, id: \.self) { i in
                let r = g["rows"].array[i]
                HStack(alignment: .firstTextBaseline, spacing: 10) {
                    if !r["at"].string.isEmpty {
                        Text(verbatim: r["at"].string).font(.footnote.monospacedDigit()).foregroundColor(.secondary)
                            .frame(width: 42, alignment: .leading)
                    }
                    // a Hebrew title starts beside its time like any other
                    Text(verbatim: r["title"].string).font(.subheadline)
                        .multilineTextAlignment(.leading)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    if !r["to"].string.isEmpty {
                        Text(verbatim: "to " + r["to"].string).font(.footnote.monospacedDigit()).foregroundColor(.secondary)
                    }
                }
            }
        }
        .padding(13)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 14).fill(ground))
    }

    /// The days it covers, how it got there, and what can be done with it.
    @ViewBuilder private func under(_ t: PlayValue, _ id: Int, _ last: Bool) -> some View {
        let secs = Int(t["secs"].number ?? 0), open = openHow.contains(id)
        FlowLayout(spacing: 12) {
            ForEach([t["cards"]["count"].string, t["cards"]["span"].string].filter { !$0.isEmpty }, id: \.self) { words in
                Button { withAnimation { flip(&openDays, id) } } label: {
                    Text(verbatim: words).font(.caption)
                        .padding(.horizontal, 10).padding(.vertical, 5)
                        .background(Capsule().stroke(Color.secondary.opacity(0.35)))
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("pg-chat-span")
            }
            if !t["trace"].array.isEmpty {
                fold("How it answered" + (secs > 0 && !open ? ", \(secs) s" : ""), open: open, name: "pg-chat-how") {
                    flip(&openHow, id)
                }
                .padding(.vertical, 5)
            }
            small("doc.on.doc", "Copy this answer", "pg-chat-copy") {
                UIPasteboard.general.string = t["text"].string
                note = "Copied."
            }
            if last, t["aside"].string.isEmpty {
                small("arrow.clockwise", "Write this answer again", "pg-chat-retry") { run(["do": "retry"]) }.disabled(thinking)
            }
            if t["status"].string == "done" {
                small("arrow.triangle.branch", "Go on from here in a new conversation", "pg-chat-fork") {
                    run(["do": "fork", "id": id])
                }.disabled(thinking)
            }
        }
    }

    private func small(_ icon: String, _ said: String, _ name: String, _ tap: @escaping () -> Void) -> some View {
        Button(action: tap) {
            Image(systemName: icon).font(.footnote).foregroundColor(.secondary)
                .frame(width: 28, height: 26).contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(said)
        .accessibilityIdentifier(name)
    }

    /// Two or three things to ask after the last answer.
    @ViewBuilder private var askNext: some View {
        let next = data["next"].array.map(\.string)
        if !next.isEmpty {
            FlowLayout(spacing: 8) {
                ForEach(next, id: \.self) { q in
                    Button { send(q) } label: {
                        Text(verbatim: q).font(.footnote).foregroundColor(Theme.accentText)
                            .padding(.horizontal, 13).padding(.vertical, 7)
                            .background(Capsule().stroke(Color.accentColor))
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("pg-chat-next")
                }
            }
        }
    }

    /// A branch nothing has been said in yet can be taken back.
    @ViewBuilder private var goBack: some View {
        let before = data["before"].string
        if !before.isEmpty {
            HStack(spacing: 10) {
                Text(verbatim: "A branch of \u{201C}\(before.prefix(40))\u{201D}").font(.caption).foregroundColor(.secondary)
                Button { run(["do": "back"]) } label: {
                    Label("Go back", systemImage: "arrow.uturn.backward")
                        .font(.footnote.weight(.semibold)).foregroundColor(Theme.accentText)
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("pg-chat-back")
            }
        }
    }

    /// What else waits for the model: saved commands, and questions of other
    /// conversations. This one's own is already said under its question.
    @ViewBuilder private var alsoWaiting: some View {
        let here = Set(data["turns"].array.map(Self.id))
        let rows = data["queue"].array.filter { $0["kind"].string == "command" || !here.contains(Self.id($0)) }
        ForEach(rows.indices, id: \.self) { i in
            let r = rows[i], command = r["kind"].string == "command"
            HStack(alignment: .top) {
                Text(verbatim: "Also waiting. \(command ? "Command" : "Question"): \(r["text"].string.prefix(120))")
                    .font(.caption).foregroundColor(.secondary)
                Spacer()
                Button("Cancel") { run(["do": "remove", "kind": r["kind"].string, "id": Self.id(r)]) }
                    .font(.caption)
                    .accessibilityIdentifier("pg-chat-queue-remove")
            }
        }
    }

    // MARK: the box

    /// One card: the data picked, when that is open, and the box under it.
    private var composer: some View {
        let empty = !thinking && text.trimmingCharacters(in: .whitespaces).isEmpty
        return VStack(alignment: .leading, spacing: 8) {
            if picking, editing == nil {
                picker.task(id: pickKey) { await look() }
                Divider()
            }
            if !offers.isEmpty { commands }
            HStack(alignment: .bottom, spacing: 8) {
                if editing != nil {
                    Button { editing = nil; text = "" } label: { Image(systemName: "xmark.circle").font(.title3) }
                        .accessibilityLabel("Keep the question as it was")
                } else {
                    Button { withAnimation { picking.toggle() } } label: {
                        Label("Data", systemImage: "magnifyingglass").font(.footnote.weight(.semibold))
                            .foregroundColor(Theme.accentText)
                            .padding(.horizontal, 11).padding(.vertical, 7)
                            .background(Capsule().fill(Color.accentColor.opacity(picking ? 0.3 : 0.16)))
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel("Pick data")
                    .accessibilityIdentifier("pg-chat-pick-toggle")
                }
                TextField(ctx.block["prompt"].string.isEmpty ? "Ask about your days, to-dos or time"
                          : ctx.block["prompt"].string, text: $text, axis: .vertical)
                    .lineLimit(1...4)
                    .focused($typing)
                    .onSubmit { send() }
                    .accessibilityIdentifier("pg-chat-box")
                Button { if thinking { stop() } else { send() } } label: {
                    Image(systemName: thinking ? "stop.circle.fill" : "arrow.up.circle.fill").font(.title2)
                        .foregroundColor(empty ? .secondary : .accentColor)
                }
                .disabled(empty)
                .accessibilityLabel(thinking ? "Stop" : "Send")
                .accessibilityIdentifier("pg-chat-send")
            }
        }
        .foregroundColor(.primary)
        .padding(.horizontal, 12)
        .padding(.vertical, 8)
        .background(RoundedRectangle(cornerRadius: 22).fill(Color(.secondarySystemBackground)))
        .overlay(RoundedRectangle(cornerRadius: 22).stroke(Color.secondary.opacity(0.2)))
    }

    /// The commands, and what each does; a tap writes it, or sends one that needs no more.
    private var commands: some View {
        let list = VStack(alignment: .leading, spacing: 0) {
            ForEach(offers.indices, id: \.self) { i in
                let c = offers[i], name = "/" + c["name"].string
                Button { if c["takes"].string.isEmpty { send(name) ; text = "" } else { text = name + " "; typing = true } } label: {
                    HStack(alignment: .firstTextBaseline, spacing: 10) {
                        Text(verbatim: name).font(.subheadline.weight(.semibold)).foregroundColor(Theme.accentText)
                            .frame(width: 88, alignment: .leading)
                        Text(verbatim: c["about"].string).font(.footnote).foregroundColor(.secondary)
                            .multilineTextAlignment(.leading)
                        Spacer(minLength: 0)
                    }
                    .padding(.vertical, 7).contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("pg-chat-command")
            }
        }
        return Group { if offers.count > 5 { ScrollView { list }.frame(height: 190) } else { list } }
    }

    /// The days, tabs, tags and words a question is asked with, each a small menu.
    private var picker: some View {
        VStack(alignment: .leading, spacing: 8) {
            FlowLayout(spacing: 7) {
                Menu {
                    ForEach(Self.spans, id: \.self) { s in
                        Button { span = s } label: { if s == span { Label(s, systemImage: "checkmark") } else { Text(s) } }
                    }
                } label: { menuChip(span) }
                    .accessibilityIdentifier("pg-chat-pick-days")
                Menu {
                    ForEach(data["options"]["tabs"].array.map { $0["name"].string }, id: \.self) { name in
                        Toggle(name == "tasks" ? "To-dos" : name.capitalized, isOn: Binding(
                            get: { ticked.contains(name) },
                            set: { on in var now = ticked; if on { now.insert(name) } else { now.remove(name) }; pickTabs = now }))
                    }
                } label: { menuChip(ticked.count == 1 ? "1 place" : "\(ticked.count) places") }
                    .accessibilityIdentifier("pg-chat-pick-tabs")
                let tags = data["options"]["tags"].array.map(\.string)
                if !tags.isEmpty {
                    Menu {
                        ForEach(tags, id: \.self) { tag in
                            Toggle(tag, isOn: Binding(
                                get: { pickTags.contains(tag) },
                                set: { on in if on { pickTags.insert(tag) } else { pickTags.remove(tag) } }))
                        }
                    } label: { menuChip(pickTags.isEmpty ? "Any tag" : pickTags.sorted().map { "#" + $0 }.joined(separator: " ")) }
                        .accessibilityIdentifier("pg-chat-pick-tags")
                }
            }
            if span == "Other days" {
                HStack {
                    DatePicker("From", selection: $from, displayedComponents: .date).labelsHidden()
                    Text("to").foregroundColor(.secondary)
                    DatePicker("To", selection: $to, in: from..., displayedComponents: .date).labelsHidden()
                }
            }
            TextField("Only with these words", text: $words)
                .font(.footnote)
                .accessibilityIdentifier("pg-chat-pick-words")
            if ticked.isEmpty {
                Text("Tick what to look in.").font(.footnote).foregroundColor(.secondary)
            } else if let found {
                foundBox(found)
            }
        }
        .padding(.top, 4)
    }

    /// What the pick finds, in the same cards as an answer's days; the arrow shuts it.
    private func foundBox(_ c: PlayValue) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Button { withAnimation { foundShut.toggle() } } label: {
                HStack {
                    Text(verbatim: c["count"].string + ", " + c["span"].string).lineLimit(1)
                    Spacer()
                    Image(systemName: foundShut ? "chevron.down" : "chevron.up").font(.caption)
                }
                .font(.footnote.weight(.semibold)).foregroundColor(Theme.accentText)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("pg-chat-found")
            if !foundShut {
                let groups = c["groups"].array
                if groups.isEmpty {
                    Text("Nothing there. Try other days or places.").font(.footnote).foregroundColor(.secondary)
                } else {
                    ScrollView {
                        VStack(alignment: .leading, spacing: 8) {
                            ForEach(groups.indices, id: \.self) { i in dayCard(groups[i], on: Color(.systemBackground)) }
                            if let left = c["left"].number, left > 0 {
                                Text(verbatim: "and \(Int(left)) more").font(.caption).foregroundColor(.secondary)
                            }
                        }
                    }
                    .frame(height: groups.count == 1 ? 120 : 210)
                }
            }
        }
        .padding(11)
        .background(RoundedRectangle(cornerRadius: 14).fill(Color(.tertiarySystemFill)))
    }

    private func menuChip(_ said: String) -> some View {
        HStack(spacing: 4) {
            Text(verbatim: said).lineLimit(1)
            Image(systemName: "chevron.down").font(.caption2)
        }
        .font(.footnote).foregroundColor(.primary)
        .padding(.horizontal, 11).padding(.vertical, 6)
        .background(Capsule().stroke(Color.secondary.opacity(0.35)))
    }

    // MARK: settings

    private var settings: some View {
        let s = data["settings"], opts = data["options"]
        return NavigationView {
            Form {
                Section {
                    ForEach([["length", "Answers"], ["persona", "Talks as"], ["model", "Model"]], id: \.self) { pair in
                        let key = pair[0]
                        Picker(pair[1], selection: Binding(get: { s[key].string },
                                                           set: { v in Task { await query(["do": "settings", key: v]) } })) {
                            ForEach(opts[key + "s"].array.map(\.string), id: \.self) { v in
                                let said = opts["said"][v].string
                                Text(verbatim: !said.isEmpty ? said : key == "model" ? v : v.capitalized).tag(v)
                            }
                        }
                    }
                    TextField("In a line, how it should talk", text: $traits)
                        .onSubmit { Task { await query(["do": "settings", "traits": String(traits.prefix(300))]) } }
                }
                Section("It may read") {
                    ForEach(opts["tabs"].array.indices, id: \.self) { i in
                        let tab = opts["tabs"].array[i]
                        Toggle(isOn: Binding(get: { tab["on"].bool },
                                             set: { on in Task { await query(["do": "settings", "tabs": [tab["name"].string: on]]) } })) {
                            VStack(alignment: .leading) {
                                Text(verbatim: tab["name"].string.capitalized)
                                Text(verbatim: tab["about"].string).font(.caption).foregroundColor(.secondary)
                            }
                        }
                    }
                }
            }
            .navigationTitle("Ask")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { showSettings = false } } }
        }
    }
}
