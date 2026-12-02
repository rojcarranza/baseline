"""Tests for the shared test rules page and the rule that splits unit from integration tests.

Intent source: the approved plan's part 18 - one test rules page every rule file points to, and a unit and
integration split with a short unit time limit and a label that sends tests to the nightly suite.
"""
import json
import re

from tests import test_baseline as base
from tests.fixtures import ROOT, make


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
                         "GAP      19 test-split       the profile names no unit test command: add unit_tests to .baseline/profile.json")
        self.assertEqual(self.profile(work, unit_tests="go test -short ./...", unit_time_limit=5),
                         "GAP      19 test-split       the profile names no nightly label: add nightly_label to .baseline/profile.json")

    def test_the_unit_command_needs_a_time_limit_of_at_most_60_seconds(self):
        work = make(self.tmp, "go")
        named = {"unit_tests": "go test -short ./...", "nightly_label": "none: no test leaves the process"}
        self.assertEqual(self.profile(work, **named),
                         "GAP      19 test-split       the profile names no unit time limit: add unit_time_limit, the seconds the unit command allows a test")
        self.assertEqual(self.profile(work, unit_time_limit="5", **named),
                         "GAP      19 test-split       the profile names no unit time limit: add unit_time_limit, the seconds the unit command allows a test")
        self.assertEqual(self.profile(work, unit_time_limit=61, **named),
                         "GAP      19 test-split       the unit time limit is 61 seconds, over the 60-second most; fake the slow part or label the test integration")
        self.assertEqual(self.profile(work, unit_time_limit=60, **named),
                         "PASS     19 test-split       unit tests: go test -short ./..., 60 s a test; nightly label: none: no test leaves the process")

    def test_labeled_tests_need_a_nightly_suite_to_run_them(self):
        work = make(self.tmp, "go")
        values = {"unit_tests": "go test -short ./...", "unit_time_limit": 5, "nightly_label": "build tag nightly"}
        self.assertEqual(self.profile(work, nightly_suite="none: no scheduler yet", **values),
                         "GAP      19 test-split       labeled tests run nightly, so the nightly suite must run them: name it")
        self.assertEqual(self.profile(work, nightly_suite="scripts/nightly", **values),
                         "PASS     19 test-split       unit tests: go test -short ./..., 5 s a test; nightly label: build tag nightly")

    def test_a_project_with_no_unit_tests_says_why_and_needs_no_time_limit(self):
        work = make(self.tmp, "go")
        self.assertEqual(self.profile(work, unit_tests="none: every test starts the program", nightly_label="none: nothing leaves the computer"),
                         "PASS     19 test-split       unit tests: none: every test starts the program; nightly label: none: nothing leaves the computer")

    def test_a_project_with_no_tests_is_not_yet_asked(self):
        work = make(self.tmp, "go")
        self.assertEqual(base.Apply.check_line(work, "test-split"), "NOT YET  19 test-split       no tests yet")
