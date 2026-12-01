# MACalendar — iPhone & iPad App

SwiftUI native app for iPhone and iPad (one universal target; every screen uses
the stack navigation style so the iPad draws full width), backed by the Flask
API — the brain — on the Mac. The Mac is the single source of truth for the
SQLite DB. The device has a local JSON cache and an offline write queue, so it
works without the Mac and syncs when it is back.

What the app adds beyond calendar and tasks: voice (Apple's on-device speech
recogniser turns speech into text; the Mac's engine does the understanding),
the live "thinking" timeline, the **Up Next** lock-screen Live Activity (two
events at a time, Today / General to-do pages with a tick, a tap opens the
right tab via `macalendar://`), Review commands with the per-object Fix sheet,
Connected Calendars, the yellow Shabbat / yom tov lines, End repeat on the event
editor, the **Account** tab (sign-in, sharing, and the admin's controls — one
page per person, DEVQA Q65/Q67), the offline reader (below), and the in-app
tips. Signing with a free Apple ID lasts 7 days.

**Settings** (reorganised 2026-09-28) is a short grouped list, each row opening
its own page: the account at the top; **Calendar** (Appearance, Events, Hebrew
& Shabbat, Event colours, Connected calendars); **Notifications & tabs**;
**Assistant** (Review commands, Voice & recording, Vocabulary, How I say
things, How to talk to me); **Connection** (Your Mac, the sync queue); About.

---

> **Complete endpoint list:** [API_REFERENCE.md](API_REFERENCE.md) is generated from the server code (`python -m scripts.gen_api_reference`) and is the authoritative list; the examples below cover the core calendar/task endpoints only.

## Architecture

```
iPhone / iPad (SwiftUI)  — speech → text on the device
  ↕ HTTP  (Tailscale VPN — Wi-Fi or cellular)
Mac API, the brain  (assistant/api/server.py → assistant/engine/)
  ↕ Python imports
the engine (ingest → segmentation → decompose_validate → FastRule → LLMJudge → commit),
CalendarDB, the action classes, calendar sync, observance
```

```
iPhone offline mode:
  LocalStore (JSON cache on device)
    mc_events.json   — cached events (temp IDs < 0 for unsynced)
    mc_todos.json    — cached todos
    mc_pending.json  — queued writes to replay on reconnect
```

The Mac app and iPhone API server run simultaneously. The iPhone never touches the DB directly — all reads/writes go through the API. When offline, reads serve from local cache and writes are queued; the queue is replayed automatically when the Mac is reachable.

---

## Connectivity & Networking

| Mode | Command | Best for... |
|------|---------|-------------|
| **Tailscale** | `python -m assistant.api --tailscale` | **Recommended**. Works anywhere. |
| Same Wi-Fi | `python -m assistant.api --lan` | Local home testing only. |
| USB tunnel | `iproxy 8080 8080` + `--lan` | No internet, debug only. |

### 1. Tailscale Setup (One-time)

1. **Mac**: Install Tailscale via Homebrew (`brew install tailscale`) or from [tailscale.com](https://tailscale.com).
2. **iPhone**: Download the **Tailscale** app from the App Store.
3. Sign in with the same account on both devices.
4. Verify connection: `tailscale status` on Mac should show your iPhone.

Starting the API with `--tailscale` will automatically detect your Tailscale IP (starts with `100.x.x.x`) and print it to the terminal.

---

## Deployment (via Xcode)

Xcode project at `MACalendar-iOS/MACalendar-iOS.xcodeproj`.

### 1. Signing & Capabilities

1. Open `MACalendar-iOS/MACalendar-iOS.xcodeproj` in Xcode.
2. Click the top-level `MACalendar-iOS` target → **Signing & Capabilities**.
3. Sign in with your Apple ID and select your Team.
4. Xcode will auto-generate a Provisioning Profile.

### 2. Deploy to iPhone

1. Connect iPhone via USB-C. Select it in the **Run Destination** dropdown.
2. Press **Run (▶)**.
3. *First time only*: iPhone → **Settings → General → VPN & Device Management** → tap your Apple ID → **Trust**.
4. Run again. After install, USB cable can be unplugged — app runs standalone.

### 2b. Keeping it installed: the weekly auto-reinstall (TASKS 66)

The app is signed with a free Apple ID profile, which expires about every
7 days; after that the app will not open until it is reinstalled. **TestFlight
is not planned**, so this is the permanent route: a launchd agent on the Mac,
`scripts/macalendar-autoreload.sh`, wakes at login and every hour, and when
the last good install is 6 days old and the phone can be reached it builds
the app with `xcodebuild -allowProvisioningUpdates` (which renews the profile;
the Apple ID must be signed in to Xcode) and installs it with
`xcrun devicectl device install app`, then shows a notification.

    scripts/macalendar-autoreload.sh install       # once, on the Mac, in its Terminal or over SSH
    scripts/macalendar-autoreload.sh status        # last good install, last try, next due
    scripts/macalendar-autoreload.sh now           # reinstall now
    scripts/macalendar-autoreload.sh pause|resume
    scripts/macalendar-autoreload.sh logs
    scripts/macalendar-autoreload.sh config DAYS 6
    scripts/macalendar-autoreload.sh reschedule 60 # minutes between checks
    scripts/macalendar-autoreload.sh uninstall [--purge]

**In the apps:** Settings ▸ Server ▸ "Keep the iPhone app installed", on the
Mac and on the PC alike, and on the phone in Settings ▸ Servers & logs ▸
"Keep this app installed" (changing it there needs the admin signed in): on/off, every how many days (1–6, default 6), how
often it checks (default 60 minutes), "Reinstall now", and when it last
worked (`GET/PATCH /autoreload`, `POST /autoreload/now`; the PC's server asks
the Mac it syncs with). A Mac that can build gets the agent at those defaults
when its server starts.

Everything it keeps is in `~/.macalendar-autoreload/` (settings, the last
good install, its log, a lock). `install` finds the paired iPhone itself
(an iPad on the same Apple ID is skipped) and copies the script there, so
the agent keeps working whatever happens to the checkout. A phone that is
away or locked is waited for (tried again at the next check); a build that
prints nothing for 5 minutes (a keychain or Xcode prompt) is stopped and
tried once more; it never builds while the update runner (`~/.mc-devrun`) is
building. A failed run never erases the last good install.

### 3. iOS Compatibility

Deployment target is **iOS 16.0**. Tested on iPhone 16e (iOS 26.x). `AVAudioApplication.requestRecordPermission` is used on iOS 17+ with automatic fallback to `AVAudioSession` on iOS 16.

---

## Configuration

1. **Start the Mac API** (via `Launch Calendar.command` or manually):
   ```bash
   python -m assistant.api --tailscale --port 8080
   ```
2. **Find the IP**: Look for `Tailscale IP detected: 100.x.x.x` in terminal.
3. **Enter in iPhone**: App → **Settings** › Connection › **Your Mac** → `http://100.x.x.x:8080`
   - Must be `http://` not `https://` (plain HTTP, no TLS)
   - The app auto-corrects `https://` → `http://` if mistyped
4. **Health Check**: Tap **Test Connection** → should show `✓ ollama` (or your LLM engine).
5. **Sign in** with your username and password (the Mac's admin creates them on
   its Account tab). The session token lives in the Keychain; every request
   carries it as `X-Session-Token`. Before anyone signs in, a phone asks the Mac
   for nothing but the sign-in.

### Port Collisions

If `8080` is already in use:
```bash
python -m assistant.api --tailscale --port 8081
```
Update the Server URL on iPhone to match.

---

## Offline Mode

The app works fully without a Mac connection:

| Operation | Offline behaviour |
|-----------|------------------|
| View events/todos | Served from local JSON cache |
| Create event/todo | Saved locally with temp ID (negative int) |
| Edit / delete | Applied locally immediately |
| Voice commands | Queued for the Mac; on iOS 26 with Apple Intelligence, also read on the phone and its creates booked provisionally (below) |

An orange **"Offline — N changes pending sync"** banner appears at the top when the Mac is unreachable.

**Auto-sync**: the queue is replayed when the app comes to the foreground, on the poll loop, and the moment a request first succeeds again after the Mac was away. Replaying a create rewrites any later queued entry that still refers to the row by the temporary negative id it was given offline, so "add a task offline, tick it off, reconnect" keeps the tick. An entry the Mac actively refuses (404 for a row that is gone, 409 for a stale edit) is dropped rather than left to block everything behind it.

**Polling**: `GET /changes` returns a few bytes derived from the database file. The phone asks every 2 s and only refetches when the answer changes, with a full refresh every 30 s regardless — so a change made on the Mac reaches the phone in about two seconds.

**Voice offline**: a command recorded while the Mac is unreachable is kept on the phone, shown in a banner and a Queued commands screen, replayed on reconnect, and its result delivered as a local notification.

**The offline reader** (DEVQA Q66, 2026-09-28): on a device with Apple
Intelligence (iOS 26), `Voice/OfflineReader.swift` reads the queued command's
draft with Apple's on-device model (a `@Generable` item shape, guided
generation) and `LocalStore.bookProvisional` adds its events and to-dos as
placeholder rows — never as queued creates. On reconnect the resend carries
`offline_reading`; the Mac runs its full engine and answers `same`, `changed`,
`pending` or `deferred`, and `APIClient.settle` swaps the phone's placeholders
for the Mac's rows (a `pending` command stays `.waiting` until
`GET /offline/pending/<id>` says the Mac has run it). Moves, changes and
deletes are never done offline. The model's instructions are served by the Mac
(`GET /offline/reader`), so a fix needs no reinstall. Settings › Connection ›
Your Mac shows whether this device can read offline. Contract:
`assistant/offline/PROTOCOL.md`.

### Proving it: the offline round-trip UI test

```bash
scripts/offline_sync_check.sh          # ~5 min: booted simulator + a running assistant.api
```

The Coursework data-loss fix (`bbe7892`) was proven by reading the Swift and by
server-side unit tests, which is how it shipped with a temp-id collision, a
placeholder id travelling inside a queued body, and duplicate-on-replay still in
it. `MACalendarUITests` (product type `bundle.ui-testing`, shared scheme
`MACalendarUITests.xcscheme`) drives the real app in the simulator instead:

1. add a course with the Mac away; it is on screen and the banner says a change
   is pending;
2. relaunch, still away — it is still there, so it came from the cache;
3. relaunch pointed at the real Mac and let the queue flush;
4. relaunch away again — the banner says nothing is pending, which is the queue
   saying the Mac ACCEPTED the create;
5. delete it while away, reconnect, and it must NOT come back. That last step is
   the reported bug: the delete was swallowed by `try?` and the next sync
   re-downloaded the row.

**The Mac is taken away without touching the app**: `UserDefaults` reads `-key
value` out of the argument domain, so `-serverURL 127.0.0.1:59999` points the
app at a closed port — the same `URLError` an absent Mac produces — and the real
address comes back from `MACALENDAR_SERVER_URL` (Base/Local.xcconfig) via the
test bundle's own Info.plist. Nothing is mocked; this is the real `mutate` →
`LocalStore.enqueue` → `syncPending` path.

**Two halves, because neither sees the other's evidence.** The test asserts what
the phone did; `scripts/offline_sync_check.sh` watches `GET /courses` on the Mac
while it runs, so it can say the row ARRIVED (a single check at the end cannot —
by then the test has deleted it, and "never there" and "there and then gone" look
the same). The driver mints the course name and hands it over as
`TEST_RUNNER_MACALENDAR_UITEST_COURSE`; it uninstalls the app first for a clean
cache, and restores `features.coursework` and sweeps up any leftover `UITest …`
row afterwards.

`xcodebuild test -project MACalendar-iOS/MACalendar-iOS.xcodeproj -scheme
MACalendarUITests -destination 'platform=iOS Simulator,id=<udid>'` runs the test
alone; without the driver it leaves the Coursework tab switched on.

---

## Flask API (`assistant/api/`)

### Starting the server
```bash
python -m assistant.api                # binds 127.0.0.1:8080 (local only)
python -m assistant.api --lan          # binds 0.0.0.0:8080  (LAN access for iPhone)
python -m assistant.api --tailscale    # binds 0.0.0.0:8080 + prints Tailscale IP
```

Launched automatically alongside the Mac app via `Launch Calendar.command`.

### Endpoints

#### Voice
| Method | Path | Body | Returns |
|--------|------|------|---------|
| POST | `/voice` | multipart WAV/m4a audio | `{message, actions, refresh, parse, verify_token?}` |
| POST | `/voice/text` | `{transcript: str}` | `{message, actions, refresh, parse, verify_token?}` |
| GET | `/voice/verify/<token>` | — | `{pending?}` or `{ok}` or correction object |

`parse` is `"fast"` / `"deep"` / `"error"` / `"ignored"`, plus `"needs_edit"` and
`"confirm_create"` from the two confirm gates (`assistant/engine/state.py:246`,
`EngineState.parse_path`). The old `"rule"` / `"hybrid"` / `"llm"` vocabulary is
pre-engine and no longer emitted anywhere — the Swift `VoiceResponse.parse`
doc-comment still names them and should be read against this list instead.

`verify_token` is issued whenever the fast track commits and `engine.reconcile`
is `always` (the default) — it is not gated by `verify_fast_path`, which is a
dead config key nothing reads (see SYSTEM_MAC.md). iOS should poll
`/voice/verify/<token>` every 4 s (up to ~40 s) to check if the background
check found a correction. Response:
- `{"pending": true}` — LLM still running, retry
- `{"ok": true}` — rule parser was correct, no action needed
- `{"ok": false, "severity": "minor", "patch": {...}, "speech": "...", "refresh": "..."}` — iOS patches the existing record via REST + plays `speech`
- `{"ok": false, "severity": "major", "action": "...", "parameters": {...}, "speech": "...", "refresh": "..."}` — iOS undoes the fast-path via REST, re-executes the corrected action, plays `speech`

`refresh` is one of `"events"`, `"todos"`, `"both"`, `""` — tells the iOS app what to reload.

#### Events
| Method | Path | Query / Body |
|--------|------|------|
| GET | `/events` | `?year=&month=` or `?date=YYYY-MM-DD` or `?week_start=YYYY-MM-DD` |
| GET | `/events/<id>` | — |
| POST | `/events` | `{title, date, start_time, end_time, ...}` |
| PATCH | `/events/<id>` | any subset of event fields |
| DELETE | `/events/<id>` | — |

#### Todos
| Method | Path | Query / Body |
|--------|------|------|
| GET | `/todos` | `?list=today\|general\|all&include_completed=true&tag=<name\|__untagged__>` |
| POST | `/todos` | `{title, list_name, priority, due_date, tags:[…]}` — send no tags (omitted or empty) to inherit the server's `todo.auto_tag`, or, with tag mode off, a tag inferred from the title (`todo.auto_tag_infer`) |
| PATCH | `/todos/<id>` | any subset of todo fields |
| PATCH | `/todos/<id>/toggle` | — (toggles completed) |
| DELETE | `/todos/<id>` | — |
| POST | `/todos/sync` | `{list_name}` |

#### Tags (task categories: Coursework / Groceries / … + user-made)
| Method | Path | Body / Query |
|---|---|---|
| GET | `/tags` | — → `[{name, color, builtin}]` |
| POST | `/tags` | `{name, color?}` |
| DELETE | `/tags/<name>` | — (also strips the tag from every todo) |

Each todo carries `tags: [String]`. The iPhone Tasks tab has a chip filter bar
(All · tags · Untagged · +), a **tag mode** (toolbar tag icon or long-press a chip)
that auto-tags every task added from the phone, a Manage Tags sheet, and per-row
tag toggles (expanded row or long-press → Tags). Filter/mode persist in
`UserDefaults` (`taskTagFilter`, `taskAutoTag`); the tag palette is cached in
`mc_tags.json` for offline use.

#### Config / Health
| Method | Path |
|--------|------|
| GET | `/config` |
| PATCH | `/config` |
| GET | `/health` |

### Key implementation files
| File | Role |
|------|------|
| `assistant/api/server.py` | Flask app, all route handlers. Logs prefixed with 📱. |
| `assistant/api/audio_utils.py` | Decode WAV/m4a bytes → float32 numpy array at 16kHz |
| `assistant/api/__init__.py` | `python -m assistant.api` entry point, Tailscale IP detection |

### Security
- Default: binds to `127.0.0.1` (safe)
- LAN/Tailscale mode: binds `0.0.0.0`
- Optional `X-API-Key` header matched against `config.yaml`
- `NSAppTransportSecurity: NSAllowsArbitraryLoads = true` in Info.plist (private VPN use)

---

## SwiftUI App (`MACalendar-iOS/`)

### Structure

_Re-read off the tree 2026-09-17. The previous listing predated the Feature
convention, the widgets target and notifications — it showed a four-tab
`ContentView` and no `Features/` at all, so anyone using it to find the calendar
views was looking in a folder that had not held them for weeks._

**A tab lives in its own `Features/<Name>/` folder and declares itself once** —
`assistant/features/CONVENTION.md` is the contract, `FeatureRegistry.swift` is
this side of it. Visibility comes from the Mac (`GET /features`); structure stays
declared in code here.

```
MACalendar-iOS/                 (the app target)
  MACalendarApp.swift       @main; injects APIClient + AppSettings, sets the
                            notification delegate, registers the 06:00 background refresh
  LocalStore.swift          JSON cache + offline pending queue (singleton)
  Theme.swift               the shared dark-first palette + accent
  HebrewDate.swift          local Hebrew date rendering (no server call)
  DeviceLocation.swift      this phone's location, for sundown
  TagClassifier.swift       on-device task tagging
  LiveActivityManager.swift the lock-screen AGENDA card: what it shows, when it
                            starts, the dismissal-until-06:00 rule, BGAppRefreshTask
  ReminderScheduler.swift   schedules the local notifications the Mac describes
  API/
    APIClient.swift         URLSession wrapper — offline-aware, falls back to LocalStore;
                            settle()/settleWaiting() for the offline reader
    UserSession.swift       who is signed in: Keychain token, the Account tab's
                            shared state (groupSharedTodos)
    Models.swift            CalendarEvent, Todo, TodoTag, VoiceResponse,
                            NotificationsConfig, DayDigest … (Codable, tolerant decoders)
  Shared/                   compiled into BOTH the app and the widgets target,
                            so dependency-free: Foundation/ActivityKit only
    UpNextActivityAttributes.swift  the Live Activity contract (items + currentId)
    WidgetSnapshot.swift            the home-screen widget's data
  Features/
    FeatureRegistry.swift   one declaration per tab; the tab bar is built from it
    Calendar/               CalendarTabView, MonthGridView, WeekView, DayView,
                            EventDetailView, EventStacking, GuestsSection
    Tasks/                  TasksView (Whose filter, a section per person), TaskRowView
    Coursework/             CourseworkView, CourseStore (local-only, no Mac sync)
    Workout/                WorkoutView + store, models, templates, live session, stats
    Timer/                  TimerView
    Teach/                  LabelGameView
    Jude/                   JudeView, JudeClient, JudeModels, chat list, composer,
                            source card, trace panel  (an INTEGRATION — someone
                            else's program, see assistant/integrations/CONVENTION.md)
  Views/                    screens that are not a tab of their own
    ContentView.swift       the tab bar + offline banner; tabs come from FeatureRegistry
    SettingsView.swift      a grouped list (2026-09-28): account; Calendar ·
                            Notifications & tabs · Assistant · Connection · About;
                            each row opens a SettingsPage with that section's controls
    UsersViews.swift        sign-in, change password, and the Account tab —
                            AccountView (one page for everyone) + PersonView
                            (one per person), fed by AccountModel
    VoiceButton.swift       mic button — records WAV, POSTs, speaks the reply
    ThinkingView.swift      the command's chain of thought, from its trace
    AssistantReviewView.swift · PendingQueueView.swift · SearchView.swift
    CategoriesView.swift · TagHistoryView.swift · AssistantIcons.swift
    VocabularyView.swift · VocabImportView.swift · VocabOnboardingView.swift
  Voice/
    VoiceRecorder.swift     AVAudioRecorder → 16 kHz mono WAV bytes
    OfflineReader.swift     Apple's on-device model reads a command while the Mac
                            is away (iOS 26; weak-linked FoundationModels)
    SpeechPlayer.swift      AVSpeechSynthesizer reads response.message
  Settings/
    AppSettings.swift       the device-local prefs (serverURL, apiKey, theme, fonts,
                            remindersEnabled, agendaCardEnabled, …)

MACalendarWidgets/              (app-extension target, iOS 16.2+)
  MACalendarWidgetsBundle.swift  the bundle
  UpNextLiveActivity.swift       lock screen + Dynamic Island for the agenda card
  UpNextHomeWidget.swift         the home-screen widget

MACalendarUITests/              (UI tests — real taps, not handler calls)
  DayPanelUITests.swift · OfflineSyncUITests.swift
```

### Offline flow (LocalStore)
```
Write offline → LocalStore.insertEvent(fields) → temp id (-1, -2, ...)
             → LocalStore.enqueue("POST", "/events", fields)

App foreground → APIClient.syncPending()
              → replay each PendingChange in order
              → on success: LocalStore.removePending(id)
              → on failure: stop, keep remainder queued
              → refresh UI from server
```

### TTS Voices (hardcoded, no speechVoices() call)
| Label | Language code |
|-------|--------------|
| Samantha (US) | en-US |
| Daniel (UK) | en-GB |
| Karen (AU) | en-AU |

Uses `AVSpeechSynthesisVoice(language:)` — always resolves on device, no decode errors.

### VoiceButton flow
1. Tap → `AVAudioRecorder` records 16kHz mono WAV
2. Tap again → stop, POST WAV to `/voice` (multipart)
3. Response `message` → `AVSpeechSynthesizer.speak()`
4. `refresh` field → reload events/todos accordingly
5. Mic permission: `AVAudioApplication` on iOS 17+, `AVAudioSession` fallback on iOS 16

### Models
```swift
struct CalendarEvent: Identifiable, Codable, Equatable {
    var id: Int           // negative = local temp, positive = server ID; var because a synced create rewrites it
    var title, date, startTime, endTime: String   // CodingKeys map snake_case
    var attendees, location, description, color: String
    var recurrence, recurrenceEnd: String
}
struct Todo: Identifiable, Codable, Equatable {
    var id: Int           // negative = local temp
    var title, list: String
    var completed: Int    // 0 or 1
    var priority, dueDate: String
    var tags: [String]
    var quantity: Int = 1              // "buy pasta times 5" — one task, quantity 5
    var linkedEventId: Int? = nil       // the event this to-do IS (DEVQA Q50); db column `linked_event_id`
}
struct VoiceResponse: Codable {
    let message: String; let actions: [String]; let refresh: String
    let parse: String           // "fast" | "deep" | "error" | "ignored" | "needs_edit" | "confirm_create"
                                 // (Models.swift's own doc-comment still says "rule"|"hybrid"|"llm" — pre-engine, stale)
    let verifyToken: String?    // present when the fast track commits and engine.reconcile == "always" (default)
    // Simplified here — the real struct (`API/Models.swift:180`) also carries
    // needsEdit, confirmToken and proposal for the two confirm gates.
}
struct VerifyResult: Codable {
    let pending: Bool?          // true = LLM still running
    let ok: Bool?               // true = no correction needed
    let severity: String?       // "minor" | "major"
    let patch: [String: String]? // minor: fields to PATCH on existing record
    let action: String?         // major: corrected action
    let parameters: [String: AnyCodable]? // major: corrected params
    let speech: String?         // TTS string to play
    let refresh: String?        // "events" | "todos"
}
struct HealthResponse: Codable { let status, llm, db: String }
```

### Background Verification (APIClient)
```swift
// After receiving a VoiceResponse with a verifyToken (fast-track commit):
apiClient.pollVerify(token: response.verifyToken!) { result in
    // play result.speech via AVSpeechSynthesizer
    // if minor: PATCH existing record
    // if major: DELETE fast-path record + POST corrected record
    // then refresh events/todos
}
```
`pollVerify` retries every 4 s for up to 40 s then silently gives up.

---

## Running

```bash
# Terminal 1 — Mac app + iPhone API (recommended)
./Launch\ Calendar.command

# Or separately:
# Terminal 1 — Mac app
python -m assistant.main

# Terminal 2 — iPhone API
python -m assistant.api --tailscale
```

iPhone: set Server URL in Settings to `http://<tailscale-ip>:8080`.
iPhone can be disconnected from USB after first install — app runs standalone.

---

## Coursework Tab

A local-only feature (no Mac API endpoints). All data lives in the app's Documents directory; nothing syncs to the Mac server except when the user explicitly pushes an assignment deadline to the main calendar.

### Data models (`API/Models.swift`)

```swift
struct Course: Identifiable, Codable, Equatable {
    let id: UUID           // auto-generated
    var number: String     // e.g. "00960336"
    var name: String       // course title (supports Hebrew RTL)
    var color: String      // hex e.g. "#4BA8A0"
    var partners: [String] // classmate names
}

struct Assignment: Identifiable, Codable, Equatable {
    let id: UUID
    var courseId: UUID
    var title: String
    var dueDate: String        // "YYYY-MM-DD" or "" if none
    var completed: Bool
    var calendarEventId: Int?  // set when synced to main calendar
}
```

### Storage (`CourseStore.swift`)

`@MainActor` singleton, pattern mirrors `LocalStore`. Persists to:
- `mc_courses.json` — array of Course
- `mc_assignments.json` — array of Assignment

No offline queue needed (local-only). Calendar sync calls `api.createEvent()` via the existing events API.

### CourseworkView.swift — key interactions

| Action | How |
|--------|-----|
| Add course | `+` button (nav bar) → `CourseEditSheet` |
| Edit course | Pencil icon in section header → `CourseEditSheet` |
| Delete course | Edit button (nav bar) → swipe-to-delete on course row; **or** edit sheet → Delete button. Deleting a course also deletes all its assignments. |
| Add assignment | "Add Assignment" row at bottom of each course section |
| Delete assignment | Swipe left on assignment row |
| Toggle complete | Tap circle checkbox |
| Set due date | Tap calendar icon on assignment → `DueDatePickerSheet` (graphical date picker, clear option) |
| Sync to calendar | Tap export icon (only shown when due date is set and not yet synced) → creates CalendarEvent via `api.createEvent()` with title "📚 [title]", all-day-style at 23:59 |

### Due date color coding
- > 3 days away: secondary gray
- ≤ 3 days: orange
- Today or overdue: red

### Calendar sync
Calls `api.createEvent(fields)` with:
- `title`: `"📚 \(assignment.title)"`
- `date`: `assignment.dueDate`
- `start_time` / `end_time`: `"23:59"`
- `color`: course hex color
- `description`: `"\(course.number) — \(course.name)"`

On success, stores the returned event ID in `assignment.calendarEventId` (disables re-sync). Changing the due date resets `calendarEventId = nil`.
