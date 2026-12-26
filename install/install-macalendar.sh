#!/usr/bin/env bash
# MACalendar installer for macOS AND Linux, stage one. It works out which it
# is on:
#
#   curl -fsSL https://raw.githubusercontent.com/GilCaplan/MACalendar/main/install/install-macalendar.sh | bash
#
# It installs only what stage two needs to run and to build with (macOS:
# Apple's command-line tools; Linux: the system packages below, with apt, dnf or
# pacman), fetches MACalendar into ~/MACalendar if it is not there yet, and
# hands over to install/install.py, which asks its questions and does the rest.
#
# MACALENDAR_HOME=/some/folder puts everything there instead of ~/MACalendar.
# Any arguments are passed on to install.py (e.g. --yes --role helper).
{   # the whole file is read before any of it runs: a cut-off download does nothing
set -euo pipefail

ROOT="${MACALENDAR_HOME:-$HOME/MACalendar}"
REPO_URL="${MACALENDAR_REPO_URL:-https://github.com/GilCaplan/MACalendar.git}"
say() { printf '\n▸ %s\n' "$*"; }

# This file, when it IS a file (not piped from curl): install.py offers to
# delete it once everything is installed.
SELF=""
case "${BASH_SOURCE[0]:-}" in
  ""|bash|-bash|/dev/*|/proc/*) ;;
  *) [ -f "${BASH_SOURCE[0]}" ] && SELF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")" ;;
esac

case "$(uname -s)" in
  Darwin) KIND=macOS ;;
  Linux)  KIND=Linux ;;
  MINGW*|MSYS*|CYGWIN*)
    echo "This is Windows. Open PowerShell and run:"
    echo "  irm https://raw.githubusercontent.com/GilCaplan/MACalendar/main/install/install-macalendar-windows.ps1 | iex"
    exit 1 ;;
  *) echo "Unsupported system: $(uname -s) (MACalendar installs on macOS, Linux and Windows)."; exit 1 ;;
esac
say "MACalendar installer: $KIND, into $ROOT"

if [ $KIND = macOS ]; then
  # git and python3 come with Apple's command-line tools.
  if ! xcode-select -p >/dev/null 2>&1; then
    say "Apple's command-line tools are needed: a window opens, click Install"
    xcode-select --install || true
    echo "   This goes on by itself when they are in (a few minutes)."
    until xcode-select -p >/dev/null 2>&1; do sleep 5; done
  fi
else
  SUDO=""
  [ "$(id -u)" -ne 0 ] && SUDO="sudo"
  # In each list: git, curl, python3; a compiler and the kernel's headers (evdev
  # has no ready-made copy); zstd (Ollama's installer); portaudio (the
  # microphone); espeak-ng (the voice); the rest are what Qt's windows need.
  # </dev/null: a package that asks something must not eat this script.
  say "System packages (it may ask for your password)"
  if command -v apt-get >/dev/null 2>&1; then
    $SUDO apt-get update
    $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y </dev/null \
      git curl ca-certificates python3 gcc libc6-dev zstd libportaudio2 espeak-ng \
      libegl1 libgl1 libglib2.0-0 libdbus-1-3 libfontconfig1 libxkbcommon-x11-0 \
      libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 \
      libxcb-render-util0 libxcb-shape0 libxcb-xinerama0
  elif command -v dnf >/dev/null 2>&1; then
    $SUDO dnf install -y </dev/null \
      git curl python3 gcc kernel-headers zstd portaudio espeak-ng \
      libglvnd-egl libglvnd-glx glib2 dbus-libs fontconfig libxkbcommon-x11 \
      xcb-util-cursor xcb-util-wm xcb-util-image xcb-util-keysyms xcb-util-renderutil
  elif command -v pacman >/dev/null 2>&1; then
    $SUDO pacman -Sy --noconfirm --needed </dev/null \
      git curl python gcc linux-api-headers zstd portaudio espeak-ng \
      libglvnd glib2 dbus fontconfig libxkbcommon-x11 \
      xcb-util-cursor xcb-util-wm xcb-util-image xcb-util-keysyms xcb-util-renderutil
  else
    echo "No apt, dnf or pacman here. Install git, curl, python3, gcc and portaudio yourself,"
    echo "then follow INSTALL.md, By hand: https://github.com/GilCaplan/MACalendar/blob/main/INSTALL.md"
    exit 1
  fi
fi

# The code, fetched once. An EXISTING copy is left for install.py to ask
# about (update, reinstall, or leave it as it is), and it must be the NEWEST
# install.py asking, not the one inside an old copy, which would not know the
# question. So: fetch (the files you have stay as they are) and run the
# fetched installer; offline, the one you have.
mkdir -p "$ROOT"
INSTALLER="$ROOT/MACalendar/install/install.py"
if [ -d "$ROOT/MACalendar/.git" ]; then
  TMPD="$(mktemp -d)"
  if git -C "$ROOT/MACalendar" fetch --quiet --depth 1 origin 2>/dev/null && \
     git -C "$ROOT/MACalendar" show FETCH_HEAD:install/install.py > "$TMPD/install.py" 2>/dev/null; then
    INSTALLER="$TMPD/install.py"
  fi
else
  say "Fetching the code"
  git clone --depth 1 "$REPO_URL" "$ROOT/MACalendar"
fi

ARGS=(--root "$ROOT")
# Only to an installer that knows the option (an old copy's, when offline,
# would stop on it).
if [ -n "$SELF" ] && grep -q -- '"--installer-file"' "$INSTALLER"; then
  ARGS+=(--installer-file "$SELF")
fi
# Its questions read the KEYBOARD even when this came through a pipe
# (curl … | bash); ${@+"$@"} keeps macOS's bash 3.2 from calling an empty
# argument list unbound.
if [ -r /dev/tty ] && [ -w /dev/tty ] && { : </dev/tty; } 2>/dev/null; then
  exec python3 "$INSTALLER" "${ARGS[@]}" ${@+"$@"} </dev/tty
fi
exec python3 "$INSTALLER" "${ARGS[@]}" ${@+"$@"}
}
