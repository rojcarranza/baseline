"""install.sh installs and updates baseline from its own repository, with no dotfiles project.

Intent source: the owner's ask that baseline stand on its own as an open source project, with its install
instructions and script in this repository, so anyone can install it. The behaviour is ported from the
refresh script and links a dotfiles project kept until now: one run clones the copy and links the command and
the skill, a later run brings main's newest commit, and a failed fetch or a folder of the owner's own is left
as it was. Each run uses a scratch HOME, a PATH of only the programs the script needs, and an origin holding
this checkout's own project with the install.sh under test. On Windows the runs are in Git Bash, where the command
is a two-line script in ~/bin and the skill a junction.
"""
import os
import shutil
import sys
import unittest
from pathlib import Path

from tests.fixtures import ROOT, SYSTEM_ENV, run
from tests.test_baseline import Sandbox

SCRIPT = ROOT / "install.sh"
SH = shutil.which("sh")
WINDOWS = os.name == "nt"
TOOLS = ("git", "sed", "dirname", "mkdir", "mktemp", "mv", "rm", "rmdir", "ln", "cat", "chmod", "id", "uname")
# A stand-in records each call as one line and answers as the named system would.
RECORDER = '#!/bin/sh\necho "%s $*" >>"%s"\n%s\n'
OTHER_SYSTEM = "stands in for the scheduler of macOS or Linux; the install workflow's Windows job runs Task Scheduler itself"


def posix(path):
    """A path as Git Bash prints it; any other system's path as it is.

    Git Bash's own cygpath names it: its mount table puts the user's temp folder, where these runs live, at /tmp,
    so C:\\Users\\me\\AppData\\Local\\Temp\\x reads as /tmp/x, not /c/Users/me/AppData/Local/Temp/x.
    """
    if not WINDOWS:
        return str(path)
    return run(ROOT, os.path.join(os.path.dirname(SH), "cygpath"), "-u", str(path)).stdout.strip()


class Install(Sandbox):
    def setUp(self):
        super().setUp()
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.copy = self.home / ".baseline"
        self.bin = self.home / ("bin" if WINDOWS else ".local/bin")
        self.calls = self.tmp / "calls.log"
        self.tools = self.tmp / "tools"
        self.tools.mkdir()
        if WINDOWS:
            # Git Bash's own programs sit beside sh; mklink is a cmd built-in.
            self.system = [os.path.dirname(SH), os.path.dirname(shutil.which("git")),
                           os.path.join(os.environ["SYSTEMROOT"], "System32")]
        else:
            self.system = []
            for name in TOOLS:
                (self.tools / name).symlink_to(shutil.which(name))
        self.program(self.tools / "python3", 'exec "%s" "$@"' % Path(sys.executable).as_posix())
        self.stubs = self.tmp / "stubs"
        self.stubs.mkdir()
        self.work = self.tmp / "work"
        run(self.tmp, "git", "clone", "-q", str(ROOT), str(self.work))
        shutil.copy(SCRIPT, self.work / "install.sh")
        run(self.work, "git", "add", "install.sh")
        run(self.work, "git", "commit", "-q", "-m", "test: the install.sh under test")
        self.origin = self.tmp / "origin.git"
        # main is the origin's default branch, as on GitHub, so a plain clone checks it out.
        run(self.tmp, "git", "init", "-q", "--bare", "-b", "main", str(self.origin))
        run(self.work, "git", "push", "-q", str(self.origin), "HEAD:refs/heads/main")

    @staticmethod
    def program(path, body):
        # Bytes, so Windows writes no CRLF line ends, which sh would read as part of each command.
        path.write_bytes(("#!/bin/sh\n%s\n" % body).encode())
        path.chmod(0o755)

    def stub(self, name, answer="exit 0"):
        path = self.stubs / name
        path.write_bytes((RECORDER % (name, self.calls.as_posix(), answer)).encode())
        path.chmod(0o755)

    def install(self, *args, path_extra=(), settings=None):
        env = {"HOME": str(self.home), "USERPROFILE": str(self.home), **SYSTEM_ENV,
               "PATH": os.pathsep.join([str(self.stubs), str(self.tools), *path_extra, *self.system]),
               "BASELINE_URL": self.origin.as_uri(),
               # Empty is unset to the script, so the owner's own settings never reach these runs.
               "BASELINE_HOME": "", "BASELINE_BIN": "", "XDG_CONFIG_HOME": "", "XDG_STATE_HOME": "",
               **(settings or {})}
        return run(self.tmp, SH, str(SCRIPT), *args, env=env)

    def at(self, ref="HEAD"):
        """The copy's commit as the script names it: short hash and commit date, read with git."""
        short = run(self.copy, "git", "rev-parse", "--short", ref).stdout.strip()
        day = run(self.copy, "git", "log", "-1", "--date=short", "--format=%cd", ref).stdout.strip()
        return short, day

    def recorded(self, name):
        return [c for c in self.calls.read_text().splitlines() if c.split()[0] == name]

    def test_first_run_clones_the_copy_and_links_the_command_and_the_skill(self):
        result = self.install()
        short, day = self.at()
        self.assertEqual(result.stdout,
                         "installed  copy     %s at %s (%s)\n" % (posix(self.copy), short, day)
                         + "linked     command  %s/baseline\n" % posix(self.bin)
                         + "linked     skill    %s/.claude/skills/baseline\n" % posix(self.home)
                         + "note: %s is not on your PATH; add it in your shell's startup file, then open a new shell\n" % posix(self.bin)
                         + "next: run baseline in a project's folder, or /baseline in Claude Code\n")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(run(self.copy, "git", "rev-parse", "HEAD").stdout,
                         run(self.origin, "git", "rev-parse", "main").stdout)
        helped = run(self.tmp, SH, str(self.bin / "baseline"), "help", env={"PATH": str(self.tools), **SYSTEM_ENV})
        self.assertEqual(helped.stdout.splitlines()[0], "baseline - one standard setup for personal projects")
        self.assertEqual((self.home / ".claude" / "skills" / "baseline" / "SKILL.md").read_text(),
                         (self.work / "skills" / "baseline" / "SKILL.md").read_text())
        self.assertTrue(os.access(self.copy / "hooks" / "pre-push", os.X_OK))

    def merge_on_main(self):
        (self.work / "CHANGELOG-test.txt").write_text("merged after the first install\n")
        run(self.work, "git", "add", "CHANGELOG-test.txt")
        run(self.work, "git", "commit", "-q", "-m", "feat: a merge on main")
        run(self.work, "git", "push", "-q", str(self.origin), "HEAD:refs/heads/main")

    def test_a_later_run_brings_a_merge_on_main_into_the_copy(self):
        self.install()
        was, _ = self.at()
        self.merge_on_main()

        result = self.install(path_extra=[str(self.bin)])
        short, day = self.at()
        self.assertEqual(result.stdout,
                         "updated    copy     %s at %s (%s), was %s\n" % (posix(self.copy), short, day, was)
                         + "in place   command  %s/baseline\n" % posix(self.bin)
                         + "in place   skill    %s/.claude/skills/baseline\n" % posix(self.home)
                         + "next: run baseline in a project's folder, or /baseline in Claude Code\n")
        self.assertEqual(result.returncode, 0)
        self.assertEqual((self.copy / "CHANGELOG-test.txt").read_text(), "merged after the first install\n")

    def test_an_update_stopped_after_its_fetch_is_finished_by_the_next_run(self):
        # A bug the review found: the update's fetch cut the new main off from the copy's commit, so after a failed
        # reset every later run, the daily refresh included, refused with commits of the copy's own it did not have.
        self.install()
        was, _ = self.at()
        self.merge_on_main()
        self.stub("git", 'case " $* " in *" reset "*) exit 1 ;; esac\nexec "%s" "$@"' % Path(shutil.which("git")).as_posix())
        stopped = self.install()
        self.assertEqual(stopped.stdout, "failed     copy     could not move the copy to the fetched main\n")
        (self.stubs / "git").unlink()
        result = self.install()
        short, day = self.at()
        self.assertEqual(result.stdout.splitlines()[0], "updated    copy     %s at %s (%s), was %s" % (posix(self.copy), short, day, was))
        self.assertEqual(result.returncode, 0)

    def test_a_full_clone_made_by_hand_is_updated_and_keeps_its_history(self):
        # The README's first instruction clones the project in full, then runs the script, which takes that clone as the copy.
        run(self.tmp, "git", "clone", "-q", self.origin.as_uri(), str(self.copy))
        was, _ = self.at()
        self.merge_on_main()
        result = self.install()
        short, day = self.at()
        self.assertEqual(result.stdout.splitlines()[0], "updated    copy     %s at %s (%s), was %s" % (posix(self.copy), short, day, was))
        self.assertEqual(run(self.copy, "git", "rev-parse", "--is-shallow-repository").stdout, "false\n")

    def test_a_failed_fetch_leaves_the_copy_where_it_was(self):
        self.install()
        was, _ = self.at()
        run(self.copy, "git", "remote", "set-url", "origin", (self.tmp / "missing.git").as_uri())
        result = self.install()
        self.assertEqual(result.stdout, "failed     copy     could not fetch main from origin; the copy stays at %s\n" % was)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.at()[0], was)

    def test_a_folder_that_is_not_a_git_copy_is_refused_and_left_alone(self):
        self.copy.mkdir()
        (self.copy / "note").write_text("mine\n")
        result = self.install()
        self.assertEqual(result.stdout, "refused    copy     %s exists and is not a git copy; move it away, "
                                        "then run install.sh again\n" % posix(self.copy))
        self.assertEqual(result.returncode, 1)
        self.assertEqual(sorted(p.name for p in self.copy.iterdir()), ["note"])
        self.assertEqual((self.copy / "note").read_text(), "mine\n")

    def test_a_copy_with_changed_files_is_refused_and_keeps_them(self):
        # An update resets the copy to main, which would throw away an edit made inside it.
        self.install()
        (self.copy / "README.md").write_text("my notes\n")
        result = self.install()
        self.assertEqual(result.stdout, "refused    copy     %s has changed files, which an update would discard; "
                                        "save them elsewhere and discard them, then run install.sh again\n" % posix(self.copy))
        self.assertEqual(result.returncode, 1)
        self.assertEqual((self.copy / "README.md").read_text(), "my notes\n")

    def test_a_copy_with_a_commit_of_its_own_is_refused_and_keeps_it(self):
        # A bug the review found: the update reset the copy to origin's main over a commit made inside it, and the
        # daily refresh does that with no one watching.
        self.install()
        (self.copy / "notes.txt").write_bytes(b"my notes\n")
        run(self.copy, "git", "add", "notes.txt")
        run(self.copy, "git", "commit", "-q", "-m", "docs: my notes")
        mine, _ = self.at()
        result = self.install()
        self.assertEqual(result.stdout, "refused    copy     %s has commits that are not on origin's main, which an update "
                                        "would discard; save them elsewhere and drop them, then run install.sh again\n"
                                        % posix(self.copy))
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.at()[0], mine)
        self.assertEqual((self.copy / "notes.txt").read_bytes(), b"my notes\n")

    def test_a_copy_with_no_origin_main_is_refused_since_its_own_commits_cannot_be_told(self):
        # Without origin/main the script cannot see a commit made in the copy, so it keeps the copy as it is.
        self.install()
        was, _ = self.at()
        run(self.copy, "git", "update-ref", "-d", "refs/remotes/origin/main")
        result = self.install()
        self.assertEqual(result.stdout, "refused    copy     %s has no origin/main to compare with, so an update could "
                                        "discard commits made in it; move it away, then run install.sh again\n"
                                        % posix(self.copy))
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.at()[0], was)

    def test_a_trailing_slash_on_the_copy_and_command_folders_is_read_as_the_folder(self):
        # A bug the review found: with the slash kept, the first install's lock went inside the copy's folder, so the
        # install refused itself, and the command's folder did not match the same folder on the PATH.
        result = self.install(path_extra=[str(self.bin)],
                              settings={"BASELINE_HOME": str(self.copy) + "/", "BASELINE_BIN": str(self.bin) + "/"})
        self.assertTrue((self.copy / ".git").is_dir(), result.stdout)
        short, day = self.at()
        self.assertEqual(result.stdout,
                         "installed  copy     %s at %s (%s)\n" % (posix(self.copy), short, day)
                         + "linked     command  %s/baseline\n" % posix(self.bin)
                         + "linked     skill    %s/.claude/skills/baseline\n" % posix(self.home)
                         + "next: run baseline in a project's folder, or /baseline in Claude Code\n")
        self.assertEqual(result.returncode, 0)

    def test_a_file_of_the_owners_own_where_the_command_goes_is_refused_and_left_alone(self):
        self.bin.mkdir(parents=True)
        self.program(self.bin / "baseline", "echo my own baseline")
        result = self.install(path_extra=[str(self.bin)])
        self.assertEqual(result.stdout.splitlines()[1:],
                         ["refused    command  %s/baseline exists and does not lead to the copy; remove it, "
                          "then run install.sh again" % posix(self.bin),
                          "linked     skill    %s/.claude/skills/baseline" % posix(self.home)])
        self.assertEqual(result.returncode, 1)
        self.assertEqual((self.bin / "baseline").read_bytes(), b"#!/bin/sh\necho my own baseline\n")

    @unittest.skipIf(WINDOWS, OTHER_SYSTEM)
    def test_schedule_on_macos_loads_a_launchd_job_at_sign_in_and_daily(self):
        self.stub("uname", "echo Darwin")
        self.stub("launchctl")
        result = self.install("--schedule", path_extra=[str(self.bin)])
        plist = self.home / "Library" / "LaunchAgents" / "baseline-refresh.plist"
        log = self.home / "Library" / "Logs" / "baseline-refresh.log"
        self.assertEqual(result.stdout.splitlines()[3],
                         "scheduled  refresh  at sign-in and daily by launchd, %s; log in %s" % (plist, log))
        self.assertEqual(result.returncode, 0)
        self.assertEqual(plist.read_text(), "\n".join([
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">',
            '<plist version="1.0">',
            '<dict>',
            '  <key>Label</key>',
            '  <string>baseline-refresh</string>',
            '  <key>ProgramArguments</key>',
            '  <array>',
            '    <string>/bin/sh</string>',
            '    <string>%s/install.sh</string>' % self.copy,
            '    <string>--refresh</string>',
            '  </array>',
            '  <key>EnvironmentVariables</key>',
            '  <dict>',
            '    <key>BASELINE_HOME</key>',
            '    <string>%s</string>' % self.copy,
            '    <key>PATH</key>',
            '    <string>%s:/usr/local/bin:/usr/bin:/bin</string>' % self.tools,
            '  </dict>',
            '  <key>RunAtLoad</key>',
            '  <true/>',
            '  <key>StartInterval</key>',
            '  <integer>86400</integer>',
            '  <key>StandardOutPath</key>',
            '  <string>%s</string>' % log,
            '  <key>StandardErrorPath</key>',
            '  <string>%s</string>' % log,
            '</dict>',
            '</plist>',
            '']))
        uid = os.getuid()
        self.assertEqual(self.recorded("launchctl"),
                         ["launchctl bootout gui/%d/baseline-refresh" % uid,
                          "launchctl bootstrap gui/%d %s" % (uid, plist)])

        removed = self.install("--unschedule")
        self.assertEqual(removed.stdout, "removed    refresh  the launchd job baseline-refresh\n")
        self.assertFalse(plist.exists())

    @unittest.skipIf(WINDOWS, OTHER_SYSTEM)
    def test_schedule_on_linux_enables_a_systemd_user_timer(self):
        self.stub("uname", "echo Linux")
        self.stub("systemctl")
        result = self.install("--schedule", path_extra=[str(self.bin)])
        units = self.home / ".config" / "systemd" / "user"
        self.assertEqual(result.stdout.splitlines()[3],
                         "scheduled  refresh  after sign-in and daily by the systemd user timer baseline-refresh.timer; "
                         "log in journalctl --user -u baseline-refresh")
        self.assertEqual(result.returncode, 0)
        self.assertEqual((units / "baseline-refresh.service").read_text(), "\n".join([
            "[Unit]",
            "Description=Refresh the baseline copy",
            "",
            "[Service]",
            "Type=oneshot",
            'Environment="BASELINE_HOME=%s" "PATH=%s:/usr/local/bin:/usr/bin:/bin"' % (self.copy, self.tools),
            'ExecStart=/bin/sh "%s/install.sh" --refresh' % self.copy,
            "# No network right after sign-in is common on a laptop, so a failed refresh tries again later.",
            "Restart=on-failure",
            "RestartSec=10min",
            ""]))
        self.assertEqual((units / "baseline-refresh.timer").read_text(),
                         "[Unit]\nDescription=Refresh the baseline copy daily\n\n"
                         "[Timer]\nOnStartupSec=2min\nOnUnitActiveSec=1d\n\n"
                         "[Install]\nWantedBy=timers.target\n")
        self.assertEqual(self.recorded("systemctl"), ["systemctl --user show-environment",
                                           "systemctl --user daemon-reload",
                                           "systemctl --user enable --now baseline-refresh.timer"])

        removed = self.install("--unschedule")
        self.assertEqual(removed.stdout, "removed    refresh  the systemd user timer baseline-refresh.timer\n")
        self.assertEqual(list(units.iterdir()), [])

    @unittest.skipIf(WINDOWS, OTHER_SYSTEM)
    def test_schedule_on_linux_with_no_systemd_writes_cron_entries_and_keeps_other_lines(self):
        # WSL without systemd and Linux systems without it have cron at most.
        self.stub("uname", "echo Linux")
        table = self.tmp / "crontab.txt"
        table.write_text("30 7 * * 1 /usr/bin/backup-notes\n")
        self.stub("crontab", 'if [ "$1" = -l ]; then cat "%s"; else cat >"%s"; fi' % (table, table))
        for _ in range(2):
            result = self.install("--schedule", path_extra=[str(self.bin)])
        log = self.home / ".local" / "state" / "baseline" / "refresh.log"
        self.assertEqual(result.stdout.splitlines()[3],
                         "scheduled  refresh  at start-up and daily at 12:00 by cron, while the cron service runs; "
                         "log in %s" % log)
        self.assertEqual(result.returncode, 0)
        command = "BASELINE_HOME='%s' PATH='%s:/usr/local/bin:/usr/bin:/bin' /bin/sh '%s/install.sh' --refresh >>'%s' 2>&1" % (
            self.copy, self.tools, self.copy, log)
        self.assertEqual(table.read_text(), "30 7 * * 1 /usr/bin/backup-notes\n"
                                            "0 12 * * * %s # baseline-refresh\n" % command
                                            + "@reboot %s # baseline-refresh\n" % command)

        removed = self.install("--unschedule")
        self.assertEqual(removed.stdout, "removed    refresh  the cron entries\n")
        self.assertEqual(table.read_text(), "30 7 * * 1 /usr/bin/backup-notes\n")

    @unittest.skipIf(WINDOWS, OTHER_SYSTEM)
    def test_schedule_with_no_scheduler_says_so_and_still_installs(self):
        self.stub("uname", "echo Linux")
        result = self.install("--schedule", path_extra=[str(self.bin)])
        self.assertEqual(result.stdout.splitlines()[1:],
                         ["linked     command  %s/baseline" % self.bin,
                          "linked     skill    %s/.claude/skills/baseline" % self.home,
                          "refused    refresh  found no systemd user manager and no crontab; run install.sh to update by hand"])
        self.assertEqual(result.returncode, 1)
        self.assertTrue((self.bin / "baseline").is_symlink())
