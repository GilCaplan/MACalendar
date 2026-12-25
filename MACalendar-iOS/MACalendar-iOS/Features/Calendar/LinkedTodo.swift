import SwiftUI

// A to-do and an event linked as ONE THING (Gil, 2026-09-25: "add a linking
// feature between todo and events, they can be linked and the same thing").
//
// Two ways in, mirroring the Mac:
//   • an event's detail sheet — `LinkedTodoSection`: its to-do (tick it off
//     from here), Unlink; or "Also add as a to-do" / "Link a to-do…"
//   • the Tasks card, drawn by the playground renderer (`tasks.json`)
// The Mac owns the link and its rules (`db` "A to-do and an event linked as
// ONE THING"); nothing here decides anything.

struct LinkedTodoSection: View {
    @EnvironmentObject var api: APIClient
    let eventId: Int
    /// "Show in Tasks" (TASKS 70): the editor saves, then goes to the to-do.
    var onShowInTasks: ((Int) -> Void)? = nil

    @State private var todo: Todo?
    @State private var loaded = false
    @State private var picking = false
    @State private var busy = false

    var body: some View {
        Section {
            if let todo {
                HStack(spacing: 10) {
                    Button { toggle(todo) } label: {
                        Image(systemName: todo.isDone ? "checkmark.circle.fill" : "circle")
                            .font(.title3)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(todo.isDone ? "mark not done" : "mark done")
                    Label(todo.title, systemImage: "link")
                        .strikethrough(todo.isDone)
                        .foregroundColor(todo.isDone ? .secondary : .primary)
                    Spacer()
                    if let onShowInTasks {
                        Button("Show") { onShowInTasks(todo.id) }
                            .buttonStyle(.borderless)
                            .accessibilityLabel("show in tasks")
                    }
                    Button("Unlink") { run { try await api.unlinkTodo(todoId: todo.id) } }
                        .buttonStyle(.borderless)
                }
            } else if loaded {
                Button {
                    run { try await api.addLinkedTodo(eventId: eventId) }
                } label: {
                    Label("Also add as a to-do", systemImage: "checklist")
                }
                Button { picking = true } label: {
                    Label("Link a to-do…", systemImage: "link")
                }
            } else {
                ProgressView()
            }
        } header: {
            Text("To-do")
        } footer: {
            if todo != nil {
                Text("Linked: renaming or moving one changes the other. Deleting the event removes the to-do.")
            }
        }
        .disabled(busy || eventId <= 0)
        .task(id: eventId) { await load() }
        .onChange(of: api.refreshTick) { _ in Task { await load() } }
        .sheet(isPresented: $picking) {
            TodoPickerSheet { picked in
                run { try await api.linkTodo(todoId: picked.id, eventId: eventId) }
            }
            .environmentObject(api)
        }
    }

    private func load() async {
        todo = try? await api.linkedTodo(eventId: eventId)
        loaded = true
    }

    private func toggle(_ t: Todo) {
        run { _ = try await api.toggleTodo(id: t.id) }
    }

    private func run(_ work: @escaping () async throws -> Void) {
        busy = true
        Task {
            do { try await work() } catch { api.announceRefusal(error, doing: "link the to-do") }
            await load()
            busy = false
        }
    }
}

/// Open to-dos with no event yet, searchable.
struct TodoPickerSheet: View {
    @EnvironmentObject var api: APIClient
    @Environment(\.dismiss) private var dismiss
    let onPick: (Todo) -> Void

    @State private var todos: [Todo] = []
    @State private var query = ""

    private var shown: [Todo] {
        let open = todos.filter { $0.linkedEventId == nil && !$0.isDone }
        let q = query.trimmingCharacters(in: .whitespaces).lowercased()
        return q.isEmpty ? open : open.filter { $0.title.lowercased().contains(q) }
    }

    var body: some View {
        NavigationStack {
            List(shown) { t in
                Button {
                    onPick(t)
                    dismiss()
                } label: {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(t.title).foregroundColor(.primary)
                        if !t.dueDate.isEmpty {
                            Text("due \(t.dueDate)").font(.caption).foregroundColor(.secondary)
                        }
                    }
                }
            }
            .overlay {
                if shown.isEmpty {
                    Text("No open to-dos without an event").foregroundColor(.secondary)
                }
            }
            .searchable(text: $query)
            .navigationTitle("Link a to-do")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
            }
            .task { todos = (try? await api.todos(list: "all")) ?? [] }
        }
    }
}

/// Dated to-dos on the calendar (TASKS 70, gap 4): the Mac draws each open
/// to-do with a due date on its day; the phone now shows them too. A linked
/// one is left out, as on the Mac: its event already stands for it.
@MainActor
enum CalendarTodos {
    static func due(on day: String) -> [Todo] {
        LocalStore.shared.allTodos(list: nil, includeCompleted: false)
            .filter { $0.dueDate == day && $0.linkedEventId == nil }
    }

    /// Tap: go to it in Tasks, scrolled into view and lit.
    static func open(_ todo: Todo) {
        TaskFocus.shared.todoId = todo.id
        FeatureRouter.shared.show("tasks")
    }
}
