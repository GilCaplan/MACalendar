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
    /// the chain's steps as the main computer runs them (Read, Abbreviations,
    /// Translate, Check, Rebuild...); optional, so a saved older answer decodes
    let steps: [TranslateStep]?

    var busy: Bool { status == "queued" || status == "running" }
    var progress: Double { total > 0 ? Double(done) / Double(total) : 0 }

    /// What the bar says it is doing (Gil, 2026-12-17: "Translating" alone said
    /// nothing while one step ran for minutes): the step running, and during
    /// the translation itself how far it is.
    var stage: String {
        if status == "queued" { return "waiting for its turn" }
        guard let s = steps?.first(where: { $0.state == "running" }) else { return "" }
        if s.id == "translate" && total > 0 { return "\(done) of \(total) passages" }
        return s.label
    }
}

/// One step of a translation's chain, as `GET /translate/jobs` sends it.
struct TranslateStep: Decodable, Equatable {
    let id: String
    let label: String
    let state: String
}

/// How a translated file looks: a font per language code, the text size, and
/// how names are written (nil = the main computer's usual).
struct TranslateLook: Codable, Equatable {
    var fonts: [String: String] = [:]
    var size = 1.0
    var names: String?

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

    /// The direction and kind of file a new translation starts with, as last
    /// chosen on any screen (`PUT /translate/usual`).
    struct Usual: Codable, Equatable { let src: String?, tgt: String?, out: String? }

    var languages: [Language]
    var directions: [Direction]
    var sizes: [Double]
    var defaults: TranslateLook             // the USUAL look: chosen on the PC or here
    var names: [Font]? = nil                // how names can be written
    var usual: Usual? = nil
    /// The languages that may be picked (the measured ones), and the ones that are;
    /// an older main computer sends neither (Gil, 2026-12-22: "why only english and hebrew")
    struct Offered: Codable, Equatable { let code: String, name: String }
    var offered: [Offered]? = nil
    var chosen: [String]? = nil

    /// Before the first answer: the main computer decides everything.
    static let unknown = TranslateOptions(languages: [], directions: [Direction(label: "Either way", src: nil, tgt: nil)],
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
    let check: String?              // what a check found, in the computer's words; "" when it passed
    let edited: Bool
    let place: String?              // "L", "C", "R" where you put it on the page; "" or nil: where it was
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

    /// The sentences, and whether one can be moved on the page (a PDF, scan or
    /// picture; a Word, slide or sheet file keeps its own layout).
    func translateSegments(_ id: String) async throws -> (segments: [TranslateSegment], placeable: Bool) {
        struct R: Decodable { let segments: [TranslateSegment]; let placeable: Bool? }
        let r = try JSONDecoder().decode(R.self, from: try await request("/translate/jobs/\(id)/segments"))
        return (r.segments, r.placeable ?? false)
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
                                                  "size": String(look.size), "names": look.names ?? ""],
                                         timeout: 300)
        return try JSONDecoder().decode(R.self, from: reply).job
    }

    /// The same translation set again in other fonts or another size; nothing is translated again.
    func restyleTranslation(_ id: String, look: TranslateLook) async throws {
        var body: [String: Any] = ["fonts": look.fonts, "size": look.size]
        if let n = look.names { body["names"] = n }
        try await mutate("/translate/jobs/\(id)", method: "PATCH", body: body)
    }

    /// What every new translation starts with, here and on the PC.
    func setUsualTranslation(look: TranslateLook, src: String, tgt: String, out: String) async throws {
        var body: [String: Any] = ["fonts": look.fonts, "size": look.size, "src": src, "tgt": tgt, "out": out]
        if let n = look.names { body["names"] = n }
        try await mutate("/translate/usual", method: "PUT", body: body)
    }

    /// The languages translated between, here and on the PC: two or more of `offered`.
    func setTranslateLanguages(_ codes: [String]) async throws {
        try await mutate("/translate/usual", method: "PUT", body: ["languages": codes])
    }

    /// A translation that failed, again, going on from what was kept.
    func retryTranslation(_ id: String) async throws {
        try await mutate("/translate/jobs/\(id)/retry", method: "POST")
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

    /// Where one sentence stands on the page: "left", "centre", "right" or "auto".
    func placeSentence(_ id: String, index: Int, place: String) async throws {
        try await mutate("/translate/jobs/\(id)/segments/\(index)", method: "PATCH", body: ["place": place])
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
