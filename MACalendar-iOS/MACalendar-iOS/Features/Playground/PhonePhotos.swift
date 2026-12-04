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
    /// How often: every hour, day, week or month, counted from `anchor` (a date and hour of day).
    @Published var cadence = PhotoSchedule.Cadence(rawValue: UserDefaults.standard.string(forKey: "photos.cadence") ?? "")
        ?? .daily {
        didSet { UserDefaults.standard.set(cadence.rawValue, forKey: "photos.cadence"); replan() }
    }
    @Published var anchor = UserDefaults.standard.object(forKey: "photos.anchor") as? Date ?? PhotoSchedule.defaultAnchor() {
        didSet { UserDefaults.standard.set(anchor, forKey: "photos.anchor"); replan() }
    }
    /// The next time a send is due; when a due send finds the rules unmet it
    /// is retried every hour (`retrying`) until they are, then the schedule goes on.
    @Published private(set) var nextDue = UserDefaults.standard.object(forKey: "photos.nextDue") as? Date ?? Date() {
        didSet { UserDefaults.standard.set(nextDue, forKey: "photos.nextDue") }
    }
    @Published private(set) var retrying = UserDefaults.standard.bool(forKey: "photos.retrying") {
        didSet { UserDefaults.standard.set(retrying, forKey: "photos.retrying") }
    }

    /// The schedule changed: the next send is its next time from now.
    private func replan() {
        nextDue = PhotoSchedule.next(after: Date(), anchor: anchor, cadence: cadence)
        retrying = false
        PhonePhotos.scheduleBackground()
    }
    /// mirrors the hub's photos setting (on by default); read from GET /photos when Settings opens
    @Published var hideShirtless = true
    @Published private(set) var lastSent: Date? = UserDefaults.standard.object(forKey: "photos.lastSent") as? Date

    static let batchChoices = [6, 12, 24, 48]
    static let batteryChoices = [30, 50, 70, 80, 90]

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
        let now = Date()
        guard now >= nextDue else { return }                     // not due yet (or the hourly retry)
        if let why = waitReason {
            // due, but Wi-Fi or the battery says no: try again in an hour, until they allow it
            retrying = true
            nextDue = now.addingTimeInterval(PhotoSchedule.retry)
            note = "Due, \(why); trying again every hour."
            Self.scheduleBackground()
            return
        }
        if await sync(api: api, auto: true) {
            retrying = false
            nextDue = PhotoSchedule.next(after: Date(), anchor: anchor, cadence: cadence)
        } else {                                                 // stopped part-way: carry on in an hour
            retrying = true
            nextDue = Date().addingTimeInterval(PhotoSchedule.retry)
        }
        Self.scheduleBackground()
    }

    /// Register the background task; must run before launch finishes (MACalendarApp.init).
    static func registerBackground(api: APIClient) {
        shared.client = api
        // Register FIRST: submitting a request for a task iOS has no handler for
        // yet is an assertion that kills the app at launch (it did, 2026-12-03).
        BGTaskScheduler.shared.register(forTaskWithIdentifier: taskID, using: nil) { task in
            Task { @MainActor in
                scheduleBackground()
                let work = Task { await PhonePhotos.shared.autoSync(api: api) }
                task.expirationHandler = { work.cancel() }
                await work.value
                task.setTaskCompleted(success: true)
            }
        }
        registered = true
        scheduleBackground()
    }

    /// Set once the handler is registered; nothing is submitted before it.
    private static var registered = false

    /// Ask iOS for a later run with a network; it weighs power itself, and
    /// the run checks Wi-Fi and the battery again before sending anything.
    static func scheduleBackground() {
        guard registered else { return }
        guard UserDefaults.standard.object(forKey: "photos.autoSend") as? Bool ?? true else {
            BGTaskScheduler.shared.cancel(taskRequestWithIdentifier: taskID)
            return
        }
        let req = BGProcessingTaskRequest(identifier: taskID)
        req.requiresNetworkConnectivity = true
        req.requiresExternalPower = false
        // the next due time (or the hourly retry); iOS may run it a little later, never sooner
        let due = UserDefaults.standard.object(forKey: "photos.nextDue") as? Date ?? Date()
        req.earliestBeginDate = max(due, Date(timeIntervalSinceNow: 60))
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
    /// Send what is new. True when everything new was sent (or nothing was new).
    @discardableResult
    func sync(api: APIClient, auto: Bool = false) async -> Bool {
        guard !running, status == .authorized || status == .limited else { return false }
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
            return true
        }
        var done = 0
        let size = max(1, min(batchSize, 200))
        for start in stride(from: 0, to: todo.count, by: size) {
            // on its own, it stops the moment Wi-Fi or the battery says so (it carries on next time)
            if auto, let why = waitReason {
                saveSent(sent)
                note = "Paused at \(done) of \(todo.count): \(why)."
                return false
            }
            if Task.isCancelled { saveSent(sent); return false }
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
                return false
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
        return true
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
            Section {
                Toggle("Hide shirtless photos", isOn: Binding(get: { phone.hideShirtless }, set: { on in
                    phone.hideShirtless = on
                    Task { _ = try? await api.request("/photos/settings", method: "PATCH", body: ["hide_shirtless": on]) }
                }))
                .accessibilityIdentifier("settings-photo-hide-shirtless")
            } header: { Text("Searching") } footer: {
                Text("Photos of someone without a shirt are left out of results on every device. "
                     + "A search that hid some says so, with Show them.")
            }
            Section("When") {
                Toggle("Only on Wi-Fi", isOn: $phone.wifiOnly)
                Toggle("Only while charging", isOn: $phone.chargingOnly)
                if !phone.chargingOnly {
                    Picker("Battery at least", selection: $phone.batteryPercent) {
                        ForEach(PhonePhotos.batteryChoices, id: \.self) { Text("\($0)%").tag($0) }
                    }
                }
                Picker("How often", selection: $phone.cadence) {
                    ForEach(PhotoSchedule.Cadence.allCases, id: \.self) { Text($0.label).tag($0) }
                }
                DatePicker("Starting", selection: $phone.anchor, displayedComponents: [.date, .hourAndMinute])
                Text(verbatim: phone.retrying
                     ? "Waiting for the rules; trying every hour (next \(phone.nextDue.formatted(date: .omitted, time: .shortened)))."
                     : "Next: \(phone.nextDue.formatted(date: .abbreviated, time: .shortened))")
                    .font(.footnote).foregroundColor(.secondary)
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
                Text("At each time it sends if the rules allow; if not, it tries every hour until they do, then keeps "
                     + "to the schedule. iOS may run a background send a little after the time, never before.")
            }
        }
        .navigationTitle("Photo Finder")
        .task {
            if let d = try? await api.request("/photos"),
               let o = try? JSONSerialization.jsonObject(with: d) as? [String: Any],
               let st = o["settings"] as? [String: Any], let on = st["hide_shirtless"] as? Bool {
                phone.hideShirtless = on
            }
        }
    }
}

/// When the phone's photos are due to go to the PC (Settings > Photo Finder).
enum PhotoSchedule {
    enum Cadence: String, CaseIterable {
        case hourly, daily, weekly, monthly
        var label: String {
            switch self {
            case .hourly: return "Every hour"
            case .daily: return "Every day"
            case .weekly: return "Every week"
            case .monthly: return "Every month"
            }
        }
    }

    /// how long a due send that the rules held back waits before trying again
    static let retry: TimeInterval = 3600

    /// Today at 02:00, the default start (a phone usually charges on Wi-Fi at night).
    static func defaultAnchor(_ cal: Calendar = .current) -> Date {
        cal.date(bySettingHour: 2, minute: 0, second: 0, of: Date()) ?? Date()
    }

    /// The first time on the schedule (anchor, then every step) after `now`.
    /// A month counts from the anchor's day (the 31st falls on the month's last day).
    static func next(after now: Date, anchor: Date, cadence: Cadence, _ cal: Calendar = .current) -> Date {
        if anchor > now { return anchor }
        var n = 1
        if cadence != .monthly {               // jump close first, then step: a far anchor stays cheap
            let secs: Double = cadence == .hourly ? 3600 : cadence == .daily ? 86_400 : 604_800
            n = max(1, Int(now.timeIntervalSince(anchor) / secs) - 1)
        } else {
            n = max(1, (cal.dateComponents([.month], from: anchor, to: now).month ?? 0) - 1)
        }
        while true {
            var step = DateComponents()
            switch cadence {
            case .hourly: step.hour = n
            case .daily: step.day = n
            case .weekly: step.day = 7 * n
            case .monthly: step.month = n
            }
            if let d = cal.date(byAdding: step, to: anchor), d > now { return d }
            n += 1
        }
    }
}
