"""Rule proof-owner: one fact per project, who owns its proof, decided by one reader.

Intent source: the proof-owner rule in rules/rules.json. The profile's proof_owner names local or ci:<workflow>;
the reader answers ci only when that workflow is in the pushed commit, gives a pull request checks and runs
the project's test entry, and answers local with the reason otherwise. The push hook, check, apply and rules
11 and 14, and baseline gate, ask it.
Each expected line is typed by hand.
"""
import json

from baselinelib.workflow import (
    runs_on_default_branch,
    runs_on_pull_requests,
    workflow_triggers,
)
from tests import test_baseline as base
from tests.fixtures import ROOT, baseline, fix_lines, make, run

TEST = "python3 -m unittest discover -s tests -t ."
FILE = ".github/workflows/ci.yml"
HEAD = "name: ci\non:\n%s\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v4\n"
ON_PR = HEAD % "  pull_request:" + "      - run: " + TEST + "\n"
ON_MAIN_PUSH = HEAD % "  push:\n    branches: [main]" + "      - run: " + TEST + "\n"
ON_PR_NO_TESTS = HEAD % "  pull_request:" + "      - run: echo built\n"
ON_MAIN_PUSH_ONE_LINE = HEAD % "  push: { branches: [main] }" + "      - run: " + TEST + "\n"
ON_PUSH_MAIN_AND_DEVELOP = HEAD % "  push:\n    branches: [main, develop]" + "      - run: " + TEST + "\n"
ON_PR_INSTALL_ONLY = HEAD % "  pull_request:" + "      - run: pip install pytest\n"
ON_PR_AND_MAIN = HEAD % "  pull_request:\n  push:\n    branches:\n      - main" + "      - run: " + TEST + "\n"
CLAIM = "ci:" + FILE


class Projects(base.Sandbox):
    count = 0

    def fresh(self):
        """A docs sample with a bare origin, in a folder of its own so one test can build several."""
        Projects.count += 1
        folder = self.tmp / ("p%d" % Projects.count)
        folder.mkdir()
        work = make(folder, "docs")
        (work / "app.py").write_text("x = 1\n")
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: code")
        return work

    def project(self, claim=None, workflow=None, extra=None, commit=True):
        work = self.fresh()
        profile = {"test_command": TEST, **(extra or {})}
        if claim is not None:
            profile["proof_owner"] = claim
        (work / ".baseline").mkdir()
        (work / ".baseline" / "profile.json").write_text(json.dumps(profile))
        if workflow is not None:
            (work / FILE).parent.mkdir(parents=True)
            (work / FILE).write_text(workflow)
        if commit:
            run(work, "git", "add", "-A")
            run(work, "git", "commit", "-qm", "chore: proof")
        return work


class Reader(Projects):
    def answer(self, work, *args):
        return baseline(work, "proof-owner", *args).stdout

    def test_no_claim_is_local(self):
        self.assertEqual(self.answer(self.project()), "local the profile makes no ci claim\n")

    def test_a_ci_claim_with_no_workflow_is_local_with_the_reason(self):
        self.assertEqual(self.answer(self.project(CLAIM)),
                         "local the claimed workflow .github/workflows/ci.yml is not in the project\n")

    def test_a_workflow_that_runs_only_on_pushes_to_main_gives_a_pull_request_no_checks(self):
        self.assertEqual(self.answer(self.project(CLAIM, ON_MAIN_PUSH)),
                         "local the claimed workflow .github/workflows/ci.yml gives a pull request no checks: "
                         "it does not run on pull requests, or only on pushes to main\n")

    def test_a_workflow_that_does_not_run_the_tests_is_local(self):
        self.assertEqual(self.answer(self.project(CLAIM, ON_PR_NO_TESTS)),
                         "local the claimed workflow .github/workflows/ci.yml does not run the test entry: "
                         "python3 -m unittest discover -s tests -t .\n")

    def test_a_filter_on_the_events_own_line_or_a_narrow_push_filter_or_an_install_line_is_local(self):
        base = "local the claimed workflow .github/workflows/ci.yml gives a pull request no checks: "
        self.assertEqual(self.answer(self.project(CLAIM, ON_MAIN_PUSH_ONE_LINE)), base + "its events cannot be read\n")
        self.assertEqual(self.answer(self.project(CLAIM, ON_PUSH_MAIN_AND_DEVELOP)),
                         base + "it does not run on pull requests, or only on pushes to main\n")
        self.assertEqual(self.answer(self.project("ci:.github/workflows/ci.yml", ON_PR_INSTALL_ONLY, {"test_command": "pytest"})),
                         "local the claimed workflow .github/workflows/ci.yml does not run the test entry: pytest\n")

    def test_a_test_entry_is_run_only_by_a_command_that_is_that_entry_whole(self):
        from baselinelib.checks import runs_entry
        self.assertTrue(runs_entry("      - run: make test", "make test"))
        self.assertTrue(runs_entry("        make lint && make test -j4", "make test"))
        self.assertTrue(runs_entry("      - run: \"pytest\"", "pytest"))
        self.assertTrue(runs_entry("      - run: npm ci && npm test", "npm ci && npm test"))
        self.assertTrue(runs_entry("        cd app && cargo test --all", "cd app && cargo test"))
        self.assertFalse(runs_entry("      - run: npm ci && npm test-deps", "npm ci && npm test"))
        self.assertFalse(runs_entry("      - run: make test-deps", "make test"))
        self.assertFalse(runs_entry("      - run: pip install pytest", "pytest"))
        self.assertFalse(runs_entry("      - name: pytest", "pytest"))

    def test_the_picker_is_not_a_test_entry(self):
        work = self.project(CLAIM, HEAD % "  pull_request:" + "      - run: baseline tests\n", {"test_command": "none"})
        self.assertEqual(self.answer(work), "local the claimed workflow .github/workflows/ci.yml does not run the test entry: none\n")

    def test_a_true_claim_is_ci(self):
        self.assertEqual(self.answer(self.project(CLAIM, ON_PR)),
                         "ci .github/workflows/ci.yml runs the test entry on pull requests\n")

    def test_a_claim_that_names_no_workflow_file_is_local(self):
        self.assertEqual(self.answer(self.project("ci")), "local proof_owner must be local or ci:<workflow file>\n")
        self.assertEqual(self.answer(self.project("ci:scripts/gate", ON_PR)),
                         "local a ci claim names a workflow file under .github/workflows, not 'scripts/gate'\n")

    def test_a_workflow_in_the_working_copy_only_is_not_in_the_pushed_commit(self):
        work = self.project(CLAIM, ON_PR, commit=False)
        run(work, "git", "add", ".baseline")
        run(work, "git", "commit", "-qm", "chore: claim")
        head = run(work, "git", "rev-parse", "HEAD").stdout.strip()
        self.assertEqual(self.answer(work), "ci .github/workflows/ci.yml runs the test entry on pull requests\n")
        self.assertEqual(self.answer(work, "--commit=" + head),
                         "local the claimed workflow .github/workflows/ci.yml is not in the project\n")

    def test_each_way_of_writing_on_gives_its_events(self):
        """Intent: the approved plan keeps the workflow reader and its tests; this reader owns every form of on:."""
        manual = ("name: check\non:\n  workflow_dispatch:\n    inputs:\n      computer:\n        type: string\n"
                  "jobs:\n  verify:\n    runs-on: ubuntu-latest\n    steps:\n      - run: ./verify.sh\n")
        cases = {
            "on: workflow_dispatch # by hand\n": ["workflow_dispatch"],
            "on: [push, workflow_dispatch]\n": ["push", "workflow_dispatch"],
            "on: {workflow_dispatch: {inputs: {a: {type: string}}}, push: {}}\n": ["workflow_dispatch", "push"],
            "\"on\":\n  workflow_dispatch:\n": ["workflow_dispatch"],
            "on:\n  # nightly too\n  workflow_dispatch:\n  schedule:\n    - cron: '0 3 * * *'\njobs: {}\n":
                ["workflow_dispatch", "schedule"],
            "on:\n  - workflow_dispatch\n  - pull_request\n": ["workflow_dispatch", "pull_request"],
            "on:\n- workflow_dispatch\njobs: {}\n": ["workflow_dispatch"],
            manual: ["workflow_dispatch"],
        }
        for text, events in cases.items():
            with self.subTest(text=text):
                self.assertEqual(list(workflow_triggers(text)), events)
        for text in ("name: check\n", "on: {workflow_dispatch:\n", "on:\njobs: {}\n"):
            with self.subTest(text=text):
                self.assertIsNone(workflow_triggers(text))

    def test_manual_scheduled_and_comment_workflows_give_a_pull_request_no_checks(self):
        schedule = "name: lock\non:\n  workflow_dispatch:\n  schedule:\n    - cron: \"0 6 * * 1\"\njobs: {}\n"
        comment = "name: close\non:\n  issue_comment:\n    types: [created]\njobs: {}\n"
        for text, want in ((schedule, False), (comment, False), ("on: [merge_group, schedule]\njobs: {}\n", True),
                           ("name: build\non: [push,\n  pull_request]\njobs: {}\n", None)):
            with self.subTest(text=text):
                self.assertIs(runs_on_pull_requests(text), want)

    def test_branch_filters_decide_whether_a_pull_request_gets_checks(self):
        self.assertIs(runs_on_pull_requests(ON_PR), True)
        self.assertIs(runs_on_pull_requests(ON_MAIN_PUSH), False)
        self.assertIs(runs_on_pull_requests(HEAD % "  push:" ), True)
        self.assertIs(runs_on_pull_requests(HEAD % "  push:\n    branches: ['**']"), True)
        self.assertIs(runs_on_pull_requests(HEAD % "  push:\n    tags: ['v*']"), False)
        self.assertIs(runs_on_pull_requests(HEAD % "  pull_request:\n    branches: [release]"), False)
        self.assertIs(runs_on_pull_requests(HEAD % "  pull_request:\n    branches: [main]"), True)
        self.assertIs(runs_on_pull_requests(HEAD % "  schedule:\n    - cron: '0 3 * * *'"), False)
        self.assertIsNone(runs_on_pull_requests("name: x\non: {push: {branches: [main]}}\n"))
        self.assertIs(runs_on_pull_requests(ON_MAIN_PUSH_ONE_LINE), None)
        self.assertIs(runs_on_pull_requests(ON_PUSH_MAIN_AND_DEVELOP), False)
        self.assertIs(runs_on_pull_requests(HEAD % "  push:\n    branches: ['**', '!main']"), True)
        self.assertIs(runs_on_pull_requests(HEAD % "  push:\n    branches: ['*']"), False)
        self.assertIs(runs_on_pull_requests(HEAD % "  push:\n    branches: ['*', '*/**']"), True)
        for pattern in ("m?in", "ma+in", "[m]ain"):
            self.assertIsNone(runs_on_pull_requests(HEAD % ("  pull_request:\n    branches: ['%s']" % pattern)))
        self.assertIsNone(runs_on_pull_requests(HEAD % "  push:\n    branches-ignore: ['release-?']"))
        self.assertIs(runs_on_pull_requests(HEAD % "  push:\n    branches-ignore: [main]"), True)
        self.assertIs(runs_on_pull_requests(HEAD % "  pull_request:\n    branches: ['release/**']"), False)
        self.assertIs(runs_on_pull_requests(HEAD % "  pull_request:\n    branches: ['**', '!main', '!master']"), False)
        self.assertIsNone(runs_on_pull_requests(HEAD % "  pull_request:\n    types: [closed]"))
        self.assertIsNone(runs_on_pull_requests(HEAD % "  pull_request:\n    paths: ['src/**']"))
        self.assertIs(runs_on_pull_requests(HEAD % "  pull_request_target:"), False)
        self.assertIs(runs_on_default_branch(ON_MAIN_PUSH), True)
        self.assertIs(runs_on_default_branch(ON_PR), False)

class Check(Projects):
    def line(self, work, rule):
        return base.Apply.check_line(work, rule)

    def test_the_fact_shows_under_rule_20(self):
        self.assertEqual(self.line(self.project(), "proof-owner"),
                         "PASS     20 proof-owner      proof owner: local, the push hook asks for a gate record for the pushed tree")
        self.assertEqual(self.line(self.project(CLAIM, ON_PR), "proof-owner"),
                         "PASS     20 proof-owner      proof owner: ci, .github/workflows/ci.yml runs the test entry on pull requests")

    def test_a_ci_claim_the_files_do_not_back_is_a_gap(self):
        self.assertEqual(self.line(self.project(CLAIM), "proof-owner"),
                         "GAP      20 proof-owner      the profile claims ci proof, but the claimed workflow "
                         ".github/workflows/ci.yml is not in the project: change the claimed workflow so the claim holds, or set proof_owner to local in .baseline/profile.json; until then the push hook asks for a gate record")
        self.assertEqual(fix_lines(self.project(CLAIM), "proof-owner")[0][:4], "you:")
        self.assertEqual(self.line(self.project(CLAIM, ON_MAIN_PUSH), "proof-owner"),
                         "GAP      20 proof-owner      the profile claims ci proof, but the claimed workflow "
                         ".github/workflows/ci.yml gives a pull request no checks: it does not run on pull requests, or only on "
                         "pushes to main: change the claimed workflow so the claim holds, or set proof_owner to local in .baseline/profile.json; until then the push hook asks for a gate record")
        self.assertEqual(self.line(self.project(CLAIM, ON_PR_NO_TESTS), "proof-owner"),
                         "GAP      20 proof-owner      the profile claims ci proof, but the claimed workflow "
                         ".github/workflows/ci.yml does not run the test entry: python3 -m unittest discover -s tests -t .: change the claimed workflow so the claim holds, or set proof_owner to local in .baseline/profile.json; until then the push hook asks for a gate record")

    def test_rule_13_counts_the_main_branch_run_as_the_nightly_suite(self):
        extra = {"test_picker": "make picked", "nightly_suite": "none: the main branch run is the full suite"}
        self.assertEqual(self.line(self.project(CLAIM, ON_PR_AND_MAIN, extra), "nightly-suite"),
                         "PASS     13 nightly-suite    nightly suite: the main branch run of .github/workflows/ci.yml")
        self.assertEqual(self.line(self.project(CLAIM, ON_PR, extra), "nightly-suite"),
                         "GAP      13 nightly-suite    the test picker skips tests on each push, and .github/workflows/ci.yml does not "
                         "run on pushes to main: name the full suite in nightly_suite")
        self.assertEqual(self.line(self.project(None, None, extra), "nightly-suite"),
                         "GAP      13 nightly-suite    the test picker skips tests on each push, so the nightly suite must run the "
                         "full suite: name the full suite in nightly_suite")

    def test_rule_10_asks_a_ci_project_for_lint_only(self):
        lint = {"lint_steps": {"compile": "true"}}
        for claim, workflow, extra, want in (
                (None, None, {**lint, "test_command": ""},
                 "GAP      10 tests-lint       the profile names no test command: add test_command: the command that runs the project's tests, read from its files"),
                (None, None, lint, "PASS     10 tests-lint       the gate runs test and lint"),
                (CLAIM, ON_PR, lint, "PASS     10 tests-lint       the gate runs lint, and the project's ci runs the tests on pull requests")):
            self.assertEqual(self.line(self.project(claim, workflow, extra), "tests-lint"), want)


class ExtraTestsCheck(Projects):
    def test_extra_tests_must_be_a_list_of_commands_and_count_as_tests(self):
        line = lambda work: base.Apply.check_line(work, "tests-lint")
        lint = {"lint_steps": {"compile": "true"}}
        self.assertEqual(line(self.project(None, None, {**lint, "test_command": "", "extra_tests": ["scripts/guards.sh"]})),
                         "PASS     10 tests-lint       the gate runs test and lint")
        self.assertEqual(line(self.project(None, None, {**lint, "extra_tests": "scripts/guards.sh"})),
                         "GAP      10 tests-lint       extra_tests in .baseline/profile.json is not a list of commands, each non-empty text: make extra_tests a list of commands, each non-empty text")
        self.assertEqual(line(self.project(None, None, {**lint, "extra_tests": ["ok", ""]})),
                         "GAP      10 tests-lint       extra_tests in .baseline/profile.json is not a list of commands, each non-empty text: make extra_tests a list of commands, each non-empty text")


class GateTestEntry(Projects):
    def test_a_ci_project_runs_the_picker_and_extra_tests_never_the_whole_suite(self):
        """Intent: the approved plan's words, in a ci project the local check is lint and picked tests; the captain's extra-key choice adds the profile's extra tests."""
        from baselinelib.gate import test_commands
        from baselinelib.project import Project
        guards = {"extra_tests": ["scripts/guards.sh"]}
        for claim, workflow, extra, want in ((CLAIM, ON_PR, guards, ["scripts/guards.sh"]),
                                             (None, None, guards, [TEST, "scripts/guards.sh"]),
                                             (CLAIM, ON_PR, {**guards, "test_picker": "baseline tests"},
                                              ["baseline tests", "scripts/guards.sh"]),
                                             (CLAIM, ON_PR, None, []), (None, None, None, [TEST]),
                                             (CLAIM, ON_PR, {"test_picker": "baseline tests"}, ["baseline tests"]),
                                             (None, None, {"test_picker": "baseline tests"}, ["baseline tests"])):
            self.assertEqual(test_commands(Project(self.project(claim, workflow, extra))), want)


class HookInAScratchClone(Projects):
    """The shared hook in a clone with the shim set and no gate record: a push passes only where the reader answers ci."""

    def push(self, claim, workflow, commit_workflow=True):
        work = self.fresh()
        baseline(work, "apply")
        profile = {"test_command": TEST, **({"proof_owner": claim} if claim else {})}
        (work / ".baseline").mkdir(exist_ok=True)
        (work / ".baseline" / "profile.json").write_text(json.dumps(profile))
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: claim")
        if workflow is not None:
            (work / FILE).parent.mkdir(parents=True, exist_ok=True)
            (work / FILE).write_text(workflow)
            if commit_workflow:
                run(work, "git", "add", "-A")
                run(work, "git", "commit", "-qm", "ci: tests")
        tree = run(work, "git", "rev-parse", "HEAD^{tree}").stdout.strip()
        pushed = run(work, "git", "push", "origin", "chore/baseline-setup", env={"BASELINE_HOME": str(ROOT)})
        on_origin = "refs/heads/chore/baseline-setup" in run(work, "git", "ls-remote", "--heads", "origin").stdout
        return pushed, on_origin, tree

    GATE_LINES = ("baseline: push of 'chore/baseline-setup' to origin refused: no gate record for tree %s.\n"
                  "baseline: proof owner is local: %s\n"
                  "baseline: run the gate first: baseline gate\n")

    @staticmethod
    def baseline_lines(pushed):
        """What the hook printed, without git's own error line, which holds a temporary path."""
        return "".join(l + "\n" for l in pushed.stderr.splitlines() if l.startswith("baseline:"))

    def test_a_false_claim_is_refused_with_the_reason_and_a_true_claim_reaches_origin(self):
        absent = "the claimed workflow .github/workflows/ci.yml is not in the project"
        none = ("the claimed workflow .github/workflows/ci.yml gives a pull request no checks: "
                "it does not run on pull requests, or only on pushes to main")
        unread = ("the claimed workflow .github/workflows/ci.yml gives a pull request no checks: its events cannot be read")
        for workflow, why in ((None, absent), (ON_MAIN_PUSH, none), (ON_MAIN_PUSH_ONE_LINE, unread), (ON_PUSH_MAIN_AND_DEVELOP, none),
                              (ON_PR_NO_TESTS, "the claimed workflow .github/workflows/ci.yml does not run the test entry: " + TEST),
                              (ON_PR_INSTALL_ONLY, "the claimed workflow .github/workflows/ci.yml does not run the test entry: " + TEST)):
            pushed, on_origin, tree = self.push(CLAIM, workflow)
            self.assertNotEqual(pushed.returncode, 0, why)
            self.assertFalse(on_origin)
            self.assertEqual(self.baseline_lines(pushed), self.GATE_LINES % (tree, why))
        pushed, on_origin, _ = self.push(CLAIM, ON_PR)
        self.assertEqual((pushed.returncode, on_origin, self.baseline_lines(pushed)), (0, True, ""), pushed.stderr)

    def test_a_workflow_that_is_not_in_the_pushed_commit_does_not_back_the_claim(self):
        pushed, on_origin, tree = self.push(CLAIM, ON_PR, commit_workflow=False)
        self.assertNotEqual(pushed.returncode, 0)
        self.assertFalse(on_origin)
        self.assertEqual(self.baseline_lines(pushed),
                         self.GATE_LINES % (tree, "the claimed workflow .github/workflows/ci.yml is not in the project"))

    def test_a_local_project_is_asked_for_a_record_as_before(self):
        pushed, _, tree = self.push(None, ON_PR)
        self.assertNotEqual(pushed.returncode, 0)
        self.assertEqual(self.baseline_lines(pushed), self.GATE_LINES % (tree, "the profile makes no ci claim"))


class OwnProject(Projects):
    """Intent source: BASE-46 part pr-checks. Baseline's own profile names its checks workflow as proof owner."""

    def test_baselines_own_workflow_backs_its_own_ci_claim(self):
        self.assertEqual(baseline(ROOT, "proof-owner").stdout,
                         "ci .github/workflows/checks.yml runs the test entry on pull requests\n")
