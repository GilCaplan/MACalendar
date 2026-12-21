import SwiftUI
import UniformTypeIdentifiers

/// Add things in bulk (TASKS 68): "Add or upload…" in the mic badge's menu.
/// Two kinds of input, and the phone only routes them — the hub does the work:
///
/// - **JSON** (a file or pasted, starting with `{`): `POST /upload`, where the
///   hub checks and creates every item (`assistant/upload/FORMAT.md`) and
///   answers per item. Offline it is queued like any write; replaying it is
///   safe, because the server skips what it already has (a key per item).
/// - **Plain text** (anything else): each non-empty line is a typed command,
///   read by the assistant exactly as if typed into the mic's text box
///   (`/voice/text`, `input: "text"`). Offline the lines join the command
///   queue and are read when the server is back.
struct UploadSheet: View {
    @EnvironmentObject var api: APIClient
    @Environment(\.dismiss) private var dismiss
    @State private var text = ""
    @State private var picking = false
    @State private var result = ""
    @State private var busy = false
    @State private var ask = ""
    @State private var drafting = false

    /// The server's own cap, checked here first so a big file is refused at once.
    static let maxBytes = 1024 * 1024
    /// Pasted text is read one line at a time by the assistant; a page of
    /// lines is a list, more is almost certainly the wrong thing pasted.
    static let maxLines = 50

    /// JSON when it opens like JSON (a list is JSON too, and gets the
    /// "not a JSON object" answer rather than being read as commands);
    /// anything else is commands.
    static func isJSON(_ text: String) -> Bool {
        let t = text.trimmingCharacters(in: .whitespacesAndNewlines)
        return t.hasPrefix("{") || t.hasPrefix("[")
    }

    /// The commands in pasted text: one per non-empty line, trimmed.
    static func commands(in text: String) -> [String] {
        text.split(whereSeparator: \.isNewline)
            .map { $0.trimmingCharacters(in: .whitespaces) }
            .filter { !$0.isEmpty }
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField("e.g. dentist Tuesday 3pm, call the bank", text: $ask, axis: .vertical)
                        .lineLimit(1...4)
                        .accessibilityIdentifier("upload-draft-ask")
                    Button { Task { await draft() } } label: {
                        Label(drafting ? "Drafting…" : "Draft with AI", systemImage: "sparkles")
                    }
                    .disabled(drafting || ask.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                    .accessibilityIdentifier("upload-draft")
                } header: {
                    Text("Draft with AI")
                } footer: {
                    Text("Say what to add; the AI writes the JSON below for you to read and edit. "
                         + "Nothing is added until you press Upload.")
                }
                Section {
                    Button { picking = true } label: { Label("Choose a JSON file", systemImage: "doc") }
                        .accessibilityIdentifier("upload-choose")
                    Button { Task { await copyFormat() } } label: {
                        Label("Copy the JSON format", systemImage: "doc.on.doc")
                    }
                    .accessibilityIdentifier("upload-copy-format")
                    Button {
                        if let s = UIPasteboard.general.string { text = s }
                    } label: { Label("Paste", systemImage: "doc.on.clipboard") }
                        .accessibilityIdentifier("upload-paste")
                    TextEditor(text: $text)
                        .font(.system(.footnote, design: .monospaced))
                        .frame(minHeight: 180)
                        .accessibilityIdentifier("upload-text")
                } footer: {
                    Text("Paste or type plain text, one thing per line (\"dentist Tuesday at 3\", "
                         + "\"buy milk\"), and the assistant reads each line. Or paste JSON: copy "
                         + "the format to write it, or to ask an AI to write it for you.")
                }
                if !result.isEmpty {
                    Section("Result") {
                        Text(result).font(.callout).textSelection(.enabled)
                    }
                }
            }
            .navigationTitle("Upload")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Close") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button(Self.isJSON(text) ? "Upload" : "Add") { Task { await upload() } }
                        .disabled(busy || text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                        .accessibilityIdentifier("upload-send")
                }
            }
            .fileImporter(isPresented: $picking, allowedContentTypes: [.json, .plainText],
                          allowsMultipleSelection: false) { picked in
                if case .success(let urls) = picked, let url = urls.first { load(url) }
            }
        }
    }

    /// The hub's format (`GET /upload/format`, the same text as FORMAT.md)
    /// onto the clipboard. The last copy is kept, so it works away from
    /// the server too.
    private func copyFormat() async {
        let key = "upload.formatText"
        var format = UserDefaults.standard.string(forKey: key)
        if let data = try? await api.request("/upload/format"),
           let got = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
           let fresh = got["format"] as? String, !fresh.isEmpty {
            format = fresh
            UserDefaults.standard.set(fresh, forKey: key)
        }
        guard let format else {
            result = "The format comes from the server; connect to it once, then copy."
            return
        }
        UIPasteboard.general.string = format
        result = "The JSON format is copied."
    }

    /// The words to the hub's model (`POST /upload/draft`, T24), which writes
    /// a file and applies nothing: the JSON lands in the box below, and only
    /// Upload sends it. A model call, so it is given a long wait; with no
    /// hub there is no model to ask, and it says so rather than queueing.
    private func draft() async {
        drafting = true; defer { drafting = false }
        let words = ask.trimmingCharacters(in: .whitespacesAndNewlines)
        do {
            let data = try await api.request("/upload/draft", method: "POST",
                                             body: ["text": words, "source": "ios"],
                                             timeout: Self.draftWait)
            let got = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
            result = Self.draftSummary(got)
            if (got["count"] as? Int ?? 0) > 0, let json = got["json"] as? String { text = json }
        } catch APIError.offline, APIError.badURL {
            result = "Drafting needs the server's AI; connect to it and try again."
        } catch {
            result = "No draft: " + ((error as? APIError)?.serverSentence ?? error.localizedDescription)
        }
    }

    /// A draft is a model writing a whole file: longer than a quick model call.
    static let draftWait: TimeInterval = 180

    /// What the draft came to: how many items, then anything the upload
    /// would refuse or the person should check (the same words as the Mac).
    static func draftSummary(_ got: [String: Any]) -> String {
        let n = got["count"] as? Int ?? 0
        guard n > 0 else { return "The AI found nothing to add in that. Say a day, a time, or a thing to do." }
        var lines = ["Drafted \(n) item\(n == 1 ? "" : "s"). Read it, edit it if you like, then Upload."]
        lines += (got["problems"] as? [String]) ?? []
        lines += (got["warnings"] as? [String]) ?? []
        return lines.joined(separator: "\n")
    }

    private func load(_ url: URL) {
        let ok = url.startAccessingSecurityScopedResource()
        defer { if ok { url.stopAccessingSecurityScopedResource() } }
        guard let data = try? Data(contentsOf: url) else { result = "That file could not be read."; return }
        guard data.count <= Self.maxBytes else { result = "That file is larger than 1 MB."; return }
        text = String(decoding: data, as: UTF8.self)
    }

    /// JSON as it arrives from a paste: the phone's curly quotes made straight
    /// again (typing turns " into “ ”, which no JSON reader takes), a ```json
    /// fence from a chat answer and a byte-order mark taken off.
    static func cleaned(_ text: String) -> String {
        var t = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if t.hasPrefix("\u{FEFF}") { t.removeFirst() }
        if t.hasPrefix("```") {
            t = t.components(separatedBy: "\n").dropFirst().joined(separator: "\n")
            if let end = t.range(of: "```", options: .backwards) { t = String(t[..<end.lowerBound]) }
        }
        return t.replacingOccurrences(of: "\u{201C}", with: "\"").replacingOccurrences(of: "\u{201D}", with: "\"")
            .replacingOccurrences(of: "\u{2018}", with: "'").replacingOccurrences(of: "\u{2019}", with: "'")
    }

    private func upload() async {
        busy = true; defer { busy = false }
        let clean = Self.cleaned(text)
        let raw = Data(clean.utf8)
        guard raw.count <= Self.maxBytes else { result = "That is larger than 1 MB."; return }
        guard Self.isJSON(clean) else { await sendLines(); return }
        guard let any = try? JSONSerialization.jsonObject(with: raw) else {
            result = "That is not valid JSON."
            return
        }
        // a plain list of items is fine: the hub sorts events from to-dos
        guard let doc = (any as? [String: Any]) ?? (any as? [Any]).map({ ["items": $0] as [String: Any] }) else {
            result = "That is not a JSON object or a list of items."
            return
        }
        result = await api.uploadItems(doc)
    }

    /// Each line to the assistant, in order, as a typed command. When the
    /// server cannot be reached, that line and the rest are queued.
    private func sendLines() async {
        let lines = Self.commands(in: text)
        guard !lines.isEmpty else { result = "Nothing to add."; return }
        guard lines.count <= Self.maxLines else {
            result = "That is \(lines.count) lines; add at most \(Self.maxLines) at a time."
            return
        }
        var done: [String] = []
        for (i, line) in lines.enumerated() {
            do {
                let r = try await api.sendText(line, input: "text")
                done.append("\(i + 1). \(r.message)")
            } catch APIError.offline, APIError.badURL {
                for rest in lines[i...] { _ = LocalStore.shared.enqueueTyped(rest) }
                done.append("The server is away: \(lines.count - i) saved on this phone, "
                            + "read when it is back.")
                break
            } catch {
                done.append("\(i + 1). Not added: \(error.localizedDescription)")
            }
            result = done.joined(separator: "\n")
        }
        result = done.joined(separator: "\n")
    }
}
