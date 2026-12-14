"""The gate's run worktrees run the shared push hook too.

Intent source: issue #50. no-mistakes points each run worktree's hooks at the gate repository's own hooks
folder, so .githooks never runs there; apply puts the shim in that folder, the hook lets only the gate's push
step push from a run worktree, and the push-hook check reports a gap while the shim is missing.
"""
from tests import test_baseline as base
from tests.fixtures import ROOT, baseline, fix_lines, make, run

SHIM = (ROOT / "templates" / "pre-push.shim").read_text()


class GateHook(base.Sandbox):
    def gated(self):
        """The docs sample with a gate where no-mistakes keeps one: a bare repository under .no-mistakes/repos."""
        work = make(self.tmp, "docs")
        self.origin = str(self.tmp / "docs-remote.git")
        self.gate = self.tmp / ".no-mistakes" / "repos" / "0123abcd.git"
        run(self.tmp, "git", "clone", "-q", "--bare", self.origin, str(self.gate))
        run(work, "git", "remote", "add", "no-mistakes", str(self.gate))
        return work

    def run_worktree(self):
        """A run worktree set up as no-mistakes sets one up: its hooks are the gate's hooks folder."""
        tree = self.tmp / "run"
        run(self.gate, "git", "worktree", "add", "-q", "-b", "fix/a", str(tree), "main")
        run(self.gate, "git", "config", "extensions.worktreeConfig", "true")
        run(tree, "git", "config", "--worktree", "core.hooksPath", str(self.gate / "hooks"))
        run(tree, "git", "commit", "-q", "--allow-empty", "-m", "fix: a")
        return tree

    def push_hook_line(self, work):
        return next(l for l in baseline(work, "check").stdout.splitlines() if " push-hook " in l)

    def test_missing_gate_hook_is_a_gap_until_apply_installs_the_shim(self):
        work = self.gated()
        baseline(work, "apply")
        (self.gate / "hooks" / "pre-push").unlink()
        self.assertEqual(self.push_hook_line(work),
                         "GAP       3 push-hook        the gate's hooks folder has no pre-push, so its run worktrees push "
                         "unguarded: install the baseline shim as the gate's pre-push, executable")
        self.assertEqual(fix_lines(work, "push-hook"), ["apply: install the baseline shim as the gate's pre-push, executable"])
        applied = baseline(work, "apply")
        # The program names the gate by its physical path, so the expected line resolves the temp folder, which
        # macOS keeps behind the /var symlink.
        self.assertIn("installed the baseline shim as the gate's pre-push: %s" % (self.gate.resolve() / "hooks" / "pre-push"),
                      applied.stdout)
        self.assertEqual((self.gate / "hooks" / "pre-push").read_text(), SHIM)
        self.assertEqual(self.push_hook_line(work),
                         "PASS      3 push-hook        .githooks/pre-push set in this working copy and in the gate's hooks folder")
        self.assertIn("nothing to do", baseline(work, "apply").stdout)

    def test_a_gate_pre_push_baseline_did_not_write_is_never_replaced(self):
        work = self.gated()
        own = "#!/bin/sh\n# the project's own gate guard\nexit 0\n"
        (self.gate / "hooks" / "pre-push").write_text(own)
        result = baseline(work, "apply")
        self.assertIn("needs you: the gate's hooks folder holds its own pre-push", result.stdout)
        self.assertEqual((self.gate / "hooks" / "pre-push").read_text(), own)
        self.assertEqual(self.push_hook_line(work),
                         "GAP       3 push-hook        the gate's hooks folder holds a pre-push that is not the baseline shim: read the gate's own pre-push, then replace it with templates/pre-push.shim; apply never overwrites it")

    def test_only_the_gates_push_step_pushes_from_a_run_worktree(self):
        work = self.gated()
        baseline(work, "apply")
        tree = self.run_worktree()
        run(self.gate, "git", "remote", "set-url", "origin", self.origin)
        env = {"BASELINE_HOME": str(ROOT)}
        named = run(tree, "git", "push", "origin", "fix/a", env=env)
        self.assertNotEqual(named.returncode, 0)
        self.assertIn("baseline: push to 'origin' refused from a no-mistakes run worktree", named.stderr)
        agent = run(tree, "git", "push", self.origin, "fix/a", env={**env, "NO_MISTAKES_GATE": "1"})
        self.assertNotEqual(agent.returncode, 0)
        self.assertIn("refused from a no-mistakes gate agent", agent.stderr)
        self.assertEqual(run(work, "git", "ls-remote", "--heads", "origin").stdout.split()[1:], ["refs/heads/main"])
        # The push step pushes to the project's URL, never a named remote, with hooks on.
        step = run(tree, "git", "push", self.origin, "fix/a", env=env)
        self.assertEqual(step.returncode, 0, step.stderr)
        self.assertIn("refs/heads/fix/a", run(work, "git", "ls-remote", "--heads", "origin").stdout)

    def test_a_gate_agent_is_refused_even_toward_the_gate(self):
        work = self.gated()
        baseline(work, "apply")
        pushed = run(work, "git", "push", "no-mistakes", "chore/baseline-setup",
                     env={"BASELINE_HOME": str(ROOT), "NO_MISTAKES_GATE": "1"})
        self.assertNotEqual(pushed.returncode, 0)
        self.assertIn("baseline: push to 'no-mistakes' refused from a no-mistakes gate agent", pushed.stderr)
