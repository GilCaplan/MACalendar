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
    /// "What MAChatbot can do", part by part, while it is open
    /// the guide's cards, carried INTO the sheet: a sheet opened by a flag drew the list as it was before
    /// it arrived, so it opened empty on the phone (2026-12-22)
    @State private var guideShown: GuideCards?
    struct GuideCards: Identifiable {
        let id = UUID()
        let cards: [PlayValue]
    }
    @Environment(\.colorScheme) private var scheme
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
    /// answers put into Hebrew, shown in the English they were written in (T27)
    @State private var openEnglish: Set<Int> = []
    /// the question being asked again in other words
    @State private var editing: Int?
    @State private var renaming = false
    @State private var newName = ""
    @State private var deleting = false
    /// polls in a row nobody answered
    @State private var missed = 0
    /// /mcp: the look-up form, which look-up, and what is filled in (empty: its own default)
    @State private var lookingUp = false
    @State private var lookupName = ""
    @State private var lookupValues: [String: String] = [:]
    @State private var lookupSwitches: Set<String> = []
    /// the chats sheet (T35), and a message to bring into sight once its chat is open
    @State private var showChats = false
    @State private var focusTurn: Int?
    @State private var filesAt = ""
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
        if let r = try? await api.sendText(command, input: "text") {
            said = Self.engineSaid(r)
            await EggStore.shared.made(Self.madeRows(r), api: api)
        }
        await query(["do": "ran", "chat": chat, "id": turn, "text": said])
    }

    /// The engine's answer in words. A command that changed nothing can come back silent.
    static func engineSaid(_ r: VoiceResponse) -> String {
        if !r.message.isEmpty { return r.message }
        return r.actions.isEmpty ? "Nothing was changed. Try saying it another way." : "Done."
    }

    /// What a command wrote, for the magic words that play for it.
    static func madeRows(_ r: VoiceResponse) -> [(kind: String, id: Int)] {
        (r.committed ?? []).filter { ($0.action ?? "").hasPrefix("create") }.map { (kind: $0.kind, id: $0.id) }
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
        if editing == nil, EggStore.shared.heard(q, bare: true) {      // played, not sent: as everywhere else in the app
            text = ""
            note = "A magic word on its own is only played. Add something to ask about it."
            return
        }
        EggStore.shared.heard(q, bare: false)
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
                ToolbarItem(placement: .navigationBarLeading) { chatsButton }
                ToolbarItem(placement: .principal) { more }
                // the settings in sight, not only in the title's menu: "I don't see
                // chat settings like tone or persona" (Gil, 2026-12-22)
                // a group, so the system spaces them as it spaces any two buttons (Gil: "spacing on
                // top bar in chat tab is awkward", one HStack in one item, 2026-12-22)
                ToolbarItemGroup(placement: .navigationBarTrailing) { settingsButton; new }
            }
        } else {
            VStack(alignment: .leading, spacing: 10) {
                HStack { chatsButton; Spacer(); more; Spacer(); settingsButton; new }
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
                            if let t = focusTurn {                  // a search found it: that message, not the end
                                focusTurn = nil
                                withAnimation { proxy.scrollTo("pg-turn-\(t)", anchor: .top) }
                            } else {
                                withAnimation { proxy.scrollTo("pg-chat-end", anchor: .bottom) }
                            }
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
        .task { traits = data["settings"]["traits"].string; filesAt = data["settings"]["files_at"].string; await poll() }
        .sheet(isPresented: $showSettings) { settings }
        .sheet(isPresented: $showChats) {
            PlayChatsSheet(ask: { v in
                var v = v
                if v["chat"] == nil { v["chat"] = data["chat"].string }
                return await ctx.ask("chat.query", v, ctx.block["id"].string, false)
            }, act: { v in await query(v) }, open: { chat, turn in
                focusTurn = turn
                run(["do": "open", "chat": chat])
            }, current: data["chat"].string)
        }
        .sheet(item: $guideShown) { g in guidePage(g.cards) }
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
            Button { showSettings = true } label: { Label("Chat settings", systemImage: "slider.horizontal.3") }
                .accessibilityIdentifier("pg-chat-settings-toggle")
            Button { Task { await openGuide() } } label: { Label("What MAChatbot can do", systemImage: "sparkles") }
                .accessibilityIdentifier("pg-chat-guide")
            Menu { chatList } label: { Label("Conversations", systemImage: "clock.arrow.circlepath") }
            Divider()
            Button { newName = title; renaming = true } label: { Label("Rename", systemImage: "pencil") }.disabled(!some)
            Button { UIPasteboard.general.string = whole; note = "Copied." } label: {
                Label("Copy the conversation", systemImage: "doc.on.doc")
            }.disabled(!some)
            Button { send("/compact") } label: {
                Label("Shorten for the model" + (full > 0 ? " (\(full)% full)" : ""), systemImage: "arrow.down.right.and.arrow.up.left")
            }.disabled(!some)
                .accessibilityIdentifier("pg-chat-compact")
            Button { send("/clear") } label: { Label("Clear: start a new chat", systemImage: "eraser") }.disabled(!some)
                .accessibilityIdentifier("pg-chat-clear")
            Button(role: .destructive) { deleting = true } label: { Label("Delete", systemImage: "trash") }.disabled(!some)
                .accessibilityIdentifier("pg-chat-delete")
        } label: {
            // the title IS the menu (Gil's pick A, 2026-12-22): one control where there were two
            HStack(spacing: 4) {
                Text(verbatim: title).font(.headline).lineLimit(1)
                Image(systemName: "chevron.down").font(.caption2.weight(.semibold)).foregroundColor(.secondary)
            }
            .foregroundColor(.primary)
            .frame(maxWidth: 170)            // clear of the buttons on both sides
        }
            .accessibilityLabel("\(title): this conversation, and MAChatbot's settings")
            .accessibilityIdentifier("pg-chat-more")
    }

    /// Every chat: search, folders, pinned, Recently deleted (T35).
    private var chatsButton: some View {
        Button { showChats = true } label: { Image(systemName: "sidebar.left") }
            .accessibilityLabel("Your chats")
            .accessibilityIdentifier("pg-chats-open")
    }

    /// How much of what the model can hold this conversation takes, in percent.
    private var full: Int { Int(data["full"].string) ?? 0 }

    private var whole: String {
        data["turns"].array.filter { !$0["text"].string.isEmpty }
            .map { ($0["role"].string == "user" ? "You: " : "MAChatbot: ") + $0["text"].string }.joined(separator: "\n\n")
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

    private var settingsButton: some View {
        Button { showSettings = true } label: { Image(systemName: "slider.horizontal.3") }
            .accessibilityLabel("Chat settings: tone, length, language")
            .accessibilityIdentifier("pg-chat-settings")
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
                DisclosureGroup("What it remembers from earlier") {
                    Text(verbatim: data["summary"].string)
                        .frame(maxWidth: .infinity, alignment: .leading).padding(.top, 6)
                }
                .font(.caption).foregroundColor(.secondary).tint(.secondary)
            }
            if turns.isEmpty { hello }
            ForEach(turns.indices, id: \.self) { i in
                Group {
                    if turns[i]["role"].string == "user" { asked(turns[i]) } else { answer(turns[i], last: i == turns.count - 1) }
                }
                .id("pg-turn-\(Self.id(turns[i]))")
            }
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
            Spacer(minLength: 48)
            bubble(t)
                .contextMenu {                       // hold: no pencil beside every question (pick A)
                    Button { editing = Self.id(t); text = t["text"].string; typing = true } label: {
                        Label("Ask again in other words", systemImage: "pencil")
                    }.disabled(thinking)
                    Button { UIPasteboard.general.string = t["text"].string; note = "Copied." } label: {
                        Label("Copy", systemImage: "doc.on.doc")
                    }
                }
                .accessibilityIdentifier("pg-chat-edit")
                .accessibilityAction(named: "Ask again in other words") {
                    if !thinking { editing = Self.id(t); text = t["text"].string; typing = true }
                }
        }
    }

    private func bubble(_ t: PlayValue) -> some View {
        let l = look("question")
        return VStack(alignment: .leading, spacing: 3) {
            if !t["picked"].string.isEmpty {
                Text(verbatim: "With " + t["picked"].string).font(.caption)
            }
            Text(verbatim: t["text"].string).textSelection(.enabled)
                .fontWeight(l.shape == "plain" ? .semibold : .regular)
        }
        .foregroundColor(l.shape == "plain" ? l.ink : l.accent ? Theme.onAccent : .white)
        .padding(.horizontal, l.shape == "plain" ? 2 : 14).padding(.vertical, l.shape == "plain" ? 2 : 10)
        .background(UnevenRoundedRectangle(topLeadingRadius: l.shape == "bubble" ? 18 : 7, bottomLeadingRadius: l.shape == "bubble" ? 18 : 7,
                                           bottomTrailingRadius: 6, topTrailingRadius: l.shape == "bubble" ? 18 : 7)
            .fill(l.shape == "plain" ? Color.clear : l.solid))
    }

    /// An answer in its own box; its steps and buttons are not part of it.
    @ViewBuilder private func answer(_ t: PlayValue, last: Bool) -> some View {
        let id = Self.id(t)
        VStack(alignment: .leading, spacing: 10) {
            if !t["text"].string.isEmpty { boxed(t, id).contextMenu { answerActions(t, id, last) } }
            if Self.busy(t) {
                working(t)
            } else {
                under(t, id, last)
                if openHow.contains(id) { steps(t["trace"].array, all: true) }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func boxed(_ t: PlayValue, _ id: Int) -> some View {
        let l = look("answer"), box = l.shape == "box"
        let english = t["english"].string
        let words = !english.isEmpty && openEnglish.contains(id) ? english : t["text"].string
        let rtl = words.hasPrefix("\u{200F}")             // put into Hebrew: it reads, and sits, right to left
        return VStack(alignment: .leading, spacing: 10) {
            // leading is the right edge inside a right-to-left environment
            Text(verbatim: words).textSelection(.enabled)
                .multilineTextAlignment(.leading)
                .frame(maxWidth: .infinity, alignment: .leading)
                .environment(\.layoutDirection, rtl ? .rightToLeft : .leftToRight)
            if !Self.busy(t) {
                ForEach(t["proposals"].array.indices, id: \.self) { i in
                    let command = t["proposals"].array[i].string
                    Button { confirm(command) } label: { Text(verbatim: "Do it: \(command.prefix(80))") }
                        .accentProminent()
                        .disabled(confirmed.contains(command))
                        .accessibilityIdentifier("pg-chat-confirm")
                }
                if !t["cards"].isNull { days(t["cards"], id) }
            }
        }
        .padding(.horizontal, box ? 14 : l.shape == "line" ? 13 : 0).padding(.vertical, box ? 12 : 2)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background {
            let shape = UnevenRoundedRectangle(topLeadingRadius: 6, bottomLeadingRadius: 18, bottomTrailingRadius: 18, topTrailingRadius: 18)
            if box {
                shape.fill(l.grey ? Color(.secondarySystemBackground) : l.ink.opacity(scheme == .dark ? 0.14 : 0.08))
                    .overlay(shape.stroke(l.ink.opacity(l.grey ? 0.18 : 0.35)))
            }
        }
        .overlay(alignment: .leading) {
            if l.shape == "line" { Rectangle().fill(l.ink).frame(width: 3) }
        }
    }

    // MARK: how each part looks (features/ask/looks.py; the Mac's _parts_look)

    /// `ink` is the colour on this screen, `solid` the ground white words are read on.
    private struct Look { var shape: String; var ink: Color; var solid: Color; var accent: Bool; var grey: Bool }

    private func look(_ part: String) -> Look {
        let base = ["question": ("bubble", "accent"), "answer": ("plain", "grey"), "steps": ("box", "blue")][part] ?? ("box", "grey")
        let mine = data["settings"]["looks"][part]
        let shape = mine["shape"].string.isEmpty ? base.0 : mine["shape"].string
        let name = mine["colour"].string.isEmpty ? base.1 : mine["colour"].string
        let c = data["options"]["looks"]["colours"].array.first { $0["name"].string == name }
        guard let light = c?["light"].string, let dark = c?["dark"].string, let l = Color(hex: light), let d = Color(hex: dark) else {
            return Look(shape: shape, ink: Theme.accentText, solid: .accentColor, accent: true, grey: name == "grey")
        }
        return Look(shape: shape, ink: scheme == .dark ? d : l, solid: l, accent: false, grey: name == "grey")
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
        VStack(alignment: .leading, spacing: 5) {
            ForEach(trace.indices, id: \.self) { i in stepBox(trace[i], all: all) }
        }
    }

    /// Each step in a small square box of its own, the running one stronger.
    private func stepBox(_ s: PlayValue, all: Bool) -> some View {
        let l = look("steps"), now = s["state"].string != "done", box = l.shape == "box"
        return step(s, all: all, ink: l.ink)
            .padding(.leading, l.shape == "plain" ? 0 : 10).padding(.trailing, box ? 10 : 0)
            .padding(.vertical, box ? 6 : 3)
            .background { if box { RoundedRectangle(cornerRadius: 6).fill(l.ink.opacity(now ? 0.18 : 0.08)) } }
            .overlay { if box { RoundedRectangle(cornerRadius: 6).stroke(l.ink.opacity(now ? 0.8 : 0.3)) } }
            .overlay(alignment: .leading) { if l.shape != "plain" { Rectangle().fill(l.ink.opacity(box || now ? 1 : 0.6)).frame(width: 3) } }
            .clipShape(RoundedRectangle(cornerRadius: box ? 6 : 0))
    }

    /// One step: a tick, or a dot while it runs, its seconds, and what it found.
    @ViewBuilder private func step(_ s: PlayValue, all: Bool, ink: Color) -> some View {
        let running = s["state"].string != "done"
        let secs = s["secs"].number ?? 0
        let more = s["more"].array.map(\.string)
        HStack(alignment: .top, spacing: 9) {
            Group {
                if running, s["state"].string != "waiting" {
                    ProgressView().controlSize(.mini).tint(ink)
                } else {
                    Image(systemName: running ? "clock" : "checkmark").font(.system(size: running ? 13 : 10, weight: .semibold))
                }
            }
            .foregroundColor(ink)
            .frame(width: 16, height: 17)
            VStack(alignment: .leading, spacing: 3) {
                Text(verbatim: s["say"].string).font(.footnote.weight(running ? .semibold : .regular))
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

    /// Where, who, how it repeats: the short ones on one line, a note on its own (the Mac's FACT).
    static func details(_ r: PlayValue) -> [String] {
        let all = r["more"].array.map(\.string)
        let short: (String) -> Bool = { $0.count <= 48 && !$0.contains("\n") }
        return ([all.filter(short).joined(separator: " \u{00B7} ")] + all.filter { !short($0) }).filter { !$0.isEmpty }
    }

    private func dayCard(_ g: PlayValue, on ground: Color = Color(.tertiarySystemFill)) -> some View {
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
                ForEach(Self.details(r), id: \.self) { words in
                    Text(verbatim: words).font(.caption).foregroundColor(.secondary).textSelection(.enabled)
                        .padding(.leading, r["at"].string.isEmpty ? 0 : 52)
                }
            }
        }
        .padding(13)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 14).fill(ground))
    }

    /// One quiet line under an answer (pick A, 2026-12-22): the list it found and how long it took, each a
    /// tap to open; copy, again and branch in one ••• menu, the same one holding the answer opens.
    @ViewBuilder private func under(_ t: PlayValue, _ id: Int, _ last: Bool) -> some View {
        let secs = Int(t["secs"].number ?? 0), open = openHow.contains(id)
        FlowLayout(spacing: 10) {
            // one button, "2 free times · Wed 23 Dec": two that opened the same list read as two things
            let listed = [t["cards"]["count"].string, t["cards"]["span"].string].filter { !$0.isEmpty }.joined(separator: " · ")
            ForEach(listed.isEmpty ? [] : [listed], id: \.self) { words in
                Button { withAnimation { flip(&openDays, id) } } label: {
                    HStack(spacing: 2) {
                        Text(verbatim: words)
                        Image(systemName: openDays.contains(id) ? "chevron.up" : "chevron.right").font(.caption2)
                    }
                    .font(.caption).foregroundColor(.secondary).padding(.vertical, 4)
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("pg-chat-span")
            }
            if !t["trace"].array.isEmpty {
                Button { withAnimation { flip(&openHow, id) } } label: {
                    Text(open ? "How it answered" : secs > 0 ? "\(secs) s" : "How")
                        .font(.caption).foregroundColor(open ? Theme.accentText : .secondary).padding(.vertical, 4)
                }
                .buttonStyle(.plain)
                .accessibilityLabel(open ? "Hide how it answered" : "How it answered" + (secs > 0 ? ", \(secs) seconds" : ""))
                .accessibilityIdentifier("pg-chat-how")
            }
            if !t["english"].string.isEmpty {               // put into Hebrew: the English it was written in, a tap away
                Button { withAnimation { flip(&openEnglish, id) } } label: {
                    Text(openEnglish.contains(id) ? "Hebrew" : "English").font(.caption).foregroundColor(.secondary)
                        .padding(.vertical, 4)
                }
                .buttonStyle(.plain)
                .accessibilityHint("Shows this answer as the model wrote it, or in Hebrew")
                .accessibilityIdentifier("pg-chat-english")
            }
            if !t["lookup"].object.isEmpty {                // a look-up run by hand: is the model given it?
                let on = t["lookup"]["counted"].bool, tokens = Int(t["lookup"]["tokens"].number ?? 0)
                Button { run(["do": "count", "id": id, "on": !on]) } label: {
                    Label("Counted · \(tokens) tokens", systemImage: on ? "checkmark.circle.fill" : "circle")
                        .font(.caption).foregroundColor(on ? Theme.accentText : .secondary).padding(.vertical, 4)
                }
                .buttonStyle(.plain)
                .disabled(thinking)
                .accessibilityLabel("Count in the conversation, about \(tokens) tokens")
                .accessibilityHint("On: the model is given what this found when you ask next. Off: it is only shown here.")
                .accessibilityAddTraits(on ? .isSelected : [])
                .accessibilityIdentifier("pg-chat-lookup-count")
            }
            Menu { answerActions(t, id, last) } label: {
                // the size and colour of the words beside it, on their line ("look out of place", 2026-12-22)
                Image(systemName: "ellipsis").font(.caption.weight(.semibold)).foregroundColor(.secondary)
                    .padding(.vertical, 4).padding(.horizontal, 6).contentShape(Rectangle())
            }
            .accessibilityLabel("This answer: copy, again, branch")
            .accessibilityIdentifier("pg-chat-answer-more")
        }
    }

    /// What can be done with one answer: in its ••• menu, and when it is held.
    @ViewBuilder private func answerActions(_ t: PlayValue, _ id: Int, _ last: Bool) -> some View {
        Button { UIPasteboard.general.string = t["text"].string; note = "Copied." } label: {
            Label("Copy", systemImage: "doc.on.doc")
        }
        .accessibilityIdentifier("pg-chat-copy")
        if last, t["aside"].string.isEmpty {
            Button { run(["do": "retry"]) } label: { Label("Write it again", systemImage: "arrow.clockwise") }
                .disabled(thinking)
                .accessibilityIdentifier("pg-chat-retry")
        }
        if t["status"].string == "done" {
            Button { run(["do": "fork", "id": id]) } label: {
                Label("Go on from here in a new conversation", systemImage: "arrow.triangle.branch")
            }
            .disabled(thinking)
            .accessibilityIdentifier("pg-chat-fork")
        }
        if !t["trace"].array.isEmpty {
            Button { withAnimation { flip(&openHow, id) } } label: {
                Label(openHow.contains(id) ? "Hide how it answered" : "How it answered", systemImage: "list.bullet.indent")
            }
        }
        if t["status"].string == "done" {
            // kept with its question for the weekly review, so the next fix is aimed at real misses
            let on = !t["flagged"].bool
            Button {
                run(["do": "flag", "id": id, "on": on])
                note = on ? "Marked wrong: it goes into the weekly review." : "No longer marked wrong."
            } label: {
                Label(on ? "This answer is wrong" : "Not wrong after all",
                      systemImage: on ? "hand.thumbsdown" : "hand.thumbsdown.fill")
            }
            .accessibilityIdentifier("pg-chat-flag")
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
            if lookingUp, editing == nil {
                lookupForm
                Divider()
            }
            if !offers.isEmpty { commands }
            HStack(alignment: .bottom, spacing: 8) {
                if editing != nil {
                    Button { editing = nil; text = "" } label: { Image(systemName: "xmark.circle").font(.title3) }
                        .accessibilityLabel("Keep the question as it was")
                } else {
                    plusMenu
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

    /// One + where the Data pill was (pick A): pick data, run a look-up by hand, the commands, and
    /// what to ask next, which no longer sits as a row of pills under every answer.
    private var plusMenu: some View {
        let next = thinking ? [] : data["next"].array.map(\.string)
        return Menu {
            Button { withAnimation { picking.toggle() } } label: {
                Label(picking ? "Hide the data picked" : "Pick data", systemImage: "magnifyingglass")
            }
            .accessibilityIdentifier("pg-chat-pick-toggle")
            Button { text = ""; withAnimation { lookingUp = true } } label: { Label("Look something up", systemImage: "list.bullet.rectangle") }
            Button { text = "/"; typing = true } label: { Label("Commands", systemImage: "slash.circle") }
            if !next.isEmpty {
                Section("Ask next") {
                    ForEach(next, id: \.self) { q in
                        Button(q) { send(q) }.accessibilityIdentifier("pg-chat-next")
                    }
                }
            }
        } label: {
            Image(systemName: picking || lookingUp ? "plus.circle.fill" : "plus.circle").font(.title2)
                .foregroundColor(picking || lookingUp ? .accentColor : .secondary)
        }
        .accessibilityLabel("Data, look-ups, commands and what to ask next")
        .accessibilityIdentifier("pg-chat-plus")
    }

    /// `/mcp`: one of the model's look-ups run by hand, no model (T28). Its fields
    /// come from the look-up's own (the Mac's ask/lookups.py `forms`); the hub
    /// checks every value and says what is wrong under the box.
    private var lookupForm: some View {
        let forms = data["options"]["lookups"].array
        let form = forms.first { $0["name"].string == lookupName } ?? forms.first { $0["on"].bool } ?? .null
        let fields = form["fields"].array
        return VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 8) {
                Text("Look up").font(.subheadline.weight(.bold))
                Menu {
                    ForEach(forms.indices, id: \.self) { i in
                        let f = forms[i]
                        Button(f["label"].string + (f["on"].bool ? "" : " (off in settings)")) {
                            lookupName = f["name"].string
                            lookupValues = [:]
                            lookupSwitches = []
                        }
                        .disabled(!f["on"].bool)
                    }
                } label: {
                    HStack(spacing: 4) {
                        Text(verbatim: form["label"].string)
                        Image(systemName: "chevron.down").font(.caption2)
                    }
                    .font(.subheadline.weight(.semibold)).foregroundColor(Theme.accentText)
                    .padding(.horizontal, 10).padding(.vertical, 5)
                    .background(Capsule().fill(Color.accentColor.opacity(0.14)))
                }
                .accessibilityIdentifier("pg-chat-lookup-which")
                Spacer(minLength: 0)
                Button { withAnimation { lookingUp = false } } label: {
                    Image(systemName: "xmark").font(.footnote.weight(.semibold)).foregroundColor(.secondary)
                        .frame(width: 28, height: 28).contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Close")
                .accessibilityIdentifier("pg-chat-lookup-close")
            }
            if !form["about"].string.isEmpty {
                Text(verbatim: form["about"].string).font(.caption).foregroundColor(.secondary)
            }
            ForEach(fields.indices, id: \.self) { i in lookupField(fields[i]) }
            HStack {
                Spacer()
                Button("Look up") { runLookup(form) }
                    .accentProminent()
                    .controlSize(.small)
                    .disabled(!form["on"].bool || thinking)
                    .accessibilityIdentifier("pg-chat-lookup-go")
            }
        }
    }

    private func lookupField(_ x: PlayValue) -> some View {
        let name = x["name"].string, label = x["label"].string, kind = x["kind"].string
        let typed = Binding(get: { lookupValues[name] ?? "" }, set: { lookupValues[name] = $0 })
        return Group {
            if kind == "switch" {
                Toggle(label, isOn: Binding(get: { lookupSwitches.contains(name) },
                                            set: { on in if on { lookupSwitches.insert(name) } else { lookupSwitches.remove(name) } }))
                    .font(.footnote)
            } else if kind == "choice" {
                HStack {
                    Text(verbatim: label).font(.caption).foregroundColor(.secondary)
                    Spacer()
                    Picker(label, selection: typed) {
                        Text("Any").tag("")
                        ForEach(x["options"].array.map(\.string), id: \.self) { o in Text(verbatim: o.capitalized).tag(o) }
                    }
                    .pickerStyle(.menu)
                }
            } else {
                HStack(spacing: 10) {
                    Text(verbatim: label).font(.caption).foregroundColor(.secondary)
                        .frame(width: 96, alignment: .leading)
                    TextField(["date": "2027-03-08", "time": name.hasSuffix("end") ? "22:00" : "08:00",
                               "number": "a number"][kind] ?? "words", text: typed)
                        .font(.footnote)
                        .textFieldStyle(.roundedBorder)
                        .keyboardType(kind == "number" ? .numberPad : kind == "date" || kind == "time" ? .numbersAndPunctuation : .default)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .submitLabel(.search)
                }
            }
        }
        .accessibilityHint(x["hint"].string)
        .accessibilityIdentifier("pg-chat-lookup-\(name)")
    }

    /// The form's look-up, run on the hub; the form closes once it has run.
    private func runLookup(_ form: PlayValue) {
        var args: [String: Any] = [:]
        for x in form["fields"].array {
            let n = x["name"].string
            if x["kind"].string == "switch" {
                if lookupSwitches.contains(n) { args[n] = true }
            } else if let v = lookupValues[n]?.trimmingCharacters(in: .whitespaces), !v.isEmpty {
                args[n] = v
            }
        }
        note = ""
        let before = data["turns"].array.count
        Task {
            await query(["do": "lookup", "name": form["name"].string, "args": args])
            if data["turns"].array.count > before {
                withAnimation { lookingUp = false }
                lookupValues = [:]
                lookupSwitches = []
            }
        }
    }

    /// The commands, and what each does; a tap writes it, or sends one that needs no more.
    private var commands: some View {
        let list = VStack(alignment: .leading, spacing: 0) {
            ForEach(offers.indices, id: \.self) { i in
                let c = offers[i], name = "/" + c["name"].string
                Button {
                    if c["name"].string == "mcp" { text = ""; typing = false; withAnimation { lookingUp = true } }  // its form; it can still be typed
                    else if c["takes"].string.isEmpty { send(name) ; text = "" } else { text = name + " "; typing = true }
                } label: {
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
                    ForEach([["length", "Answer length"], ["persona", "Tone"], ["model", "Model"]], id: \.self) { pair in
                        let key = pair[0]
                        Picker(pair[1], selection: Binding(get: { s[key].string },
                                                           set: { v in Task { await query(["do": "settings", key: v]) } })) {
                            ForEach(opts[key + "s"].array.map(\.string), id: \.self) { v in
                                let said = opts["said"][v].string
                                Text(verbatim: !said.isEmpty ? said : key == "model" ? v : v.capitalized).tag(v)
                            }
                        }
                    }
                    // "Answers in" (T27): {value: words} from the hub, in this order
                    let tongues = opts["tongues"].object
                    if !tongues.isEmpty {
                        Picker("Answers in", selection: Binding(get: { s["tongue"].string.isEmpty ? "same" : s["tongue"].string },
                                                                set: { v in Task { await query(["do": "settings", "tongue": v]) } })) {
                            // the hub's order; an older hub sends none (Spanish to Arabic added 2026-12-22)
                            ForEach((opts["tongue_order"].array.map { $0.string }.isEmpty ? ["same", "english", "hebrew"]
                                     : opts["tongue_order"].array.map { $0.string }).filter { tongues[$0] != nil }, id: \.self) { v in
                                Text(verbatim: tongues[v]?.string ?? v).tag(v)
                            }
                        }
                        .accessibilityIdentifier("pg-chat-tongue")
                    }
                    TextField("In your words, how it should talk", text: $traits)
                        .onSubmit { Task { await query(["do": "settings", "traits": String(traits.prefix(300))]) } }
                        .accessibilityIdentifier("pg-chat-traits")
                } header: {
                    Text("How it talks")
                } footer: {
                    Text("Tone is the manner it answers in; your words add to it (e.g. dry humour, short, uses emoji).")
                }
                // "Keep chats": {value: words} from the hub; an older hub sends none and none is shown
                let keeps = opts["keeps"].object
                if !keeps.isEmpty {
                    Section {
                        Picker("Keep chats", selection: Binding(get: { s["keep"].string.isEmpty ? "week" : s["keep"].string },
                                                                set: { v in Task { await query(["do": "settings", "keep": v]) } })) {
                            ForEach(opts["keep_order"].array.map { $0.string }.filter { keeps[$0] != nil }, id: \.self) { v in
                                Text(verbatim: keeps[v]?.string ?? v).tag(v)
                            }
                        }
                        .accessibilityIdentifier("pg-chat-keep")
                    } header: {
                        Text("Keeping chats")
                    } footer: {
                        Text("A chat with nothing said in it for this long goes to Recently deleted, and is gone 30 days later. Pinned chats and chats in a folder are always kept.")
                    }
                }
                Section("How it looks") {
                    let looks = opts["looks"]
                    ForEach(looks["parts"].array.indices, id: \.self) { i in
                        let part = looks["parts"].array[i], name = part["name"].string
                        lookPicker(part["label"].string, name, "shape", part["shapes"].array)
                        lookPicker("Their colour", name, "colour", looks["colours"].array)
                    }
                }
                Section {
                    Toggle("Keep a file of each chat", isOn: Binding(get: { s["files_on"].isNull ? true : s["files_on"].bool },
                                                                    set: { on in Task { await query(["do": "settings", "files_on": on]) } }))
                        .accessibilityIdentifier("pg-chat-files-on")
                    TextField(data["files"]["default"].string, text: $filesAt)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .onSubmit { Task { await query(["do": "settings", "files_at": filesAt.trimmingCharacters(in: .whitespaces)]) } }
                        .disabled(!(s["files_on"].isNull || s["files_on"].bool))
                        .accessibilityIdentifier("pg-chat-files-at")
                } header: {
                    Text("Chats as files")
                } footer: {
                    Text("One file per chat, in folders like your chat folders, on \(Hub.the). Changing the files there does not change your chats.")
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
            .navigationTitle("MAChatbot")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { showSettings = false } } }
        }
    }

    private func lookPicker(_ label: String, _ part: String, _ key: String, _ rows: [PlayValue]) -> some View {
        Picker(label, selection: Binding(
            get: { data["settings"]["looks"][part][key].string },
            set: { v in Task { await query(["do": "settings", "looks": [part: [key: v]]]) } })) {
            ForEach(rows.indices, id: \.self) { i in Text(verbatim: rows[i]["label"].string).tag(rows[i]["name"].string) }
        }
        .accessibilityIdentifier("pg-chat-look-\(part)-\(key)")
    }

    // MARK: what Ask can do

    private func openGuide() async {
        guard let got = await ctx.ask("chat.query", ["do": "guide", "chat": data["chat"].string], ctx.block["id"].string, false),
              !got["guide"].array.isEmpty else { note = "The guide did not open. Try again in a minute."; return }
        guideShown = GuideCards(cards: got["guide"].array)
    }

    /// Every part of Ask, a card each, shown with the pieces it is made of.
    private func guidePage(_ guide: [PlayValue]) -> some View {
        NavigationView {
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    ForEach(guide.indices, id: \.self) { i in guideCard(guide[i]) }
                }
                .padding(16)
            }
            .navigationTitle("What MAChatbot can do")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { guideShown = nil } } }
        }
    }

    private func guideCard(_ g: PlayValue) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 11) {
                Image(systemName: g["symbol"].string).font(.body.weight(.semibold)).foregroundColor(Theme.accentText)
                    .frame(width: 36, height: 36)
                    .background(RoundedRectangle(cornerRadius: 10).fill(Color.accentColor.opacity(0.16)))
                Text(verbatim: g["title"].string).font(.headline)
            }
            Text(verbatim: g["text"].string).font(.subheadline).foregroundColor(.secondary)
            if !g["question"].string.isEmpty { bubble(.obj(["text": g["question"]])) }
            if !g["steps"].array.isEmpty { steps(g["steps"].array, all: true) }
            ForEach(g["cards"]["groups"].array.indices, id: \.self) { i in dayCard(g["cards"]["groups"].array[i]) }
            if !g["button"].string.isEmpty {
                Text(verbatim: g["button"].string).font(.subheadline.weight(.semibold)).foregroundColor(Theme.onAccent)
                    .padding(.horizontal, 14).padding(.vertical, 8)
                    .background(Capsule().fill(Color.accentColor))
            }
            guideItems(g["items"].array)
            FlowLayout(spacing: 8) {
                ForEach(g["pills"].array.map(\.string), id: \.self) { menuChip($0) }
                ForEach(g["tries"].array.map(\.string), id: \.self) { q in
                    Button { guideShown = nil; send(q) } label: {
                        Text(verbatim: q).font(.footnote).foregroundColor(Theme.accentText)
                            .padding(.horizontal, 13).padding(.vertical, 7)
                            .background(Capsule().stroke(Color.accentColor))
                    }
                    .buttonStyle(.plain)
                }
            }
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 16).fill(Color(.secondarySystemBackground)))
    }

    /// The commands, which a tap writes in the box, or what can be looked up.
    private func guideItems(_ items: [PlayValue]) -> some View {
        ForEach(items.indices, id: \.self) { i in
            let it = items[i], type = it["type"].string
            Button { guideShown = nil; text = type; typing = true } label: {
                HStack(alignment: .firstTextBaseline, spacing: 10) {
                    Text(verbatim: it["name"].string).font(.footnote.weight(.semibold))
                        .foregroundColor(type.isEmpty ? .primary : Theme.accentText)
                        .frame(width: 96, alignment: .leading)
                    Text(verbatim: it["about"].string + (it["off"].bool ? " (switched off)" : "")).font(.footnote)
                        .foregroundColor(.secondary).multilineTextAlignment(.leading)
                    Spacer(minLength: 0)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .disabled(type.isEmpty)
        }
    }
}
