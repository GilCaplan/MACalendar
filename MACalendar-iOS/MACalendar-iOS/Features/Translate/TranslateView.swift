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
    static let outputs: [(label: String, value: String)] = [
        ("Same format", "same"), ("PDF", "pdf"), ("Word", "docx"), ("Text", "txt")]

    @State private var mode: Mode = .document
    @State private var direction = 0
    @State private var output = 0
    @State private var options = TranslateOptions.last
    @AppStorage("translate.fonts") private var fontsJSON = ""       // {language: font}; "" = the defaults
    @AppStorage("translate.size") private var size = 0.0            // 0 = the default
    @State private var jobs: [TranslateJob] = []
    @State private var message = ""
    @State private var picking = false
    @State private var sending = false
    @State private var input = ""
    @State private var translated = ""
    @State private var translating = false
    @State private var sent = ""                    // the text the shown answer belongs to

    var body: some View {
        NavigationStack {
            VStack(spacing: 12) {
                Picker("Mode", selection: $mode) {
                    ForEach(Mode.allCases, id: \.self) { Text($0.rawValue).tag($0) }
                }
                .pickerStyle(.segmented)
                HStack {
                    Picker("Direction", selection: $direction) {
                        ForEach(options.directions.indices, id: \.self) { Text(options.directions[$0].label).tag($0) }
                    }
                    if mode == .document {
                        Picker("Output", selection: $output) {
                            ForEach(Self.outputs.indices, id: \.self) { Text(Self.outputs[$0].label).tag($0) }
                        }
                    }
                }
                if mode == .document {
                    DisclosureGroup("Fonts and text size") {
                        TranslateLookPicker(options: options, look: look)
                    }
                    documents
                } else {
                    textBox
                }
                if !message.isEmpty {
                    Text(message).font(.footnote).foregroundStyle(.secondary)
                }
            }
            .padding(.horizontal)
            .navigationTitle("Translate")
            .task { await loadOptions() }
            .task { await poll() }
            .task { await followText() }
            .fileImporter(isPresented: $picking,
                          allowedContentTypes: [.pdf, .plainText, .data],
                          allowsMultipleSelection: false) { result in
                if case .success(let urls) = result, let url = urls.first {
                    Task { await send(url) }
                }
            }
        }
    }

    // MARK: the choices

    private func loadOptions() async {
        guard let now = try? await api.translateOptions(), !now.directions.isEmpty else { return }
        if now.directions != options.directions { direction = 0 }
        options = now
        now.remember()
    }

    /// The fonts and size chosen here, over the main computer's defaults. A font
    /// kept for a language that is no longer offered is left out.
    private var look: Binding<TranslateLook> {
        Binding(get: {
            let kept = (try? JSONDecoder().decode([String: String].self, from: Data(fontsJSON.utf8))) ?? [:]
            var v = options.defaults
            for lang in options.languages {
                if let f = kept[lang.code], lang.fonts.contains(where: { $0.id == f }) { v.fonts[lang.code] = f }
            }
            if size > 0 { v.size = size }
            return v
        }, set: { fontsJSON = $0.fontsJSON; size = $0.size })
    }

    private var chosen: (src: String, tgt: String) {
        let d = options.directions.indices.contains(direction) ? options.directions[direction] : options.directions[0]
        return (d.src ?? "auto", d.tgt ?? "auto")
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
            .accentProminent()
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
                        Task {
                            do { try await api.deleteTranslation(job.id) } catch { message = translateMessage(error) }
                            await refresh()
                        }
                    } label: { Label("Delete", systemImage: "trash") }
                }
            }
            .listStyle(.plain)
            .refreshable { await refresh() }
        }
    }

    private func send(_ url: URL) async {
        sending = true
        let assertion = BackgroundAssertion()       // finish sending if the app is left meanwhile
        assertion.begin("translate-upload")
        defer { sending = false; assertion.end() }
        let scoped = url.startAccessingSecurityScopedResource()
        defer { if scoped { url.stopAccessingSecurityScopedResource() } }
        do {
            let data = try Data(contentsOf: url)
            let d = chosen
            _ = try await api.startTranslation(filename: url.lastPathComponent, data: data,
                                               src: d.src, tgt: d.tgt, out: Self.outputs[output].value,
                                               look: look.wrappedValue)
            message = ""
            await refresh()
        } catch {
            message = "Couldn't send it: \(translateMessage(error))"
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
                .environment(\.layoutDirection, Self.readsRTL(input) ? .rightToLeft : .leftToRight)
                .frame(minHeight: 120)
                .overlay(RoundedRectangle(cornerRadius: 8).stroke(.quaternary))
            Button {
                Task { await translateText() }
            } label: {
                Label(translating ? "Translating…" : "Translate", systemImage: "character.book.closed")
                    .frame(maxWidth: .infinity)
            }
            .accentProminent()
            .disabled(translating || input.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            ScrollView {
                Text(translated)
                    .textSelection(.enabled)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .environment(\.layoutDirection, Self.readsRTL(translated) ? .rightToLeft : .leftToRight)
            }
        }
    }

    private func translateText() async {
        translating = true
        sent = input
        let assertion = BackgroundAssertion()
        assertion.begin("translate-text")
        defer { assertion.end() }
        let d = chosen
        do {
            show(try await api.translateText(input, src: d.src, tgt: d.tgt))
            message = ""
        } catch {
            translating = false
            message = "Couldn't translate: \(translateMessage(error))"
        }
    }

    /// What the main computer says of the last text. Opened again after it was
    /// sent, the box is empty: the text and its answer are put back.
    private func show(_ t: TranslatedText) {
        guard let job = t.job else { translating = false; return }
        if sent.isEmpty && input.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            input = t.text
            sent = t.text
        }
        guard t.text == sent else { return }        // an answer about an older text
        translating = job.busy
        if job.status == "done" { translated = t.translation }
        if job.status == "failed" { message = job.error }
    }

    /// Follows the last text while the tab is open; the work itself does not need it.
    private func followText() async {
        while !Task.isCancelled {
            if let t = try? await api.latestTranslatedText() { show(t) }
            try? await Task.sleep(nanoseconds: (translating ? 1 : 20) * 1_000_000_000)
        }
    }

    /// Mostly right-to-left letters, of any alphabet? The same test as `languages.reads_rtl`.
    static func readsRTL(_ s: String) -> Bool {
        var rtl = 0, other = 0
        for u in s.unicodeScalars where u.properties.isAlphabetic {
            switch u.value {
            case 0x0590...0x08FF, 0xFB1D...0xFDFF, 0xFE70...0xFEFC: rtl += 1
            default: other += 1
            }
        }
        return rtl > 0 && rtl >= other
    }
}

/// A font per language and the text size, for a file about to be sent or one already translated.
struct TranslateLookPicker: View {
    let options: TranslateOptions
    @Binding var look: TranslateLook

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            ForEach(options.languages, id: \.code) { lang in
                row("\(lang.name) font") {
                    Picker("\(lang.name) font", selection: font(lang.code)) {
                        ForEach(lang.fonts, id: \.id) { Text($0.label).tag($0.id) }
                    }
                }
            }
            row("Text size") {
                Picker("Text size", selection: $look.size) {
                    ForEach(options.sizes, id: \.self) { Text(TranslateLook.sizeLabel($0)).tag($0) }
                }
            }
        }
    }

    private func font(_ code: String) -> Binding<String> {
        Binding(get: { look.fonts[code] ?? options.defaults.fonts[code] ?? "" },
                set: { look.fonts[code] = $0 })
    }

    private func row<P: View>(_ name: String, @ViewBuilder _ picker: () -> P) -> some View {
        HStack {
            Text(name)
            Spacer()
            picker().labelsHidden()
        }
    }
}

/// One translation: the source and translated page, page by page; share the
/// file; every sentence with its translation, and a correction rebuilds the
/// file. It follows the job while it runs (it held a snapshot and never knew
/// the job had finished), opens on the original until the translation exists,
/// and stops Next at the last page.
struct TranslateJobView: View {
    @EnvironmentObject var api: APIClient

    @State private var job: TranslateJob
    @State private var side = "source"
    @State private var page = 0
    @State private var atLastPage = false
    @State private var image: UIImage?
    @State private var segments: [TranslateSegment] = []
    @State private var shareURL: URL?
    @State private var editing: TranslateSegment?
    @State private var draft = ""
    @State private var message = ""
    @State private var look: TranslateLook

    init(job: TranslateJob) {
        _job = State(initialValue: job)
        _look = State(initialValue: job.style ?? TranslateLook())
        _side = State(initialValue: job.status == "done" ? "result" : "source")
    }

    var body: some View {
        List {
            Section {
                Picker("Show", selection: $side) {
                    Text("Original").tag("source")
                    Text("Translation").tag("result")
                }
                .pickerStyle(.segmented)
                .disabled(job.status != "done")
                Group {
                    if let image {
                        Image(uiImage: image).resizable().scaledToFit()
                    } else if job.busy && side == "result" {
                        ProgressView(value: job.progress).frame(maxWidth: .infinity, minHeight: 200)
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
                        .disabled(atLastPage)
                }
                .buttonStyle(.borderless)
            }
            if job.busy {
                Section {
                    ProgressView(value: job.progress) { Text("Translating…").font(.caption) }
                }
            }
            if job.status == "failed" {
                Text(job.error).font(.footnote).foregroundStyle(.red)
            }
            if let shareURL {
                ShareLink(item: shareURL) { Label("Share the translation", systemImage: "square.and.arrow.up") }
            }
            if job.status == "done" && job.result_ext != "txt" {
                Section {
                    DisclosureGroup("Fonts and text size") {
                        TranslateLookPicker(options: .last, look: $look)
                        Button("Apply") { Task { await restyle() } }
                            .disabled(look == (job.style ?? TranslateLook()))
                    }
                }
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
                                       alignment: TranslateView.readsRTL(s.source) ? .trailing : .leading)
                            Text(s.target)
                                .frame(maxWidth: .infinity,
                                       alignment: TranslateView.readsRTL(s.target) ? .trailing : .leading)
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
        .task(id: "\(side)-\(page)-\(job.status)") { await loadPage() }
        .task(id: job.status) { await loadRest() }
        .task { await follow() }
        .sheet(item: $editing) { s in
            NavigationStack {
                Form {
                    Section("Original") { Text(s.source) }
                    Section("Your translation") {
                        TextEditor(text: $draft)
                            .environment(\.layoutDirection,
                                         TranslateView.readsRTL(draft) ? .rightToLeft : .leftToRight)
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

    /// Re-read the job every 2 s while it is queued or running.
    private func follow() async {
        while !Task.isCancelled {
            if job.busy, let now = try? await api.translateJob(job.id) {
                if now.status == "done" && job.status != "done" { side = "result" }
                job = now
            }
            try? await Task.sleep(nanoseconds: 2_000_000_000)
        }
    }

    private func loadPage() async {
        image = nil
        if side == "result" && job.status != "done" { return }
        do {
            let data = try await api.translatePage(job.id, page: page, side: side)
            image = UIImage(data: data)
        } catch {
            if page > 0 {                       // past the last page: step back and stop there
                atLastPage = true
                page -= 1
            } else {
                message = translateMessage(error)
            }
        }
    }

    private func loadRest() async {
        guard job.status == "done" else { return }
        if message.hasPrefix("Rebuilding") { message = "" }
        segments = (try? await api.translateSegments(job.id)) ?? []
        shareURL = try? await api.translateResult(job)
    }

    private func restyle() async {
        do {
            try await api.restyleTranslation(job.id, look: look)
            message = "Rebuilding the document in this look…"
            if let now = try? await api.translateJob(job.id) { job = now }
        } catch {
            message = translateMessage(error)
        }
    }

    private func correct(_ s: TranslateSegment, _ text: String) async {
        do {
            try await api.correctTranslation(job.id, index: s.i, text: text)
            message = "Rebuilding the document with your correction…"
            // follow() sees the job run and finish; loadRest/loadPage rerun on "done"
            if let now = try? await api.translateJob(job.id) { job = now }
        } catch {
            message = translateMessage(error)
        }
    }
}
