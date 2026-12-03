#!/bin/bash
# Does the phone app OPEN? Build it for the iPhone simulator, install it fresh,
# launch it twice (a first run, then a run with its saved state), and fail if
# it is not still running after $WAIT seconds, printing the crash's top frames.
#
# Why (2026-12-03): a launch crash reached the phone. The app built, the suite
# passed, and nothing ever opened it: a BGTask request submitted before its
# handler was registered aborts in App.init. A build proves it compiles; only
# a launch proves it starts.
#
#     scripts/ios_launch_check.sh            # on the Mac, from the repo root
#     SIM_ID=<udid> WAIT=30 scripts/ios_launch_check.sh
#
# Prints LAUNCH_OK, or LAUNCH_CRASHED / LAUNCH_BUILD_FAILED / NO_SIMULATOR and
# exits non-zero. Uses its own derived-data folder; never touches a real device.
set -u
WAIT=${WAIT:-20}
BUNDLE=com.macalendar.app
DD=/tmp/mc-launch-dd
LOG=/tmp/mc-launch-build.log
cd "$(dirname "$0")/../MACalendar-iOS" || exit 3

if [[ -z "${SIM_ID:-}" ]]; then
  SIM_ID=$(xcrun simctl list devices available -j | python3 -c '
import json, sys
d = json.load(sys.stdin)["devices"]
phones = [x for k, v in d.items() if "iOS" in k for x in v if x["name"].startswith("iPhone")]
booted = [x for x in phones if x["state"] == "Booted"]
print((booted or phones or [{"udid": ""}])[-1]["udid"])')
fi
[[ -z "$SIM_ID" ]] && { echo NO_SIMULATOR; exit 2; }
xcrun simctl boot "$SIM_ID" 2>/dev/null
xcrun simctl bootstatus "$SIM_ID" -b >/dev/null 2>&1

if ! xcodebuild -project MACalendar-iOS.xcodeproj -scheme MACalendar-iOS -configuration Debug \
     -destination "id=$SIM_ID" -derivedDataPath "$DD" CODE_SIGNING_ALLOWED=NO build > "$LOG" 2>&1; then
  grep -m5 'error:' "$LOG"; echo LAUNCH_BUILD_FAILED; exit 4
fi
APP=$(find "$DD/Build/Products" -maxdepth 2 -name "MACalendar-iOS.app" -path "*iphonesimulator*" | head -1)
xcrun simctl uninstall "$SIM_ID" "$BUNDLE" >/dev/null 2>&1
xcrun simctl install "$SIM_ID" "$APP" || { echo LAUNCH_INSTALL_FAILED; exit 5; }

REPORTS=~/Library/Logs/DiagnosticReports
STAMP=$(mktemp); sleep 1
for run in first second; do
  out=$(xcrun simctl launch --terminate-running-process "$SIM_ID" "$BUNDLE" 2>&1)
  pid=$(echo "$out" | awk -F': ' '/'"$BUNDLE"'/{print $2}' | tr -dc '0-9')
  sleep "$WAIT"
  if [[ -z "$pid" ]] || ! kill -0 "$pid" 2>/dev/null; then
    echo "LAUNCH_CRASHED on the $run launch"
    crash=$(find "$REPORTS" -newer "$STAMP" -name 'MACalendar-iOS*' 2>/dev/null | head -1)
    [[ -n "$crash" ]] && python3 - "$crash" <<'PY'
import json, sys
text = open(sys.argv[1]).read().split("\n", 1)
d = json.loads(text[1] if len(text) > 1 else text[0])
print(d.get("exception"), d.get("asi", ""))
th = [t for t in d.get("threads", []) if t.get("triggered")]
imgs = d.get("usedImages", [])
for f in (th[0]["frames"] if th else [])[:16]:
    print("  ", imgs[f["imageIndex"]].get("name"), f.get("symbol"))
PY
    exit 1
  fi
  echo "ok: $run launch still running after ${WAIT}s"
done
xcrun simctl terminate "$SIM_ID" "$BUNDLE" >/dev/null 2>&1
rm -f "$STAMP"
echo LAUNCH_OK
