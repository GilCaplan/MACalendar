import SwiftUI
import UIKit

// MARK: - Jude — the tab
//
// Jude is a Judaic study assistant: ask about Torah, Talmud, halacha, midrash
// or machshava and get an answer built from ~289,000 Sefaria passages, every
// one of them cited and linked back so the answer can be checked rather than
// believed. It is a separate repository running beside the assistant on the
// Mac — see `assistant/jude/ARCHITECTURE.md`, which is the contract this whole
// folder is built to.
//
// Which means it needs the Mac, and unlike the calendar and the task list
// there is deliberately nothing to cache and nothing to queue: the corpus is
// gigabytes, and a question replayed three hours later is answered to nobody.
// When the Mac is away this says so.

/// One question and everything that came back for it.
///
/// A struct in an array rather than a stream into a text view, because the
/// answer is not the only thing that arrives: sources, trace steps, tool calls
/// and the timing breakdown all land at different moments and all belong to
/// the same turn.
struct JudeTurn: Identifiable {
    let id = UUID()
    let question: String
    var mode: String = "qa"
    var answer: String = ""
    /// True until `done`. While it is true the answer renders as plain text —
    /// see `JudeConversation.flush` for why parsing markdown per repaint is
    /// not something to do 2,000 times.
    var streaming: Bool = true
    var sources: [JudeSource] = []
    var steps: [JudeStep] = []
    var toolCalls: [JudeToolCall] = []
    var timing: JudeTiming?
    /// "Hilchot Shabbat · Seder Moed" — from the meta event, when Jude
    /// detected a halachic topic and ran its dual retrieval for it.
    var topicBadge: String = ""
    /// "Study · 41 sources loaded" — study mode's equivalent.
    var poolBadge: String = ""
    var clarification: JudeClarification?
    var error: String = ""
    /// Written on this phone (JudeOnDevice), from sources the Mac found.
    var answeredOnPhone = false

    var isEmpty: Bool {
        answer.isEmpty && sources.isEmpty && error.isEmpty && clarification == nil
    }
}

/// Jude asking back, because the question could be read more than one way.
struct JudeClarification {
    let question: String
    let options: [JudeClarificationOption]
    /// The question as originally asked — what "continue with mine" re-sends,
    /// with `skip_clarification` set so Jude answers instead of asking again.
    let originalPrompt: String
}

/// Jude noticing the conversation has moved to a different subject.
struct JudePivot {
    let previous: String
    let candidate: String
}

// MARK: - The conversation

/// The state of one Jude conversation and the stream that feeds it.
///
/// This is an ObservableObject rather than `@State` in the view for one
/// reason: token batching. It needs somewhere to accumulate text that is NOT
/// published, and a `@State` buffer would republish on every write.
@MainActor
final class JudeConversation: ObservableObject {
    @Published var turns: [JudeTurn] = []
    @Published var chatId: String?
    @Published var chatTitle: String = ""
    /// The stage name from the stream. **This is the only progress signal for
    /// up to 90 seconds** — Jude makes five model calls per question and
    /// synthesis alone is 30–90 s — so it is drawn prominently, not as a
    /// footnote. A surface that hides it looks hung.
    @Published var stage: String = ""
    @Published var asking = false
    @Published var pivot: JudePivot?
    /// Opening a chat this phone has no copy of yet.
    @Published var loadingHistory = false
    /// Bumped by every open and every question, so a slow History answer
    /// never overwrites what the user has done since it was asked for.
    private var generation = 0

    /// Set once by `bind(_:)`. It cannot be an init argument: this object is
    /// a `@StateObject`, which SwiftUI builds before the environment exists,
    /// so the client arrives one `.task` later than the conversation does.
    private var api: APIClient?
    /// Tokens that have arrived but are not on screen yet. Deliberately not
    /// `@Published`.
    private var buffer = ""
    private var flusher: Task<Void, Never>?

    /// Hand over the environment's client. Idempotent — the tab's `.task` runs
    /// again every time you come back to it, and rebinding mid-stream would
    /// swap the client out from under a request in flight.
    func bind(_ client: APIClient) { if api == nil { api = client } }

    // MARK: Asking

    func newChat() {
        cancelFlusher()
        generation += 1
        loadingHistory = false
        asking = false
        buffer = ""
        turns = []
        chatId = nil
        chatTitle = ""
        stage = ""
        pivot = nil
    }

    /// Open a past conversation — from the phone's copy at once, then the Mac's.
    func open(_ chat: JudeChatSummary) async {
        guard let api else { return }
        cancelFlusher()
        generation += 1
        let mine = generation
        asking = false
        buffer = ""
        chatId = chat.id
        chatTitle = chat.title
        stage = ""
        pivot = nil
        // The phone's copy first, so the conversation is on screen at the tap
        // (`JudeCache`); the Mac's answer replaces it when it lands. A chat
        // never opened here shows "Opening…" rather than a blank page.
        if let kept = JudeCache.history(chat.id) {
            turns = Self.turns(from: kept, mode: chat.mode)
            loadingHistory = false
        } else {
            turns = []
            loadingHistory = true
        }
        do {
            let messages = try await api.judeHistory(chat.id)
            // Another chat opened, or a question asked, while this was in
            // flight: what is on screen now is newer than this answer.
            guard mine == generation else { return }
            let fresh = Self.turns(from: messages, mode: chat.mode)
            if fresh.map(\.question) != turns.map(\.question) || fresh.map(\.answer) != turns.map(\.answer) {
                turns = fresh
            }
        } catch {
            if mine == generation && turns.isEmpty {
                turns = [JudeTurn(question: chat.title, streaming: false,
                                  error: "Couldn't load this conversation: "
                                         + error.localizedDescription)]
            }
        }
        if mine == generation { loadingHistory = false }
    }

    /// History arrives as a flat list of messages; they pair back into turns
    /// in order, and an assistant message with no question before it (it
    /// happens after a delete) still gets a turn rather than being dropped.
    static func turns(from messages: [JudeHistoryMessage], mode: String) -> [JudeTurn] {
        var out: [JudeTurn] = []
        var pending: JudeTurn?
        for message in messages {
            if message.role == "user" {
                if let pending { out.append(pending) }
                pending = JudeTurn(question: message.content, mode: mode, streaming: false)
            } else {
                var turn = pending ?? JudeTurn(question: "", mode: mode, streaming: false)
                turn.sources = message.sources
                // The turn's own mode when the Mac's store sent one: a chat
                // the phone began is filed as "sources", but each answer in
                // it was asked as Q&A.
                if !message.mode.isEmpty { turn.mode = message.mode }
                if message.kind == "followup" { turn.mode = "followup" }
                turn.answeredOnPhone = message.by == "phone"
                if message.kind == "clarification", let c = message.clarification {
                    // Back into a card, so it can still be answered rather
                    // than read as if it were Jude's answer.
                    turn.clarification = JudeClarification(
                        question: c.question.isEmpty ? "Did you mean one of these?" : c.question,
                        options: c.options, originalPrompt: turn.question)
                } else {
                    turn.answer = message.content
                }
                out.append(turn)
                pending = nil
            }
        }
        if let pending { out.append(pending) }
        return out
    }

    /// The sources this conversation is about — the latest turn that found any.
    /// A follow-up is answered from these unless a new search is asked for.
    var conversationSources: [JudeSource] {
        turns.last(where: { !$0.sources.isEmpty })?.sources ?? []
    }

    func ask(_ prompt: String, mode: String, lang: String, topK: Int,
             skipClarification: Bool = false, onPhone: Bool = false, newSearch: Bool = false) {
        guard let api, !asking else { return }
        generation += 1
        loadingHistory = false
        // On this phone: the Mac only finds the sources (Jude's own "sources"
        // mode); the answer is written here. "Sources" asked for is the same
        // request either way — there is nothing to write.
        let writeHere = onPhone && mode != "sources"
        // A follow-up written here needs nothing from the Mac at all: the
        // sources are the ones already on screen (Gil, 2026-10-20 — "the chat
        // back is just the chat conversation and the existing sources").
        // Never for the answer to a clarification — Jude asked, so Jude hears it.
        let answeringJude = skipClarification || turns.last?.clarification != nil
        let reuse = writeHere && !newSearch && !answeringJude && chatId != nil ? conversationSources : []
        let context = reuse.isEmpty ? "" : followUpContext()
        asking = true
        stage = ""
        buffer = ""
        turns.append(JudeTurn(question: prompt, mode: mode))
        let index = turns.count - 1
        if chatTitle.isEmpty { chatTitle = String(prompt.prefix(55)) }
        startFlusher(index)

        let mine = generation
        let askedIn = chatId
        Task {
            // Everything below writes into turns[index] of THIS conversation.
            // Opening another chat or starting a new one mid-answer bumps
            // `generation`; from then on this answer belongs to History (the
            // Mac keeps it — see `judeSync`), not to the screen.
            @MainActor func here() -> Bool { mine == self.generation && index < self.turns.count }
            do {
                if !reuse.isEmpty {
                    self.turns[index].sources = reuse
                    try await self.writeOnPhone(context + prompt, mode: "followup", lang: lang, index: index)
                } else {
                    try await api.judeAsk(prompt, chatId: askedIn, mode: writeHere ? "sources" : mode,
                                          lang: lang, topK: topK,
                                          skipClarification: skipClarification,
                                          search: newSearch) { event in
                        guard here() else { return }
                        self.apply(event, to: index, originalPrompt: prompt)
                    }
                    if writeHere && here() {
                        try await self.writeOnPhone(prompt, mode: mode, lang: lang, index: index)
                    }
                }
                // Written here, so the Mac has not seen it: send it to be kept,
                // or History on either device would show the question unanswered.
                if writeHere, here(), let id = self.chatId {
                    self.flush(into: index)
                    if !self.turns[index].answer.isEmpty {
                        await api.judeSaveAnswer(chatId: id, question: prompt, answer: self.turns[index].answer,
                                                 mode: reuse.isEmpty ? mode : "followup",
                                                 sources: reuse.isEmpty ? nil : reuse,
                                                 followUp: !reuse.isEmpty)
                    }
                }
            } catch {
                if here() { self.turns[index].error = error.localizedDescription }
            }
            // The phone's copy of History learns this turn either way.
            Task { await api.judeSync() }
            guard here() else { return }
            // The connection can drop before `done`; flush whatever arrived
            // rather than losing the last fraction of a second of an answer
            // that took a minute and a half to produce.
            self.cancelFlusher()
            self.flush(into: index)
            self.turns[index].streaming = false
            if self.turns[index].isEmpty {
                self.turns[index].error = "No response was generated. Try rephrasing the question."
            }
            self.asking = false
            self.stage = ""
        }
    }

    /// The last two exchanges, so a phone-written follow-up knows what "it" is.
    private func followUpContext() -> String {
        let earlier = turns.filter { !$0.answer.isEmpty }.suffix(2)
        guard !earlier.isEmpty else { return "" }
        let lines = earlier.map { "Q: \($0.question)\nA: \(String($0.answer.prefix(600)))" }
        return "Earlier in this conversation:\n" + lines.joined(separator: "\n\n") + "\n\nFollow-up: "
    }

    /// The answer, written by Apple's model from the sources the Mac found —
    /// into the same buffer the Mac's tokens fill, so the view is the same.
    private func writeOnPhone(_ prompt: String, mode: String, lang: String, index: Int) async throws {
        guard index < turns.count, turns[index].clarification == nil,
              turns[index].error.isEmpty else { return }
        turns[index].mode = mode                     // what was ASKED, not "sources"
        guard !turns[index].sources.isEmpty else {
            turns[index].error = "No sources were found to answer from."
            return
        }
        stage = "Writing the answer on this phone…"
        let started = Date()
        let mine = generation
        try await JudeOnDevice.answer(question: prompt, sources: turns[index].sources,
                                      lang: lang) { piece in
            guard mine == self.generation else { return }   // another chat is on screen now
            self.buffer += piece
        }
        guard mine == generation, index < turns.count else { return }
        turns[index].answeredOnPhone = true
        turns[index].steps.append(JudeStep(module: "On this phone",
                                           durationMs: Date().timeIntervalSince(started) * 1000))
    }

    private func apply(_ event: JudeEvent, to index: Int, originalPrompt: String) {
        guard index < turns.count else { return }
        switch event.type {
        case "stage":
            stage = event.name

        case "token":
            buffer += event.text

        case "meta":
            chatId = event.chatId ?? chatId
            turns[index].sources = event.sources
            turns[index].steps = event.steps
            if !event.mode.isEmpty { turns[index].mode = event.mode }
            if !event.halachicLabel.isEmpty {
                let seder = event.halachicSeder.isEmpty ? "" : " · Seder \(event.halachicSeder)"
                turns[index].topicBadge = event.halachicLabel + seder
            } else if event.mode == "study", let pool = event.studyPoolSize, pool > 0 {
                turns[index].poolBadge = "Study · \(pool) sources loaded"
            }

        case "tool_call":
            turns[index].toolCalls.append(event.toolCall)
            // New sources are as citable as the retrieved ones, and an answer
            // that quotes a passage missing from its own source list is
            // exactly the uncheckable answer Jude exists to avoid.
            turns[index].sources.append(contentsOf: event.newSources)
            let summary = event.resultSummary.isEmpty ? "" : " — \(event.resultSummary)"
            stage = "Using \(event.tool)\(summary)"

        case "clarification":
            chatId = event.chatId ?? chatId
            turns[index].clarification = JudeClarification(
                question: event.question.isEmpty ? "Did you mean one of these?" : event.question,
                options: event.options,
                originalPrompt: originalPrompt)

        case "topic_pivot":
            // Non-blocking on purpose: Jude keeps answering either way and the
            // confirmation only sets a label, so this must never gate the
            // stream or steal focus from the answer arriving behind it.
            pivot = JudePivot(previous: event.previousTopic, candidate: event.candidateTopic)

        case "done":
            turns[index].timing = event.timing

        case "error":
            turns[index].error = event.message.isEmpty ? "Something went wrong." : event.message

        default:
            break
        }
    }

    // MARK: Topic pivot

    func confirmPivot() {
        guard let pivot, let chatId, let api else { self.pivot = nil; return }
        let topic = pivot.candidate
        self.pivot = nil
        Task {
            do { try await api.judeSetTopic(chatId, topic: topic) }
            catch { api.announceRefusal(error, doing: "set this chat's topic") }
        }
    }

    func dismissPivot() { pivot = nil }

    // MARK: Token batching

    /// Repaint at ~12 Hz instead of once per token.
    ///
    /// ARCHITECTURE.md names this as one of the three things that will bite:
    /// the previous Mac app inserted every token through a cursor, so a
    /// 2,000-token answer triggered 2,000 full relayouts, and that was the
    /// lag. SwiftUI has the same problem in a different shape — each append to
    /// a `@Published` turn re-evaluates the whole conversation body.
    private func startFlusher(_ index: Int) {
        flusher?.cancel()
        flusher = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(nanoseconds: 80_000_000)
                guard let self, !Task.isCancelled else { return }
                self.flush(into: index)
            }
        }
    }

    private func cancelFlusher() {
        flusher?.cancel()
        flusher = nil
    }

    private func flush(into index: Int) {
        guard !buffer.isEmpty, index < turns.count else { return }
        turns[index].answer += buffer
        buffer = ""
    }
}

// MARK: - The view

struct JudeView: View {
    @EnvironmentObject var api: APIClient
    @EnvironmentObject var settings: AppSettings

    @State private var status: JudeStatus?
    @StateObject private var chat = JudeConversation()
    /// Answers written on this phone (the composer's Mac / iPhone switch).
    private var answerOnPhone: Bool { settings.judeAnswerOnPhone && JudeOnDevice.isAvailable }

    @State private var draft = ""
    @State private var mode = "qa"
    @State private var lang = "en"
    @State private var topK: Double = 25
    @State private var showChats = false
    /// "Search again" for the next follow-up only; it resets after sending.
    @State private var newSearch = false
    /// Asking out loud. The recording goes to the Mac to be transcribed and
    /// comes back as text in the field — Jude is asked only when you press send.
    @StateObject private var recorder = VoiceRecorder()
    @State private var transcribing = false
    @State private var dictateError: String?

    var body: some View {
        StackNavigation {
            VStack(spacing: 0) {
                // The whole screen only when the MAC says Jude cannot work here
                // (not installed, switched off). An unreachable Mac is a line
                // above the composer: the conversation and History stay usable
                // — covering them made a brief miss look like History lagging.
                if let status, !status.ready, status.fromMac {
                    unavailable(status)
                } else {
                    conversation
                    if let pivot = chat.pivot { pivotBanner(pivot) }
                    if let status, !status.ready, !status.fromMac { offlineLine(status) }
                    Divider()
                    JudeComposer(draft: $draft, mode: $mode, lang: $lang, topK: $topK,
                                 newSearch: $newSearch,
                                 canFollowUp: chat.chatId != nil && !chat.conversationSources.isEmpty,
                                 isBusy: chat.asking, onSend: send,
                                 recorder: recorder, isTranscribing: transcribing,
                                 onDictate: dictate)
                }
            }
            .alert("Couldn't use that recording",
                   isPresented: .constant(dictateError != nil)) {
                Button("OK") { dictateError = nil }
            } message: {
                Text(dictateError ?? "")
            }
            .navigationTitle(chat.chatTitle.isEmpty ? "Jude" : chat.chatTitle)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .navigationBarLeading) {
                    Button { showChats = true } label: {
                        Image(systemName: "clock.arrow.circlepath")
                    }
                    .accessibilityLabel("Past conversations")
                }
                ToolbarItem(placement: .navigationBarTrailing) {
                    Button { chat.newChat() } label: { Image(systemName: "square.and.pencil") }
                        .disabled(chat.asking || chat.turns.isEmpty)
                        .accessibilityLabel("New conversation")
                }
            }
        }
        .navigationViewStyle(.stack)
        .sheet(isPresented: $showChats) {
            JudeChatList(currentChatId: chat.chatId,
                         onOpen: { summary in Task { await chat.open(summary) } },
                         onNew: { chat.newChat() })
        }
        .onAppear { chat.bind(api) }
        // a question asked from a reading's passage: shown here, asked at once
        .onReceive(JudeInbox.shared.$pending) { takeFromInbox($0) }
        // Catch the phone's copy of History up with the Mac, behind the screen.
        .task { await api.judeSync() }
        // "Search for new sources" belongs to the chat it was set in.
        .onChange(of: chat.chatId) { _ in newSearch = false }
        .task {
            status = await api.judeStatus()
        }
        .onReceive(api.$isOnline) { _ in
            Task { status = await api.judeStatus() }
        }
    }

    // MARK: - Conversation

    private var conversation: some View {
        ScrollViewReader { proxy in
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 20) {
                    if chat.turns.isEmpty && chat.loadingHistory {
                        HStack(spacing: 8) {
                            ProgressView()
                            Text("Opening conversation…").font(.footnote).foregroundColor(.secondary)
                        }
                        .frame(maxWidth: .infinity).padding(.top, 40)
                    } else if chat.turns.isEmpty { welcome }
                    ForEach(chat.turns) { turn in
                        turnView(turn).id(turn.id)
                    }
                    if chat.asking { thinking.id("thinking") }
                }
                .padding(16)
            }
            // Dragging the conversation puts the keyboard away, as Messages does.
            .scrollDismissesKeyboard(.interactively)
            .onChange(of: chat.turns.last?.answer) { _ in
                withAnimation { proxy.scrollTo(chat.turns.last?.id, anchor: .bottom) }
            }
            .onChange(of: chat.asking) { busy in
                if busy { withAnimation { proxy.scrollTo("thinking", anchor: .bottom) } }
            }
        }
    }

    @ViewBuilder
    private func turnView(_ turn: JudeTurn) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            if !turn.question.isEmpty {
                Text(turn.question)
                    .font(.headline)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }

            if !turn.topicBadge.isEmpty {
                badge(turn.topicBadge, icon: "books.vertical", tint: settings.accentColor)
            } else if !turn.poolBadge.isEmpty {
                badge(turn.poolBadge, icon: "text.book.closed", tint: .secondary)
            } else if turn.mode == "sources" {
                badge("Sources only", icon: "list.bullet.rectangle", tint: .secondary)
            } else if turn.mode == "followup" {
                badge("From this conversation's sources", icon: "arrow.uturn.backward", tint: .secondary)
            }
            if turn.answeredOnPhone {
                badge("Answered on this phone", icon: "iphone", tint: .secondary)
            }

            if !turn.answer.isEmpty { answerText(turn) }

            if let clarification = turn.clarification {
                clarificationCard(clarification)
            }

            if !turn.error.isEmpty {
                Label(turn.error, systemImage: "exclamationmark.triangle")
                    .font(.footnote).foregroundColor(.orange)
                    .fixedSize(horizontal: false, vertical: true)
            }

            JudeSourcesSection(sources: turn.sources)
            JudeTracePanel(steps: turn.steps, toolCalls: turn.toolCalls, timing: turn.timing)

            if !turn.answer.isEmpty && !turn.streaming {
                Button {
                    UIPasteboard.general.string = turn.answer
                } label: {
                    Label("Copy", systemImage: "doc.on.doc").font(.caption2)
                }
                .buttonStyle(.plain)
                .foregroundColor(.secondary)
            }
        }
    }

    /// Markdown once the answer is finished, plain text while it streams.
    ///
    /// Jude writes its answers in markdown — bold section headings, emphasis,
    /// bracketed citations — and rendering it flat loses the structure of a
    /// long halachic answer. But parsing it is not free, and doing it on every
    /// one of the ~12 repaints a second while tokens arrive is the same cost
    /// the batching in `JudeConversation` exists to avoid.
    ///
    /// `.inlineOnlyPreservingWhitespace` rather than `.full`: full markdown
    /// collapses the blank lines Jude uses between sections, which is most of
    /// what makes a long answer readable.
    @ViewBuilder
    private func answerText(_ turn: JudeTurn) -> some View {
        if turn.streaming {
            Text(turn.answer)
                .font(.body)
                .textSelection(.enabled)
                .fixedSize(horizontal: false, vertical: true)
        } else {
            Text(judeMarkdown(turn.answer))
                .font(.body)
                .textSelection(.enabled)
                .fixedSize(horizontal: false, vertical: true)
                .environment(\.layoutDirection, lang == "he" ? .rightToLeft : .leftToRight)
                .multilineTextAlignment(lang == "he" ? .trailing : .leading)
        }
    }

    private func judeMarkdown(_ text: String) -> AttributedString {
        (try? AttributedString(
            markdown: text,
            options: .init(interpretedSyntax: .inlineOnlyPreservingWhitespace,
                           failurePolicy: .returnPartiallyParsedIfPossible)))
            ?? AttributedString(text)
    }

    private func badge(_ text: String, icon: String, tint: Color) -> some View {
        Label(text, systemImage: icon)
            .font(.caption.weight(.semibold))
            .foregroundColor(tint)
            .padding(.horizontal, 8).padding(.vertical, 4)
            .background(tint.opacity(0.12))
            .cornerRadius(Theme.radiusSM)
    }

    // MARK: - While it thinks

    /// The 30-to-90-second wait, made legible.
    ///
    /// Five model calls happen behind this, and for most of that time there is
    /// nothing else to show — no tokens, no sources. So the stage name gets a
    /// card of its own and a running spinner rather than a grey footnote, and
    /// the first question of a session says why it is slower (Jude loads its
    /// index on the first question — `ready` is not `running`).
    private var thinking: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 10) {
                ProgressView()
                Text(chat.stage.isEmpty ? "Thinking…" : chat.stage)
                    .font(.subheadline.weight(.semibold))
                    .foregroundColor(.primary)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
            }
            Text(status?.running == false
                 ? "Jude loads its index on the first question, so this one takes longer."
                 : "Five model calls per question — the last one writes the answer.")
                .font(.caption).foregroundColor(.secondary)
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(settings.accentColor.opacity(0.10))
        .cornerRadius(Theme.radiusMD)
    }

    // MARK: - Clarification

    private func clarificationCard(_ c: JudeClarification) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Label(c.question, systemImage: "questionmark.bubble")
                .font(.subheadline.weight(.semibold))
                .fixedSize(horizontal: false, vertical: true)
            ForEach(c.options) { option in
                Button {
                    chat.ask(option.prompt, mode: mode, lang: lang, topK: Int(topK), onPhone: answerOnPhone)
                } label: {
                    Text(option.label)
                        .font(.footnote)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(8)
                        .background(Color(.secondarySystemBackground))
                        .cornerRadius(Theme.radiusSM)
                }
                .buttonStyle(.plain)
                .disabled(chat.asking)
            }
            // Skipping re-asks the ORIGINAL question with skip_clarification,
            // which is what makes it a skip rather than a rephrase: Jude
            // answers what was actually asked instead of asking again.
            Button {
                chat.ask(c.originalPrompt, mode: mode, lang: lang, topK: Int(topK),
                         skipClarification: true, onPhone: answerOnPhone)
            } label: {
                Text("Continue with my original question →").font(.caption)
            }
            .buttonStyle(.plain)
            .foregroundColor(settings.accentColor)
            .disabled(chat.asking)
        }
        .padding(12)
        .background(Color(.secondarySystemBackground).opacity(0.6))
        .cornerRadius(Theme.radiusMD)
    }

    // MARK: - Topic pivot

    /// A banner, not a dialog. Jude keeps answering whatever you choose, and
    /// the confirmation only relabels the conversation — so this sits above
    /// the composer and waits, rather than interrupting an answer mid-stream
    /// to ask about its filing.
    private func pivotBanner(_ pivot: JudePivot) -> some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: "arrow.triangle.branch").font(.caption)
            VStack(alignment: .leading, spacing: 6) {
                Text("Moved from **\(pivot.previous)** to **\(pivot.candidate)**. Update the topic?")
                    .font(.caption)
                    .fixedSize(horizontal: false, vertical: true)
                HStack(spacing: 12) {
                    Button("Update") { chat.confirmPivot() }
                        .font(.caption.weight(.semibold))
                    Button("Keep \(pivot.previous)") { chat.dismissPivot() }
                        .font(.caption)
                        .foregroundColor(.secondary)
                }
                .buttonStyle(.plain)
            }
            Spacer(minLength: 0)
            Button { chat.dismissPivot() } label: {
                Image(systemName: "xmark").font(.caption2)
            }
            .buttonStyle(.plain)
            .foregroundColor(.secondary)
            .accessibilityLabel("Dismiss")
        }
        .padding(10)
        .background(settings.accentColor.opacity(0.12))
    }

    // MARK: - Empty state

    private var welcome: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("What would you like to learn?").font(.title3.weight(.semibold))
            Text("Torah, Talmud, midrash, halacha, machshava — every answer cites the "
                 + "passages it was built from, and each one links back to Sefaria, so "
                 + "you can check it rather than take its word.")
                .font(.footnote).foregroundColor(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            ForEach(Self.examples, id: \.prompt) { example in
                Button { draft = example.prompt } label: {
                    VStack(alignment: .leading, spacing: 3) {
                        Text(example.category)
                            .font(.caption2.weight(.bold))
                            .foregroundColor(settings.accentColor)
                        Text(example.prompt)
                            .font(.footnote).foregroundColor(.primary)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(10)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(Color(.secondarySystemBackground))
                    .cornerRadius(Theme.radiusMD)
                }
                .buttonStyle(.plain)
            }
        }
        .padding(.bottom, 4)
    }

    private static let examples: [(category: String, prompt: String)] = [
        ("Halacha", "Is it permitted to carry an umbrella on Shabbat?"),
        ("Narrative", "What happened at Mount Sinai when the Torah was given?"),
        ("Talmudic debate", "What is the debate between Beit Hillel and Beit Shammai?"),
        ("Machshava", "What does Kabbalah teach about the nature of the soul?"),
    ]

    // MARK: - Not available

    /// When `ready` is false the Mac has already written the sentence to show
    /// — it is the one that knows whether Jude is uninstalled, switched off or
    /// misconfigured. So this draws `reason` and the repo link and invents
    /// nothing else: a second explanation guessed at on the phone would
    /// eventually contradict the real one.
    @ViewBuilder
    /// The Mac could not be asked just now. Past conversations still open from
    /// the phone's copy; only a new question needs the Mac.
    private func offlineLine(_ status: JudeStatus) -> some View {
        HStack(spacing: 8) {
            Image(systemName: "wifi.exclamationmark").font(.caption)
            Text("Can't reach \(Hub.the) right now — History still opens; asking needs \(Hub.the).")
                .font(.caption2)
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 4)
            Button("Retry") { Task { self.status = await api.judeStatus() } }
                .font(.caption2.weight(.semibold))
        }
        .foregroundColor(.secondary)
        .padding(.horizontal, 12).padding(.vertical, 6)
        .accessibilityIdentifier("jude-offline-line")
    }

    private func unavailable(_ status: JudeStatus) -> some View {
        VStack(spacing: 14) {
            Spacer()
            Image(systemName: "books.vertical")
                .font(.system(size: 42)).foregroundColor(.secondary)
            Text(status.reason)
                .font(.footnote).foregroundColor(.secondary)
                .multilineTextAlignment(.center)
                .padding(.horizontal, 28)
            if !status.repo.isEmpty, let url = URL(string: status.repo) {
                Link(status.repo, destination: url)
                    .font(.footnote)
                    .foregroundColor(settings.accentColor)
                    .padding(.horizontal, 28)
                    .multilineTextAlignment(.center)
            }
            Button("Check again") { Task { self.status = await api.judeStatus() } }
                .buttonStyle(.bordered)
            Spacer()
        }
        .frame(maxWidth: .infinity)
    }

    // MARK: - Sending

    /// Start recording, or stop and turn it into words.
    ///
    /// It fills the field instead of asking straight away. Whisper is trained
    /// on English and a Judaic question is largely words it has never heard —
    /// the personal vocabulary fixes many of them server-side, and the rest you
    /// want to see before they are asked.
    private func dictate() {
        if recorder.isRecording {
            guard let wav = recorder.stop() else { return }
            transcribing = true
            Task {
                defer { transcribing = false }
                do {
                    let text = try await api.judeTranscribe(wav)
                    guard !text.isEmpty else {
                        dictateError = "I didn't catch that."
                        return
                    }
                    // Appended, not replaced: a second go adds to what is there
                    // rather than silently discarding a question half-typed.
                    draft = draft.isEmpty ? text
                          : draft.trimmingCharacters(in: .whitespaces) + " " + text
                } catch {
                    dictateError = (error as? APIError)?.serverSentence
                        ?? "Couldn't reach \(Hub.the) to transcribe that."
                }
            }
        } else {
            // A call or another app holding the mic: say so, never crash (MicGate).
            recorder.onRefused = { why in dictateError = "\(why). \(MicGate.body(for: why))" }
            recorder.start()
        }
    }

    /// A question put in the inbox elsewhere (Ask Jude on a reading's passage).
    private func takeFromInbox(_ q: String?) {
        guard let q, !q.isEmpty, !chat.asking else { return }
        JudeInbox.shared.pending = nil
        draft = q
        send()
    }

    private func send() {
        let prompt = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !prompt.isEmpty, !chat.asking else { return }
        draft = ""
        chat.ask(prompt, mode: mode, lang: lang, topK: Int(topK), onPhone: answerOnPhone,
                 newSearch: newSearch)
        newSearch = false
    }
}
