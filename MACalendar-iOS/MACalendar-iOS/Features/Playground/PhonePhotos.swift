import BackgroundTasks
import Network
import Photos
import SwiftUI
import UIKit

/// This phone's own photos as a Photo Finder source (9h.7).
///
/// iOS asks once: all photos, the ones you choose ("limited"), or none. What
/// it allows is reported to the hub (`POST /photos/sources`, kind phone), and
/// the photos it allows are sent as reduced copies (`POST /photos/phone/items`)
/// for the PC to index: a thumbnail and a working copy for finding faces and
/// objects. Originals never leave the phone. Each photo is sent once; the
/// asset ids already sent are kept in a file of this app's own.
@MainActor
final class PhonePhotos: ObservableObject {
    static let shared = PhonePhotos()

    @Published private(set) var running = false
    @Published private(set) var note: String?

    /// the longest side of the copy sent (the hub keeps a 1280 working copy)
    static let side: CGFloat = 1280
    /// photos per request (the hub takes up to 200)
    static let batch = 12

    static func access(_ s: PHAuthorizationStatus) -> String {
        switch s {
        case .authorized: return "full"
        case .limited: return "limited"
        default: return "denied"
        }
    }

    var status: PHAuthorizationStatus { PHPhotoLibrary.authorizationStatus(for: .readWrite) }

    // MARK: when new photos may go on their own (Gil, 2026-12-03)

    /// Off until switched on: nothing is sent without it but a tap on Send new photos.
    @Published var autoSend = UserDefaults.standard.bool(forKey: "photos.autoSend") {
        didSet { UserDefaults.standard.set(autoSend, forKey: "photos.autoSend") }
    }
    /// the battery a send needs when not charging
    static let minBattery: Float = 0.70
    static let taskID = "com.macalendar.app.photo-send"

    private let path = NWPathMonitor()
    @Published private(set) var onWiFi = false

    private init() {
        path.pathUpdateHandler = { p in
            let wifi = p.status == .satisfied && p.usesInterfaceType(.wifi) && !p.isExpensive
            Task { @MainActor in PhonePhotos.shared.onWiFi = wifi }
        }
        path.start(queue: DispatchQueue(label: "photos.path"))
        UIDevice.current.isBatteryMonitoringEnabled = true
    }

    /// Why sending on its own must wait now, or nil when it may go: Wi-Fi, and
    /// the battery above 70% or charging.
    var waitReason: String? {
        if !onWiFi { return "waiting for Wi-Fi" }
        let d = UIDevice.current
        let charging = d.batteryState == .charging || d.batteryState == .full
        if !charging && d.batteryLevel >= 0 && d.batteryLevel < Self.minBattery {
            return "waiting for the battery to be above 70% or charging"
        }
        return nil
    }

    /// Send on its own if switched on and allowed now (the tab opening, the background task).
    func autoSync(api: APIClient) async {
        guard autoSend else { return }
        if let why = waitReason { note = "New photos: \(why)."; return }
        await sync(api: api, auto: true)
    }

    /// Register the background task; must run before launch finishes (MACalendarApp.init).
    static func registerBackground(api: APIClient) {
        BGTaskScheduler.shared.register(forTaskWithIdentifier: taskID, using: nil) { task in
            Task { @MainActor in
                scheduleBackground()
                let work = Task { await PhonePhotos.shared.autoSync(api: api) }
                task.expirationHandler = { work.cancel() }
                await work.value
                task.setTaskCompleted(success: true)
            }
        }
    }

    /// Ask iOS for a later run with a network; it weighs power itself, and
    /// the run checks Wi-Fi and the battery again before sending anything.
    static func scheduleBackground() {
        guard UserDefaults.standard.bool(forKey: "photos.autoSend") else {
            BGTaskScheduler.shared.cancel(taskRequestWithIdentifier: taskID)
            return
        }
        let req = BGProcessingTaskRequest(identifier: taskID)
        req.requiresNetworkConnectivity = true
        req.requiresExternalPower = false
        req.earliestBeginDate = Date(timeIntervalSinceNow: 30 * 60)
        try? BGTaskScheduler.shared.submit(req)
    }

    // MARK: what was sent

    private var sentURL: URL {
        let dir = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir.appendingPathComponent("photo_finder_sent.json")
    }

    private func loadSent() -> Set<String> {
        guard let d = try? Data(contentsOf: sentURL),
              let ids = try? JSONDecoder().decode([String].self, from: d) else { return [] }
        return Set(ids)
    }

    private func saveSent(_ ids: Set<String>) {
        if let d = try? JSONEncoder().encode(Array(ids)) {
            try? d.write(to: sentURL, options: [.atomic, .completeFileProtection])
        }
    }

    /// Forget what was sent (the source was removed on the hub, so its copies are gone).
    func forgetSent() { try? FileManager.default.removeItem(at: sentURL) }

    // MARK: connecting

    /// Ask iOS, tell the hub what it allowed, then send what it allows.
    func connect(api: APIClient) async {
        let st = await PHPhotoLibrary.requestAuthorization(for: .readWrite)
        guard await report(st, api: api) else { return }
        guard st == .authorized || st == .limited else {
            note = "Photo access is off. Turn it on in Settings > MACalendar > Photos."
            return
        }
        await sync(api: api)
    }

    /// The hub's record of this phone's permission; false when it can't be told.
    @discardableResult
    func report(_ st: PHAuthorizationStatus, api: APIClient) async -> Bool {
        await api.enrollIfNeeded()
        do {
            _ = try await api.request("/photos/sources", method: "POST",
                                      body: ["kind": "phone", "access": Self.access(st),
                                             "device": APIClient.deviceID, "label": "This iPhone"])
            return true
        } catch {
            note = (error as? APIError)?.serverSentence ?? "\(Hub.the) couldn't be told about this phone's photos."
            return false
        }
    }

    /// Show iOS's picker for which photos Photo Finder may see (limited access).
    func chooseMore(api: APIClient) {
        guard let root = UIApplication.shared.connectedScenes
            .compactMap({ ($0 as? UIWindowScene)?.keyWindow?.rootViewController }).first else { return }
        var top = root
        while let shown = top.presentedViewController { top = shown }
        PHPhotoLibrary.shared().presentLimitedLibraryPicker(from: top) { _ in
            Task { @MainActor in await self.sync(api: api) }
        }
    }

    // MARK: sending

    /// Send every allowed photo not sent before, newest first, in small batches.
    func sync(api: APIClient, auto: Bool = false) async {
        guard !running, status == .authorized || status == .limited else { return }
        running = true
        defer { running = false }
        var sent = loadSent()
        let opts = PHFetchOptions()
        opts.sortDescriptors = [NSSortDescriptor(key: "creationDate", ascending: false)]
        let all = PHAsset.fetchAssets(with: .image, options: opts)
        var todo: [PHAsset] = []
        all.enumerateObjects { a, _, _ in if !sent.contains(a.localIdentifier) { todo.append(a) } }
        guard !todo.isEmpty else {
            note = "\(all.count) photos on the PC from this phone."
            return
        }
        var done = 0
        for start in stride(from: 0, to: todo.count, by: Self.batch) {
            // on its own, it stops the moment Wi-Fi or the battery says so (it carries on next time)
            if auto, let why = waitReason {
                saveSent(sent)
                note = "Paused at \(done) of \(todo.count): \(why)."
                return
            }
            if Task.isCancelled { saveSent(sent); return }
            let chunk = Array(todo[start..<min(start + Self.batch, todo.count)])
            var items: [[String: Any]] = []
            for a in chunk {
                guard let jpeg = await Self.copy(of: a) else { continue }
                var item: [String: Any] = ["asset_id": a.localIdentifier,
                                           "thumb": jpeg.base64EncodedString(),
                                           "width": a.pixelWidth, "height": a.pixelHeight]
                if let d = a.creationDate {
                    item["taken_at"] = ISO8601DateFormatter().string(from: d)
                    item["date_source"] = "os"
                }
                if let loc = a.location?.coordinate {
                    item["lat"] = loc.latitude
                    item["lon"] = loc.longitude
                }
                items.append(item)
            }
            do {
                _ = try await api.request("/photos/phone/items", method: "POST",
                                          body: ["device": APIClient.deviceID, "items": items], timeout: 60)
            } catch {
                note = (error as? APIError)?.serverSentence ?? "Sending stopped; it carries on next time."
                saveSent(sent)
                return
            }
            for a in chunk { sent.insert(a.localIdentifier) }
            done += chunk.count
            note = "Sending to the PC: \(done) of \(todo.count)"
            if done % 120 == 0 { saveSent(sent) }
        }
        saveSent(sent)
        note = "\(done) photos sent to the PC. Find faces there looks through them."
    }

    /// A reduced JPEG of one photo (iCloud ones are fetched), or nil.
    static func copy(of asset: PHAsset) async -> Data? {
        let opts = PHImageRequestOptions()
        opts.deliveryMode = .highQualityFormat
        opts.resizeMode = .fast
        opts.isNetworkAccessAllowed = true
        opts.isSynchronous = false
        return await withCheckedContinuation { cont in
            var resumed = false
            PHImageManager.default().requestImage(for: asset, targetSize: CGSize(width: side, height: side),
                                                  contentMode: .aspectFit, options: opts) { img, info in
                if resumed { return }
                if (info?[PHImageResultIsDegradedKey] as? Bool) == true { return }
                resumed = true
                cont.resume(returning: img?.jpegData(compressionQuality: 0.8))
            }
        }
    }
}
