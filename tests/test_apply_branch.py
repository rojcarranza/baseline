"""Where apply commits: on the named branch it starts on, or on a new chore/baseline-setup from the default branch.

Intent source: the approved plan's part apply-current-branch. Two crew worktrees on their own task branches
each keep their own commit, while a run from the default branch or a detached head still makes chore/baseline-setup.
"""
from tests.fixtures import baseline, make, run
from tests.test_baseline import Sandbox, head


class ApplyBranch(Sandbox):
    def test_linked_worktrees_on_task_branches_each_commit_on_their_own_branch(self):
        work = make(self.tmp, "docs")
        trees = {"inf/baseline-rollout-aaaa": self.tmp / "tree-a", "inf/baseline-rollout-bbbb": self.tmp / "tree-b"}
        for branch, tree in trees.items():
            run(work, "git", "worktree", "add", "-q", "-b", branch, str(tree), "main")
        start = head(work)
        for branch, tree in trees.items():
            with self.subTest(branch=branch):
                first = baseline(tree, "apply")
                self.assertIn("committed on %s; nothing was pushed" % branch, first.stdout)
                self.assertEqual(run(tree, "git", "rev-parse", "--abbrev-ref", "HEAD").stdout.strip(), branch)
                self.assertEqual(run(tree, "git", "log", "--format=%s", "main.." + branch).stdout.splitlines(),
                                 ["chore: set up baseline"])
                second = baseline(tree, "apply")
                self.assertEqual(second.stdout.splitlines()[0], "nothing to do: every piece apply writes is already in place")
        self.assertEqual(run(work, "git", "branch", "--list", "chore/baseline-setup").stdout, "")
        self.assertEqual(head(work), start)
        self.assertNotEqual(head(trees["inf/baseline-rollout-aaaa"]), head(trees["inf/baseline-rollout-bbbb"]))

    def test_detached_head_still_commits_on_chore_baseline_setup(self):
        work = make(self.tmp, "docs")
        run(work, "git", "checkout", "-q", "--detach")
        result = baseline(work, "apply")
        self.assertIn("committed on chore/baseline-setup; nothing was pushed", result.stdout)
        self.assertEqual(run(work, "git", "rev-parse", "--abbrev-ref", "HEAD").stdout.strip(), "chore/baseline-setup")

    def test_default_branch_named_by_origin_head_still_moves_to_chore_baseline_setup(self):
        work = make(self.tmp, "docs")
        run(work, "git", "switch", "-q", "-c", "trunk")
        run(work, "git", "push", "-q", "origin", "trunk")
        run(work, "git", "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/trunk")
        result = baseline(work, "apply")
        self.assertIn("committed on chore/baseline-setup; nothing was pushed", result.stdout)
        self.assertEqual(run(work, "git", "rev-parse", "--abbrev-ref", "HEAD").stdout.strip(), "chore/baseline-setup")

    def test_existing_chore_branch_still_stops_a_run_from_the_default_branch(self):
        work = make(self.tmp, "docs")
        run(work, "git", "branch", "chore/baseline-setup")
        result = baseline(work, "apply")
        self.assertEqual(result.returncode, 2)
        self.assertIn("error: branch chore/baseline-setup already exists", result.stdout)
        self.assertEqual(run(work, "git", "rev-parse", "--abbrev-ref", "HEAD").stdout.strip(), "main")
