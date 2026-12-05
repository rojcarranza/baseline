"""Rule 3, gate settings, on dotfiles' own gate: only a gates entry that runs the PR-Agent review is the PR-Agent entry.

Intent source: the bug where apply dropped dotfiles' review-gate-tests suite as a PR-Agent entry and check asked
for it to go. Each expected report and file is typed by hand.
"""
from tests import test_baseline as base
from tests.fixtures import baseline, make, run

# Three of dotfiles' gates entries, read from its main branch on 5 December; review-gate-tests tests the review script.
DOTFILES_SUITES = (
    "  - name: hook-tests\n    after: test\n    command: python3 -m unittest discover -s home/.claude -p 'test_*.py'\n"
    "  - name: review-gate-tests\n    after: test\n"
    "    command: python3 -m unittest discover -s home/no-mistakes/review-gate -p 'test_*.py'\n"
    "  - name: keep-awake-tests\n    after: test\n"
    "    command: python3 -m unittest discover -s home/no-mistakes/keep-awake -p 'test_*.py'\n")
GATE = 'no_ci: true\ncommands:\n  lint: "baseline lint ."\n'
PASS_GATE = "PASS      3 gate-settings    .no-mistakes.yaml has commands and no PR-Agent gate entry, no_ci matches"


def commit_all(work):
    run(work, "git", "add", "-A")
    run(work, "git", "commit", "-qm", "chore: gate")


class PrAgentEntry(base.Sandbox):
    def test_a_suite_that_tests_the_review_gate_script_stays_when_the_review_entry_goes(self):
        work = make(self.tmp, "docs")
        (work / ".no-mistakes.yaml").write_text(GATE + "gates:\n" + DOTFILES_SUITES + base.Apply.PR_AGENT + base.AUTO_FIX)
        commit_all(work)
        baseline(work, "apply")
        self.assertEqual((work / ".no-mistakes.yaml").read_text(), GATE + "gates:\n" + DOTFILES_SUITES + base.AUTO_FIX)
        self.assertEqual(base.Apply.check_line(work, "gate-settings"), PASS_GATE)
        self.assertEqual(baseline(work, "apply").stdout.splitlines()[0], "nothing to do: every piece apply writes is already in place")

    def test_only_a_gates_entry_that_runs_the_review_is_a_pr_agent_entry(self):
        work = make(self.tmp, "docs")
        (work / ".no-mistakes.yaml").write_text(
            GATE + "gates:\n" + DOTFILES_SUITES
            + "test:\n  instructions: |\n    Never run review-gate.py: it sends the diff to pr-agent.\n" + base.AUTO_FIX)
        commit_all(work)
        self.assertEqual(base.Apply.check_line(work, "gate-settings"), PASS_GATE)
