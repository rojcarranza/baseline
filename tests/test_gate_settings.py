"""Rule 3, gate settings: only a gates entry that runs the PR-Agent review is the PR-Agent entry, and only a
workflow that runs on a push or a pull request is CI.

Intent sources: the bug where apply dropped dotfiles' review-gate-tests suite as a PR-Agent entry and check asked
for it to go; issue #33, a project whose only workflow runs on workflow_dispatch got a no_ci gap; the follow-up where
projects whose only workflows run on a schedule or on an issue comment kept the same gap.
Each expected report and file is typed by hand. MANUAL, FLAKE_LOCK and COMMENT are modeled on those projects' workflows.
"""
import unittest

from baselinelib.checks import workflow_events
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
MANUAL = (
    "name: check\n"
    "# Started by hand on the computer to check.\n"
    "on:\n"
    "  workflow_dispatch:\n"
    "    inputs:\n"
    "      computer:\n"
    "        description: The computer to check\n"
    "        required: true\n"
    "        type: string\n"
    "jobs:\n"
    "  verify:\n"
    "    runs-on: ${{ inputs.computer }}\n"
    "    steps:\n"
    "      - uses: actions/checkout@v4\n"
    "      - run: ./verify.sh\n"
)
# A real project's weekly lock file update, which opens its own pull request; its on: block is copied whole.
FLAKE_LOCK = (
    "name: update-flake-lock\n\n"
    "on:\n"
    "  workflow_dispatch:\n"
    "  schedule:\n"
    "    # Mondays at 06:00 UTC\n"
    "    - cron: \"0 6 * * 1\"\n\n"
    "jobs:\n"
    "  update-flake-lock:\n"
    "    runs-on: ubuntu-latest\n"
    "    steps:\n"
    "      - uses: DeterminateSystems/update-flake-lock@v29\n"
)
# A real project's issue closer, which runs on the default branch when a comment is posted; its on: block is copied whole.
COMMENT = (
    "name: Close issues of batched changes\n\n"
    "on:\n"
    "  issue_comment:\n"
    "    types: [created]\n\n"
    "jobs:\n"
    "  close:\n"
    "    if: github.event.issue.pull_request\n"
    "    runs-on: ubuntu-latest\n"
    "    steps:\n"
    "      - run: ./close-issues.sh\n"
)
WORKFLOW_GATE = "allow_repo_commands: false\ncommands:\n  lint: \"baseline lint .\"\n" + base.AUTO_FIX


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


class CiWorkflows(base.Sandbox):
    def project(self, workflows, gate):
        work = make(self.tmp, "docs")
        for name, text in workflows.items():
            path = work / ".github" / "workflows" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        (work / ".no-mistakes.yaml").write_text(gate)
        commit_all(work)
        return work

    def test_manual_only_workflows_with_no_ci_pass_and_other_files_there_are_not_workflows(self):
        work = self.project({"check.yml": MANUAL, "README.md": "# Workflows\nEach one is started by hand.\n"},
                            "no_ci: true\n" + WORKFLOW_GATE)
        self.assertEqual(base.Apply.check_line(work, "gate-settings"), PASS_GATE)

    def test_a_workflow_that_also_runs_on_push_or_cannot_be_read_is_ci_and_is_named(self):
        # build.yml runs on push and pull_request, but its flow list spans two lines, which the reader does not read.
        build = "name: build\non: [push,\n  pull_request]\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n      - run: make test\n"
        work = self.project({"check.yml": MANUAL, "build.yml": build,
                             "ci.yml": MANUAL.replace("on:\n", "on:\n  push:\n    branches: [main]\n")},
                            "no_ci: true\n" + WORKFLOW_GATE)
        self.assertEqual(base.Apply.check_line(work, "gate-settings"), "GAP       3 gate-settings    "
                         "no_ci is true but the project has CI workflows: .github/workflows/build.yml, .github/workflows/ci.yml")

    def test_manual_only_without_no_ci_is_a_gap_that_apply_closes(self):
        work = self.project({"check.yml": MANUAL}, WORKFLOW_GATE)
        self.assertEqual(base.Apply.check_line(work, "gate-settings"),
                         "GAP       3 gate-settings    no CI workflows and no_ci: true is not declared")
        baseline(work, "apply")
        self.assertEqual((work / ".no-mistakes.yaml").read_text(), WORKFLOW_GATE + "no_ci: true\n")
        self.assertEqual(base.Apply.check_line(work, "gate-settings"), PASS_GATE)

    def test_scheduled_and_comment_workflows_are_not_ci_so_apply_declares_no_ci(self):
        work = self.project({"update-flake-lock.yml": FLAKE_LOCK, "close-batched-issues.yml": COMMENT}, WORKFLOW_GATE)
        self.assertEqual(base.Apply.check_line(work, "gate-settings"),
                         "GAP       3 gate-settings    no CI workflows and no_ci: true is not declared")
        baseline(work, "apply")
        self.assertEqual((work / ".no-mistakes.yaml").read_text(), WORKFLOW_GATE + "no_ci: true\n")
        self.assertEqual(base.Apply.check_line(work, "gate-settings"), PASS_GATE)

    def test_pull_request_target_and_merge_group_workflows_are_ci(self):
        work = self.project({"update-flake-lock.yml": FLAKE_LOCK,
                             "label.yml": COMMENT.replace("issue_comment:\n    types: [created]", "pull_request_target:"),
                             "queue.yaml": "on: [merge_group, schedule]\njobs: {}\n"},
                            "no_ci: true\n" + WORKFLOW_GATE)
        self.assertEqual(base.Apply.check_line(work, "gate-settings"), "GAP       3 gate-settings    "
                         "no_ci is true but the project has CI workflows: .github/workflows/label.yml, .github/workflows/queue.yaml")


class WorkflowEvents(unittest.TestCase):
    def test_each_way_of_writing_on_gives_its_events(self):
        cases = {
            "on: workflow_dispatch # by hand\n": ["workflow_dispatch"],
            "on: [push, workflow_dispatch]\n": ["push", "workflow_dispatch"],
            "on: {workflow_dispatch: {inputs: {a: {type: string}}}, push: {}}\n": ["workflow_dispatch", "push"],
            "\"on\":\n  workflow_dispatch:\n": ["workflow_dispatch"],
            "on:\n  # nightly too\n  workflow_dispatch:\n  schedule:\n    - cron: '0 3 * * *'\njobs: {}\n":
                ["workflow_dispatch", "schedule"],
            "on:\n  - workflow_dispatch\n  - pull_request\n": ["workflow_dispatch", "pull_request"],
            "on:\n- workflow_dispatch\njobs: {}\n": ["workflow_dispatch"],
            MANUAL: ["workflow_dispatch"],
        }
        for text, events in cases.items():
            with self.subTest(text=text):
                self.assertEqual(workflow_events(text), events)

    def test_a_workflow_whose_events_cannot_be_read_gives_none(self):
        for text in ("name: check\n", "on: {workflow_dispatch:\n", "on:\njobs: {}\n"):
            with self.subTest(text=text):
                self.assertIsNone(workflow_events(text))
