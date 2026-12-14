"""A public project's rule file block, and a profile that points at the project's own checks file.

Intent source: the approved plan's part rust-support, asks 3 and 4. A public project's block names nothing
private: no line pointing at ~/.baseline, and no Infisical line where the profile says the project uses no secrets;
the test rules are named by a public address or left to the project. Where a project keeps its check
commands in its own file, such as roj.toml's [checks], the profile points at it instead of holding a second copy.
Each expected text is typed by hand.
"""
import json
import sys
from unittest import mock

from baselinelib.project import Project, UsageError
from tests import test_baseline as base
from tests.fixtures import baseline, fix_lines, make, run
from tests.test_lint import commit

SECRETS = "- Secrets live in Infisical. Never commit one or put one on a command line.\n"
PRIVATE_TESTS = "- Write and fix tests by the test rules in `~/.baseline/rules/test-rules.md`.\n"
PUBLIC_TESTS = "- Write and fix tests by the test rules in https://github.com/rojcarranza/baseline/blob/main/rules/test-rules.md.\n"
ROJ_TOML = '[checks]\nformat = "cargo fmt --check"\nlint = "cargo clippy -- -D warnings"\ntest = "cargo nextest run"\n'


def agents(test, profile, files=None):
    parent = test.tmp / str(len(list(test.tmp.iterdir())))
    parent.mkdir()
    work = make(parent, "docs")
    commit(work, {".baseline/profile.json": json.dumps(profile), **(files or {})})
    baseline(work, "apply")
    return work, (work / "AGENTS.md").read_text()


class Block(base.Sandbox):
    def test_a_private_project_keeps_both_lines(self):
        _, text = agents(self, {})
        self.assertIn(SECRETS, text)
        self.assertIn(PRIVATE_TESTS, text)

    def test_a_private_project_that_uses_no_secrets_keeps_the_never_commit_a_secret_line(self):
        """Intent: the plan scopes the drop to a public project; many private profiles hold false for 'no file seen'."""
        _, text = agents(self, {"uses_secrets": False})
        self.assertIn(SECRETS, text)
        self.assertIn(PRIVATE_TESTS, text)

    def test_a_public_project_that_uses_no_secrets_has_no_infisical_line(self):
        _, text = agents(self, {"public": True, "uses_secrets": False})
        self.assertNotIn("Infisical", text)

    def test_a_project_that_uses_secrets_keeps_the_infisical_line(self):
        _, text = agents(self, {"uses_secrets": True, "public": True})
        self.assertIn(SECRETS, text)

    def test_a_public_project_names_the_test_rules_by_their_public_address_and_nothing_private(self):
        _, text = agents(self, {"public": True, "uses_secrets": False})
        self.assertIn(PUBLIC_TESTS, text)
        self.assertNotIn("~/.baseline", text)
        self.assertNotIn("Infisical", text)

    def test_a_project_can_name_its_own_test_rules_or_leave_them_to_itself(self):
        _, own = agents(self, {"public": True, "test_rules": "docs/testing.md"}, {"docs/testing.md": "Rules.\n"})
        self.assertIn("- Write and fix tests by the test rules in `docs/testing.md`.\n", own)
        _, none = agents(self, {"public": True, "test_rules": "none"})
        self.assertNotIn("test rules", none)

    def test_a_block_written_for_a_private_project_differs_once_the_profile_says_public(self):
        work, _ = agents(self, {})
        run(work, "git", "checkout", "-q", "main")
        run(work, "git", "merge", "-q", "chore/baseline-setup")
        (work / ".baseline" / "profile.json").write_text(json.dumps({"public": True}))
        self.assertEqual(base.Apply.check_line(work, "one-rule-file"),
                         "WARNING   1 one-rule-file    baseline block differs from the current rules; "
                         "starter placeholders remain in AGENTS.md: rewrite the baseline block to the current rules; replace each starter placeholder in AGENTS.md with the project's own text")
        self.assertEqual(fix_lines(work, "one-rule-file")[-1],
                         "you: replace each starter placeholder in AGENTS.md with the project's own text")

    def test_the_block_variants_name_lines_that_are_working_rules(self):
        from baselinelib.project import load_rules
        rules = load_rules()
        self.assertIn(rules["block"]["secrets_rule"], rules["working_rules"])
        self.assertIn(rules["block"]["private_test_rules"], rules["block"]["test_rules_rule"])
        self.assertIn(rules["block"]["test_rules_rule"], rules["working_rules"])


class ChecksFile(base.Sandbox):
    def project(self, profile, toml=ROJ_TOML):
        work = make(self.tmp, "rust")
        commit(work, {".baseline/profile.json": json.dumps({"checks_file": "roj.toml", **profile}), "roj.toml": toml})
        return work

    def test_the_gate_runs_the_commands_of_the_checks_file_and_the_profile_holds_none(self):
        toml = '[checks]\nlint = "echo lint ran >> ../lint-log"\ntest = "echo tests ran >> ../test-log"\n'
        work = self.project({}, toml)
        result = baseline(work, "gate")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual((work.parent / "test-log").read_text(), "tests ran\n")
        self.assertEqual((work.parent / "lint-log").read_text(), "lint ran\n")

    def test_check_reads_tests_and_linters_from_the_checks_file(self):
        work = self.project({})
        self.assertEqual(base.Apply.check_line(work, "tests-lint"), "PASS     10 tests-lint       the gate runs test and lint")
        self.assertEqual(base.Apply.check_line(work, "lint-steps"),
                         "GAP      16 lint-steps       one-sentence, test-asserts, test-sleep, test-process, ui-structure, test-retry, "
                         "step:format, step:lint not on .baseline-lint-known yet: list today's lint findings in .baseline-lint-known")

    def test_a_second_copy_of_the_commands_in_the_profile_is_refused(self):
        result = baseline(self.project({"test_command": "cargo test"}), "check")
        self.assertEqual(result.stdout, "error: roj.toml names the checks, so .baseline/profile.json must not also hold test_command: remove the copy\nnext: run baseline --help\n")
        self.assertEqual(result.returncode, 2)

    def test_old_python_gets_a_clear_error_for_a_checks_file_and_no_error_without_one(self):
        """Intent: the program promises Python 3.9, and tomllib starts at 3.11, so only checks_file needs it."""
        work = self.project({})
        with mock.patch.dict(sys.modules, {"tomllib": None}):
            with self.assertRaises(UsageError) as caught:
                Project(work).profile()
            self.assertEqual(str(caught.exception), "checks_file needs Python 3.11 or newer to read roj.toml")
            plain = self.tmp / "plain"
            plain.mkdir()
            self.assertEqual(Project(make(plain, "docs")).profile(), {})

    def test_a_missing_or_unreadable_checks_file_is_a_clear_error(self):
        work = self.project({})
        (work / "roj.toml").write_text("[checks\n")
        self.assertIn("error: roj.toml is not valid TOML", baseline(work, "check").stdout)
        (work / "roj.toml").write_text("[other]\nx = 1\n")
        self.assertEqual(baseline(work, "check").stdout, "error: roj.toml needs a [checks] table that maps each check name to its command\nnext: run baseline --help\n")
        (work / "roj.toml").unlink()
        self.assertEqual(baseline(work, "check").stdout, "error: checks_file roj.toml is not in the project\nnext: run baseline --help\n")

    def test_a_checks_file_outside_the_project_is_refused(self):
        work = make(self.tmp, "docs")
        commit(work, {".baseline/profile.json": json.dumps({"checks_file": "../roj.toml"})})
        self.assertIn("error: checks_file in .baseline/profile.json must be a file path inside the project", baseline(work, "check").stdout)
