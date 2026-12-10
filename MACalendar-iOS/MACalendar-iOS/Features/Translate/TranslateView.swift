import SwiftUI
import UniformTypeIdentifiers

/// Translate. Declared in `Features/FeatureRegistry.swift`; the Mac side is
/// `assistant/features/translate/`. The phone sends a document to the Mac/PC,
/// which translates it and keeps the layout; the phone shows both pages and
/// shares the result. Calls are in `TranslateAPI.swift` (which says which
/// writes queue offline and why the others do not).
struct TranslateView: View {
    @EnvironmentObject var api: APIClient

    enum Mode: String, CaseIterable { case document = "Document", text = "Text" }
    static let directions: [(label: String, src: String, tgt: String)] = [
        ("Auto", "auto", "auto"), ("English → Hebrew", "en", "he"), ("Hebrew → English", "he", "en")]
    static let outputs: [(label: String, value: String)] = [
        ("Same format", "same"), ("PDF", "pdf"), ("Word", "docx"), ("Text", "txt")]

    @State private var mode: Mode = .document
    @State private var direction = 0
    @State private var output = 0
    @State private var jobs: [TranslateJob] = []
    @State private var message = ""
    @State private var picking = false
    @State private var sending = false
    @State private var input = ""
    @State private var translated = ""
    @State private var translating = false

    var body: some View {
        NavigationStack {
            VStack(spacing: 12) {
                Picker("Mode", selection: $mode) {
                    ForEach(Mode.allCases, id: \.self) { Text($0.rawValue).tag($0) }
                }
                .pickerStyle(.segmented)
                HStack {
                    Picker("Direction", selection: $direction) {
                        ForEach(Self.directions.indices, id: \.self) { Text(Self.directions[$0].label).tag($0) }
                    }
                    if mode == .document {
                        Picker("Output", selection: $output) {
                            ForEach(Self.outputs.indices, id: \.self) { Text(Self.outputs[$0].label).tag($0) }
                        }
                    }
                }
                if mode == .document { documents } else { textBox }
                if !message.isEmpty {
                    Text(message).font(.footnote).foregroundStyle(.secondary)
                }
            }
            .padding(.horizontal)
            .navigationTitle("Translate")
            .task { await poll() }
            .fileImporter(isPresented: $picking,
                          allowedContentTypes: [.pdf, .plainText, .data],
                          allowsMultipleSelection: false) { result in
                if case .success(let urls) = result, let url = urls.first {
                    Task { await send(url) }
                }
            }
        }
    }

    // MARK: documents

    private var documents: some View {
        VStack(spacing: 8) {
            Button {
                picking = true
            } label: {
                Label(sending ? "Sending…" : "Choose a document", systemImage: "doc.badge.plus")
                    .frame(maxWidth: .infinity)
            }
            .buttonStyle(.borderedProminent)
            .disabled(sending)
            Text("PDF, Word, PowerPoint, Excel or text. The translation keeps the layout.")
                .font(.caption).foregroundStyle(.secondary)
            List(jobs) { job in
                NavigationLink {
                    TranslateJobView(job: job)
                } label: {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(job.name).lineLimit(1)
                        if job.busy {
                            ProgressView(value: job.progress)
                        } else {
                            Text(job.status == "failed" ? job.error : "\(job.src) → \(job.tgt)")
                                .font(.caption).foregroundStyle(job.status == "failed" ? .red : .secondary)
                        }
                    }
                }
                .swipeActions {
                    Button(role: .destructive) {
                        Task { try? await api.deleteTranslation(job.id); await refresh() }
                    } label: { Label("Delete", systemImage: "trash") }
                }
            }
            .listStyle(.plain)
            .refreshable { await refresh() }
        }
    }

    private func send(_ url: URL) async {
        sending = true
        defer { sending = false }
        let scoped = url.startAccessingSecurityScopedResource()
        defer { if scoped { url.stopAccessingSecurityScopedResource() } }
        do {
            let data = try Data(contentsOf: url)
            let d = Self.directions[direction]
            _ = try await api.startTranslation(filename: url.lastPathComponent, data: data,
                                               src: d.src, tgt: d.tgt, out: Self.outputs[output].value)
            message = ""
            await refresh()
        } catch {
            message = "Couldn't send it: \(error.localizedDescription)"
        }
    }

    private func refresh() async {
        do {
            jobs = try await api.translateJobs()
        } catch {
            message = error.localizedDescription
        }
    }

    /// Re-read every 2 s while a job is running, every 30 s otherwise.
    private func poll() async {
        while !Task.isCancelled {
            await refresh()
            let wait: UInt64 = jobs.contains(where: \.busy) ? 2 : 30
            try? await Task.sleep(nanoseconds: wait * 1_000_000_000)
        }
    }

    // MARK: text

    private var textBox: some View {
        VStack(spacing: 8) {
            TextEditor(text: $input)
                .environment(\.layoutDirection, Self.isHebrew(input) ? .rightToLeft : .leftToRight)
                .frame(minHeight: 120)
                .overlay(RoundedRectangle(cornerRadius: 8).stroke(.quaternary))
            Button {
                Task { await translateText() }
            } label: {
                Label(translating ? "Translating…" : "Translate", systemImage: "character.book.closed")
                    .frame(maxWidth: .infinity)
            }
            .buttonStyle(.borderedProminent)
            .disabled(translating || input.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            ScrollView {
                Text(translated)
                    .textSelection(.enabled)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .environment(\.layoutDirection, Self.isHebrew(translated) ? .rightToLeft : .leftToRight)
            }
        }
    }

    private func translateText() async {
        translating = true
        defer { translating = false }
        let d = Self.directions[direction]
        do {
            translated = try await api.translateText(input, src: d.src, tgt: d.tgt).translation
            message = ""
        } catch {
            message = "Couldn't translate: \(error.localizedDescription)"
        }
    }

    /// Mostly Hebrew letters? The same test as `detect.py`'s `detect_language`.
    static func isHebrew(_ s: String) -> Bool {
        var he = 0, latin = 0
        for u in s.unicodeScalars {
            if (0x0590...0x05FF).contains(u.value) { he += 1 }
            else if (0x41...0x5A).contains(u.value) || (0x61...0x7A).contains(u.value) { latin += 1 }
        }
        return he > 0 && he >= latin
    }
}

/// One translation: the source and translated page, page by page; share the
/// file; every sentence with its translation, and a correction rebuilds the file.
struct TranslateJobView: View {
    @EnvironmentObject var api: APIClient
    let job: TranslateJob

    @State private var side = "result"
    @State private var page = 0
    @State private var image: UIImage?
    @State private var segments: [TranslateSegment] = []
    @State private var shareURL: URL?
    @State private var editing: TranslateSegment?
    @State private var draft = ""
    @State private var message = ""

    var body: some View {
        List {
            Section {
                Picker("Show", selection: $side) {
                    Text("Original").tag("source")
                    Text("Translation").tag("result")
                }
                .pickerStyle(.segmented)
                Group {
                    if let image {
                        Image(uiImage: image).resizable().scaledToFit()
                    } else {
                        ProgressView().frame(maxWidth: .infinity, minHeight: 200)
                    }
                }
                HStack {
                    Button { page = max(0, page - 1) } label: { Image(systemName: "chevron.left") }
                        .disabled(page == 0)
                    Spacer()
                    Text("page \(page + 1)").font(.caption)
                    Spacer()
                    Button { page += 1 } label: { Image(systemName: "chevron.right") }
                }
                .buttonStyle(.borderless)
            }
            if let shareURL {
                ShareLink(item: shareURL) { Label("Share the translation", systemImage: "square.and.arrow.up") }
            }
            if !message.isEmpty {
                Text(message).font(.footnote).foregroundStyle(.secondary)
            }
            Section("Sentences — tap one to correct it") {
                ForEach(segments) { s in
                    Button {
                        draft = s.target
                        editing = s
                    } label: {
                        VStack(alignment: .leading, spacing: 4) {
                            Text(s.source).font(.caption).foregroundStyle(.secondary)
                                .frame(maxWidth: .infinity,
                                       alignment: TranslateView.isHebrew(s.source) ? .trailing : .leading)
                            Text(s.target)
                                .frame(maxWidth: .infinity,
                                       alignment: TranslateView.isHebrew(s.target) ? .trailing : .leading)
                            if !s.problems.isEmpty {
                                Text("repaired: \(s.problems.joined(separator: ", "))")
                                    .font(.caption2).foregroundStyle(.orange)
                            }
                        }
                    }
                    .buttonStyle(.plain)
                }
            }
        }
        .navigationTitle(job.name)
        .navigationBarTitleDisplayMode(.inline)
        .task(id: "\(side)-\(page)") { await loadPage() }
        .task { await loadRest() }
        .sheet(item: $editing) { s in
            NavigationStack {
                Form {
                    Section("Original") { Text(s.source) }
                    Section("Your translation") {
                        TextEditor(text: $draft)
                            .environment(\.layoutDirection,
                                         TranslateView.isHebrew(draft) ? .rightToLeft : .leftToRight)
                            .frame(minHeight: 100)
                    }
                }
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) { Button("Cancel") { editing = nil } }
                    ToolbarItem(placement: .confirmationAction) {
                        Button("Save") {
                            let text = draft
                            editing = nil
                            Task { await correct(s, text) }
                        }
                    }
                }
            }
        }
    }

    private func loadPage() async {
        image = nil
        do {
            let data = try await api.translatePage(job.id, page: page, side: side)
            image = UIImage(data: data)
        } catch {
            if page > 0 { page -= 1 } else { message = error.localizedDescription }
        }
    }

    private func loadRest() async {
        segments = (try? await api.translateSegments(job.id)) ?? []
        if job.status == "done" { shareURL = try? await api.translateResult(job) }
    }

    private func correct(_ s: TranslateSegment, _ text: String) async {
        do {
            try await api.correctTranslation(job.id, index: s.i, text: text)
            message = "Rebuilding the document with your correction…"
            try? await Task.sleep(nanoseconds: 3_000_000_000)
            await loadRest()
            await loadPage()
            message = ""
        } catch {
            message = error.localizedDescription
        }
    }
}
