"""baseline gate: the one run a crew push makes, and the record the push hook reads.

Intent source: BASE-46 part one-gate. The gate refuses a tree with uncommitted changes, runs lint and the test
entry once on the committed tree, lists every failure, writes a record named for the checked tree in the
clone's shared git folder on a pass, appends one line a run to a log there, and turns the push hook on in a
clone that has the shim. The hook lets a branch reach origin when its tip's tree has a record.
Every expected line is typed by hand from the rule list's wording.
"""
import json
import os
import re
import subprocess
import sys
import time
import unittest
from pathlib import Path

from tests import test_baseline as base
from tests.fixtures import ROOT, baseline, clean_environ, counted, make, run, suite_runs


class Gate(base.Sandbox):
    def tree(self, work):
        return run(work, "git", "rev-parse", "HEAD^{tree}").stdout.strip()

    def common(self, work):
        return run(work, "git", "rev-parse", "--path-format=absolute", "--git-common-dir").stdout.strip()

    def log(self, work):
        return (self.common_path(work) / "baseline" / "gate.log").read_text().splitlines()

    def common_path(self, work):
        from pathlib import Path
        return Path(self.common(work))

    def push(self, work, branch="chore/baseline-setup"):
        return run(work, "git", "push", "origin", branch, env={"BASELINE_HOME": str(ROOT)})

    def on_origin(self, work, branch="chore/baseline-setup"):
        return "refs/heads/%s" % branch in run(work, "git", "ls-remote", "--heads", "origin").stdout

    def test_a_dirty_tree_is_refused_and_nothing_runs(self):
        work, counter = counted(self.tmp)
        (work / "README.md").write_text("# Notes\nedited\n")
        result = baseline(work, "gate")
        self.assertEqual((result.returncode, result.stdout), (1, (
            "gate: refused: the working copy has uncommitted changes (README.md); "
            "commit them, so the gate checks what the push carries\n")))
        self.assertEqual(suite_runs(counter), 0)
        self.assertFalse((self.common_path(work) / "baseline" / "gate-records").exists())
        self.assertRegex(self.log(work)[-1], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ tree=%s result=refused-dirty$" % self.tree(work))

    def test_a_pass_writes_a_record_for_the_tree_and_a_second_run_passes_at_once(self):
        work, counter = counted(self.tmp)
        first = baseline(work, "gate")
        self.assertEqual(first.returncode, 0, first.stdout)
        tree = self.tree(work)
        self.assertRegex(first.stdout, r"(?s)^lint   pass \(\d+\.\d s\)\ntests  pass \(\d+\.\d s\)\ngate: passed; record written for tree %s\n" % tree)
        self.assertTrue((self.common_path(work) / "baseline" / "gate-records" / tree).is_file())
        second = baseline(work, "gate")
        self.assertEqual((second.returncode, second.stdout),
                         (0, "gate: passed at once: tree %s has a record from an earlier run\n" % tree))
        self.assertEqual(suite_runs(counter), 1)
        lines = self.log(work)
        self.assertRegex(lines[-2], r"^\S+ tree=%s result=pass lint=\d+\.\ds tests=\d+\.\ds$" % tree)
        self.assertRegex(lines[-1], r"^\S+ tree=%s result=pass-recorded$" % tree)

    def set_profile(self, work, **keys):
        path = work / ".baseline" / "profile.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), **keys}))
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: profile")

    def test_extra_tests_run_beside_the_test_command_and_a_failing_one_fails_the_gate(self):
        """Intent: the captain chose a profile field for the tests only a settings file held, such as guard scripts."""
        work, counter = counted(self.tmp)
        guard = self.tmp / "guard-runs"
        self.set_profile(work, extra_tests=["echo guard >> %s" % Path(guard).as_posix(), "echo 'GUARD BROKEN'; exit 4"])
        result = baseline(work, "gate")
        self.assertEqual(result.returncode, 1)
        self.assertEqual((suite_runs(counter), suite_runs(guard)), (1, 1))
        lines = result.stdout.splitlines()
        self.assertIn("  `echo 'GUARD BROKEN'; exit 4` exited 4", lines)
        self.assertIn("  GUARD BROKEN", lines)
        self.assertEqual(lines[-2], "gate: failed: tests; no record written")

    def test_a_new_tree_runs_the_suite_again_and_an_empty_commit_keeps_the_record(self):
        work, counter = counted(self.tmp)
        baseline(work, "gate")
        run(work, "git", "commit", "-q", "--allow-empty", "-m", "chore: same tree")
        baseline(work, "gate")
        self.assertEqual(suite_runs(counter), 1)
        (work / "docs").mkdir(exist_ok=True)
        (work / "docs" / "new.md").write_text("# New\n")
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "docs: new")
        baseline(work, "gate")
        self.assertEqual(suite_runs(counter), 2)

    def test_every_failure_is_listed_in_one_report_and_no_record_is_written(self):
        work, _ = counted(self.tmp)
        profile = json.loads((work / ".baseline" / "profile.json").read_text())
        profile["lint_steps"] = {"first": "echo 'a.txt:1: bad one' >&2; exit 1"}
        profile["test_command"] = "echo 'FAILED test_one'; exit 3"
        (work / ".baseline" / "profile.json").write_text(json.dumps(profile))
        (work / "a.txt").write_text("x\n")
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: break")
        result = baseline(work, "gate")
        self.assertEqual(result.returncode, 1)
        lines = result.stdout.splitlines()
        self.assertRegex(lines[0], r"^lint   FAIL \(\d+\.\d s\)$")
        self.assertIn("  fail: step:first a.txt:1: bad one", lines)
        self.assertRegex(next(l for l in lines if l.startswith("tests")), r"^tests  FAIL \(\d+\.\d s\)$")
        self.assertIn("  `echo 'FAILED test_one'; exit 3` exited 3", lines)
        self.assertIn("  FAILED test_one", lines)
        self.assertEqual(lines[-2:], ["gate: failed: lint, tests; no record written",
                                      "next: fix each failure, commit, then run baseline gate again"])
        self.assertFalse((self.common_path(work) / "baseline" / "gate-records" / self.tree(work)).exists())
        self.assertRegex(self.log(work)[-1], r"^\S+ tree=\S+ result=fail lint=\d+\.\ds tests=\d+\.\ds$")

    def test_the_first_run_turns_the_hook_on_only_where_the_shim_is_and_the_setting_is_unset(self):
        work, _ = counted(self.tmp)
        run(work, "git", "config", "--local", "--unset", "core.hooksPath")
        first = baseline(work, "gate")
        self.assertEqual(first.stdout.splitlines()[0], "hook: set core.hooksPath to .githooks in this clone")
        self.assertEqual(run(work, "git", "config", "--get", "core.hooksPath").stdout.strip(), ".githooks")
        run(work, "git", "config", "--local", "core.hooksPath", "elsewhere")
        (work / "docs" / "x.md").write_text("x\n")
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "docs: x")
        self.assertNotIn("hook:", baseline(work, "gate").stdout)
        self.assertEqual(run(work, "git", "config", "--get", "core.hooksPath").stdout.strip(), "elsewhere")
        bare = make(self.tmp / "other", "docs") if (self.tmp / "other").mkdir() is None else None
        baseline(bare, "gate")
        self.assertEqual(run(bare, "git", "config", "--get", "core.hooksPath").stdout.strip(), "")

    def test_a_push_is_refused_with_no_record_and_accepted_with_one_after_one_suite_run(self):
        work, counter = counted(self.tmp)
        refused = self.push(work)
        self.assertEqual(refused.returncode, 1)
        self.assertEqual(
            [l for l in refused.stderr.splitlines() if l.startswith("baseline:")],
            ["baseline: push of 'chore/baseline-setup' to origin refused: no gate record for tree %s." % self.tree(work),
             "baseline: proof owner is local: the profile makes no ci claim",
             "baseline: run the gate first: baseline gate"])
        self.assertFalse(self.on_origin(work))
        self.assertEqual(baseline(work, "gate").returncode, 0)
        accepted = self.push(work)
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        self.assertTrue(self.on_origin(work))
        self.assertEqual(suite_runs(counter), 1)

    def test_a_record_made_in_one_worktree_of_a_clone_is_seen_by_its_other_worktrees(self):
        work, counter = counted(self.tmp)
        baseline(work, "gate")
        other = self.tmp / "second"
        run(work, "git", "worktree", "add", "-q", "-b", "inf/second", str(other), "chore/baseline-setup")
        pushed = run(other, "git", "push", "origin", "inf/second", env={"BASELINE_HOME": str(ROOT)})
        self.assertEqual(pushed.returncode, 0, pushed.stderr)
        self.assertEqual(suite_runs(counter), 1)

    def test_the_log_line_names_the_time_tree_result_and_seconds_per_step(self):
        work, _ = counted(self.tmp)
        baseline(work, "gate")
        self.assertEqual(len(self.log(work)), 1)
        self.assertTrue(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ tree=[0-9a-f]{40} result=pass lint=\d+\.\ds tests=\d+\.\ds",
                                     self.log(work)[0]))

    def test_a_step_that_rewrites_a_tracked_file_leaves_no_record(self):
        """Intent: review finding, a record names a tree that passed as committed, so a step that changes it fails the gate."""
        work, _ = counted(self.tmp)
        profile = json.loads((work / ".baseline" / "profile.json").read_text())
        profile["test_command"] = "echo formatted >> README.md"
        (work / ".baseline" / "profile.json").write_text(json.dumps(profile))
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: formatter")
        result = baseline(work, "gate")
        self.assertEqual(result.returncode, 1)
        self.assertIn("gate: failed: changed tracked files (README.md); no record written", result.stdout.splitlines())
        self.assertFalse((self.common_path(work) / "baseline" / "gate-records" / self.tree(work)).exists())


@unittest.skipIf(os.name == "nt", "the gate lock needs ps and process groups, so Windows takes none")
class GateLock(base.Sandbox):
    """Intent: one gate per working copy, so a new run stops the older one there, and `baseline gate --stop` stops only that copy's run."""

    tree, common, common_path, log = Gate.tree, Gate.common, Gate.common_path, Gate.log
    SLOW = "echo started >> %s; sleep %s"

    def slow_copy(self, parent, seconds="60"):
        work, _ = counted(parent)
        marker = parent / "started"
        profile = json.loads((work / ".baseline" / "profile.json").read_text())
        profile["test_command"] = self.SLOW % (marker.as_posix(), seconds)
        (work / ".baseline" / "profile.json").write_text(json.dumps(profile))
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: slow tests")
        return work, marker

    def start(self, work, *args):
        return subprocess.Popen([sys.executable, "-I", "-B", str(ROOT / "bin" / "baseline"), "gate", *args], cwd=work,  # baseline:allow-test-process: a run that must still be alive when the second command starts
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=clean_environ())  # baseline:allow-test-process: same run

    def wait_for(self, marker, lines):
        end = time.time() + 30
        while time.time() < end:
            if marker.exists() and len(marker.read_text().splitlines()) >= lines:
                return
            time.sleep(0.05)  # baseline:allow-test-sleep: polls for the test entry's first line
        self.fail("the test entry did not start")

    def test_a_new_run_stops_the_older_one_in_the_same_copy(self):
        work, marker = self.slow_copy(self.tmp)
        older = self.start(work)
        self.wait_for(marker, 1)
        newer = self.start(work)
        stdout, _ = older.communicate(timeout=30)
        self.assertEqual(older.returncode, 1)
        self.assertEqual(stdout.splitlines()[-1],
                         "gate: stopped: a newer run or baseline gate --stop ended this run; no record written")
        self.wait_for(marker, 2)
        self.assertIsNone(newer.poll())
        self.assertEqual(baseline(work, "gate", "--stop").stdout, "gate: stopped the run (pid %d) in this working copy\n" % newer.pid)
        newer.communicate(timeout=30)
        self.assertFalse((self.common_path(work) / "baseline" / "gate-records" / self.tree(work)).exists())
        self.assertIn("result=stopped", self.log(work)[0])

    def test_stop_ends_only_the_run_in_its_own_copy(self):
        work, marker = self.slow_copy(self.tmp)
        other = self.tmp / "second"
        run(work, "git", "worktree", "add", "-q", "-b", "inf/second", str(other), "chore/baseline-setup")
        first, second = self.start(work), self.start(other)
        self.wait_for(marker, 2)
        self.assertEqual(baseline(other, "gate", "--stop").returncode, 0)
        second.communicate(timeout=30)
        self.assertIsNone(first.poll())
        self.assertEqual(baseline(other, "gate", "--stop").stdout, "gate: no run in this working copy\n")
        baseline(work, "gate", "--stop")
        first.communicate(timeout=30)
        self.assertEqual((first.returncode, second.returncode), (1, 1))

    def test_stop_ends_the_tests_the_run_started(self):
        work, marker = self.slow_copy(self.tmp, "61.7")
        run_ = self.start(work)
        self.wait_for(marker, 1)
        baseline(work, "gate", "--stop")
        run_.communicate(timeout=30)
        probe = run(work, "pgrep", "-f", "sleep 61.7")
        self.assertEqual(probe.stdout.strip(), "")
