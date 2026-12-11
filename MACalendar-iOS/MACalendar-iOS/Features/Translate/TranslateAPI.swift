import Foundation

// MARK: - Translate's calls
//
// The routes are `assistant/features/translate/routes.py` (documented at its
// top). The phone never translates: it sends the document to the Mac/PC, which
// runs the job, and shows the result.
//
// The offline rule (`assistant/features/CONVENTION.md`): a correction and a
// delete go through `mutate`, so they queue while the Mac is away. Two calls
// do not, for stated reasons (`tests/unit/test_ios_offline.py`):
// - `startTranslation` sends a FILE (the queue holds JSON), and the tab waits
//   for the job it starts.
// - `translateText` hands over a text whose answer is wanted now.
//
// Once handed over, a translation is the main computer's: it goes on with this
// screen, or the app, closed, and is there when the tab is opened again.

struct TranslateJob: Decodable, Identifiable, Equatable {
    let id: String
    let name: String
    let status: String
    let done: Int
    let total: Int
    let src: String
    let tgt: String
    let result_ext: String
    let error: String
    let notes: [String]
    let updated: Double?
    let style: TranslateLook?

    var busy: Bool { status == "queued" || status == "running" }
    var progress: Double { total > 0 ? Double(done) / Double(total) : 0 }
}

/// How a translated file looks. The ids are `assistant/features/translate/style.py`'s.
struct TranslateLook: Codable, Equatable {
    var font_he = "david"
    var font_en = "times"
    var size = 1.0

    static let hebrewFonts = [("david", "David"), ("frank", "Frank Ruehl"), ("heebo", "Heebo"),
                              ("arial", "Arial"), ("times", "Times New Roman"),
                              ("original", "Same as the original")]
    static let englishFonts = [("times", "Times New Roman"), ("arial", "Arial"), ("calibri", "Calibri"),
                               ("georgia", "Georgia"), ("courier", "Courier New"),
                               ("original", "Same as the original")]
    static let sizes = [0.8, 0.9, 1.0, 1.1, 1.25, 1.5]
    static func sizeLabel(_ s: Double) -> String { s == 1 ? "Match the original" : "\(Int((s * 100).rounded()))%" }
}

struct TranslateSegment: Decodable, Identifiable, Equatable {
    let i: Int
    let source: String
    let target: String
    let problems: [String]
    let edited: Bool
    var id: Int { i }
}

/// The last pasted text: its job on the main computer and, once done, its translation.
struct TranslatedText: Decodable {
    let job: TranslateJob?
    let text: String
    let translation: String
}

extension APIClient {

    func translateJobs() async throws -> [TranslateJob] {
        struct R: Decodable { let jobs: [TranslateJob] }
        return try JSONDecoder().decode(R.self, from: try await request("/translate/jobs")).jobs
    }

    func translateSegments(_ id: String) async throws -> [TranslateSegment] {
        struct R: Decodable { let segments: [TranslateSegment] }
        return try JSONDecoder().decode(R.self, from: try await request("/translate/jobs/\(id)/segments")).segments
    }

    /// One page as a PNG; `side` is "source" or "result".
    func translatePage(_ id: String, page: Int, side: String) async throws -> Data {
        try await request("/translate/jobs/\(id)/page/\(page)?side=\(side)&width=900", timeout: 180)
    }

    /// The translated file, written to a temporary file the share sheet can hand on.
    func translateResult(_ job: TranslateJob) async throws -> URL {
        let data = try await request("/translate/jobs/\(job.id)/result", timeout: 120)
        let stem = (job.name as NSString).deletingPathExtension
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("\(stem) (\(job.tgt)).\(job.result_ext)")
        try data.write(to: url, options: .atomic)
        return url
    }

    /// Send a document to be translated. `src`/`tgt` "auto" lets the Mac read the alphabet.
    func startTranslation(filename: String, data: Data, src: String, tgt: String,
                          out: String, look: TranslateLook) async throws -> TranslateJob {
        struct R: Decodable { let job: TranslateJob }
        // a 50 MB file over a phone link needs more than the default minute
        let reply = try await uploadFile("/translate/jobs", filename: filename, data: data,
                                         mime: "application/octet-stream",
                                         fields: ["src": src, "tgt": tgt, "out": out, "font_he": look.font_he,
                                                  "font_en": look.font_en, "size": String(look.size)],
                                         timeout: 300)
        return try JSONDecoder().decode(R.self, from: reply).job
    }

    /// The same translation set again in other fonts or another size; nothing is translated again.
    func restyleTranslation(_ id: String, look: TranslateLook) async throws {
        try await mutate("/translate/jobs/\(id)", method: "PATCH",
                         body: ["font_he": look.font_he, "font_en": look.font_en, "size": look.size])
    }

    func translateText(_ text: String, src: String, tgt: String) async throws -> TranslatedText {
        let body: [String: Any] = ["text": text, "src": src, "tgt": tgt]
        let data = try await request("/translate/text", method: "POST", body: body)
        return try JSONDecoder().decode(TranslatedText.self, from: data)
    }

    /// The last text sent from any device, with its answer when it is ready.
    func latestTranslatedText() async throws -> TranslatedText {
        try JSONDecoder().decode(TranslatedText.self, from: try await request("/translate/text"))
    }

    /// Your own translation of one sentence; the Mac rebuilds the file with it.
    func correctTranslation(_ id: String, index: Int, text: String) async throws {
        try await mutate("/translate/jobs/\(id)/segments/\(index)", method: "PATCH", body: ["text": text])
    }

    func deleteTranslation(_ id: String) async throws {
        try await mutate("/translate/jobs/\(id)", method: "DELETE")
    }

    /// One job's current state (nil when it is gone).
    func translateJob(_ id: String) async throws -> TranslateJob? {
        try await translateJobs().first { $0.id == id }
    }
}

/// The sentence a server error carries (`{"error": "..."}`), not its raw JSON.
func translateMessage(_ error: Error) -> String {
    if case APIError.serverError(let body) = error,
       let data = body.data(using: .utf8),
       let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
       let msg = obj["error"] as? String {
        return msg
    }
    return error.localizedDescription
}
