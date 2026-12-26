#!/usr/bin/env bash
# A REAL install of this checkout's last commit on a clean machine, without the
# big language model: the one line, a second run, the check, a second computer
# that joins it, taking it off again, and a model helper. `test_installer.py`
# only plans; this installs (weekly: .github/workflows/install.yml).
#
#     scripts/install_test.sh ubuntu:22.04      # or any apt / dnf / pacman image; needs docker
#     scripts/install_test.sh --here            # on this computer, in a scratch HOME (CI's Mac)
set -euo pipefail
cd "$(dirname "$0")/.."

steps() {   # runs as an ordinary user, with $SRC (a bare clone) and $HOME
  set -euo pipefail
  export MACALENDAR_REPO_URL="file://$SRC"
  line() { git -C "$SRC" show HEAD:install/install-macalendar.sh 2>/dev/null || cat "$SRC/one-line.sh"; }
  flags="--yes --no-model --no-launch $EXTRA"
  app="$HOME/MACalendar/MACalendar"
  echo "=== the one line";    line | bash -s -- $flags --role primary
  echo "=== a second run";    python3 "$app/install/install.py" $flags | tee "$HOME/second.log"
  grep -q "already installed" "$HOME/second.log"
  echo "=== the check alone"; python3 "$app/install/install.py" --verify --no-model
  echo "=== a second computer joins it"
  curl_() { curl -fsS "http://127.0.0.1:18080$1" -H 'Content-Type: application/json' "${@:2}"; }
  (cd "$app"; MACALENDAR_NO_WARMUP=1 MACALENDAR_NO_DISCOVERY=1 exec .venv/bin/python -m assistant.api --port 18080) >"$HOME/api.log" 2>&1 & api=$!
  for _ in $(seq 60); do curl_ /health >/dev/null 2>&1 && break; sleep 1; done
  curl_ /todos -d '{"title": "made on the main device"}' >/dev/null
  mkdir "$HOME/second"
  line | HOME="$HOME/second" UV_CACHE_DIR="$HOME/.cache/uv" HF_HOME="$HOME/.cache/huggingface" PATH="$HOME/.local/bin:$PATH" \
    bash -s -- $flags --hub 127.0.0.1:18080 | tee "$HOME/join.log"
  kill $api
  grep -q "✓ the main device: http://127.0.0.1:18080" "$HOME/join.log"
  grep -rqa "made on the main device" "$HOME/second/.assistant_tools"
  echo "=== taking it off";   python3 "$app/install/install.py" --remove --yes | tee "$HOME/remove.log"
  bash -c "$(sed -n 's/^   \(rm -rf .*MACalendar.*\)/\1/p' "$HOME/remove.log")"
  [ ! -e "$app" ] && [ -d "$HOME/.assistant_tools" ]
  [ -z "$(ls "$HOME"/.config/autostart "$HOME"/.local/share/applications "$HOME"/Library/LaunchAgents 2>/dev/null | grep -i macalendar)" ]
  echo "=== a model helper"
  line | MACALENDAR_HOME="$HOME/helper" bash -s -- $flags --role helper | tee "$HOME/helper.log"
  if grep -q "speech model\|Photo Finder" "$HOME/helper.log"; then echo "a helper downloaded the hub's files"; exit 1; fi
  echo "INSTALL_TEST_OK"
}

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
git clone -q --bare . "$TMP/repo.git"
git -C "$TMP/repo.git" update-ref refs/heads/install-test "$(git rev-parse HEAD)"
git -C "$TMP/repo.git" symbolic-ref HEAD refs/heads/install-test
git show HEAD:install/install-macalendar.sh > "$TMP/repo.git/one-line.sh"      # a bare machine has no git yet

if [ "${1:-}" = "--here" ]; then
  mkdir "$TMP/home"
  SRC="$TMP/repo.git" HOME="$TMP/home" EXTRA="--apps-dir $TMP/home/apps" bash -c "$(declare -f steps); steps"
else
  [ -n "${1:-}" ] || { sed -n '2,10p' "$0"; exit 2; }
  chmod -R a+rX "$TMP"
  # Only sudo is added to the image: the installer must bring everything else.
  docker run --rm -v "$TMP/repo.git:/repo.git:ro" "$1" bash -c "
    set -e
    { apt-get update && apt-get install -y sudo curl || dnf install -y sudo || pacman -Sy --noconfirm sudo; } >/dev/null 2>&1
    printf '[safe]\n\tdirectory = *\n' > /etc/gitconfig
    useradd -m person; echo 'person ALL=(ALL) NOPASSWD:ALL' >> /etc/sudoers
    printf '%s\n' '$(declare -f steps | sed "s/'/'\\\\''/g")' > /steps.sh
    exec sudo -H -u person bash -c 'cd; export SRC=/repo.git EXTRA=; . /steps.sh; steps'"
fi
