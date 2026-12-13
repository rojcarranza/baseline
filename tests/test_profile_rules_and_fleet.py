"""Tests for the 900-line warning line, Lua counted as code, the quick-check, test-picker and nightly-suite rules, and the fleet command."""
import json
import os
import shutil
import subprocess
import sys

from tests import test_baseline as base
from tests.fixtures import ROOT, baseline, make, run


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

    def test_quick_check_is_the_gate_run_named_in_the_profile_and_in_the_rule_file(self):
        """Intent: BASE-46 part one-gate, the quick check is the same run that guards the push, baseline gate."""
        work = make(self.tmp, "go")
        baseline(work, "apply")
        self.profile(work, quick_check="make quick")
        self.assertEqual(base.Apply.check_line(work, "quick-check"),
                         "GAP      12 quick-check      the quick check is the gate run itself, so the profile names baseline gate, not make quick")
        self.profile(work, quick_check="baseline gate")
        self.assertEqual(base.Apply.check_line(work, "quick-check"), "PASS     12 quick-check      quick check: baseline gate")
        (work / "AGENTS.md").write_text((work / "AGENTS.md").read_text().replace("`baseline gate`", "the gate"))
        self.assertEqual(base.Apply.check_line(work, "quick-check"),
                         "GAP      12 quick-check      AGENTS.md does not name the quick check: baseline gate")

    def test_a_profile_value_that_is_not_text_is_a_gap(self):
        work = make(self.tmp, "go")
        self.profile(work, test_command="go test ./...", test_picker=["scripts/pick"])
        self.assertEqual(base.Apply.check_line(work, "test-picker"),
                         "GAP      13 test-picker      test_picker in .baseline/profile.json must be text")

    def test_picker_and_nightly_suite_need_a_name_or_a_stated_reason_once_tests_exist(self):
        work = make(self.tmp, "go")
        self.profile(work, test_command="go test ./...")
        self.assertEqual(base.Apply.check_line(work, "nightly-suite"),
                         "GAP      14 nightly-suite    the profile names no nightly suite: add nightly_suite to .baseline/profile.json")
        self.assertEqual(base.Apply.check_line(work, "test-picker"),
                         "GAP      13 test-picker      the profile names no test picker: add test_picker to .baseline/profile.json")
        self.profile(work, test_command="go test ./...", test_picker="none: the suite takes 3 seconds",
                     nightly_suite="scripts/nightly")
        self.assertEqual(base.Apply.check_line(work, "test-picker"), "PASS     13 test-picker      test picker: none: the suite takes 3 seconds")
        self.assertEqual(base.Apply.check_line(work, "nightly-suite"), "PASS     14 nightly-suite    nightly suite: scripts/nightly")

    def test_a_nightly_none_beside_a_real_picker_is_a_gap(self):
        work = make(self.tmp, "go")
        self.profile(work, test_command="go test ./...", quick_check="none: later", test_picker="scripts/pick",
                     nightly_suite="none: later")
        self.assertEqual(base.Apply.check_line(work, "nightly-suite"),
                         "GAP      14 nightly-suite    the test picker skips tests on each push, so the nightly suite must run the full suite: name it")

    def fleet(self, names):
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        first, second = self.tmp / "fleet-a", self.tmp / "fleet-b"
        first.mkdir()
        second.mkdir()
        shutil.copytree(work, first / "alpha")
        shutil.copytree(make(self.tmp, "go"), second / "beta")
        broken = make(self.tmp, "empty")
        (broken / ".baseline").mkdir()
        (broken / ".baseline" / "profile.json").write_text("{not json")
        shutil.copytree(broken, first / "delta")
        rules = self.tmp / "rules"
        shutil.copytree(ROOT, rules, ignore=shutil.ignore_patterns(".git", "__pycache__"))
        data = json.loads((rules / "rules" / "rules.json").read_text())
        data["fleet_projects"] = names
        (rules / "rules" / "rules.json").write_text(json.dumps(data))
        self.folders = (first, second)
        return subprocess.run([sys.executable, "-I", "-B", str(rules / "bin" / "baseline"), "fleet"], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, env={"HOME": str(self.tmp), "PATH": os.environ["PATH"],
                                                             "BASELINE_PROJECTS": os.pathsep.join(map(str, self.folders))})

    def test_fleet_searches_each_folder_and_one_broken_project_does_not_hide_the_rest(self):
        result = self.fleet(["alpha", "beta", "delta", "gamma"])
        self.assertEqual(result.stdout, (
            "WARNING  %-22s one-rule-file\n"
            "GAP      %-22s one-rule-file, gate-settings, push-hook, agent-no-push, no-secrets, size-limit, issue-first, tests-lint, quick-check, lint-steps, auto-fix-off\n"
            "ERROR    %-22s UsageError: .baseline/profile.json is not valid JSON\n"
            "MISSING  %-22s no git working copy in %s, %s\n"
            "fleet: 3 of 4 projects out of step or not found\n"
            "next: start one baseline task for each project listed as GAP or ERROR; clone each MISSING one or add its folder to BASELINE_PROJECTS\n")
            % ("alpha", "beta", "delta", "gamma", *self.folders))
        self.assertEqual(result.returncode, 1)

    def test_fleet_exits_0_when_every_project_is_in_step(self):
        result = self.fleet(["alpha"])
        self.assertEqual(result.stdout.splitlines()[-2:], ["fleet: 0 of 1 projects out of step or not found", "next: nothing to fix"])
        self.assertEqual(result.returncode, 0)
