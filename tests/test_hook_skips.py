"""Pushes the shared pre-push hook lets through without a gate run.

Intent source: BASE-46 part small-fixes. The app pushes tmp/<words> branches only to request checks, and git runs
pre-push on a --dry-run push, which a task makes before its first edit.
"""
from tests import test_baseline as base
from tests.fixtures import ROOT, baseline, make, run


class HookSkips(base.Sandbox):
    GATED = base.Hook.GATED
    hook = base.Hook.hook
    gate_run = base.Hook.gate_run
    to_origin = base.Hook.to_origin

    def test_origin_takes_a_tmp_check_request_branch_without_a_gate_run(self):
        """Intent: BASE-46 part small-fixes. The app pushes a tmp/<words> branch only to request checks."""
        failed = self.gate_run(outcome="failed")
        result = self.to_origin(failed, ref="refs/heads/tmp/check-windows-overlay")
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual(self.to_origin(failed, ref="refs/heads/inf/check-windows-overlay").returncode, 1)

    def test_a_dry_run_push_of_a_commit_already_on_the_default_branch_is_not_refused(self):
        """Intent: BASE-46 part small-fixes. git runs pre-push on --dry-run, and a task makes one before its first edit."""
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        # The hook files are part of the setup commit, so main takes that commit first, as a merged setup does.
        run(work, "git", "push", "-q", "--no-verify", "origin", "chore/baseline-setup:main")
        run(work, "git", "checkout", "-q", "-b", "inf/first-edit")
        env = {"BASELINE_HOME": str(ROOT), **self.gate_run(outcome="failed")}
        dry = run(work, "git", "push", "--dry-run", "origin", "inf/first-edit", env=env)
        self.assertEqual(dry.returncode, 0, dry.stderr)
        run(work, "git", "commit", "-q", "--allow-empty", "-m", "fix: a")
        later = run(work, "git", "push", "--dry-run", "origin", "inf/first-edit", env=env)
        self.assertNotEqual(later.returncode, 0)
        self.assertIn("push of 'inf/first-edit' to origin refused: the newest gate run ended failed.", later.stderr)
