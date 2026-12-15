"""Tests for the shared test rules page and the rule that splits unit from integration tests.

Intent source: the approved plan's part 18 - one test rules page every rule file points to, and a unit and
integration split with a short unit time limit and a label that sends tests to the nightly suite.
"""
import json
import re

from tests import test_baseline as base
from tests.fixtures import ROOT, baseline, fix_lines, make
from tests.test_lint import set_up


class TestRulesPage(base.Sandbox):
    def test_the_working_rule_points_to_a_page_this_project_ships(self):
        work = make(self.tmp, "docs")
        base.baseline(work, "apply")
        pointers = re.findall(r"`~/\.baseline/([^`]+)`", (work / "AGENTS.md").read_text())
        self.assertEqual(pointers, ["rules/test-rules.md"])
        self.assertTrue((ROOT / pointers[0]).is_file())


class TestSplit(base.Sandbox):
    def profile(self, work, **values):
        (work / ".baseline").mkdir(exist_ok=True)
        (work / ".baseline" / "profile.json").write_text(json.dumps({"test_command": "go test ./...", **values}))
        return base.Apply.check_line(work, "test-split")

    def test_a_project_with_tests_must_name_its_unit_command_and_nightly_label(self):
        work = make(self.tmp, "go")
        self.assertEqual(self.profile(work),
                         "GAP      18 test-split       the profile names no unit test command; the profile names no nightly label: add unit_tests: the unit test command, or none: <reason>; add nightly_label: the nightly label, or none: <reason>")
        self.assertEqual(self.profile(work, unit_tests="go test -short ./...", unit_time_limit=5),
                         "GAP      18 test-split       the profile names no nightly label: add nightly_label: the nightly label, or none: <reason>")

    def test_the_unit_command_needs_a_time_limit_of_at_most_60_seconds(self):
        work = make(self.tmp, "go")
        named = {"unit_tests": "go test -short ./...", "nightly_label": "none: no test leaves the process"}
        self.assertEqual(self.profile(work, **named),
                         "GAP      18 test-split       the profile names no unit time limit: add unit_time_limit: the seconds the unit command allows a test")
        self.assertEqual(self.profile(work, unit_time_limit="5", **named),
                         "GAP      18 test-split       the profile names no unit time limit: add unit_time_limit: the seconds the unit command allows a test")
        self.assertEqual(self.profile(work, unit_time_limit=61, **named),
                         "GAP      18 test-split       the unit time limit is 61 seconds, over the 60-second most: fake the slow part of each slow unit test, or label it integration")
        self.assertEqual(fix_lines(work, "test-split"), ["you: fake the slow part of each slow unit test, or label it integration"])
        self.assertEqual(self.profile(work, unit_time_limit=60, **named),
                         "PASS     18 test-split       unit tests: go test -short ./..., 60 s a test; nightly label: none: no test leaves the process")

    def test_labeled_tests_need_a_nightly_suite_to_run_them(self):
        work = make(self.tmp, "go")
        values = {"unit_tests": "go test -short ./...", "unit_time_limit": 5, "nightly_label": "build tag nightly"}
        self.assertEqual(self.profile(work, nightly_suite="none: no scheduler yet", **values),
                         "GAP      18 test-split       labeled tests run nightly, so the nightly suite must run them: name the suite that runs the labeled tests in nightly_suite")
        self.assertEqual(fix_lines(work, "test-split"), ["profile: name the suite that runs the labeled tests in nightly_suite"])
        self.assertEqual(self.profile(work, nightly_suite="scripts/nightly", **values),
                         "PASS     18 test-split       unit tests: go test -short ./..., 5 s a test; nightly label: build tag nightly")

    def test_a_project_with_no_unit_tests_says_why_and_needs_no_time_limit(self):
        work = make(self.tmp, "go")
        self.assertEqual(self.profile(work, unit_tests="none: every test starts the program", nightly_label="none: nothing leaves the computer"),
                         "PASS     18 test-split       unit tests: none: every test starts the program; nightly label: none: nothing leaves the computer")

    def test_a_project_with_no_tests_is_not_yet_asked(self):
        work = make(self.tmp, "go")
        self.assertEqual(base.Apply.check_line(work, "test-split"), "NOT YET  18 test-split       no tests yet")


RETRY_FILES = {
    "tests/test_api.py": "import pytest\n\n@pytest.mark.flaky(reruns=2)\ndef test_fetch():\n"  # baseline:allow-test-retry: sample text
                         "    retries = 3\n    assert retries == 3\n",
    "playwright.config.ts": "export default {\n  retries: process.env.CI ? 2 : 0,\n};\n",
    "vitest.config.ts": "export default { test: { retry: 0 } };\n",
}


class NoRetries(base.Sandbox):
    """Intent: part 18 - lint refuses test retry settings; unlike other findings, none is listed at setup."""

    def test_a_retry_setting_present_at_setup_still_fails_and_is_never_listed(self):
        work = set_up(self, RETRY_FILES)
        listed = (work / ".baseline-lint-known").read_text().splitlines()
        self.assertEqual([l for l in listed if l.startswith("test-retry")], ["test-retry"])
        result = baseline(work, "lint")
        self.assertEqual(result.stdout.splitlines(), [
            "fail: test-retry playwright.config.ts:2 retries: process.env.CI ? 2 : 0,",
            "fail: test-retry tests/test_api.py:3 @pytest.mark.flaky(reruns=2)",  # baseline:allow-test-retry: sample text
            "fail: test-retry playwright.config.ts has 1 test retry settings; fix the test where the fault is, never retry it",
            "fail: test-retry tests/test_api.py has 1 test retry settings; fix the test where the fault is, never retry it",
            "lint: 0 steps and 6 searches run, size and scan included, 2 failures",
            ("next: fix each failure; baseline lint --fix splits doc lines with more than one sentence; "
             "a line that must stay takes the marker baseline:allow-<check>")])
        self.assertEqual(result.returncode, 1)

    def test_a_line_the_owner_marks_passes(self):
        work = set_up(self, {"tests/test_api.py": "import pytest\n\n@pytest.mark.flaky  # baseline:allow-test-retry\n"
                                                  "def test_fetch():\n    assert True\n"})
        self.assertEqual(baseline(work, "lint").returncode, 0)
