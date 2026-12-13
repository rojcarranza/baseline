"""Rule 22, proof-owner: one fact per project, who owns its proof, decided by one reader.

Intent source: the proof-owner rule in rules/rules.json. The profile's proof_owner names local or ci:<workflow>;
the reader answers ci only when that workflow is in the pushed commit, gives a pull request checks and runs
the project's test entry, and answers local with the reason otherwise. The push hook, check, apply and rules
11, 12 and 14 ask it.
Each expected line is typed by hand.
"""
import json

from baselinelib.checks import runs_on_default_branch, runs_on_pull_requests
from tests import test_baseline as base
from tests.fixtures import ROOT, baseline, make, run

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
        (work / ".no-mistakes.yaml").write_text("gates:\n  - name: picked\n    after: test\n    command: baseline tests\n")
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
        self.assertIs(runs_on_pull_requests(HEAD % "  pull_request_target:", with_target=True), True)
        self.assertIs(runs_on_default_branch(ON_MAIN_PUSH), True)
        self.assertIs(runs_on_default_branch(ON_PR), False)

    def test_rule_3_gives_a_main_only_workflow_no_ci_credit(self):
        work = self.project(None, ON_MAIN_PUSH)
        (work / ".no-mistakes.yaml").write_text('no_ci: true\ncommands:\n  lint: "baseline lint ."\n' + base.AUTO_FIX)
        self.assertEqual(base.Apply.check_line(work, "gate-settings"),
                         "PASS      3 gate-settings    .no-mistakes.yaml has commands and no PR-Agent gate entry, no_ci matches")


class Check(Projects):
    def line(self, work, rule):
        return base.Apply.check_line(work, rule)

    def test_the_fact_shows_under_rule_22(self):
        self.assertEqual(self.line(self.project(), "proof-owner"),
                         "PASS     22 proof-owner      proof owner: local, the push hook asks for a gate run on the pushed tree")
        self.assertEqual(self.line(self.project(CLAIM, ON_PR), "proof-owner"),
                         "PASS     22 proof-owner      proof owner: ci, .github/workflows/ci.yml runs the test entry on pull requests")

    def test_a_ci_claim_the_files_do_not_back_is_a_gap(self):
        self.assertEqual(self.line(self.project(CLAIM), "proof-owner"),
                         "GAP      22 proof-owner      the profile claims ci proof, but the claimed workflow "
                         ".github/workflows/ci.yml is not in the project: the push hook asks for a gate run until the claim holds")
        self.assertEqual(self.line(self.project(CLAIM, ON_MAIN_PUSH), "proof-owner"),
                         "GAP      22 proof-owner      the profile claims ci proof, but the claimed workflow "
                         ".github/workflows/ci.yml gives a pull request no checks: it does not run on pull requests, or only on "
                         "pushes to main: the push hook asks for a gate run until the claim holds")
        self.assertEqual(self.line(self.project(CLAIM, ON_PR_NO_TESTS), "proof-owner"),
                         "GAP      22 proof-owner      the profile claims ci proof, but the claimed workflow "
                         ".github/workflows/ci.yml does not run the test entry: python3 -m unittest discover -s tests -t .: "
                         "the push hook asks for a gate run until the claim holds")

    def test_rule_12_in_a_ci_project_is_lint_and_picked_tests_not_the_whole_suite(self):
        whole = self.project(CLAIM, ON_PR, {"quick_check": TEST})
        (whole / "AGENTS.md").write_text("Quick check: " + TEST + "\n")
        self.assertEqual(self.line(whole, "quick-check"),
                         "GAP      12 quick-check      the project's ci runs the tests on every pull request, so the quick check is "
                         "lint and picked tests, not the whole suite: " + TEST)
        lint = self.project(CLAIM, ON_PR, {"quick_check": "make lint"})
        (lint / "AGENTS.md").write_text("Quick check: make lint\n")
        self.assertEqual(self.line(lint, "quick-check"), "PASS     12 quick-check      quick check: make lint")
        local = self.project(None, None, {"quick_check": TEST})
        (local / "AGENTS.md").write_text("Quick check: " + TEST + "\n")
        self.assertEqual(self.line(local, "quick-check"), "PASS     12 quick-check      quick check: " + TEST)

    def test_rule_14_counts_the_main_branch_run_as_the_nightly_suite(self):
        extra = {"test_picker": "make picked", "nightly_suite": "none: the main branch run is the full suite"}
        self.assertEqual(self.line(self.project(CLAIM, ON_PR_AND_MAIN, extra), "nightly-suite"),
                         "PASS     14 nightly-suite    nightly suite: the main branch run of .github/workflows/ci.yml")
        self.assertEqual(self.line(self.project(CLAIM, ON_PR, extra), "nightly-suite"),
                         "GAP      14 nightly-suite    the test picker skips tests on each push, and .github/workflows/ci.yml does not "
                         "run on pushes to main: it must, or the nightly suite must name the full suite")
        self.assertEqual(self.line(self.project(None, None, extra), "nightly-suite"),
                         "GAP      14 nightly-suite    the test picker skips tests on each push, so the nightly suite must run the "
                         "full suite: name it")

    def test_rule_11_asks_a_ci_project_for_lint_only(self):
        extra = {"lint_steps": {"compile": "true"}}
        for claim, workflow, want in (
                (None, None, "GAP      11 tests-lint       the gate has no test command"),
                (CLAIM, ON_PR, "PASS     11 tests-lint       the gate runs lint, and the project's ci runs the tests on pull requests")):
            work = self.project(claim, workflow, extra)
            (work / ".no-mistakes.yaml").write_text('no_ci: true\ncommands:\n  lint: "baseline lint ."\n')
            self.assertEqual(self.line(work, "tests-lint"), want)


class Apply(Projects):
    def test_apply_in_a_ci_project_writes_picked_tests_and_never_the_whole_suite(self):
        picked = self.project(CLAIM, ON_PR, {"test_picker": "baseline tests"})
        baseline(picked, "apply")
        gate = (picked / ".no-mistakes.yaml").read_text()
        self.assertIn("    after: test\n    command: \"baseline tests\"\n", gate)
        self.assertNotIn(TEST, gate)
        bare = self.project(CLAIM, ON_PR)
        baseline(bare, "apply")
        self.assertNotIn("after: test", (bare / ".no-mistakes.yaml").read_text())
        self.assertNotIn(TEST, (bare / ".no-mistakes.yaml").read_text())

    def test_apply_in_a_local_project_still_writes_the_whole_suite(self):
        local = self.project()
        baseline(local, "apply")
        self.assertIn('command: "%s"' % TEST, (local / ".no-mistakes.yaml").read_text())


class HookInAScratchClone(Projects):
    """The shared hook in a clone with the shim set: a stand-in gate reports a failed run, so a push passes
    only where the reader answers ci."""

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
        env = {"BASELINE_HOME": str(ROOT), **base.Hook.gate_run(self, outcome="failed")}
        pushed = run(work, "git", "push", "origin", "chore/baseline-setup", env=env)
        on_origin = "refs/heads/chore/baseline-setup" in run(work, "git", "ls-remote", "--heads", "origin").stdout
        return pushed, on_origin

    GATE_LINES = ("baseline: push of 'chore/baseline-setup' to origin refused: the newest gate run ended failed.\n"
                  "baseline: proof owner is local: %s\n"
                  "baseline: run the gate first: git push -o no-mistakes.skip=pr,document,ci,test,intent,review,push "
                  "no-mistakes chore/baseline-setup\n")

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
            pushed, on_origin = self.push(CLAIM, workflow)
            self.assertNotEqual(pushed.returncode, 0, why)
            self.assertFalse(on_origin)
            self.assertEqual(self.baseline_lines(pushed), self.GATE_LINES % why)
        pushed, on_origin = self.push(CLAIM, ON_PR)
        self.assertEqual((pushed.returncode, on_origin, self.baseline_lines(pushed)), (0, True, ""), pushed.stderr)

    def test_a_workflow_that_is_not_in_the_pushed_commit_does_not_back_the_claim(self):
        pushed, on_origin = self.push(CLAIM, ON_PR, commit_workflow=False)
        self.assertNotEqual(pushed.returncode, 0)
        self.assertFalse(on_origin)
        self.assertEqual(self.baseline_lines(pushed), self.GATE_LINES % "the claimed workflow .github/workflows/ci.yml is not in the project")

    def test_a_local_project_is_asked_for_proof_as_before(self):
        pushed, _ = self.push(None, ON_PR)
        self.assertNotEqual(pushed.returncode, 0)
        self.assertEqual(self.baseline_lines(pushed), self.GATE_LINES % "the profile makes no ci claim")
