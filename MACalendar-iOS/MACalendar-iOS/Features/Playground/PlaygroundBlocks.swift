import Charts
import PhotosUI
import QuickLook
import SwiftUI
import UniformTypeIdentifiers

// The building blocks a tab description may name, drawn natively (T9c). ONE
// registry: a block is one view and one line in `PlayBlocks.registry`, and
// the tab view never learns a block's name. A name with no entry is a small
// note, never a crash (T9d). The Mac's twin is calendar_ui/playground/blocks.py.
//
// Every text from a description or a record is UNTRUSTED and is shown with
// `Text(verbatim:)`, so it is never read as markdown or a localisation key.

/// What a block may use: its own description, what the server resolved for
/// it, the tab's fields, and ONE way to act.
struct PlayBlockContext {
    let block: PlayValue
    let data: PlayValue
    let fields: [PlayValue]
    let act: (_ action: String, _ values: [String: Any], _ rowId: String?) -> Void
    /// For a block that draws the server's answer (a preview); nil when refused.
    var ask: (_ action: String, _ values: [String: Any], _ rowId: String?, _ reload: Bool) async -> PlayValue? = {
        _, _, _, _ in nil
    }

    /// The same door for ANOTHER record set of the tab (a grid editing its
    /// rows): the set, then as `ask`. Nil answer when refused or not wired.
    var askIn: (_ set: String, _ action: String, _ values: [String: Any], _ rowId: String?) async -> PlayValue? = {
        _, _, _, _ in nil
    }
    /// A record set's fields ("" = the tab's own).
    var fieldsOf: (_ set: String) -> [PlayValue] = { _ in [] }
    /// the tab's name (a reading's plan has a route of its own)
    var tab: String = ""

    func field(_ key: String) -> PlayValue? { fields.first { $0["key"].string == key } }
}

enum PlayBlocks {
    /// A number with the tab's currency code after it, when it has one (the Mac's `blocks.money`).
    static func money(_ text: String, _ currency: String) -> String {
        currency.isEmpty || text.isEmpty ? text : text + " " + currency
    }

    static let registry: [String: (PlayBlockContext) -> AnyView] = [
        "heading": { AnyView(PlayHeading(ctx: $0)) },
        "text": { AnyView(PlayText(ctx: $0)) },
        "stat": { AnyView(PlayStat(ctx: $0)) },
        "form": { AnyView(PlayForm(ctx: $0)) },
        "create": { AnyView(PlayCreate(ctx: $0)) },
        "photo_sources": { AnyView(PlayPhotoSources(ctx: $0)) },
        "face_search": { AnyView(PlayFaceSearch(ctx: $0)) },
        "photo_search": { AnyView(PlayPhotoSearch(ctx: $0)) },
        "who_is_this": { AnyView(PlayWhoIsThis(ctx: $0)) },
        "segments": { AnyView(EmptyView().id($0.block["id"].string)) },   // drawn by PlaygroundTabView
        "button": { AnyView(PlayButton(ctx: $0)) },
        "list": { AnyView(PlayList(ctx: $0)) },
        "text_pair": { AnyView(PlayTextPair(ctx: $0)) },
        "day_marks": { AnyView(PlayDayMarks(ctx: $0)) },
        "table": { AnyView(PlayTable(ctx: $0)) },
        "cards": { AnyView(PlayCards(ctx: $0)) },
        "apply": { AnyView(PlayApply(ctx: $0)) },
        "list_editor": { AnyView(PlayListEditor(ctx: $0)) },
        "query_table": { AnyView(PlayQueryTable(ctx: $0)) },
        "period_grid": { AnyView(PlayPeriodGrid(ctx: $0)) },
        "time_chart": { AnyView(PlayTimeChart(ctx: $0)) },
        "flags": { AnyView(PlayFlags(ctx: $0)) },
        "pick_queue": { AnyView(PlayPickQueue(ctx: $0)) },
        "session_totals": { AnyView(PlaySessionTotals(ctx: $0)) },
        "tick_size": { AnyView(PlayTickSize(ctx: $0)) },
        "daily_line": { AnyView(PlayDailyLine(ctx: $0)) },
        "chat": { AnyView(PlayChat(ctx: $0)) },
    ]

    @ViewBuilder
    static func view(_ ctx: PlayBlockContext) -> some View {
        if let make = registry[ctx.block["type"].string] {
            make(ctx)
        } else {
            // the type is not echoed: it came from a description
            Text("This tab has a part this version of the app can't show.")
                .font(.caption).foregroundColor(.secondary)
                .accessibilityIdentifier("pg-unknown")
        }
    }
}

struct PlayHeading: View {
    let ctx: PlayBlockContext
    var body: some View {
        if ctx.block["sub"].bool {        // inside a section: smaller, it does not end the fold
            Text(verbatim: ctx.block["text"].string).font(.headline).foregroundColor(.secondary)
        } else {
            Text(verbatim: ctx.block["text"].string).font(.title2.bold())
        }
    }
}

struct PlayText: View {
    let ctx: PlayBlockContext
    var body: some View { Text(verbatim: ctx.block["text"].string) }
}

struct PlayStat: View {
    let ctx: PlayBlockContext
    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(verbatim: PlayBlocks.money(ctx.data["value"].isNull ? "0" : ctx.data["value"].string,
                                            ctx.data["currency"].string))
                .font(.title.bold()).monospacedDigit()
            Text(verbatim: ctx.block["label"].string).font(.footnote).foregroundColor(.secondary)
        }
    }
}

/// A few labelled choices as chips, one tapped (the first when none is).
struct PlayChoiceChips: View {
    let label: String
    let field: PlayValue
    @Binding var value: String

    var body: some View {
        let choices = field["choices"].array.map(\.string)
        VStack(alignment: .leading, spacing: 6) {
            Text(verbatim: label).font(.subheadline).foregroundColor(.secondary)
            HStack(spacing: 6) {
                ForEach(choices, id: \.self) { c in
                    let on = (value.isEmpty ? choices.first : value) == c
                    Button { value = c } label: {
                        Text(verbatim: field["choice_labels"][c].string.isEmpty ? c : field["choice_labels"][c].string)
                            .font(.subheadline)
                            .padding(.horizontal, 12).padding(.vertical, 6)
                            .foregroundColor(on ? Theme.onAccent : .primary)
                            .background(Capsule().fill(on ? Color.accentColor : Color.secondary.opacity(0.15)))
                    }
                    .buttonStyle(.plain)
                }
            }
        }
        .onAppear { if value.isEmpty, let first = choices.first { value = first } }
    }
}

/// When a task is due: quick picks, or Pick a day... with a calendar.
struct PlayDueInput: View {
    let label: String
    let field: PlayValue
    @Binding var value: String
    @State private var picking = false
    @State private var day = Date()

    private static let iso: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX"); f.dateFormat = "yyyy-MM-dd"
        return f
    }()

    var body: some View {
        let choices = field["choices"].array.map(\.string)
        VStack(alignment: .leading, spacing: 6) {
            Text(verbatim: label).font(.subheadline).foregroundColor(.secondary)
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 6) {
                    ForEach(choices + ["date"], id: \.self) { c in
                        let on = c == "date" ? picking : (!picking && (value.isEmpty ? "none" : value) == c)
                        Button {
                            if c == "date" { picking = true; value = Self.iso.string(from: day) }
                            else { picking = false; value = c == "none" ? "" : c }
                        } label: {
                            Text(verbatim: c == "date" ? "Pick a day…"
                                 : (field["choice_labels"][c].string.isEmpty ? c : field["choice_labels"][c].string))
                                .font(.subheadline)
                                .padding(.horizontal, 12).padding(.vertical, 6)
                                .foregroundColor(on ? Theme.onAccent : .primary)
                                .background(Capsule().fill(on ? Color.accentColor : Color.secondary.opacity(0.15)))
                        }
                        .buttonStyle(.plain)
                    }
                }
            }
            if picking {
                DatePicker("Day", selection: Binding(get: { day }, set: { day = $0; value = Self.iso.string(from: $0) }),
                           displayedComponents: .date)
                    .datePickerStyle(.compact)
            }
        }
    }
}

/// A day, a time or both, picked as the system's pills ("Dec 17, 2026" and
/// "14:05") rather than typed (Gil, 2026-12-17: the typed "2026-12-17 14:05"
/// looked ugly, and a typo was a refused save). The value stays the text the
/// server reads: "yyyy-MM-dd", "HH:mm" or "yyyy-MM-dd HH:mm". Empty stays
/// empty (the server's own default, e.g. "now") until "Set" is tapped.
struct PlayWhenInput: View {
    let label: String
    let kind: String
    @Binding var value: String

    private var format: String {
        kind == "date" ? "yyyy-MM-dd" : kind == "time" ? "HH:mm" : "yyyy-MM-dd HH:mm"
    }

    private var formatter: DateFormatter {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = format
        return f
    }

    private var components: DatePickerComponents {
        kind == "date" ? .date : kind == "time" ? .hourAndMinute : [.date, .hourAndMinute]
    }

    private var picked: Binding<Date> {
        Binding(get: { formatter.date(from: value.replacingOccurrences(of: "T", with: " ")
                                          .trimmingCharacters(in: .whitespaces)) ?? Date() },
                set: { value = formatter.string(from: $0) })
    }

    var body: some View {
        HStack {
            Text(verbatim: label).foregroundColor(.secondary)
            Spacer()
            if value.isEmpty {
                Button { value = formatter.string(from: Date()) } label: {
                    Text("Set").font(.subheadline)
                        .padding(.horizontal, 12).padding(.vertical, 6)
                        .background(Capsule().fill(Color.secondary.opacity(0.15)))
                }
                .buttonStyle(.plain)
            } else {
                DatePicker(label, selection: picked, displayedComponents: components)
                    .datePickerStyle(.compact)
                    .labelsHidden()
                Button { value = "" } label: { Image(systemName: "xmark.circle.fill").foregroundColor(.secondary) }
                    .buttonStyle(.plain)
                    .accessibilityLabel(Text("Clear \(label)"))
            }
        }
    }
}

/// Tags: the person's own to tap (several), and a new one typed.
struct PlayTagsInput: View {
    let label: String
    let options: [String]
    @Binding var value: String
    @State private var typed = ""

    private var picked: [String] { value.split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces) } }

    private func set(_ list: [String]) { value = list.filter { !$0.isEmpty }.joined(separator: ",") }

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(verbatim: label).font(.subheadline).foregroundColor(.secondary)
            if !options.isEmpty {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 6) {
                        ForEach(options, id: \.self) { t in
                            let on = picked.contains(t)
                            Button { set(on ? picked.filter { $0 != t } : picked + [t]) } label: {
                                Text(verbatim: "#" + t).font(.subheadline)
                                    .padding(.horizontal, 10).padding(.vertical, 6)
                                    .foregroundColor(on ? Theme.onAccent : .primary)
                                    .background(Capsule().fill(on ? Color.accentColor : Color.secondary.opacity(0.15)))
                            }
                            .buttonStyle(.plain)
                        }
                    }
                }
            }
            TextField("A new tag", text: $typed)
                .textInputAutocapitalization(.never)
                .onSubmit {
                    let t = typed.trimmingCharacters(in: .whitespaces).trimmingCharacters(in: CharacterSet(charactersIn: "#"))
                    if !t.isEmpty, !picked.contains(t) { set(picked + [t]) }
                    typed = ""
                }
            let extra = picked.filter { !options.contains($0) }
            if !extra.isEmpty {
                Text(verbatim: extra.map { "#" + $0 }.joined(separator: " ")).font(.caption).foregroundColor(.secondary)
            }
        }
    }
}

/// A colour: classic swatches, or any shade from the system picker. Its value
/// is #rrggbb ("" when none is chosen). The Mac's `blocks.ColourInput`.
struct PlayColourInput: View {
    let label: String
    let presets: PlayValue
    @Binding var value: String

    /// the swatches when the server sends none (spec.NEW_COLOURS)
    static let classic: [(String, String)] = [
        ("blue", "#1a6fc4"), ("green", "#2e7d32"), ("orange", "#ef6c00"), ("red", "#c62828"),
        ("purple", "#6a1b9a"), ("teal", "#00897b"), ("pink", "#d81b60"), ("yellow", "#f9a825"),
        ("brown", "#6d4c41"), ("grey", "#616161")]

    private var swatches: [(String, String)] {
        let sent = presets.object.map { ($0.key, $0.value.string) }
        guard !sent.isEmpty else { return Self.classic }
        let order = Self.classic.map(\.0)
        return sent.sorted { (order.firstIndex(of: $0.0) ?? 99) < (order.firstIndex(of: $1.0) ?? 99) }
    }

    /// any shade, through the system picker, kept as #rrggbb
    private var picked: Binding<Color> {
        Binding(get: { PlayFormat.colour(value) ?? .blue }, set: { c in
            var r: CGFloat = 0, g: CGFloat = 0, b: CGFloat = 0, a: CGFloat = 0
            UIColor(c).getRed(&r, green: &g, blue: &b, alpha: &a)
            value = String(format: "#%02x%02x%02x", Int(round(r * 255)), Int(round(g * 255)), Int(round(b * 255)))
        })
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(verbatim: label)
            HStack(spacing: 8) {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 8) {
                        ForEach(swatches, id: \.0) { name, hex in
                            let on = value.lowercased() == hex.lowercased()
                            Button { value = hex } label: {
                                Circle().fill(PlayFormat.colour(hex) ?? .gray)
                                    .frame(width: 28, height: 28)
                                    .overlay(Circle().stroke(Color.primary, lineWidth: on ? 3 : 0).padding(-3))
                            }
                            .buttonStyle(.plain)
                            .accessibilityLabel(name.capitalized + (on ? ", chosen" : ""))
                        }
                    }
                    .padding(4)
                }
                // any other shade
                ColorPicker("Custom", selection: picked, supportsOpacity: false)
                    .labelsHidden()
                    .accessibilityLabel("Custom colour")
            }
        }
    }
}

/// One input for a field of the tab, by its type.
struct PlayFieldInput: View {
    let field: PlayValue
    @Binding var value: String
    @Binding var flag: Bool

    var body: some View {
        let label = field["label"].string.isEmpty ? field["key"].string : field["label"].string
        switch field["type"].string {
        case "due":
            PlayDueInput(label: label, field: field, value: $value)
        case "tags":
            PlayTagsInput(label: label, options: field["options"].array.map(\.string), value: $value)
        case "choice" where !field["choice_labels"].isNull && field["choices"].array.count <= 5:
            // a few labelled choices: tapped, not picked from a list
            PlayChoiceChips(label: label, field: field, value: $value)
        case "colour":
            PlayColourInput(label: label, presets: field["presets"], value: $value)
        case "bool":
            Toggle(isOn: $flag) { Text(verbatim: label) }
        case "pick":                                         // an item of an app source, by its title
            Picker(selection: $value) {
                Text("—").tag("")
                ForEach(field["options"].array, id: \.self) { o in Text(verbatim: o["title"].string).tag(o["id"].string) }
            } label: { Text(verbatim: label) }
        case "choice":
            // its name beside it: a menu picker outside a Form shows only the choice, so an
            // empty one read "—" with nothing saying what it was for (Gil's screenshot, 2026-12-08)
            HStack {
                Text(verbatim: label).foregroundColor(.secondary)
                Spacer()
                Picker(selection: $value) {
                    Text("Choose").tag("")
                    ForEach(field["choices"].array.map(\.string), id: \.self) { c in
                        let shown = field["choice_labels"][c].string
                        Text(verbatim: shown.isEmpty ? c : shown).tag(c)
                    }
                } label: { Text(verbatim: label) }
                .pickerStyle(.menu)
                .accessibilityLabel(Text(verbatim: label))
            }
        case "number":
            TextField(label, text: $value).keyboardType(.decimalPad)
        case "date", "time", "datetime":
            PlayWhenInput(label: label, kind: field["type"].string, value: $value)
        case "list":
            TextField(label, text: $value)
        default:
            TextField(label, text: $value)
        }
    }
}

/// Inputs for some fields, and their values in the shape a record takes. An
/// empty text is left out, so the server's rule (required or not) decides.
struct PlayFieldValues {
    var text: [String: String] = [:]
    var flags: [String: Bool] = [:]

    func values(for fields: [PlayValue]) -> [String: Any] {
        var out: [String: Any] = [:]
        for f in fields {
            let k = f["key"].string
            if f["type"].string == "bool" { out[k] = flags[k] ?? false }
            else if let t = text[k]?.trimmingCharacters(in: .whitespaces), !t.isEmpty { out[k] = t }
        }
        return out
    }
}

struct PlayForm: View {
    let ctx: PlayBlockContext
    @State private var input = PlayFieldValues()
    /// the daily lines' picked genres, by "<tab>/<block>" (PlayDailyLine writes it)
    @AppStorage("dailyLineGroups") private var savedGroups = "{}"

    /// A form that follows a daily line starts on (and keeps to) the genre picked there (Gil's pick N2a).
    private func followGenre() {
        let field = ctx.data["follow_field"].string
        guard !field.isEmpty else { return }
        let all = ((try? JSONSerialization.jsonObject(with: Data(savedGroups.utf8))) as? [String: String]) ?? [:]
        input.text[field] = all[ctx.tab + "/" + ctx.data["follow_block"].string] ?? ""
    }

    private var formFields: [PlayValue] {
        let action = ctx.block["action"].string
        let inputs = ctx.data["inputs"].array.filter { !$0["key"].string.isEmpty }
        if !inputs.isEmpty { return inputs }                // an app's own item: the inputs the server sent
        if !action.isEmpty && action != "rows.add" {        // an older answer: a title
            return [.obj(["key": .str("title"), "label": .str("Title"), "type": .str("text")])]
        }
        let named = ctx.block["fields"].array.map(\.string)
        return named.isEmpty ? ctx.fields : named.compactMap { ctx.field($0) }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            ForEach(formFields, id: \.self) { f in
                let k = f["key"].string
                PlayFieldInput(field: f, value: Binding(get: { input.text[k] ?? "" }, set: { input.text[k] = $0 }),
                               flag: Binding(get: { input.flags[k] ?? false }, set: { input.flags[k] = $0 }))
                    .textFieldStyle(.roundedBorder)
            }
            Button {
                let action = ctx.block["action"].string.isEmpty ? "rows.add" : ctx.block["action"].string
                ctx.act(action, input.values(for: formFields), nil)
                input = PlayFieldValues()
                followGenre()
            } label: {
                Text(verbatim: ctx.block["submit"].string.isEmpty ? "Add" : ctx.block["submit"].string)
            }
            .accentProminent()
            .accessibilityIdentifier("pg-submit")
            .padding(.top, 8)
        }
        .padding(.bottom, 16)
        .onAppear { followGenre() }
        .onChange(of: savedGroups) { _ in followGenre() }
    }
}

struct PlayButton: View {
    let ctx: PlayBlockContext
    /// one that takes something away waits for its Yes (the Mac's `Button._press`)
    @State private var asking = false
    static let askFirst: [String: String] = [
        "todo.clear_synced": "Remove the tasks the calendar sync added? Tasks you typed stay.",
        "ranker.new": "Start a new search? This table and its numbers are kept in Past searches; saved rankings stay."]

    private func run() {
        ctx.act(ctx.block["action"].string, ctx.block["values"].object.mapValues(\.any), nil)
    }

    var body: some View {
        Button {
            if Self.askFirst[ctx.block["action"].string] != nil { asking = true } else { run() }
        } label: { Text(verbatim: ctx.block["label"].string) }
        .buttonStyle(.bordered)
        .confirmationDialog(Self.askFirst[ctx.block["action"].string] ?? "", isPresented: $asking,
                            titleVisibility: .visible) {
            Button(ctx.block["action"].string == "ranker.new" ? "Start over" : "Remove", role: .destructive) { run() }
            Button("No", role: .cancel) {}
        }
    }
}

/// A source's items, one row each; a tab's own record shows the fields the
/// block names, the app's sources their title (and time).
/// A list's search, filter and top k: the computer's `playground/listquery.py`,
/// rule for rule (tests/unit/test_list_query.py holds the rules).
enum PlayListQuery {
    static func words(_ text: String) -> [String] {
        text.lowercased().split(whereSeparator: { $0.isWhitespace }).map(String.init)
    }

    private static func tokens(_ text: String) -> [String] {
        text.lowercased().components(separatedBy: CharacterSet.alphanumerics
            .union(CharacterSet(charactersIn: "'_")).inverted).filter { !$0.isEmpty }
    }

    /// (the rows to show, how many matched before `top`), rows as (shown text, the row).
    static func run(_ rows: [(String, PlayValue)], q: String, field: String, value: String,
                    top: Int) -> ([(String, PlayValue)], Int) {
        let want = words(q)
        var kept: [(score: Int, lead: Bool, i: Int, row: (String, PlayValue))] = []
        for (i, row) in rows.enumerated() {
            if !field.isEmpty && !value.isEmpty && row.1["data"][field].string != value { continue }
            let low = row.0.lowercased()
            if !want.isEmpty && !want.allSatisfy({ low.contains($0) }) { continue }
            let tw = tokens(low)
            let score = want.reduce(0) { n, w in n + (tw.contains(w) ? 2 : tw.contains { $0.hasPrefix(w) } ? 1 : 0) }
            let lead = !want.isEmpty && low.hasPrefix(want.joined(separator: " "))
            kept.append((score, lead, i, row))
        }
        kept.sort { a, b in
            a.score != b.score ? a.score > b.score : a.lead != b.lead ? a.lead : a.i < b.i
        }
        let out = kept.map { $0.row }
        return (top > 0 ? Array(out.prefix(top)) : out, out.count)
    }
}

struct PlayList: View {
    let ctx: PlayBlockContext
    @State private var editing: PlayValue?
    @State private var query = ""
    @State private var picked = ""
    @State private var k: Int?
    @State private var showAll = false
    @State private var deleting: PlayValue?

    private var source: String { ctx.block["source"].string.isEmpty ? "rows" : ctx.block["source"].string }
    private var actions: [String] { ctx.block["actions"].array.map(\.string) }

    private func text(_ item: PlayValue) -> String {
        switch source {
        case "rows":
            let show = ctx.block["show"].array.map(\.string)
            let keys = show.isEmpty ? ctx.fields.map { $0["key"].string } : show
            let parts = keys.compactMap { k -> String? in
                let v = item["data"][k]
                if case .boolean(let b) = v { return b ? (ctx.field(k)?["label"].string ?? k) : nil }
                return v.string.isEmpty ? nil : v.string
            }
            return parts.isEmpty ? "(empty)" : parts.joined(separator: " · ")
        case "events_today":
            let t = item["start_time"].string
            return (t.count >= 16 ? String(t.dropFirst(11).prefix(5)) + "  " : "") + item["title"].string
        default:
            return item["title"].string
        }
    }

    private var filterKey: String { ctx.block["filter"].string }
    private var topStart: Int { Int(ctx.block["top"].number ?? 0) }
    private var querying: Bool { ctx.block["search"].bool || !filterKey.isEmpty || topStart > 0 }

    var body: some View {
        let all = ctx.data["items"].array
        let ran = PlayListQuery.run(all.map { (text($0), $0) }, q: query, field: filterKey, value: picked,
                                    top: topStart > 0 && !showAll ? (k ?? topStart) : 0)
        let items = querying ? ran.0.map { $0.1 } : all
        VStack(alignment: .leading, spacing: 6) {
            if all.isEmpty {
                Text("Nothing here yet.").foregroundColor(.secondary)
            } else if querying {
                if ctx.block["search"].bool {
                    TextField("Search", text: $query)
                        .textFieldStyle(.roundedBorder)
                        .accessibilityIdentifier("pg-list-search")
                }
                // the genre on a row of its own, never wrapped; Show and All on the next. In one row on a
                // phone, "All genres" wrapped to "All / gen- / res" over the count (Gil, 2026-12-08)
                if !filterKey.isEmpty {
                    HStack {
                        Picker("Filter", selection: $picked) {
                            Text(verbatim: "All \((ctx.field(filterKey)?["label"].string ?? filterKey).lowercased())s").tag("")
                            ForEach((ctx.field(filterKey)?["choices"].array ?? []).map(\.string), id: \.self) {
                                Text(verbatim: $0).tag($0)
                            }
                        }
                        .pickerStyle(.menu)
                        .fixedSize()
                        .accessibilityIdentifier("pg-list-filter")
                        Spacer()
                    }
                }
                if topStart > 0 {
                    HStack(spacing: 10) {
                        // a number typed (the top k) or every line (Gil, 2026-12-08)
                        Text("Show").font(.subheadline)
                        PlayCountField(value: Binding(get: { k ?? topStart }, set: { k = $0 }),
                                       range: 1...max(1, Int(ctx.block["limit"].number ?? 500)))
                            .disabled(showAll)
                            .opacity(showAll ? 0.4 : 1)
                            .accessibilityIdentifier("pg-list-top")
                        Toggle("All", isOn: $showAll)
                            .toggleStyle(.button)
                            .font(.subheadline)
                            .fixedSize()
                            .accessibilityIdentifier("pg-list-all")
                        Spacer()
                    }
                }
                Text(verbatim: items.isEmpty ? "Nothing matches."
                     : items.count < ran.1 || ran.1 < all.count
                        ? "Showing \(items.count) of \(ran.1)" + (ran.1 < all.count ? " (of \(all.count) in all)" : "")
                        : "\(all.count) in all")
                    .font(.caption).foregroundColor(.secondary)
                    .accessibilityIdentifier("pg-list-count")
            }
            ForEach(Array(items.enumerated()), id: \.offset) { _, item in
                let rid = item["id"].string
                HStack {
                    if source == "todos" && actions.contains("todo.toggle") {
                        Button { ctx.act("todo.toggle", [:], rid) } label: {
                            Image(systemName: item["completed"].bool ? "checkmark.circle.fill" : "circle")
                                .modifier(TickSized(base: 20))
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("pg-toggle")
                    }
                    Text(verbatim: text(item))
                    Spacer()
                    // a record added offline has no id until the Mac answers
                    if source == "rows" && !rid.isEmpty {
                        if actions.contains("rows.update") {
                            Button { editing = item } label: { Image(systemName: "pencil") }
                                .buttonStyle(.plain).accessibilityIdentifier("pg-edit")
                        }
                        if actions.contains("rows.delete") {
                            Button { deleting = item } label: { Image(systemName: "trash") }
                                .buttonStyle(.plain).foregroundColor(.red).accessibilityIdentifier("pg-delete")
                        }
                    }
                }
            }
        }
        // a delete asks first, as every delete does (Gil's pick N1a)
        .confirmationDialog("Delete \u{201C}\(deleting.map(text) ?? "")\u{201D}?",
                            isPresented: Binding(get: { deleting != nil }, set: { if !$0 { deleting = nil } }),
                            titleVisibility: .visible) {
            Button("Delete", role: .destructive) {
                if let d = deleting { ctx.act("rows.delete", [:], d["id"].string) }
                deleting = nil
            }
        }
        .sheet(item: Binding(get: { editing.map { PlayEditing(item: $0) } }, set: { editing = $0?.item })) { e in
            PlayEditSheet(ctx: ctx, item: e.item)
        }
    }
}

/// A card's options sorted by what they are for (Money, History, Manage...),
/// each with a sentence saying what it does: the More (or ⋯) of a card.
struct PlayOptionsSheet: View {
    let title: String
    let groups: [(String, [(PlayCards.CardButton, String)])]
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        StackNavigation {
            List {
                ForEach(Array(groups.enumerated()), id: \.offset) { _, g in
                    Section(g.0) {
                        ForEach(Array(g.1.enumerated()), id: \.offset) { _, pair in
                            Button {
                                dismiss()
                                // after the sheet is gone: an option may open a sheet of its own
                                DispatchQueue.main.asyncAfter(deadline: .now() + 0.45) { pair.0.run() }
                            } label: {
                                VStack(alignment: .leading, spacing: 3) {
                                    Text(verbatim: pair.0.label)
                                        .foregroundColor(pair.0.key.hasSuffix(".delete") ? .red : .primary)
                                    if !pair.1.isEmpty {
                                        Text(verbatim: pair.1).font(.footnote).foregroundColor(.secondary)
                                    }
                                }
                                .padding(.vertical, 2)
                            }
                            .accessibilityIdentifier(pair.0.id)
                        }
                    }
                }
            }
            .navigationTitle(Text(verbatim: title))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Close") { dismiss() } } }
        }
        .presentationDetents([.medium, .large])
    }
}

struct PlayEditing: Identifiable {
    let item: PlayValue
    var id: String { item["id"].string }
}

/// A record's values, to change (rows.update). A cleared value is sent as
/// null, so clearing sticks.
struct PlayEditSheet: View {
    let ctx: PlayBlockContext
    let item: PlayValue
    /// an app item's settings (a card's Edit): its fields and save action,
    /// starting from `item["settings"]`; only what is set is sent
    var settings: PlayValue? = nil
    @Environment(\.dismiss) private var dismiss
    @State private var input = PlayFieldValues()

    private var fields: [PlayValue] { settings.map { $0["fields"].array } ?? ctx.fields }
    private var start: PlayValue { settings == nil ? item["data"] : item["settings"] }

    var body: some View {
        StackNavigation {
            Form {
                ForEach(fields, id: \.self) { f in
                    let k = f["key"].string
                    PlayFieldInput(field: f, value: Binding(get: { input.text[k] ?? "" }, set: { input.text[k] = $0 }),
                                   flag: Binding(get: { input.flags[k] ?? false }, set: { input.flags[k] = $0 }))
                }
            }
            .navigationTitle("Edit")
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Save") {
                        var values = input.values(for: fields)
                        if let settings {
                            ctx.act(settings["save"].string, values, item["id"].string)
                        } else {
                            for f in fields where values[f["key"].string] == nil { values[f["key"].string] = NSNull() }
                            ctx.act("rows.update", values, item["id"].string)
                        }
                        dismiss()
                    }
                }
            }
        }
        .onAppear {
            for f in fields {
                let k = f["key"].string
                if f["type"].string == "bool" { input.flags[k] = start[k].bool }
                else { input.text[k] = start[k].string }
            }
        }
    }
}

/// Today's section: each record's two texts side by side.
struct PlayTextPair: View {
    let ctx: PlayBlockContext
    @ObservedObject private var library = LibraryStore.shared
    @State private var asking: PlayValue?
    @State private var adjusting = false
    /// the magnifier (top right): how big, on which language(s), which shown,
    /// and how laid out — this phone's choice
    @AppStorage("readingZoom") private var zoom = 1.0                   // 0.7 ... 4.0, continuous
    @AppStorage("readingZoomOn") private var zoomOn = "both"            // both | left | right
    @AppStorage("readingShow") private var show = "both"                // both | left | right
    @AppStorage("readingLayout") private var layout = "auto"            // auto | side | stack
    @Environment(\.horizontalSizeClass) private var widthClass

    static let names = ["en": "English", "he": "Hebrew", "ar": "Arabic", "fr": "French", "es": "Spanish", "de": "German"]
    private func name(_ code: String) -> String { Self.names[code] ?? code }
    /// the zoom a side's text is drawn at: the chosen zoom, or normal on the side it does not apply to
    private func scale(for key: String) -> CGFloat {
        let l = ctx.block["left"].string
        let on = zoomOn == "both" || (zoomOn == "left" && key == l) || (zoomOn == "right" && key != l)
        // a regular-width screen (an iPad, a phone on its side) reads from further away: 1.3x
        let room: CGFloat = widthClass == .regular ? 1.3 : 1.0
        return (on ? CGFloat(min(max(zoom, 0.7), 4.0)) : 1.0) * room
    }
    /// One above the other: asked for, or (automatic) once the text is large on a narrow screen
    private var stacked: Bool {
        guard show == "both" else { return false }
        if layout == "stack" { return true }
        if layout == "side" { return false }
        return zoom >= 1.5 || (widthClass == .compact && zoom >= 1.3)
    }

    @State private var planning = false

    /// The plan (a corpus reading): which books, from which chapter, from when.
    private var planButton: some View {
        Button { planning = true } label: { Image(systemName: "books.vertical").imageScale(.large) }
            .accessibilityLabel("Reading plan")
            .accessibilityIdentifier("pg-reading-plan")
            .sheet(isPresented: $planning) { PlayReadingPlanSheet(tab: ctx.tab, block: ctx.block["id"].string) }
    }

    private var sizeMenu: some View {
        Button { adjusting = true } label: {
            Image(systemName: "plus.magnifyingglass").imageScale(.large)
        }
        .accessibilityLabel("Text size and languages")
        .accessibilityIdentifier("pg-reading-size")
        .sheet(isPresented: $adjusting) { controls.presentationDetents([.height(380), .medium]) }
    }

    private var controls: some View {
        let l = ctx.block["left"].string, r = ctx.block["right"].string
        return StackNavigation {
            Form {
                Section("Text size") {
                    HStack {
                        Image(systemName: "textformat.size.smaller")
                        Slider(value: $zoom, in: 0.7...4.0)
                        Image(systemName: "textformat.size.larger")
                    }
                    let pt = UIFont.preferredFont(forTextStyle: .body).pointSize * CGFloat(zoom)
                        * (widthClass == .regular ? 1.3 : 1.0)
                    Text(verbatim: "\(Int((zoom * 100).rounded()))% · \(Int(pt.rounded())) pt")
                        .monospacedDigit().foregroundColor(.secondary)
                    Picker("Applies to", selection: $zoomOn) {
                        Text("Both").tag("both")
                        Text(verbatim: name(l)).tag("left")
                        Text(verbatim: name(r)).tag("right")
                    }
                    .pickerStyle(.segmented)
                    Button("Normal size") { zoom = 1.0 }
                }
                Section("Show") {
                    Picker("Show", selection: $show) {
                        Text("Both").tag("both")
                        Text(verbatim: name(l)).tag("left")
                        Text(verbatim: name(r)).tag("right")
                    }
                    .pickerStyle(.segmented)
                    if show == "both" {
                        Picker("Layout", selection: $layout) {
                            Text("Automatic").tag("auto")
                            Text("Side by side").tag("side")
                            Text("Above / below").tag("stack")
                        }
                        .pickerStyle(.segmented)
                    }
                }
            }
            .navigationTitle("Reading")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { adjusting = false } } }
        }
    }

    var body: some View {
        // Its works kept on this phone: today's reading drawn from them, so it
        // moves on without the hub (Settings ▸ Books on this phone).
        let data = library.today(block: ctx.block) ?? ctx.data
        let items = data["items"].array
        let first = Int(data["index"].number ?? 0)
        let total = Int(data["total"].number ?? 0)
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .firstTextBaseline) {
                Text(verbatim: !data["heading"].string.isEmpty ? data["heading"].string
                     : data["finished"].bool ? "Finished: all \(total) read."
                     : items.isEmpty ? "Nothing to read yet." : "\(first + 1)–\(first + items.count) of \(total)")
                    .font(.footnote).foregroundColor(.secondary)
                Spacer()
                if ctx.block["source"].string == "corpus" && !ctx.tab.isEmpty { planButton }
                sizeMenu
            }
            ForEach(Array(items.enumerated()), id: \.offset) { _, item in
                passage(item)
            }
        }
        // a passage held down: highlight part of it and ask Jude (Gil, 2026-12-02)
        .sheet(item: Binding(get: { asking.map { AskItem(value: $0) } }, set: { asking = $0?.value })) { a in
            AskJudeSheet(ref: Self.ref(a.value, block: ctx.block),
                         texts: [ctx.block["left"].string, ctx.block["right"].string].map { a.value["data"][$0].string })
        }
    }

    struct AskItem: Identifiable { let value: PlayValue; var id: String { value["id"].string } }

    /// Where a passage is from: "Mishneh Torah, Sheqel Dues 1:3".
    static func ref(_ item: PlayValue, block: PlayValue) -> String {
        let id = item["id"].string
        if let bar = id.firstIndex(of: "|") {
            return "\(id[..<bar]) \(id[id.index(after: bar)...])"
        }
        let work = block["work"].string
        return work.isEmpty ? id : "\(work) \(id)"
    }

    @ViewBuilder
    private func passage(_ item: PlayValue) -> some View {
        let l = ctx.block["left"].string, r = ctx.block["right"].string
        let keys = show == "left" ? [l] : show == "right" ? [r] : [l, r]
        let layoutBox = stacked ? AnyLayout(VStackLayout(alignment: .leading, spacing: 8))
                                : AnyLayout(HStackLayout(alignment: .top, spacing: 12))
        return layoutBox {
            ForEach(keys, id: \.self) { key in
                let text = item["data"][key].string
                // a right-to-left text sits on the right, as it is read
                let rtl = text.unicodeScalars.first { $0.properties.isAlphabetic }
                    .map { (0x0590...0x08FF).contains($0.value) } ?? false
                Text(verbatim: text)
                    .font(.system(size: UIFont.preferredFont(forTextStyle: .body).pointSize * scale(for: key)))
                    .multilineTextAlignment(rtl ? .trailing : .leading)
                    .fixedSize(horizontal: false, vertical: true)     // wraps: never runs into its neighbour
                    .frame(maxWidth: .infinity, alignment: rtl ? .trailing : .leading)
            }
        }
        .contentShape(Rectangle())
        .contextMenu {
            Button { asking = item } label: { Label("Ask Jude about this", systemImage: "books.vertical") }
        }
    }
}

/// A daily reading's plan (Gil, 2026-12-03): the books in order (the first is
/// read now), the chapter to carry on from, and when it starts; a new book is
/// found in the hub's library, an old one swiped away.
struct PlayReadingPlanSheet: View {
    let tab: String
    let block: String
    @EnvironmentObject var api: APIClient
    @Environment(\.dismiss) private var dismiss

    /// One book of the plan, read from a section to a section ("" = its start / its end).
    struct Part: Identifiable {
        let id = UUID()
        var work: String
        var he: String
        var first = ""
        var last = ""
        var sections: [String] = []
    }

    /// the plan as the reader builds it (Gil, 2026-12-05): books in any order, each
    /// opening to its From and To, a book more than once if wanted
    @State private var parts: [Part] = []
    @State private var open: Set<UUID> = []
    @State private var startChoice = "keep"          // keep | today | tomorrow | date
    @State private var startDay = Date()
    @State private var start = ""
    @State private var query = ""
    @State private var found: [PlayValue] = []
    @State private var note: String?

    private var path: String {
        let t = tab.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? tab
        let b = block.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? block
        return "/tabs/\(t)/reading/\(b)"
    }
    private static let iso: DateFormatter = {
        let f = DateFormatter(); f.locale = Locale(identifier: "en_US_POSIX"); f.dateFormat = "yyyy-MM-dd"; return f
    }()

    private func load() async {
        guard let data = try? await api.request(path), let v = try? JSONDecoder().decode(PlayValue.self, from: data)
        else { note = "\(Hub.the) isn't reachable, so the plan can't be read right now."; return }
        parts = v["parts"].array.map {
            Part(work: $0["work"].string, he: $0["he"].string, first: $0["first"].string,
                 last: $0["last"].string, sections: $0["sections"].array.map(\.string))
        }
        start = v["start"].string
    }

    /// A book at the end of the plan, read whole; its sections fetched for its From and To.
    private func add(_ w: PlayValue) {
        let name = w["name"].string
        guard !name.isEmpty else { return }
        var part = Part(work: name, he: w["he"].string)
        part.sections = parts.first { $0.work == name }?.sections ?? []
        parts.append(part)
        found = []; query = ""
        guard part.sections.isEmpty else { return }
        let id = part.id
        Task {
            let q = path + "/sections?work=" + (name.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? name)
            if let data = try? await api.request(q), let v = try? JSONDecoder().decode(PlayValue.self, from: data),
               let i = parts.firstIndex(where: { $0.id == id }) {
                parts[i].sections = v["sections"].array.map(\.string)
            }
        }
    }

    private func search() {
        let q = query.trimmingCharacters(in: .whitespaces)
        guard !q.isEmpty else { found = []; return }
        Task {
            let p = "/library?q=" + (q.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? q)
            if let data = try? await api.request(p), let v = try? JSONDecoder().decode(PlayValue.self, from: data) {
                found = Array(v["works"].array.prefix(15))
            }
        }
    }

    private func save() {
        var body: [String: Any] = ["parts": parts.map { ["work": $0.work, "first": $0.first, "last": $0.last] }]
        switch startChoice {
        // the hub reads these as the READING's day, which turns over at its hour, not midnight
        case "today", "tomorrow": body["start"] = startChoice
        case "date": body["start"] = Self.iso.string(from: startDay)
        default: break
        }
        Task {
            do {
                _ = try await api.request(path, method: "POST", body: body)
                await PlaygroundStore.shared.refreshView(tab, api: api)
                dismiss()
            } catch {
                note = (error as? APIError)?.serverSentence ?? "\(Hub.the) didn't take the plan. Try again when it is reachable."
            }
        }
    }

    /// "all of it", or "2 to 4"
    static func span(_ p: Part) -> String {
        p.first.isEmpty && p.last.isEmpty ? "all of it"
            : "\(p.first.isEmpty ? "start" : p.first) to \(p.last.isEmpty ? "end" : p.last)"
    }

    var body: some View {
        StackNavigation {
            Form {
                if let note { Text(verbatim: note).foregroundColor(.orange) }
                Section {
                    ForEach(Array(parts.enumerated()), id: \.element.id) { i, p in
                        DisclosureGroup(isExpanded: Binding(get: { open.contains(p.id) },
                                                            set: { if $0 { open.insert(p.id) } else { open.remove(p.id) } })) {
                            Picker("From", selection: $parts[i].first) {
                                Text("The start").tag("")
                                ForEach(p.sections, id: \.self) { Text(verbatim: $0).tag($0) }
                            }
                            .accessibilityIdentifier("plan-first-\(i)")
                            Picker("To", selection: $parts[i].last) {
                                Text("The end").tag("")
                                ForEach(p.sections, id: \.self) { Text(verbatim: $0).tag($0) }
                            }
                            .accessibilityIdentifier("plan-last-\(i)")
                        } label: {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(verbatim: "\(i + 1). \(p.work)").fontWeight(i == 0 ? .semibold : .regular)
                                if !p.he.isEmpty { Text(verbatim: p.he).font(.subheadline) }
                                Text(verbatim: Self.span(p) + (i == 0 ? " · reading now" : ""))
                                    .font(.caption).foregroundColor(.secondary)
                            }
                        }
                        .accessibilityIdentifier("plan-part-\(i)")
                    }
                    .onDelete { parts.remove(atOffsets: $0) }
                    .onMove { parts.move(fromOffsets: $0, toOffset: $1) }
                } header: { Text("Your plan, in order") } footer: {
                    Text("Tap a book to choose the sections it is read from and to. Swipe to remove one, Edit to drag them into any order; a book can come more than once. The first is read now, and each next one starts when the one before it ends.")
                }
                Section("Add a book") {
                    TextField("Search, e.g. Shekalim or שקלים", text: $query).onSubmit(search).submitLabel(.search)
                    ForEach(Array(found.enumerated()), id: \.offset) { _, w in
                        Button { add(w) } label: {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(verbatim: w["name"].string)
                                if !w["he"].string.isEmpty { Text(verbatim: w["he"].string).font(.subheadline) }
                                // where it sits: books with one name are different books
                                if !w["where"].string.isEmpty {
                                    Text(verbatim: w["where"].string).font(.caption).foregroundColor(.secondary)
                                }
                            }
                        }
                    }
                    NavigationLink {
                        LibraryFolderView(path: "", title: "Library") { w in add(w) }
                    } label: {
                        Label("Browse the library by section", systemImage: "books.vertical")
                    }
                    .accessibilityIdentifier("plan-browse-library")
                }
                Section {
                    Picker("Starting", selection: $startChoice) {
                        Text(start.isEmpty ? "As set" : "As set (\(start))").tag("keep")
                        Text("Today").tag("today")
                        Text("Tomorrow").tag("tomorrow")
                        Text("On a day…").tag("date")
                    }
                    if startChoice == "date" { DatePicker("Day", selection: $startDay, displayedComponents: .date) }
                } header: { Text("When") } footer: {
                    Text("The plan's first section is read on the start day; each day after, the next one.")
                }
            }
            .navigationTitle("Reading plan")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) { Button("Save", action: save).disabled(parts.isEmpty) }
                ToolbarItem(placement: .navigationBarLeading) { EditButton() }
            }
        }
        .task { await load() }
    }
}

/// One day's section of a reading, opened from its mark: read it, then mark
/// it read (or take the mark back). A day read after it passed shows late.
struct PlayDayReadingSheet: View {
    let ctx: PlayBlockContext
    let day: PlayValue
    @Environment(\.dismiss) private var dismiss
    @State private var section: PlayValue = .null
    /// the reading's own zoom (this phone's choice), here too
    @AppStorage("readingZoom") private var zoom = 1.0
    @AppStorage("readingZoomOn") private var zoomOn = "both"
    @State private var zooming = false

    /// a side's text size: zoomed, or normal on the side the zoom does not apply to
    private func size(for key: String) -> CGFloat {
        let pair = PlaygroundStore.shared.view(ctx.tab)["tab"]["blocks"].array
            .first { $0["type"].string == "text_pair" && $0["id"].string == ctx.data["reads"].string }
        let l = pair?["left"].string ?? ""
        let on = zoomOn == "both" || l.isEmpty || (zoomOn == "left") == (key == l)
        return UIFont.preferredFont(forTextStyle: .body).pointSize * (on ? CGFloat(min(max(zoom, 0.7), 4.0)) : 1.0)
    }

    private var title: String {
        let f = DateFormatter(); f.locale = Locale(identifier: "en_US_POSIX"); f.dateFormat = "yyyy-MM-dd"
        guard let d = f.date(from: day["date"].string) else { return day["date"].string }
        return d.formatted(.dateTime.weekday(.wide).day().month(.wide))
    }

    var body: some View {
        StackNavigation {
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    Text(verbatim: section["heading"].string).font(.footnote).foregroundColor(.secondary)
                    if zooming {
                        HStack {
                            Image(systemName: "textformat.size.smaller")
                            Slider(value: $zoom, in: 0.7...4.0).accessibilityIdentifier("pg-day-zoom")
                            Image(systemName: "textformat.size.larger")
                            Button("Normal") { zoom = 1.0 }.font(.footnote)
                        }
                    }
                    ForEach(Array(section["items"].array.enumerated()), id: \.offset) { _, item in
                        VStack(alignment: .leading, spacing: 6) {
                            ForEach(item["data"].object.keys.sorted(), id: \.self) { k in
                                let text = item["data"][k].string
                                let rtl = text.unicodeScalars.first { $0.properties.isAlphabetic }
                                    .map { (0x0590...0x08FF).contains($0.value) } ?? false
                                Text(verbatim: text)
                                    .font(.system(size: size(for: k)))
                                    .multilineTextAlignment(rtl ? .trailing : .leading)
                                    .frame(maxWidth: .infinity, alignment: rtl ? .trailing : .leading)
                            }
                        }
                        Divider()
                    }
                }
                .padding()
            }
            .navigationTitle(Text(verbatim: title))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Close") { dismiss() } }
                ToolbarItem(placement: .principal) {
                    Button { withAnimation { zooming.toggle() } } label: {
                        Image(systemName: "plus.magnifyingglass")
                    }
                    .accessibilityLabel("Text size")
                    .accessibilityIdentifier("pg-day-zoom-button")
                }
                ToolbarItem(placement: .confirmationAction) {
                    if day["done"].bool {
                        Button("Unmark") {
                            ctx.act("rows.delete", [:], day["row"].string)
                            dismiss()
                        }
                    } else {
                        Button("Mark as read") {
                            ctx.act("rows.add", [ctx.block["field"].string: day["date"].string], nil)
                            dismiss()
                        }
                        .accessibilityIdentifier("pg-mark-read")
                    }
                }
            }
        }
        .task {
            if let got = await ctx.ask("block.query", ["date": day["date"].string], ctx.data["reads"].string, false) {
                section = got
            }
        }
    }
}

/// A square per day, filled when it is done; a tap marks or unmarks it.
struct PlayDayMarks: View {
    let ctx: PlayBlockContext
    @State private var expanded: Bool?
    @State private var explaining = false
    /// a day whose section is open to read and mark (a reading's marks)
    @State private var reading: PlayValue?

    private static let iso: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX"); f.dateFormat = "yyyy-MM-dd"
        return f
    }()

    /// The days laid out under their weekday: blanks before the first so each
    /// column is one weekday, the week starting where the calendar's does.
    private func weeks(_ days: [PlayValue]) -> [[PlayValue?]] {
        guard let first = days.first, let date = Self.iso.date(from: first["date"].string) else { return [] }
        let weekday = Calendar(identifier: .gregorian).component(.weekday, from: date)   // 1 = Sunday
        let mondayFirst = ctx.data["week_starts"].string == "monday"
        let lead = mondayFirst ? (weekday + 5) % 7 : weekday - 1
        var cells: [PlayValue?] = Array(repeating: nil, count: lead) + days.map { Optional($0) }
        while cells.count % 7 != 0 { cells.append(nil) }
        return stride(from: 0, to: cells.count, by: 7).map { Array(cells[$0..<$0 + 7]) }
    }

    var body: some View {
        let days = ctx.data["days"].array
        let streak = Int(ctx.data["streak"].number ?? 0)
        let today = ctx.data["today"].string
        let open = expanded ?? ctx.block["open"].bool
        let heads = ctx.data["week_starts"].string == "monday"
            ? ["M", "T", "W", "T", "F", "S", "S"] : ["S", "M", "T", "W", "T", "F", "S"]
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 8) {
                Button { withAnimation { expanded = !open } } label: {
                    HStack(spacing: 6) {
                        Image(systemName: open ? "chevron.down" : "chevron.right").font(.caption.weight(.semibold))
                        Image(systemName: streak > 0 ? "flame.fill" : "flame").foregroundColor(.orange)
                        Text(verbatim: [ctx.block["label"].string,
                                        "\(streak) day\(streak == 1 ? "" : "s") in a row"]
                                .filter { !$0.isEmpty }.joined(separator: " · "))
                            .font(.subheadline.weight(.medium))
                    }
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("pg-marks-toggle")
                Spacer()
                Button { explaining.toggle() } label: { Image(systemName: "info.circle") }
                    .buttonStyle(.borderless)
                    .accessibilityLabel("How this works")
                    .alert("How this works", isPresented: $explaining) {
                        Button("OK", role: .cancel) {}
                    } message: {
                        Text(verbatim: ctx.data["info"].string)
                    }
                    .sheet(item: Binding(get: { reading.map { PlayEditing(item: $0) } }, set: { reading = $0?.item })) { r in
                        PlayDayReadingSheet(ctx: ctx, day: r.item)
                    }
            }
            if open {
                VStack(spacing: 4) {
                    HStack(spacing: 4) {
                        ForEach(Array(heads.enumerated()), id: \.offset) { _, h in
                            Text(verbatim: h).font(.caption2.weight(.semibold)).foregroundColor(.secondary)
                                .frame(maxWidth: .infinity)
                        }
                    }
                    ForEach(Array(weeks(days).enumerated()), id: \.offset) { _, week in
                        HStack(spacing: 4) {
                            ForEach(Array(week.enumerated()), id: \.offset) { _, cell in
                                if let d = cell { dayCell(d, today: today) }
                                else { Color.clear.frame(maxWidth: .infinity).frame(height: 34) }
                            }
                        }
                    }
                }
                .padding(.top, 2)
            }
        }
    }

    @ViewBuilder
    private func dayCell(_ d: PlayValue, today: String) -> some View {
        let done = d["done"].bool
        let date = d["date"].string
        let dayNum = String(Int(date.suffix(2)) ?? 0)
        let firstOfMonth = date.hasSuffix("-01")
        Button {
            if !ctx.data["reads"].string.isEmpty {
                reading = d                               // that day's section: read it, then mark it
            } else if done, !d["row"].string.isEmpty {
                ctx.act("rows.delete", [:], d["row"].string)
            } else {
                ctx.act("rows.add", [ctx.block["field"].string: date], nil)
            }
        } label: {
            VStack(spacing: 0) {
                if firstOfMonth, let dt = Self.iso.date(from: date) {
                    Text(dt, format: .dateTime.month(.abbreviated)).font(.system(size: 8, weight: .semibold))
                }
                Text(verbatim: dayNum).font(.caption.monospacedDigit())
            }
            .foregroundColor(done ? (d["late"].bool ? .white : Theme.onAccent) : .primary)
            .frame(maxWidth: .infinity).frame(height: 34)
            .background(RoundedRectangle(cornerRadius: 6).fill(
                done ? (d["late"].bool ? Color.orange.opacity(0.8) : Color.accentColor) : Color(.systemGray5)))
            .overlay(RoundedRectangle(cornerRadius: 6).stroke(Color.accentColor, lineWidth: date == today ? 2 : 0))
        }
        .buttonStyle(.plain)
        .accessibilityLabel(Text(verbatim: date + (done ? ", done" : "")))
    }
}

/// One line per group: its name, its count, its sum, and a bar.
struct PlayTable: View {
    let ctx: PlayBlockContext
    var body: some View {
        let groups = ctx.data["groups"].array
        let bySum = !ctx.block["sum"].string.isEmpty
        let measure: (PlayValue) -> Double = { g in (bySum ? g["sum"].number : g["count"].number) ?? 0 }
        let top = max(groups.map(measure).max() ?? 1, 1)
        VStack(alignment: .leading, spacing: 6) {
            if groups.isEmpty { Text("Nothing here yet.").foregroundColor(.secondary) }
            ForEach(Array(groups.enumerated()), id: \.offset) { _, g in
                HStack(spacing: 10) {
                    Text(verbatim: g["key"].string.isEmpty ? "(none)" : g["key"].string)
                        .frame(width: 110, alignment: .leading).lineLimit(1)
                    Text(verbatim: g["count"].string).monospacedDigit().frame(width: 36, alignment: .trailing)
                    if bySum {
                        Text(verbatim: g["sum"].string).monospacedDigit().frame(width: 60, alignment: .trailing)
                    }
                    if ctx.block["chart"].string != "none" {
                        GeometryReader { geo in
                            RoundedRectangle(cornerRadius: 3).fill(Color.accentColor)
                                .frame(width: max(2, geo.size.width * measure(g) / top), height: 10)
                                .frame(maxHeight: .infinity, alignment: .center)
                        }
                        .frame(height: 14)
                    }
                }
                .font(.callout)
            }
        }
    }
}

/// One key of an app source's item, drawn as its kind (`spec.SOURCE_KEYS`);
/// the Mac's twin is `blocks.fmt_value`. A running duration adds the time
/// since it was read (`as_of`).
enum PlayFormat {
    /// a due date's colour by how soon it is (the Mac's `due_tone`): overdue
    /// red, today orange, this week blue; later or no date, none
    static func due(_ day: String) -> Color? {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd"
        guard let d = f.date(from: String(day.prefix(10))) else { return nil }
        let cal = Calendar.current
        let left = cal.dateComponents([.day], from: cal.startOfDay(for: Date()), to: cal.startOfDay(for: d)).day ?? 99
        return left < 0 ? .red : left == 0 ? .orange : left <= 7 ? .blue : nil
    }

    /// a due day as people say it (the Mac's `due_words`): Today, Tomorrow,
    /// Yesterday, a weekday this week, else "Mon 14 Dec" (+ year if not this one)
    static func dueWords(_ day: String, now: Date = Date()) -> String {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd"
        guard let d = f.date(from: String(day.prefix(10))) else { return day }
        let cal = Calendar.current
        let left = cal.dateComponents([.day], from: cal.startOfDay(for: now), to: cal.startOfDay(for: d)).day ?? 99
        switch left {
        case -1: return "Yesterday"
        case 0: return "Today"
        case 1: return "Tomorrow"
        case 2..<7:
            f.dateFormat = "EEEE"
            return f.string(from: d)
        default:
            f.dateFormat = cal.component(.year, from: d) == cal.component(.year, from: now) ? "EEE d MMM" : "EEE d MMM yyyy"
            return f.string(from: d)
        }
    }

    /// an item's colour, #rrggbb only (anything else draws no colour)
    static func colour(_ hex: String) -> Color? {
        hex.range(of: #"^#[0-9a-fA-F]{6}$"#, options: .regularExpression) == nil ? nil : Color(hex: hex)
    }

    static func value(_ kind: String, _ v: PlayValue, item: PlayValue, now: Date = Date()) -> String {
        switch kind {
        case "duration":
            var secs = v.number ?? 0
            if item["running"].bool { secs += max(0, now.timeIntervalSince1970 - (item["as_of"].number ?? 0)) }
            let s = Int(secs)
            return String(format: "%d:%02d:%02d", s / 3600, s % 3600 / 60, s % 60)
        case "money":
            let amount = (String(format: "%.2f", v.number ?? 0) + " " + item["currency"].string)
                .trimmingCharacters(in: .whitespaces)
            // an item that says who pays reads it in words, as the old cards did (the Mac's fmt_value)
            switch (v.number ?? 0) == 0 ? "" : item["direction"].string {
            case "i_owe": return "you owe " + amount
            case "owed_to_me": return "owed to you " + amount
            default: return amount
            }
        case "count":
            return v.isNull ? "0" : v.string
        case "time":
            let t = v.string
            return t.count >= 16 ? String(t.dropFirst(11).prefix(5)) : t
        case "due":
            return dueWords(v.string, now: now)
        default:
            return v.string
        }
    }
}

/// An app source's items as cards: the title, each key the server says it
/// shows (kind and label come with the data), and the item's buttons. A
/// running duration ticks once a second.
struct PlayCards: View {
    let ctx: PlayBlockContext
    @EnvironmentObject var settings: AppSettings
    /// a task's priority as a colour: high red, medium amber, low blue (the PC's PRIORITY_TONES)
    static let priorityTones: [String: Color] = ["high": Color(red: 0.90, green: 0.28, blue: 0.30),
                                                 "medium": Color(red: 0.96, green: 0.65, blue: 0.14),
                                                 "low": Color(red: 0.23, green: 0.51, blue: 0.96)]
    /// an action that takes something off the calendar, settles money or
    /// deletes, waiting for its Yes
    @State private var confirming: (action: String, id: String, title: String, count: Int)?
    /// the item whose settings are being edited (a card's Edit)
    @State private var editing: PlayValue?
    /// the item whose options are shown, sorted by what they are for (More / ⋯)
    @State private var options: PlayValue?
    /// an item's detail list, read on demand
    @State private var detail: PlayDetail?
    /// Account's "group shared to-dos by person" (DEVQA Q65), followed as it changes
    @ObservedObject private var session = UserSession.shared

    private func label(_ action: String, _ item: PlayValue) -> String {
        switch action {
        case "timer.toggle": return item["running"].bool ? "Stop" : "Start"
        case "tag.mode": return item["on"].bool ? "Stop tag mode" : "Tag mode"
        case "tag_suggestion.accept": return "Yes"
        case "tag_suggestion.reject": return "No"
        case "tag_suggestion.hide": return "Hide"
        case "counter.add": return "+1"
        case "counter.subtract": return "-1"
        case "plan.unapply": return "Remove"
        case "assignment.toggle": return "Done"
        case "counter.cashout": return "Cash out"
        case "ranker.open": return "Open"
        case "ranker_recipe.use": return "Use"
        case "todo.toggle": return "Done"
        case "todo.to_event": return "To calendar"
        default: return Self.text(action)
        }
    }

    /// a button's text for a named action (the Mac's `blocks.action_text`)
    static func text(_ action: String) -> String {
        switch action {
        case "counter.reset": return "Reset count to zero"
        case "course.up": return "Up"
        case "course.down": return "Down"
        case "course.clear_completed": return "Clear done"
        case "assignment.to_event", "todo.to_event": return "To calendar"
        case "assignment.toggle", "todo.toggle", "subtask.toggle": return "Done"
        case "attachment.open": return "Open"
        case "device.revoke": return "Revoke"
        case "workout_template.approve": return "Approve"
        case "timer_session.split": return "Split"
        case "todo.unlink": return "Unlink"
        case "todo.link": return "Link"
        case "todo.up": return "Up"
        case "todo.down": return "Down"
        case "todo.today": return "Do it today"
        case "todo_list.up": return "Move left"
        case "todo_list.down": return "Move right"
        case _ where action.hasSuffix(".delete"): return "Delete"
        default: return action
        }
    }

    /// a bulk action's count, read off its item, so the question states it (the Mac's COUNT_KEY)
    static let countKey: [String: String] = ["counter.reset": "presses", "course.clear_completed": "done"]

    /// One of a card's buttons: its accessibility id, text and what it does.
    struct CardButton: Identifiable {
        let id: String
        let label: String
        let run: () -> Void
        /// what its explanation and group are filed under (ctx.data["help"])
        var key: String = ""
    }

    /// A card shows at most this many buttons; past it the first two actions
    /// stay and the rest go under More (the Mac's `blocks.CARD_BUTTONS`).
    static let cardButtons = 4
    /// drawn large (the Mac's BIG_BUTTONS)
    static let bigButtons: Set<String> = ["pg-card-counter.add", "pg-card-counter.subtract"]

    static func overflow(_ all: [CardButton], _ actions: Int) -> ([CardButton], [CardButton]) {
        guard all.count > cardButtons else { return (all, []) }
        let keep = max(min(2, actions), 1)
        return (Array(all.prefix(keep)), Array(all.dropFirst(keep)))
    }

    /// The item's buttons in order: its actions, Edit, then its detail lists.
    private func buttons(_ item: PlayValue, _ actions: [String]) -> [CardButton] {
        var out = actions.map { a in
            CardButton(id: "pg-card-\(a)", label: label(a, item), run: {
                if PlayCards.confirmFirst.contains(a) {
                    confirming = (a, item["id"].string, item["title"].string,
                                  Int(item[Self.countKey[a] ?? ""].number ?? 0))
                } else {
                    // a flip carries the item's state, so the route picks the way (the Mac's STATE_KEY)
                    let state = ["timer.toggle": "running", "tag.mode": "on"][a]
                    ctx.act(a, state.map { [$0: item[$0].bool] } ?? [:], item["id"].string)
                }
            }, key: a)
        }
        if !ctx.data["edit"].isNull {
            out.append(CardButton(id: "pg-card-edit", label: "Edit", run: { editing = item }, key: "edit"))
        }
        for d in ctx.data["details"].array {
            out.append(CardButton(id: "pg-card-detail-\(d["name"].string)", label: d["label"].string,
                                  run: { openDetail(item, d["name"].string) }, key: "detail:" + d["name"].string))
        }
        return out
    }

    private func openDetail(_ item: PlayValue, _ name: String) {
        Task {
            if let got = await ctx.ask("block.query", ["item": item["id"].string, "detail": name],
                                       ctx.block["id"].string, false) {
                detail = PlayDetail(title: item["title"].string, data: got, item: item["id"].string, name: name)
            }
        }
    }

    /// the key the cards are ordered by on screen ("" = as listed; the Mac's `Cards.order`)
    @State private var order = ""
    /// the filter value picked on screen ("" = all, `none` = items with none; the Mac's `Cards.picked`)
    @State private var picked = ""
    static let none = "\u{0}none"
    static let join = " \u{00B7} "

    /// the distinct values of `key`, a list's names one by one (the Mac's `filter_values`)
    static func values(_ items: [PlayValue], _ key: String) -> [String] {
        Array(Set(items.flatMap { $0[key].string.components(separatedBy: join) }.filter { !$0.isEmpty }))
            .sorted { $0.lowercased() < $1.lowercased() }
    }

    static func filtered(_ items: [PlayValue], _ key: String, _ picked: String) -> [PlayValue] {
        if key.isEmpty || picked.isEmpty { return items }
        if picked == none { return items.filter { $0[key].string.isEmpty } }
        return items.filter { $0[key].string.components(separatedBy: join).contains(picked) }
    }

    /// due soonest first (no date last), priority high to none; stable (the Mac's `sort_items`)
    static func sorted(_ items: [PlayValue], by key: String, how: String) -> [PlayValue] {
        guard !key.isEmpty else { return items }
        let rank: (PlayValue) -> String = { it in
            let v = it[key].string
            if how == "priority" { return ["high": "0", "medium": "1", "low": "2"][v] ?? "3" }
            return v.isEmpty ? "1" : "0" + v
        }
        return items.enumerated().sorted { a, b in
            let (ra, rb) = (rank(a.element), rank(b.element))
            return ra == rb ? a.offset < b.offset : ra < rb
        }.map(\.element)
    }

    /// the items grouped by `key`, "Mine" first then by name (the Mac's `sections_of`)
    static func sections(_ items: [PlayValue], _ key: String) -> [(String, [PlayValue])] {
        guard !key.isEmpty else { return [("", items)] }
        var order: [String] = []
        var groups: [String: [PlayValue]] = [:]
        for it in items {
            let g = it[key].string
            if groups[g] == nil { order.append(g) }
            groups[g, default: []].append(it)
        }
        return order.sorted { ($0 != "Mine" ? 1 : 0, $0.lowercased()) < ($1 != "Mine" ? 1 : 0, $1.lowercased()) }
            .map { ($0, groups[$0] ?? []) }
    }

    /// spec.SORTS: how each key a cards block may order by is ordered
    static let sortHow: [String: String] = ["due_date": "due", "priority": "priority"]

    var body: some View {
        let keys = ctx.data["keys"].array
        let fkey = ctx.block["filter"].string
        let items = Self.filtered(Self.sorted(ctx.data["items"].array, by: order, how: Self.sortHow[order] ?? ""),
                                  fkey, picked)
        let sorts = ctx.block["sorts"].array.map(\.string)
        let actions = ctx.block["actions"].array.map(\.string)
        VStack(alignment: .leading, spacing: 10) {
            // an "i" that says how these come about (tags: this phone's copy of the rules says it offline)
            if !ctx.data["info"].string.isEmpty {
                InfoTip(ctx.block["source"].string == "tags"
                        ? (TagClassifier.shared.rules?.explain ?? ctx.data["info"].string) : ctx.data["info"].string)
                    .accessibilityIdentifier("pg-cards-info")
            }
            // a Clear all over the done items, asked first with the count
            if Int(ctx.data["clear"]["count"].number ?? 0) > 0 {
                Button("Clear all (\(Int(ctx.data["clear"]["count"].number ?? 0)))") {
                    confirming = (ctx.data["clear"]["action"].string, "", "", Int(ctx.data["clear"]["count"].number ?? 0))
                }
                .buttonStyle(.bordered)
                .accessibilityIdentifier("pg-cards-clear")
            }
            if ctx.block["compact"].bool && (!fkey.isEmpty || !sorts.isEmpty) && !ctx.data["items"].array.isEmpty {
                HStack {
                    Spacer()
                    Menu {
                        if !sorts.isEmpty {
                            Picker("Order", selection: $order) {
                                Text("As listed").tag("")
                                ForEach(sorts, id: \.self) { k in
                                    Text(verbatim: keys.first(where: { $0["key"].string == k })?["label"].string ?? k).tag(k)
                                }
                            }
                        }
                        if !fkey.isEmpty {
                            Picker("Show", selection: $picked) {
                                Text("All").tag("")
                                ForEach(Self.values(ctx.data["items"].array, fkey), id: \.self) { Text(verbatim: $0).tag($0) }
                                Text("None").tag(Self.none)
                            }
                        }
                    } label: {
                        Label("Sort & filter", systemImage: "line.3.horizontal.decrease.circle").font(.footnote)
                    }
                    .accessibilityIdentifier("pg-cards-sort-filter")
                }
            } else if !fkey.isEmpty && !ctx.data["items"].array.isEmpty {
                Picker("Show", selection: $picked) {
                    Text("All").tag("")
                    ForEach(Self.values(ctx.data["items"].array, fkey), id: \.self) { Text(verbatim: $0).tag($0) }
                    Text("None").tag(Self.none)
                }
                .pickerStyle(.menu)
                .accessibilityIdentifier("pg-cards-filter")
            }
            if items.isEmpty {
                Text("Nothing here yet.").foregroundColor(.secondary)
            } else if !sorts.isEmpty && !ctx.block["compact"].bool {
                Picker("Order", selection: $order) {
                    Text("As listed").tag("")
                    ForEach(sorts, id: \.self) { k in
                        Text(verbatim: keys.first(where: { $0["key"].string == k })?["label"].string ?? k).tag(k)
                    }
                }
                .pickerStyle(.segmented)
                .accessibilityIdentifier("pg-cards-sort")
            }
            // shared to-dos grouped by person only when Account says so (UserSession, which Account writes)
            let grouped = ctx.block["source"].string == "todos" ? session.groupSharedTodos
                : (ctx.data["grouped"].isNull || ctx.data["grouped"].bool)
            let groups = Self.sections(items, grouped ? ctx.block["sections"].string : "")
            ForEach(Array(groups.enumerated()), id: \.offset) { _, group in
            if groups.count > 1 {
                Text(verbatim: group.0.isEmpty ? "None" : group.0).font(.headline)
                    .accessibilityIdentifier("pg-cards-section")
            }
            ForEach(Array(group.1.enumerated()), id: \.offset) { _, item in
                if ctx.block["compact"].bool {
                    compactRow(item, keys: keys, actions: actions)
                } else {
                TimelineView(.periodic(from: .now, by: 1)) { tl in
                    VStack(alignment: .leading, spacing: 6) {
                        Text(verbatim: item["title"].string).font(.headline)
                        ForEach(Array(keys.enumerated()), id: \.offset) { _, k in
                            HStack {
                                Text(verbatim: k["label"].string).foregroundColor(.secondary)
                                Spacer()
                                Text(verbatim: PlayFormat.value(k["kind"].string, item[k["key"].string],
                                                                item: item, now: tl.date))
                                    .monospacedDigit()
                                    .foregroundColor(k["kind"].string == "due"
                                                     ? PlayFormat.due(item[k["key"].string].string) : nil)
                            }
                        }
                        // an item made offline has no id until the Mac answers
                        if item["id"].string.isEmpty {
                            Text(verbatim: Self.pendingText(item)).font(.caption).foregroundColor(.secondary)
                        } else {
                            let split = Self.overflow(buttons(item, actions), actions.count)
                            HStack {
                                ForEach(split.0) { b in
                                    if Self.bigButtons.contains(b.id) {
                                        // a counter's + and -: big enough to hit without looking
                                        Button(action: b.run) {
                                            Text(verbatim: b.label).font(.title2.weight(.bold))
                                                .frame(minWidth: 56, minHeight: 40)
                                        }
                                        .accentProminent()
                                        .accessibilityIdentifier(b.id)
                                    } else {
                                        Button(action: b.run) { Text(verbatim: b.label) }
                                            .buttonStyle(.bordered)
                                            .accessibilityIdentifier(b.id)
                                    }
                                }
                                if !split.1.isEmpty {
                                    // a crowded card: the rest under More, sorted by what each is for
                                    Button { options = item } label: {
                                        Text("More").font(.body.weight(.semibold)).frame(minWidth: 56, minHeight: 40)
                                    }
                                    .buttonStyle(.bordered)
                                    .accessibilityIdentifier("pg-card-more")
                                }
                            }
                        }
                    }
                    .padding(12)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(RoundedRectangle(cornerRadius: 10).stroke(Color.secondary.opacity(0.3)))
                    .id("item-\(item["id"].string)")       // found again by an event's "Show in Tasks"
                    .overlay(alignment: .leading) {
                        // the item's own colour (checked by the server), as a bar down its side
                        if let c = PlayFormat.colour(item["color"].string) {
                            RoundedRectangle(cornerRadius: 2).fill(c).frame(width: 4).padding(.vertical, 6)
                        }
                    }
                }
                }
            }
            }
        }
        .confirmationDialog(question, isPresented: Binding(get: { confirming != nil },
                                                             set: { if !$0 { confirming = nil } }),
                            titleVisibility: .visible) {
            Button(yes, role: .destructive) {
                if let c = confirming { ctx.act(c.action, [:], c.id) }
                confirming = nil
            }
            .accessibilityIdentifier("pg-confirm-yes")
            Button("No", role: .cancel) { confirming = nil }
        } message: {
            if confirming?.action.hasSuffix(".delete") == true, !ctx.data["delete_note"].string.isEmpty {
                Text(verbatim: ctx.data["delete_note"].string)
            }
        }
        .sheet(item: Binding(get: { editing.map { PlayEditing(item: $0) } }, set: { editing = $0?.item })) { e in
            PlayEditSheet(ctx: ctx, item: e.item, settings: ctx.data["edit"])
        }
        .sheet(item: $detail) { d in PlayDetailSheet(detail: d, ctx: ctx) }
        .sheet(item: Binding(get: { options.map { PlayEditing(item: $0) } }, set: { options = $0?.item })) { o in
            PlayOptionsSheet(title: o.item["title"].string,
                             groups: grouped(buttons(o.item, actions).filter { !PlayCards.tickKeys.contains($0.key) }))
        }
    }

    /// what an item with no id yet says: queued while the hub is away, else on its way
    static func pendingText(_ item: PlayValue) -> String {
        item["queued"].bool ? "Not sent yet. It is added when \(Hub.the) is reachable."
                            : "Adding\u{2026}"
    }

    /// actions a compact row draws as its tick (spec.TICK_ACTIONS)
    static let tickKeys: Set<String> = ["todo.toggle", "assignment.toggle", "subtask.toggle"]

    /// options sorted into the server's groups, each with its sentence
    private func grouped(_ all: [CardButton]) -> [(String, [(CardButton, String)])] {
        let help = ctx.data["help"]
        let order = ctx.data["groups"].array.map(\.string) + ["More"]
        var groups: [String: [(CardButton, String)]] = [:]
        for b in all {
            let g = help[b.key]["group"].string.isEmpty ? "More" : help[b.key]["group"].string
            groups[g, default: []].append((b, help[b.key]["help"].string))
        }
        return groups.keys.sorted { (order.firstIndex(of: $0) ?? 99) < (order.firstIndex(of: $1) ?? 99) }
            .map { ($0, groups[$0] ?? []) }
    }

    /// One line: the tick, the title and a chip per value it has, and ⋯ for the rest
    @ViewBuilder
    private func compactRow(_ item: PlayValue, keys: [PlayValue], actions: [String]) -> some View {
        let all = item["id"].string.isEmpty ? [] : buttons(item, actions)
        let tick = all.first { PlayCards.tickKeys.contains($0.key) }
        // centred on the whole row (title and chips), not pinned to its top line
        HStack(alignment: .center, spacing: 10) {
            if let tick {
                Button(action: tick.run) {
                    Image(systemName: item["completed"].bool ? "checkmark.circle.fill" : "circle")
                        .modifier(TickSized(base: 20)).foregroundColor(item["completed"].bool ? .green : settings.accentColor)
                }
                .buttonStyle(.plain)
                .accessibilityLabel(item["completed"].bool ? "Mark open" : "Tick done")
                .accessibilityIdentifier(tick.id)
            } else if item["id"].string.isEmpty && !actions.filter(PlayCards.tickKeys.contains).isEmpty {
                // not made yet: a clock where its tick will be, so it does not look broken
                Image(systemName: "clock").font(.title3).foregroundColor(.secondary)
                    .accessibilityIdentifier("pg-card-pending")
            }
            VStack(alignment: .leading, spacing: 3) {
                Text(verbatim: item["title"].string)
                    .strikethrough(item["completed"].bool)
                    .foregroundColor(item["completed"].bool ? .secondary : .primary)
                if item["id"].string.isEmpty {
                    Text(verbatim: Self.pendingText(item))
                        .font(.caption).foregroundColor(.secondary)
                        .accessibilityIdentifier("pg-card-pending-note")
                }
                let chips = keys.filter { k in
                    let v = item[k["key"].string]
                    let shown = PlayFormat.value(k["kind"].string, v, item: item)
                    // an unset priority reads "none": a chip that says nothing is left off
                    return !shown.isEmpty && shown != "0" && shown.lowercased() != "none"
                        && !(k["key"].string == "quantity" && shown == "1")
                }
                if !chips.isEmpty {
                    HStack(spacing: 4) {
                        ForEach(Array(chips.enumerated()), id: \.offset) { _, k in
                            let tone: Color? = k["kind"].string == "due" ? PlayFormat.due(item[k["key"].string].string)
                                : k["key"].string == "priority" ? Self.priorityTones[item["priority"].string] : nil
                            Text(verbatim: PlayFormat.value(k["kind"].string, item[k["key"].string], item: item))
                                .font(.caption2)
                                .padding(.horizontal, 7).padding(.vertical, 2)
                                .background(Capsule().fill((tone ?? .secondary).opacity(tone == nil ? 0.15 : 0.18)))
                                .foregroundColor(tone ?? .secondary)
                        }
                    }
                }
            }
            Spacer(minLength: 4)
            if all.contains(where: { !PlayCards.tickKeys.contains($0.key) }) {
                Button { options = item } label: {
                    Image(systemName: "ellipsis").font(.body.weight(.bold)).frame(width: 36, height: 30)
                }
                .buttonStyle(.borderless)
                .accessibilityLabel("More for \(item["title"].string)")
                .accessibilityIdentifier("pg-card-more")
            }
        }
        .padding(.vertical, 8).padding(.horizontal, 10)
        // the theme's colour, softly, behind each task (Gil: "add some more color")
        .background(RoundedRectangle(cornerRadius: 10).fill(settings.accentColor.opacity(0.10)))
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(settings.accentColor.opacity(0.25), lineWidth: 1))
        .padding(.vertical, 2)
        .id("item-\(item["id"].string)")
    }

    /// the question asked first; a delete names the item (plain text, never markup)
    private var question: String {
        guard let c = confirming else { return "" }
        if c.action.hasSuffix(".delete") { return "Delete \u{201C}\(c.title)\u{201D}?" }
        if c.action == "device.revoke" {
            return "Revoke \u{201C}\(c.title)\u{201D}? It keeps working only on its own, and can never act as you again."
        }
        if c.action == "todo.clear_completed" {
            return "Delete all \(c.count) completed task\(c.count == 1 ? "" : "s")?"
        }
        if c.action == "course.clear_completed" {
            return "Delete all \(c.count) completed assignment\(c.count == 1 ? "" : "s") of \u{201C}\(c.title)\u{201D}?"
        }
        if c.action == "counter.reset" {
            return "Discard all \(c.count) press\(c.count == 1 ? "" : "es") of \u{201C}\(c.title)\u{201D}? "
                + "No payment is logged; Cash out keeps a record."
        }
        return c.action == "counter.cashout" ? "Mark everything owed on this counter as paid?"
            : "Take these events off the calendar?"
    }

    private var yes: String {
        guard let c = confirming else { return "" }
        if c.action.hasSuffix(".delete") { return "Delete" }
        if c.action == "counter.reset" { return "Discard" }
        if c.action == "device.revoke" { return "Revoke" }
        if c.action == "course.clear_completed" || c.action == "todo.clear_completed" { return "Delete them" }
        return c.action == "counter.cashout" ? "Cash out" : "Remove"
    }

    /// spec.CONFIRM_ACTIONS: asked first (they take something off the calendar, settle money, or delete)
    static let confirmFirst: Set<String> = ["plan.unapply", "counter.cashout", "photo.source_remove", "assignment.delete", "counter.delete",
                                            "timer_session.delete", "counter_press.delete", "counter.reset",
                                            "course.clear_completed", "todo.clear_completed", "todo.clear_synced", "tag.delete",
                                            "todo_list.delete",
                                            "counter_payout.delete", "subtask.delete", "attachment.delete", "device.revoke",
                                            "course.delete", "event.delete", "flashcard_set.delete",
                                            "jude_chat.delete", "plan.delete", "ranker.delete", "ranker_recipe.delete", "ranker.new", "timer.delete",
                                            "todo.delete", "workout_session.delete", "workout_template.delete"]
}

struct PlayDetail: Identifiable {
    let title: String
    let data: PlayValue
    /// the item and the detail it is, so its rows can be read again after a change
    var item = ""
    var name = ""
    var id: String { title + data["label"].string }
}

/// The values a detail row is added or changed with (its fields as the server sent them).
struct PlayRowForm: Identifiable {
    let title: String
    let fields: [PlayValue]
    let start: PlayValue
    let send: ([String: Any]) -> Void
    var id: String { title + start["id"].string }
}

/// An item's detail list (spec.DETAILS): a row per entry. When the answer
/// carries them (spec.DETAIL_ROWS), Add, and per row Edit / Split / Delete
/// (Delete asked first); after each the rows are read again.
struct PlayDetailSheet: View {
    let detail: PlayDetail
    var ctx: PlayBlockContext? = nil
    @Environment(\.dismiss) private var dismiss
    @State private var data: PlayValue?
    @State private var form: PlayRowForm?
    @State private var deleting: PlayValue?
    @State private var changed = false
    @State private var pickingFile = false
    @State private var preview: URL?
    /// the next step typed at the bottom of a checklist
    @State private var newStep = ""

    private var shown: PlayValue { data ?? detail.data }

    /// A task's steps as a checklist (Gil, 2026-12-05: "looks awkward"): how many
    /// are done with an "i", a tick and the step per row (swipe to rename or
    /// remove), and a line to type the next one (the Mac's DetailDialog._fill_checklist).
    @ViewBuilder
    private func checklist(_ rows: [PlayValue], _ acts: [String]) -> some View {
        let toggle = acts.first { $0.hasSuffix(".toggle") } ?? ""
        let delete = acts.first { $0.hasSuffix(".delete") } ?? ""
        let done = Int(shown["done_count"].number ?? 0)
        HStack {
            Text(verbatim: rows.isEmpty ? "No steps yet" : "\(done) of \(rows.count) done")
                .font(.subheadline.weight(.semibold)).foregroundColor(.secondary)
                .accessibilityIdentifier("pg-steps-count")
            Spacer()
            if !shown["info"].string.isEmpty { InfoTip(shown["info"].string).accessibilityIdentifier("pg-steps-info") }
        }
        ForEach(Array(rows.enumerated()), id: \.offset) { _, r in
            let ticked = !r["done"].string.isEmpty
            HStack(spacing: 10) {
                if !toggle.isEmpty {
                    Button { run(toggle, [:], r["id"].string) } label: {
                        Image(systemName: ticked ? "checkmark.circle.fill" : "circle")
                            .modifier(TickSized(base: 20)).foregroundColor(ticked ? .green : .accentColor)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(ticked ? "Mark not done" : "Tick done")
                    .accessibilityIdentifier("pg-step-tick")
                }
                Text(verbatim: r["title"].string)
                    .strikethrough(ticked)
                    .foregroundColor(ticked ? .secondary : .primary)
            }
            .swipeActions {
                if !delete.isEmpty {
                    Button("Remove", role: .destructive) { deleting = r }
                }
                if !shown["edit"].isNull {
                    Button("Rename") {
                        form = PlayRowForm(title: "Rename", fields: shown["edit"]["fields"].array,
                                           start: r["settings"]) { v in
                            run(shown["edit"]["save"].string, v, r["id"].string)
                        }
                    }
                }
            }
        }
        if !shown["add"].isNull {
            let key = shown["add"]["inputs"].array.first?["key"].string ?? "title"
            TextField("Add a step", text: $newStep)
                .submitLabel(.done)
                .onSubmit {
                    let text = newStep.trimmingCharacters(in: .whitespaces)
                    guard !text.isEmpty else { return }
                    run(shown["add"]["action"].string, [key: text], detail.item)
                    newStep = ""
                }
                .accessibilityIdentifier("pg-step-new")
        }
    }

    private func run(_ action: String, _ values: [String: Any], _ rowId: String) {
        guard let ctx else { return }
        Task {
            guard await ctx.ask(action, values, rowId, false) != nil else { return }
            changed = true
            if let got = await ctx.ask("block.query", ["item": detail.item, "detail": detail.name],
                                       ctx.block["id"].string, false) { data = got }
        }
    }

    /// how devices hold a task's files, said under its Files list (the Mac's COPIES_TEXT)
    static let copiesText = ["every_device": "Every device keeps a copy of these files, so they open offline.",
                             "on_demand": "Each file is fetched from the hub when it is opened."]

    /// an add whose input is a file picked on this phone (spec.DETAIL_ROWS todos.files)
    private var takesFile: Bool { shown["add"]["inputs"].array.contains { $0["type"].string == "file" } }

    private func open(_ r: PlayValue) {
        guard let ctx else { return }
        Task {
            if let got = await ctx.ask("attachment.open", ["file": r["file"], "copies": shown["copies"].string],
                                       r["id"].string, false), !got["open_path"].string.isEmpty {
                preview = URL(fileURLWithPath: got["open_path"].string)
            }
        }
    }

    var body: some View {
        let keys = shown["keys"].array
        let rows = shown["rows"].array
        let money = PlayValue.obj(["currency": .str(shown["currency"].string)])
        let acts = shown["row_actions"].array.map(\.string)
        StackNavigation {
            List {
                if shown["checklist"].bool {
                    checklist(rows, acts)
                } else {
                if !shown["add"].isNull && takesFile {
                    Button("Add a file") { pickingFile = true }
                        .accessibilityIdentifier("pg-detail-add")
                } else if !shown["add"].isNull {
                    Button("Add") {
                        form = PlayRowForm(title: "Add", fields: shown["add"]["inputs"].array, start: .obj([:])) { v in
                            run(shown["add"]["action"].string, v, detail.item)
                        }
                    }
                    .accessibilityIdentifier("pg-detail-add")
                }
                if rows.isEmpty { Text("Nothing here yet.").foregroundColor(.secondary) }
                if let said = Self.copiesText[shown["copies"].string] {
                    Text(said).font(.caption).foregroundColor(.secondary)
                }
                ForEach(Array(rows.enumerated()), id: \.offset) { _, r in
                    VStack(alignment: .leading, spacing: 2) {
                        ForEach(Array(keys.enumerated()), id: \.offset) { _, k in
                            HStack {
                                Text(verbatim: k["label"].string).font(.caption).foregroundColor(.secondary)
                                Spacer()
                                Text(verbatim: r[k["key"].string].isNull ? ""
                                     : PlayFormat.value(k["kind"].string, r[k["key"].string], item: money))
                                    .font(.caption).monospacedDigit()
                            }
                        }
                        if !r["id"].string.isEmpty && (!shown["edit"].isNull || !acts.isEmpty) {
                            HStack {
                                if !shown["edit"].isNull {
                                    Button("Edit") {
                                        form = PlayRowForm(title: "Edit", fields: shown["edit"]["fields"].array,
                                                           start: r["settings"]) { v in
                                            run(shown["edit"]["save"].string, v, r["id"].string)
                                        }
                                    }
                                    .buttonStyle(.bordered)
                                }
                                ForEach(acts, id: \.self) { a in
                                    Button(PlayCards.text(a), role: a.hasSuffix(".delete") ? .destructive : nil) {
                                        if PlayCards.confirmFirst.contains(a) { deleting = r }
                                        else if a == "attachment.open" { open(r) }
                                        else { run(a, [:], r["id"].string) }
                                    }
                                    .buttonStyle(.bordered)
                                    .accessibilityIdentifier("pg-detail-\(a)")
                                }
                            }
                            .font(.caption)
                        }
                    }
                }
                }
            }
            .navigationTitle(detail.title + ": " + shown["label"].string)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } } }
            .confirmationDialog(deleting.map { "Delete \u{201C}\($0[keys.first?["key"].string ?? ""].string)\u{201D}?" } ?? "",
                                isPresented: Binding(get: { deleting != nil }, set: { if !$0 { deleting = nil } }),
                                titleVisibility: .visible) {
                Button("Delete", role: .destructive) {
                    if let r = deleting, let a = acts.first(where: { $0.hasSuffix(".delete") }) { run(a, [:], r["id"].string) }
                    deleting = nil
                }
                Button("No", role: .cancel) { deleting = nil }
            }
            .sheet(item: $form) { f in PlayRowFormSheet(form: f) }
            .fileImporter(isPresented: $pickingFile, allowedContentTypes: [.item]) { picked in
                if case .success(let url) = picked { run(shown["add"]["action"].string, ["file": url], detail.item) }
            }
            .quickLookPreview($preview)
        }
        .onDisappear {
            // the card's totals moved: read the tab again
            if changed, let ctx { Task { _ = await ctx.ask("block.query", ["item": detail.item, "detail": detail.name],
                                                           ctx.block["id"].string, true) } }
        }
    }
}

/// A detail row's values, to add or change; only what is filled in is sent.
struct PlayRowFormSheet: View {
    let form: PlayRowForm
    @Environment(\.dismiss) private var dismiss
    @State private var input = PlayFieldValues()

    var body: some View {
        StackNavigation {
            Form {
                ForEach(form.fields, id: \.self) { f in
                    let k = f["key"].string
                    PlayFieldInput(field: f, value: Binding(get: { input.text[k] ?? "" }, set: { input.text[k] = $0 }),
                                   flag: Binding(get: { input.flags[k] ?? false }, set: { input.flags[k] = $0 }))
                }
            }
            .navigationTitle(form.title)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Save") { form.send(input.values(for: form.fields)); dismiss() }
                }
            }
        }
        .onAppear { for f in form.fields { input.text[f["key"].string] = form.start[f["key"].string].string } }
    }
}

/// Pick an item, a start date and how many times; Preview draws what it would
/// make (with what each overlaps); Apply makes it. Both need the Mac.
struct PlayApply: View {
    let ctx: PlayBlockContext
    @State private var picked = ""
    @State private var start = Date()
    @State private var repeatCount = 1
    @State private var lines: [String] = []

    /// spec.APPLY_SOURCES: source -> (preview action, apply action)
    static let sources: [String: (String, String)] = ["plans": ("plan.preview", "plan.apply")]
    private var actions: (String, String) { Self.sources[ctx.block["source"].string] ?? ("", "") }

    private var values: [String: Any] {
        let f = DateFormatter()
        f.dateFormat = "yyyy-MM-dd"
        f.locale = Locale(identifier: "en_US_POSIX")
        var v: [String: Any] = ["start": f.string(from: start)]
        if ctx.block["repeat"].isNull || ctx.block["repeat"].bool { v["repeat"] = repeatCount }
        return v
    }

    var body: some View {
        let items = ctx.data["items"].array
        VStack(alignment: .leading, spacing: 8) {
            if !ctx.block["label"].string.isEmpty { Text(verbatim: ctx.block["label"].string) }
            Picker(selection: $picked) {
                ForEach(items.map { $0["id"].string }, id: \.self) { id in
                    Text(verbatim: items.first { $0["id"].string == id }?["title"].string ?? "").tag(id)
                }
            } label: { Text("Which") }
            DatePicker("From", selection: $start, displayedComponents: .date)
            if ctx.block["repeat"].isNull || ctx.block["repeat"].bool {
                Stepper(value: $repeatCount, in: 1...52) { Text("Times: \(repeatCount)") }
            }
            HStack {
                Button("Preview") {
                    Task {
                        guard let got = await ctx.ask(actions.0, values, picked, false) else { return }
                        lines = got["items"].array.map { it in
                            let clash = it["clashes"].array.map(\.string)
                            return "\(it["date"].string) \(it["start"].string) \(it["title"].string)"
                                + (clash.isEmpty ? "" : "  (overlaps: \(clash.joined(separator: ", ")))")
                        }
                        if lines.isEmpty { lines = ["Nothing to make."] }
                    }
                }
                .accessibilityIdentifier("pg-apply-preview")
                Button("Apply") {
                    Task {
                        if let got = await ctx.ask(actions.1, values, picked, true) {
                            lines = ["Made \(got["events"].string) events."]
                        }
                    }
                }
                .accentProminent()
                .accessibilityIdentifier("pg-apply-go")
            }
            .disabled(picked.isEmpty)
            ForEach(Array(lines.enumerated()), id: \.offset) { _, l in
                Text(verbatim: l).font(.footnote)
            }
        }
        .onAppear { if picked.isEmpty { picked = items.first?["id"].string ?? "" } }
    }
}

/// An ordered list editor: pick an item, then move, add, change and remove
/// the entries of its list; Save sends the item whole (the Mac validates it).
struct PlayListEditor: View {
    let ctx: PlayBlockContext
    @State private var picked = ""
    @State private var entries: [[String: PlayValue]] = []
    @State private var editingIndex: Int?
    @State private var said = ""

    /// spec.EDITABLE: source -> the action that saves an item whole
    static let saves: [String: String] = ["plans": "plan.save"]
    private var keys: [PlayValue] { ctx.data["keys"].array }
    private var listKey: String { ctx.data["list"].string.isEmpty ? "items" : ctx.data["list"].string }
    private var item: PlayValue? { ctx.data["items"].array.first { $0["id"].string == picked } }

    private func load() {
        entries = (item?["body"][listKey].array ?? []).map(\.object)
    }

    private func summary(_ e: [String: PlayValue]) -> String {
        keys.compactMap { k -> String? in
            let v = e[k["key"].string] ?? .null
            if k["kind"].string == "bool" { return v.bool ? k["label"].string : nil }
            return v.string.isEmpty ? nil : v.string
        }.joined(separator: " · ")
    }

    var body: some View {
        let items = ctx.data["items"].array
        VStack(alignment: .leading, spacing: 8) {
            Picker(selection: $picked) {
                ForEach(items.map { $0["id"].string }, id: \.self) { id in
                    Text(verbatim: items.first { $0["id"].string == id }?["title"].string ?? "").tag(id)
                }
            } label: { Text("Which") }
            ForEach(Array(entries.enumerated()), id: \.offset) { i, e in
                HStack {
                    Text(verbatim: summary(e).isEmpty ? "(empty)" : summary(e))
                    Spacer()
                    Button { if i > 0 { entries.swapAt(i, i - 1) } } label: { Image(systemName: "chevron.up") }
                        .buttonStyle(.plain).accessibilityIdentifier("pg-le-up")
                    Button { if i + 1 < entries.count { entries.swapAt(i, i + 1) } } label: {
                        Image(systemName: "chevron.down") }
                        .buttonStyle(.plain).accessibilityIdentifier("pg-le-down")
                    Button { editingIndex = i } label: { Image(systemName: "pencil") }
                        .buttonStyle(.plain).accessibilityIdentifier("pg-le-edit")
                    Button { entries.remove(at: i) } label: { Image(systemName: "trash") }
                        .buttonStyle(.plain).foregroundColor(.red).accessibilityIdentifier("pg-le-remove")
                }
            }
            HStack {
                Button("Add") { entries.append([:]); editingIndex = entries.count - 1 }
                    .accessibilityIdentifier("pg-le-add")
                Button("Save") {
                    guard var body = item?["body"].object else { return }
                    body[listKey] = .arr(entries.map { .obj($0) })
                    Task {
                        said = await ctx.ask(Self.saves[ctx.block["source"].string] ?? "", PlayValue.obj(body).any as? [String: Any] ?? [:],
                                             picked, true) == nil ? "" : "Saved."
                    }
                }
                .accentProminent()
                .accessibilityIdentifier("pg-le-save")
                if !said.isEmpty { Text(verbatim: said).font(.footnote).foregroundColor(.secondary) }
            }
            .disabled(picked.isEmpty)
        }
        .onAppear { if picked.isEmpty { picked = items.first?["id"].string ?? "" }; load() }
        .onChange(of: picked) { _ in load() }
        .sheet(item: Binding(get: { editingIndex.map { PlayIndex(i: $0) } }, set: { editingIndex = $0?.i })) { e in
            PlayEntrySheet(keys: keys, entry: Binding(
                get: { e.i < entries.count ? entries[e.i] : [:] },
                set: { if e.i < entries.count { entries[e.i] = $0 } }))
        }
    }
}

struct PlayIndex: Identifiable {
    let i: Int
    var id: Int { i }
}

/// One entry of a list editor, each key by its kind.
struct PlayEntrySheet: View {
    let keys: [PlayValue]
    @Binding var entry: [String: PlayValue]
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        StackNavigation {
            Form {
                ForEach(Array(keys.enumerated()), id: \.offset) { _, k in
                    let key = k["key"].string
                    if k["kind"].string == "bool" {
                        Toggle(isOn: Binding(get: { entry[key]?.bool ?? false },
                                             set: { entry[key] = .boolean($0) })) {
                            Text(verbatim: k["label"].string)
                        }
                    } else {
                        TextField(k["label"].string, text: Binding(
                            get: { entry[key]?.string ?? "" },
                            set: { entry[key] = $0.isEmpty ? nil : .str($0) }))
                    }
                }
            }
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } } }
        }
    }
}

/// Groups by fixed queries: a group-by picker, a picker per dimension the
/// block allows, a bar per group. A pick asks the Mac again (`block.query`);
/// away, the last groups read stay.
struct PlayQueryTable: View {
    let ctx: PlayBlockContext
    @State private var shown: PlayValue?

    private var data: PlayValue { shown ?? ctx.data }

    /// The server echoes what it grouped by and filtered on, so the chips read
    /// their state from the answer, never from a copy kept here.
    private var groupBy: String { data["group_by"].string }
    private var picks: [String: String] {
        data["where"].object.mapValues(\.string).filter { !$0.value.isEmpty }
    }

    private func requery(groupBy: String? = nil, picks: [String: String]? = nil) {
        let by = groupBy ?? self.groupBy
        var filters = picks ?? self.picks
        filters[by] = nil                          // grouped by it: its own filter is cleared
        Task {
            if let got = await ctx.ask("block.query",
                                       ["group_by": by, "where": filters],
                                       ctx.block["id"].string, false) {
                shown = got
            }
        }
    }

    private func toggle(_ dim: String, _ value: String) {
        var p = picks
        p[dim] = p[dim] == value ? nil : value     // tap the picked one again: every value
        requery(picks: p)
    }

    var body: some View {
        let groups = data["groups"].array
        let byLines = data["measure"].string != "files"
        let value: (PlayValue) -> Double = { byLines ? ($0["sum"].number ?? 0) : ($0["count"].number ?? 0) }
        let total = max(groups.map(value).reduce(0, +), 1)
        let top = max(groups.map(value).max() ?? 0, 1)
        VStack(alignment: .leading, spacing: 12) {
            if !data["info"]["about"].string.isEmpty {
                PlayInfoLine(text: "How to read this", info: data["info"]["about"].string)
            }
            PlayChipRow(title: "Group by", options: data["dimensions"].array.map(\.string),
                        picked: groupBy, all: nil,
                        info: "Picks what each row below is. All: everything that matches, in one row.") {
                requery(groupBy: $0)
            }
            // no filter on what the rows already are: grouped by layer, a layer
            // filter would only repeat the rows (and a set one is cleared)
            ForEach(data["options"].object.keys.sorted().filter { $0 != groupBy }, id: \.self) { dim in
                PlayChipRow(title: dim.capitalized, options: data["options"][dim].array.map(\.string),
                            picked: picks[dim] ?? "", all: "All", info: data["info"][dim].string) { toggle(dim, $0) }
            }
            if !picks.isEmpty {
                Button("Clear filters") { requery(picks: [:]) }
                    .font(.footnote)
                    .accessibilityIdentifier("pg-q-clear")
            }
            VStack(alignment: .leading, spacing: 10) {
                if groups.isEmpty { Text("Nothing matches.").foregroundColor(.secondary) }
                ForEach(Array(groups.enumerated()), id: \.offset) { _, g in
                    VStack(alignment: .leading, spacing: 4) {
                        HStack(alignment: .firstTextBaseline) {
                            Text(verbatim: g["key"].string.isEmpty ? "(none)" : g["key"].string)
                                .lineLimit(2)
                            Spacer(minLength: 8)
                            Text(Int(value(g)), format: .number).monospacedDigit().fontWeight(.semibold)
                            Text(verbatim: "\(Int((value(g) / total * 100).rounded()))%")
                                .monospacedDigit().font(.caption).foregroundColor(.secondary)
                                .frame(width: 38, alignment: .trailing)
                        }
                        GeometryReader { geo in
                            ZStack(alignment: .leading) {
                                Capsule().fill(Color.secondary.opacity(0.15))
                                Capsule().fill(Color.accentColor)
                                    .frame(width: max(4, geo.size.width * value(g) / top))
                            }
                        }
                        .frame(height: 6)
                    }
                }
                if groups.count > 1 {
                    HStack {
                        Text("Total").foregroundColor(.secondary)
                        Spacer()
                        Text(Int(total), format: .number).monospacedDigit().foregroundColor(.secondary)
                    }
                    .font(.footnote)
                }
            }
            .padding(12)
            .background(RoundedRectangle(cornerRadius: 12).fill(Color.secondary.opacity(0.08)))
        }
    }
}

/// An i that says what something means, in an alert (iOS 16: no popover sizing).
struct PlayInfoButton: View {
    let title: String
    let info: String
    @State private var shown = false
    var body: some View {
        Button { shown = true } label: { Image(systemName: "info.circle").font(.caption) }
            .buttonStyle(.borderless)
            .accessibilityLabel("What \(title) means")
            .alert(title, isPresented: $shown) { Button("OK", role: .cancel) {} } message: { Text(verbatim: info) }
    }
}

/// A line with an i, for what a whole block means.
struct PlayInfoLine: View {
    let text: String
    let info: String
    var body: some View {
        HStack(spacing: 4) {
            Text(verbatim: text).font(.footnote).foregroundColor(.secondary)
            PlayInfoButton(title: text, info: info)
        }
    }
}

/// One New button for several kinds (a timer or a counter): its menu picks
/// the kind, then a form asks for what that kind needs (the server's inputs).
struct PlayCreate: View {
    let ctx: PlayBlockContext
    @State private var form: PlayRowForm?

    private func open(_ o: PlayValue) {
        let action = o["action"].string
        form = PlayRowForm(title: "New \(o["label"].string.lowercased())",
                           fields: o["inputs"].array, start: .obj([:])) { values in
            ctx.act(action, values, nil)
        }
    }

    var body: some View {
        let options = ctx.data["options"].array
        let label = Label(ctx.block["submit"].string.isEmpty ? "New" : ctx.block["submit"].string, systemImage: "plus")
            .font(.headline)
        Group {
            if options.count == 1 {
                // one kind (Add task): straight to its form, no menu to pick from first
                Button { open(options[0]) } label: { label }
            } else {
                Menu {
                    ForEach(Array(options.enumerated()), id: \.offset) { _, o in
                        Button(o["label"].string) { open(o) }
                            .accessibilityIdentifier("pg-create-\(o["action"].string)")
                    }
                } label: { label }
            }
        }
        .accentProminent()
        .accessibilityIdentifier("pg-create")
        .sheet(item: $form) { PlayRowFormSheet(form: $0) }
    }
}

/// A labelled row of toggle chips that scrolls sideways: one picked at a
/// time, filled when picked. `all` names a first chip meaning "no filter"
/// (its value is ""); nil when one must always be picked (a grouping).
struct PlayChipRow: View {
    let title: String
    let options: [String]
    let picked: String
    let all: String?
    /// what this row means, behind an i beside its title ("" = no i)
    var info: String = ""
    let tap: (String) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 4) {
                Text(verbatim: title).font(.caption).foregroundColor(.secondary).textCase(.uppercase)
                if !info.isEmpty { PlayInfoButton(title: title, info: info) }
            }
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 8) {
                    if let all { chip(all, value: "", on: picked.isEmpty) }
                    ForEach(options, id: \.self) { chip($0 == "all" ? "All" : $0, value: $0, on: picked == $0) }
                }
            }
        }
    }

    private func chip(_ label: String, value: String, on: Bool) -> some View {
        Button { tap(value) } label: {
            Text(verbatim: label)
                .font(.subheadline)
                .lineLimit(1)
                .padding(.horizontal, 12).padding(.vertical, 6)
                .foregroundColor(on ? Theme.onAccent : .primary)
                .background(Capsule().fill(on ? Color.accentColor : Color.secondary.opacity(0.15)))
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(on ? .isSelected : [])
    }
}

/// One month of rows against columns (the Mac's `blocks.PeriodGrid`): the
/// month moved with the arrows, a cell saved when submitted (one record per
/// month and row, in the block's own set), pre-filled cells muted, the
/// `colour` column green at or above zero and red below, a totals row.
struct PlayPeriodGrid: View {
    let ctx: PlayBlockContext
    @State private var shown: PlayValue?
    @State private var typed: [String: String] = [:]
    /// Edit (the switch at the top): the rows themselves, changed in place
    @State private var editing = false
    @State private var names: [String: String] = [:]
    @State private var newRow = ""
    @State private var editingRow: PlayValue?
    @State private var removing: PlayValue?

    private var rowsSet: String { data["rows_set"].string }

    /// An action on the rows' record set (the categories), then the month again.
    private func inRows(_ action: String, _ values: [String: Any], _ rowId: String?) {
        Task {
            if await ctx.askIn(rowsSet, action, values, rowId) != nil { load(data["period"].string) }
        }
    }

    private func rename(_ row: PlayValue) {
        let text = (names[row["id"].string] ?? "").trimmingCharacters(in: .whitespaces)
        guard !text.isEmpty, text != row["label"].string else { return }
        inRows("rows.update", [data["label_field"].string: text], row["id"].string)
    }

    private func addRow() {
        let name = newRow.trimmingCharacters(in: .whitespaces)
        guard !name.isEmpty else { return }
        var values: [String: Any] = [data["label_field"].string: name]
        if !data["active_field"].string.isEmpty { values[data["active_field"].string] = true }
        newRow = ""
        inRows("rows.add", values, nil)
    }

    private var data: PlayValue { shown ?? ctx.data }

    private static func fmt(_ v: PlayValue) -> String {
        guard let n = v.number else { return "" }
        return n == n.rounded() ? String(Int(n)) : String(format: "%.2f", n)
    }

    private func load(_ period: String) {
        Task {
            if let got = await ctx.ask("block.query", ["period": period], ctx.block["id"].string, false) {
                shown = got
                typed = [:]
            }
        }
    }

    private func move(_ months: Int) {
        let p = data["period"].string
        guard p.count >= 7, let y = Int(p.prefix(4)), let m = Int(p.dropFirst(5).prefix(2)) else { return }
        let n = y * 12 + (m - 1) + months
        load(String(format: "%04d-%02d", n / 12, n % 12 + 1))
    }

    private func saveNote(_ row: PlayValue) {
        let key = data["note"].string
        let text = (typed[row["id"].string + "/~note"] ?? "").trimmingCharacters(in: .whitespaces)
        Task {
            let got = row["entry"].string.isEmpty
                ? await ctx.ask("rows.add", ["period": data["period"].string, "row": row["id"].string, key: text],
                                nil, false)
                : await ctx.ask("rows.update", [key: text], row["entry"].string, false)
            if got != nil { load(data["period"].string) }
        }
    }

    private func save(_ row: PlayValue, _ key: String) {
        let text = (typed[row["id"].string + "/" + key] ?? "").trimmingCharacters(in: .whitespaces)
        let value: Any = text.isEmpty ? NSNull() : text
        Task {
            var got: PlayValue?
            if !row["entry"].string.isEmpty {
                got = await ctx.ask("rows.update", [key: value], row["entry"].string, false)
            } else {
                var body: [String: Any] = ["period": data["period"].string, "row": row["id"].string]
                for c in data["columns"].array where !c["computed"].bool {
                    if let n = row["values"][c["key"].string].number { body[c["key"].string] = n }
                }
                body[key] = value
                got = await ctx.ask("rows.add", body, nil, false)
            }
            if got != nil { load(data["period"].string) }
        }
    }

    var body: some View {
        let cols = data["columns"].array
        let colour = data["colour"].string
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Button { move(-1) } label: { Image(systemName: "chevron.left") }.accessibilityIdentifier("pg-grid-prev")
                Text(verbatim: data["period"].string).font(.headline).monospacedDigit()
                Button { move(1) } label: { Image(systemName: "chevron.right") }.accessibilityIdentifier("pg-grid-next")
                if !data["currency"].string.isEmpty {
                    Text(verbatim: "Amounts in " + data["currency"].string).font(.caption).foregroundColor(.secondary)
                }
                Spacer()
                if data["editable"].bool {
                    Button(editing ? "Done" : "Edit") { withAnimation { editing.toggle(); names = [:] } }
                        .accessibilityIdentifier("pg-grid-edit")
                }
            }
            ScrollView(.horizontal) {
                Grid(alignment: .leading, horizontalSpacing: 10, verticalSpacing: 6) {
                    GridRow {
                        Text(verbatim: "")
                        ForEach(Array(cols.enumerated()), id: \.offset) { _, c in
                            Text(verbatim: c["label"].string).font(.caption.bold()).foregroundColor(.secondary)
                        }
                    }
                    ForEach(Array(data["rows"].array.enumerated()), id: \.offset) { _, row in
                        GridRow {
                            if editing {
                                TextField("Name", text: Binding(
                                    get: { names[row["id"].string] ?? row["label"].string },
                                    set: { names[row["id"].string] = $0 }))
                                    .textFieldStyle(.roundedBorder)
                                    .frame(minWidth: 110)
                                    .onSubmit { rename(row) }
                                    .accessibilityIdentifier("pg-grid-name")
                            } else {
                                Text(verbatim: row["label"].string)
                            }
                            ForEach(Array(cols.enumerated()), id: \.offset) { _, c in
                                let key = c["key"].string
                                let v = row["values"][key]
                                if c["computed"].bool {
                                    Text(verbatim: Self.fmt(v)).monospacedDigit()
                                        .foregroundColor(key == colour && v.number != nil
                                                         ? ((v.number ?? 0) >= 0 ? .green : .red) : .primary)
                                } else {
                                    TextField("", text: Binding(
                                        get: { typed[row["id"].string + "/" + key] ?? Self.fmt(v) },
                                        set: { typed[row["id"].string + "/" + key] = $0 }))
                                        .keyboardType(.numbersAndPunctuation)   // it has a Return key
                                        .frame(width: 80)
                                        .textFieldStyle(.roundedBorder)
                                        .foregroundColor(row["filled"][key].bool ? .secondary : .primary)
                                        .onSubmit { save(row, key) }
                                }
                            }
                            if !data["note"].string.isEmpty {
                                TextField("Note", text: Binding(
                                    get: { typed[row["id"].string + "/~note"] ?? row["note"].string },
                                    set: { typed[row["id"].string + "/~note"] = $0 }))
                                    .frame(width: 140)
                                    .textFieldStyle(.roundedBorder)
                                    .onSubmit { saveNote(row) }
                                    .accessibilityIdentifier("pg-grid-note")
                            }
                            if editing {
                                Button { editingRow = row } label: { Image(systemName: "ellipsis.circle") }
                                    .buttonStyle(.borderless)
                                    .accessibilityLabel("This row's other fields")
                                Button { removing = row } label: {
                                    Image(systemName: "minus.circle.fill").foregroundColor(.red)
                                }
                                .buttonStyle(.borderless)
                                .accessibilityLabel("Remove this row")
                            }
                        }
                    }
                    if !data["totals"].isNull {
                        GridRow {
                            Text("Total").bold()
                            ForEach(Array(cols.enumerated()), id: \.offset) { _, c in
                                let v = data["totals"][c["key"].string]
                                Text(verbatim: Self.fmt(v)).bold().monospacedDigit()
                                    .foregroundColor(c["key"].string == colour && v.number != nil
                                                     ? ((v.number ?? 0) >= 0 ? .green : .red) : .primary)
                            }
                        }
                    }
                }
            }
            if editing {
                // switched-off rows: shown only here, to switch one back on (…)
                ForEach(Array(data["inactive"].array.enumerated()), id: \.offset) { _, row in
                    HStack {
                        Text(verbatim: row["label"].string + " (off)").foregroundColor(.secondary)
                        Spacer()
                        Button { editingRow = row } label: { Image(systemName: "ellipsis.circle") }
                            .buttonStyle(.borderless)
                        Button { removing = row } label: {
                            Image(systemName: "minus.circle.fill").foregroundColor(.red)
                        }
                        .buttonStyle(.borderless)
                    }
                    .font(.subheadline)
                }
                HStack {
                    TextField("A new row's name", text: $newRow)
                        .textFieldStyle(.roundedBorder)
                        .onSubmit(addRow)
                        .accessibilityIdentifier("pg-grid-add-name")
                    Button("Add row", action: addRow).disabled(newRow.trimmingCharacters(in: .whitespaces).isEmpty)
                }
            }
            if data["bars"].array.count == 2 { bars }
        }
        .sheet(item: Binding(get: { editingRow.map { PlayEditing(item: $0) } }, set: { editingRow = $0?.item })) { e in
            PlayEditSheet(ctx: PlayBlockContext(
                block: ctx.block, data: .null, fields: ctx.fieldsOf(rowsSet),
                act: { action, values, rowId in inRows(action, values, rowId) }), item: e.item)
        }
        .confirmationDialog("Remove \(removing?["label"].string ?? "this row")?",
                            isPresented: Binding(get: { removing != nil }, set: { if !$0 { removing = nil } }),
                            titleVisibility: .visible) {
            Button("Remove", role: .destructive) {
                if let r = removing { inRows("rows.delete", [:], r["id"].string) }
                removing = nil
            }
        } message: {
            Text("Its past months still count in the year totals.")
        }
    }

    /// Per row its budget (grey) against its actual (green at most the budget,
    /// red above it), both on one scale (the Mac's `_PairBars`).
    @ViewBuilder private var bars: some View {
        let pair = data["bars"].array.map(\.string)
        let rows = data["rows"].array
        let top = max(rows.flatMap { r in pair.map { abs(r["values"][$0].number ?? 0) } }.max() ?? 0, 1)
        VStack(alignment: .leading, spacing: 6) {
            ForEach(Array(rows.enumerated()), id: \.offset) { _, row in
                let budget = row["values"][pair[0]].number ?? 0
                let actual = row["values"][pair[1]].number
                HStack {
                    Text(verbatim: row["label"].string).font(.caption).frame(width: 110, alignment: .leading)
                    GeometryReader { geo in
                        VStack(alignment: .leading, spacing: 2) {
                            Rectangle().fill(Color.secondary.opacity(0.5))
                                .frame(width: geo.size.width * max(budget, 0) / top, height: 7)
                            Rectangle().fill((actual ?? 0) > budget ? Color.red : Color.green)
                                .frame(width: geo.size.width * max(actual ?? 0, 0) / top, height: 7)
                        }
                    }
                    .frame(height: 16)
                    .accessibilityIdentifier("pg-grid-bar")
                }
            }
        }
    }
}

/// Sums by month as bars or lines (the Mac's `blocks.TimeChart`), one colour
/// per series, with its key.
struct PlayTimeChart: View {
    let ctx: PlayBlockContext

    private struct Point: Identifiable {
        let series: String
        let month: String
        let value: Double
        var id: String { series + month }
    }

    var body: some View {
        let months = ctx.data["months"].array.map(\.string)
        let points = ctx.data["series"].array.flatMap { s in
            s["values"].array.enumerated().compactMap { i, v -> Point? in
                i < months.count ? Point(series: s["label"].string, month: String(months[i].suffix(5)),
                                         value: v.number ?? 0) : nil
            }
        }
        VStack(alignment: .leading, spacing: 6) {
            if !ctx.block["label"].string.isEmpty { Text(verbatim: ctx.block["label"].string).font(.headline) }
            Chart(points) { p in
                if ctx.data["style"].string == "lines" {
                    LineMark(x: .value("Month", p.month), y: .value("Sum", p.value))
                        .foregroundStyle(by: .value("Series", p.series))
                } else {
                    BarMark(x: .value("Month", p.month), y: .value("Sum", p.value))
                        .foregroundStyle(by: .value("Series", p.series))
                        .position(by: .value("Series", p.series))
                }
            }
            .frame(height: 200)
        }
    }
}

/// What stands out in a period grid's months (the Mac's `blocks.Flags`): a
/// heading per check, a line per row, the amount coloured over / under.
struct PlayFlags: View {
    let ctx: PlayBlockContext

    private static func fmt(_ v: PlayValue) -> String {
        guard let n = v.number else { return "" }
        return n == n.rounded() ? String(Int(n)) : String(format: "%.2f", n)
    }

    var body: some View {
        let sections = ctx.data["sections"].array
        VStack(alignment: .leading, spacing: 6) {
            if !ctx.block["label"].string.isEmpty { Text(verbatim: ctx.block["label"].string).font(.headline) }
            if sections.isEmpty {
                Text("Nothing to flag yet.").foregroundColor(.secondary)
            }
            ForEach(Array(sections.enumerated()), id: \.offset) { _, s in
                Text(verbatim: s["title"].string).font(.subheadline.bold())
                if s["lines"].array.isEmpty {
                    Text("Nothing here.").font(.footnote).foregroundColor(.secondary)
                }
                ForEach(Array(s["lines"].array.enumerated()), id: \.offset) { _, x in
                    HStack(alignment: .firstTextBaseline) {
                        Text(verbatim: x["label"].string + ": " + x["detail"].string).font(.footnote)
                        Spacer()
                        Text(verbatim: PlayBlocks.money(Self.fmt(x["amount"]), ctx.data["currency"].string))
                            .font(.footnote.bold()).monospacedDigit()
                            .foregroundColor(x["tone"].string == "over" ? .red
                                             : x["tone"].string == "under" ? .green : .primary)
                    }
                    .accessibilityIdentifier("pg-flag")
                }
            }
        }
    }
}

/// One item of a queue at a time (the Mac's `blocks.PickQueue`): its text,
/// the app's guess AFTER it, the options as buttons and Skip; at the end of a
/// batch, Keep going, and Learn again once an answer said enough arrived.
struct PlayPickQueue: View {
    let ctx: PlayBlockContext
    @State private var shown: PlayValue?
    @State private var index = 0
    @State private var taught = 0
    @State private var due = false

    private var data: PlayValue { shown ?? ctx.data }

    @State private var shownAnswer = false
    /// what the last re-learn did (the Mac's `relearned`)
    @State private var note = ""

    private func pick(_ item: PlayValue, _ n: Int) {
        Task {
            var values: [String: Any] = item["send"].object.mapValues(\.any)
            let optionValues = data["option_values"].array
            values[data["pick_key"].string.isEmpty ? "label" : data["pick_key"].string] =
                n < optionValues.count ? optionValues[n].any : data["options"].array[n].string
            if let got = await ctx.ask(data["pick"].string, values, nil, false) {
                taught += 1
                due = due || got["retrain_due"].bool
                index += 1
                shownAnswer = false
            }
        }
    }

    private func more() {
        Task {
            if let got = await ctx.ask("block.query", [:], ctx.block["id"].string, false) {
                shown = got
                index = 0
            }
        }
    }

    private func again() {
        Task {
            if let got = await ctx.ask(data["again"].string, ["kind": data["kind"].string], nil, false) {
                due = false
                note = got["result"].isNull ? "Nothing new to learn from yet."
                    : got["result"]["promoted"].bool ? "Learned. The new version is better, so it's the one in use."
                    : "Learned, but the old version was better, so it's kept."
            }
        }
    }

    var body: some View {
        let items = data["items"].array
        let total = Int(data["labelled"].number ?? 0) + taught
        VStack(alignment: .leading, spacing: 10) {
            if total > 0 && (data["pick_key"].string.isEmpty || data["pick_key"].string == "label") {
                Text(verbatim: "\(total) taught").font(.caption).foregroundColor(.secondary)
                    .accessibilityIdentifier("pg-queue-total")
            }
            if index < items.count {
                let item = items[index]
                // progress through THIS batch: a bar that never visibly moves is worse than none
                ProgressView(value: Double(index), total: Double(max(items.count, 1)))
                    .accessibilityIdentifier("pg-queue-progress")
                Text(verbatim: ctx.block["prompt"].string.isEmpty ? "What kind of thing is this?"
                     : ctx.block["prompt"].string).font(.footnote).foregroundColor(.secondary)
                Text(verbatim: item["text"].string).font(.title3.weight(.semibold))
                    .accessibilityIdentifier("pg-queue-text")
                if !item["suggestion"].string.isEmpty {
                    Text(verbatim: (data["reveal"].bool ? "from " : "the app guesses ") + item["suggestion"].string)
                        .font(.caption2).foregroundColor(.secondary)
                }
                if data["reveal"].bool && !shownAnswer {
                    Button("Show answer") { shownAnswer = true }.accentProminent()
                } else {
                    if data["reveal"].bool {
                        Text(verbatim: item["answer"].string).accessibilityIdentifier("pg-queue-answer")
                    }
                    LazyVGrid(columns: [GridItem(.adaptive(minimum: 80), spacing: 8)], spacing: 8) {
                        ForEach(Array(data["options"].array.map(\.string).enumerated()), id: \.offset) { n, option in
                            Button { pick(item, n) } label: {
                                Text(verbatim: option).frame(maxWidth: .infinity).padding(.vertical, 8)
                            }
                            .buttonStyle(.bordered)
                        }
                    }
                    if !data["reveal"].bool {
                        Button("Skip, I'm not sure") { index += 1 }.font(.footnote)
                    }
                }
            } else {
                Text(verbatim: taught > 0 ? "\(taught) taught this round" : "Nothing needs you right now")
                if Int(data["remaining"].number ?? 0) > 0 {
                    Text(verbatim: "\(Int(data["remaining"].number ?? 0)) more waiting")
                        .font(.footnote).foregroundColor(.secondary)
                }
                if !note.isEmpty {
                    Text(verbatim: note).font(.caption).foregroundColor(.secondary)
                }
                HStack {
                    Button("Keep going") { more() }.buttonStyle(.bordered)
                    if due && !data["again"].string.isEmpty {
                        Button("Learn again") { again() }.accentProminent()
                    }
                }
            }
        }
    }
}

/// The timers' totals (the Mac's `blocks.SessionTotals`, the old Stats view):
/// a period picked, four tiles, a tick per active timer (none ticked = all)
/// and Export CSV, shared as the text the server made for these totals.
struct PlaySessionTotals: View {
    let ctx: PlayBlockContext
    @State private var shown: PlayValue?
    @State private var picked: Set<Int>?

    private var data: PlayValue { shown ?? ctx.data }
    private var ticked: Set<Int> { picked ?? Set(data["picked"].array.compactMap { $0.number.map { Int($0) } }) }

    private func requery(period: String? = nil, ticks: Set<Int>? = nil) {
        let p = period ?? data["period"].string
        let t = ticks ?? ticked
        Task {
            if let got = await ctx.ask("block.query", ["period": p, "timers": Array(t).sorted()],
                                       ctx.block["id"].string, false) {
                shown = got
                picked = t
            }
        }
    }

    private static func clock(_ secs: Int) -> String {
        String(format: "%d:%02d:%02d", secs / 3600, secs % 3600 / 60, secs % 60)
    }

    /// The old top bar's words for today (the Mac's `blocks.today_line`).
    static func today(_ t: PlayValue) -> String {
        if t.isNull { return "" }
        let money: (PlayValue) -> String = { e in
            PlayBlocks.money(String(format: "%.2f", e["amount"].number ?? 0), e["currency"].string)
        }
        var parts = ["Today: " + clock(Int(t["seconds"].number ?? 0))]
        let counted = Int(t["counted"].number ?? 0)
        if counted != 0 { parts.append("\(counted) counted") }
        parts += t["earned"].array.map { money($0) + " earned" }
        parts += t["owed"].array.map { "you owe " + money($0) }
        if t["running"].bool { parts.append("Running") }
        return parts.joined(separator: " \u{00B7} ")
    }

    var body: some View {
        let earned = data["earnings"].array.map { e in
            PlayBlocks.money(String(format: "%.2f", e["amount"].number ?? 0), e["currency"].string)
        }.joined(separator: " \u{00B7} ")
        VStack(alignment: .leading, spacing: 10) {
            if !ctx.block["label"].string.isEmpty { Text(verbatim: ctx.block["label"].string).font(.headline) }
            Picker("Period", selection: Binding(get: { data["period"].string }, set: { requery(period: $0) })) {
                ForEach(data["periods"].array, id: \.self) { p in
                    Text(verbatim: p["label"].string).tag(p["key"].string)
                }
            }
            .pickerStyle(.segmented)
            if !Self.today(data["today"]).isEmpty {
                Text(verbatim: Self.today(data["today"])).font(.caption).foregroundColor(.secondary)
            }
            LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 8) {
                tile("Tracked time", Self.clock(Int(data["seconds"].number ?? 0)))
                tile("Earnings", earned.isEmpty ? "\u{2014}" : earned)
                tile("Timers", String(Int(data["timers"].number ?? 0)))
                tile("Sessions", String(Int(data["sessions"].number ?? 0)))
            }
            if !data["timer_list"].array.isEmpty {
                Text("Timers counted (none ticked = all)").font(.caption).foregroundColor(.secondary)
            }
            ForEach(data["timer_list"].array, id: \.self) { t in
                let id = Int(t["id"].number ?? 0)
                Toggle(isOn: Binding(get: { ticked.contains(id) }, set: { on in
                    var next = ticked
                    if on { next.insert(id) } else { next.remove(id) }
                    requery(ticks: next)
                })) {
                    HStack {
                        if let c = PlayFormat.colour(t["color"].string) { Circle().fill(c).frame(width: 8, height: 8) }
                        Text(verbatim: t["title"].string)
                    }
                }
                .accessibilityIdentifier("pg-totals-tick-\(id)")
            }
            if !data["csv"].isNull {
                ShareLink(item: data["csv"].string, preview: SharePreview(data["filename"].string)) {
                    Label("Export CSV", systemImage: "square.and.arrow.up")
                }
                .accessibilityIdentifier("pg-totals-export")
            }
        }
    }

    private func tile(_ label: String, _ value: String) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(label).font(.caption).foregroundColor(.secondary)
            Text(verbatim: value).font(.headline).monospacedDigit()
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 8).stroke(Color.secondary.opacity(0.3)))
    }
}


/// Photo Finder's folders (on the hub): each with its photo count and Remove,
/// Read new photos and Find faces. A folder is added on the computer that has it.
struct PlayPhotoSources: View {
    let ctx: PlayBlockContext
    @EnvironmentObject var api: APIClient
    @ObservedObject private var phone = PhonePhotos.shared
    @State private var removing: PlayValue?

    /// this phone's own source, if it has added its photos
    private var mine: PlayValue? {
        ctx.data["sources"].array.first { $0["kind"].string == "phone" && $0["device"].string == APIClient.deviceID }
    }

    private func run(_ name: String, _ st: PlayValue) -> String? {
        if st["running"].bool {
            let total = Int(st["total"].number ?? 0)
            return total > 0 ? "\(name): \(Int(st["done"].number ?? 0)) of \(total)" : "\(name): starting"
        }
        return st["stopped"].string == "paused" ? "\(name): paused" : nil
    }

    var body: some View {
        let counts = ctx.data["counts"]
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text(verbatim: "\(Int(counts["photos"].number ?? 0)) photos, \(Int(counts["faces"].number ?? 0)) faces")
                    .font(.subheadline)
                Spacer()
                if !ctx.data["info"].string.isEmpty { PlayInfoButton(title: "Photo Finder", info: ctx.data["info"].string) }
            }
            ForEach(Array(ctx.data["sources"].array.enumerated()), id: \.offset) { _, src in
                HStack {
                    Image(systemName: src["kind"].string == "phone" ? "iphone" : "folder")
                    Text(verbatim: src["label"].string.isEmpty ? src["path"].string : src["label"].string)
                    Spacer()
                    Text(verbatim: "\(Int(src["photos"].number ?? 0))").foregroundColor(.secondary).monospacedDigit()
                    Button(role: .destructive) { removing = src } label: { Image(systemName: "minus.circle") }
                        .buttonStyle(.borderless)
                }
            }
            if ctx.data["sources"].array.isEmpty {
                Text("Nothing added yet. Add this phone's photos here; a folder on a computer is added there.")
                    .font(.footnote).foregroundColor(.secondary)
            }
            // this phone's photos: added from here, all of them or the ones chosen
            if let mine, mine["access"].string != "denied" {
                if mine["access"].string == "limited" {
                    Button("Choose more photos") { phone.chooseMore(api: api) }.buttonStyle(.bordered)
                }
            } else {
                Button {
                    Task { await phone.connect(api: api); await PlaygroundStore.shared.refreshView(ctx.tab, api: api) }
                } label: {
                    Label("Add this phone's photos", systemImage: "iphone").frame(maxWidth: .infinity)
                }
                .accentProminent()
                .disabled(phone.running)
                .accessibilityIdentifier("pg-photo-add-phone")
            }
            if let mine, mine["access"].string != "denied" {
                Toggle(isOn: Binding(get: { phone.autoSend }, set: {
                    phone.autoSend = $0
                    PhonePhotos.scheduleBackground()
                })) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Send new photos on their own")
                        Text(verbatim: "\(phone.rulesLine.prefix(1).uppercased())\(phone.rulesLine.dropFirst()). Change it in Settings > Photo Finder.")
                            .font(.caption).foregroundColor(.secondary)
                    }
                }
                .accessibilityIdentifier("pg-photo-autosend")
            }
            if let note = phone.note { Text(verbatim: note).font(.caption).foregroundColor(.secondary) }
            HStack {
                Button("Read new photos") { ctx.act("photo.index", [:], nil) }.buttonStyle(.bordered)
                Button("Look inside") { ctx.act("photo.faces", [:], nil) }.buttonStyle(.bordered)
                    .disabled(!ctx.data["face_models"].bool)
            }
            let runs = [run("Reading", ctx.data["index"]), run("Faces", ctx.data["faces"])].compactMap { $0 }
            if !runs.isEmpty { Text(verbatim: runs.joined(separator: " · ")).font(.caption).foregroundColor(.secondary) }
        }
        .confirmationDialog("Remove \(removing?["label"].string ?? "this folder") from Photo Finder?",
                            isPresented: Binding(get: { removing != nil }, set: { if !$0 { removing = nil } }),
                            titleVisibility: .visible) {
            Button("Remove", role: .destructive) {
                if let r = removing {
                    if r["kind"].string == "phone" && r["device"].string == APIClient.deviceID { phone.forgetSent() }
                    ctx.act("photo.source_remove", [:], r["id"].string)
                }
                removing = nil
            }
        } message: { Text("What was read from it is forgotten; the photos stay where they are.") }
        // new photos since last time go to the PC when the tab opens (and iOS still allows it)
        .task(id: mine?["id"].string ?? "") {
            guard let mine, mine["access"].string != "denied" else { return }
            let st = phone.status
            if PhonePhotos.access(st) != mine["access"].string { await phone.report(st, api: api) }
            await phone.autoSync(api: api)          // only when switched on, on Wi-Fi, battery allowing
        }
    }
}

/// Find by a picture: a picture from this phone, then a person (the face in
/// it) or an object circled with a finger; the folders and a period to look
/// in, and the best photos as thumbnails.
struct PlayFaceSearch: View {
    let ctx: PlayBlockContext
    @EnvironmentObject var api: APIClient
    @State private var item: PhotosPickerItem?
    @State private var picked: Set<String>?
    @State private var period = "all"
    @State private var results: [PlayValue] = []
    @State private var note: String?
    @State private var busy = false
    @State private var thumbs: [String: UIImage] = [:]
    @State private var chosen: PlayPicture?

    private static let periods = [("week", "Last week"), ("month", "Last month"), ("year", "Last year"), ("all", "Any time")]

    private func search(_ data: Data, object: Bool, points: [[Double]]?) {
        let sources = Array(picked ?? Set(ctx.data["sources"].array.map { $0["id"].string })).sorted()
        busy = true
        Task {
            defer { busy = false }
            do {
                let raw = try await api.searchByPicture(image: data, object: object, points: points, sources: sources,
                                                        period: period, k: Int(ctx.data["k"].number ?? 10))
                let v = try JSONDecoder().decode(PlayValue.self, from: raw)
                results = v["photos"].array
                let left = Int(v["undated_left_out"].number ?? 0)
                note = results.isEmpty ? (object ? "No photos with that object." : "No photos with that face.") :
                    "\(results.count) found" + (left > 0 ? " · \(left) without a date left out" : "")
                for p in results where thumbs[p["id"].string] == nil {
                    if let d = try? await api.request("/photos/thumb/\(p["id"].string)"), let img = UIImage(data: d) {
                        thumbs[p["id"].string] = img
                    }
                }
            } catch {
                let said = (error as? APIError)?.serverSentence
                if let said, !object, said.lowercased().contains("no face") {
                    note = said + " To find a thing rather than a person, choose the picture again and pick An object."
                } else {
                    note = said ?? "\(Hub.the) couldn't search right now."
                }
            }
        }
    }

    var body: some View {
        let sources = ctx.data["sources"].array
        VStack(alignment: .leading, spacing: 10) {
            if !sources.isEmpty {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 6) {
                        ForEach(Array(sources.enumerated()), id: \.offset) { _, s in
                            let id = s["id"].string
                            let on = (picked ?? Set(sources.map { $0["id"].string })).contains(id)
                            Button {
                                var set = picked ?? Set(sources.map { $0["id"].string })
                                if on { set.remove(id) } else { set.insert(id) }
                                picked = set
                            } label: {
                                Label(s["label"].string, systemImage: s["kind"].string == "phone" ? "iphone" : "folder")
                                    .font(.subheadline)
                                    .padding(.horizontal, 10).padding(.vertical, 6)
                                    .foregroundColor(on ? Theme.onAccent : .primary)
                                    .background(Capsule().fill(on ? Color.accentColor : Color.secondary.opacity(0.15)))
                            }
                            .buttonStyle(.plain)
                        }
                    }
                }
            }
            Picker("When", selection: $period) {
                ForEach(Self.periods, id: \.0) { Text($0.1).tag($0.0) }
            }
            .pickerStyle(.segmented)
            PhotosPicker(selection: $item, matching: .images) {
                Label(busy ? "Searching…" : "Choose a picture", systemImage: "photo.badge.magnifyingglass")
                    .frame(maxWidth: .infinity)
            }
            .accentProminent()
            .disabled(busy || sources.isEmpty)
            .accessibilityIdentifier("pg-face-choose")
            .onChange(of: item) { new in
                guard let new else { return }
                Task {
                    if let data = try? await new.loadTransferable(type: Data.self), let img = UIImage(data: data) {
                        chosen = PlayPicture(image: img, original: data)
                    }
                    item = nil
                }
            }
            if sources.isEmpty {
                Text("Add photos to look in first: this phone's photos or a folder, under Folders below.")
                    .font(.footnote).foregroundColor(.secondary)
            }
            if let note { Text(verbatim: note).font(.footnote).foregroundColor(.secondary) }
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 100), spacing: 8)], spacing: 8) {
                ForEach(Array(results.enumerated()), id: \.offset) { _, p in
                    VStack(spacing: 3) {
                        Group {
                            if let img = thumbs[p["id"].string] {
                                Image(uiImage: img).resizable().scaledToFill()
                            } else {
                                Rectangle().fill(Color.secondary.opacity(0.15))
                            }
                        }
                        .frame(width: 100, height: 100).clipShape(RoundedRectangle(cornerRadius: 8))
                        Text(verbatim: (p["taken"].string.isEmpty ? "no date" : String(p["taken"].string.prefix(10)))
                             + " · " + p["match"].string)
                            .font(.caption2).foregroundColor(.secondary).lineLimit(1)
                    }
                }
            }
        }
        .sheet(item: $chosen) { pic in
            PlayCircleSheet(picture: pic, objects: ctx.data["objects"].bool) { object, points in
                chosen = nil
                if let data = pic.original ?? pic.image.jpegData(compressionQuality: 0.9) {
                    search(data, object: object, points: points)
                }
            }
        }
    }
}

/// A picture chosen for a search. `original` is the file as chosen: it is what
/// is sent, so its own orientation (and a HEIC's detail) reaches the PC
/// untouched; re-encoding a UIImage could leave a face on its side.
struct PlayPicture: Identifiable {
    let id = UUID()
    let image: UIImage
    var original: Data?
}

/// What to look for in the chosen picture: the person in it, or an object
/// circled with a finger (or the whole picture).
struct PlayCircleSheet: View {
    let picture: PlayPicture
    let objects: Bool
    let go: (_ object: Bool, _ points: [[Double]]?) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var object = true
    @State private var line: [CGPoint] = []          // 0..1 of the picture

    var body: some View {
        NavigationView {
            VStack(spacing: 12) {
                if objects {
                    Picker("Look for", selection: $object) {
                        Text("An object").tag(true)
                        Text("A person").tag(false)
                    }
                    .pickerStyle(.segmented)
                    .onChange(of: object) { _ in line = [] }
                }
                Text(object && objects ? "Draw around the object or the part of the picture to find."
                                       : "Draw around the person to pick them (or search for the largest face).")
                    .font(.footnote).foregroundColor(.secondary)
                GeometryReader { geo in
                    let fit = Self.fitted(picture.image.size, in: geo.size)
                    ZStack(alignment: .topLeading) {
                        Image(uiImage: picture.image).resizable().scaledToFit()
                            .frame(width: fit.width, height: fit.height)
                        if line.count > 1 {
                            Path { p in
                                p.addLines(line.map { CGPoint(x: $0.x * fit.width, y: $0.y * fit.height) })
                                if line.count > 2 { p.closeSubpath() }
                            }
                            .stroke(Color.accentColor, style: StrokeStyle(lineWidth: 3, lineCap: .round, lineJoin: .round))
                            .background(Path { p in
                                p.addLines(line.map { CGPoint(x: $0.x * fit.width, y: $0.y * fit.height) })
                                p.closeSubpath()
                            }.fill(Color.accentColor.opacity(0.15)))
                        }
                    }
                    .frame(width: fit.width, height: fit.height)
                    .contentShape(Rectangle())
                    .gesture(DragGesture(minimumDistance: 0).onChanged { g in
                        if g.translation == .zero { line = [] }
                        let p = CGPoint(x: min(max(g.location.x / fit.width, 0), 1),
                                        y: min(max(g.location.y / fit.height, 0), 1))
                        if let last = line.last, hypot(last.x - p.x, last.y - p.y) < 0.008 { return }
                        if line.count < 1500 { line.append(p) }
                    })
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                }
                let drawn = line.count >= 3 ? line.map { [Double($0.x), Double($0.y)] } : nil
                HStack {
                    Button("Clear") { line = [] }.buttonStyle(.bordered).disabled(line.isEmpty)
                    Spacer()
                    if object && objects {
                        Button("Whole picture") { go(true, nil) }.buttonStyle(.bordered)
                        Button("Search the line") { go(true, drawn) }
                            .accentProminent().disabled(drawn == nil)
                            .accessibilityIdentifier("pg-circle-search")
                    } else {
                        Button(drawn == nil ? "Search the largest face" : "Search this person") { go(false, drawn) }
                            .accentProminent()
                            .accessibilityIdentifier("pg-person-search")
                    }
                }
            }
            .padding()
            .navigationTitle("Find by picture")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } } }
        }
    }

    /// The picture's size when fitted inside `box`.
    static func fitted(_ size: CGSize, in box: CGSize) -> CGSize {
        guard size.width > 0, size.height > 0 else { return box }
        let f = min(box.width / size.width, box.height / size.height)
        return CGSize(width: size.width * f, height: size.height * f)
    }
}

/// Why a photo matched, in a line: who, when, where, the words it matched (the Mac's `photo_why`).
enum PlayPhotoWhy {
    static func line(_ why: PlayValue) -> String {
        let looks = why["looks_like"].string.isEmpty ? "" : "looks like \(why["looks_like"].string)"
        let bits = [looks, why["who"].array.map(\.string).joined(separator: ", "), why["when"].string,
                    why["where"].string, why["matched_text"].array.map(\.string).joined(separator: ", ")]
        let shown = bits.filter { !$0.isEmpty }.joined(separator: " · ")
        return shown.isEmpty ? "matched" : shown
    }
}

/// The one search box (Gil, 2026-12-03: "search with one prompt, image and
/// text"): words, a picture, or both. Words alone read as a time, a place, a
/// person; a picture adds what to look for (an object circled, or a person),
/// and words with it narrow where to look. The best photos, each saying why.
/// one chip of a More options row (a person, a folder): what is sent, what is shown
struct PlayChipItem: Hashable {
    let id: String
    let label: String
}

struct PlayPhotoSearch: View {
    let ctx: PlayBlockContext
    @EnvironmentObject var api: APIClient
    @Environment(\.scenePhase) private var phase
    @State private var words = ""
    @State private var results: [PlayValue] = []
    @State private var note: String?
    @State private var busy = false
    @State private var thumbs: [String: UIImage] = [:]
    @State private var item: PhotosPickerItem?
    @State private var chosen: PlayPicture?          // the circle sheet
    @State private var picture: PlayQuery?           // what the search will look for
    @State private var retryOnReturn = false
    @State private var failed: Set<String> = []
    @State private var viewing: PlayValue?
    @FocusState private var typing: Bool
    /// how many photos to bring back (Gil: "choose any value for k"), kept on this phone
    @AppStorage("photos.k") private var chosenK = 0
    // More options (Gil, 2026-12-06): folded, NOTHING set by default (the Mac's PhotoSearch.options)
    @State private var showOptions = false
    @State private var useFrom = false
    @State private var from = Date()
    @State private var useTo = false
    @State private var to = Date()
    @State private var pickedPeople: [String] = []
    @State private var anyPeople = false
    @State private var place = ""
    @State private var pickedFolders: [String] = []
    @State private var sort = "relevance"

    private static func day(_ d: Date) -> String {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX"); f.calendar = Calendar(identifier: .gregorian)
        f.dateFormat = "yyyy-MM-dd"
        return f.string(from: d)
    }

    /// the options set; {} when none is
    private var options: [String: Any] {
        var o: [String: Any] = [:]
        if useFrom { o["date_from"] = Self.day(from) }
        if useTo { o["date_to"] = Self.day(to) }
        if !pickedPeople.isEmpty {
            o["people"] = pickedPeople
            if pickedPeople.count > 1 { o["people_mode"] = anyPeople ? "any" : "all" }
        }
        let where_ = place.trimmingCharacters(in: .whitespaces)
        if !where_.isEmpty { o["places"] = [String(where_.prefix(60))] }
        if !pickedFolders.isEmpty { o["sources"] = pickedFolders }
        if sort != "relevance" { o["sort"] = sort }
        return o
    }

    /// what is set, one line, shown beside More options while folded too
    private var optionsLine: String {
        let o = options
        var bits: [String] = []
        if useFrom || useTo { bits.append("\(o["date_from"] as? String ?? "any time") to \(o["date_to"] as? String ?? "now")") }
        if !pickedPeople.isEmpty { bits.append((anyPeople && pickedPeople.count > 1 ? "with any of " : "with ") + pickedPeople.joined(separator: ", ")) }
        if let p = (o["places"] as? [String])?.first { bits.append("in \(p)") }
        if !pickedFolders.isEmpty { bits.append("\(pickedFolders.count) folder\(pickedFolders.count == 1 ? "" : "s")") }
        if sort == "newest" { bits.append("newest first") } else if sort == "oldest" { bits.append("oldest first") }
        return bits.joined(separator: " · ")
    }

    private func clearOptions() {
        useFrom = false; useTo = false; pickedPeople = []; anyPeople = false
        place = ""; pickedFolders = []; sort = "relevance"
    }

    private func chips(_ items: [PlayChipItem], picked: Binding<[String]>, key: String) -> some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 6) {
                ForEach(items, id: \.id) { item in
                    let on = picked.wrappedValue.contains(item.id)
                    Button {
                        if on { picked.wrappedValue.removeAll { $0 == item.id } } else { picked.wrappedValue.append(item.id) }
                    } label: {
                        Text(verbatim: item.label).font(.footnote)
                            .padding(.horizontal, 10).padding(.vertical, 4)
                            .background(Capsule().fill(on ? Color.accentColor : Color.secondary.opacity(0.15)))
                            .foregroundColor(on ? Theme.onAccent : .primary)
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("pg-photo-\(key)-\(item.id)")
                }
            }
        }
    }

    private var optionsPanel: some View {
        VStack(alignment: .leading, spacing: 8) {
            Toggle("From", isOn: $useFrom).accessibilityIdentifier("pg-photo-from-on")
            if useFrom { DatePicker("From", selection: $from, displayedComponents: .date).labelsHidden() }
            Toggle("To", isOn: $useTo).accessibilityIdentifier("pg-photo-to-on")
            if useTo { DatePicker("To", selection: $to, displayedComponents: .date).labelsHidden() }
            let people = ctx.data["people"].array.map(\.string)
            Text("People").font(.footnote).foregroundColor(.secondary)
            if people.isEmpty {
                Text("No one named yet: name faces in Who is this?").font(.footnote).foregroundColor(.secondary)
            } else {
                chips(people.map { PlayChipItem(id: $0, label: $0) }, picked: $pickedPeople, key: "person")
                if pickedPeople.count > 1 {
                    Picker("", selection: $anyPeople) {
                        Text("All of them").tag(false)
                        Text("Any of them").tag(true)
                    }
                    .pickerStyle(.segmented)
                }
            }
            TextField("Place: a town, a region or a country", text: $place)
                .textFieldStyle(.roundedBorder)
                .accessibilityIdentifier("pg-photo-place")
            let folders = ctx.data["sources"].array.map { PlayChipItem(id: $0["id"].string, label: $0["label"].string) }
            if !folders.isEmpty {
                Text("Folders").font(.footnote).foregroundColor(.secondary)
                chips(folders, picked: $pickedFolders, key: "folder")
            }
            Picker("Order", selection: $sort) {
                Text("Best match").tag("relevance")
                Text("Newest first").tag("newest")
                Text("Oldest first").tag("oldest")
            }
            .accessibilityIdentifier("pg-photo-sort")
            Button("Clear options") { clearOptions() }.font(.footnote)
                .accessibilityIdentifier("pg-photo-opts-clear")
        }
        .padding(.top, 4)
    }

    private var ready: Bool {
        picture != nil || !words.trimmingCharacters(in: .whitespaces).isEmpty || !options.isEmpty
    }
    private var k: Int { chosenK > 0 ? min(chosenK, 200) : Int(ctx.data["k"].number ?? 10) }

    @State private var hiddenCount = 0
    /// what a picture search did, step by step (the hub's `steps`)
    @State private var steps: [String] = []

    private func search(showAll: Bool = false) {
        guard ready, !busy else { return }
        typing = false                                   // the keyboard goes down on Search
        busy = true
        let request = words.trimmingCharacters(in: .whitespacesAndNewlines)
        let k = self.k
        let options = self.options
        if let a = options["date_from"] as? String, let b = options["date_to"] as? String, a > b {
            note = "The From date is after the To date."
            busy = false
            return
        }
        Task {
            // keeps running for a while if the app is left mid-search (iOS allows ~30 s)
            let bg = UIApplication.shared.beginBackgroundTask(withName: "photo-search")
            defer { busy = false; if bg != .invalid { UIApplication.shared.endBackgroundTask(bg) } }
            do {
                let got: PlayValue
                if let picture {
                    let raw = try await api.searchByPicture(image: picture.data, object: picture.object,
                                                            points: picture.points,
                                                            sources: options["sources"] as? [String] ?? [],
                                                            period: "all", k: k, request: request,
                                                            showAll: showAll, job: true, options: options)
                    let started = try JSONDecoder().decode(PlayValue.self, from: raw)
                    // the hub runs it as a job: its steps are shown as they happen (Gil, 2026-12-05)
                    got = started["job"].string.isEmpty ? started : try await follow(started["job"].string)
                } else {
                    guard let answer = await ctx.ask("photo.search", ["request": request, "k": k, "show_all": showAll,
                                                                      "options": options],
                                                     nil, false) else {
                        throw URLError(.cannotConnectToHost)
                    }
                    got = answer
                }
                show(got, picture: picture != nil)
            } catch {
                let away = UIApplication.shared.applicationState != .active
                if away || (error as? URLError)?.code == .networkConnectionLost || (error as? URLError)?.code == .cancelled {
                    retryOnReturn = true                 // cut off by leaving the app: run it again on return
                    note = "The search stopped when the app was left; it runs again when you come back."
                } else {
                    note = (error as? APIError)?.serverSentence ?? "\(Hub.the) couldn't search right now."
                }
            }
        }
    }

    /// A picture search running on the hub: its steps drawn as they come, the answer at the end.
    private func follow(_ job: String) async throws -> PlayValue {
        steps = []
        results = []
        note = "Searching..."
        let path = "/photos/search/jobs/" + (job.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? job)
        for _ in 0..<600 {                                 // three minutes at most
            let got = try JSONDecoder().decode(PlayValue.self, from: try await api.request(path, timeout: 20))
            steps = got["steps"].array.map(\.string)
            if got["done"].bool {
                if Int(got["status"].number ?? 200) >= 400 {
                    throw APIError.serverError(String(data: (try? JSONEncoder().encode(got["result"])) ?? Data(),
                                                      encoding: .utf8) ?? "")
                }
                return got["result"]
            }
            try await Task.sleep(nanoseconds: 300_000_000)
        }
        throw URLError(.timedOut)
    }

    private func show(_ got: PlayValue, picture: Bool) {
        let unknown = got["ask"]["unknown_people"].array.map(\.string)
        if !unknown.isEmpty {
            results = []
            note = "Not named yet: \(unknown.joined(separator: ", ")). Name them in Who is this? first."
            return
        }
        results = picture ? got["photos"].array : got["results"].array
        steps = got["steps"].array.map(\.string).filter { !$0.isEmpty }
        hiddenCount = Int(got["hidden"].number ?? 0)
        note = results.isEmpty ? (got["note"].string.isEmpty ? "No photos match that." : got["note"].string)
            : "\(results.count) found"
        loadThumbs()
    }

    /// The results' thumbnails, side by side (one at a time over mobile data left tiles grey).
    private func loadThumbs() {
        let ids = results.map { $0["id"].string }.filter { thumbs[$0] == nil }
        let client = api
        Task {
            await withTaskGroup(of: (String, UIImage?).self) { group in
                for id in ids {
                    group.addTask {
                        let d = try? await client.request("/photos/thumb/\(id)", timeout: 20)
                        return (id, d.flatMap(UIImage.init(data:)))
                    }
                }
                for await (id, img) in group {
                    if let img { thumbs[id] = img } else { failed.insert(id) }
                }
            }
        }
    }

    private func why(_ p: PlayValue) -> String {
        if !p["match"].string.isEmpty {
            let day = p["taken"].string.isEmpty ? "no date" : String(p["taken"].string.prefix(10))
            return "\(day) · \(p["match"].string)"
        }
        return PlayPhotoWhy.line(p["why"])
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 8) {
                TextField("Words, a picture, or both", text: $words)
                    .textFieldStyle(.roundedBorder)
                    .submitLabel(.search)
                    .focused($typing)
                    .onSubmit { search() }
                    .accessibilityIdentifier("pg-photo-words")
                PhotosPicker(selection: $item, matching: .images) {
                    Image(systemName: picture == nil ? "photo.badge.plus" : "photo.fill")
                        .font(.title3).frame(width: 36, height: 34)
                }
                .accessibilityLabel("Add a picture")
                .accessibilityIdentifier("pg-photo-attach")
                Button(busy ? "…" : "Search") { search() }
                    .accentProminent()
                    .disabled(busy || !ready)
                    .accessibilityIdentifier("pg-photo-search")
            }
            .onChange(of: item) { new in
                guard let new else { return }
                Task {
                    if let data = try? await new.loadTransferable(type: Data.self), let img = UIImage(data: data) {
                        chosen = PlayPicture(image: img, original: data)
                    }
                    item = nil
                }
            }
            DisclosureGroup(isExpanded: $showOptions) { optionsPanel } label: {
                HStack(spacing: 6) {
                    Text("More options").font(.footnote)
                    if !optionsLine.isEmpty {
                        Text(verbatim: optionsLine).font(.caption).foregroundColor(.secondary).lineLimit(1)
                    }
                }
            }
            .accessibilityIdentifier("pg-photo-more")
            HStack(spacing: 6) {
                Text("Results").font(.footnote).foregroundColor(.secondary)
                TextField("", value: Binding(get: { k }, set: { chosenK = min(max($0, 1), 200) }), format: .number)
                    .keyboardType(.numberPad)
                    .textFieldStyle(.roundedBorder)
                    .frame(width: 64)
                    .accessibilityIdentifier("pg-photo-k")
                Stepper("", value: Binding(get: { k }, set: { chosenK = min(max($0, 1), 200) }), in: 1...200, step: 10)
                    .labelsHidden()
                Spacer()
            }
            if let picture {
                HStack(spacing: 8) {
                    Image(uiImage: picture.image).resizable().scaledToFill()
                        .frame(width: 44, height: 44).clipShape(RoundedRectangle(cornerRadius: 6))
                        .onTapGesture { chosen = PlayPicture(image: picture.image, original: picture.data) }
                    Text(picture.object ? (picture.points == nil ? "Looking for what is in this picture"
                                                                 : "Looking for what you drew around")
                                        : (picture.points == nil ? "Looking for this person"
                                                                 : "Looking for the person you drew around"))
                        .font(.footnote).foregroundColor(.secondary)
                    Spacer()
                    Button { self.picture = nil } label: { Image(systemName: "xmark.circle.fill") }
                        .buttonStyle(.borderless).foregroundColor(.secondary)
                        .accessibilityLabel("Remove the picture")
                }
            }
            if let note { Text(verbatim: note).font(.footnote).foregroundColor(.secondary) }
            if !steps.isEmpty {
                VStack(alignment: .leading, spacing: 2) {
                    ForEach(Array(steps.enumerated()), id: \.offset) { n, step in
                        Text(verbatim: "\(n + 1). \(step)").font(.caption).foregroundColor(.secondary)
                    }
                }
                .accessibilityIdentifier("pg-photo-steps")
            }
            if hiddenCount > 0 {
                HStack(spacing: 6) {
                    Text(verbatim: "\(hiddenCount) shirtless photo\(hiddenCount == 1 ? "" : "s") hidden")
                        .font(.footnote).foregroundColor(.secondary)
                    Button("Show them") { search(showAll: true) }.font(.footnote)
                        .accessibilityIdentifier("pg-photo-show-hidden")
                }
            }
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 100), spacing: 8)], spacing: 8) {
                ForEach(Array(results.enumerated()), id: \.offset) { _, p in
                    let id = p["id"].string
                    VStack(spacing: 3) {
                        ZStack {
                            Rectangle().fill(Color.secondary.opacity(0.15))
                            if let img = thumbs[id] {
                                Image(uiImage: img).resizable().scaledToFill()
                            } else if failed.contains(id) {
                                Image(systemName: "exclamationmark.triangle").foregroundColor(.secondary)
                            } else {
                                ProgressView()
                            }
                        }
                        .frame(width: 100, height: 100).clipShape(RoundedRectangle(cornerRadius: 8))
                        .contentShape(Rectangle())
                        .onTapGesture { viewing = p }                    // open, zoom, share
                        .accessibilityAddTraits(.isButton)
                        Text(verbatim: why(p))
                            .font(.caption2).foregroundColor(.secondary).lineLimit(2)
                            .frame(width: 100)
                    }
                }
            }
        }
        .sheet(item: Binding(get: { viewing.map { PlayPhotoRef(item: $0) } }, set: { viewing = $0?.item })) { ref in
            PlayPhotoViewer(item: ref.item, caption: why(ref.item))
        }
        .sheet(item: $chosen) { pic in
            PlayCircleSheet(picture: pic, objects: ctx.data["objects"].bool) { object, points in
                chosen = nil
                if let data = pic.original ?? pic.image.jpegData(compressionQuality: 0.9) {
                    picture = PlayQuery(image: pic.image, data: data, object: object, points: points)
                }
            }
        }
        .onChange(of: phase) { now in
            if now == .active && retryOnReturn { retryOnReturn = false; search() }
        }
    }
}

/// A result to open.
struct PlayPhotoRef: Identifiable {
    let item: PlayValue
    var id: String { item["id"].string }
}

/// One photo, large (pinch to zoom), with this device's own ways to use it:
/// the share sheet (Copy, Save Image, AirDrop, Messages, Save to Files, other apps).
struct PlayPhotoViewer: View {
    let item: PlayValue
    let caption: String
    @EnvironmentObject var api: APIClient
    @Environment(\.dismiss) private var dismiss
    @State private var image: UIImage?
    @State private var file: URL?
    @State private var problem: String?
    @State private var zoom: CGFloat = 1
    @State private var pinch: CGFloat = 1

    var body: some View {
        NavigationView {
            VStack(spacing: 12) {
                if let image {
                    Image(uiImage: image).resizable().scaledToFit()
                        .scaleEffect(zoom * pinch)
                        .gesture(MagnificationGesture()
                            .onChanged { pinch = $0 }
                            .onEnded { zoom = min(max(zoom * $0, 1), 6); pinch = 1 })
                        .onTapGesture(count: 2) { withAnimation { zoom = zoom > 1 ? 1 : 2.5 } }
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                        .clipped()
                } else if let problem {
                    Text(verbatim: problem).foregroundColor(.secondary).frame(maxHeight: .infinity)
                } else {
                    ProgressView().frame(maxHeight: .infinity)
                }
                Text(verbatim: caption).font(.footnote).foregroundColor(.secondary)
                if let file, let image {
                    ShareLink(item: file, preview: SharePreview("Photo", image: Image(uiImage: image))) {
                        Label("Share, copy or save", systemImage: "square.and.arrow.up").frame(maxWidth: .infinity)
                    }
                    .accentProminent()
                    .accessibilityIdentifier("pg-photo-share")
                }
            }
            .padding()
            .navigationTitle("Photo")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } } }
        }
        .task {
            do {
                let id = item["id"].string
                let data = try await api.request("/photos/full/\(id)", timeout: 60)
                guard let img = UIImage(data: data) else { problem = "That photo could not be shown."; return }
                // a file to share: Save to Files and other apps take a file; Photos and Copy take it too
                let url = FileManager.default.temporaryDirectory.appendingPathComponent("photo-\(id.prefix(8)).jpg")
                try data.write(to: url, options: .atomic)
                image = img
                file = url
            } catch {
                problem = (error as? APIError)?.serverSentence ?? "\(Hub.the) couldn't send that photo."
            }
        }
    }
}

/// A picture to search by, and what to look for in it.
struct PlayQuery {
    let image: UIImage
    let data: Data
    let object: Bool
    let points: [[Double]]?
}

/// Name the faces found, one card at a time: suggested names, a typed name,
/// Not a person, Skip, Never ask. Each answer teaches the people model.
struct PlayWhoIsThis: View {
    let ctx: PlayBlockContext
    @EnvironmentObject var api: APIClient
    @State private var at = 0
    @State private var name = ""
    @State private var faces: [String: UIImage] = [:]

    private var cards: [PlayValue] { ctx.data["cards"].array }

    private func answer(_ how: String, personId: String? = nil) {
        guard at < cards.count else { return }
        let typed = name.trimmingCharacters(in: .whitespacesAndNewlines)
        if how == "name" && personId == nil && typed.isEmpty { return }
        let face = cards[at]["face_id"].string
        if how == "skip" { at += 1; name = ""; return }
        var values: [String: Any] = ["answer": how]
        if let personId { values["person_id"] = personId } else if !typed.isEmpty { values["name"] = typed }
        Task {
            if await ctx.ask("photo.who", values, face, false) != nil { at += 1; name = "" }
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            if at >= cards.count {
                Text(cards.isEmpty ? "No faces waiting. Look inside, under Folders, finds more."
                                   : "That's the session. Open the tab again for more.")
                    .font(.footnote).foregroundColor(.secondary)
            } else {
                let card = cards[at]
                let id = card["face_id"].string
                Text(verbatim: "\(at + 1) of \(cards.count) · \(Int(card["faces"].number ?? 1)) photos of this face")
                    .font(.footnote).foregroundColor(.secondary)
                Group {
                    if let img = faces[id] {
                        Image(uiImage: img).resizable().scaledToFill()
                    } else {
                        Rectangle().fill(Color.secondary.opacity(0.15))
                    }
                }
                .frame(width: 160, height: 160).clipShape(RoundedRectangle(cornerRadius: 12))
                .task(id: id) {
                    if faces[id] == nil, let d = try? await api.request("/photos/face/\(id)"), let img = UIImage(data: d) {
                        faces[id] = img
                    }
                }
                if !card["suggestions"].array.isEmpty {
                    HStack(spacing: 6) {
                        ForEach(Array(card["suggestions"].array.enumerated()), id: \.offset) { _, s in
                            Button(s["name"].string) { answer("name", personId: s["person_id"].string) }
                                .buttonStyle(.bordered)
                        }
                    }
                }
                HStack {
                    TextField("Who is this?", text: $name)
                        .textFieldStyle(.roundedBorder)
                        .onSubmit { answer("name") }
                        .accessibilityIdentifier("pg-who-name")
                    Button("Save") { answer("name") }
                        .accentProminent()
                        .disabled(name.trimmingCharacters(in: .whitespaces).isEmpty)
                }
                HStack(spacing: 6) {
                    Button("Not a person") { answer("not_person") }
                    Button("Skip") { answer("skip") }
                    Button("Never ask") { answer("never") }
                }
                .buttonStyle(.bordered)
                .font(.footnote)
            }
        }
    }
}


/// A task's tick drawn at this phone's chosen size (Tasks ▸ Settings ▸ Task
/// circle size), like a reading's zoom; the computer keeps its own.
struct TickSized: ViewModifier {
    let base: CGFloat
    @AppStorage("taskTickScale") private var scale = PlayTickSize.normal
    func body(content: Content) -> some View {
        content.font(.system(size: base * CGFloat(min(max(scale, PlayTickSize.range.lowerBound),
                                                     PlayTickSize.range.upperBound))))
    }
}

/// Task circle size: a slider, applied live to every task row on this phone.
struct PlayTickSize: View {
    let ctx: PlayBlockContext
    static let range: ClosedRange<Double> = 0.35...1.4
    static let normal = 0.8
    @AppStorage("taskTickScale") private var scale = PlayTickSize.normal

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(verbatim: ctx.block["label"].string.isEmpty ? "Task circle size" : ctx.block["label"].string)
            HStack {
                Image(systemName: "circle").font(.caption)
                Slider(value: $scale, in: Self.range).accessibilityIdentifier("pg-tick-size")
                Image(systemName: "circle").font(.title2)
            }
            Button("Normal size") { scale = Self.normal }.font(.footnote)
        }
    }
}


/// Today's line, per genre (Any, or one of the block's groups), with Shuffle;
/// and, when the block keeps drafts, Suggest: the model writes a few new
/// lines, each waiting here for Accept or Reject (or all at once). The Mac's
/// `DailyLineBlock`; every press asks the server again (block.query).
struct PlayDailyLine: View {
    let ctx: PlayBlockContext
    @EnvironmentObject var settings: AppSettings
    @State private var shown: PlayValue?
    @State private var count = 5
    @State private var writing = false
    @State private var request = ""
    /// the line being reworded (a draft when `editingDraft`), and its words
    @State private var editing: PlayValue?
    @State private var editingDraft = false
    @State private var newText = ""
    @State private var removing: PlayValue?
    /// Suggest new lines folded or open; nil until touched (then it opens while drafts wait)
    @State private var moreOpen: Bool?
    @State private var followWriting = false
    /// how many of the last Suggest came back, said when fewer than asked
    @State private var short = ""
    @AppStorage("dailyLineGroups") private var savedGroups = "{}"

    private var data: PlayValue { shown ?? ctx.data }
    private var groups: [String] { data["groups"].array.map(\.string) }
    private var key: String { ctx.tab + "/" + ctx.block["id"].string }
    private var group: String {
        let g = ((try? JSONSerialization.jsonObject(with: Data(savedGroups.utf8))) as? [String: String])?[key] ?? ""
        return groups.contains(g) ? g : ""
    }

    private func setGroup(_ g: String) {
        var all = ((try? JSONSerialization.jsonObject(with: Data(savedGroups.utf8))) as? [String: String]) ?? [:]
        all[key] = g
        if let d = try? JSONSerialization.data(withJSONObject: all), let s = String(data: d, encoding: .utf8) {
            savedGroups = s
        }
    }

    /// `reload` when the lines themselves changed (accept, edit, remove), so the
    /// rest of the tab (a list of every line) is read again too
    private func send(_ values: [String: Any], reload: Bool = false) async {
        if let d = values["do"] as? String, d == "accept" || d == "reject" { short = "" }   // the note was about those drafts
        if let got = await ctx.ask("block.query", values, ctx.block["id"].string, reload), !got["picks"].isNull {
            shown = got
        }
    }

    var body: some View {
        let pick = data["picks"][group]
        let n = Int(data["counts"][group].number ?? 0)
        let accent = settings.accentColor
        // how many Shuffle goes through: a picked genre is named beside it already; under Any the
        // eyebrow is the line's own genre, so the count says it is every genre's
        let scope: String = group.isEmpty && !groups.isEmpty ? " in all genres" : ""
        let empty: String = "No lines " + (group.isEmpty ? "here" : "in " + group) + " yet."
            + (data["suggest"].bool ? " Open Suggest new lines below to have some written." : "")
        VStack(alignment: .leading, spacing: 14) {
            if !groups.isEmpty {                       // genres as chips, scrolled sideways on a phone
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 8) {
                        ForEach([""] + groups, id: \.self) { g in
                            Button { setGroup(g) } label: {
                                Text(verbatim: g.isEmpty ? "Any" : g)
                                    .font(.subheadline.weight(g == group ? .semibold : .regular))
                                    .padding(.horizontal, 14).padding(.vertical, 7)
                                    .foregroundColor(g == group ? settings.onAccent : .primary)
                                    .background(Capsule().fill(g == group ? accent : Color.secondary.opacity(0.15)))
                            }
                            .buttonStyle(.plain)
                            .accessibilityIdentifier("pg-daily-chip")
                        }
                    }
                }
                .accessibilityIdentifier("pg-daily-group")
            }
            // the day's line is the page: a tall card, the line large, one strong button (Shuffle)
            VStack(alignment: .leading, spacing: 14) {
                HStack(alignment: .center) {
                    // the line's genre (under Any too); with no line yet, the genre picked
                    Text(verbatim: (pick["group"].string.isEmpty ? (group.isEmpty ? "Today" : group) : pick["group"].string).uppercased())
                        .font(.caption.weight(.bold)).tracking(1.5).foregroundColor(accent)
                        .lineLimit(1).fixedSize()
                    // the count is not said on the card (Gil: "What is 93 lines in all... i dont understand");
                    // All lines says how many there are
                    Spacer()
                    if !pick.isNull {
                        Button { newText = pick["text"].string; editingDraft = false; editing = pick } label: {
                            Image(systemName: "pencil").frame(width: 30, height: 30)
                        }
                        .buttonStyle(.borderless).foregroundColor(.secondary)
                        .accessibilityLabel("Edit line").accessibilityIdentifier("pg-daily-edit")
                        Button { removing = pick } label: { Image(systemName: "trash").frame(width: 30, height: 30) }
                            .buttonStyle(.borderless).foregroundColor(.secondary)
                            .accessibilityLabel("Remove line").accessibilityIdentifier("pg-daily-remove")
                    }
                }
                if pick.isNull {
                    Text(verbatim: empty).foregroundColor(.secondary)
                } else {
                    Text(verbatim: pick["text"].string)
                        .font(.title2.weight(.semibold))
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("pg-daily-text")
                    // what to ask once they answer (written on request, kept for the day)
                    let follow = data["follow"][pick["id"].string].array
                    if !follow.isEmpty {
                        VStack(alignment: .leading, spacing: 6) {
                            Text("TO KEEP IT GOING").font(.caption.weight(.bold)).tracking(1.5).foregroundColor(accent)
                            ForEach(Array(follow.enumerated()), id: \.offset) { _, q in
                                // the bullet hangs: a wrapped question lines up under its words
                                HStack(alignment: .firstTextBaseline, spacing: 8) {
                                    Text(verbatim: "\u{2022}").foregroundColor(accent)
                                    Text(verbatim: q.string)
                                        .fixedSize(horizontal: false, vertical: true)
                                        .accessibilityIdentifier("pg-daily-follow-up")
                                }
                                .font(.subheadline)
                            }
                        }
                        .padding(.top, 2)
                    }
                }
                HStack(spacing: 10) {
                    if !pick.isNull && data["suggest"].bool && data["follow"][pick["id"].string].array.isEmpty {
                        Button {
                            followWriting = true
                            Task { await send(["do": "followups", "id": pick["id"].string]); followWriting = false }
                        } label: {
                            if followWriting { ProgressView() } else {
                                Text("What to ask next").font(.subheadline.weight(.semibold))
                            }
                        }
                        .buttonStyle(.bordered).tint(accent)
                        .disabled(followWriting)
                        .accessibilityLabel("What to ask next: three follow-up questions for once they answer")
                        .accessibilityIdentifier("pg-daily-follow")
                    }
                    Spacer()
                    // nothing to shuffle to with one line or none: a dimmed filled button read as broken
                    if n > 1 {
                        Button { Task { await send(["do": "shuffle", "group": group]) } } label: {
                            Label("Shuffle", systemImage: "shuffle").font(.subheadline.weight(.bold))
                        }
                        .accentProminent()
                        .tint(accent)
                        .accessibilityIdentifier("pg-daily-shuffle")
                    }
                }
            }
            .padding(.horizontal, 20).padding(.vertical, 18)
            .frame(maxWidth: .infinity, minHeight: 170, alignment: .topLeading)
            .background(RoundedRectangle(cornerRadius: 16).fill(accent.opacity(0.10)))
            .overlay(RoundedRectangle(cornerRadius: 16).stroke(accent.opacity(0.35), lineWidth: 1))
            // a few more to choose from, one tap to use (the same three on every device)
            let others = data["more"][group].array
            if !pick.isNull && !others.isEmpty {
                VStack(alignment: .leading, spacing: 0) {
                    Text("OR TRY").font(.caption.weight(.bold)).tracking(1.5).foregroundColor(.secondary)
                        .padding(.bottom, 4)
                    ForEach(Array(others.enumerated()), id: \.offset) { _, x in
                        HStack(alignment: .center, spacing: 10) {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(verbatim: x["text"].string).font(.subheadline)
                                    .fixedSize(horizontal: false, vertical: true)
                                if group.isEmpty && !x["group"].string.isEmpty {
                                    Text(verbatim: x["group"].string).font(.caption).foregroundColor(.secondary)
                                }
                            }
                            Spacer()
                            Button("Use") { Task { await send(["do": "pick", "group": group, "id": x["id"].string]) } }
                                .buttonStyle(.borderless).font(.subheadline.weight(.bold)).foregroundColor(accent)
                                .accessibilityLabel("Make this today's line")
                                .accessibilityIdentifier("pg-daily-use")
                        }
                        .padding(.vertical, 9)
                        Divider()
                    }
                }
                .accessibilityIdentifier("pg-daily-others")
            }
            if data["suggest"].bool {
                // Suggest and its drafts, folded under Suggest new lines (Gil's pick B3); open while drafts
                // wait, or when this genre has no line yet (Suggest is the way to some)
                let waiting = data["drafts"].array.count
                let open = moreOpen ?? (waiting > 0 || pick.isNull)
                // drawn as the tab's own folding headings are (Your lines under it): the stock
                // disclosure put its chevron on the other side, in the accent
                Button {
                    withAnimation { moreOpen = !open }
                } label: {
                    HStack(spacing: 6) {
                        Image(systemName: open ? "chevron.down" : "chevron.right")
                            .font(.footnote.weight(.semibold))
                            .foregroundColor(.secondary)
                        Text(verbatim: waiting > 0 ? "Suggest new lines (\(waiting) waiting)" : "Suggest new lines").font(.headline)
                        Spacer()
                    }
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .padding(.vertical, 2)
                .accessibilityIdentifier("pg-daily-more")
                if open {
                    VStack(alignment: .leading, spacing: 12) {
                        // one short line and the count: "Ask the model for [5] - + new lines in Dreams &
                        // plans" needed some 470pt on a 393pt phone (UI check, 2026-12-08)
                        HStack(spacing: 8) {
                            Text(verbatim: "New lines" + (group.isEmpty ? "" : " in " + group))
                                .font(.subheadline).foregroundColor(.secondary)
                                .lineLimit(1).truncationMode(.tail)
                            Spacer(minLength: 8)
                            PlayCountField(value: $count, range: 1...max(1, Int(data["max_suggest"].number ?? 20)))
                                .accessibilityIdentifier("pg-daily-count")
                        }
                        HStack(spacing: 10) {
                            TextField(data["hint"].string.isEmpty ? "What kind? e.g. a first date" : data["hint"].string,
                                      text: $request)
                                .textFieldStyle(.roundedBorder)
                                .accessibilityIdentifier("pg-daily-prompt")
                            Button {
                                writing = true
                                short = ""
                                moreOpen = true
                                Task {
                                    // the request stays until they clear it, for another round of the same
                                    let got = await ctx.ask("block.query", ["do": "suggest", "group": group, "count": count,
                                                                            "prompt": String(request.prefix(200))],
                                                            ctx.block["id"].string, false)
                                    if let got = got, !got["picks"].isNull {
                                        shown = got
                                        let added = Int(got["added"].number ?? 0), asked = Int(got["asked"].number ?? 0)
                                        if added == 0 {
                                            short = "None were new enough to keep. Suggest again, or say what kind."
                                        } else if added < asked {
                                            short = "Only \(added) of \(asked) were new enough to keep. Suggest again for more."
                                        }
                                    }
                                    writing = false
                                }
                            } label: {
                                if writing { ProgressView() } else { Label("Suggest", systemImage: "sparkles") }
                            }
                            .buttonStyle(.bordered)
                            .disabled(writing)
                            .accessibilityIdentifier("pg-daily-suggest")
                        }
                        if !short.isEmpty {             // fewer came back than were asked for: say so
                            Text(verbatim: short).font(.footnote).foregroundColor(.secondary)
                                .accessibilityIdentifier("pg-daily-short")
                        }
                    let drafts = data["drafts"].array
                    if !drafts.isEmpty {
                        VStack(alignment: .leading, spacing: 10) {
                            Text("Suggested (\(drafts.count)): keep the ones you like").font(.headline)
                            ForEach(Array(drafts.enumerated()), id: \.offset) { _, x in
                                Divider()
                                VStack(alignment: .leading, spacing: 6) {
                                    Text(verbatim: x["text"].string).fixedSize(horizontal: false, vertical: true)
                                    if !x["group"].string.isEmpty && x["group"].string != group {   // made under Any, or another genre
                                        Text(verbatim: x["group"].string).font(.caption).foregroundColor(.secondary)
                                    }
                                    HStack(spacing: 12) {
                                        Button("Accept") {
                                            Task { await send(["do": "accept", "ids": [x["id"].string]], reload: true) }
                                        }
                                        .accentProminent().tint(accent)
                                        .accessibilityIdentifier("pg-daily-accept")
                                        Button("Edit") { newText = x["text"].string; editingDraft = true; editing = x }
                                            .buttonStyle(.bordered).accessibilityIdentifier("pg-daily-draft-edit")
                                        Button("Reject") { Task { await send(["do": "reject", "ids": [x["id"].string]]) } }
                                            .buttonStyle(.bordered).accessibilityIdentifier("pg-daily-reject")
                                    }
                                    .font(.footnote)
                                }
                            }
                            if drafts.count > 1 {                  // one suggestion has its own Accept and Reject
                                Divider()
                                HStack(spacing: 12) {
                                    Button("Accept all") { Task { await send(["do": "accept", "ids": "all"], reload: true) } }
                                        .accessibilityIdentifier("pg-daily-accept-all")
                                    Button("Reject all") { Task { await send(["do": "reject", "ids": "all"]) } }
                                        .accessibilityIdentifier("pg-daily-reject-all")
                                }
                                .buttonStyle(.bordered)
                            }
                        }
                        .padding(14)
                        .overlay(RoundedRectangle(cornerRadius: 12).stroke(Color.secondary.opacity(0.3), lineWidth: 1))
                    }
                    }
                }
            }
        }
        .onChange(of: ctx.data) { _ in shown = nil }
        .alert("Edit line", isPresented: Binding(get: { editing != nil }, set: { if !$0 { editing = nil } })) {
            TextField("Line", text: $newText)
            Button("Save") {
                if let e = editing, !newText.trimmingCharacters(in: .whitespaces).isEmpty {
                    var v: [String: Any] = ["do": "edit", "id": e["id"].string, "text": String(newText.prefix(200))]
                    if editingDraft { v["set"] = "drafts" }
                    let lines = !editingDraft
                    Task { await send(v, reload: lines) }
                }
                editing = nil
            }
            Button("Cancel", role: .cancel) { editing = nil }
        }
        .confirmationDialog("Remove this line?", isPresented: Binding(get: { removing != nil },
                                                                      set: { if !$0 { removing = nil } }),
                            titleVisibility: .visible) {
            Button("Remove", role: .destructive) {
                if let r = removing { Task { await send(["do": "remove", "id": r["id"].string], reload: true) } }
                removing = nil
            }
        } message: { Text(verbatim: removing?["text"].string ?? "") }
    }
}


/// A count typed on the number pad, with - and + beside it (Gil, 2026-12-08: "have number editable
/// and keep + -"): Suggest's how-many and a list's Show k. Kept inside its range either way.
struct PlayCountField: View {
    @Binding var value: Int
    let range: ClosedRange<Int>

    var body: some View {
        HStack(spacing: 6) {
            TextField("", text: Binding(
                get: { String(value) },
                set: { typed in
                    if let n = Int(typed.filter(\.isNumber)) { value = min(max(n, range.lowerBound), range.upperBound) }
                }))
                .keyboardType(.numberPad)
                .multilineTextAlignment(.center)
                .frame(width: 48)
                .textFieldStyle(.roundedBorder)
            Stepper("", value: $value, in: range)
                .labelsHidden()
                .fixedSize()
        }
    }
}


/// Ask (T25, the Mac's `chat_block.Chat`): the conversation, each answer's tool
/// calls folded under it, a proposed change as a button that sends the command to
/// the engine like typed text, a box to ask, the conversation list and the
/// settings. An answer is written on the hub in the background, so while one
/// is, this asks again every 1.5 s and draws what it has.
///
/// Data can be PICKED for a question (days, tabs, tags, words): the model then
/// gets those rows and no tools (`do: look` shows what it finds first).
struct PlayChat: View {
    let ctx: PlayBlockContext
    /// alone on its tab: the conversation scrolls and the box stays at the bottom
    var fills = false
    @EnvironmentObject var api: APIClient
    @State private var shown: PlayValue?
    @State private var text = ""
    @State private var note = ""
    @State private var showSettings = false
    @State private var traits = ""
    @State private var confirmed: Set<String> = []
    @State private var picking = false
    @State private var from = Date()
    @State private var to = Calendar.current.date(byAdding: .day, value: 6, to: Date()) ?? Date()
    @State private var pickTabs: Set<String>?
    @State private var pickTags: Set<String> = []
    @State private var words = ""
    @State private var found: PlayValue?
    /// answers whose steps are unfolded
    @State private var openHow: Set<Int> = []

    private var data: PlayValue { shown ?? ctx.data }
    /// asked with one tap when a conversation is empty (the Mac's SUGGESTIONS)
    static let suggestions = ["What's on this week?", "When am I free tomorrow?", "What's due soon?",
                              "What should I do first today?"]
    static let pollSeconds: UInt64 = 1_500_000_000
    /// a tool call as a person names it (the Mac's CHAT_TOOL_WORDS)
    static let toolWords = ["events": "events", "free_time": "free time", "todos": "to-dos",
                            "timer_totals": "time tracked", "assignments": "assignments", "propose": "a change"]

    static func step(_ s: PlayValue) -> String {
        let what = toolWords[s["tool"].string] ?? "something"
        let args = s["args"]
        let span = [args["from"].string, args["to"].string].filter { !$0.isEmpty }.joined(separator: " to ")
        var said = span.isEmpty ? what : "\(what) \(span)"
        if !args["query"].string.isEmpty { said += " about \"\(args["query"].string.prefix(40))\"" }
        if s["tool"].string == "propose" { return "offered: \(args["command"].string.prefix(80))" }
        if !s["error"].string.isEmpty { return "\(said): \(s["error"].string.prefix(80))" }
        return "\(said) (\(Int(s["rows"].number ?? 0)) found)"
    }

    private func query(_ values: [String: Any]) async {
        var v = values
        if v["chat"] == nil { v["chat"] = data["chat"].string }
        if let got = await ctx.ask("chat.query", v, ctx.block["id"].string, false) {
            shown = got
            traits = got["settings"]["traits"].string
        }
    }

    /// While an answer is being written, ask again until it is there.
    private func poll() async {
        while data["thinking"].bool {
            try? await Task.sleep(nanoseconds: Self.pollSeconds)
            if Task.isCancelled { return }
            await query(["do": "open"])
        }
    }

    private func send(_ suggested: String = "") {
        let q = (suggested.isEmpty ? text : suggested).trimmingCharacters(in: .whitespacesAndNewlines)
        guard !q.isEmpty, !data["thinking"].bool else { return }
        var asked: [String: Any] = ["do": "send", "text": q]
        if picking {
            guard !ticked.isEmpty else { note = "Tick what to look in first."; return }
            asked["pick"] = pick
        }
        text = ""
        note = ""
        Task { await query(asked); await poll() }
    }

    /// The tabs ticked for a pick; until one is touched, those Ask may read.
    private var ticked: Set<String> {
        pickTabs ?? Set(data["options"]["tabs"].array.filter { $0["on"].bool }.map { $0["name"].string })
    }

    private var pick: [String: Any] {
        ["from": Self.day(from), "to": Self.day(to), "words": words.trimmingCharacters(in: .whitespaces),
         "tabs": Array(ticked), "tags": Array(pickTags)]
    }

    static func day(_ d: Date) -> String {
        let f = DateFormatter()
        f.calendar = Calendar(identifier: .gregorian)
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd"
        return f.string(from: d)
    }

    /// What a pick finds, before anything is asked.
    private func look() async {
        await query(["do": "look", "pick": pick])
        found = data["look"].isNull ? nil : data["look"]
    }

    static func foundLine(_ look: PlayValue) -> String {
        let names = ["calendar": "events", "tasks": "to-dos", "timer": "timers", "coursework": "assignments"]
        return "Found " + look["found"].object.sorted { $0.key < $1.key }
            .map { "\(Int($0.value.number ?? 0)) \(names[$0.key] ?? $0.key)" }.joined(separator: ", ")
    }

    /// A proposed change, to the engine as typed text (read on the phone
    /// first when paired, like anything typed); its reply said.
    private func confirm(_ command: String) {
        Task {
            do {
                let r = try await api.sendText(command, input: "text")
                confirmed.insert(command)
                note = r.message
            } catch {
                note = "Not sent: \(error.localizedDescription)"
            }
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Menu {
                    ForEach(data["chats"].array.indices, id: \.self) { i in
                        let c = data["chats"].array[i]
                        Button(c["title"].string.isEmpty ? "New conversation" : String(c["title"].string.prefix(60))) {
                            Task { await query(["do": "open", "chat": c["id"].string]) }
                        }
                    }
                } label: {
                    HStack(spacing: 4) {
                        Text(verbatim: title).font(.headline).lineLimit(1)
                        Image(systemName: "chevron.down").font(.caption2.weight(.semibold))
                    }
                    .foregroundColor(.primary)
                }
                    .accessibilityIdentifier("pg-chat-list")
                Spacer()
                Button { Task { await query(["do": "new"]) } } label: { Image(systemName: "square.and.pencil") }
                    .accessibilityIdentifier("pg-chat-new")
                Button { showSettings.toggle() } label: { Image(systemName: "slider.horizontal.3") }
                    .accessibilityIdentifier("pg-chat-settings-toggle")
                if !data["chat"].string.isEmpty {
                    Button(role: .destructive) { Task { await query(["do": "delete"]) } } label: {
                        Image(systemName: "trash")
                    }.accessibilityIdentifier("pg-chat-delete")
                }
            }
            if showSettings {
                if fills { ScrollView { settings }.frame(maxHeight: 320) } else { settings }
            }
            queue
            if fills {
                ScrollViewReader { proxy in
                    ScrollView { conversation }
                        .scrollDismissesKeyboard(.interactively)
                        .onAppear { proxy.scrollTo("pg-chat-end", anchor: .bottom) }
                        .onChange(of: "\(data["turns"].array.count) \(data["thinking"].bool) \(data["chat"].string)") { _ in
                            withAnimation { proxy.scrollTo("pg-chat-end", anchor: .bottom) }
                        }
                }
            } else {
                conversation
            }
            if picking { picker }
            composer
            Text(verbatim: data["waiting"].bool ? "Waiting for a graphics card" : data["thinking"].bool ? "Writing an answer…" : !note.isEmpty ? note
                 : data["using"].string.isEmpty ? "The model is away." : "Using \(data["using"].string)")
                .font(.caption2).foregroundColor(.secondary)
                .padding(.leading, 12)
                .padding(.bottom, fills ? 8 : 0)
        }
        .task { traits = data["settings"]["traits"].string; await poll() }
    }

    @ViewBuilder private var conversation: some View {
        VStack(alignment: .leading, spacing: 10) {
            if !data["summary"].string.isEmpty {
                Text(verbatim: "Earlier turns are folded into notes, to keep the model fast:\n" + data["summary"].string)
                    .font(.caption2).foregroundColor(.secondary)
            }
            if data["turns"].array.isEmpty {
                hello
            }
            ForEach(data["turns"].array.indices, id: \.self) { i in turn(data["turns"].array[i]).id(i) }
            Color.clear.frame(height: 1).id("pg-chat-end")
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    /// The name of the conversation that is open.
    private var title: String {
        let c = data["chats"].array.first { $0["id"].string == data["chat"].string }
        let name = c?["title"].string ?? ""
        return name.isEmpty ? "New conversation" : name
    }

    /// An empty conversation: what to ask, one tap away.
    private var hello: some View {
        VStack(spacing: 12) {
            Text("What do you want to know?").font(.title2.bold())
            Text("It looks at your own data, and changes nothing until you say so.")
                .font(.footnote).foregroundColor(.secondary)
            ForEach(Self.suggestions, id: \.self) { s in
                Button { send(s) } label: {
                    Text(verbatim: s).font(.subheadline)
                        .padding(.horizontal, 16).padding(.vertical, 9)
                        .background(Capsule().stroke(Color.secondary.opacity(0.35)))
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("pg-chat-suggestion")
            }
        }
        .multilineTextAlignment(.center)
        .frame(maxWidth: .infinity)
        .padding(.top, fills ? 90 : 12)
    }

    private var composer: some View {
        HStack(alignment: .bottom, spacing: 8) {
            Button { withAnimation { picking.toggle() } } label: {
                Image(systemName: picking ? "line.3.horizontal.decrease.circle.fill" : "line.3.horizontal.decrease.circle")
                    .font(.title3)
            }
            .accessibilityLabel("Pick data")
            .accessibilityIdentifier("pg-chat-pick-toggle")
            TextField(ctx.block["prompt"].string.isEmpty ? "Ask about your days, to-dos or time"
                      : ctx.block["prompt"].string, text: $text, axis: .vertical)
                .lineLimit(1...4)
                .onSubmit { send() }
                .accessibilityIdentifier("pg-chat-box")
            Button { send() } label: { Image(systemName: "arrow.up.circle.fill").font(.title2) }
                .disabled(data["thinking"].bool || text.trimmingCharacters(in: .whitespaces).isEmpty)
                .accessibilityIdentifier("pg-chat-send")
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 8)
        .background(RoundedRectangle(cornerRadius: 22).fill(Color(.secondarySystemBackground)))
        .overlay(RoundedRectangle(cornerRadius: 22).stroke(Color.secondary.opacity(0.2)))
    }

    /// The days, tabs, tags and words a question is asked with.
    private var picker: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                DatePicker("From", selection: $from, displayedComponents: .date).labelsHidden()
                Text("to").foregroundColor(.secondary)
                DatePicker("To", selection: $to, in: from..., displayedComponents: .date).labelsHidden()
                Spacer()
            }
            ScrollView(.horizontal, showsIndicators: false) {
                HStack {
                    ForEach(data["options"]["tabs"].array.map { $0["name"].string }, id: \.self) { name in
                        chip(name == "tasks" ? "To-dos" : name.capitalized, on: ticked.contains(name)) {
                            var now = ticked
                            if now.contains(name) { now.remove(name) } else { now.insert(name) }
                            pickTabs = now
                        }
                    }
                    ForEach(data["options"]["tags"].array.map(\.string), id: \.self) { tag in
                        chip("#" + tag, on: pickTags.contains(tag)) {
                            if pickTags.contains(tag) { pickTags.remove(tag) } else { pickTags.insert(tag) }
                        }
                    }
                }
            }
            HStack {
                TextField("Only with these words (optional)", text: $words)
                    .textFieldStyle(.roundedBorder)
                    .accessibilityIdentifier("pg-chat-pick-words")
                Button("Look") { Task { await look() } }
                    .disabled(ticked.isEmpty)
                    .accessibilityIdentifier("pg-chat-pick-look")
            }
            if let found {
                Text(verbatim: Self.foundLine(found)).font(.caption).foregroundColor(.secondary)
            }
        }
        .padding(10)
        .background(RoundedRectangle(cornerRadius: 12).fill(Color.secondary.opacity(0.08)))
    }

    private func chip(_ label: String, on: Bool, _ tap: @escaping () -> Void) -> some View {
        Button(action: tap) {
            Text(verbatim: label).font(.caption)
                .padding(.horizontal, 10).padding(.vertical, 5)
                .foregroundColor(on ? Theme.onAccent : .primary)
                .background(Capsule().fill(on ? Color.accentColor : Color.secondary.opacity(0.15)))
        }
        .buttonStyle(.plain)
    }

    @ViewBuilder private func turn(_ t: PlayValue) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            if !t["picked"].string.isEmpty {
                Text(verbatim: "With " + t["picked"].string).font(.caption2).foregroundColor(.secondary)
            }
            if !t["text"].string.isEmpty {
                Text(verbatim: t["text"].string).textSelection(.enabled)
            }
            how(t)
            ForEach(t["proposals"].array.indices, id: \.self) { i in
                let command = t["proposals"].array[i].string
                Button { confirm(command) } label: { Text(verbatim: "Do it: \(command.prefix(80))") }
                    .buttonStyle(.bordered)
                    .disabled(confirmed.contains(command))
                    .accessibilityIdentifier("pg-chat-confirm")
            }
            if t["status"].string == "thinking" { ProgressView() }
        }
        .padding(.horizontal, t["role"].string == "user" ? 14 : 2)
        .padding(.vertical, t["role"].string == "user" ? 10 : 2)
        .background(RoundedRectangle(cornerRadius: 18)
            .fill(t["role"].string == "user" ? Color.accentColor.opacity(0.18) : Color.clear))
        .padding(.leading, t["role"].string == "user" ? 40 : 0)
        .frame(maxWidth: .infinity, alignment: t["role"].string == "user" ? .trailing : .leading)
    }

    /// What it did for this answer, in order: open while it is being written,
    /// then folded under one small line.
    @ViewBuilder private func how(_ t: PlayValue) -> some View {
        let doing = t["progress"].array.map(\.string)
        let steps = t["steps"].array.map(Self.step)
        let busy = t["status"].string == "thinking" || t["status"].string == "waiting"
        let id = Int(t["id"].number ?? 0)
        if !doing.isEmpty || !steps.isEmpty {
            if !busy {
                Button {
                    withAnimation { if openHow.contains(id) { openHow.remove(id) } else { openHow.insert(id) } }
                } label: {
                    Label("How it answered", systemImage: openHow.contains(id) ? "chevron.down" : "chevron.right")
                        .font(.caption)
                }
                .buttonStyle(.plain).foregroundColor(.secondary)
                .accessibilityIdentifier("pg-chat-how")
            }
            if busy || openHow.contains(id) {
                // the last one is where it is now
                ForEach(doing.indices, id: \.self) { i in
                    Label { Text(verbatim: doing[i]) } icon: {
                        Image(systemName: busy && i == doing.count - 1 ? "hourglass" : "checkmark")
                    }
                    .font(.caption2).foregroundColor(.secondary)
                }
                if !steps.isEmpty {
                    Text(verbatim: "Looked at: " + steps.joined(separator: "; "))
                        .font(.caption2).foregroundColor(.secondary)
                }
            }
        }
    }

    /// Everything waiting for the model, each with its reason and a Remove.
    @ViewBuilder private var queue: some View {
        let rows = data["queue"].array
        if !rows.isEmpty {
            VStack(alignment: .leading, spacing: 6) {
                Text(verbatim: "Waiting for the model (\(rows.count))").font(.caption.weight(.semibold))
                ForEach(rows.indices, id: \.self) { i in
                    let r = rows[i]
                    HStack(alignment: .top) {
                        VStack(alignment: .leading) {
                            Text(verbatim: (r["kind"].string == "command" ? "Command: " : "Question: ") + r["text"].string)
                                .font(.caption).lineLimit(2)
                            Text(verbatim: r["why"].string).font(.caption2).foregroundColor(.secondary)
                        }
                        Spacer()
                        Button("Remove") {
                            Task { await query(["do": "remove", "kind": r["kind"].string, "id": Int(r["id"].number ?? 0)]) }
                        }
                        .font(.caption)
                        .accessibilityIdentifier("pg-chat-queue-remove")
                    }
                }
            }
            .padding(8)
            .background(RoundedRectangle(cornerRadius: 8).fill(Color.secondary.opacity(0.08)))
        }
    }

    @ViewBuilder private var settings: some View {
        let s = data["settings"], opts = data["options"]
        VStack(alignment: .leading, spacing: 6) {
            ForEach([["length", "Answers"], ["persona", "Manner"], ["model", "Model"]], id: \.self) { pair in
                let key = pair[0]
                Picker(pair[1], selection: Binding(get: { s[key].string },
                                                 set: { v in Task { await query(["do": "settings", key: v]) } })) {
                    ForEach(opts[key + "s"].array.map(\.string), id: \.self) { v in
                        Text(verbatim: key == "model" ? v : v.capitalized).tag(v)
                    }
                }
            }
            TextField("In a line, how it should talk", text: $traits)
                .textFieldStyle(.roundedBorder)
                .onSubmit { Task { await query(["do": "settings", "traits": String(traits.prefix(300))]) } }
            Text("It may read").font(.caption).foregroundColor(.secondary)
            ForEach(opts["tabs"].array.indices, id: \.self) { i in
                let tab = opts["tabs"].array[i]
                Toggle(isOn: Binding(get: { tab["on"].bool },
                                     set: { on in Task { await query(["do": "settings", "tabs": [tab["name"].string: on]]) } })) {
                    VStack(alignment: .leading) {
                        Text(verbatim: tab["name"].string.capitalized)
                        Text(verbatim: tab["about"].string).font(.caption2).foregroundColor(.secondary)
                    }
                }
            }
        }
        .padding(8)
        .background(RoundedRectangle(cornerRadius: 8).fill(Color.secondary.opacity(0.08)))
    }
}
