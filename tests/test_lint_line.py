"""apply keeps a gate lint segment that already runs baseline lint as written.

Intent source: the bug where apply, run in a clone of baseline, rewrote its gate's lint from
`PATH="$PWD/bin:$PATH" baseline lint .` to `baseline lint .`, so the gate would lint baseline's branches with
whichever baseline program came first on its PATH instead of the branch's own.
The expected file is typed by hand.
"""
from tests.fixtures import baseline, make, run
from tests.test_baseline import Sandbox

# baseline's own gate settings, read from its main branch on 5 December.
BASELINE_GATE = (
    "# Gate settings, read from the default branch. Project commands stay off.\n"
    "no_ci: true\n"
    "allow_repo_commands: false\n"
    "commands:\n"
    "  lint: \"PATH=\\\"$PWD/bin:$PATH\\\" baseline lint .\"\n"
    "auto_fix:\n"
    "  rebase: 0\n"
    "  lint: 0\n"
    "  test: 0\n"
    "  document: 0\n"
    "  ci: 0\n"
    "  review: 0\n"
    "gates:\n"
    "  # commands.test is read only by the no-mistakes test step; a gates entry after it runs under baseline gate too.\n"
    "  - name: tests\n"
    "    after: test\n"
    "    command: \"scripts/gate\"\n"
)


class LintLine(Sandbox):
    def test_a_segment_that_already_runs_baseline_lint_keeps_its_path_prefix(self):
        work = make(self.tmp, "docs")
        (work / ".no-mistakes.yaml").write_text(BASELINE_GATE)
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: gate")
        baseline(work, "apply")
        self.assertEqual((work / ".no-mistakes.yaml").read_text(), BASELINE_GATE)
