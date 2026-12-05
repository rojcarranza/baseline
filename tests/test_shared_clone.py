"""Every task worktree of a shared clone runs the push hook once apply has run in one of them.

Intent source: issue #56. A coding tool keeps one bare clone per project and gives each task a linked worktree;
the clone starts with no hook folder, so its worktrees pushed to origin with no hook until apply ran in one.
"""
import os

from tests.fixtures import ROOT, baseline, make, run
from tests.test_baseline import Sandbox

# What `no-mistakes axi status --branch` printed for a branch with no gate run, read from a real gate;
# only the branch it names is this test's.
NO_RUNS = """schema: branch-publication.v1
scope:
  repository_id: 939f1a9d332d
  branch: inf/task-b
inventory_complete: true
creation_order: "created_at DESC, id DESC"
newest_run_id: null
run: null
runs[0]:
other_running_run_ids[0]:
"""


class SharedClone(Sandbox):
    def gate_without_runs(self):
        bin_dir = self.tmp / "gate-bin"
        bin_dir.mkdir()
        stub = bin_dir / "no-mistakes"
        stub.write_text("#!/bin/sh\ncat <<'EOT'\n%sEOT\n" % NO_RUNS)
        stub.chmod(0o755)
        return {"BASELINE_HOME": str(ROOT), "PATH": "%s:%s" % (bin_dir, os.environ["PATH"])}

    def test_one_apply_in_a_task_worktree_guards_every_worktree_of_the_shared_clone(self):
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        # The project is set up on its default branch; this setup push is not under test.
        run(work, "git", "-c", "core.hooksPath=/dev/null", "push", "-q", "origin", "chore/baseline-setup:main")
        clone = self.tmp / "shared.git"
        run(self.tmp, "git", "clone", "-q", "--bare", str(self.tmp / "docs-remote.git"), str(clone))
        first, earlier, later = self.tmp / "task-a", self.tmp / "task-b", self.tmp / "task-c"
        run(clone, "git", "worktree", "add", "-q", "-b", "inf/task-a", str(first), "main")
        run(clone, "git", "worktree", "add", "-q", "-b", "inf/task-b", str(earlier), "main")

        applied = baseline(first, "apply")
        self.assertEqual(applied.stdout.splitlines()[0], "set core.hooksPath to .githooks in this working copy; no files changed")
        self.assertEqual(run(first, "git", "log", "--format=%s", "main..inf/task-a").stdout, "")

        run(clone, "git", "worktree", "add", "-q", "-b", "inf/task-c", str(later), "main")
        for tree in (earlier, later):
            with self.subTest(worktree=tree.name):
                report = baseline(tree, "check").stdout.splitlines()
                self.assertIn("PASS      4 push-hook        .githooks/pre-push set in this working copy", report)
                self.assertIn("PASS      8 issue-first      rule in the block; branch names checked by the push hook", report)

        run(earlier, "git", "commit", "-q", "--allow-empty", "-m", "fix: b")
        pushed = run(earlier, "git", "push", "origin", "inf/task-b", env=self.gate_without_runs())
        self.assertEqual(pushed.returncode, 1)
        self.assertIn("baseline: push of 'inf/task-b' to origin refused: the newest gate run is missing.", pushed.stderr)
        self.assertEqual(run(earlier, "git", "ls-remote", "--heads", "origin", "inf/task-b").stdout, "")
