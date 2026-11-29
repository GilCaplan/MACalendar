import PhotosUI
import SwiftUI

// The phone's user screens (DEVQA Q65): sign in, Account & Sharing, and the
// admin's list of users. They talk to the Mac's /auth, /users, /shares and
// /admin routes — the same registry the Mac's own dialogs edit, so the two
// can never disagree.

// MARK: - sign in

struct LoginView: View {
    @EnvironmentObject var api: APIClient
    @EnvironmentObject var settings: AppSettings
    @ObservedObject private var session = UserSession.shared
    /// Opened from "Switch user": Cancel keeps whoever is signed in now.
    var switching = false
    @Environment(\.dismiss) private var dismiss
    @State private var username = ""
    @State private var password = ""
    @State private var error = ""
    @State private var busy = false
    @State private var changePassword = false
    @FocusState private var focus: Field?
    private enum Field { case user, pass }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            if switching {
                HStack { Spacer(); Button("Cancel") { dismiss() }.accessibilityIdentifier("switch-cancel") }
            }
            Spacer()
            Image(systemName: "calendar.circle.fill")
                .font(.system(size: 54))
                .foregroundColor(settings.accentColor)
            Text(switching ? "Switch to…" : "Who's using the calendar?")
                .font(.title2.weight(.bold))
            Text("Each person has their own calendar and to-dos.")
                .font(.subheadline).foregroundColor(.secondary)
            // Who has used this device: a tap fills the name, the password is next.
            let others = session.recent.filter { $0.id != (switching ? session.user?.id : nil) }
            if !others.isEmpty {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 14) {
                        ForEach(others, id: \.id) { u in
                            Button {
                                username = u.username
                                password = ""
                                focus = .pass
                            } label: {
                                VStack(spacing: 4) {
                                    PersonAvatar(name: u.displayName, color: u.color, size: 46,
                                                 userID: u.id, avatar: u.avatar)
                                        .overlay(Circle().stroke(settings.accentColor,
                                                                 lineWidth: username == u.username ? 2.5 : 0))
                                    Text(u.displayName).font(.caption).lineLimit(1).frame(maxWidth: 64)
                                }
                            }
                            .buttonStyle(.plain)
                            .accessibilityIdentifier("recent-user-\(u.username)")
                            .contextMenu {
                                Button("Forget on this device", role: .destructive) { session.forget(u.username) }
                            }
                        }
                    }
                    .padding(.vertical, 2)
                }
            }
            VStack(spacing: 10) {
                TextField("Username", text: $username)
                    .textContentType(.username)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .focused($focus, equals: .user)
                    .submitLabel(.next)
                    .onSubmit { focus = .pass }
                SecureField("Password", text: $password)
                    .textContentType(.password)
                    .focused($focus, equals: .pass)
                    .submitLabel(.go)
                    .onSubmit { Task { await signIn() } }
            }
            .padding(12)
            .background(Color(.secondarySystemBackground))
            .cornerRadius(Theme.radiusMD)
            if !error.isEmpty {
                Text(error).font(.footnote).foregroundColor(.red)
            }
            Button { Task { await signIn() } } label: {
                HStack { Spacer(); if busy { ProgressView() } else { Text("Sign in").bold() }; Spacer() }
                    .padding(.vertical, 12)
            }
            .background(settings.accentColor)
            .foregroundColor(Color.onColor(hex: settings.accentColorHex))
            .cornerRadius(Theme.radiusMD)
            .disabled(busy || username.isEmpty)
            Spacer()
            Text(api.isOnline ? "Connected to \(Hub.the)" : "\(Hub.The) isn't reachable right now")
                .font(.caption).foregroundColor(.secondary)
        }
        .padding(28)
        .onAppear {
            focus = .user
            // Coming back to a device someone used: their name is ready.
            if !switching, username.isEmpty, let last = session.recent.first {
                username = last.username
                focus = .pass
            }
            #if DEBUG
            // Simulator check of the real sign-in path (typing is not automatable here)
            if let creds = ProcessInfo.processInfo.environment["MACALENDAR_UITEST_LOGIN"],
               let colon = creds.firstIndex(of: ":") {
                username = String(creds[..<colon]); password = String(creds[creds.index(after: colon)...])
                Task { await signIn() }
            }
            #endif
        }
        .sheet(isPresented: $changePassword) { ChangePasswordView(forced: true) }
    }

    private func signIn() async {
        busy = true; defer { busy = false }
        error = ""
        do {
            if switching {
                try await session.switchTo(username: username, password: password, api: api)
            } else {
                try await session.signIn(username: username, password: password, api: api)
            }
            if session.user?.mustChangePassword == true { changePassword = true }
            else if switching { dismiss() }
        } catch APIError.serverError(let msg) {
            error = msg.contains("too many") ? "Too many tries — wait half a minute."
                  : msg.contains("wrong") ? "That username and password don't match."
                  : "\(Hub.The) said: \(msg)"
        } catch {
            self.error = "\(Hub.The) isn't reachable. Sign in once it is."
        }
    }
}

// MARK: - password

struct ChangePasswordView: View {
    var forced = false
    @EnvironmentObject var api: APIClient
    @Environment(\.dismiss) private var dismiss
    @State private var current = ""
    @State private var new = ""
    @State private var again = ""
    @State private var error = ""

    var body: some View {
        StackNavigation {
            Form {
                if forced {
                    Text("You're using a password someone else set. Pick your own.")
                        .font(.footnote).foregroundColor(.secondary)
                }
                // Blank is right for an account with no password yet.
                SecureField("Current password (blank if none)", text: $current)
                SecureField("New password", text: $new)
                SecureField("Again", text: $again)
                if !error.isEmpty { Text(error).foregroundColor(.red).font(.footnote) }
            }
            .navigationTitle("Change password")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .navigationBarLeading) {
                    Button(forced ? "Later" : "Cancel") { dismiss() }
                }
                ToolbarItem(placement: .navigationBarTrailing) {
                    Button("Save") { Task { await save() } }
                        .disabled(new != again)
                }
            }
        }
    }

    private func save() async {
        do {
            _ = try await api.request("/auth/password", method: "POST",
                                      body: ["current": current, "new": new])
            UserSession.shared.passwordChanged()
            dismiss()
        } catch APIError.serverError(let msg) {
            error = msg.contains("wrong") ? "The current password is wrong." : msg
        } catch {
            self.error = error.localizedDescription
        }
    }
}

// MARK: - account & sharing
//
// Revamped 2026-09-28 (Gil: "I was also referring to the account tab, can you
// revamp and fix that as well"). Three admin screens that overlapped — a
// dashboard, a "Manage users" list whose actions hid behind swipes, and a
// per-person page — plus a page that listed "Share my calendar" and "Shared
// with me" as two separate lists, became ONE Account page for everyone and
// ONE page per person. Each person's row says both directions at once.

struct PublicUser: Decodable, Identifiable {
    let id: String
    let username: String
    let displayName: String
    let color: String
    let role: String
    let avatar: AvatarRef?
    enum CodingKeys: String, CodingKey {
        case id, username, color, role, avatar
        case displayName = "display_name"
    }
}

struct AdminUser: Decodable, Identifiable {
    let id: String
    let username: String
    let displayName: String
    let color: String
    let role: String
    let disabled: Bool?
    let lastSeen: Double?
    let shownInMyView: Bool?
    let sessions: Int?
    let avatar: AvatarRef?
    enum CodingKeys: String, CodingKey {
        case id, username, color, role, disabled, sessions, avatar
        case displayName = "display_name"
        case lastSeen = "last_seen"
        case shownInMyView = "shown_in_my_view"
    }
}

/// Everything the Account pages show, loaded in one place so the home page
/// and a person's page can never disagree about who shares what.
@MainActor
final class AccountModel: ObservableObject {
    static let shared = AccountModel()

    @Published var people: [PublicUser] = []             // everyone but me
    @Published var accounts: [String: AdminUser] = [:]   // the admin's view of each
    @Published var sharesOut: [String: String] = [:]     // who sees mine: id -> view|edit
    @Published var sharesIn: [String: String] = [:]      // whose I see:   id -> view|edit
    @Published var vocab: Set<String> = []
    @Published var requireLogin = false
    @Published var autoDays: Int? = nil
    @Published var passwordMin = 3
    @Published var allowEmptyPassword = false
    @Published var groupByOwner = false
    @Published var loadError = ""

    func load(_ api: APIClient) async {
        guard let me = UserSession.shared.user else { return }
        do {
            let data = try await api.request("/users")
            people = ((try? JSONDecoder().decode([PublicUser].self, from: data)) ?? [])
                .filter { $0.id != me.id }
            let meData = try await api.request("/auth/me")
            let obj = (try? JSONSerialization.jsonObject(with: meData) as? [String: Any]) ?? [:]
            func levels(_ key: String, _ who: String) -> [String: String] {
                var out: [String: String] = [:]
                for s in (obj[key] as? [[String: Any]]) ?? [] {
                    if let id = s[who] as? String { out[id] = s["level"] as? String ?? "view" }
                }
                return out
            }
            sharesOut = levels("shares_out", "grantee")
            sharesIn = levels("shares_in", "owner")
            vocab = Set((obj["vocab_shared_with"] as? [String]) ?? [])
            let pol = obj["policy"] as? [String: Any] ?? [:]
            requireLogin = pol["require_login"] as? Bool ?? false
            autoDays = (pol["auto_signout_days"] as? Int).flatMap { $0 > 0 ? $0 : nil }
            passwordMin = pol["password_min_length"] as? Int ?? 3
            allowEmptyPassword = pol["allow_empty_password"] as? Bool ?? false
            groupByOwner = (obj["settings"] as? [String: Any])?["todos_group_by_owner"] as? Bool ?? false
            UserSession.shared.groupSharedTodos = groupByOwner
            if me.isAdmin {
                let rows = try await api.request("/admin/users")
                let list = (try? JSONDecoder().decode([AdminUser].self, from: rows)) ?? []
                accounts = Dictionary(uniqueKeysWithValues: list.map { ($0.id, $0) })
            }
            loadError = ""
        } catch {
            loadError = error.localizedDescription
        }
    }

    /// "You share View · They share nothing" — both directions in one line.
    func relation(_ id: String) -> String {
        let mine = sharesOut[id].map { $0 == "edit" ? "Edit" : "View" } ?? "nothing"
        let theirs = sharesIn[id].map { $0 == "edit" ? "Edit" : "View" } ?? "nothing"
        return "You share \(mine) · They share \(theirs)"
    }
}

/// A profile photo on the Mac: its format and a version that changes with
/// every new photo, so the version names the picture and a cached copy of it
/// is good for ever.
struct AvatarRef: Codable, Equatable {
    let type: String
    let v: Int64
}

/// Profile photos, kept in memory and on disk under Caches — so a person's
/// face still shows on the sign-in screen, before anyone may ask the Mac.
@MainActor
final class AvatarCache {
    static let shared = AvatarCache()
    private var memory: [String: UIImage] = [:]
    private let dir: URL = {
        let d = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("avatars", isDirectory: true)
        try? FileManager.default.createDirectory(at: d, withIntermediateDirectories: true)
        return d
    }()

    private func key(_ id: String, _ ref: AvatarRef) -> String { "\(id)-\(ref.v)" }

    func cached(_ id: String, _ ref: AvatarRef) -> UIImage? {
        let k = key(id, ref)
        if let img = memory[k] { return img }
        guard let data = try? Data(contentsOf: dir.appendingPathComponent(k)),
              let img = UIImage(data: data) else { return nil }
        memory[k] = img
        return img
    }

    func image(_ id: String, _ ref: AvatarRef, api: APIClient) async -> UIImage? {
        if let img = cached(id, ref) { return img }
        guard let data = try? await api.request("/users/\(id)/avatar?v=\(ref.v)"),
              let img = UIImage(data: data) else { return nil }
        let k = key(id, ref)
        memory[k] = img
        // Older versions of this person's photo are dead: drop them.
        let old = (try? FileManager.default.contentsOfDirectory(atPath: dir.path)) ?? []
        for f in old where f.hasPrefix("\(id)-") && f != k {
            try? FileManager.default.removeItem(at: dir.appendingPathComponent(f))
        }
        try? data.write(to: dir.appendingPathComponent(k), options: .atomic)
        return img
    }

    /// A picked photo as the Mac wants it: cropped square from the middle,
    /// at most 512 px, JPEG.
    static func prepared(_ image: UIImage, side: CGFloat = 512) -> Data? {
        let w = image.size.width, h = image.size.height
        guard w > 0, h > 0 else { return nil }
        let out = min(side, min(w, h))
        let scale = out / min(w, h)
        let fmt = UIGraphicsImageRendererFormat()
        fmt.scale = 1
        let img = UIGraphicsImageRenderer(size: CGSize(width: out, height: out), format: fmt).image { _ in
            image.draw(in: CGRect(x: (out - w * scale) / 2, y: (out - h * scale) / 2,
                                  width: w * scale, height: h * scale))
        }
        return img.jpegData(compressionQuality: 0.85)
    }
}

/// A person's photo, or their initial on their colour.
struct PersonAvatar: View {
    @EnvironmentObject var api: APIClient
    let name: String
    let color: String
    var size: CGFloat = 36
    var userID: String? = nil
    var avatar: AvatarRef? = nil
    @State private var photo: UIImage?

    var body: some View {
        ZStack {
            if let photo {
                Image(uiImage: photo).resizable().scaledToFill()
            } else {
                Circle().fill(Color(hex: color) ?? .gray)
                Text(String(name.prefix(1)).uppercased())
                    .font(.system(size: size * 0.45, weight: .semibold)).foregroundColor(.white)
            }
        }
        .frame(width: size, height: size)
        .clipShape(Circle())
        .task(id: avatar?.v) {
            guard let userID, let avatar else { photo = nil; return }
            photo = AvatarCache.shared.cached(userID, avatar)
            if photo == nil { photo = await AvatarCache.shared.image(userID, avatar, api: api) }
        }
    }
}

// MARK: - the Account page

struct AccountView: View {
    @EnvironmentObject var api: APIClient
    @EnvironmentObject var settings: AppSettings
    @ObservedObject private var session = UserSession.shared
    @ObservedObject private var model = AccountModel.shared
    @State private var showPassword = false
    @State private var showNew = false
    @State private var newName = ""
    @State private var created: (name: String, password: String)?
    @State private var error = ""
    @State private var switchingUser = false
    @State private var deleting = false
    @State private var deletePassword = ""
    @State private var photoPick: PhotosPickerItem?
    @State private var savingPhoto = false

    var body: some View {
        List {
            if let u = session.user {
                Section {
                    HStack(spacing: 14) {
                        PhotosPicker(selection: $photoPick, matching: .images) {
                            PersonAvatar(name: u.displayName, color: u.color, size: 52,
                                         userID: u.id, avatar: u.avatar)
                                .overlay(alignment: .bottomTrailing) {
                                    Image(systemName: "camera.circle.fill")
                                        .font(.system(size: 18))
                                        .symbolRenderingMode(.multicolor)
                                        .background(Circle().fill(Color(.systemBackground)))
                                        .offset(x: 3, y: 3)
                                }
                                .opacity(savingPhoto ? 0.4 : 1)
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel(u.avatar == nil ? "Add a profile photo" : "Change profile photo")
                        .accessibilityIdentifier("profile-photo")
                        VStack(alignment: .leading, spacing: 3) {
                            Text(u.displayName).font(.title3.weight(.semibold))
                            Text("@\(u.username)\(u.isAdmin ? " · admin" : "")")
                                .font(.subheadline).foregroundColor(.secondary)
                            if u.isAdmin {
                                Text(adminStats).font(.caption).foregroundColor(.secondary)
                            }
                        }
                    }
                    .padding(.vertical, 6)
                    .onChange(of: photoPick) { item in
                        guard let item else { return }
                        Task { await setPhoto(item) }
                    }
                    if u.avatar != nil {
                        Button(role: .destructive) { Task { await clearPhoto() } } label: {
                            Label("Remove photo", systemImage: "person.crop.circle.badge.minus")
                        }
                        .accessibilityIdentifier("remove-photo")
                    }
                    Button { switchingUser = true } label: {
                        Label("Switch user", systemImage: "person.2.circle")
                    }
                    .accessibilityIdentifier("switch-user")
                    // On the button, not the list: the list already carries the
                    // password sheet, and two sheets on one view present one.
                    .sheet(isPresented: $switchingUser) {
                        LoginView(switching: true).environmentObject(api).environmentObject(settings)
                    }
                }

                // What the assistant did, on which device, and how it was asked
                // (TASKS 63c): drawn from the hub's GET /history.
                Section {
                    NavigationLink { HistoryView() } label: {
                        Label("History", systemImage: "clock.arrow.circlepath")
                    }
                    .accessibilityIdentifier("account-history")
                }

                if let c = created {
                    Section {
                        Text("\(c.name)'s password — shown once. They'll choose their own when they sign in.")
                            .font(.footnote)
                        Text(c.password).font(.system(.title3, design: .monospaced)).textSelection(.enabled)
                    } header: { Text("New person added") }
                }

                Section {
                    ForEach(model.people) { p in
                        NavigationLink { PersonView(personID: p.id) } label: {
                            HStack(spacing: 12) {
                                PersonAvatar(name: p.displayName, color: p.color, userID: p.id, avatar: p.avatar)
                                VStack(alignment: .leading, spacing: 2) {
                                    HStack(spacing: 6) {
                                        Text(p.displayName)
                                        if model.accounts[p.id]?.disabled == true {
                                            Text("disabled").font(.caption2.weight(.semibold))
                                                .foregroundColor(.red)
                                        }
                                    }
                                    Text(model.relation(p.id)).font(.caption).foregroundColor(.secondary)
                                }
                            }
                            .padding(.vertical, 2)
                        }
                    }
                    if u.isAdmin {
                        Button { showNew = true } label: {
                            Label("Add a person", systemImage: "person.badge.plus")
                        }
                    }
                } header: { Text("People") }
                  footer: {
                      Text(model.people.isEmpty
                           ? "Nobody else has an account yet."
                           : u.isAdmin
                             ? "Tap someone to choose what you share with them, whether their calendar shows in yours, and their account."
                             : "Tap someone to choose what you share with them.")
                  }

                Section {
                    Toggle("Group shared to-dos by person", isOn: Binding(
                        get: { model.groupByOwner },
                        set: { v in
                            model.groupByOwner = v
                            Task {
                                if let e = await accountCall(api, "/users/me/settings",
                                                             body: ["todos_group_by_owner": v]) {
                                    model.groupByOwner = !v; error = e
                                } else {
                                    error = ""
                                    session.groupSharedTodos = v      // Tasks follows at once
                                }
                            }
                        }))
                } header: { Text("Tasks") }
                  footer: {
                      Text("On: each person who shares with you gets their own section in Tasks, below yours. Off: their to-dos sit in Today and General with yours — the Whose chips filter them.")
                  }

                if u.isAdmin {
                    Section {
                        Toggle(isOn: Binding(
                            get: { model.requireLogin },
                            set: { v in
                                model.requireLogin = v
                                Task { await policy(["require_login": v]) }
                            })) {
                            HStack(spacing: 6) {
                                Text("Require sign-in everywhere")
                                InfoTip("On: every phone, tablet and computer must sign in as someone before it shows anything. Off: a device nobody signed in on acts as the admin.")
                            }
                        }
                        Toggle(isOn: Binding(
                            get: { model.autoDays != nil },
                            set: { v in
                                model.autoDays = v ? 30 : nil
                                Task { await policy(["auto_signout_days": v ? 30 : 0]) }
                            })) {
                            HStack(spacing: 6) {
                                Text("Sign out after a while unused")
                                InfoTip("A device signs out on its own once it has gone this many days without being used.")
                            }
                        }
                        if let d = model.autoDays {
                            Stepper("After \(d) day\(d == 1 ? "" : "s")", value: Binding(
                                get: { model.autoDays ?? 30 },
                                set: { v in
                                    model.autoDays = v
                                    Task { await policy(["auto_signout_days": v]) }
                                }), in: 1...365)
                        }
                        Stepper("Shortest password: \(model.passwordMin)", value: Binding(
                            get: { model.passwordMin },
                            set: { v in
                                model.passwordMin = v
                                Task { await policy(["password_min_length": v]) }
                            }), in: 1...64)
                        Toggle(isOn: Binding(
                            get: { model.allowEmptyPassword },
                            set: { v in
                                model.allowEmptyPassword = v
                                Task { await policy(["allow_empty_password": v]) }
                            })) {
                            HStack(spacing: 6) {
                                Text("Allow empty passwords")
                                InfoTip("On: a person may choose no password at all, and signs in with the password field left blank. Your own password follows no rule.")
                            }
                        }
                    } header: { Text("Sign-in") }
                      footer: {
                          Text(model.requireLogin
                               ? "Every device must sign in. "
                               : "Off: a device nobody signed in on acts as you, the admin. ")
                          + Text(model.autoDays == nil
                                 ? "A sign-in lasts until the person signs out, or you sign them out."
                                 : "A device unused this long is signed out.")
                      }
                }

                Section {
                    Button("Change password…") { showPassword = true }
                } header: { Text("Security") }

                if !error.isEmpty || !model.loadError.isEmpty {
                    Section {
                        Text("Couldn't do that: \(error.isEmpty ? model.loadError : error)")
                            .font(.footnote).foregroundColor(.red)
                    }
                }

                Section {
                    Button("Sign out", role: .destructive) { Task { await session.signOut(api: api) } }
                } footer: { Text("Signs this device out. Anyone can then sign in here as themselves.") }

                // App Store 5.1.1(v): an account can be deleted where it is used.
                // The admin runs the house and hands it over on the Mac first.
                if !u.isAdmin {
                    Section {
                        Button("Delete my account…", role: .destructive) { deletePassword = ""; deleting = true }
                            .accessibilityIdentifier("delete-my-account")
                    } footer: {
                        Text("Removes you from \(Hub.the) and signs you out everywhere. Your calendar is set aside on \(Hub.the), "
                             + "not shared with anyone, so the owner of \(Hub.the) can restore it if this was a mistake.")
                    }
                }
            } else {
                Text("No one is signed in on this device.").foregroundColor(.secondary)
            }
        }
        .listStyle(.insetGrouped)
        // Someone else is signed in now: the switch sheet has done its job.
        // Closed here too, because the page rebuilds for the new person and
        // the sheet's own dismiss can be lost with the old one.
        .onChange(of: session.user?.id) { _ in switchingUser = false }
        .alert("Delete your account?", isPresented: $deleting) {
            SecureField("Your password", text: $deletePassword)
            Button("Delete", role: .destructive) { Task { await deleteMe() } }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("Type your password to confirm. You'll be signed out on every device.")
        }
        .navigationTitle("Account")
        .onAppear { Task { await model.load(api) } }
        .refreshable { await model.load(api) }
        .sheet(isPresented: $showPassword) { ChangePasswordView() }
        .alert("Add a person", isPresented: $showNew) {
            TextField("username", text: $newName).textInputAutocapitalization(.never)
            Button("Add") { Task { await create() } }
            Button("Cancel", role: .cancel) { newName = "" }
        } message: { Text("Letters and numbers. They get a password to change when they first sign in.") }
    }

    private var adminStats: String {
        let n = model.people.count + 1
        let devices = model.accounts.values.reduce(0) { $0 + ($1.sessions ?? 0) }
        return "\(n) people · \(devices) device\(devices == 1 ? "" : "s") signed in"
    }

    private func policy(_ body: [String: Any]) async {
        if let e = await accountCall(api, "/admin/policy", body: body) {
            error = e
            await model.load(api)                   // put the switches back
        } else {
            error = ""
        }
    }

    private func create() async {
        let name = newName.trimmingCharacters(in: .whitespaces).lowercased()
        newName = ""
        guard !name.isEmpty else { return }
        do {
            let data = try await api.request("/admin/users", method: "POST", body: ["username": name])
            let obj = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
            if let pw = obj["password"] as? String {
                created = ((obj["display_name"] as? String) ?? name, pw)
            }
            error = ""
        } catch {
            self.error = error.localizedDescription
        }
        await model.load(api)
    }
}

// MARK: - one person

/// Everything about ONE person, for whoever is looking: what you share with
/// them, what you see of theirs — and, for the admin, their vocabulary and
/// account. Every control visible; nothing behind a swipe.
extension AccountView {
    func setPhoto(_ item: PhotosPickerItem) async {
        savingPhoto = true
        defer { savingPhoto = false; photoPick = nil }
        guard let data = try? await item.loadTransferable(type: Data.self),
              let picked = UIImage(data: data),
              let jpeg = AvatarCache.prepared(picked) else {
            error = "That photo couldn't be read."
            return
        }
        await photoCall { try await api.request("/users/me/avatar", method: "PUT",
                                                body: ["image": jpeg.base64EncodedString()]) }
    }

    func clearPhoto() async {
        await photoCall { try await api.request("/users/me/avatar", method: "DELETE") }
    }

    /// Either photo request; the Mac answers with my updated record.
    private func photoCall(_ send: () async throws -> Data) async {
        do {
            let data = try await send()
            if let u = try? JSONDecoder().decode(SessionUser.self, from: data) {
                session.updated(u)
            }
            error = ""
            await model.load(api)
        } catch {
            self.error = error.localizedDescription
        }
    }

    func deleteMe() async {
        do {
            _ = try await api.request("/auth/me", method: "DELETE", body: ["password": deletePassword])
            deletePassword = ""
            await session.signOut(api: api)
        } catch {
            self.error = error.localizedDescription.contains("wrong password")
                ? "That password isn't right — nothing was deleted." : error.localizedDescription
        }
    }
}

struct PersonView: View {
    @EnvironmentObject var api: APIClient
    @ObservedObject private var session = UserSession.shared
    @ObservedObject private var model = AccountModel.shared
    let personID: String
    @State private var revealed: String?
    @State private var note = ""
    @State private var confirmRemove = false
    @State private var photoPick: PhotosPickerItem?

    private var person: PublicUser? { model.people.first { $0.id == personID } }
    private var account: AdminUser? { model.accounts[personID] }
    private var isAdmin: Bool { session.user?.isAdmin == true }

    var body: some View {
        List {
            if let p = person {
                Section {
                    HStack(spacing: 14) {
                        PersonAvatar(name: p.displayName, color: p.color, size: 52,
                                     userID: p.id, avatar: p.avatar)
                        VStack(alignment: .leading, spacing: 3) {
                            Text(p.displayName).font(.title3.weight(.semibold))
                            Text("@\(p.username)").font(.subheadline).foregroundColor(.secondary)
                            if let a = account {
                                Text(a.disabled == true ? "Disabled"
                                     : (a.sessions ?? 0) > 0 ? "Signed in on \(a.sessions!) device\(a.sessions! == 1 ? "" : "s")"
                                     : "Not signed in anywhere")
                                    .font(.caption)
                                    .foregroundColor(a.disabled == true ? .red : .secondary)
                            }
                        }
                    }
                    .padding(.vertical, 6)
                }

                Section {
                    HStack {
                        Text("They can")
                        InfoTip("Not shared: they see nothing of yours. View: your calendar and to-dos appear in theirs, read-only. Edit: they can also add to them and change them.")
                        Spacer()
                        ShareLevelPicker(level: Binding(
                            get: { model.sharesOut[personID] ?? "none" },
                            set: { v in
                                let was = model.sharesOut[personID]
                                model.sharesOut[personID] = v == "none" ? nil : v
                                Task {
                                    if let e = await setShare(api, personID, v) {
                                        model.sharesOut[personID] = was
                                        note = "Couldn't change that: \(e)"
                                    } else { note = "" }
                                }
                            }))
                    }
                } header: { Text("Your calendar & to-dos") }
                  footer: { Text("Not shared: they see nothing of yours. View: they see all of it. Edit: they can change it too.") }

                Section {
                    if isAdmin {
                        Toggle("Show in my calendar & to-dos", isOn: Binding(
                            get: { account?.shownInMyView ?? false },
                            set: { v in Task { await put("/admin/view/\(personID)", ["shown": v]) } }))
                    } else {
                        Label(model.sharesIn[personID] == nil
                              ? "They haven't shared theirs with you"
                              : "They share theirs with you (\(model.sharesIn[personID]!))",
                              systemImage: model.sharesIn[personID] == nil ? "eye.slash" : "eye")
                    }
                } header: { Text("Their calendar & to-dos") }
                  footer: {
                      Text(isAdmin
                           ? "On: their items join your calendar and to-dos, with their name and a stripe in their colour. \(model.sharesIn[personID] == nil ? "They don't share with you — as admin you can still see them." : "They share with you, so this starts on.")"
                           : "Only they can share theirs.")
                  }

                if isAdmin {
                    Section {
                        Toggle("Share my vocabulary", isOn: Binding(
                            get: { model.vocab.contains(personID) },
                            set: { v in Task { await put("/admin/vocab_share/\(personID)", ["on": v]) } }))
                    } footer: { Text("The names and words you've taught the assistant help it hear them too.") }

                    Section {
                        PhotosPicker(selection: $photoPick, matching: .images) {
                            Label(p.avatar == nil ? "Set their photo" : "Change their photo",
                                  systemImage: "person.crop.circle.badge.plus")
                        }
                        .accessibilityIdentifier("admin-set-photo")
                        if p.avatar != nil {
                            Button(role: .destructive) {
                                Task {
                                    note = await accountCall(api, "/admin/users/\(personID)/avatar", method: "DELETE")
                                        .map { "Couldn't remove it: \($0)" } ?? ""
                                    await model.load(api)
                                }
                            } label: {
                                Label("Remove their photo", systemImage: "person.crop.circle.badge.minus")
                            }
                            .accessibilityIdentifier("admin-remove-photo")
                        }
                    } header: { Text("Their photo") }
                      footer: { Text("As admin you can set or take down anyone's photo.") }
                    .onChange(of: photoPick) { item in
                        guard let item else { return }
                        Task { await setPhoto(item) }
                    }

                    Section {
                        Button("Reset password") { Task { await reset() } }
                        if let pw = revealed {
                            Text("New password — shown once. They'll choose their own when they sign in.")
                                .font(.footnote)
                            Text(pw).font(.system(.title3, design: .monospaced)).textSelection(.enabled)
                        }
                        Button("Sign out on every device") { Task { await signOut() } }
                        Button(account?.disabled == true ? "Enable account" : "Disable account",
                               role: account?.disabled == true ? nil : .destructive) {
                            Task {
                                if let e = await accountCall(api, "/admin/users/\(personID)", method: "PATCH",
                                                             body: ["disabled": !(account?.disabled ?? false)]) {
                                    note = "Couldn't change that: \(e)"
                                } else { note = "" }
                                await model.load(api)
                            }
                        }
                    } header: { Text("Their account") }

                    Section {
                        Button("Remove this account…", role: .destructive) { confirmRemove = true }
                    } footer: {
                        Text("Signs them out everywhere and takes them off \(Hub.the). Their calendar is set aside on \(Hub.the), not erased.")
                    }
                }

                if !note.isEmpty {
                    Section { Text(note).font(.footnote).foregroundColor(note.hasPrefix("Couldn't") ? .red : .secondary) }
                }
            } else {
                ProgressView()
            }
        }
        .listStyle(.insetGrouped)
        .confirmationDialog("Remove \(person?.displayName ?? "this account")?", isPresented: $confirmRemove,
                            titleVisibility: .visible) {
            Button("Remove", role: .destructive) {
                Task {
                    if let e = await accountCall(api, "/admin/users/\(personID)", method: "DELETE") {
                        note = "Couldn't remove them: \(e)"
                    } else { note = "Removed." }
                    await model.load(api)
                }
            }
        }
        .navigationTitle(person?.displayName ?? "")
        .navigationBarTitleDisplayMode(.inline)
        .onAppear { Task { await model.load(api) } }
    }

    private func setPhoto(_ item: PhotosPickerItem) async {
        defer { photoPick = nil }
        guard let data = try? await item.loadTransferable(type: Data.self),
              let picked = UIImage(data: data),
              let jpeg = AvatarCache.prepared(picked) else {
            note = "Couldn't read that photo."
            return
        }
        note = await accountCall(api, "/admin/users/\(personID)/avatar",
                                 body: ["image": jpeg.base64EncodedString()])
            .map { "Couldn't change it: \($0)" } ?? ""
        await model.load(api)
    }

    private func put(_ path: String, _ body: [String: Any]) async {
        note = await accountCall(api, path, body: body).map { "Couldn't change that: \($0)" } ?? ""
        await model.load(api)
    }

    private func signOut() async {
        do {
            let data = try await api.request("/admin/users/\(personID)/signout", method: "POST", body: [:])
            let obj = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
            let n = obj["signed_out"] as? Int ?? 0
            note = "Signed out of \(n) device\(n == 1 ? "" : "s"). Their password is unchanged."
        } catch {
            note = "Couldn't sign them out: \(error.localizedDescription)"
        }
        await model.load(api)
    }

    private func reset() async {
        do {
            let data = try await api.request("/admin/users/\(personID)/password", method: "POST", body: [:])
            let obj = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
            revealed = obj["password"] as? String
            note = revealed == nil ? "Couldn't reset it: \(Hub.the) sent no password." : ""
        } catch {
            note = "Couldn't reset it: \(error.localizedDescription)"
        }
    }
}

// MARK: - the Account tab

/// The Account tab: the same Account page for everyone (DEVQA Q65) — the
/// admin's extra controls appear on it and on each person's page.
struct AccountTabView: View {
    var body: some View {
        StackNavigation { AccountView() }
    }
}

// MARK: - sharing helpers

struct ShareLevelPicker: View {
    @Binding var level: String
    var label = ""
    var body: some View {
        Picker(label, selection: $level) {
            Text("Not shared").tag("none")
            Text("View").tag("view")
            Text("Edit").tag("edit")
        }
        .pickerStyle(.menu)
    }
}

/// My outgoing shares, grantee -> view|edit.
@MainActor
func shareLevels(_ api: APIClient) async -> [String: String] {
    guard let data = try? await api.request("/auth/me"),
          let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return [:] }
    var out: [String: String] = [:]
    for s in (obj["shares_out"] as? [[String: Any]]) ?? [] {
        if let g = s["grantee"] as? String { out[g] = s["level"] as? String ?? "none" }
    }
    return out
}

/// Returns nil on success, else what went wrong — every Account control
/// shows that and snaps back, instead of looking done when nothing happened
/// (Gil, 2026-09-28: "not all the toggles/buttons in account tab work").
@MainActor
func setShare(_ api: APIClient, _ grantee: String, _ level: String) async -> String? {
    do {
        if level == "none" {
            _ = try await api.request("/shares/\(grantee)", method: "DELETE")
        } else {
            _ = try await api.request("/shares/\(grantee)", method: "PUT", body: ["level": level])
        }
        api.requestRefresh()
        return nil
    } catch {
        return error.localizedDescription
    }
}

@MainActor
func accountCall(_ api: APIClient, _ path: String, method: String = "PUT",
                 body: [String: Any] = [:]) async -> String? {
    do {
        _ = try await api.request(path, method: method, body: body)
        api.requestRefresh()
        return nil
    } catch {
        return error.localizedDescription
    }
}
