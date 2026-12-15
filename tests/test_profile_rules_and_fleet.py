"""Tests for the 900-line warning line, Lua counted as code, the quick-check, test-picker and nightly-suite rules, and the fleet command."""
import json
import os
import shutil
import subprocess
import sys

from baselinelib.project import CommitProject, Project
from tests import test_baseline as base
from tests.fixtures import ROOT, SYSTEM_ENV, baseline, fix_lines, make, run


class SizeWarningLine(base.Sandbox):
    """Intent: a 900-line warning line; a file listed at setup may not grow past it."""

    def test_a_file_between_900_and_1000_lines_warns_and_passes(self):
        work = make(self.tmp, "go")
        (work / "mid.go").write_text("x\n" * 950)
        result = baseline(work, "size")
        self.assertEqual(result.stdout.splitlines()[0], "note: mid.go has 950 lines, past the 900-line warning line; split it before it reaches 1000")
        self.assertEqual(result.returncode, 0)

    def test_a_listed_file_past_the_warning_line_may_not_grow(self):
        work = make(self.tmp, "go")
        (work / "mid.go").write_text("x\n" * 950)
        run(work, "git", "add", "-A")
        (work / ".baseline-long-files").write_text("mid.go\t950\n")
        (work / "mid.go").write_text("x\n" * 960)
        result = baseline(work, "size")
        self.assertIn("fail: mid.go grew from 950 to 960 lines", result.stdout)
        self.assertEqual(result.returncode, 1)

    def test_apply_lists_files_over_the_warning_line(self):
        work = make(self.tmp, "go")
        (work / "mid.go").write_text("x\n" * 950)
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: a long file")
        baseline(work, "apply")
        self.assertIn("mid.go\t950\n", (work / ".baseline-long-files").read_text())


class LuaIsCode(base.Sandbox):
    """Intent: the owner's ask to count Lua files as code, so size-check copies that already do stop drifting from it.

    The paths follow a config project that keeps its Neovim and WezTerm settings, both written in Lua, under home/.config.
    """

    def test_the_size_check_counts_lua_files(self):
        work = make(self.tmp, "docs")
        nvim = work / "home" / ".config" / "nvim" / "lua" / "plugins" / "finder.lua"
        nvim.parent.mkdir(parents=True)
        nvim.write_text("local map = vim.keymap.set\n" + "".join(
            "map('n', '<leader>p%d', function() require('telescope.builtin').find_files() end)\n" % i for i in range(1000)))
        wezterm = work / "home" / ".config" / "wezterm" / "wezterm.lua"
        wezterm.parent.mkdir(parents=True)
        wezterm.write_text("local wezterm = require('wezterm')\nlocal config = wezterm.config_builder()\n" + "".join(
            "config.keys[#config.keys + 1] = { key = '%d', mods = 'CTRL|ALT' }\n" % (i % 10) for i in range(947)) + "return config\n")
        result = baseline(work, "size")
        self.assertEqual(result.stdout, (
            "fail: home/.config/nvim/lua/plugins/finder.lua has 1001 lines and is not on the list\n"
            "note: home/.config/wezterm/wezterm.lua has 950 lines, past the 900-line warning line; split it before it reaches 1000\n"
            "size: 2 files over 900 lines, 1 problems\n"
            "next: split the file; listed files may shrink but never grow\n"))
        self.assertEqual(result.returncode, 1)


class QuickCheckNightlyAndFleet(base.Sandbox):
    """Intent: rules for the quick check, test picker and nightly suite, and a fleet command over the owner's projects."""

    def profile(self, work, **values):
        (work / ".baseline").mkdir(exist_ok=True)
        (work / ".baseline" / "profile.json").write_text(json.dumps(values))

    def test_quick_check_is_the_gate_run_named_in_the_rule_file_only(self):
        """Intent: BASE-46 part one-gate, the quick check is the same run that guards the push, baseline gate;
        the captain chose that the quick-check rule reads the rule file alone and profiles drop the key."""
        work = make(self.tmp, "go")
        baseline(work, "apply")
        self.assertEqual(base.Apply.check_line(work, "quick-check"),
                         "PASS     11 quick-check      quick check: baseline gate, named in AGENTS.md")
        (work / "AGENTS.md").write_text((work / "AGENTS.md").read_text().replace("`baseline gate`", "the gate"))
        self.assertEqual(base.Apply.check_line(work, "quick-check"),
                         "GAP      11 quick-check      AGENTS.md does not name the quick check: baseline gate: rewrite the baseline block, which names baseline gate")
        self.assertEqual(fix_lines(work, "quick-check"), ["apply: rewrite the baseline block, which names baseline gate"])

    def test_a_profile_value_that_is_not_text_is_a_gap(self):
        work = make(self.tmp, "go")
        self.profile(work, test_command="go test ./...", test_picker=["scripts/pick"])
        self.assertEqual(base.Apply.check_line(work, "test-picker"),
                         "GAP      12 test-picker      test_picker in .baseline/profile.json is not text: make test_picker text: a command, or none: <reason>")

    def test_picker_and_nightly_suite_need_a_name_or_a_stated_reason_once_tests_exist(self):
        work = make(self.tmp, "go")
        self.profile(work, test_command="go test ./...")
        self.assertEqual(base.Apply.check_line(work, "nightly-suite"),
                         "GAP      13 nightly-suite    the profile names no nightly suite: add nightly_suite: the nightly suite's command, read from the project's files, or none: <reason>")
        self.assertEqual(base.Apply.check_line(work, "test-picker"),
                         "GAP      12 test-picker      the profile names no test picker: add test_picker: the test picker's command, read from the project's files, or none: <reason>")
        self.assertEqual(len(fix_lines(work, "test-picker")), 1)
        self.assertTrue(fix_lines(work, "test-picker")[0].startswith("profile: add test_picker"))
        self.assertTrue(fix_lines(work, "nightly-suite")[0].startswith("profile: add nightly_suite"))
        self.profile(work, test_command="go test ./...", test_picker="none: the suite takes 3 seconds",
                     nightly_suite="scripts/nightly")
        self.assertEqual(base.Apply.check_line(work, "test-picker"), "PASS     12 test-picker      test picker: none: the suite takes 3 seconds")
        self.assertEqual(base.Apply.check_line(work, "nightly-suite"), "PASS     13 nightly-suite    nightly suite: scripts/nightly")

    def test_a_nightly_none_beside_a_real_picker_is_a_gap(self):
        work = make(self.tmp, "go")
        self.profile(work, test_command="go test ./...", test_picker="scripts/pick",
                     nightly_suite="none: later")
        self.assertEqual(base.Apply.check_line(work, "nightly-suite"),
                         "GAP      13 nightly-suite    the test picker skips tests on each push, so the nightly suite must run the full suite: name the full suite in nightly_suite")
        self.assertEqual(fix_lines(work, "nightly-suite"), ["profile: name the full suite in nightly_suite"])

    def baseline_fleet(self, *args, listed=None, cwd=None):
        """Runs baseline fleet with HOME and XDG_CONFIG_HOME in the sandbox; listed is the watch list's text, written first."""
        config = self.tmp / "config"
        if listed is not None:
            (config / "baseline").mkdir(parents=True, exist_ok=True)
            (config / "baseline" / "projects").write_text(listed)
        return subprocess.run([sys.executable, "-I", "-B", str(ROOT / "bin" / "baseline"), "fleet", *args], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, cwd=cwd or self.tmp,
                              env={"HOME": str(self.tmp), "USERPROFILE": str(self.tmp), "PATH": os.environ["PATH"], **SYSTEM_ENV,
                                   "XDG_CONFIG_HOME": str(config)})

    def short(self, folder, ref="origin/main"):
        """The 7-character commit a ref names, read by git itself."""
        return run(folder, "git", "rev-parse", "--short=7", ref).stdout.strip()

    def watch_list(self):
        return (self.tmp / "config" / "baseline" / "projects").read_text()

    def projects(self):
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        run(work, "git", "push", "-q", "--no-verify", "origin", "HEAD:main")
        first, second = self.tmp / "fleet-a", self.tmp / "fleet-b"
        first.mkdir()
        second.mkdir()
        shutil.copytree(work, first / "alpha")
        shutil.copytree(make(self.tmp, "go"), second / "beta")
        broken = make(self.tmp, "empty")
        (broken / ".baseline").mkdir()
        (broken / ".baseline" / "profile.json").write_text("{not json")
        run(broken, "git", "add", "-A")
        run(broken, "git", "commit", "-qm", "chore: a broken profile")
        run(broken, "git", "push", "-q", "--no-verify", "origin", "main")
        shutil.copytree(broken, first / "delta")
        return (first / "alpha").resolve(), (second / "beta").resolve(), (first / "delta").resolve(), (first / "gamma").resolve()

    def test_fleet_checks_only_the_listed_projects_and_one_broken_project_does_not_hide_the_rest(self):
        alpha, beta, delta, gamma = self.projects()
        result = self.baseline_fleet(listed="".join("%s\n" % f for f in (alpha, beta, delta, gamma)))
        self.assertEqual(result.stdout, (
            "WARNING  alpha                  8 of 9 (88%%)   %s: one-rule-file\n"
            "GAP      beta                   2 of 10 (20%%)  %s: one-rule-file, push-hook, agent-no-push, no-secrets, issue-first, tests-lint, quick-check, lint-steps\n"
            "ERROR    delta                  UsageError: .baseline/profile.json is not valid JSON\n"
            "MISSING  gamma                  no git working copy at %s\n"
            "fleet: 3 of 4 projects out of step or not found\n"
            "next: start one baseline task for each project listed as GAP or ERROR; clone each MISSING one or take it off with baseline fleet remove <name>\n")
            % (self.short(alpha), self.short(beta), gamma))
        self.assertEqual(result.returncode, 1)

    def test_fleet_exits_0_when_every_project_is_in_step(self):
        alpha = self.projects()[0]
        result = self.baseline_fleet(listed="%s\n" % alpha)
        self.assertEqual(result.stdout.splitlines()[-2:], ["fleet: 0 of 1 projects out of step or not found", "next: nothing to fix"])
        self.assertEqual(result.returncode, 0)

    def test_an_empty_or_absent_list_says_how_to_add_a_project_and_exits_0(self):
        """Intent: BASE-93 plan, an empty or absent list says no project is listed and how to add one, exit 0."""
        expected = "no project is listed on this computer: run baseline fleet add <folder> (watch list: %s)\n" % (self.tmp / "config" / "baseline" / "projects")
        for command in ((), ("list",)):
            result = self.baseline_fleet(*command)
            self.assertEqual((result.stdout, result.returncode), (expected, 0))
        result = self.baseline_fleet(listed="# nothing yet\n\n")
        self.assertEqual((result.stdout, result.returncode), (expected, 0))

    def test_add_list_and_remove_keep_the_watch_list_for_this_computer(self):
        """Intent: the captain chooses what baseline watches and adds or removes projects as they like (BASE-93)."""
        alpha, beta = self.projects()[:2]
        added = self.baseline_fleet("add", str(alpha), str(beta))
        self.assertEqual((added.stdout, added.returncode),
                         ("added alpha %s\nadded beta %s\nfleet list: 2 projects on this computer\n" % (alpha, beta), 0))
        self.assertEqual(self.watch_list(), "~/fleet-a/alpha\n~/fleet-b/beta\n")
        again = self.baseline_fleet("add", str(alpha))
        self.assertEqual(again.stdout, "already listed: alpha %s\nfleet list: 2 projects on this computer\n" % alpha)
        self.assertEqual(self.watch_list(), "~/fleet-a/alpha\n~/fleet-b/beta\n")
        self.assertEqual(self.baseline_fleet("list").stdout,
                         "alpha                  %s\nbeta                   %s\nfleet list: 2 projects on this computer\n" % (alpha, beta))
        by_name = self.baseline_fleet("remove", "alpha")
        self.assertEqual(by_name.stdout, "removed alpha %s; the project itself is unchanged\nfleet list: 1 project on this computer\n" % alpha)
        self.assertTrue((alpha / ".git").is_dir())
        by_folder = self.baseline_fleet("remove", "fleet-b/beta/")
        self.assertEqual(by_folder.stdout, "removed beta %s; the project itself is unchanged\nfleet list: 0 projects on this computer\n" % beta)
        self.assertEqual(self.watch_list(), "")

    def test_add_keeps_comments_and_adds_the_current_folder_by_default(self):
        alpha = self.projects()[0]
        self.baseline_fleet(listed="# my main projects\n")
        added = self.baseline_fleet("add", cwd=alpha)
        self.assertEqual(added.stdout, "added alpha %s\nfleet list: 1 project on this computer\n" % alpha)
        self.assertEqual(self.watch_list(), "# my main projects\n~/fleet-a/alpha\n")
        self.baseline_fleet("remove", "alpha")
        self.assertEqual(self.watch_list(), "# my main projects\n")

    def test_add_stores_the_main_clone_for_a_subfolder_and_a_worktree(self):
        alpha = self.projects()[0]
        (alpha / "sub").mkdir()
        run(alpha, "git", "worktree", "add", "-q", str(self.tmp / "task-worktree"))
        count = "fleet list: 1 project on this computer\n"
        self.assertEqual(self.baseline_fleet("add", str(alpha / "sub")).stdout, "added alpha %s\n%s" % (alpha, count))
        self.assertEqual(self.baseline_fleet("add", str(self.tmp / "task-worktree")).stdout, "already listed: alpha %s\n%s" % (alpha, count))
        self.assertEqual(self.watch_list(), "~/fleet-a/alpha\n")

    def test_a_folder_outside_git_and_a_name_not_listed_are_refused_and_change_nothing(self):
        alpha = self.projects()[0]
        self.baseline_fleet(listed="%s\n" % alpha)
        plain = self.tmp / "plain"
        plain.mkdir()
        result = self.baseline_fleet("add", str(alpha), str(plain))
        self.assertEqual((result.stdout, result.returncode), ("error: %s is not inside a git working copy\n" % plain, 1))
        result = self.baseline_fleet("remove", "nope")
        self.assertEqual((result.stdout, result.returncode), ("error: nope is not on the watch list\n", 1))
        self.assertEqual(self.watch_list(), "%s\n" % alpha)

    def test_two_entries_with_one_name_show_their_folders_and_a_bare_name_is_refused(self):
        alpha = self.projects()[0]
        twin = self.tmp / "fleet-c" / "alpha"
        shutil.copytree(alpha, twin)
        self.baseline_fleet("add", str(alpha), str(twin))
        listing = "alpha (%s) %s\nalpha (%s) %s\nfleet list: 2 projects on this computer\n"
        self.assertEqual(self.baseline_fleet("list").stdout, listing % (alpha, alpha, twin.resolve(), twin.resolve()))
        result = self.baseline_fleet("remove", "alpha")
        self.assertEqual((result.stdout, result.returncode),
                         ("error: alpha matches 2 entries, so none is removed: %s, %s\n" % (alpha, twin.resolve()), 1))
        removed = self.baseline_fleet("remove", str(twin))
        self.assertEqual((removed.stdout, removed.returncode),
                         ("removed alpha %s; the project itself is unchanged\nfleet list: 1 project on this computer\n" % twin.resolve(), 0))
        self.assertEqual(self.watch_list(), "~/fleet-a/alpha\n")

    def test_list_marks_a_folder_that_is_gone(self):
        alpha, beta = self.projects()[:2]
        self.baseline_fleet(listed="%s\n%s\n" % (alpha, beta))
        # Renamed, not deleted: git's read-only object files make rmtree fail on Windows.
        beta.rename(self.tmp / "beta-moved")
        self.assertEqual(self.baseline_fleet("list").stdout,
                         "alpha                  %s\nbeta                   %s  MISSING\nfleet list: 2 projects on this computer\n" % (alpha, beta))


class FleetReadsTheDefaultBranch(base.Sandbox):
    """Intent: BASE-93 part read-main, the fleet check fetches each listed project and checks its default branch as origin has it,
    not the folder as it is; the rules that read the clone's own setup still read the clone."""

    def setUp(self):
        super().setUp()
        self.config = self.tmp / "config"
        self.remote = self.tmp / "docs-remote.git"
        origin = make(self.tmp, "docs")
        baseline(origin, "apply")
        run(origin, "git", "push", "-q", "--no-verify", "origin", "HEAD:main")
        self.applied = self.short(self.remote, "main")

    def short(self, folder, ref):
        return run(folder, "git", "rev-parse", "--short=7", ref).stdout.strip()

    def clone(self, name, hooks_path=True, head=True):
        """A clone made while origin's main was the applied commit, so its working copy and origin/main are both at it."""
        work = self.tmp / name
        run(self.tmp, "git", "clone", "-q", "-b", "main", str(self.remote), str(work))
        if hooks_path:
            run(work, "git", "config", "core.hooksPath", ".githooks")
        if not head:
            run(work, "git", "remote", "set-head", "origin", "-d")
        return work

    def push_big_file_to_main(self):
        """Main moves on past every clone: a code file over the 1000-line limit, which the size-limit rule fails."""
        other = self.tmp / "pusher"
        run(self.tmp, "git", "clone", "-q", "-b", "main", str(self.remote), str(other))
        (other / "big.py").write_text("x = 1\n" * 1001)
        run(other, "git", "add", "-A")
        run(other, "git", "commit", "-qm", "chore: add a big file")
        run(other, "git", "push", "-q", "--no-verify", "origin", "HEAD:main")
        return self.short(self.remote, "main")

    def fleet(self, *folders):
        (self.config / "baseline").mkdir(parents=True, exist_ok=True)
        (self.config / "baseline" / "projects").write_text("".join("%s\n" % f.resolve() for f in folders))
        return baseline(self.tmp, "fleet", env={"HOME": str(self.tmp), "USERPROFILE": str(self.tmp), "XDG_CONFIG_HOME": str(self.config)})

    def state(self, work):
        """Everything but the remote-tracking refs, which a fetch may move: local refs, HEAD, the status and the tracked files."""
        refs = [r for r in run(work, "git", "for-each-ref", "--format=%(refname) %(objectname)").stdout.splitlines()
                if not r.startswith("refs/remotes/")]
        return (refs, run(work, "git", "rev-parse", "HEAD").stdout, run(work, "git", "status", "--porcelain").stdout,
                run(work, "git", "config", "--local", "--list").stdout, sorted(p.name for p in work.iterdir()))

    def test_a_clone_that_lags_origin_is_checked_at_origins_main_and_only_remote_refs_move(self):
        lag, no_head = self.clone("lag"), self.clone("no-head", hooks_path=False, head=False)
        self.assertEqual(self.fleet(lag, no_head).stdout.splitlines()[0], "WARNING  lag                    8 of 9 (88%%)   %s: one-rule-file" % self.applied)
        main = self.push_big_file_to_main()
        before = (self.state(lag), self.state(no_head))
        result = self.fleet(lag, no_head)
        self.assertEqual(result.stdout, (
            "GAP      lag                    8 of 12 (66%%)  %(main)s: size-limit, tests-lint, lint-steps\n"
            "GAP      no-head                6 of 12 (50%%)  %(main)s: push-hook, size-limit, issue-first, tests-lint, lint-steps\n"
            "fleet: 2 of 2 projects out of step or not found\n"
            "next: start one baseline task for each project listed as GAP or ERROR; "
            "clone each MISSING one or take it off with baseline fleet remove <name>\n") % {"main": main})
        self.assertEqual(result.returncode, 1)
        self.assertEqual((self.state(lag), self.state(no_head)), before)
        self.assertEqual(self.short(lag, "origin/main"), main)
        self.assertFalse((lag / "big.py").exists())
        unset = run(no_head, "git", "symbolic-ref", "--quiet", "refs/remotes/origin/HEAD")
        self.assertEqual(unset.returncode, 1)

    def test_a_failed_fetch_checks_the_last_fetched_branch_and_says_it_was_not_fetched(self):
        lag = self.clone("lag")
        self.push_big_file_to_main()
        gone = self.tmp / "moved-remote.git"
        self.remote.rename(gone)
        result = self.fleet(lag)
        self.assertEqual(result.stdout.splitlines()[0], (
            "WARNING  lag                    8 of 9 (88%%)   %s (not fetched: '%s' does not appear to be a git repository; "
            "last fetched origin/main): one-rule-file") % (self.applied, self.remote))
        self.assertEqual(result.returncode, 0)

    def test_a_folder_with_no_origin_is_checked_as_it_is_and_says_so(self):
        work = self.tmp / "local"
        work.mkdir()
        run(work, "git", "init", "-q", "-b", "main")
        (work / "README.md").write_text("# Notes\n")
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: initial")
        (work / "big.py").write_text("x = 1\n" * 1001)
        result = self.fleet(work)
        self.assertEqual(result.stdout, (
            "GAP      local                  1 of 10 (10%)  folder as it is (no origin remote): one-rule-file, push-hook, agent-no-push, no-secrets, size-limit, "
            "issue-first, tests-lint, quick-check, lint-steps\n"
            "fleet: 1 of 1 projects out of step or not found\n"
            "next: start one baseline task for each project listed as GAP or ERROR; "
            "clone each MISSING one or take it off with baseline fleet remove <name>\n"))

    def test_ignore_rules_come_from_the_commit_not_the_folder(self):
        """Intent: the read-main scenario's adverse case, a gap main already fixed or one a task branch hides."""
        lag = self.clone("lag")
        other = self.tmp / "pusher"
        run(self.tmp, "git", "clone", "-q", "-b", "main", str(self.remote), str(other))
        (other / ".gitignore").write_text(".env\ncoverage.lcov\n")
        run(other, "git", "commit", "-qam", "chore: ignore the coverage file")
        run(other, "git", "push", "-q", "--no-verify", "origin", "HEAD:main")
        run(lag, "git", "fetch", "-q", "origin")
        (lag / ".gitignore").write_text(".env\n")
        main, folder = CommitProject(lag, "origin/main"), Project(lag)
        self.assertEqual((folder.ignores("coverage.lcov"), main.ignores("coverage.lcov")), (False, True))
        (lag / ".gitignore").write_text(".env\ncoverage.lcov\n")
        self.assertEqual((folder.ignores("coverage.lcov"), main.ignores("coverage.lcov")), (True, True))
        (lag / ".gitignore").write_text(".env\ncoverage.lcov\ndocs/new.lcov\n")
        self.assertEqual((folder.ignores("docs/new.lcov"), main.ignores("docs/new.lcov"), main.ignores("README.md")), (True, False, False))

    def test_read_bytes_gives_nothing_for_a_file_over_the_limit_or_missing_and_the_whole_file_at_it(self):
        """Intent: review of BASE-115, the gate's scan and lint skip a file over MAX_BYTES, as the default branch did, in a folder and in a commit."""
        lag = self.clone("lag")
        (lag / "big.bin").write_bytes(b"\0" * 5000)
        run(lag, "git", "add", "-A")
        run(lag, "git", "commit", "-qm", "chore: a big file")
        for project in (Project(lag), CommitProject(lag, "HEAD")):
            self.assertEqual((project.read_bytes("big.bin", 4999), len(project.read_bytes("big.bin", 5000)), project.read_bytes("nope", 10)),
                             (None, 5000, None))
