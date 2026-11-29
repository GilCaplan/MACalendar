import SwiftUI

/// Which events of a series an edit or a delete reaches (DEVQA Q98, TASKS 71):
/// just this one, back to a date, forward to a date, or the whole series. The
/// hub does the work (`PATCH|DELETE /events/<id>/series` with `scope`, `from`,
/// `to`); the phone only asks. The same four choices as the Mac's picker
/// (`calendar_ui/series_scope.py`), dates inclusive and kept inside the series.
struct SeriesScopeSheet: View {
    enum Choice: String, CaseIterable, Identifiable {
        case this, back, forward, all
        var id: String { rawValue }
        var label: String {
            switch self {
            case .this: return "Just this one"
            case .back: return "This one and the ones before it"
            case .forward: return "This one and the ones after it"
            case .all: return "The whole series"
            }
        }
    }

    /// (scope, from, to) in the hub's words: "this" | "range" | "all".
    struct Span: Equatable {
        let scope: String
        let from: String?
        let to: String?
    }

    let verb: String            // "Change" or "Delete"
    let day: Date
    let first: Date
    let last: Date
    let onDone: (Span) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var choice: Choice = .this
    @State private var backTo: Date
    @State private var forwardTo: Date

    init(verb: String, day: Date, first: Date, last: Date, onDone: @escaping (Span) -> Void) {
        self.verb = verb
        self.day = day
        self.first = min(first, day)
        self.last = max(last, day)
        self.onDone = onDone
        _backTo = State(initialValue: min(first, day))
        _forwardTo = State(initialValue: max(last, day))
    }

    static func span(_ choice: Choice, day: Date, backTo: Date, forwardTo: Date) -> Span {
        let f = ISO8601DateFormatter.yyyyMMdd
        let d = f.string(from: day)
        switch choice {
        case .this: return Span(scope: "this", from: d, to: d)
        case .back: return Span(scope: "range", from: f.string(from: min(backTo, day)), to: d)
        case .forward: return Span(scope: "range", from: d, to: f.string(from: max(forwardTo, day)))
        case .all: return Span(scope: "all", from: nil, to: nil)
        }
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Picker("Which events", selection: $choice) {
                        ForEach(Choice.allCases) { Text($0.label).tag($0) }
                    }
                    .pickerStyle(.inline)
                    .labelsHidden()
                    .accessibilityIdentifier("series-scope")
                    if choice == .back {
                        DatePicker("Back to", selection: $backTo, in: first...day,
                                   displayedComponents: .date)
                    }
                    if choice == .forward {
                        DatePicker("Through", selection: $forwardTo, in: day...last,
                                   displayedComponents: .date)
                    }
                } header: {
                    Text("This event repeats. \(verb) which of its events?")
                } footer: {
                    if verb == "Change" && choice != .this {
                        Text("For more than one event, the title, times, place, notes, "
                             + "category and reminder change; the date and the repeat stay "
                             + "as they are.")
                    }
                }
            }
            .navigationTitle("\(verb) a repeating event")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button(verb, role: verb == "Delete" ? .destructive : nil) {
                        onDone(Self.span(choice, day: day, backTo: backTo, forwardTo: forwardTo))
                        dismiss()
                    }
                    .accessibilityIdentifier("series-scope-done")
                }
            }
        }
        .presentationDetents([.medium, .large])
    }
}
