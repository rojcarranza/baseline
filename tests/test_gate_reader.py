"""The push-hook rule reads the gate's runs the way the hook does, and shows a gap where the hook could not.

Intent source: issue #64. The hook reads the gate's runs with `no-mistakes axi status` and refuses every push to
origin when that fails. In a shared clone whose no-mistakes remote named a gate set up from another clone, it
answered that the repository is not initialized, yet the push-hook rule passed.
"""
import shutil

from tests.fixtures import NO_RUNS, NOT_INITIALIZED, baseline, gate_reader, make, run
from tests.test_baseline import Sandbox

UNKNOWN = (("GAP       4 push-hook        no-mistakes does not know this working copy, so the push hook cannot read "
            "its gate runs and refuses every push to origin: run no-mistakes init, then baseline apply ."),
           "next: run no-mistakes init, then baseline apply . to write the missing pieces")


def push_hook_and_next(tree, env=None):
    lines = baseline(tree, "check", env=env).stdout.splitlines()
    return next(l for l in lines if " push-hook " in l), lines[-1]


class GateReader(Sandbox):
    def test_a_clone_no_mistakes_does_not_know_shows_a_gap_until_init_and_apply(self):
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        # The project is set up on its default branch; this setup push is not under test.
        run(work, "git", "-c", "core.hooksPath=/dev/null", "push", "-q", "origin", "chore/baseline-setup:main")
        origin = str(self.tmp / "docs-remote.git")
        # A gate where no-mistakes keeps one, set up from the first clone.
        first_gate = self.tmp / ".no-mistakes" / "repos" / "0123abcd.git"
        run(self.tmp, "git", "clone", "-q", "--bare", origin, str(first_gate))
        clone, task = self.tmp / "shared.git", self.tmp / "task-a"
        run(self.tmp, "git", "clone", "-q", "--bare", origin, str(clone))
        run(clone, "git", "remote", "add", "no-mistakes", str(first_gate))
        run(clone, "git", "worktree", "add", "-q", "-b", "inf/task-a", str(task), "main")
        unknown = {"PATH": gate_reader(self.tmp / "unknown-gate", NOT_INITIALIZED, 1)}

        # Named before the hook folder this clone lacks, so init comes before apply.
        self.assertEqual(push_hook_and_next(task, unknown), UNKNOWN)
        baseline(task, "apply", env=unknown)
        self.assertEqual(push_hook_and_next(task, unknown), UNKNOWN)

        # What no-mistakes init does here: a gate of the clone's own, the remote pointed at it, and a status that reads.
        own_gate = self.tmp / ".no-mistakes" / "repos" / "4567cdef.git"
        run(self.tmp, "git", "clone", "-q", "--bare", origin, str(own_gate))
        run(clone, "git", "remote", "set-url", "no-mistakes", str(own_gate))
        known = {"PATH": gate_reader(self.tmp / "own-gate", NO_RUNS)}
        baseline(task, "apply", env=known)
        self.assertEqual(push_hook_and_next(task, known), (
            "PASS      4 push-hook        .githooks/pre-push set in this working copy and in the gate's hooks folder",
            "next: nothing to fix"))

    def test_a_computer_without_no_mistakes_shows_a_gap(self):
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        folder = self.tmp / "no-gate-program"
        folder.mkdir()
        for tool in ("git", "python3"):
            (folder / tool).symlink_to(shutil.which(tool))
        self.assertEqual(push_hook_and_next(work, {"PATH": str(folder)})[0],
                         "GAP       4 push-hook        the push hook cannot read the gate's runs here, so it refuses every "
                         "push to origin; no-mistakes axi status could not run (FileNotFoundError)")
