#!/bin/bash
# MACalendar iPhone auto-reinstall (TASKS 66, Mac only).
#
# The phone app is signed with a free Apple ID profile that expires about
# every 7 days; then the app will not open until it is reinstalled. This keeps
# it installed without anyone thinking about it: a launchd agent wakes at login
# and every hour, and when the last good install is older than DAYS (6) and
# the phone can be reached, it builds the app with -allowProvisioningUpdates
# (which renews the expired profile; the Apple ID must be signed in to Xcode)
# and installs it with devicectl, then says so in a notification.
#
# TestFlight is not planned, so this is the permanent route, not a stopgap.
#
# Commands:
#   install       set up the agent (finds the phone; asks nothing)
#   status        last good install, last try, when the next is due, paused?
#   now           reinstall now, whatever the date (says so if paused)
#   pause|resume  stop / restart the automatic runs (manual `now` still says)
#   logs [N]      the last N lines of its log (default 40)
#   config [KEY VALUE]   show the settings, or set one
#   reschedule MINUTES   how often it wakes to check (default 60)
#   uninstall [--purge]  remove the agent (--purge also removes its folder)
#
# Everything it keeps is in one folder: $MACALENDAR_AUTORELOAD_HOME, default
# ~/.macalendar-autoreload (config, the last good install, the log, the lock).
# No device name, id or personal path is written into this file: they are
# found on the Mac at install time and kept in that folder.
#
# Written for the bash 3.2 that ships with macOS.

set -u

STATE="${MACALENDAR_AUTORELOAD_HOME:-$HOME/.macalendar-autoreload}"
CONF="$STATE/config"
LOG="$STATE/autoreload.log"
LAST_OK="$STATE/last_success"
LAST_TRY="$STATE/last_attempt"
PAUSED="$STATE/paused"
LOCK="$STATE/lock"
LABEL="com.macalendar.autoreload"
PLIST="${MACALENDAR_AUTORELOAD_AGENTS:-$HOME/Library/LaunchAgents}/$LABEL.plist"
SCRIPT_COPY="$STATE/macalendar-autoreload.sh"
# Other things on this Mac that build the app; never build at the same time.
RUNNER_BUSY_MARK="$HOME/.mc-devrun"

# -- defaults (the config file overrides them) --------------------------------
DAYS=6
INTERVAL_MINUTES=60
IDLE_LIMIT=300            # a build that prints nothing for this long is stuck
SCHEME="MACalendar-iOS"
CHECKOUT=""               # the repository root; found from this script at install
DEVICE_ID=""              # devicectl's identifier for the phone
BUILD_ID=""               # the phone's udid, xcodebuild's destination id

mkdir -p "$STATE"
# shellcheck disable=SC1090
[ -f "$CONF" ] && . "$CONF"

now_s() { date +%s; }
human() {   # epoch -> local time, on macOS (date -r) or elsewhere (date -d @)
    date -r "$1" "+%Y-%m-%d %H:%M" 2>/dev/null || date -d "@$1" "+%Y-%m-%d %H:%M" 2>/dev/null || echo "$1"
}
log() { printf '%s  %s\n' "$(date "+%Y-%m-%d %H:%M:%S")" "$*" >> "$LOG"; }
say() { echo "$*"; log "$*"; }
notify() {  # a macOS notification; silent where there is none
    command -v osascript >/dev/null 2>&1 && \
        osascript -e "display notification \"$1\" with title \"MACalendar\"" >/dev/null 2>&1
    return 0
}
trim_log() {  # keep the log to its last 2,000 lines
    [ -f "$LOG" ] && [ "$(wc -l < "$LOG")" -gt 2000 ] && \
        tail -n 2000 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"
    return 0
}

save_config() {
    {
        echo "# MACalendar auto-reinstall settings (written by the script; edit with: config KEY VALUE)"
        echo "DAYS=$DAYS"
        echo "INTERVAL_MINUTES=$INTERVAL_MINUTES"
        echo "IDLE_LIMIT=$IDLE_LIMIT"
        echo "SCHEME=\"$SCHEME\""
        echo "CHECKOUT=\"$CHECKOUT\""
        echo "DEVICE_ID=\"$DEVICE_ID\""
        echo "BUILD_ID=\"$BUILD_ID\""
    } > "$CONF"
}

# The paired iPhone: "identifier udid" from devicectl's JSON (fields checked on
# a real Mac, 2026-12-01: result.devices[].identifier, hardwareProperties.udid
# / deviceType, connectionProperties.pairingState). An iPad on the same Apple
# ID is skipped; two iPhones mean the config must name one.
find_phone() {
    local out="$STATE/devices.json"
    xcrun devicectl list devices --json-output "$out" >/dev/null 2>&1 || return 1
    python3 - "$out" <<'EOF'
import json, sys
phones = []
for d in json.load(open(sys.argv[1])).get("result", {}).get("devices", []):
    hp, cp = d.get("hardwareProperties", {}), d.get("connectionProperties", {})
    if hp.get("deviceType") == "iPhone" and cp.get("pairingState") == "paired":
        phones.append(f'{d.get("identifier", "")} {hp.get("udid", "")}')
if len(phones) == 1:
    print(phones[0])
else:
    sys.exit(2 if phones else 1)
EOF
}

# Whether the phone can be reached right now: devicectl lists it, not
# "unavailable" (asleep away from the Mac's Wi-Fi, switched off).
phone_reachable() {
    xcrun devicectl list devices 2>/dev/null | grep -F -- "$DEVICE_ID" | grep -qv unavailable
}

due() {   # true when the last good install is DAYS old, or there is none
    [ -f "$LAST_OK" ] || return 0
    local last; last=$(cat "$LAST_OK" 2>/dev/null || echo 0)
    [ $(( $(now_s) - last )) -ge $(( DAYS * 86400 )) ]
}

# One build, killed if it prints nothing for IDLE_LIMIT seconds (a hidden
# keychain prompt, or Xcode stuck scanning plug-ins, as seen 2026-11-30):
# 0 built, 99 stuck, anything else failed.
build_once() {
    local dd="$HOME/Library/Caches/macalendar-autoreload/DerivedData"
    local blog="$STATE/build.log"
    ( cd "$CHECKOUT/MACalendar-iOS" && \
      xcodebuild -project MACalendar-iOS.xcodeproj -scheme "$SCHEME" -configuration Debug \
        -destination "id=$BUILD_ID" -derivedDataPath "$dd" -allowProvisioningUpdates \
        build > "$blog" 2>&1 ) &
    local pid=$! last=-1 idle=0 n step="${MACALENDAR_AUTORELOAD_POLL:-10}" inc
    inc=${step%.*}; [ "$inc" = "$step" ] || inc=$((inc + 1))   # whole seconds of quiet per look
    while kill -0 "$pid" 2>/dev/null; do
        sleep "$step"
        n=$(wc -c < "$blog" 2>/dev/null || echo 0)
        if [ "$n" = "$last" ]; then idle=$((idle + inc)); else idle=0; last=$n; fi
        if [ "$idle" -ge "$IDLE_LIMIT" ]; then kill "$pid" 2>/dev/null; wait "$pid" 2>/dev/null; return 99; fi
    done
    wait "$pid"
}

reinstall() {   # build, install, record; the caller holds the lock
    local why="$1" rc app
    date +%s > "$LAST_TRY"
    if [ -z "$CHECKOUT" ] || [ ! -d "$CHECKOUT/MACalendar-iOS" ]; then
        say "FAILED ($why): the checkout is not set or has no MACalendar-iOS (config CHECKOUT ...)"
        echo "failed: no checkout" > "$STATE/last_result"; return 3
    fi
    if [ -z "$DEVICE_ID" ] || [ -z "$BUILD_ID" ]; then
        say "FAILED ($why): no phone chosen (run install with the phone paired, or config DEVICE_ID/BUILD_ID)"
        echo "failed: no phone" > "$STATE/last_result"; return 3
    fi
    if ! phone_reachable; then
        say "WAITING ($why): the phone is not reachable (unlock it near this Mac); trying again next check"
        echo "waiting: phone away" > "$STATE/last_result"; return 10
    fi
    say "Reinstalling ($why): building $SCHEME"
    build_once; rc=$?
    if [ "$rc" = 99 ]; then say "The build printed nothing for ${IDLE_LIMIT}s; trying once more"; build_once; rc=$?; fi
    if [ "$rc" != 0 ]; then
        grep -m5 "error:" "$STATE/build.log" >> "$LOG" 2>/dev/null
        if [ "$rc" = 99 ]; then
            say "FAILED ($why): the build stalled twice (a keychain or Xcode prompt waiting on this Mac?)"
        else
            say "FAILED ($why): the build failed; see logs (is the Apple ID signed in to Xcode?)"
        fi
        echo "failed: build" > "$STATE/last_result"; notify "The iPhone app could not be rebuilt. See: macalendar-autoreload.sh logs"
        return 4
    fi
    app="$HOME/Library/Caches/macalendar-autoreload/DerivedData/Build/Products/Debug-iphoneos/MACalendar-iOS.app"
    if ! xcrun devicectl device install app --device "$DEVICE_ID" "$app" >> "$LOG" 2>&1; then
        say "FAILED ($why): built, but the install did not go through (phone locked?); trying again next check"
        echo "failed: install" > "$STATE/last_result"; return 5
    fi
    now_s > "$LAST_OK"
    echo "ok" > "$STATE/last_result"
    say "Installed ($why)"
    notify "The iPhone app was reinstalled; it is good for another week."
    return 0
}

with_lock() {   # run "$@" holding the lock; skip if something else is building
    if ! mkdir "$LOCK" 2>/dev/null; then
        local age=$(( $(now_s) - $(stat -f %m "$LOCK" 2>/dev/null || stat -c %Y "$LOCK" 2>/dev/null || now_s) ))
        if [ "$age" -lt 7200 ]; then say "Another reinstall is running; skipped"; return 11; fi
        rm -rf "$LOCK"; mkdir "$LOCK" || return 11      # a lock left by a crash, two hours old
    fi
    if [ -d "$RUNNER_BUSY_MARK" ] && [ ! -f "$RUNNER_BUSY_MARK/done" ]; then
        rmdir "$LOCK"; say "The Mac's update runner is building; skipped this time"; return 11
    fi
    "$@"; local rc=$?
    rmdir "$LOCK" 2>/dev/null
    return $rc
}

next_due_text() {
    if [ -f "$LAST_OK" ]; then
        echo "$(human $(( $(cat "$LAST_OK") + DAYS * 86400 ))) (then at the next check the phone is reachable)"
    else
        echo "at the next check (no good install recorded yet)"
    fi
}

agent_loaded() { launchctl list 2>/dev/null | grep -q "$LABEL"; }

write_plist() {
    mkdir -p "$(dirname "$PLIST")"
    cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array><string>/bin/bash</string><string>$SCRIPT_COPY</string><string>tick</string></array>
  <key>RunAtLoad</key><true/>
  <key>StartInterval</key><integer>$(( INTERVAL_MINUTES * 60 ))</integer>
  <key>StandardOutPath</key><string>$STATE/agent.out</string>
  <key>StandardErrorPath</key><string>$STATE/agent.out</string>
</dict>
</plist>
EOF
}

reload_agent() {
    launchctl bootout "gui/$(id -u)/$LABEL" >/dev/null 2>&1
    launchctl bootstrap "gui/$(id -u)" "$PLIST" 2>/dev/null || launchctl load "$PLIST" 2>/dev/null
}

cmd="${1:-status}"
case "$cmd" in
    tick)       # what launchd runs: quiet unless a reinstall is due
        trim_log
        [ -f "$PAUSED" ] && exit 0
        due || exit 0
        with_lock reinstall "due"
        ;;
    now)
        if [ -f "$PAUSED" ]; then
            echo "Paused: automatic reinstalls are off. Run 'resume' first, or this will not run."; exit 1
        fi
        with_lock reinstall "asked for now"; rc=$?
        echo "--- last lines of the log:"; tail -n 8 "$LOG"
        exit $rc
        ;;
    install)
        here="$(cd "$(dirname "$0")" && pwd)"
        [ -z "$CHECKOUT" ] && [ -d "$here/../MACalendar-iOS" ] && CHECKOUT="$(cd "$here/.." && pwd)"
        if [ -z "$DEVICE_ID" ] || [ -z "$BUILD_ID" ]; then
            if got=$(find_phone); then
                DEVICE_ID="${got%% *}"; BUILD_ID="${got##* }"
            else
                echo "Could not choose the iPhone (none paired, or more than one). Pair it in Xcode, or set:"
                echo "  $0 config DEVICE_ID <identifier> ; $0 config BUILD_ID <udid>"
            fi
        fi
        save_config
        cp "$0" "$SCRIPT_COPY"; chmod 755 "$SCRIPT_COPY"
        write_plist; reload_agent
        say "Installed the agent: wakes at login and every $INTERVAL_MINUTES minutes; reinstalls when the last good install is $DAYS days old"
        "$SCRIPT_COPY" status
        ;;
    status)
        echo "Folder:      $STATE"
        echo "Checkout:    ${CHECKOUT:-(not set)}"
        echo "Phone:       $([ -n "$DEVICE_ID" ] && echo chosen || echo "(not chosen)")"
        echo "Agent:       $(agent_loaded && echo "loaded, every $INTERVAL_MINUTES min" || echo "not loaded")"
        echo "Paused:      $([ -f "$PAUSED" ] && echo yes || echo no)"
        echo "Last good:   $([ -f "$LAST_OK" ] && human "$(cat "$LAST_OK")" || echo never)"
        echo "Last try:    $([ -f "$LAST_TRY" ] && human "$(cat "$LAST_TRY")" || echo never) ($(cat "$STATE/last_result" 2>/dev/null || echo -))"
        echo "Next due:    $(next_due_text)"
        ;;
    pause)  touch "$PAUSED"; say "Paused: automatic reinstalls are off until 'resume'" ;;
    resume) rm -f "$PAUSED"; say "Resumed: automatic reinstalls are on" ;;
    logs)   tail -n "${2:-40}" "$LOG" 2>/dev/null || echo "(no log yet)" ;;
    config)
        if [ $# -ge 3 ]; then
            case "$2" in
                DAYS|INTERVAL_MINUTES|IDLE_LIMIT)
                    case "$3" in ''|*[!0-9]*) echo "$2 is a whole number"; exit 2 ;; esac ;;
                SCHEME|CHECKOUT|DEVICE_ID|BUILD_ID) ;;
                *) echo "Unknown setting: $2 (DAYS INTERVAL_MINUTES IDLE_LIMIT SCHEME CHECKOUT DEVICE_ID BUILD_ID)"; exit 2 ;;
            esac
            case "$3" in *\"*|*\$*|*\`*) echo "That value has characters a setting cannot hold"; exit 2 ;; esac
            eval "$2=\"\$3\""
            save_config; say "Set $2"
        else
            cat "$CONF" 2>/dev/null || echo "(no settings yet; run install)"
        fi
        ;;
    reschedule)
        case "${2:-}" in ''|*[!0-9]*) echo "Usage: $0 reschedule MINUTES"; exit 2 ;; esac
        INTERVAL_MINUTES="$2"; save_config; write_plist
        agent_loaded && reload_agent
        say "It now wakes every $INTERVAL_MINUTES minutes"
        ;;
    uninstall)
        launchctl bootout "gui/$(id -u)/$LABEL" >/dev/null 2>&1 || launchctl unload "$PLIST" >/dev/null 2>&1
        rm -f "$PLIST"
        if [ "${2:-}" = "--purge" ]; then rm -rf "$STATE"; echo "Removed the agent and its folder."
        else say "Removed the agent; its folder stays at $STATE (uninstall --purge removes it)"; fi
        ;;
    *)
        sed -n '2,30p' "$0"; exit 2 ;;
esac
