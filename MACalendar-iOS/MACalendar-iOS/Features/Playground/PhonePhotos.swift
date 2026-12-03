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
    /// photos per request, by default (Settings > Photo Finder; the hub takes up to 200)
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

    /// On unless switched off (Gil: "done behind the scenes"); the rules below say when.
    /// Nothing is read until iOS's photo permission is given in the Photos tab.
    @Published var autoSend = UserDefaults.standard.object(forKey: "photos.autoSend") as? Bool ?? true {
        didSet { UserDefaults.standard.set(autoSend, forKey: "photos.autoSend") }
    }
    /// the battery a send needs when not charging, by default
    static let minBattery: Float = 0.70
    static let taskID = "com.macalendar.app.photo-send"

    /// Settings > Photo Finder: the rules for sending on its own, each kept on this phone.
    @Published var wifiOnly = UserDefaults.standard.object(forKey: "photos.wifiOnly") as? Bool ?? true {
        didSet { UserDefaults.standard.set(wifiOnly, forKey: "photos.wifiOnly") }
    }
    @Published var chargingOnly = UserDefaults.standard.bool(forKey: "photos.chargingOnly") {
        didSet { UserDefaults.standard.set(chargingOnly, forKey: "photos.chargingOnly") }
    }
    /// percent; charging always counts
    @Published var batteryPercent = UserDefaults.standard.object(forKey: "photos.batteryPercent") as? Int
        ?? Int(PhonePhotos.minBattery * 100) {
        didSet { UserDefaults.standard.set(batteryPercent, forKey: "photos.batteryPercent") }
    }
    @Published var batchSize = UserDefaults.standard.object(forKey: "photos.batch") as? Int ?? PhonePhotos.batch {
        didSet { UserDefaults.standard.set(batchSize, forKey: "photos.batch") }
    }
    /// how long iOS is asked to wait between background sends, in minutes
    @Published var everyMinutes = UserDefaults.standard.object(forKey: "photos.everyMinutes") as? Int ?? 60 {
        didSet { UserDefaults.standard.set(everyMinutes, forKey: "photos.everyMinutes") }
    }
    @Published private(set) var lastSent: Date? = UserDefaults.standard.object(forKey: "photos.lastSent") as? Date

    static let batchChoices = [6, 12, 24, 48]
    static let batteryChoices = [30, 50, 70, 80, 90]
    static let everyChoices = [(30, "Every 30 minutes"), (60, "Every hour"), (180, "Every 3 hours"),
                               (360, "Every 6 hours"), (1440, "Once a day")]

    private let path = NWPathMonitor()
    @Published private(set) var onWiFi = false

    private init() {
        path.pathUpdateHandler = { p in
            let wifi = p.status == .satisfied && p.usesInterfaceType(.wifi) && !p.isExpensive
            Task { @MainActor in PhonePhotos.shared.onWiFi = wifi }
        }
        path.start(queue: DispatchQueue(label: "photos.path"))
        UIDevice.current.isBatteryMonitoringEnabled = true
        // each time the app comes to the front, and when the phone starts charging
        for name in [UIApplication.didBecomeActiveNotification, UIDevice.batteryStateDidChangeNotification] {
            NotificationCenter.default.addObserver(forName: name, object: nil, queue: .main) { _ in
                Task { @MainActor in
                    guard let api = PhonePhotos.shared.client else { return }
                    await PhonePhotos.shared.autoSync(api: api)
                }
            }
        }
    }

    /// the app's client, for sends nobody started (set at launch)
    private(set) var client: APIClient?

    /// Why sending on its own must wait now, or nil when it may go: Wi-Fi, and
    /// the battery above 70% or charging.
    var waitReason: String? {
        if wifiOnly && !onWiFi { return "waiting for Wi-Fi" }
        let d = UIDevice.current
        let charging = d.batteryState == .charging || d.batteryState == .full
        if chargingOnly && !charging { return "waiting for the phone to charge" }
        if !charging && d.batteryLevel >= 0 && d.batteryLevel < Float(batteryPercent) / 100 {
            return "waiting for the battery to be above \(batteryPercent)% or charging"
        }
        return nil
    }

    /// The rules in a line, for Settings and the tab.
    var rulesLine: String {
        var bits: [String] = [wifiOnly ? "on Wi-Fi" : "on any network"]
        bits.append(chargingOnly ? "only while charging" : "battery above \(batteryPercent)% or charging")
        return bits.joined(separator: ", ")
    }

    /// Send on its own if switched on and allowed now (the tab opening, the background task).
    func autoSync(api: APIClient) async {
        guard autoSend, status == .authorized || status == .limited, !running else { return }
        if let why = waitReason { note = "New photos: \(why)."; return }
        await sync(api: api, auto: true)
    }

    /// Register the background task; must run before launch finishes (MACalendarApp.init).
    static func registerBackground(api: APIClient) {
        shared.client = api
        scheduleBackground()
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
        guard UserDefaults.standard.object(forKey: "photos.autoSend") as? Bool ?? true else {
            BGTaskScheduler.shared.cancel(taskRequestWithIdentifier: taskID)
            return
        }
        let req = BGProcessingTaskRequest(identifier: taskID)
        req.requiresNetworkConnectivity = true
        req.requiresExternalPower = false
        let every = UserDefaults.standard.object(forKey: "photos.everyMinutes") as? Int ?? 60
        req.earliestBeginDate = Date(timeIntervalSinceNow: TimeInterval(max(15, every) * 60))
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
            note = "Nothing new to send (\(all.count) photos already sent)."
            return
        }
        var done = 0
        let size = max(1, min(batchSize, 200))
        for start in stride(from: 0, to: todo.count, by: size) {
            // on its own, it stops the moment Wi-Fi or the battery says so (it carries on next time)
            if auto, let why = waitReason {
                saveSent(sent)
                note = "Paused at \(done) of \(todo.count): \(why)."
                return
            }
            if Task.isCancelled { saveSent(sent); return }
            let chunk = Array(todo[start..<min(start + size, todo.count)])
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
        lastSent = Date()
        UserDefaults.standard.set(lastSent, forKey: "photos.lastSent")
        note = "\(done) photos sent to the PC. Look inside there finds what is in them."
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

/// Settings > Photo Finder: whether new photos go to the PC on their own, and when.
struct PhotoSendSettingsView: View {
    @EnvironmentObject var api: APIClient
    @ObservedObject private var phone = PhonePhotos.shared

    var body: some View {
        Form {
            Section {
                Toggle("Send new photos on their own", isOn: Binding(get: { phone.autoSend }, set: {
                    phone.autoSend = $0
                    PhonePhotos.scheduleBackground()
                }))
                .accessibilityIdentifier("settings-photo-autosend")
            } footer: {
                Text("On: new photos go to your PC behind the scenes, when the rules below allow. "
                     + "Off: only when you tap Send now. Reduced copies go to your own PC; originals stay here.")
            }
            Section("When") {
                Toggle("Only on Wi-Fi", isOn: $phone.wifiOnly)
                Toggle("Only while charging", isOn: $phone.chargingOnly)
                if !phone.chargingOnly {
                    Picker("Battery at least", selection: $phone.batteryPercent) {
                        ForEach(PhonePhotos.batteryChoices, id: \.self) { Text("\($0)%").tag($0) }
                    }
                }
                Picker("How often", selection: Binding(get: { phone.everyMinutes }, set: {
                    phone.everyMinutes = $0
                    PhonePhotos.scheduleBackground()
                })) {
                    ForEach(PhonePhotos.everyChoices, id: \.0) { Text($0.1).tag($0.0) }
                }
            }
            .disabled(!phone.autoSend)
            Section {
                Picker("Photos per batch", selection: $phone.batchSize) {
                    ForEach(PhonePhotos.batchChoices, id: \.self) { Text("\($0)").tag($0) }
                }
            } footer: {
                Text("Smaller batches lose less if the connection drops; larger ones finish sooner.")
            }
            Section {
                Button(phone.running ? "Sending…" : "Send now") { Task { await phone.sync(api: api) } }
                    .disabled(phone.running || !(phone.status == .authorized || phone.status == .limited))
                if let note = phone.note { Text(verbatim: note).font(.footnote).foregroundColor(.secondary) }
                if let when = phone.lastSent {
                    Text("Last sent \(when.formatted(date: .abbreviated, time: .shortened))")
                        .font(.footnote).foregroundColor(.secondary)
                }
                if phone.autoSend, let why = phone.waitReason {
                    Text(verbatim: "Right now: \(why).").font(.footnote).foregroundColor(.secondary)
                }
            } footer: {
                Text("iOS decides the exact moment of a background send; How often is the shortest gap it is asked for.")
            }
        }
        .navigationTitle("Photo Finder")
    }
}
