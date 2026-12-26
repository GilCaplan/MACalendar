import PhotosUI
import SwiftUI
import UIKit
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
        ("Same format", "same"), ("PDF", "pdf"), ("Word", "docx"), ("Text", "txt"),
        ("Picture (PNG)", "png"), ("Picture (JPEG)", "jpg")]

    @State private var mode: Mode = .document
    @State private var direction = 0
    @State private var output = 0
    @State private var options = TranslateOptions.last
    @State private var look = TranslateOptions.last.defaults        // starts as the usual one, kept on the main computer
    @State private var choosing = false                             // the choices opened under their summary
    @State private var startedFromUsual = false
    @State private var jobs: [TranslateJob] = []
    @State private var message = ""
    /// `message` says the server is not there: it goes when the server answers
    @State private var away = false
    @State private var picking = false
    @State private var photo: PhotosPickerItem?                     // a picture from the photo library
    @State private var sending = false
    @State private var input = ""
    @State private var translated = ""
    @State private var translating = false
    @State private var sent = ""                    // the text the shown answer belongs to
    @FocusState private var typing: Bool

    var body: some View {
        NavigationStack {
            VStack(spacing: 12) {
                Picker("Mode", selection: $mode) {
                    ForEach(Mode.allCases, id: \.self) { Text($0.rawValue).tag($0) }
                }
                .pickerStyle(.segmented)
                .onChange(of: mode) { _ in if !away { message = "" } }        // it was about the other one
                if mode == .document || !typing { choices }     // a small phone has no room for them over the keyboard
                if mode == .document {
                    documents
                } else {
                    textBox
                }
                if !message.isEmpty {
                    Text(message).font(.footnote).foregroundStyle(.secondary)
                }
            }
            .padding(.horizontal)
            .navigationTitle("MACTranslate")
            .navigationBarTitleDisplayMode(.inline)             // the large one lay over the switch once the keyboard was up
            .task { await loadOptions() }
            .task { await poll() }
            .task { await followText() }
            .fileImporter(isPresented: $picking,
                          allowedContentTypes: [.pdf, .image, .plainText, .data],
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
        startFromUsual()
    }

    /// Everything chosen, in one line; tapped, the choices open under it. The
    /// usual ones come from the main computer (set on the PC or here), so
    /// most of the time there is nothing to open.
    private var choices: some View {
        VStack(alignment: .leading, spacing: 8) {
            Button {
                withAnimation { choosing.toggle() }
            } label: {
                // what comes back said outright, and that it can be changed: "Auto" with a
                // bare chevron said neither (Gil, 2026-12-22)
                HStack {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Translate").font(.caption).foregroundStyle(.secondary)
                        Text(directionLabel).fontWeight(.semibold)
                        Text(summary).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                    }
                    Spacer()
                    Text(choosing ? "Done" : "Change").font(.subheadline).foregroundStyle(.tint)
                    Image(systemName: choosing ? "chevron.up" : "chevron.down").foregroundStyle(.secondary)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            if choosing {
                if let offered = options.offered, offered.count > 2 {
                    row("Languages") {
                        Menu {
                            ForEach(offered, id: \.code) { lang in
                                Toggle(lang.name, isOn: Binding(get: { (options.chosen ?? []).contains(lang.code) },
                                                                set: { on in Task { await pickLanguage(lang.code, on) } }))
                            }
                        } label: {
                            Text(offered.filter { (options.chosen ?? []).contains($0.code) }.map(\.name).joined(separator: ", "))
                                .lineLimit(1)
                        }
                        .accessibilityIdentifier("translate-languages")
                    }
                }
                row("Translate") {
                    Picker("Direction", selection: $direction) {
                        ForEach(options.directions.indices, id: \.self) { Text(options.directions[$0].label).tag($0) }
                    }
                }
                if mode == .document {
                    row("Comes back as") {
                        Picker("Output", selection: $output) {
                            ForEach(Self.outputs.indices, id: \.self) { Text(Self.outputs[$0].label).tag($0) }
                        }
                    }
                    TranslateLookPicker(options: options, look: $look)
                }
                Button("Make this my usual") { Task { await saveUsual() } }
                    .font(.footnote)
                    .disabled(isUsual)
            }
        }
        .padding(10)
        .background(RoundedRectangle(cornerRadius: 10).fill(Color.secondary.opacity(0.08)))
    }

    private func row<P: View>(_ name: String, @ViewBuilder _ picker: () -> P) -> some View {
        HStack { Text(name); Spacer(); picker().labelsHidden() }
    }

    private var directionLabel: String {
        options.directions.indices.contains(direction) ? options.directions[direction].label : "Either way"
    }

    /// "Same format · David · Match the original": what a new document gets.
    private var summary: String {
        var parts: [String] = []
        if mode == .document { parts.append(Self.outputs[output].label) }
        let tgt = chosen.tgt
        if mode == .document, let lang = options.languages.first(where: { $0.code == tgt }),
           let font = lang.fonts.first(where: { $0.id == (look.fonts[tgt] ?? options.defaults.fonts[tgt]) }) {
            parts.append(font.label)
        }
        if mode == .document { parts.append(TranslateLook.sizeLabel(look.size)) }
        if mode == .document, let n = look.names ?? options.defaults.names,
           let label = options.names?.first(where: { $0.id == n })?.label, n != "keep" {
            parts.append("names \(label.lowercased())")
        }
        return parts.isEmpty ? "Tap to choose" : parts.joined(separator: " · ")
    }

    private var isUsual: Bool {
        let u = options.usual
        let d = chosen
        return look == options.defaults && (u?.src ?? "auto") == d.src && (u?.tgt ?? "auto") == d.tgt
            && (u?.out ?? "same") == Self.outputs[output].value
    }

    /// The first answer of the main computer sets the choices to the usual ones;
    /// later answers leave what was chosen here alone.
    private func startFromUsual() {
        guard !startedFromUsual else { return }
        startedFromUsual = true
        look = options.defaults
        if let u = options.usual {
            if let i = options.directions.firstIndex(where: { $0.src == u.src && $0.tgt == u.tgt }) { direction = i }
            if let i = Self.outputs.firstIndex(where: { $0.value == (u.out ?? "same") }) { output = i }
        }
    }

    private func saveUsual() async {
        let d = chosen
        do {
            try await api.setUsualTranslation(look: look, src: d.src, tgt: d.tgt, out: Self.outputs[output].value)
            if let now = try? await api.translateOptions() { options = now; now.remember() }
            message = "Saved: new documents start this way, here and on the PC."
        } catch {
            message = translateMessage(error)
        }
    }

    /// A language ticked or unticked: kept on the main computer, two at least.
    private func pickLanguage(_ code: String, _ on: Bool) async {
        let order = (options.offered ?? []).map(\.code)
        var now = Set(options.chosen ?? [])
        if on { now.insert(code) } else { now.remove(code) }
        let picked = order.filter { now.contains($0) }
        guard picked.count >= 2 else {
            message = "Keep at least two languages to translate between."
            return
        }
        do {
            try await api.setTranslateLanguages(picked)
            await loadOptions()
        } catch {
            message = translateMessage(error)
        }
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
            PhotosPicker(selection: $photo, matching: .images) {
                Label("Choose a photo", systemImage: "photo.badge.plus")
                    .frame(maxWidth: .infinity)
            }
            .buttonStyle(.bordered)
            .disabled(sending)
            .onChange(of: photo) { item in
                guard let item else { return }
                photo = nil
                Task { await send(item) }
            }
            Text("PDF, Word, PowerPoint, Excel, text or a picture. The translation keeps the layout.")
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
            try await send(Data(contentsOf: url), named: url.lastPathComponent)
        } catch {
            message = "Couldn't send it: \(translateMessage(error))"
        }
    }

    /// A picture from the photo library, as it was shot (often HEIC: the Mac reads it).
    private func send(_ item: PhotosPickerItem) async {
        sending = true
        let assertion = BackgroundAssertion()
        assertion.begin("translate-upload")
        defer { sending = false; assertion.end() }
        do {
            guard let data = try await item.loadTransferable(type: Data.self) else {
                message = "Couldn't read that photo."
                return
            }
            let ext = item.supportedContentTypes.first?.preferredFilenameExtension ?? "jpg"
            try await send(data, named: "Photo \(Date().formatted(.dateTime.day().month().hour().minute())).\(ext)")
        } catch {
            message = "Couldn't send it: \(translateMessage(error))"
        }
    }

    private func send(_ data: Data, named filename: String) async throws {
        let d = chosen
        _ = try await api.startTranslation(filename: filename, data: data,
                                           src: d.src, tgt: d.tgt, out: Self.outputs[output].value,
                                           look: look)
        message = ""
        await refresh()
    }

    private func refresh() async {
        do {
            jobs = try await api.translateJobs()
            if away { message = ""; away = false }
        } catch where APIClient.isCancellation(error) {
        } catch {
            message = error.localizedDescription
            away = true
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
                .focused($typing)
                .toolbar {
                    ToolbarItemGroup(placement: .keyboard) {
                        Spacer()
                        Button("Done") { typing = false }
                    }
                }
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
        typing = false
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
        if job.status == "failed" && mode == .text { message = job.error }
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
            if let names = options.names, !names.isEmpty {
                row("Names") {
                    Picker("Names", selection: Binding(get: { look.names ?? options.defaults.names ?? names[0].id },
                                                       set: { look.names = $0 })) {
                        ForEach(names, id: \.id) { Text($0.label).tag($0.id) }
                    }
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
    @State private var placeable = false            // a PDF, scan or picture: a sentence can be moved
    @State private var place = ""                   // the editor's choice: "", "L", "C", "R"
    @State private var shareURL: URL?
    @State private var editing: TranslateSegment?
    @State private var draft = ""
    @State private var message = ""
    @State private var look: TranslateLook
    @State private var showSentences = false        // folded: the page is what a phone screen is for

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
                        ZoomablePage(image: image)
                            .aspectRatio(image.size, contentMode: .fit)
                            .frame(maxWidth: .infinity)
                            .accessibilityLabel(side == "source" ? "Original page" : "Translated page")
                            .accessibilityHint("Pinch or double-tap to zoom in")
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
                    ProgressView(value: job.progress) {
                        Text(job.stage.isEmpty ? "Translating…" : "Translating – \(job.stage)").font(.caption)
                    }
                }
            }
            if job.status == "failed" {
                Section {
                    Text(job.error).font(.footnote).foregroundStyle(.red)
                    Button { Task { await retry() } } label: { Label("Try again", systemImage: "arrow.clockwise") }
                }
            }
            if let shareURL {
                ShareLink(item: shareURL) { Label("Share the translation", systemImage: "square.and.arrow.up") }
            }
            if job.status == "done" && job.result_ext != "txt" {
                Section {
                    DisclosureGroup("Look: fonts, size, names") {
                        TranslateLookPicker(options: .last, look: $look)
                        Button("Apply") { Task { await restyle() } }
                            .disabled(look == (job.style ?? TranslateLook()))
                    }
                }
            }
            if !message.isEmpty {
                Text(message).font(.footnote).foregroundStyle(.secondary)
            }
            if !segments.isEmpty {
                Section {
                    DisclosureGroup("Sentences (\(segments.count)) — tap one to correct it", isExpanded: $showSentences) {
                        sentences
                    }
                }
            }
        }
        .navigationTitle(job.name)
        .navigationBarTitleDisplayMode(.inline)
        .task(id: "\(side)-\(page)-\(job.status)") { await loadPage() }
        .task(id: job.status) { await loadRest() }
        .task { await follow() }
        .sheet(item: $editing) { s in editor(s) }
    }

    private var sentences: some View {
        ForEach(segments) { s in
            Button {
                draft = s.target
                place = s.place ?? ""
                editing = s
            } label: {
                VStack(alignment: .leading, spacing: 4) {
                    Text(s.source).font(.caption).foregroundStyle(.secondary)
                        .frame(maxWidth: .infinity,
                               alignment: TranslateView.readsRTL(s.source) ? .trailing : .leading)
                    Text(s.target)
                        .frame(maxWidth: .infinity,
                               alignment: TranslateView.readsRTL(s.target) ? .trailing : .leading)
                    if let found = s.check, !found.isEmpty {
                        Text("Check: \(found)")
                            .font(.caption2).foregroundStyle(.orange)
                    }
                    if let p = s.place, let name = Self.placeNames[p] {
                        Label("moved \(name.lowercased())", systemImage: "arrow.left.and.right")
                            .font(.caption2).foregroundStyle(.secondary)
                    }
                }
            }
            .buttonStyle(.plain)
        }
    }

    private func editor(_ s: TranslateSegment) -> some View {
        NavigationStack {
            Form {
                Section("Original") { Text(s.source) }
                Section("Your translation") {
                    TextEditor(text: $draft)
                        .environment(\.layoutDirection,
                                     TranslateView.readsRTL(draft) ? .rightToLeft : .leftToRight)
                        .frame(minHeight: 100)
                }
                if placeable {
                    Section {
                        Picker("Place on the page", selection: $place) {
                            Text("Automatic").tag("")
                            ForEach(["L", "C", "R"], id: \.self) { Text(Self.placeNames[$0] ?? $0).tag($0) }
                        }
                        .pickerStyle(.segmented)
                    } header: {
                        Text("Place on the page")
                    } footer: {
                        Text("Moves it to the left, the middle or the right of the page's text, as wide as it is. "
                             + "Automatic puts it back where the translation laid it out.")
                    }
                }
            }
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { editing = nil } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Save") {
                        let text = draft, moved = place
                        editing = nil
                        Task { await save(s, text: text, place: moved) }
                    }
                }
            }
        }
    }

    private func retry() async {
        do {
            try await api.retryTranslation(job.id)
            message = ""
            if let now = try? await api.translateJob(job.id) { job = now }
        } catch {
            message = translateMessage(error)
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
        } catch where APIClient.isCancellation(error) {
            // another read of the page took over: no message, and not the last page either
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
        if message.hasPrefix("Rebuilding") || message.hasPrefix("Moving") { message = "" }
        if let r = try? await api.translateSegments(job.id) {
            segments = r.segments
            placeable = r.placeable
        } else {
            segments = []
        }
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

    static let placeNames = ["L": "Left", "C": "Centre", "R": "Right"]

    /// The text and the place, each sent only when it changed.
    private func save(_ s: TranslateSegment, text: String, place: String) async {
        let moved = place != (s.place ?? "")
        let fixed = text.trimmingCharacters(in: .whitespacesAndNewlines) != s.target
        do {
            if moved {
                try await api.placeSentence(job.id, index: s.i,
                                            place: ["L": "left", "C": "centre", "R": "right"][place] ?? "auto")
            }
            if fixed || !moved {
                try await api.correctTranslation(job.id, index: s.i, text: text)
            }
            message = moved && !fixed ? "Moving the sentence…" : "Rebuilding the document with your correction…"
            // follow() sees the job run and finish; loadRest/loadPage rerun on "done"
            if let now = try? await api.translateJob(job.id) { job = now }
        } catch {
            message = translateMessage(error)
        }
    }

}

/// A page you enlarge INSIDE its box: the box keeps the fitted page's size, so
/// pinching never moves the rest of the screen. Pinch to zoom, drag to look
/// around, double-tap a spot to zoom in on it or back out to the whole page.
/// UIScrollView rather than a SwiftUI gesture: it zooms about the fingers and
/// pans with momentum, and at the whole page it has nothing to scroll, so a
/// drag still scrolls the list around it.
struct ZoomablePage: UIViewRepresentable {
    let image: UIImage
    var maxScale: CGFloat = 6

    func makeCoordinator() -> Coordinator { Coordinator() }

    func makeUIView(context: Context) -> PageScrollView {
        let scroll = PageScrollView()
        scroll.delegate = context.coordinator
        scroll.minimumZoomScale = 1
        scroll.maximumZoomScale = maxScale
        scroll.showsHorizontalScrollIndicator = false
        scroll.showsVerticalScrollIndicator = false
        scroll.clipsToBounds = true
        scroll.imageView.image = image
        scroll.imageView.contentMode = .scaleAspectFit
        let tap = UITapGestureRecognizer(target: context.coordinator,
                                         action: #selector(Coordinator.doubleTap(_:)))
        tap.numberOfTapsRequired = 2
        scroll.addGestureRecognizer(tap)
        return scroll
    }

    func updateUIView(_ scroll: PageScrollView, context: Context) {
        if scroll.imageView.image !== image {     // another page or side: start whole
            scroll.setZoomScale(1, animated: false)
            scroll.imageView.image = image
        }
    }

    final class Coordinator: NSObject, UIScrollViewDelegate {
        func viewForZooming(in scrollView: UIScrollView) -> UIView? {
            (scrollView as? PageScrollView)?.imageView
        }

        @objc func doubleTap(_ tap: UITapGestureRecognizer) {
            guard let scroll = tap.view as? PageScrollView else { return }
            if scroll.zoomScale > scroll.minimumZoomScale {
                scroll.setZoomScale(scroll.minimumZoomScale, animated: true)
                return
            }
            let at = tap.location(in: scroll.imageView)
            let scale = min(3, scroll.maximumZoomScale)
            let size = CGSize(width: scroll.bounds.width / scale, height: scroll.bounds.height / scale)
            scroll.zoom(to: CGRect(x: at.x - size.width / 2, y: at.y - size.height / 2,
                                   width: size.width, height: size.height), animated: true)
        }
    }
}

/// The scroll view behind ZoomablePage: at the whole page the picture fills the
/// box exactly; a new box size (rotation) starts whole again rather than
/// keeping a zoom laid out for the old one.
final class PageScrollView: UIScrollView {
    let imageView = UIImageView()
    private var laidOutFor: CGSize = .zero

    override init(frame: CGRect) {
        super.init(frame: frame)
        addSubview(imageView)
    }

    required init?(coder: NSCoder) { fatalError("init(coder:) is not used") }

    override func layoutSubviews() {
        super.layoutSubviews()
        guard bounds.size != laidOutFor else { return }
        laidOutFor = bounds.size
        zoomScale = 1
        imageView.frame = CGRect(origin: .zero, size: bounds.size)
        contentSize = bounds.size
    }
}
