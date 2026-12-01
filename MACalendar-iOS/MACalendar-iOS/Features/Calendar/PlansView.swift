import SwiftUI

// Saved plans on the phone (local plan T17): named sets of events put on a
// week, a month or N days. The Mac owns the store and the engine
// (assistant/plans/); this lists, edits, imports and exports plans and
// previews and applies them through it.

/// A weekday ("sun"…"sat") for a week plan, a number for a month or N days.
enum PlanDay: Codable, Hashable {
    case weekday(String)
    case number(Int)

    init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if let n = try? c.decode(Int.self) { self = .number(n) } else { self = .weekday(try c.decode(String.self)) }
    }

    func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        switch self {
        case .weekday(let w): try c.encode(w)
        case .number(let n): try c.encode(n)
        }
    }

    var asAny: Any {
        switch self { case .weekday(let w): return w; case .number(let n): return n }
    }

    var label: String {
        switch self {
        case .weekday(let w): return PlanDay.names[w] ?? w
        case .number(let n): return "\(n)"
        }
    }

    static let order = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"]
    static let names = ["sun": "Sunday", "mon": "Monday", "tue": "Tuesday", "wed": "Wednesday",
                        "thu": "Thursday", "fri": "Friday", "sat": "Saturday"]
}

struct PlanItem: Codable, Hashable, Identifiable {
    var id = UUID()
    var day: PlanDay
    var start: String?
    var end: String?
    var minutes: Int?
    var title: String
    var category: String = ""
    var location: String = ""
    var notes: String = ""
    var alsoTodo: Bool = false

    enum CodingKeys: String, CodingKey {
        case day, start, end, minutes, title, category, location, notes
        case alsoTodo = "also_todo"
    }

    var json: [String: Any] {
        var d: [String: Any] = ["day": day.asAny, "title": title, "category": category,
                                "location": location, "notes": notes, "also_todo": alsoTodo]
        if let start, !start.isEmpty { d["start"] = start }
        if let end, !end.isEmpty { d["end"] = end }
        if let minutes { d["minutes"] = minutes }
        return d
    }
}

struct PlanCurrentUse: Codable, Hashable {
    let applicationId: String
    let periodStart: String
    let periodEnd: String
    enum CodingKeys: String, CodingKey {
        case applicationId = "application_id", periodStart = "period_start", periodEnd = "period_end"
    }
}

struct SavedPlan: Codable, Identifiable, Hashable {
    var id: String?
    var name: String
    var kind: String = ""
    var span: String = "week"
    var spanDays: Int?
    var items: [PlanItem] = []
    var notes: String = ""
    var repeatCount: Int = 1
    var anchor: PlanDay?
    var currentUse: PlanCurrentUse?

    enum CodingKeys: String, CodingKey {
        case id, name, kind, span, items, notes, anchor
        case spanDays = "span_days"
        case repeatCount = "repeat"
        case currentUse = "current_use"
    }

    var json: [String: Any] {
        var d: [String: Any] = ["name": name, "kind": kind, "span": span, "notes": notes,
                                "repeat": repeatCount, "items": items.map(\.json)]
        if span == "days" { d["span_days"] = spanDays ?? 7 }
        if let anchor { d["anchor"] = anchor.asAny }
        return d
    }
}

struct PlanPreviewRow: Codable, Hashable {
    let date: String
    let start: String
    let end: String
    let title: String
    let clashes: [String]
}

struct PlanPreview: Codable {
    let starts: String
    let items: [PlanPreviewRow]
    let skipped: [String]
}

struct PlanApplication: Codable, Identifiable, Hashable {
    let id: String
    let planId: String
    let planName: String
    let startDate: String
    let events: Int
    enum CodingKeys: String, CodingKey {
        case id, events
        case planId = "plan_id", planName = "plan_name", startDate = "start_date"
    }
}

extension APIClient {
    private struct PlansList: Codable { let plans: [SavedPlan] }
    private struct ApplicationsList: Codable { let applications: [PlanApplication] }
    /// The Mac's reason for refusing a plan, in its own words.
    private func refusal(_ error: Error) -> String {
        if case APIError.serverError = error, let s = (error as? APIError)?.serverSentence { return s }
        return "\(Hub.The) could not be reached; plans need it."
    }

    func plans() async -> [SavedPlan] {
        guard let data = try? await request("/plans"),
              let r = try? JSONDecoder().decode(PlansList.self, from: data) else { return [] }
        return r.plans
    }

    func plan(_ id: String) async -> SavedPlan? {
        guard let data = try? await request("/plans/\(id)") else { return nil }
        return try? JSONDecoder().decode(SavedPlan.self, from: data)
    }

    /// Create (no id) or replace one; returns the saved plan or the reason it was refused.
    func savePlan(_ body: [String: Any], id: String?, alsoCurrent: Bool = false) async -> Result<SavedPlan, PlanRefusal> {
        var b = body
        if alsoCurrent { b["also_current"] = true }
        do {
            let data = try await request(id == nil ? "/plans" : "/plans/\(id!)",
                                         method: id == nil ? "POST" : "PUT", body: b)
            if let p = try? JSONDecoder().decode(SavedPlan.self, from: data) { return .success(p) }
            return .failure(PlanRefusal(reason: "Unexpected answer from \(Hub.the)."))
        } catch { return .failure(PlanRefusal(reason: refusal(error))) }
    }

    func deletePlan(_ id: String) async { _ = try? await request("/plans/\(id)", method: "DELETE") }

    func previewPlan(_ id: String, start: String) async -> PlanPreview? {
        guard let data = try? await request("/plans/\(id)/preview", method: "POST", body: ["start": start]) else { return nil }
        return try? JSONDecoder().decode(PlanPreview.self, from: data)
    }

    func applyPlan(_ id: String, start: String) async -> Int? {
        struct Applied: Codable { let events: Int }
        guard let data = try? await request("/plans/\(id)/apply", method: "POST", body: ["start": start]),
              let a = try? JSONDecoder().decode(Applied.self, from: data) else { return nil }
        requestRefresh()
        return a.events
    }

    /// "Save this week as a plan": the Mac reads the cycle holding today into
    /// a DRAFT plan (nothing saved), for the editor to name and save.
    func capturePlan(span: String) async -> Result<PlanCapture, PlanRefusal> {
        do {
            let data = try await request("/plans/capture", method: "POST", body: ["span": span])
            if let c = try? JSONDecoder().decode(PlanCapture.self, from: data) { return .success(c) }
            return .failure(PlanRefusal(reason: "Unexpected answer from \(Hub.the)."))
        } catch { return .failure(PlanRefusal(reason: refusal(error))) }
    }

    func planApplications() async -> [PlanApplication] {
        guard let data = try? await request("/plans/applications"),
              let r = try? JSONDecoder().decode(ApplicationsList.self, from: data) else { return [] }
        return r.applications
    }

    func removePlanApplication(_ id: String) async {
        _ = try? await request("/plans/applications/\(id)", method: "DELETE")
        requestRefresh()
    }
}

struct PlanRefusal: Error { let reason: String }

/// What `/plans/capture` answers: a draft plan of the events in one cycle.
struct PlanCapture: Codable {
    let plan: SavedPlan
    let first: String
    let last: String
    let skipped: [String]

    /// One sentence for the top of the editor.
    var note: String {
        var s = "\(plan.items.count) events from \(first) to \(last). Name it and save; nothing is saved until you do."
        if !skipped.isEmpty { s += " Left out: " + skipped.prefix(6).joined(separator: "; ") + "." }
        return s
    }
}

/// Every saved plan; + makes one, the menu imports one from pasted JSON.
struct PlansView: View {
    @EnvironmentObject var api: APIClient
    @Environment(\.dismiss) private var dismiss
    @State private var plans: [SavedPlan] = []
    @State private var importing = false
    @State private var importText = ""
    @State private var message: String?
    @State private var captured: PlanCapture?
    @State private var showCaptured = false

    var body: some View {
        NavigationStack {
            List {
                if plans.isEmpty {
                    Text("No saved plans yet. Make one with +, or import one as JSON.")
                        .foregroundColor(.secondary)
                }
                ForEach(plans) { p in
                    NavigationLink {
                        PlanDetailView(plan: p, onChanged: { await load() })
                    } label: {
                        VStack(alignment: .leading) {
                            Text(p.name)
                            Text("\(p.kind.isEmpty ? p.span : p.kind) · \(p.items.count) items")
                                .font(.caption).foregroundColor(.secondary)
                        }
                    }
                }
                .onDelete { idx in
                    let gone = idx.compactMap { plans[$0].id }
                    Task { for id in gone { await api.deletePlan(id) }; await load() }
                }
            }
            .navigationTitle("Saved plans")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Done") { dismiss() } }
                ToolbarItem(placement: .primaryAction) {
                    Menu {
                        NavigationLink("New plan") {
                            PlanDetailView(plan: SavedPlan(name: ""), onChanged: { await load() })
                        }
                        Button("This week as a plan") { Task { await capture("week") } }
                        Button("This month as a plan") { Task { await capture("month") } }
                        Button("Import JSON…") { importing = true }
                    } label: { Image(systemName: "plus") }
                    .accessibilityIdentifier("plans-add")
                }
            }
            .navigationDestination(isPresented: $showCaptured) {
                if let c = captured {
                    PlanDetailView(plan: c.plan, onChanged: { await load() }, note: c.note)
                }
            }
            .sheet(isPresented: $importing) {
                NavigationStack {
                    TextEditor(text: $importText)
                        .font(.system(.footnote, design: .monospaced))
                        .padding()
                        .navigationTitle("Paste a plan's JSON")
                        .toolbar {
                            ToolbarItem(placement: .cancellationAction) { Button("Cancel") { importing = false } }
                            ToolbarItem(placement: .confirmationAction) {
                                Button("Import") { Task { await importPlan() } }
                            }
                        }
                }
            }
            .alert("Plans", isPresented: .constant(message != nil), presenting: message) { _ in
                Button("OK") { message = nil }
            } message: { Text($0) }
            .task { await load() }
        }
    }

    private func load() async { plans = await api.plans() }

    private func capture(_ span: String) async {
        switch await api.capturePlan(span: span) {
        case .success(let c): captured = c; showCaptured = true
        case .failure(let r): message = "Nothing taken: \(r.reason)"
        }
    }

    private func importPlan() async {
        guard let data = importText.data(using: .utf8),
              var body = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else {
            message = "That is not a plan's JSON."
            return
        }
        body.removeValue(forKey: "id")
        switch await api.savePlan(body, id: nil) {
        case .success: importing = false; importText = ""; await load()
        case .failure(let r): message = "Not imported: \(r.reason)"
        }
    }
}

/// One plan: edit it, export it, preview and apply it from a date.
struct PlanDetailView: View {
    @EnvironmentObject var api: APIClient
    @State var plan: SavedPlan
    var onChanged: () async -> Void
    /// Said above the form when the plan came from the calendar (a draft).
    var note: String? = nil

    @State private var alsoCurrent = false
    @State private var start = Date()
    @State private var preview: PlanPreview?
    @State private var uses: [PlanApplication] = []
    @State private var message: String?
    @State private var editingItem: PlanItem?

    var body: some View {
        Form {
            if let note, plan.id == nil {
                Section { Text(note).font(.footnote).foregroundColor(.secondary) }
            }
            Section("Plan") {
                TextField("Name", text: $plan.name)
                TextField("Kind (workout, meals, festival …)", text: $plan.kind)
                Picker("Covers", selection: $plan.span) {
                    Text("A week").tag("week")
                    Text("A month").tag("month")
                    Text("A number of days").tag("days")
                }
                if plan.span == "week" {
                    Picker("Starts on", selection: anchorWeekday) {
                        ForEach(PlanDay.order, id: \.self) { Text(PlanDay.names[$0] ?? $0).tag($0) }
                    }
                } else if plan.span == "month" {
                    Stepper("Starts on day \(anchorDay.wrappedValue)", value: anchorDay, in: 1...31)
                } else {
                    Stepper("\(plan.spanDays ?? 7) days", value: Binding(
                        get: { plan.spanDays ?? 7 }, set: { plan.spanDays = $0 }), in: 1...366)
                }
                Stepper("Each use fills \(plan.repeatCount) \(plan.span == "month" ? "month" : "period")\(plan.repeatCount == 1 ? "" : "s")",
                        value: $plan.repeatCount, in: 1...52)
            }
            Section("Items") {
                ForEach(plan.items) { it in
                    Button { editingItem = it } label: {
                        HStack {
                            Text(it.day.label).frame(width: 90, alignment: .leading)
                            Text(it.start ?? "all day").foregroundColor(.secondary)
                            Text(it.title)
                        }
                    }
                }
                .onDelete { plan.items.remove(atOffsets: $0) }
                Button("Add item") {
                    editingItem = PlanItem(day: plan.span == "week" ? .weekday("sun") : .number(plan.span == "days" ? 0 : 1),
                                           start: "09:00", minutes: 60, title: "")
                }
            }
            Section {
                if plan.currentUse != nil {
                    Toggle("Also change the current \(plan.span == "month" ? "month" : "week")", isOn: $alsoCurrent)
                }
                Button("Save") { Task { await save() } }.disabled(plan.name.isEmpty)
                if plan.id != nil {
                    Button("Copy as JSON") { copyJSON() }
                }
            }
            if plan.id != nil {
                Section("Put it on the calendar") {
                    DatePicker("From", selection: $start, displayedComponents: .date)
                    Button("Preview") { Task { preview = await api.previewPlan(plan.id!, start: day(start)) } }
                    if let preview {
                        Text("Starts \(preview.starts)").font(.caption)
                        ForEach(preview.items, id: \.self) { r in
                            VStack(alignment: .leading) {
                                Text("\(r.date) \(r.start.isEmpty ? "all day" : "\(r.start)–\(r.end)")  \(r.title)")
                                    .font(.footnote)
                                if !r.clashes.isEmpty {
                                    Text("overlaps: \(r.clashes.joined(separator: ", "))")
                                        .font(.caption).foregroundColor(.orange)
                                }
                            }
                        }
                        ForEach(preview.skipped, id: \.self) { Text("skipped: \($0)").font(.caption) }
                        Button("Apply") { Task { await apply() } }
                    }
                }
                if !uses.isEmpty {
                    Section("Applied") {
                        ForEach(uses) { u in Text("From \(u.startDate) · \(u.events) events") }
                            .onDelete { idx in
                                let gone = idx.map { uses[$0].id }
                                Task { for id in gone { await api.removePlanApplication(id) }; await loadUses() }
                            }
                    }
                }
            }
        }
        .navigationTitle(plan.name.isEmpty ? "New plan" : plan.name)
        .sheet(item: $editingItem) { it in
            PlanItemEditor(item: it, span: plan.span) { saved in
                if let i = plan.items.firstIndex(where: { $0.id == saved.id }) { plan.items[i] = saved }
                else { plan.items.append(saved) }
            }
        }
        .alert("Plans", isPresented: .constant(message != nil), presenting: message) { _ in
            Button("OK") { message = nil }
        } message: { Text($0) }
        .task { await refresh(); await loadUses() }
    }

    private var anchorWeekday: Binding<String> {
        Binding(get: { if case .weekday(let w)? = plan.anchor { return w }; return "sun" },
                set: { plan.anchor = .weekday($0) })
    }

    private var anchorDay: Binding<Int> {
        Binding(get: { if case .number(let n)? = plan.anchor { return n }; return 1 },
                set: { plan.anchor = .number($0) })
    }

    private func day(_ d: Date) -> String { DateFormatter.isoDay.string(from: d) }

    private func refresh() async {
        if let id = plan.id, let fresh = await api.plan(id) { plan = fresh }
    }

    private func loadUses() async {
        guard let id = plan.id else { return }
        uses = await api.planApplications().filter { $0.planId == id }
    }

    private func save() async {
        switch await api.savePlan(plan.json, id: plan.id, alsoCurrent: alsoCurrent) {
        case .success(let p): plan.id = p.id; alsoCurrent = false; await refresh(); await onChanged()
        case .failure(let r): message = "Not saved: \(r.reason)"
        }
    }

    private func apply() async {
        guard let id = plan.id else { return }
        if let n = await api.applyPlan(id, start: day(start)) {
            message = "Added \(n) events."
            preview = nil
            await loadUses()
        } else {
            message = "Not applied: \(Hub.The) needs to be reachable."
        }
    }

    private func copyJSON() {
        if let data = try? JSONSerialization.data(withJSONObject: plan.json, options: [.prettyPrinted, .sortedKeys]),
           let text = String(data: data, encoding: .utf8) {
            UIPasteboard.general.string = text
            message = "Copied the plan as JSON."
        }
    }
}

/// One item: its day, time and words.
struct PlanItemEditor: View {
    @Environment(\.dismiss) private var dismiss
    @State var item: PlanItem
    let span: String
    var onDone: (PlanItem) -> Void
    @State private var allDay = false

    var body: some View {
        NavigationStack {
            Form {
                if span == "week" {
                    Picker("Day", selection: Binding(
                        get: { if case .weekday(let w) = item.day { return w }; return "sun" },
                        set: { item.day = .weekday($0) })) {
                        ForEach(PlanDay.order, id: \.self) { Text(PlanDay.names[$0] ?? $0).tag($0) }
                    }
                } else {
                    Stepper("\(span == "month" ? "Day of the month" : "Day") \(number)",
                            value: Binding(get: { number }, set: { item.day = .number($0) }),
                            in: span == "month" ? 1...31 : 0...365)
                }
                Toggle("All day", isOn: $allDay)
                if !allDay {
                    DatePicker("Starts", selection: EventClock.time(Binding(
                        get: { item.start ?? "09:00" }, set: { item.start = $0 })), displayedComponents: .hourAndMinute)
                    DatePicker("Ends", selection: EventClock.time(Binding(
                        get: { item.end ?? "10:00" }, set: { item.end = $0; item.minutes = nil })),
                               displayedComponents: .hourAndMinute)
                }
                TextField("Title", text: $item.title)
                TextField("Category", text: $item.category)
                TextField("Place", text: $item.location)
                Toggle("Also a to-do that day", isOn: $item.alsoTodo)
            }
            .navigationTitle("Item")
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") {
                        if allDay { item.start = nil; item.end = nil; item.minutes = nil }
                        onDone(item)
                        dismiss()
                    }.disabled(item.title.isEmpty)
                }
            }
            .onAppear { allDay = item.start == nil }
        }
    }

    private var number: Int { if case .number(let n) = item.day { return n }; return 1 }
}
