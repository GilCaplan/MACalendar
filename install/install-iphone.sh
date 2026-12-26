#!/bin/bash
# Put the MACalendar app on your own iPhone or iPad. On a Mac with Xcode:
#
#     bash ~/MACalendar/MACalendar/install/install-iphone.sh
#
# Apple lets one team own an app's identifier, and the project carries its
# author's. So this works on a COPY of the project (~/.macalendar-iphone), with
# your team and an identifier of your own written wherever the old one stood:
# the app, its widgets, the storage they share, the Swift constants. The
# project itself is never changed, and its author's team keeps its identifier.
# Then it builds the copy, installs it, and sets up the weekly renewal a free
# Apple ID needs. Run it again after an update. INSTALL.md, iPhone and iPad.
#
#     --team ABCDE12345   your team, when it cannot be found by itself
#     --prepare           only make the copy: no build, no phone
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
COPY="${MACALENDAR_IPHONE_COPY:-$HOME/.macalendar-iphone}"
PROJECT="MACalendar-iOS/MACalendar-iOS.xcodeproj"
OLD_ID="com.macalendar.app"
TEAM="" PREPARE=""
while [ $# -gt 0 ]; do
  case "$1" in
    --team) TEAM="${2:-}"; shift 2 ;;
    --prepare) PREPARE=yes; shift ;;
    *) sed -n '2,17p' "$0"; exit 2 ;;
  esac
done
stop() { printf '\n✗ %s\n' "$*"; exit 1; }

# -- your team ------------------------------------------------------------------
if [ -z "$TEAM" ]; then
  command -v xcodebuild >/dev/null 2>&1 && xcodebuild -version >/dev/null 2>&1 \
    || stop "Xcode is needed: install it from the App Store, open it once, then run this again."
  # the teams of the Apple IDs signed in to Xcode, as it keeps them
  TEAMS="$(defaults read com.apple.dt.Xcode 2>/dev/null | sed -n 's/.*teamID = "\{0,1\}\([A-Z0-9]\{10\}\)"\{0,1\};.*/\1/p' | sort -u)"
  [ -n "$TEAMS" ] || stop "No Apple ID in Xcode yet. Xcode, Settings, Accounts, +, sign in with your Apple ID (a free one is enough), then run this again."
  TEAM="$(echo "$TEAMS" | head -1)"
  if [ "$(echo "$TEAMS" | wc -l)" -gt 1 ]; then
    printf '\n? Your Apple IDs have several teams:\n%s\n  Which one [%s]: ' "$TEAMS" "$TEAM"
    read -r answer </dev/tty; TEAM="${answer:-$TEAM}"
  fi
fi
echo "$TEAM" | grep -Eq '^[A-Z0-9]{10}$' || stop "A team is ten capital letters and digits, not \"$TEAM\"."

# -- your copy --------------------------------------------------------------------
OLD_TEAM="$(sed -n 's/.*DEVELOPMENT_TEAM = \(.*\);/\1/p' "$REPO/$PROJECT/project.pbxproj" | sort -u)"
[ "$(echo "$OLD_TEAM" | wc -l)" -eq 1 ] || stop "The project names more than one team; this script expects one."
NEW_ID="$OLD_ID"
[ "$TEAM" = "$OLD_TEAM" ] || NEW_ID="com.macalendar.t$(echo "$TEAM" | tr 'A-Z' 'a-z')"
mkdir -p "$COPY/assistant/playground"
rsync -a --delete "$REPO/MACalendar-iOS" "$COPY/"
rsync -a --delete "$REPO/assistant/playground/builtin" "$COPY/assistant/playground/"
grep -rlE "$OLD_ID|$OLD_TEAM" "$COPY/MACalendar-iOS" | while IFS= read -r file; do
  LC_ALL=C sed -i.bak "s/${OLD_ID//./\\.}/$NEW_ID/g; s/$OLD_TEAM/$TEAM/g" "$file"
  rm -f "$file.bak"
done
echo "▸ Your copy: $COPY, team $TEAM, app $NEW_ID"
[ -z "$PREPARE" ] || exit 0

# -- your iPhone or iPad ------------------------------------------------------------
LIST="$(mktemp)"
xcrun devicectl list devices --json-output "$LIST" >/dev/null 2>&1 || true
PHONES="$(python3 - "$LIST" <<'PY'
import json, sys
try:
    found = json.load(open(sys.argv[1]))["result"]["devices"]
except (OSError, ValueError, KeyError):
    found = []
for d in found:
    hw = d.get("hardwareProperties", {})
    if hw.get("deviceType") in ("iPhone", "iPad") and d.get("connectionProperties", {}).get("pairingState") == "paired":
        print(d["identifier"], hw.get("udid", ""), d.get("deviceProperties", {}).get("name", hw["deviceType"]))
PY
)"
[ -n "$PHONES" ] || stop "No iPhone or iPad found. Connect it with a cable, unlock it, tap Trust on it, then run this again."
CHOICE=1
if [ "$(echo "$PHONES" | wc -l)" -gt 1 ]; then
  echo; echo "$PHONES" | cut -d' ' -f3- | nl
  printf '? Which one [1]: '; read -r answer </dev/tty; CHOICE="${answer:-1}"
fi
read -r DEVICE_ID BUILD_ID NAME <<< "$(echo "$PHONES" | sed -n "${CHOICE}p")"
[ -n "${BUILD_ID:-}" ] || stop "There is no number $CHOICE in that list."

# -- build and install ----------------------------------------------------------------
echo "▸ Building for $NAME (several minutes the first time; a window may ask for your Mac password: Always Allow)"
if ! xcodebuild -project "$COPY/$PROJECT" -scheme MACalendar-iOS -configuration Debug \
     -destination "id=$BUILD_ID" -derivedDataPath "$COPY/build" \
     -allowProvisioningUpdates -allowProvisioningDeviceRegistration build > "$COPY/build.log" 2>&1; then
  grep -m5 'error:' "$COPY/build.log" || true
  stop "The build stopped. If it speaks of Developer Mode: on the phone, Settings, Privacy & Security, Developer Mode, on, restart. Then run this again. The full log: $COPY/build.log"
fi
xcrun devicectl device install app --device "$DEVICE_ID" \
  "$COPY/build/Build/Products/Debug-iphoneos/MACalendar-iOS.app" \
  || stop "It is built but did not go onto the phone. Unlock it, keep it near this Mac, then run this again."

# A free Apple ID's app opens for 7 days; this renews it from the same copy.
RENEW="$REPO/scripts/macalendar-autoreload.sh"
for setting in "CHECKOUT $COPY" "DEVICE_ID $DEVICE_ID" "BUILD_ID $BUILD_ID"; do
  bash "$RENEW" config "${setting%% *}" "${setting#* }" >/dev/null
done
bash "$RENEW" install >/dev/null
cat <<EOF

✓ Installed on $NAME.
  The first time, on the phone: Settings, General, VPN & Device Management, your
  Apple ID, Trust. Then open MACalendar.
  This Mac renews it by itself every 6 days, when the phone is near.
EOF
