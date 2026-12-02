import SwiftUI

/// One playground tab, drawn from its description (T9c): the blocks in order,
/// each through `PlayBlocks.registry`. It draws the phone's copy at once and
/// asks the Mac for a fresh one behind it, so it works on a train.
struct PlaygroundTabView: View {
    let name: String
    @EnvironmentObject var api: APIClient
    @ObservedObject private var store = PlaygroundStore.shared

    var body: some View {
        let view = store.view(name)
        let tab = view["tab"]
        let data = view["data"]
        let fields = tab["fields"].array
        StackNavigation {
            ScrollViewReader { proxy in
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    if let why = store.refusal {
                        Text(verbatim: why).font(.footnote).foregroundColor(.red)
                            .accessibilityIdentifier("pg-refusal")
                    }
                    if view.isNull {
                        Text("This tab hasn't been loaded on this phone yet. It will be once \(Hub.the) answers.")
                            .foregroundColor(.secondary)
                    }
                    ForEach(Array(tab["blocks"].array.enumerated()), id: \.offset) { i, block in
                        let key = block["id"].string.isEmpty ? String(i) : block["id"].string
                        // a block of another record set reads that set's fields and writes to it
                        let set = block["set"].string
                        PlayBlocks.view(PlayBlockContext(
                            block: block, data: data[key],
                            fields: set.isEmpty ? fields : tab["sets"][set].array,
                            act: { action, values, rowId in
                                Task { await store.act(tab: name, action: action, values: values,
                                                       rowId: rowId, recordSet: set, api: api) }
                            },
                            ask: { action, values, rowId, reload in
                                await store.ask(tab: name, action: action, values: values, rowId: rowId,
                                                recordSet: set, reload: reload, api: api)
                            }))
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding()
            }
            // An event's "Show in Tasks" (TASKS 70): scroll to the to-do's card.
            // A done one or a filter that hides it leaves the tab where it is.
            .onReceive(TaskFocus.shared.$todoId) { id in
                guard name == "tasks", let id else { return }
                TaskFocus.shared.todoId = nil
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) {
                    withAnimation { proxy.scrollTo("item-\(id)", anchor: .center) }
                }
            }
            }
            .refreshable { await store.refreshView(name, api: api) }
            // A fetch that failed while the hub was restarting left the tab stale:
            // reload when it comes back, as the hand-built Tasks screen did.
            .onReceive(api.$refreshTick) { _ in Task { await store.refreshView(name, api: api) } }
            // Tasks kept its voice button when it became a description; a command
            // that wrote a to-do reloads the tab (iOS reloads only what changed).
            .overlay(alignment: .bottom) {
                if name == "tasks" {
                    VoiceButton(onRefresh: { refresh in
                        if refresh == "todos" || refresh == "both" {
                            Task { await store.refreshView(name, api: api) }
                        }
                    })
                    .padding(.bottom, 24)
                }
            }
            .navigationTitle(Text(verbatim: tab["label"].string.isEmpty ? name : tab["label"].string))
        }
        .task { await store.refreshView(name, api: api) }
    }
}
