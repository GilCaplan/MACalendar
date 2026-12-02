import Foundation

/// A task's files on this phone: the client half of the hub's
/// `features/tasks/attachments.py` (the Mac's twin is `TabClient.attach /
/// copy_of / keep_copies`). Files live on the hub; this phone sends the one a
/// person picked, and keeps a copy of a file it fetched under
/// `<Application Support>/attachment_cache/<task>/<file id>/<name>`. When
/// every device keeps the files (`todo.attachment_copies` = every_device) a
/// fresh view fetches the ones missing and drops the ones the hub no longer
/// lists; otherwise a file is fetched each time it is opened.
@MainActor
enum PlayFiles {
    static let maxBytes = 25 * 1024 * 1024
    static let maxName = 120

    static var cacheRoot: URL {
        FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("attachment_cache", isDirectory: true)
    }

    nonisolated static func isId(_ s: String) -> Bool {
        s.count == 32 && s.allSatisfy { "0123456789abcdef".contains($0) }
    }

    /// the name a person sees: no folders, no control characters, no leading dots (the hub's `safe_name`)
    nonisolated static func safeName(_ name: String) -> String {
        let last = name.split(whereSeparator: { $0 == "/" || $0 == "\\" }).last.map(String.init) ?? ""
        let shown = String(String.UnicodeScalarView(last.unicodeScalars.filter {
            !CharacterSet.controlCharacters.contains($0) && $0.properties.generalCategory != .format
        }))
        var base = shown.split(whereSeparator: \.isWhitespace).joined(separator: " ")
        while base.hasPrefix(".") { base.removeFirst() }
        base = base.trimmingCharacters(in: .whitespaces)
        if base.count > maxName { base = String(base.prefix(maxName)) }
        return base.isEmpty ? "file" : base
    }

    /// a file row's id "<to-do id>.<file id>" as its two parts
    nonisolated static func row(_ rowId: String) -> (todo: String, file: String)? {
        let parts = rowId.split(separator: ".", omittingEmptySubsequences: false).map(String.init)
        guard parts.count == 2, Int(parts[0]) != nil, isId(parts[1]) else { return nil }
        return (parts[0], parts[1])
    }

    static func copyURL(todo: String, entry: PlayValue) -> URL? {
        guard Int(todo) != nil, isId(entry["id"].string) else { return nil }
        return cacheRoot.appendingPathComponent(todo, isDirectory: true)
            .appendingPathComponent(entry["id"].string, isDirectory: true)
            .appendingPathComponent(safeName(entry["name"].string))
    }

    static func haveCopy(todo: String, entry: PlayValue) -> Bool {
        guard let url = copyURL(todo: todo, entry: entry),
              let size = (try? FileManager.default.attributesOfItem(atPath: url.path))?[.size] as? Int
        else { return false }
        return size == Int(entry["size"].string)
    }

    /// this phone's copy, fetched from the hub first unless every device keeps
    /// the files and the copy here is already whole
    static func open(api: APIClient, rowId: String, entry: PlayValue, copies: String) async throws -> URL {
        guard let picked = row(rowId) else { throw APIError.badURL }
        let (todo, file) = picked
        let e = PlayValue.obj(["id": .str(file), "name": entry["name"], "size": entry["size"]])
        guard let url = copyURL(todo: todo, entry: e) else { throw APIError.badURL }
        if copies == "every_device" && haveCopy(todo: todo, entry: e) { return url }
        let data = try await api.request("/todos/\(todo)/attachments/\(file)", timeout: 120)
        guard data.count == Int(e["size"].string) else {
            throw APIError.serverError("{\"error\": \"The file did not arrive whole; try again.\"}")
        }
        try keep(data, at: url)
        return url
    }

    private static func keep(_ data: Data, at url: URL) throws {
        let dir = url.deletingLastPathComponent()
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        try data.write(to: url, options: [.atomic, .completeFileProtection])
        var root = cacheRoot
        var values = URLResourceValues()
        values.isExcludedFromBackup = true                // the hub holds the file; a backup need not
        try? root.setResourceValues(values)
    }

    /// Send a file this person picked to the hub, under the task.
    static func upload(api: APIClient, todo: String, file: URL) async throws {
        guard Int(todo) != nil else { throw APIError.badURL }
        let scoped = file.startAccessingSecurityScopedResource()
        defer { if scoped { file.stopAccessingSecurityScopedResource() } }
        let size = (try? FileManager.default.attributesOfItem(atPath: file.path))?[.size] as? Int ?? 0
        guard size <= maxBytes else {
            throw APIError.serverError("{\"error\": \"A file is at most \(maxBytes / (1024 * 1024)) MB.\"}")
        }
        let data = try Data(contentsOf: file)
        guard let url = URL(string: api.base + "/todos/\(todo)/attachments") else { throw APIError.badURL }
        var req = URLRequest(url: url, timeoutInterval: 120)
        req.httpMethod = "POST"
        api.authorize(&req)
        let boundary = UUID().uuidString
        req.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
        let name = safeName(file.lastPathComponent).replacingOccurrences(of: "\"", with: "'")
        var body = Data()
        body.append("--\(boundary)\r\n".data(using: .utf8)!)
        body.append("Content-Disposition: form-data; name=\"file\"; filename=\"\(name)\"\r\n".data(using: .utf8)!)
        body.append("Content-Type: application/octet-stream\r\n\r\n".data(using: .utf8)!)
        body.append(data)
        body.append("\r\n--\(boundary)--\r\n".data(using: .utf8)!)
        req.httpBody = body
        let (answer, resp) = try await URLSession.shared.data(for: req)
        guard let http = resp as? HTTPURLResponse, (200...299).contains(http.statusCode) else {
            throw APIError.serverError(String(data: answer, encoding: .utf8) ?? "Unknown error")
        }
    }

    /// When every device keeps the files: fetch the ones missing here, drop
    /// copies the hub no longer lists. A file that cannot be fetched now is
    /// tried on the next view.
    static func keepCopies(view: PlayValue, api: APIClient) async {
        guard case .obj(let blocks) = view["data"] else { return }
        for block in blocks.values where block["copies"].string == "every_device" {
            for item in block["items"].array {
                let todo = item["id"].string
                let files = item["attachments"].array.filter { isId($0["id"].string) }
                prune(todo: todo, keep: Set(files.map { $0["id"].string }))
                for f in files where !haveCopy(todo: todo, entry: f) {
                    _ = try? await open(api: api, rowId: "\(todo).\(f["id"].string)", entry: f, copies: "on_demand")
                }
            }
        }
    }

    private static func prune(todo: String, keep: Set<String>) {
        guard Int(todo) != nil else { return }
        let dir = cacheRoot.appendingPathComponent(todo, isDirectory: true)
        for name in (try? FileManager.default.contentsOfDirectory(atPath: dir.path)) ?? [] where !keep.contains(name) {
            try? FileManager.default.removeItem(at: dir.appendingPathComponent(name))
        }
    }
}
