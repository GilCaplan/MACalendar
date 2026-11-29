import SwiftUI
import UniformTypeIdentifiers

/// Upload events and to-dos from a JSON file (TASKS 68): the phone's "+" beside
/// the voice button. Only the UI lives here — the hub checks and creates
/// every item (`POST /upload`, `assistant/upload/FORMAT.md`) and answers per
/// item. Offline it is queued like any write; replaying it is safe, because
/// the server skips what it already has (a key per item).
struct UploadSheet: View {
    @EnvironmentObject var api: APIClient
    @Environment(\.dismiss) private var dismiss
    @State private var text = ""
    @State private var picking = false
    @State private var result = ""
    @State private var busy = false

    /// The server's own cap, checked here first so a big file is refused at once.
    static let maxBytes = 1024 * 1024

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Button { picking = true } label: { Label("Choose a JSON file", systemImage: "doc") }
                        .accessibilityIdentifier("upload-choose")
                    TextEditor(text: $text)
                        .font(.system(.footnote, design: .monospaced))
                        .frame(minHeight: 180)
                        .accessibilityIdentifier("upload-text")
                } footer: {
                    Text("Or paste JSON. The format is in the app's documentation (assistant/upload/FORMAT.md).")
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
                    Button("Upload") { Task { await upload() } }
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

    private func load(_ url: URL) {
        let ok = url.startAccessingSecurityScopedResource()
        defer { if ok { url.stopAccessingSecurityScopedResource() } }
        guard let data = try? Data(contentsOf: url) else { result = "That file could not be read."; return }
        guard data.count <= Self.maxBytes else { result = "That file is larger than 1 MB."; return }
        text = String(decoding: data, as: UTF8.self)
    }

    private func upload() async {
        busy = true; defer { busy = false }
        let raw = Data(text.utf8)
        guard raw.count <= Self.maxBytes else { result = "That is larger than 1 MB."; return }
        guard let doc = try? JSONSerialization.jsonObject(with: raw) as? [String: Any] else {
            result = "That is not a JSON object."
            return
        }
        result = await api.uploadItems(doc)
    }
}
