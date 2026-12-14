#!/bin/sh
# Installs or updates baseline on this computer: a git copy of the project's main branch, the baseline
# command on the PATH and the /baseline skill for Claude Code, with an optional daily refresh.
# Runs on macOS, Linux, WSL and Git Bash on Windows, with no sign-in: the project is public.
# It asks no questions, so it also runs from a scheduler or piped from curl.
# The copy defaults to ~/.baseline because every project's push hook shim looks there.
set -u

URL_DEFAULT=https://github.com/rojcarranza/baseline.git
JOB=baseline-refresh

usage() {
  cat <<'EOF'
install.sh - install or update baseline on this computer

usage: sh install.sh [--schedule | --unschedule | --refresh]

  (no option)    clone or update the copy, then link the baseline command and the /baseline skill
  --schedule     the same, then refresh the copy daily with this system's scheduler
  --unschedule   remove the daily refresh; the copy and the links stay
  --refresh      update the copy only, as the daily refresh does

environment:
  BASELINE_HOME  the copy's folder, default ~/.baseline; every project's push hook looks there too
  BASELINE_BIN   the folder for the command, default ~/.local/bin, or ~/bin in Git Bash
  BASELINE_URL   the project the first run clones, default https://github.com/rojcarranza/baseline.git

An update discards changes made inside the copy, so it refuses a copy with changed files or commits of its own.
exit codes: 0 ok, 1 a refusal or failure, 2 a usage error
EOF
}

row() { printf '%-10s %-8s %s\n' "$1" "$2" "$3"; }

# The path made absolute and without trailing slashes: a trailing slash would put the first install's lock
# inside the copy's own folder, and the command's folder would not match its entry on the PATH.
absolute() {
  case $1 in
    /*) abs=$1 ;;
    *) abs=$PWD/$1 ;;
  esac
  printf '%s' "$abs" | sed 's:\(.\)/*$:\1:'
}

# Single-quotes a value for a shell command line that a scheduler runs.
shq() { printf "'%s'" "$(printf '%s' "$1" | sed "s/'/'\\\\''/g")"; }

xml() { printf '%s' "$1" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g'; }

# systemd expands % in every value and $ in ExecStart, so both are doubled where they would expand.
sd_env() { printf '"%s=%s"' "$1" "$(printf '%s' "$2" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' -e 's/%/%%/g')"; }
sd_arg() { printf '"%s"' "$(printf '%s' "$1" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' -e 's/%/%%/g' -e 's/\$/$$/g')"; }

describe() {
  printf '%s at %s (%s)' "$home" "$(git -C "$home" rev-parse --short HEAD)" \
    "$(git -C "$home" log -1 --date=short --format=%cd)"
}

release() {
  rm -rf "$tmp"
  rmdir "$home.lock" 2>/dev/null
  trap - INT TERM HUP
}

clone() {
  mkdir -p "$(dirname "$home")" || return 1
  # The lock makes two first runs take turns. The loser stops loudly, so a lock left by a killed run shows.
  if ! mkdir "$home.lock" 2>/dev/null; then
    row refused copy "$home.lock exists: another first install is running, or a stopped one left it; remove it, then run install.sh again"
    return 1
  fi
  tmp=""
  trap 'release; exit 1' INT TERM HUP
  if [ -e "$home" ]; then
    # A run that held the lock before this one finished the clone.
    release
    update
    return
  fi
  tmp=$(mktemp -d "$home.new.XXXXXX") || { release; return 1; }
  # A clone into a side folder, moved into place whole, so a stopped clone never leaves a half copy.
  if git clone --quiet --depth 1 --branch main "$url" "$tmp/baseline" && mv "$tmp/baseline" "$home"; then
    release
    row installed copy "$(describe)"
    return 0
  fi
  release
  row failed copy "could not clone main from $url"
  return 1
}

update() {
  before=$(git -C "$home" rev-parse --short HEAD 2>/dev/null) || {
    row refused copy "$home is not a readable git copy; move it away, then run install.sh again"
    return 1
  }
  branch=$(git -C "$home" symbolic-ref --quiet --short HEAD 2>/dev/null) || branch=""
  if [ "$branch" != main ]; then
    row refused copy "$home is not on main, and an update would move its branch; switch it to main, then run install.sh again"
    return 1
  fi
  if [ -n "$(git -C "$home" status --porcelain --untracked-files=no)" ]; then
    row refused copy "$home has changed files, which an update would discard; save them elsewhere and discard them, then run install.sh again"
    return 1
  fi
  # Anything on the copy's main that origin/main does not hold was committed in the copy, and the reset below
  # would drop it.
  if ! ahead=$(git -C "$home" rev-list refs/remotes/origin/main..HEAD 2>/dev/null); then
    row refused copy "$home has no origin/main to compare with, so an update could discard commits made in it; move it away, then run install.sh again"
    return 1
  fi
  if [ -n "$ahead" ]; then
    row refused copy "$home has commits that are not on origin's main, which an update would discard; save them elsewhere and drop them, then run install.sh again"
    return 1
  fi
  # No --depth here, though the first clone has one: a depth-1 fetch cuts the new main off from HEAD, so an update
  # stopped before its reset would read as commits of the copy's own on every later run, and a full clone would
  # be cut down to one commit. A plain fetch brings only the new commits, joined to what the copy has.
  if ! git -C "$home" fetch --quiet origin main; then
    row failed copy "could not fetch main from origin; the copy stays at $before"
    return 1
  fi
  if ! git -C "$home" reset --quiet --hard FETCH_HEAD; then
    row failed copy "could not move the copy to the fetched main"
    return 1
  fi
  if [ "$(git -C "$home" rev-parse --short HEAD)" = "$before" ]; then
    row current copy "$(describe)"
  else
    row updated copy "$(describe), was $before"
  fi
}

copy() {
  if [ -e "$home/.git" ]; then
    update
  elif [ -e "$home" ] || [ -L "$home" ]; then
    row refused copy "$home exists and is not a git copy; move it away, then run install.sh again"
    return 1
  else
    clone
  fi
}

# Git Bash's ln -s copies its target unless MSYS asks for native links, which Windows allows only in
# Developer Mode or to an administrator, so on Windows the command is a two-line script and the skill
# folder a junction, which need neither.
wrapper() {
  printf '#!/bin/sh\n# Written by baseline'"'"'s install.sh: runs the program in the baseline copy.\nexec %s "$@"\n' \
    "$(shq "$home/bin/baseline")"
}

# Whether $2 already leads to $1: a link, a chain of links or a junction to it, or this copy's wrapper.
leads_to() {
  # POSIX.1-2024 defines -ef, and dash, bash and BusyBox ash had it long before; older ShellCheck releases, such as
  # the 0.9.0 that Chocolatey installs on Windows, still warn that sh lacks it.
  # shellcheck disable=SC3013
  [ "$2" -ef "$1" ] && return 0
  [ "$os" = windows ] && [ -f "$2" ] && [ "$(cat "$2")" = "$(wrapper)" ]
}

make_link() {
  if [ "$os" != windows ]; then
    ln -s "$1" "$2"
  elif [ -d "$1" ]; then
    MSYS2_ARG_CONV_EXCL='*' MSYS_NO_PATHCONV=1 cmd /c mklink /J "$(cygpath -w "$2")" "$(cygpath -w "$1")" >/dev/null
  else
    wrapper >"$2" && chmod +x "$2"
  fi
}

link() {
  name=$1 target=$2 path=$3
  if leads_to "$target" "$path"; then
    row "in place" "$name" "$path"
    return 0
  fi
  if [ -L "$path" ] && [ ! -e "$path" ]; then
    # A link to nothing, such as one to a copy that moved, holds nothing of the owner's.
    rm -f "$path"
  elif [ -e "$path" ] || [ -L "$path" ]; then
    row refused "$name" "$path exists and does not lead to the copy; remove it, then run install.sh again"
    return 1
  fi
  if mkdir -p "$(dirname "$path")" && make_link "$target" "$path" && leads_to "$target" "$path"; then
    row linked "$name" "$path"
    return 0
  fi
  row failed "$name" "could not link $path to $target"
  return 1
}

notes() {
  case ":$PATH:" in
    *":$bin:"*) ;;
    *) echo "note: $bin is not on your PATH; add it in your shell's startup file, then open a new shell" ;;
  esac
  "$home/bin/baseline" help >/dev/null 2>&1 ||
    echo "note: baseline did not start; it needs Python 3.9 or newer on your PATH as python3, python or py"
}

# A scheduler starts the job with a bare PATH, so the job's PATH names the folder git came from.
job_path() {
  gitdir=$(dirname "$(command -v git)")
  case $gitdir in
    /usr/local/bin | /usr/bin | /bin) printf '/usr/local/bin:/usr/bin:/bin' ;;
    *) printf '%s:/usr/local/bin:/usr/bin:/bin' "$gitdir" ;;
  esac
}

state_log() {
  logdir=${XDG_STATE_HOME:-$HOME/.local/state}/baseline
  log=$logdir/refresh.log
}

schedule_macos() {
  plist=$HOME/Library/LaunchAgents/$JOB.plist
  log=$HOME/Library/Logs/$JOB.log
  mkdir -p "$(dirname "$plist")" "$(dirname "$log")" || return 1
  cat >"$plist" <<EOF || return 1
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>$JOB</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/sh</string>
    <string>$(xml "$home/install.sh")</string>
    <string>--refresh</string>
  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>BASELINE_HOME</key>
    <string>$(xml "$home")</string>
    <key>PATH</key>
    <string>$(xml "$(job_path)")</string>
  </dict>
  <key>RunAtLoad</key>
  <true/>
  <key>StartInterval</key>
  <integer>86400</integer>
  <key>StandardOutPath</key>
  <string>$(xml "$log")</string>
  <key>StandardErrorPath</key>
  <string>$(xml "$log")</string>
</dict>
</plist>
EOF
  domain=gui/$(id -u)
  # Loading again is how launchd reads a changed file, so a job already loaded is taken out first.
  launchctl bootout "$domain/$JOB" >/dev/null 2>&1
  if ! launchctl bootstrap "$domain" "$plist"; then
    row failed refresh "launchd did not load $plist"
    return 1
  fi
  row scheduled refresh "at sign-in and daily by launchd, $plist; log in $log"
}

units_dir() { unitdir=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user; }

schedule_systemd() {
  units_dir
  mkdir -p "$unitdir" || return 1
  cat >"$unitdir/$JOB.service" <<EOF || return 1
[Unit]
Description=Refresh the baseline copy

[Service]
Type=oneshot
Environment=$(sd_env BASELINE_HOME "$home") $(sd_env PATH "$(job_path)")
ExecStart=/bin/sh $(sd_arg "$home/install.sh") --refresh
# No network right after sign-in is common on a laptop, so a failed refresh tries again later.
Restart=on-failure
RestartSec=10min
EOF
  cat >"$unitdir/$JOB.timer" <<EOF || return 1
[Unit]
Description=Refresh the baseline copy daily

[Timer]
OnStartupSec=2min
OnUnitActiveSec=1d

[Install]
WantedBy=timers.target
EOF
  if ! systemctl --user daemon-reload || ! systemctl --user enable --now "$JOB.timer"; then
    row failed refresh "systemd did not start $JOB.timer"
    return 1
  fi
  row scheduled refresh "after sign-in and daily by the systemd user timer $JOB.timer; log in journalctl --user -u $JOB"
}

# crontab -l fails both for a missing crontab and for a crontab it cannot read; only the first is empty.
read_crontab() {
  crontab_text=$(crontab -l 2>&1) && return 0
  case $crontab_text in
    *"no crontab"*) crontab_text="" ;;
    *) row failed refresh "could not read your crontab: $crontab_text"; return 1 ;;
  esac
}

without_job() { printf '%s\n' "$crontab_text" | sed "/# $JOB\$/d"; }

schedule_cron() {
  read_crontab || return 1
  state_log
  mkdir -p "$logdir" || return 1
  run="BASELINE_HOME=$(shq "$home") PATH=$(shq "$(job_path)") /bin/sh $(shq "$home/install.sh") --refresh >>$(shq "$log") 2>&1"
  # cron reads % in a command as a line break.
  run=$(printf '%s' "$run" | sed 's/%/\\%/g')
  {
    [ -z "$crontab_text" ] || without_job
    printf '0 12 * * * %s # %s\n' "$run" "$JOB"
    printf '@reboot %s # %s\n' "$run" "$JOB"
  } | crontab - || { row failed refresh "crontab did not take the new entry"; return 1; }
  row scheduled refresh "at start-up and daily at 12:00 by cron, while the cron service runs; log in $log"
}

ps_task() {
  MSYS2_ARG_CONV_EXCL='*' MSYS_NO_PATHCONV=1 MSYS2_ENV_CONV_EXCL='BASELINE_TASK' \
    powershell.exe -NoProfile -NonInteractive -Command "$1"
}

# The PowerShell code is single-quoted so that PowerShell, not this shell, expands its $ names, and the
# task's arguments hold quotes for the command line bash.exe splits.
# shellcheck disable=SC2016,SC2089,SC2090
schedule_windows() {
  state_log
  mkdir -p "$logdir" || return 1
  # Git for Windows' bin\bash.exe puts git on the PATH, which the plain MSYS bash started by a task lacks.
  root=$(cygpath -w /)
  BASELINE_TASK_EXE="${root%\\}\\bin\\bash.exe"
  [ -f "$(cygpath -u "$BASELINE_TASK_EXE")" ] || BASELINE_TASK_EXE=$(cygpath -w /usr/bin/bash.exe)
  BASELINE_TASK_ARGS="-l -c \"BASELINE_HOME=$(shq "$(cygpath -m "$home")") exec sh $(shq "$(cygpath -m "$home/install.sh")") --refresh >>$(shq "$(cygpath -m "$log")") 2>&1\""
  export BASELINE_TASK_EXE BASELINE_TASK_ARGS
  # StartWhenAvailable runs a refresh missed while the computer was off as soon as it is on again.
  if ! ps_task '$a = New-ScheduledTaskAction -Execute $env:BASELINE_TASK_EXE -Argument $env:BASELINE_TASK_ARGS; $t = New-ScheduledTaskTrigger -Daily -At 12:00; $s = New-ScheduledTaskSettingsSet -StartWhenAvailable; Register-ScheduledTask -TaskName '"$JOB"' -Action $a -Trigger $t -Settings $s -Force -ErrorAction Stop | Out-Null'; then
    row failed refresh "Task Scheduler did not take the task $JOB"
    return 1
  fi
  row scheduled refresh "daily at 12:00 by Task Scheduler, task $JOB; log in $log"
}

# Exit 3 says there was no task to remove.
# shellcheck disable=SC2016
remove_task() {
  ps_task '$t = Get-ScheduledTask -TaskName '"$JOB"' -ErrorAction SilentlyContinue; if (-not $t) { exit 3 }; Unregister-ScheduledTask -TaskName '"$JOB"' -Confirm:$false -ErrorAction Stop'
}

schedule() {
  if [ ! -f "$home/install.sh" ]; then
    row refused refresh "$home has no install.sh for a scheduler to run; update the copy from a project that has it"
    return 1
  fi
  case $os in
    macos) schedule_macos ;;
    windows) schedule_windows ;;
    *)
      if command -v systemctl >/dev/null 2>&1 && systemctl --user show-environment >/dev/null 2>&1; then
        schedule_systemd
      elif command -v crontab >/dev/null 2>&1; then
        schedule_cron
      else
        row refused refresh "found no systemd user manager and no crontab; run install.sh to update by hand"
        return 1
      fi
      ;;
  esac
}

unschedule() {
  removed=""
  case $os in
    macos)
      plist=$HOME/Library/LaunchAgents/$JOB.plist
      if launchctl bootout "gui/$(id -u)/$JOB" >/dev/null 2>&1 || [ -e "$plist" ]; then
        rm -f "$plist" || return 1
        removed="the launchd job $JOB"
      fi
      ;;
    windows)
      remove_task
      case $? in
        0) removed="the Task Scheduler task $JOB" ;;
        3) ;;
        *) row failed refresh "Task Scheduler did not remove the task $JOB"; return 1 ;;
      esac
      ;;
    *)
      units_dir
      if [ -e "$unitdir/$JOB.timer" ] || [ -e "$unitdir/$JOB.service" ]; then
        if command -v systemctl >/dev/null 2>&1; then
          systemctl --user disable --now "$JOB.timer" >/dev/null 2>&1
        fi
        rm -f "$unitdir/$JOB.timer" "$unitdir/$JOB.service" || return 1
        if command -v systemctl >/dev/null 2>&1; then
          systemctl --user daemon-reload >/dev/null 2>&1
        fi
        removed="the systemd user timer $JOB.timer"
      fi
      if command -v crontab >/dev/null 2>&1; then
        read_crontab || return 1
        case $crontab_text in
          *"# $JOB"*)
            without_job | crontab - || { row failed refresh "crontab did not take the change"; return 1; }
            removed="${removed:+$removed and }the cron entries"
            ;;
        esac
      fi
      ;;
  esac
  if [ -n "$removed" ]; then
    row removed refresh "$removed"
  else
    row none refresh "no daily refresh was scheduled"
  fi
}

main() {
  mode=install
  if [ $# -gt 1 ]; then
    echo "install.sh: give one option at most" >&2
    usage >&2
    return 2
  fi
  case ${1:-} in
    "") ;;
    --schedule) mode=schedule ;;
    --unschedule) mode=unschedule ;;
    --refresh) mode=refresh ;;
    -h | --help | help) usage; return 0 ;;
    *) echo "install.sh: unknown option '$1'" >&2; usage >&2; return 2 ;;
  esac
  case $(uname -s) in
    Darwin) os=macos ;;
    MINGW* | MSYS* | CYGWIN*) os=windows ;;
    *) os=linux ;;
  esac
  if [ "$mode" = unschedule ]; then
    unschedule
    return
  fi
  if ! command -v git >/dev/null 2>&1; then
    echo "install.sh: git is not on your PATH; install git, then run install.sh again" >&2
    return 1
  fi
  home=${BASELINE_HOME:-$HOME/.baseline}
  bin=${BASELINE_BIN:-$HOME/.local/bin}
  if [ "$os" = windows ]; then
    # A Windows path, such as the one the scheduled task passes, becomes a Git Bash path first.
    home=$(cygpath -u "$home")
    bin=$(cygpath -u "${BASELINE_BIN:-$HOME/bin}")
  fi
  home=$(absolute "$home")
  bin=$(absolute "$bin")
  url=${BASELINE_URL:-$URL_DEFAULT}
  # A scheduler has no terminal to answer a prompt, so git asks for no user name or password.
  GIT_TERMINAL_PROMPT=0
  export GIT_TERMINAL_PROMPT
  copy || return 1
  [ "$mode" = refresh ] && return 0
  status=0
  link command "$home/bin/baseline" "$bin/baseline" || status=1
  link skill "$home/skills/baseline" "$HOME/.claude/skills/baseline" || status=1
  if [ "$mode" = schedule ]; then
    schedule || status=1
  fi
  notes
  [ "$status" = 0 ] && echo "next: run baseline in a project's folder, or /baseline in Claude Code"
  return "$status"
}

# Run from stdin, as curl | sh does, the commands it starts must not read the rest of this script; and one
# line keeps the shell from reading this file again after a refresh has replaced it.
main "$@" </dev/null; exit $?
