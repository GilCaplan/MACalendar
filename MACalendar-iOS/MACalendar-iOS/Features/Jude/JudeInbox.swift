import SwiftUI
import UIKit

/// A question for Jude from elsewhere in the app (a passage of a daily
/// reading, Gil 2026-12-02): put here, then the Jude tab is shown, and the
/// Jude view takes it and asks it as if it had been typed there.
@MainActor
final class JudeInbox: ObservableObject {
    static let shared = JudeInbox()
    @Published var pending: String?

    /// Ask Jude, and go to its tab.
    func ask(_ question: String) {
        pending = question
        FeatureRouter.shared.show("jude")
    }

    /// The words sent: the question, then the passage it is about and where
    /// it is from, so Jude's retrieval is grounded on the text itself.
    static func question(_ prompt: String, passage: String, from ref: String) -> String {
        let q = prompt.trimmingCharacters(in: .whitespacesAndNewlines)
        let p = passage.trimmingCharacters(in: .whitespacesAndNewlines)
        return [q.isEmpty ? "Explain this passage." : q, "", "On \(ref): \u{201C}\(p)\u{201D}"]
            .joined(separator: "\n")
    }
}

/// A passage of a reading, the part to ask about highlighted by the reader
/// (all of it when nothing is), and the question: Ask Jude sends both.
struct AskJudeSheet: View {
    let ref: String
    let texts: [String]
    @Environment(\.dismiss) private var dismiss
    @State private var selected: [Int: String] = [:]
    @State private var prompt = ""

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    ForEach(Array(texts.enumerated()), id: \.offset) { i, t in
                        SelectableText(text: t) { selected[i] = $0 }
                            .frame(minHeight: 80)
                    }
                } header: { Text(verbatim: ref) } footer: {
                    Text("Highlight the words you mean, or leave it and Jude reads the whole passage.")
                }
                Section("Your question") {
                    TextField("What does this mean?", text: $prompt, axis: .vertical)
                        .lineLimit(2...6)
                        .accessibilityIdentifier("ask-jude-prompt")
                }
            }
            .navigationTitle("Ask Jude")
            .navigationBarTitleDisplayMode(.inline)
            .scrollDismissesKeyboard(.interactively)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Ask") {
                        let picked = selected.keys.sorted().compactMap { selected[$0] }.filter { !$0.isEmpty }
                        let passage = picked.isEmpty ? texts.filter { !$0.isEmpty }.joined(separator: "\n")
                                                     : picked.joined(separator: "\n")
                        dismiss()
                        JudeInbox.shared.ask(JudeInbox.question(prompt, passage: passage, from: ref))
                    }
                    .accessibilityIdentifier("ask-jude-send")
                }
            }
        }
    }
}

/// Text the reader can highlight in (a read-only UITextView), reporting the
/// highlighted words as they change.
struct SelectableText: UIViewRepresentable {
    let text: String
    let onSelect: (String) -> Void

    func makeUIView(context: Context) -> UITextView {
        let v = UITextView()
        v.isEditable = false
        v.isSelectable = true
        v.isScrollEnabled = false
        v.backgroundColor = .clear
        v.font = .preferredFont(forTextStyle: .body)
        v.adjustsFontForContentSizeCategory = true
        v.textContainerInset = .zero
        v.textContainer.lineFragmentPadding = 0
        v.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        v.delegate = context.coordinator
        return v
    }

    func updateUIView(_ v: UITextView, context: Context) {
        if v.text != text {
            v.text = text
            let rtl = text.unicodeScalars.first { $0.properties.isAlphabetic }
                .map { (0x0590...0x08FF).contains($0.value) } ?? false
            v.textAlignment = rtl ? .right : .left
        }
    }

    func makeCoordinator() -> Coordinator { Coordinator(onSelect) }

    final class Coordinator: NSObject, UITextViewDelegate {
        let onSelect: (String) -> Void
        init(_ onSelect: @escaping (String) -> Void) { self.onSelect = onSelect }
        func textViewDidChangeSelection(_ v: UITextView) {
            guard let r = v.selectedTextRange else { return }
            onSelect(v.text(in: r) ?? "")
        }
    }
}
