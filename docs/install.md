# Install and requirements

Every way to install, update and remove baseline, and what it needs on the computer.

## Install

baseline needs git and Python 3.9 or newer.
Clone this project into `~/.baseline` and run its install script, which links the `baseline` command into `~/.local/bin` and the `/baseline` skill into `~/.claude/skills`:

```
git clone https://github.com/rojcarranza/baseline.git ~/.baseline && sh ~/.baseline/install.sh
```

Or run the script straight from GitHub, and it makes the clone itself:

```
curl -fsSL https://raw.githubusercontent.com/rojcarranza/baseline/main/install.sh | sh
```

The clone goes over HTTPS, so it needs no GitHub account or key.
It prints one line for each piece and what happened to it, then any notes, then the next step.
When `~/.local/bin` is not on your PATH, the script says so; add it in your shell's startup file.

To update, run the script again: `sh ~/.baseline/install.sh`.
It moves the copy to the newest commit on main, and a failed fetch leaves the copy as it was.
The script owns the copy, so it refuses to update one with changed files, commits of its own or another branch checked out rather than discard them.

To keep the copy current by itself, add `--schedule`:

```
sh ~/.baseline/install.sh --schedule
```

| System | Scheduler | Refreshes | Log |
| --- | --- | --- | --- |
| macOS | launchd job `baseline-refresh` | At sign-in and every 24 hours | `~/Library/Logs/baseline-refresh.log` |
| Linux or WSL with systemd | systemd user timer `baseline-refresh.timer` | 2 minutes after sign-in, then daily | `journalctl --user -u baseline-refresh` |
| Linux or WSL without systemd | cron | At start-up and daily at 12:00, while the cron service runs | `~/.local/state/baseline/refresh.log` |
| Windows, in Git Bash | Task Scheduler task `baseline-refresh` | Daily at 12:00, or once the computer is on after a missed run | `~/.local/state/baseline/refresh.log` |

`--unschedule` removes the refresh and leaves the copy and the links.
`sh ~/.baseline/install.sh --help` lists the options and these settings, each an environment variable:

- `BASELINE_HOME` names the copy's folder, `~/.baseline` by default.
  Every project's push hook looks for the copy there too, so set it for every program that runs git, not only for the script.
- `BASELINE_BIN` names the folder for the command, `~/.local/bin` by default, or `~/bin` in Git Bash.
- `BASELINE_URL` names the project the first run clones, such as a fork.

On Windows, run the script in Git Bash.
Git Bash makes no real links by default, so the command in `~/bin` is a two-line script that starts the copy's program, and the skill folder is a junction.
The script prints a note when the installed command does not start, such as when no Python 3.9 or newer is on the PATH.
In WSL, run the script inside the Linux system, and turn on systemd in `/etc/wsl.conf` for the timer; without it the refresh falls back to cron.

To remove baseline, run `sh ~/.baseline/install.sh --unschedule`, then delete the copy, the command and the skill link.
They are `~/.baseline`, `baseline` in `~/.local/bin` or in `~/bin` in Git Bash, and `~/.claude/skills/baseline`, or the folders `BASELINE_HOME` and `BASELINE_BIN` name instead.

## What it needs

- A git working copy.
- Python 3.9 or newer.
  The program adds no packages.
  A profile that names a `checks_file` needs Python 3.11 or newer, which reads TOML.
- A system that runs `sh`: macOS, Linux, Git Bash on a Windows PC, or Ubuntu on WSL.
  Plain PowerShell and `cmd` are not supported.
- The `baseline` command on your PATH and a copy of this project in `~/.baseline`, or the folder named by `BASELINE_HOME`.
  The install script sets up both (see [Install and requirements](install.md)).
- `baseline doctor` lists the eleven tools and the per-computer pieces as present or missing, names the Python and the shell it found, and warns about a WSL working copy on a Windows drive and about a lint tool that is a Windows program.
  It installs nothing.
  kun and vision are skills with no command, so doctor counts each one as present when `~/.claude/skills/<name>/SKILL.md` exists; the other nine are commands on your PATH.

The eleven tools are no-mistakes, backpass, kun, lavish-axi, quota-axi, chrome-devtools-axi, gh-axi, vision, treehouse, tasks-axi and cargo-llvm-cov.
Nine of them only need to be on the computer.
backpass and vision also leave a file in a project, once the project can use it.

### Windows and WSL

- **Git Bash on a Windows PC**: the install script puts the command in `~/bin` as a two-line script, because Git Bash copies a link instead of making one; adding `~/.baseline/bin` to PATH works too.
  The `baseline` command and the shell scripts start under Git Bash when only `python` exists or `python3` is the Microsoft Store stub.
  It tries `python3`, then `python`, then `py`, and takes the first that is Python 3.9 or newer.
- **Ubuntu on WSL**: keep the working copy under your Linux home folder, not under `/mnt/c`, and install the lint tools in Ubuntu so they read Linux paths.
  `baseline doctor` warns about both.
- **Line endings**: a `.gitattributes` keeps every script, hook, template and test sample in LF, so a clone made with `core.autocrlf=true`, the default of Git for Windows, still runs.
  `baseline apply` adds the line `.githooks/* text eol=lf` to a project's own `.gitattributes`, unless a line already keeps LF for the hooks.
