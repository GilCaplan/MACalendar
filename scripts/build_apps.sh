#!/bin/zsh
# Build every launcher app into ONE folder, icons and all.
#
#     scripts/build_apps.sh              # build into "MACalendar APPs/"
#     scripts/build_apps.sh --install    # ...and into "/Applications/MACalendar APPs/"
#
# Gil, 2026-09-18: every runnable piece should be an app with its own icon, all
# of them in one folder in Applications, and the loose copies scattered over
# /Applications and the Desktop gone.
#
# Four apps, because four things run:
#
#     MACalendar Server   assistant.host     — the brain, as a menu-bar app
#                                              (starts ollama + assistant.api;
#                                              pairs phones by QR, DEVQA Q69)
#     MACalendar          assistant.main     — the calendar window
#     MACalendar HUD      thinking_hud       — the floating review card
#     Jude                jude               — the Judaic study assistant
#
# The iPhone app is not here on purpose: it is installed on the phone, not on
# this Mac, and it carries its own AppIcon asset.
#
# THE THING THIS GETS RIGHT, inherited from build_hud_app.sh: osacompile
# ad-hoc-signs the bundle, and every PlistBuddy edit AFTERWARDS invalidates that
# signature. A bundle whose Info.plist no longer matches its seal has no stable
# identity, macOS will not file it under its own name in Settings ▸ Privacy ▸
# Files and Folders, and it can never be granted Desktop access — which this
# project needs, because it lives under ~/Desktop. So: plist first, icon, then
# re-sign, then VERIFY. The verify is what stops it regressing silently.
set -eu
cd "$(dirname "$0")/.."
REPO="$(pwd)"
FOLDER="MACalendar APPs"

ICONS="$REPO/assistant/calendar_ui/assets"
[[ -f "$ICONS/server_icon.icns" ]] || \
  ./.venv/bin/python "$ICONS/make_server_icon.py" >/dev/null
[[ -f "$ICONS/hud_icon.icns" ]] || \
  ./.venv/bin/python "$ICONS/make_hud_icon.py" >/dev/null

# Where `--install` puts them: /Applications/MACalendar APPs, unless the person
# chose another folder in the installer (install/install.py, DEVQA Q71). One
# folder either way — an install builds only there and removes nothing else.
APPS_DIR="${MACALENDAR_APPS_DIR:-/Applications/$FOLDER}"

# `--install MACalendar` rebuilds just that one bundle (in place, like all of
# them).
ONLY="${2:-}"

# A rebuild that changes nothing must not cost an approval (2026-11-30). macOS
# files a Desktop approval for these ad-hoc-signed apps under the code
# signature's hash, and the build is deterministic: the same launcher, icon
# and plist seal to the same hash, byte for byte. Resetting the approval on
# EVERY install is what made each update re-ask, and with nobody at the Mac the
# relaunched Server sat waiting on that prompt and never came back. So the
# approval is reset only for a bundle whose hash changed (or that is new), and
# MACALENDAR_RESET_APPROVALS=1 resets it anyway: a reinstall, or a decision
# stuck on "Don't Allow".
CHANGED=" "
cdhash() { codesign -dvvv "$1" 2>&1 | sed -n 's/^CDHash=//p'; }

build() {
  local out="$1" name="$2" bundle="$3" icon="$4" cmd="$5" agent="$6"
  if [[ -n "$ONLY" && "$name" != "$ONLY" ]]; then return 0; fi
  local before=""
  [[ -d "$out" ]] && before="$(cdhash "$out")"
  rm -rf "$out"
  # The brackets give the whole background job the log as its output. Without
  # them the shell waiting on "cd && python" kept the launcher's own pipe open,
  # so MACalendar Server's launcher never quit and woke 890 times a second.
  osacompile -o "$out" -e \
    "do shell script \"mkdir -p ~/.assistant_tools; ( $cmd ) >> ~/.assistant_tools/$(echo "$name" | tr 'A-Z ' 'a-z-')-launch.log 2>&1 </dev/null &\""

  local plist="$out/Contents/Info.plist"
  /usr/libexec/PlistBuddy -c "Set :CFBundleName '$name'" "$plist"
  /usr/libexec/PlistBuddy -c "Add :CFBundleDisplayName string '$name'" "$plist" 2>/dev/null \
    || /usr/libexec/PlistBuddy -c "Set :CFBundleDisplayName '$name'" "$plist"
  /usr/libexec/PlistBuddy -c "Add :CFBundleIdentifier string $bundle" "$plist" 2>/dev/null \
    || /usr/libexec/PlistBuddy -c "Set :CFBundleIdentifier $bundle" "$plist"
  [[ "$agent" == "true" ]] && \
    /usr/libexec/PlistBuddy -c "Add :LSUIElement bool true" "$plist" 2>/dev/null || true
  /usr/libexec/PlistBuddy -c "Add :NSDesktopFolderUsageDescription string 'Runs MACalendar from the project folder.'" "$plist" 2>/dev/null || true

  if [[ -f "$icon" ]]; then
    cp "$icon" "$out/Contents/Resources/applet.icns"
    # osacompile also ships the STOCK applet asset catalog (Assets.car) and
    # points CFBundleIconName at it. On current macOS the named catalog icon
    # WINS over CFBundleIconFile, so the icns above was never drawn and every
    # app wore the grey script-scroll face (found 2026-09-27 on Tahoe: all four
    # bundles held their own applet.icns and one identical 383,672-byte
    # Assets.car). Drop both so the icns is the only icon the bundle has.
    /usr/libexec/PlistBuddy -c "Delete :CFBundleIconName" "$plist" 2>/dev/null || true
    rm -f "$out/Contents/Resources/Assets.car"
  else
    echo "  ! no icon at $icon — $name will wear the generic applet face"
  fi

  # Re-seal LAST. --identifier must match CFBundleIdentifier, or the bundle is
  # inconsistent in the same way it was before, just less obviously.
  codesign --force --sign - --identifier "$bundle" "$out"
  codesign --verify --strict "$out" 2>&1 || { echo "FAILED to seal $out"; exit 1; }
  local sig
  sig="$(codesign -dv "$out" 2>&1 | sed -n 's/^Identifier=//p')"
  [[ "$sig" == "$bundle" ]] || { echo "signature '$sig' != '$bundle'"; exit 1; }
  # The icon guard, for the same reason as the seal's: a stock face costs
  # nothing at build time and is only noticed on the Desktop.
  if [[ -f "$icon" ]]; then
    if /usr/libexec/PlistBuddy -c "Print :CFBundleIconName" "$plist" >/dev/null 2>&1; then
      echo "$name still names the stock icon catalog"; exit 1
    fi
    if [[ -e "$out/Contents/Resources/Assets.car" ]]; then
      echo "$name still carries the stock Assets.car"; exit 1
    fi
  fi
  touch "$out"
  if [[ -n "$before" && "$(cdhash "$out")" == "$before" ]]; then
    echo "  same   $name  ($bundle): identical to the one it replaced, so its Desktop approval stays"
  else
    CHANGED="$CHANGED$bundle "
    echo "  built  $name  ($bundle)"
  fi
}

# Explicit calls rather than a delimited list: zsh's `IFS=... read <<<` split
# the fields differently from bash and leaked the variables into the output,
# building one app at "./.app". Four calls are longer and cannot do that.
build_all_into() {
  local dir="$1"
  mkdir -p "$dir"
  echo "$dir"
  build "$dir/MACalendar Server.app" "MACalendar Server" "com.macalendar.server" \
    "$ICONS/server_icon.icns" \
    "cd '$REPO' && ./.venv/bin/python -m assistant.host" true
  # An AGENT like the Server and HUD launchers: it starts the stack and quits,
  # and the Dock shows the calendar WINDOW (which names itself MACalendar,
  # assistant/main.py) — not the applet beside it as a second icon.
  build "$dir/MACalendar.app" "MACalendar" "com.macalendar.app.launcher" \
    "$REPO/assistant/app_icon.icns" \
    "'$REPO/Launch Calendar.command'" true
  build "$dir/MACalendar HUD.app" "MACalendar HUD" "com.macalendar.hud" \
    "$ICONS/hud_icon.icns" \
    "MACALENDAR_DETACHED=1 '$REPO/launch_hud.sh'" true
  build "$dir/Jude.app" "Jude" "com.macalendar.jude" \
    "$REPO/assistant/jude/assets/jude_icon.icns" \
    "cd '$REPO' && ./.venv/bin/python -m assistant.jude" false
}

build_all_into "$REPO/$FOLDER"

if [[ "${1:-}" == "--install" ]]; then
  CHANGED=" "                       # only what changed in the installed folder counts
  build_all_into "$APPS_DIR"
  # NO TOUCH (Gil, 2026-09-26: the apps "should be a no touch — never move or
  # delete them"). This used to rm -rf every "stray" copy on the Desktop and in
  # /Applications, and on 2026-09-18 that is how the Desktop icons vanished.
  # An install now only REBUILDS the four bundles inside /Applications/$FOLDER,
  # in place; any other copy, anywhere, is left exactly where it is.
  # Clear any half-recorded privacy decision against an identity that CHANGED,
  # so macOS asks again on the next launch instead of silently refusing
  # forever; an unchanged one keeps its approval (CHANGED, above).
  # A one-app rebuild resets ONLY that app's decision. Special-casing one name
  # left the others resetting all four: `--install "MACalendar Server"` cost
  # every app its Desktop approval (2026-09-29).
  case "$ONLY" in
    "")                  bundles=(com.macalendar.server com.macalendar.app.launcher com.macalendar.hud com.macalendar.jude) ;;
    "MACalendar")        bundles=(com.macalendar.app.launcher) ;;
    "MACalendar Server") bundles=(com.macalendar.server) ;;
    "MACalendar HUD")    bundles=(com.macalendar.hud) ;;
    "Jude")              bundles=(com.macalendar.jude) ;;
    *) echo "unknown app: $ONLY (MACalendar | MACalendar Server | MACalendar HUD | Jude)" >&2; exit 1 ;;
  esac
  asks=""
  for bundle in "${bundles[@]}"; do
    case "$CHANGED" in
      *" $bundle "*) ;;
      *) [[ "${MACALENDAR_RESET_APPROVALS:-}" == "1" ]] || continue ;;
    esac
    tccutil reset SystemPolicyDesktopFolder "$bundle" 2>/dev/null || true
    asks="yes"
  done
  echo
  echo "The apps are in $APPS_DIR."
  if [[ -n "$asks" ]]; then
    echo "Launch each new one once and APPROVE the Desktop prompt if it appears."
  else
    echo "Nothing about them changed: they keep their Desktop approvals."
  fi
fi
