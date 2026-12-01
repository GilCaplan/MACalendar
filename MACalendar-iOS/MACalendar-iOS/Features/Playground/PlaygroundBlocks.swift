import SwiftUI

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

    func field(_ key: String) -> PlayValue? { fields.first { $0["key"].string == key } }
}

enum PlayBlocks {
    static let registry: [String: (PlayBlockContext) -> AnyView] = [
        "heading": { AnyView(PlayHeading(ctx: $0)) },
        "text": { AnyView(PlayText(ctx: $0)) },
        "stat": { AnyView(PlayStat(ctx: $0)) },
        "form": { AnyView(PlayForm(ctx: $0)) },
        "button": { AnyView(PlayButton(ctx: $0)) },
        "list": { AnyView(PlayList(ctx: $0)) },
        "text_pair": { AnyView(PlayTextPair(ctx: $0)) },
        "day_marks": { AnyView(PlayDayMarks(ctx: $0)) },
        "table": { AnyView(PlayTable(ctx: $0)) },
        "cards": { AnyView(PlayCards(ctx: $0)) },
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
        Text(verbatim: ctx.block["text"].string).font(.title2.bold())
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
            Text(verbatim: ctx.data["value"].isNull ? "0" : ctx.data["value"].string)
                .font(.title.bold()).monospacedDigit()
            Text(verbatim: ctx.block["label"].string).font(.footnote).foregroundColor(.secondary)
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
        case "bool":
            Toggle(isOn: $flag) { Text(verbatim: label) }
        case "choice":
            Picker(selection: $value) {
                Text("—").tag("")
                ForEach(field["choices"].array.map(\.string), id: \.self) { Text(verbatim: $0).tag($0) }
            } label: { Text(verbatim: label) }
        case "number":
            TextField(label, text: $value).keyboardType(.decimalPad)
        case "date":
            TextField(label + " (YYYY-MM-DD)", text: $value).keyboardType(.numbersAndPunctuation)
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

    private var formFields: [PlayValue] {
        let action = ctx.block["action"].string
        if !action.isEmpty && action != "rows.add" {        // a to-do, a timer, a counter: a title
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
            } label: {
                Text(verbatim: ctx.block["submit"].string.isEmpty ? "Add" : ctx.block["submit"].string)
            }
            .buttonStyle(.borderedProminent)
            .accessibilityIdentifier("pg-submit")
        }
    }
}

struct PlayButton: View {
    let ctx: PlayBlockContext
    var body: some View {
        Button {
            ctx.act(ctx.block["action"].string, ctx.block["values"].object.mapValues(\.any), nil)
        } label: { Text(verbatim: ctx.block["label"].string) }
        .buttonStyle(.bordered)
    }
}

/// A source's items, one row each; a tab's own record shows the fields the
/// block names, the app's sources their title (and time).
struct PlayList: View {
    let ctx: PlayBlockContext
    @State private var editing: PlayValue?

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

    var body: some View {
        let items = ctx.data["items"].array
        VStack(alignment: .leading, spacing: 6) {
            if items.isEmpty {
                Text("Nothing here yet.").foregroundColor(.secondary)
            }
            ForEach(Array(items.enumerated()), id: \.offset) { _, item in
                let rid = item["id"].string
                HStack {
                    if source == "todos" && actions.contains("todo.toggle") {
                        Button { ctx.act("todo.toggle", [:], rid) } label: {
                            Image(systemName: item["completed"].bool ? "checkmark.circle.fill" : "circle")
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
                            Button { ctx.act("rows.delete", [:], rid) } label: { Image(systemName: "trash") }
                                .buttonStyle(.plain).foregroundColor(.red).accessibilityIdentifier("pg-delete")
                        }
                    }
                }
            }
        }
        .sheet(item: Binding(get: { editing.map { PlayEditing(item: $0) } }, set: { editing = $0?.item })) { e in
            PlayEditSheet(ctx: ctx, item: e.item)
        }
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
    @Environment(\.dismiss) private var dismiss
    @State private var input = PlayFieldValues()

    var body: some View {
        StackNavigation {
            Form {
                ForEach(ctx.fields, id: \.self) { f in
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
                        var values = input.values(for: ctx.fields)
                        for f in ctx.fields where values[f["key"].string] == nil { values[f["key"].string] = NSNull() }
                        ctx.act("rows.update", values, item["id"].string)
                        dismiss()
                    }
                }
            }
        }
        .onAppear {
            for f in ctx.fields {
                let k = f["key"].string
                if f["type"].string == "bool" { input.flags[k] = item["data"][k].bool }
                else { input.text[k] = item["data"][k].string }
            }
        }
    }
}

/// Today's section: each record's two texts side by side.
struct PlayTextPair: View {
    let ctx: PlayBlockContext
    var body: some View {
        let items = ctx.data["items"].array
        let first = Int(ctx.data["index"].number ?? 0)
        let total = Int(ctx.data["total"].number ?? 0)
        VStack(alignment: .leading, spacing: 10) {
            Text(verbatim: ctx.data["finished"].bool ? "Finished: all \(total) read."
                 : items.isEmpty ? "Nothing to read yet." : "\(first + 1)–\(first + items.count) of \(total)")
                .font(.footnote).foregroundColor(.secondary)
            ForEach(Array(items.enumerated()), id: \.offset) { _, item in
                HStack(alignment: .top, spacing: 12) {
                    Text(verbatim: item["data"][ctx.block["left"].string].string)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    Text(verbatim: item["data"][ctx.block["right"].string].string)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
            }
        }
    }
}

/// A square per day, filled when it is done; a tap marks or unmarks it.
struct PlayDayMarks: View {
    let ctx: PlayBlockContext
    var body: some View {
        let days = ctx.data["days"].array
        let streak = Int(ctx.data["streak"].number ?? 0)
        let today = ctx.data["today"].string
        VStack(alignment: .leading, spacing: 8) {
            Text(verbatim: [ctx.block["label"].string, "\(streak) day\(streak == 1 ? "" : "s") in a row"]
                    .filter { !$0.isEmpty }.joined(separator: " · "))
                .font(.subheadline)
            LazyVGrid(columns: Array(repeating: GridItem(.fixed(26), spacing: 5), count: 7), alignment: .leading,
                      spacing: 5) {
                ForEach(Array(days.enumerated()), id: \.offset) { _, d in
                    let done = d["done"].bool
                    Button {
                        if done, !d["row"].string.isEmpty {
                            ctx.act("rows.delete", [:], d["row"].string)
                        } else {
                            ctx.act("rows.add", [ctx.block["field"].string: d["date"].string], nil)
                        }
                    } label: {
                        RoundedRectangle(cornerRadius: 4)
                            .fill(done ? Color.accentColor : Color(.systemGray5))
                            .overlay(RoundedRectangle(cornerRadius: 4)
                                .stroke(Color.accentColor, lineWidth: d["date"].string == today ? 2 : 0))
                            .frame(width: 26, height: 26)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(Text(verbatim: d["date"].string + (done ? ", done" : "")))
                }
            }
        }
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
    static func value(_ kind: String, _ v: PlayValue, item: PlayValue, now: Date = Date()) -> String {
        switch kind {
        case "duration":
            var secs = v.number ?? 0
            if item["running"].bool { secs += max(0, now.timeIntervalSince1970 - (item["as_of"].number ?? 0)) }
            let s = Int(secs)
            return String(format: "%d:%02d:%02d", s / 3600, s % 3600 / 60, s % 60)
        case "money":
            return (String(format: "%.2f", v.number ?? 0) + " " + item["currency"].string)
                .trimmingCharacters(in: .whitespaces)
        case "count":
            return v.isNull ? "0" : v.string
        case "time":
            let t = v.string
            return t.count >= 16 ? String(t.dropFirst(11).prefix(5)) : t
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

    private func label(_ action: String, _ item: PlayValue) -> String {
        switch action {
        case "timer.toggle": return item["running"].bool ? "Stop" : "Start"
        case "counter.add": return "+1"
        case "counter.subtract": return "-1"
        default: return action
        }
    }

    var body: some View {
        let items = ctx.data["items"].array
        let keys = ctx.data["keys"].array
        let actions = ctx.block["actions"].array.map(\.string)
        VStack(alignment: .leading, spacing: 10) {
            if items.isEmpty {
                Text("Nothing here yet.").foregroundColor(.secondary)
            }
            ForEach(Array(items.enumerated()), id: \.offset) { _, item in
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
                            }
                        }
                        // an item made offline has no id until the Mac answers
                        if !item["id"].string.isEmpty {
                            HStack {
                                ForEach(actions, id: \.self) { a in
                                    Button {
                                        ctx.act(a, a == "timer.toggle" ? ["running": item["running"].bool] : [:],
                                                item["id"].string)
                                    } label: { Text(verbatim: label(a, item)) }
                                    .buttonStyle(.bordered)
                                    .accessibilityIdentifier("pg-card-\(a)")
                                }
                            }
                        }
                    }
                    .padding(12)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(RoundedRectangle(cornerRadius: 10).stroke(Color.secondary.opacity(0.3)))
                }
            }
        }
    }
}
