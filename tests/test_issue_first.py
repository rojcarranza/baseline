"""Rule issue-first, issue first and named branches, holds only where the baseline push hook runs.

Intent source: issue #23, the issue-first rule passed while no hook checked branch names.
A project's own hook is owned by the purity-armor sample's expected report after apply.
"""
from tests import test_baseline as base
from tests.fixtures import baseline, fix_lines, make, run


class IssueFirst(base.Sandbox):
    def test_hook_folder_not_set_is_a_gap_naming_it(self):
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        run(work, "git", "config", "--local", "--unset", "core.hooksPath")
        line = next(l for l in baseline(work, "check").stdout.splitlines() if " issue-first " in l)
        self.assertEqual(line, "GAP       7 issue-first      no hook checks branch names: "
                               "core.hooksPath is not .githooks in this working copy: write the .githooks/pre-push shim and set core.hooksPath to .githooks")
        self.assertEqual(fix_lines(work, "issue-first"), ["apply: write the .githooks/pre-push shim and set core.hooksPath to .githooks"])
