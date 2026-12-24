"""Playground tabs on the phone (T9c), mirroring the Mac's renderer. CI has
no Xcode: this reads the Swift; the Mac runner builds it."""
from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2] / "MACalendar-iOS"
IOS = ROOT / "MACalendar-iOS"
PG = IOS / "Features/Playground"


def _src(name: str) -> str:
    return (PG / name).read_text(encoding="utf-8")


def test_one_registry_names_every_block_the_schema_has():
    from assistant.playground.spec import BLOCK_TYPES
    named = set(BLOCK_TYPES)
    src = _src("PlaygroundBlocks.swift")
    assert named <= set(re.findall(r'"(\w+)": \{ AnyView', src)), "a block the phone cannot draw"
    assert "registry[ctx.block[\"type\"].string]" in src and "can't show" in src, "unknown = a note"


def test_the_actions_are_the_macs_five_fixed_routes():
    src = _src("PlaygroundModels.swift")
    for route in ('"/tabs/\\(t)/rows"', '"/tabs/\\(t)/rows/\\(r)"', '"/todos"', '"/todos/\\(r)/toggle"'):
        assert route in src, route
    for action in ("rows.add", "rows.update", "rows.delete", "todo.create", "todo.toggle"):
        assert f'"{action}"' in src
    assert "default: return nil" in src, "anything else is refused"


def test_untrusted_text_is_never_markdown():
    for name in ("PlaygroundBlocks.swift", "PlaygroundTabView.swift"):
        src = _src(name)
        # every Text built from a description or a record is verbatim
        assert not re.search(r'\bText\((ctx|item|tab|block|field)', src), name
        assert "Text(verbatim:" in src


def test_it_draws_offline_from_its_own_copy_and_queues_writes():
    src = _src("PlaygroundStore.swift")
    assert 'featureFolder("playground")' in src and "view-\\(name).json" in src
    assert "api.mutate(" in src, "a write while the Mac is away waits in the queue"
    assert "applyLocally" in src, "shown at once, before the Mac answers"
    assert '"/tabs"' in src and "/view" in src


def test_custom_tabs_follow_the_built_ins_and_the_router_knows_them():
    shell = (IOS / "Views/ContentView.swift").read_text(encoding="utf-8")
    assert "visibility.visible + playground.features" in shell
    assert "PlaygroundStore.shared.refresh(api: api)" in shell
    reg = (IOS / "Features/FeatureRegistry.swift").read_text(encoding="utf-8")
    assert "PlaygroundStore.shared.has(name)" in reg and "func bounceOffMissing()" in reg
    assert "1000 + t.order" in _src("PlaygroundStore.swift")


def test_the_files_are_in_the_project():
    proj = (ROOT / "MACalendar-iOS.xcodeproj/project.pbxproj").read_text(encoding="utf-8")
    for name in ("PlaygroundModels.swift", "PlaygroundStore.swift", "PlaygroundBlocks.swift",
                 "PlaygroundTabView.swift"):
        assert name in proj, name


def test_the_app_bundles_the_built_in_descriptions_and_reads_them_from_there():
    """The built-in tabs' descriptions ship INSIDE the app, so the phone draws
    its tab bar on a train: the repo's builtin/ folder is a folder reference
    in the app's Resources phase (`xcode_add.py --resources`), and the store
    reads the same folder name back out of the bundle."""
    import sys
    sys.path.insert(0, str(ROOT.parent / "scripts"))
    try:
        import xcode_add
    finally:
        sys.path.pop(0)
    proj = xcode_add.Project((ROOT / "MACalendar-iOS.xcodeproj/project.pbxproj").read_text(encoding="utf-8"))
    assert "../assistant/playground/builtin" in proj.bundled_folders("MACalendar-iOS")
    store = _src("PlaygroundStore.swift")
    assert 'subdirectory: "builtin"' in store
    # drawn as a SECOND tab beside the real one, from the shipped copy until read
    assert "t.name + Self.described" in store and "shipped[name]" in store
    assert "store.view(name)" in _src("PlaygroundTabView.swift")
    settings = (ROOT / "MACalendar-iOS/Views/SettingsView.swift").read_text(encoding="utf-8")
    assert 'AppStorage("playgroundBuiltins")' in settings and "setUseBuiltinDescriptions" in settings


def test_xcode_add_bundles_a_folder_once(tmp_path):
    import sys
    sys.path.insert(0, str(ROOT.parent / "scripts"))
    try:
        import xcode_add
    finally:
        sys.path.pop(0)
    text = (ROOT / "MACalendar-iOS.xcodeproj/project.pbxproj").read_text(encoding="utf-8")
    p = xcode_add.Project(text)
    assert p.add_folder("../some/where", "MACalendar-iOS")
    assert not p.add_folder("../some/where", "MACalendar-iOS")
    assert "../some/where" in xcode_add.Project(p.text).bundled_folders("MACalendar-iOS")


def test_the_phone_maps_every_named_action_the_schema_has():
    from assistant.playground.spec import ACTIONS
    src = _src("PlaygroundModels.swift")
    for action in ACTIONS:
        assert f'"{action}"' in src, action
    for route in ('"/timers/\\(r)/start"', '"/timers/\\(r)/stop"', '"/counters/\\(r)/press"'):
        assert route in src, route
    assert '"start_time": now' in src and '"pressed_at"' in src, "a queued tap keeps its own instant"
    blocks = _src("PlaygroundBlocks.swift")
    assert 'TimelineView(.periodic(from: .now, by: item["running"].bool ? 1 : 3600))' in blocks, "a running clock ticks"
    assert 'case "timer.toggle", "counter.add"' in _src("PlaygroundStore.swift") or \
        'case "counter.add", "counter.subtract"' in _src("PlaygroundStore.swift")


def test_the_phone_knows_every_source_that_applies_edits_or_confirms():
    from assistant.playground.spec import APPLY_SOURCES, CONFIRM_ACTIONS, EDITABLE
    src = _src("PlaygroundBlocks.swift")
    for source, (preview, apply) in APPLY_SOURCES.items():
        assert f'"{source}": ("{preview}", "{apply}")' in src
    for source, ed in EDITABLE.items():
        assert f'"{source}": "{ed["save"]}"' in src
    for action in CONFIRM_ACTIONS:
        assert f'"{action}"' in src.split("static let confirmFirst")[1].split("]")[0]
    assert "DatePicker(" in src and "confirmationDialog(" in src
    assert "func ask(" in _src("PlaygroundStore.swift")


def test_a_block_of_another_record_set_reads_and_writes_that_set():
    view = _src("PlaygroundTabView.swift")
    assert 'tab["sets"][set].array' in view and "recordSet: set" in view
    assert 'req.path + "?set=" + rs' in _src("PlaygroundModels.swift")
    assert 'b["set"].string == recordSet' in _src("PlaygroundStore.swift")


def test_the_period_grid_moves_months_and_saves_into_its_set():
    blocks = _src("PlaygroundBlocks.swift")
    assert "struct PlayPeriodGrid" in blocks and '"rows.update"' in blocks and '"rows.add"' in blocks
    assert '["period": period]' in blocks
    assert "recordSet: set, reload: reload" in _src("PlaygroundTabView.swift")


def test_the_time_chart_is_drawn_with_swift_charts():
    blocks = _src("PlaygroundBlocks.swift")
    assert "import Charts" in blocks and "struct PlayTimeChart" in blocks
    assert "LineMark(" in blocks and "BarMark(" in blocks


def test_the_grid_draws_budget_against_actual_bars():
    blocks = _src("PlaygroundBlocks.swift")
    assert 'data["bars"].array.count == 2' in blocks and '"pg-grid-bar"' in blocks
    assert "> budget ? Color.red : Color.green" in blocks


def test_flags_are_drawn_as_plain_lines_coloured_by_tone():
    blocks = _src("PlaygroundBlocks.swift")
    assert "struct PlayFlags" in blocks and '"pg-flag"' in blocks
    assert 'Text(verbatim: x["label"].string' in blocks


def test_money_shows_the_tabs_currency():
    blocks = _src("PlaygroundBlocks.swift")
    assert "static func money(" in blocks
    assert blocks.count('ctx.data["currency"].string') >= 2 and '"Amounts in "' in blocks


def test_forms_draw_the_inputs_the_server_sends_and_coursework_actions_route():
    blocks, models = _src("PlaygroundBlocks.swift"), _src("PlaygroundModels.swift")
    assert 'ctx.data["inputs"].array' in blocks and 'case "pick":' in blocks
    assert 'tag(o["id"].string)' in blocks and 'case "assignment.toggle": return "Done"' in blocks
    for route in ('"/courses"', '"/assignments"', '"/assignments/\\(r)/toggle"'):
        assert route in models, route


def test_the_pick_queue_and_the_label_routes():
    blocks, models = _src("PlaygroundBlocks.swift"), _src("PlaygroundModels.swift")
    assert "struct PlayPickQueue" in blocks and '"the app guesses "' in blocks
    assert '"/labels"' in models and '"/labels/retrain"' in models


def test_cards_edit_settings_open_details_and_confirm_a_cash_out():
    blocks, models = _src("PlaygroundBlocks.swift"), _src("PlaygroundModels.swift")
    assert "struct PlayDetailSheet" in blocks and 'settings: ctx.data["edit"]' in blocks
    assert '["plan.unapply", "counter.cashout",' in blocks
    assert '"/counters/\\(r)/cashout"' in models and "enum PlayItemSettings" in models
    assert '["item": String(' in models


def test_ranker_searches_open_and_update_on_the_phone():
    models = _src("PlaygroundModels.swift")
    assert '"/ranker/history/\\(r)/open"' in models and '"/ranker/history/\\(r)"' in models
    assert '"name"' in models.split("enum PlayItemSettings")[1]


def test_a_queue_can_reveal_its_answer_and_flashcards_route():
    blocks, models = _src("PlaygroundBlocks.swift"), _src("PlaygroundModels.swift")
    assert 'Button("Show answer")' in blocks and 'data["option_values"]' in blocks and 'item["send"]' in blocks
    for route in ('"/flashcards/review"', '"/flashcards/sets/\\(set)/cards"', '"/flashcards/sets/\\(r)"'):
        assert route in models, route


def test_a_time_input_and_the_event_route():
    assert 'case "time":' in _src("PlaygroundBlocks.swift")
    assert '"/events"' in _src("PlaygroundModels.swift")


def test_tasks_edit_and_go_on_the_calendar_from_the_phone():
    models = _src("PlaygroundModels.swift")
    assert '"/todos/\\(r)/event"' in models and '"/todos/\\(r)"' in models
    assert '"priority": ["none", "low", "medium", "high"]' in models


def test_labels_and_grades_wait_in_the_offline_queue():
    store = _src("PlaygroundStore.swift")
    assert 'static let queuedWhenAway: Set<String> = ["label.record", "flashcard.review"]' in store
    assert "try await api.mutate(req.path" in store


def test_detail_rows_act_and_cards_take_their_colour_on_the_phone():
    from assistant.playground.spec import DETAIL_ACTIONS
    blocks, models = _src("PlaygroundBlocks.swift"), _src("PlaygroundModels.swift")
    for a in DETAIL_ACTIONS:
        assert f'"{a}"' in models, a
    assert "struct PlayRowFormSheet" in blocks and 'shown["row_actions"]' in blocks
    assert '"timer_session.delete", "counter_press.delete"' in blocks.split("static let confirmFirst")[1]
    assert 'PlayFormat.colour(item["color"].string)' in blocks and 'case "date", "time", "datetime":' in blocks and 'PlayWhenInput' in blocks
    assert '"/timer_sessions/\\(r)/split"' in models and "static func instant(" in models


def test_the_phone_resets_a_counter_with_the_count_said():
    blocks, models = _src("PlaygroundBlocks.swift"), _src("PlaygroundModels.swift")
    assert '"/counters/\\(r)/reset"' in models and '"/counter_payouts/\\(r)"' in models
    assert 'Discard all \\(c.count) press' in blocks and 'case "counter.reset": return "Reset count to zero"' in blocks


def test_coursework_gaps_route_and_draw_on_the_phone():
    blocks, models = _src("PlaygroundBlocks.swift"), _src("PlaygroundModels.swift")
    for route in ('"/courses/\\(r)/move"', '"/assignments/completed?course_id=\\(r)"', '"/assignments/\\(r)/event"'):
        assert route in models, route
    assert 'if k == "partners"' in models and '"number"' in models.split("static let texts")[1].split("\n")[0]
    assert "static func due(" in blocks and 'Delete all \\(c.count) completed assignment' in blocks
    assert '"course.clear_completed": "done"' in blocks


def test_an_app_item_made_or_ticked_offline_shows_at_once():
    store = _src("PlaygroundStore.swift")
    assert '"course.create": "courses"' in store and '"assignment.create": "assignments"' in store
    assert 'static let goneWhenTicked: Set<String> = ["assignment.toggle", "todo.toggle"]' in store
    assert 'block["items"] = .arr([made] + (block["items"]?.array ?? []))' in store
    assert '["id": .str(""), "title": .str(title), "local": .str(local)' in store, "shown at once, no id yet"


def test_tasks_lists_done_and_clear_on_the_phone():
    blocks, models = _src("PlaygroundBlocks.swift"), _src("PlaygroundModels.swift")
    assert '"/todos/\\(r)/move"' in models and '"/todos/\\(r)/link"' in models and '"/todos/completed"' in models
    assert 'ctx.data["clear"]["count"]' in blocks and 'Delete all \\(c.count) completed task' in blocks
    assert 'if k == "partners" || k == "tags"' in models and 'if k == "quantity"' in models


def test_the_phone_draws_session_totals_and_puts_a_crowded_card_under_more():
    blocks = _src("PlaygroundBlocks.swift")
    assert '"session_totals": { AnyView(PlaySessionTotals(ctx: $0)) }' in blocks
    assert "ShareLink(item: data[\"csv\"].string" in blocks and '"timers": Array(t).sorted()' in blocks
    assert "static let cardButtons = 4" in blocks and "Menu {" in blocks
    assert 'values["timers"] != nil' in _src("PlaygroundModels.swift")


def test_the_phone_orders_cards_and_asks_before_clearing_synced_tasks():
    blocks = _src("PlaygroundBlocks.swift")
    assert 'Picker("Order", selection: $order)' in blocks and "static func sorted(" in blocks
    assert '"todo.clear_synced": "Remove the tasks the calendar sync added?' in blocks
    models = _src("PlaygroundModels.swift")
    assert 'case "todo.sync":' in models and '("DELETE", "/todos/synced", nil)' in models


def test_the_phone_filters_cards_and_runs_the_tag_actions():
    blocks = _src("PlaygroundBlocks.swift")
    assert 'Picker("Show", selection: $picked)' in blocks and "static func filtered(" in blocks
    assert '["timer.toggle": "running", "tag.mode": "on"][a]' in blocks
    models = _src("PlaygroundModels.swift")
    assert '"tag.delete": "/tags"' in models and '("PATCH", "/config", ["todo": ["auto_tag":' in models
    assert '"/tags/suggestions/revise"' in models


def test_the_phone_links_a_task_and_heads_each_persons_section():
    blocks = _src("PlaygroundBlocks.swift")
    assert "static func sections(" in blocks and 'accessibilityIdentifier("pg-cards-section")' in blocks
    assert 'case "todo.link": return "Link"' in blocks
    assert '("PUT", "/todos/\\(todo)/link", ["event_id": event])' in _src("PlaygroundModels.swift")


def test_the_phone_adds_its_own_photos_as_a_source():
    src = _src("PhonePhotos.swift")
    assert 'requestAuthorization(for: .readWrite)' in src and '"/photos/sources"' in src
    assert '"/photos/phone/items"' in src and "presentLimitedLibraryPicker" in src
    assert "isNetworkAccessAllowed = true" in src, "an iCloud photo is fetched, not skipped"
    blocks = _src("PlaygroundBlocks.swift")
    assert "Add this phone's photos" in blocks and "Choose more photos" in blocks
    plist = (IOS / "Info.plist").read_text()
    assert "NSPhotoLibraryUsageDescription" in plist


def test_new_photos_go_on_their_own_only_when_switched_on_on_wifi_and_battery_allowing():
    src = _src("PhonePhotos.swift")
    assert 'forKey: "photos.autoSend") as? Bool ?? true' in src, "on unless switched off, behind the scenes"
    assert "didBecomeActiveNotification" in src and "batteryStateDidChangeNotification" in src
    assert "usesInterfaceType(.wifi)" in src and "!p.isExpensive" in src
    assert "minBattery: Float = 0.70" in src and ".charging" in src
    assert 'forKey: "photos.wifiOnly") as? Bool ?? true' in src, "Wi-Fi only unless switched off"
    assert "if auto, let why = waitReason" in src, "it stops mid-way when Wi-Fi or the battery says so"
    plist = (IOS / "Info.plist").read_text()
    assert "com.macalendar.app.photo-send" in plist and "<string>processing</string>" in plist
    assert 'static let taskID = "com.macalendar.app.photo-send"' in src
    assert "await phone.autoSync(api: api)" in _src("PlaygroundBlocks.swift")
    assert 'Button(phone.running ? "Sending' not in _src("PlaygroundBlocks.swift"), "no sync button in the tab"


def test_settings_has_the_photo_sending_controls():
    src = _src("PhonePhotos.swift")
    for label in ("Send new photos on their own", "Only on Wi-Fi", "Only while charging", "Battery at least",
                  "How often", "Photos per batch", "Send now"):
        assert f'"{label}' in src, label
    assert "batchSize" in src and "for start in stride(from: 0, to: todo.count, by: size)" in src
    settings = (IOS / "Views" / "SettingsView.swift").read_text()
    assert "PhotoSendSettingsView()" in settings and 'case .photos: return "Photo Finder"' in settings


def test_photos_go_on_a_schedule_from_a_start_and_retry_hourly_until_the_rules_allow():
    src = _src("PhonePhotos.swift")
    assert "case hourly, daily, weekly, monthly" in src
    assert 'DatePicker("Starting", selection: $phone.anchor, displayedComponents: [.date, .hourAndMinute])' in src
    assert "guard now >= nextDue else { return }" in src, "nothing goes before it is due"
    assert "static let retry: TimeInterval = 3600" in src and "retrying = true" in src
    assert "nextDue = PhotoSchedule.next(after: Date(), anchor: anchor, cadence: cadence)" in src, \
        "after a send that finished, back to the schedule"


def test_the_photo_task_is_registered_before_anything_is_submitted():
    """Submitting a BGTask request before its handler is registered aborts the app at launch."""
    src = _src("PhonePhotos.swift")
    body = src.split("static func registerBackground(api: APIClient) {")[1].split("\n    }\n")[0]
    assert body.index("BGTaskScheduler.shared.register(") < body.index("scheduleBackground()")
    assert "guard registered else { return }" in src


def test_a_refused_picture_search_says_the_hubs_reason():
    """The phone showed 'couldn't search right now' for a 400 the hub explained."""
    api = (IOS / "API" / "APIClient.swift").read_text()
    body = api.split("func searchByPicture(")[1].split("\n    }\n")[0]
    assert "throw APIError.serverError(raw)" in body
    assert "pick An object" in _src("PlaygroundBlocks.swift")


def test_one_search_box_and_the_keyboard_goes_down():
    blocks = _src("PlaygroundBlocks.swift")
    body = blocks.split("struct PlayPhotoSearch: View {")[1].split("\nstruct PlayQuery")[0]
    assert "PhotosPicker(selection: $item" in body and "request: request" in body, "a picture and words, one search"
    assert "typing = false" in body, "Search puts the keyboard down"
    assert "beginBackgroundTask" in body and "retryOnReturn" in body, "leaving the app does not lose the search"
    tab = _src("PlaygroundTabView.swift")
    assert ".scrollDismissesKeyboard(.interactively)" in tab and "placement: .keyboard" in tab
    api = (IOS / "API" / "APIClient.swift").read_text()
    assert 'fields.append(("request"' in api


def test_a_result_opens_large_with_the_share_sheet_and_thumbs_load_together():
    blocks = _src("PlaygroundBlocks.swift")
    assert "struct PlayPhotoViewer: View" in blocks and "ShareLink(item: file" in blocks
    assert '"/photos/full/' in blocks and "MagnificationGesture()" in blocks
    assert "withTaskGroup(of: (String, UIImage?).self)" in blocks, "thumbnails load side by side"
    assert "NSPhotoLibraryAddUsageDescription" in (IOS / "Info.plist").read_text(), "Save Image needs it"


def test_task_rows_are_neutral_but_for_overdue_and_today_on_the_phone():
    """Critique #16 (2026-12-24) replaced the accent behind every row, as on the Mac."""
    src = _src("PlaygroundBlocks.swift")
    row = src.split("private func compactRow(")[1].split("\n    /// a compact row's colour")[0]
    assert "accentColor.opacity(0.10)" not in row and "static let priorityTones" in src
    assert "Self.rowMark(item, keys)" in row and "return tone == .red || tone == .orange ? tone : nil" in src
    assert "PlayFormat.rtl(item[\"title\"].string) ? .rightToLeft" in row       # the whole row turns
    assert ".onTapGesture { if !ctx.data[\"edit\"].isNull" in row               # a tap opens it


def test_the_phone_draws_the_one_card_design_from_the_hubs_shape():
    """Critique #7 and #6: the figure, facts and primary come with the data; the totals tick."""
    src = _src("PlaygroundBlocks.swift")
    card = src.split("private func card(_ item: PlayValue")[1].split("static func factLine")[0]
    assert 'ctx.data["shape"]' in card and 'shape["figure"]' in card and 'shape["facts"]' in card
    assert 'shape["primary"]' in card and "Self.overflow(all, actions.count)" in card   # an older hub
    totals = src.split("struct PlaySessionTotals: View {")[1].split("\nstruct ")[0]
    assert "tickedSeconds(" in totals and 'data["as_of"]' in totals and "TimelineView(" in totals

def test_reading_text_goes_to_four_times_and_more_on_a_big_screen():
    src = _src("PlaygroundBlocks.swift")
    assert "Slider(value: $zoom, in: 0.7...4.0)" in src and "min(max(zoom, 0.7), 4.0)" in src
    assert "widthClass == .regular ? 1.3 : 1.0" in src

def test_one_kind_to_create_opens_its_form_straight_away():
    body = _src("PlaygroundBlocks.swift").split("struct PlayCreate: View {")[1].split("\nstruct ")[0]
    assert "if options.count == 1" in body and "Button { open(options[0]) }" in body

def test_any_number_of_results_and_shirtless_photos_hidden_with_show_them():
    blocks = _src("PlaygroundBlocks.swift")
    assert '@AppStorage("photos.k")' in blocks and "in: 1...200" in blocks
    assert '"show_all": showAll' in blocks and 'Button("Show them")' in blocks
    assert '"Hide shirtless photos"' in _src("PhonePhotos.swift")
    assert 'case "photo.settings":' in _src("PlaygroundModels.swift")


def test_a_task_added_by_hand_is_whole_before_the_view_is_read_again():
    """2026-12-05: a task added on the phone stayed a bare title with no tick,
    menu or tag. The create was answered by the Mac standing in for the hub
    (Q96) or queued, and only a re-read of the tab gave it an id, which neither
    can serve (`/tabs` is the hub's). The answer's id now fills it in; a queued
    one says it is waiting; a refused one goes."""
    store = _src("PlaygroundStore.swift")
    act = store[store.index("func act(tab:"):store.index("func settle(")]
    assert "let answer = try await api.mutate" in act, "the create's answer is read, not dropped"
    assert 'settle(tab: tab, local: local, id: id, queued: answer == nil)' in act
    assert "settle(tab: tab, local: local, id: nil, queued: false)" in act, "a refused one is removed"
    made = store[store.index("static func madeItem("):store.index("private func applyLocally(")]
    for key in ('o["tags"]', 'o["priority"]', 'o["due_date"]', 'o["quantity"]', 'o["list"]', '"whose"'):
        assert key in made, f"the form's {key} is drawn at once"
    assert "PlayAction.request(" in made, "the same checks the request makes"
    apply = store[store.index("private func applyLocally("):]
    assert 'b["match"]["list"].string' in apply, "only on the list it was added to, not Today and General both"
    blocks = _src("PlaygroundBlocks.swift")
    assert '"pg-card-pending"' in blocks and '"pg-card-pending-note"' in blocks
    assert "is reachable" in blocks[blocks.index("static func pendingText("):]


def test_a_sub_heading_stays_inside_its_fold_on_the_phone():
    view, blocks = _src("PlaygroundTabView.swift"), _src("PlaygroundBlocks.swift")
    assert 'if b["type"].string == "heading" && !b["sub"].bool' in view
    heading = blocks[blocks.index("struct PlayHeading"):blocks.index("struct PlayText")]
    assert 'ctx.block["sub"].bool' in heading and ".font(.headline)" in heading

def test_a_picture_search_shows_its_steps_on_the_phone():
    blocks = _src("PlaygroundBlocks.swift")
    search = blocks[blocks.index("struct PlayPhotoSearch"):]
    assert 'steps = got["steps"].array.map(\\.string)' in search
    assert '"pg-photo-steps"' in search and 'Text(verbatim: "\\(n + 1). \\(step)")' in search


def test_settings_counts_every_tab_it_has_a_switch_for():
    """Gil, 2026-12-05: Settings said '2 of 8 optional' while the Tabs page had
    a switch for each of his own tabs too; the count left them out."""
    src = (IOS / "Views/SettingsView.swift").read_text(encoding="utf-8")
    summary = src[src.index("private var tabsSummary: String {"):]
    summary = summary[:summary.index("\n    }\n")]
    assert "playground.ownTabs" in summary and "builtIn.count + own.count" in summary
    assert "playground.ownTabs.map" in src.split("private struct TabsSettingsList", 1)[1], "the same tabs the page lists"


def test_the_phone_has_more_options_for_a_photo_search():
    """Gil, 2026-12-06: a date range, none by default, and the other settings;
    sent with a word search and with a picture search alike."""
    blocks = _src("PlaygroundBlocks.swift")
    for ident in ("pg-photo-more", "pg-photo-from-on", "pg-photo-to-on", "pg-photo-place", "pg-photo-sort",
                  "pg-photo-opts-clear"):
        assert f'"{ident}"' in blocks, ident
    assert "@State private var useFrom = false" in blocks and "@State private var useTo = false" in blocks
    assert '"options": options' in blocks and "options: options)" in blocks
    models = _src("PlaygroundModels.swift")
    assert "static func photoOptions(" in models and 'body["options"] = options' in models
    assert 'fields.append(("options", text))' in (IOS / "API" / "APIClient.swift").read_text()
