import SwiftUI

/// "This phone's name" (TASKS 62): what the hub calls this phone in History
/// and the devices list. Saved here at once and renamed on the hub with
/// `POST /devices/<id>/rename`; away from the hub it is sent the next time
/// the phone enrols. The hub's own name is shown above it, read from the hub.
struct PhoneNameSection: View {
    @EnvironmentObject var api: APIClient
    @State private var name = ""
    @State private var note = ""
    @State private var saving = false
    @FocusState private var focused: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Names").font(.subheadline.weight(.semibold))
            if !Hub.name.isEmpty {
                LabeledContent("Server", value: Hub.name)
                    .accessibilityIdentifier("hub-name")
            }
            HStack {
                TextField("This phone's name", text: $name)
                    .textInputAutocapitalization(.words)
                    .autocorrectionDisabled()
                    .focused($focused)
                    .submitLabel(.done)
                    .onSubmit { Task { await save() } }
                    .accessibilityIdentifier("phone-name")
                Button("Save") { Task { await save() } }
                    .disabled(saving || Hub.clean(name).isEmpty || Hub.clean(name) == Hub.phoneLabel)
                    .accessibilityIdentifier("phone-name-save")
            }
            .padding(10)
            .background(Color(.systemBackground))
            .cornerRadius(8)
            Text(note.isEmpty ? "What \(Hub.the) calls this phone in History and its devices list." : note)
                .font(.caption).foregroundColor(.secondary)
        }
        .onAppear { if name.isEmpty { name = Hub.phoneLabel } }
    }

    private func save() async {
        saving = true; defer { saving = false }
        focused = false
        let err = await api.renameThisPhone(name)
        name = Hub.phoneLabel
        note = err ?? "Saved. \(Hub.The) now calls this phone \(Hub.phoneLabel)."
    }
}
