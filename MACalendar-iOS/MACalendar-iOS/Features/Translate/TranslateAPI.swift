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

/// How a translated file looks: a font per language code, and the text size.
struct TranslateLook: Codable, Equatable {
    var fonts: [String: String] = [:]
    var size = 1.0

    var fontsJSON: String {
        (try? JSONEncoder().encode(fonts)).flatMap { String(data: $0, encoding: .utf8) } ?? "{}"
    }
    static func sizeLabel(_ s: Double) -> String { s == 1 ? "Match the original" : "\(Int((s * 100).rounded()))%" }
}

/// What the main computer offers (`GET /translate/options`): its languages with
/// their fonts, the directions, the sizes. The phone names no language itself;
/// it keeps the last answer for when the main computer cannot be reached.
struct TranslateOptions: Codable, Equatable {
    struct Font: Codable, Equatable { let id: String, label: String }
    struct Language: Codable, Equatable { let code: String, name: String, rtl: Bool, fonts: [Font] }
    struct Direction: Codable, Equatable { let label: String, src: String?, tgt: String? }

    var languages: [Language]
    var directions: [Direction]
    var sizes: [Double]
    var defaults: TranslateLook

    /// Before the first answer: the main computer decides everything.
    static let unknown = TranslateOptions(languages: [], directions: [Direction(label: "Auto", src: nil, tgt: nil)],
                                          sizes: [1.0], defaults: TranslateLook())
    private static let key = "translate.options"

    static var last: TranslateOptions {
        UserDefaults.standard.data(forKey: key)
            .flatMap { try? JSONDecoder().decode(TranslateOptions.self, from: $0) } ?? unknown
    }
    func remember() {
        if let d = try? JSONEncoder().encode(self) { UserDefaults.standard.set(d, forKey: Self.key) }
    }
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

    func translateOptions() async throws -> TranslateOptions {
        try JSONDecoder().decode(TranslateOptions.self, from: try await request("/translate/options"))
    }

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
                                         fields: ["src": src, "tgt": tgt, "out": out, "fonts": look.fontsJSON,
                                                  "size": String(look.size)],
                                         timeout: 300)
        return try JSONDecoder().decode(R.self, from: reply).job
    }

    /// The same translation set again in other fonts or another size; nothing is translated again.
    func restyleTranslation(_ id: String, look: TranslateLook) async throws {
        try await mutate("/translate/jobs/\(id)", method: "PATCH",
                         body: ["fonts": look.fonts, "size": look.size])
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
