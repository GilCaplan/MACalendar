"""Every write survives the Mac being away, or says why it needn't.

The rule, from `assistant/features/CONVENTION.md`: **a write that cannot go out
is queued or it FAILS LOUDLY — never `try?` and a stale cache the next sync
overwrites.**

It was not being followed. `CourseStore.swift` documented "offline writes are
queued in LocalStore.shared.enqueue() and replayed on reconnect" while no
`/courses` or `/assignments` path appeared in a single `enqueue` call site.
`CourseworkView` did `store.removeCourse(id)` then `try? await
api.deleteCourse(id)`, so the failure was swallowed, and the next sync
re-downloaded the course. **Delete a course offline and it came back. Add an
assignment offline and it vanished.**

The queue itself was never the problem — `syncPending` is path-agnostic, remaps
temporary ids, reports 409s and drops 404s. The problem was per-tab folklore
about whether to use it. This test removes the folklore: a mutating call is
queued, or it is listed below with a reason.
"""

from __future__ import annotations

import re

import pytest

from tests.unit._ios_sources import ios_source

#: Methods that genuinely must NOT be replayed later, each with the reason.
#: Adding a name here is a claim that replaying it would be WRONG, not merely
#: inconvenient — keep it short and keep the reason honest.
NOT_QUEUEABLE = {
    # Presence and transport. A stale "I am here" replayed an hour later is
    # worse than none; enrolment must happen against a reachable server or the
    # device simply stays unenrolled and retries. Pairing (Q69) redeems a
    # ten-minute one-time code while the person holds the phone to the QR:
    # replayed later, the code is dead and the answer is "scan again".
    "heartbeat", "enrollIfNeeded", "testConnection", "pair",
    # The assistant's on/off switch: flipped while the Mac is away, replaying
    # it later could switch the assistant off (or on) after the person has
    # changed their mind on the Mac — the toggle says "try again" instead.
    "setAssistant",
    # Settings ▸ Occasions' "add holiday and Hebrew-month names" (Q74): the
    # button reports how many words were NEW, which only the Mac can say, and
    # says "Couldn't reach the Mac" when it is away — a tap to repeat, not a
    # write to replay.
    "vocabAddPresets",
    # Voice has its OWN queue (`LocalStore.enqueueVoice`): recordings are
    # replayed as audio, because the phone cannot understand them — the brain
    # is on the Mac.
    "sendText", "confirmCreate", "sendVoice", "uploadVoice",
    # Operate ON the queue, or ask the Mac to recompute something. Replaying a
    # "retrain now" from an hour ago asks for work nobody is waiting for.
    "retryPending", "retrainLabels", "syncPending", "syncPendingVoice",
    # Carries nothing of the user's: it asks the Mac to read ITS OWN calendar
    # for TODAY and copy what it finds into the task list. Replayed tomorrow it
    # would do a different job from the one asked for, and the count it returns
    # — all the button shows — would be reported to nobody.
    "syncTodosFromCalendar",
    # A POST that WRITES NOTHING ("Returns candidates only — nothing is added",
    # server.py): it mines text for words worth keeping and the user then picks
    # from the answer. `vocabAddWords` is the write, and that one IS queued.
    # Queueing this would park a WhatsApp export in the write queue to produce
    # a list of suggestions for a screen that is no longer open.
    "vocabImport",
    # Answers to a prompt the Mac raised. If it was away when you answered, the
    # prompt itself is stale and will be asked again.
    "answerTagSuggestion", "reviseTagSuggestion", "setTagSuggestionHidden",
    # Feature visibility has its own queueing in FeatureVisibility.set, which
    # also distinguishes a REFUSAL (409) from an unreachable Mac.
    "setFeatureVisible",
    # A SERIES edit DELETES AND REGENERATES rows on the Mac. Replaying that
    # against a database that moved on since is guesswork about which
    # instances the user meant — extend a series offline, have the Mac trim it
    # meanwhile, and the replay would resurrect instances nobody asked for.
    # Editing ONE instance still queues, exactly as it always did, so the
    # offline path loses nothing it used to have (Gil, 2026-09-18).
    "updateSeries", "deleteSeries",
    # Connected calendars (2026-09-24). A sign-in is a conversation with a
    # browser that is open NOW — its PKCE verifier and device code expire in
    # minutes — so replaying a start or a code exchange later can only fail.
    # "Sync now" replayed tomorrow asks for work nobody is waiting for. A
    # disconnect signs an account out: replayed after the user reconnected, it
    # would silently undo that. Set-up and adding a feed need the Mac's answer
    # (a bad client id, a URL it cannot read), and a replayed add would land a
    # second subscription. Two-way and removing a feed DO queue.
    "startCalendarConnect", "completeGoogleConnect", "disconnectCalendar",
    "syncCalendarsNow", "saveCalendarClientID", "addCalendarSubscription",
    # Occasions (Q74) are checked by the Mac — a date it cannot read, a name
    # already taken — and the editor stays open to show that sentence, or
    # "Your Mac isn't reachable — try again when it is." Replayed later, a
    # refusal would land with the editor long closed. They fail LOUDLY instead.
    "saveOccasion", "deleteOccasion",
    # Saved plans (T17) are the same: the Mac checks a plan, previews its
    # clashes and books it, and the sheet waits for that answer. A preview is a
    # question for now; an apply or removal replayed later would book or clear a
    # week the user already looked away from. They fail loudly instead.
    "savePlan", "deletePlan", "previewPlan", "applyPlan", "removePlanApplication",
    # Writes nothing: reads this week into a draft for the editor now open.
    "capturePlan",
    # The Mac's auto-reinstall settings (TASKS 66): a switch flipped offline
    # and replayed hours later is stale, and "reinstall now" replayed later
    # builds for nobody. Both say plainly when the hub is not reachable.
    "setAutoreload", "autoreloadNow",
    # Flashcards. The inbox asks the Mac to read ITS OWN folder — nothing of the
    # phone's to deliver. Import and picture upload send a FILE, and the queue
    # holds JSON; both say in a sentence that they need the Mac.
    "flashcardInbox", "uploadFlashMedia", "importFlashcards", "uploadFile",
    # (Ranker has none: the phone ranks by itself, and every write it sends
    # the Mac — the list, a recipe, the table, a new search — is an overwrite
    # that queues; a stale table replay is ignored by its stamp.)
}

MUTATING = re.compile(r'request\(\s*"[^"]*"[^)]*?method:\s*"(POST|PATCH|PUT|DELETE)"', re.S)


def _methods(src: str):
    """(name, body) for every function in the file."""
    parts = re.split(r"\n    (?=@discardableResult\n    )?(?:private )?func ", src)
    for part in parts[1:]:
        name = re.match(r"(\w+)", part)
        if name:
            yield name.group(1), part


@pytest.fixture(scope="module")
def client_src():
    return ios_source("APIClient.swift")


def _api_sources() -> dict[str, str]:
    """APIClient.swift and EVERY file that extends it. A tab's own calls live in
    its folder (`extension APIClient` in `Features/<Tab>/`); checking only
    APIClient.swift meant each new tab's writes were unchecked until somebody
    remembered to add a test for that one file — which is what Flashcards did."""
    from tests.unit._ios_sources import IOS_ROOT
    out = {}
    for path in sorted((IOS_ROOT / "MACalendar-iOS").rglob("*.swift")):
        src = path.read_text(encoding="utf-8")
        if path.name == "APIClient.swift" or "extension APIClient" in src:
            out[path.name] = src
    return out


def test_every_mutating_call_is_queued_or_declared_unqueueable():
    offenders = []
    for fname, src in _api_sources().items():
        offenders += [f"{fname}: {o}" for o in _offenders(src)]
    assert not offenders, (
        "these writes are lost when the Mac is away — queue them (APIClient.mutate), "
        "or add them to NOT_QUEUEABLE with a reason:\n  " + "\n  ".join(sorted(offenders)))


def test_the_rule_reaches_files_beyond_apiclient():
    names = set(_api_sources())
    assert "APIClient.swift" in names and len(names) > 1, names


def _offenders(client_src: str) -> list[str]:
    offenders = []
    for name, body in _methods(client_src):
        if not MUTATING.search(body):
            continue
        if name in NOT_QUEUEABLE:
            continue
        # Either it queues directly, or it goes through the helper that does.
        if "enqueue(" in body or re.search(r"\bmutate\(", body):
            continue
        paths = re.findall(r'request\(\s*"([^"]*)"', body)
        offenders.append(f"{name}  ({', '.join(sorted(set(paths)))})")
    return offenders


def test_the_coursework_paths_are_actually_queued(client_src):
    """The specific bug: /courses and /assignments appeared in no enqueue call
    site at all, while CourseStore's own comment claimed otherwise."""
    for path in ("/courses", "/assignments"):
        assert re.search(rf'(enqueue|mutate)\([^)]*"{path}', client_src) or \
               re.search(rf'"{path}[^"]*",\s*method:', client_src), path


def test_course_store_no_longer_claims_something_it_does_not_do(client_src):
    """A doc comment that lies is worse than no comment: it is what stopped
    anyone checking."""
    store = ios_source("CourseStore.swift")
    if "enqueue" in store:
        # If it still makes the claim, the claim must now be TRUE — i.e. the
        # client really does queue those paths.
        assert re.search(r'(enqueue|mutate)\([^)]*"/courses', client_src), (
            "CourseStore still promises offline queueing that APIClient does "
            "not provide for /courses")


def test_temp_ids_are_remapped_for_every_store_that_mints_them(client_src):
    """`remapTemporaryID` rewrote queued paths and the todos/events arrays, but
    CourseStore mints its own negative ids (`nextTemp`). A course created
    offline and then edited would replay the edit against a placeholder id the
    Mac never issued."""
    store = ios_source("LocalStore.swift")
    remap = re.search(r"func remapTemporaryID.*?\n    \}", store, re.S)
    assert remap, "remapTemporaryID not found"
    body = remap.group(0)
    course_store = ios_source("CourseStore.swift")
    if "nextTemp" in course_store:
        assert "CourseStore" in body or "remapTemporaryID" in course_store, (
            "CourseStore mints temporary ids that nothing remaps on reconnect")


# ---------------------------------------------------------------------------
# The other half: a replayed create must not become a second row
# ---------------------------------------------------------------------------

def test_creates_carry_an_idempotency_token(client_src):
    """Queueing a create is only half the job.

    Replay is AT-LEAST-ONCE: a create that reaches the Mac and commits but
    loses its reply stays queued and goes out again. Without a token the Mac
    cannot tell the replay from a new request, and inserts a duplicate — the
    32 "buy groceries" rows of 2026-09-04..06. The server half is
    `assistant/features/idempotency.py`; this is the client half.
    """
    for func in ("createCourse", "createAssignment", "createTimer", "createCounter"):
        body = next((b for n, b in _methods(client_src) if n == func), None)
        assert body, f"{func} not found"
        assert "client_token" in body, (
            f"{func} queues its create but mints no client_token — a replayed "
            f"create will land a second row")


def test_the_token_is_minted_once_per_create(client_src):
    """One token per thing the USER asked to create, reused on every attempt.
    Minting inside the retry path instead would defeat the whole mechanism:
    each replay would look like a different request."""
    for func in ("createCourse", "createAssignment"):
        body = next(b for n, b in _methods(client_src) if n == func)
        # The token belongs to the body built ONCE at the top, which both the
        # live request and the enqueued copy then share.
        head = body.split("do {")[0]
        assert "client_token" in head, (
            f"{func} mints its token after the request begins — the queued "
            f"copy would carry a different one")


# ---------------------------------------------------------------------------
# Reads need a cache, or a queued write has nothing to show for itself
# ---------------------------------------------------------------------------

#: Reads that legitimately have no offline answer: they ask the Mac to think,
#: or to report something only it knows.
NO_CACHE_NEEDED = {
    "health", "changes", "features",        # liveness and server-side state
    "judeStatus", "judeChats", "judeHistory", "judeAsk",   # Jude needs the Mac
    "vocabOnboarding", "vocabPreview", "tagSuggestion",    # computed on demand
    "unreviewedCount", "unreviewed", "memoryDetail",
    "digest", "observance", "holidays", "timerSessions", "counterPresses",
    "labelNext", "workoutStats", "searchAll", "devices",
}

READING = re.compile(r'request\(\s*"([^"]*)"(?![^)]*method:\s*"(?:POST|PATCH|PUT|DELETE)")')


def test_every_cached_surface_reads_from_the_cache_when_offline(client_src):
    """A queued write is only half of working offline.

    `timers()` and `counters()` were the only reads in the app with no
    fallback, so away from the Mac the Timer tab drew nothing and `load()` set
    "Couldn't reach the Mac". Tapping ＋ then queued the press correctly while
    the screen showed no count to increment — which reads as a broken button,
    and is what it was reported as.
    """
    for func in ("timers", "counters", "todos", "courses", "allAssignments"):
        body = next((b for n, b in _methods(client_src) if n == func), None)
        if body is None:
            continue
        cached = "LocalStore" in body or "CourseStore" in body
        assert "APIError.offline" in body and cached, (
            f"{func} has no offline fallback — its surface is empty away from "
            f"the Mac, and any optimistic write has nothing to apply to")


def test_a_counter_press_updates_the_cache_before_it_goes_out(client_src):
    """Optimistic FIRST, network second — otherwise ＋ does nothing until a
    round trip completes, and nothing at all when there is no round trip."""
    body = next(b for n, b in _methods(client_src) if n == "pressCounter")
    bump = body.index("bumpCounter")
    send = body.index("mutateOrTell")
    assert bump < send, (
        "pressCounter contacts the Mac before updating the local count — "
        "offline the tap would appear to do nothing")


# ---------------------------------------------------------------------------
# Cache FIRST, network second — or the cache is wasted on the launch that needs it
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("view,loader", [
    ("TasksView.swift", "load"),
    ("TimerView.swift", "load"),
    ("CalendarTabView.swift", "loadMonth"),
])
def test_a_tab_draws_its_cache_before_awaiting_the_mac(view, loader):
    """Having a cache is not the same as showing it in time.

    `api.todos()` and friends fall back to the cache when the Mac is away — but
    only AFTER awaiting the request. The client's offline breaker makes every
    LATER request throw instantly, so this is invisible once the app knows the
    Mac is gone. The FIRST load of a launch does not know yet, and that is
    exactly the moment the user is staring at the screen: reported as "the app
    is really slow on preload when disconnected".

    Calendar already did this. Tasks and Timer awaited first and drew nothing
    until the request gave up.
    """
    src = ios_source(view)
    start = src.index(f"func {loader}(")
    body = src[start:]
    # to the end of the function, by brace depth
    depth, end = 0, 0
    for i, ch in enumerate(body):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end = i
                break
    body = body[:end]

    # Strip line comments first: the calendar's own explanation of this very
    # ordering contains the word "await", and matching prose instead of code
    # failed a function that was already correct.
    body = "\n".join(re.sub(r"//.*$", "", line) for line in body.split("\n"))

    reads = [m.start() for m in re.finditer(r"\b(LocalStore|CourseStore)\.shared\.(all|events|holidays|cached)", body)]
    awaits = [m.start() for m in re.finditer(r"\bawait\b", body)]
    assert reads, f"{view}.{loader} never consults the cache"
    assert awaits, f"{view}.{loader} makes no request — test needs updating"
    assert min(reads) < min(awaits), (
        f"{view}.{loader} awaits the Mac before drawing its cache — the first "
        f"load of a launch shows nothing until that request gives up")


# ---------------------------------------------------------------------------
# What a tap costs
# ---------------------------------------------------------------------------

def test_the_pending_queue_is_written_immediately_and_the_caches_are_not():
    """The split is about what you can afford to lose.

    `persist()` used to encode SEVEN files and write them synchronously on the
    main actor, on every one of its twenty call sites. Tapping ＋ on a counter
    rewrote the entire events cache and the holiday table with it — tens of
    kilobytes of JSON on the thread that is supposed to be drawing.

    The queue still writes immediately: it is the one file that is not a cache,
    and a debounce would lose an offline edit if the app were killed a moment
    later. The caches are debounced off the main actor, because the worst a
    lost cache costs is one round trip to the Mac.
    """
    store = ios_source("LocalStore.swift")
    body = store[store.index("    func persist() {"):]
    body = body[:body.index("\n    }")]
    assert "writePending(" in body, "the queue is no longer written synchronously"
    helper = store[store.index("private func writePending("):]
    assert "mc_pending.json" in helper[:helper.index("\n    }")]
    for cache in ("mc_events.json", "mc_todos.json", "mc_holidays.json"):
        assert cache not in body, (
            f"{cache} is still written on the main actor on every mutation")
    assert "scheduleCacheWrite" in body


def test_the_debounced_write_is_flushed_when_the_app_leaves_the_foreground():
    """"In 150ms" is not a promise the system keeps once the app is
    backgrounded, and a lost cache means the next launch draws nothing until
    the Mac answers."""
    shell = ios_source("ContentView.swift")
    assert "flushCachesNow" in shell, (
        "nothing flushes the debounced cache write on backgrounding")


def test_the_background_write_does_not_reach_back_into_the_store():
    """`LocalStore` is @MainActor: a detached task that touched it would hop
    straight back to the main thread and undo the point of moving the work."""
    store = ios_source("LocalStore.swift")
    snap = store[store.index("private struct CacheSnapshot"):]
    snap = snap[:snap.index("\n    }\n")]
    assert "LocalStore.shared" not in snap and "self." not in snap


# ---------------------------------------------------------------------------
# Working offline as a CHOICE, and a queue you can edit
# ---------------------------------------------------------------------------

def test_the_connect_switch_stops_every_request_including_the_probes(client_src):
    """Switched off is not the same as unreachable.

    An unreachable Mac still gets probed — something has to notice it coming
    back. A connection the user switched OFF should be left alone entirely, so
    the guard sits above the probe exemption rather than below it.
    """
    body = next(b for n, b in _methods(client_src) if n == "request")
    guard = body.index("settings.serverEnabled")
    probe = body.index("isProbe")
    assert guard < probe, (
        "the probes are exempted before the switch is checked, so a switched-off "
        "app still talks to the Mac twice a poll")


def test_the_voice_upload_honours_the_switch_too(client_src):
    """It builds its own URLRequest with a 120s timeout, so it misses the guard
    in `request` — and holding a finished recording for two minutes against a
    Mac we are deliberately not calling is the worst case in the app."""
    body = next((b for n, b in _methods(client_src)
                 if "timeoutInterval: 120" in b), None)
    assert body, "the voice upload path moved — this test needs updating"
    assert "settings.serverEnabled" in body


def test_cancelling_a_queued_create_cancels_what_depended_on_it():
    """The queue is a SEQUENCE. A create made offline gets a negative
    placeholder id and later edits are queued against it; removing just the
    create leaves those pointed at a row the Mac will never have. They 404 on
    reconnect, get dropped, and the change the user DID want quietly does not
    happen."""
    store = ios_source("LocalStore.swift")
    fn = store[store.index("func cancelPending("):]
    fn = fn[:fn.index("\n    }")]
    assert "_temp_id" in fn and "doomed" in fn
    assert "_id" in fn, "a child queued under an unsynced parent is not cascaded"


def test_the_queue_is_readable_before_it_is_editable():
    """"POST /todos" is not something anyone should have to decode to decide
    whether they still want it."""
    store = ios_source("LocalStore.swift")
    assert "static func describe(" in store
    view = ios_source("PendingQueueView.swift")
    assert "LocalStore.describe" in view
    assert "cancelPending" in view and "clearPending" in view


# ---------------------------------------------------------------------------
# Flashcards keeps its calls in its own folder (Features/Flashcards/), like
# Jude — which the checks above, reading APIClient.swift only, cannot see.
# ---------------------------------------------------------------------------

def test_flashcard_creates_and_reviews_carry_a_token():
    """A review replayed from the queue must not count twice, and a set made
    offline must not land twice — the Mac dedupes both on client_token."""
    src = ios_source("FlashcardAPI.swift")
    for func in ("createFlashSubject", "createFlashSet", "addFlashCard", "reviewFlashCard"):
        body = next((b for n, b in _methods(src) if n == func), None)
        assert body, f"{func} not found"
        assert "client_token" in body, f"{func} mints no client_token"
    review = next(b for n, b in _methods(src) if n == "reviewFlashCard")
    assert '"at"' in review, "a queued review must carry the instant it was given"


def test_flashcard_placeholders_are_remapped():
    store = ios_source("LocalStore.swift")
    remap = re.search(r"func remapTemporaryID.*?\n    \}", store, re.S).group(0)
    assert "FlashcardStore" in remap, (
        "FlashcardStore mints placeholder ids that nothing repoints on reconnect")


def test_a_failed_queue_write_is_logged_retried_and_never_torn():
    """The queue of unsent changes is the one file that is not a cache.

    `try?` used to swallow a failed write, mark the bytes as written anyway (so
    the next persist skipped them), and the switch-user save was not atomic:
    a change queued offline could vanish without a trace (2026-10-29 review).
    """
    store = ios_source("LocalStore.swift")
    helper = store[store.index("private func writePending("):]
    helper = helper[:helper.index("\n    }\n")]
    assert 'options: .atomic' in helper
    assert "Self.log.error(" in helper and "return false" in helper
    # marked written only when the write succeeded
    persist = store[store.index("    func persist() {"):]
    persist = persist[:persist.index("\n    }")]
    assert "writePending(data) {" in persist and "lastPendingWritten = data" in persist
    # no other write of the queue bypasses the helper
    assert store.count('write(to: url("mc_pending.json")') == 1
