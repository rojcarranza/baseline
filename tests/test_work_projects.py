"""Work projects: a sample Maven project on Bitbucket, Bamboo and Jira, run through the real program and real git.

Intent source: the approved BASE-66 part work-projects and the owner's words: "i need to disable automatic pull request
and auto commits as I need to review the codes carefully before committing the changes to the feature branch."
Expected reports live in tests/expected and were reviewed by hand against the work rule list, never produced by the test.
"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from baselinelib import block, coverage, doctor
from baselinelib.project import Project, load_rules
from tests.fixtures import ROOT, baseline, fix_lines, run

EXPECTED = Path(__file__).resolve().parent / "expected"
BRANCH = "feature/PROJ-123-baseline-setup"
POM = ('<project xmlns="http://maven.apache.org/POM/4.0.0">\n  <modelVersion>4.0.0</modelVersion>\n'
       '  <groupId>example.invalid</groupId>\n  <artifactId>totals</artifactId>\n  <version>1.0.0</version>\n</project>\n')
PROFILE = {
    "work": True,
    "languages": ["java"],
    "secret_store": "the team's vault",
    "branch_prefixes": ["feature", "bugfix"],
    # Maven is not installed where the tests run, so each command is a program every system has that ends with the
    # name of the real command, which is what the lint-step reader looks for.
    "test_command": "true mvn -B -q verify",
    "lint_steps": {"checkstyle": "true mvn -B -q checkstyle:check"},
    "test_picker": "none: the whole suite takes seconds",
    "nightly_suite": "none: the team's Bamboo plan runs it",
    "unit_tests": "none: every test is a unit test",
    "nightly_label": "none: no integration tests yet",
    "coverage_file": "none: Maven's JaCoCo plugin is not set up yet",
}
FILES = {
    "pom.xml": POM,
    "src/main/java/example/Totals.java": "package example;\n\npublic class Totals {\n    public int add(int a, int b) {\n        return a + b;\n    }\n}\n",
    "src/test/java/example/TotalsTest.java": "package example;\n\npublic class TotalsTest {\n}\n",
    ".baseline/profile.json": json.dumps(PROFILE, indent=2) + "\n",
}


class WorkSandbox(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.tmp = Path(self._dir.name)
        self.copilot = self.tmp / "copilot-home"
        # The hook shims run the program in BASELINE_HOME, which here is this checkout.
        self.env = {"COPILOT_HOME": str(self.copilot), "BASELINE_HOME": str(ROOT)}

    def make(self, files=None, profile=None, branch=BRANCH):
        """A Maven work project whose Bitbucket stand-in is a bare repository that already holds main."""
        remote, work = self.tmp / "remote.git", self.tmp / "totals"
        run(self.tmp, "git", "init", "-q", "--bare", str(remote))
        work.mkdir()
        run(work, "git", "init", "-q", "-b", "main")
        files = dict(FILES if files is None else files)
        if profile is not None:
            files[".baseline/profile.json"] = json.dumps(profile, indent=2) + "\n"
        for rel, text in files.items():
            (work / rel).parent.mkdir(parents=True, exist_ok=True)
            (work / rel).write_bytes(text.encode())
        run(work, "git", "remote", "add", "origin", str(remote))
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "PROJ-1 - First commit")
        run(work, "git", "push", "-q", "origin", "main")
        if branch:
            run(work, "git", "switch", "-q", "-c", branch)
        return work

    def baseline(self, work, *args):
        return baseline(work, *args, env=self.env)

    def head(self, work):
        return run(work, "git", "rev-parse", "HEAD").stdout.strip()

    def status(self, work):
        return run(work, "git", "status", "--porcelain", "--untracked-files=all").stdout.splitlines()


class WorkReports(WorkSandbox):
    def test_compliance_prints_the_exact_report_before_and_after_apply(self):
        """Intent: the compliance plan's report says who acts for each fix and counts an off rule in no figure; AGENTS.md
        says a test states the exact report it expects. Both files are typed by hand from the work rule list."""
        work = self.make()
        before = self.baseline(work, "compliance")
        self.assertEqual(before.stdout, (EXPECTED / "maven-work.compliance.txt").read_text())
        self.assertEqual(before.returncode, 1)
        self.baseline(work, "apply")
        self.baseline(work, "guard", "--write")
        after = self.baseline(work, "compliance")
        self.assertEqual(after.stdout, (EXPECTED / "maven-work.after.compliance.txt").read_text())
        self.assertEqual(after.returncode, 0)

    def test_the_sample_prints_its_exact_report_before_apply(self):
        work = self.make()
        result = self.baseline(work, "check")
        self.assertEqual(result.stdout, (EXPECTED / "maven-work.check.txt").read_text())
        self.assertEqual(result.returncode, 1)

    def test_apply_writes_without_staging_or_committing_and_the_report_is_exact_after(self):
        work = self.make()
        before = self.head(work)
        applied = self.baseline(work, "apply")
        self.assertEqual(self.head(work), before)
        self.assertEqual(run(work, "git", "diff", "--cached", "--name-only").stdout, "")
        self.assertIn("nothing was staged or committed: review the changes on %s first" % BRANCH, applied.stdout)
        self.assertIn('git commit -m "PROJ-123 - Set up baseline"', applied.stdout)
        # Unrelated work in progress must not be staged: the command names apply's own pieces, never -A.
        self.assertNotIn("git add -A", applied.stdout)
        # The sample's profile is already committed, so only the pieces apply wrote are left to add.
        self.assertIn("git add -- .baseline-lint-known .baseline-long-files .gitattributes .githooks/commit-msg "
                      ".githooks/pre-push .gitignore AGENTS.md &&", applied.stdout)
        self.assertEqual(sorted(l[3:] for l in self.status(work)),
                         sorted([".baseline-lint-known", ".baseline-long-files", ".gitattributes", ".githooks/commit-msg",
                                 ".githooks/pre-push", ".gitignore", "AGENTS.md"]))
        self.assertFalse((work / "CLAUDE.md").exists())
        self.assertFalse((work / ".claude").exists())
        # The guard is the computer's piece, not the project's, so the report after apply holds it for the owner to write.
        self.assertIn("GAP       4 agent-no-push", self.baseline(work, "check").stdout)
        self.baseline(work, "guard", "--write")
        self.assertEqual(self.baseline(work, "check").stdout, (EXPECTED / "maven-work.after.txt").read_text())

    def test_a_second_apply_changes_nothing(self):
        work = self.make()
        self.baseline(work, "apply")
        state = self.status(work)
        second = self.baseline(work, "apply")
        self.assertIn("nothing to do", second.stdout)
        self.assertEqual(self.status(work), state)

    def test_every_apply_names_every_uncommitted_piece_so_its_command_commits_the_whole_setup(self):
        """Intent: issue #104, a bug fix. Following the "Use at work" steps in docs/work.md after a second apply, the command a
        later run printed named only the files that run wrote; it left the earlier pieces uncommitted and the gate refused."""
        work = self.make(files={k: v for k, v in FILES.items() if k != ".baseline/profile.json"})
        # The skill writes the profile, uncommitted, before the first apply. Its lint step first exits 1 without naming
        # a file and line, so apply keeps the step off the lint list and asks for a fix.
        profile = work / ".baseline" / "profile.json"
        profile.parent.mkdir()
        profile.write_bytes((json.dumps({**PROFILE, "lint_steps": {"checkstyle": "false mvn -B -q checkstyle:check"}}, indent=2) + "\n").encode())
        self.baseline(work, "guard", "--write")
        self.baseline(work, "apply")
        commit = ('next: after your review, run: git add -- .baseline-lint-known .baseline-long-files .baseline/profile.json '
                  '.gitattributes .githooks/commit-msg .githooks/pre-push .gitignore AGENTS.md '
                  '&& git add --chmod=+x .githooks/pre-push .githooks/commit-msg && git commit -m "PROJ-123 - Set up baseline"\n')
        review = "nothing was staged or committed: review the changes on %s first\n" % BRANCH
        broken = ("needs you: lint step checkstyle exited 1 without naming a file and line, so its entries on .baseline-lint-known "
                  "stay as they were; fix it, then run apply again\n"
                  "gap remains: lint-steps - step:checkstyle not on .baseline-lint-known yet: list today's lint findings in .baseline-lint-known\n")
        self.assertEqual(self.baseline(work, "apply").stdout,
                         "nothing to do: every piece apply writes is already in place\n" + review + broken + commit)
        # The fixed step names its finding the way Checkstyle does, so this run writes the lint list alone.
        finding = "echo '[WARN] src/main/java/example/Totals.java:4:5: Missing a Javadoc comment. [MissingJavadocMethod]'"
        profile.write_bytes((json.dumps({**PROFILE, "lint_steps": {"checkstyle": finding + "; false mvn -B -q checkstyle:check"}}, indent=2) + "\n").encode())
        later = self.baseline(work, "apply")
        self.assertEqual(later.stdout, "wrote .baseline-lint-known\n" + review + commit)
        done = run(work, "sh", "-c", later.stdout.splitlines()[-1][len("next: after your review, run: "):], env=self.env)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.status(work), [])
        gate = self.baseline(work, "gate")
        self.assertEqual(gate.returncode, 0, gate.stdout)
        self.assertEqual(self.baseline(work, "apply").stdout,
                         "nothing to do: every piece apply writes is already in place\n"
                         "next: review the branch, then push through the gate\n")

    def test_the_commit_command_never_names_unrelated_work_in_progress(self):
        """Intent: issue #104. The command names only the pieces apply owns, so the owner's other edits stay theirs."""
        work = self.make()
        (work / "src/main/java/example/Totals.java").write_bytes(FILES["src/main/java/example/Totals.java"].replace("a + b", "b + a").encode())
        (work / "notes.txt").write_bytes(b"Ask the team about the totals rounding.\n")
        line = self.baseline(work, "apply").stdout.splitlines()[-1]
        self.assertEqual(line, 'next: after your review, run: git add -- .baseline-lint-known .baseline-long-files .gitattributes '
                               '.githooks/commit-msg .githooks/pre-push .gitignore AGENTS.md '
                               '&& git add --chmod=+x .githooks/pre-push .githooks/commit-msg && git commit -m "PROJ-123 - Set up baseline"')
        done = run(work, "sh", "-c", line[len("next: after your review, run: "):], env=self.env)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.status(work), [" M src/main/java/example/Totals.java", "?? notes.txt"])

    def test_apply_on_the_default_branch_stops_and_asks_for_a_keyed_branch(self):
        work = self.make(branch=None)
        result = self.baseline(work, "apply")
        self.assertEqual(result.returncode, 2)
        self.assertIn("error: a work project's setup goes on its own branch, and main is not one", result.stdout)
        self.assertEqual(self.status(work), [])

    def test_apply_on_a_branch_without_a_key_stops(self):
        work = self.make(branch="feature/baseline-setup")
        result = self.baseline(work, "apply")
        self.assertEqual(result.returncode, 2)
        self.assertIn("branch feature/baseline-setup carries no Jira key", result.stdout)
        self.assertEqual(self.status(work), [])

    def test_text_in_copilot_instructions_stops_apply_and_is_rule_one(self):
        work = self.make(files={**FILES, ".github/copilot-instructions.md": "Use tabs.\n"})
        self.assertIn("GAP       1 one-rule-file    .github/copilot-instructions.md holds text: decide with the team where the rules live, then move it into AGENTS.md",
                      self.baseline(work, "check").stdout)
        result = self.baseline(work, "apply")
        self.assertEqual(result.returncode, 2)
        self.assertIn("nothing was written", result.stdout)
        self.assertEqual(self.status(work), [])

    def test_the_profile_marks_the_project_and_no_mistakes_is_never_started(self):
        work = self.make()
        self.baseline(work, "apply")
        agents = (work / "AGENTS.md").read_text()
        self.assertIn("Never commit, push or open a pull request yourself: stop for the owner's review first.", agents)
        self.assertNotIn("no-mistakes", agents)
        self.assertIn("Secrets live in the team's vault.", agents)

    def test_a_work_project_without_a_secret_store_or_prefixes_names_each_gap(self):
        profile = {k: v for k, v in PROFILE.items() if k not in ("secret_store", "branch_prefixes")}
        work = self.make(profile={**profile, "uses_secrets": True})
        self.baseline(work, "apply")
        run(work, "git", "update-ref", "refs/remotes/origin/feature/PROJ-9-a", "HEAD")
        run(work, "git", "update-ref", "refs/remotes/origin/bugfix/PROJ-8-b", "HEAD")
        run(work, "git", "update-ref", "refs/remotes/origin/bugfix/PROJ-7-c", "HEAD")
        lines = self.baseline(work, "check").stdout.splitlines()
        self.assertIn("GAP       9 infisical        the project uses secrets but the profile names no secret_store: add the team's store to .baseline/profile.json", lines)
        self.assertIn("GAP       7 issue-first      the profile names no branch_prefixes: add them to .baseline/profile.json; the project's branches use bugfix, feature", lines)


class WorkFixOwners(WorkSandbox):
    """Intent: the compliance plan's fix rules: a fix names apply only when apply would clear the cause, a check reports
    every cause it finds, and next names apply only while apply would write something."""

    def applied(self, files=None, profile=None):
        work = self.make(files=files, profile=profile)
        self.baseline(work, "apply")
        self.baseline(work, "guard", "--write")
        return work

    def last_line(self, work):
        return self.baseline(work, "compliance").stdout.splitlines()[-1]

    def test_a_commit_msg_hook_the_project_wrote_is_the_owners_and_next_does_not_send_apply(self):
        work = self.applied()
        (work / ".githooks" / "commit-msg").write_text("#!/bin/sh\nexit 0\n")
        self.assertEqual(fix_lines(work, "issue-first"), [
            "you: read the project's own .githooks/commit-msg, then replace it with templates/commit-msg.shim; apply never overwrites it"])
        self.assertEqual(self.last_line(work), "next: the owner's items listed above need a decision or a change; apply and the profile cannot do them")

    @unittest.skipIf(os.name == "nt", "Windows has no executable bit to remove")
    def test_an_edited_baseline_commit_msg_hook_without_its_executable_bit_is_the_owners(self):
        work = self.applied()
        hook = work / ".githooks" / "commit-msg"
        hook.write_text(hook.read_text() + "# edited by the team; still runs baseline\n")
        hook.chmod(0o644)
        self.assertEqual(fix_lines(work, "issue-first"), ["you: make .githooks/commit-msg executable with chmod +x"])

    def test_a_work_apply_never_touches_claude_md_so_its_push_line_is_the_owners(self):
        work = self.make(files={**FILES, "CLAUDE.md": "Run `no-mistakes axi run` for a crew push.\n"})
        self.assertEqual(fix_lines(work, "crew-push"), ["you: change each line to run baseline gate, then git push origin <branch>"])

    def test_a_stale_block_does_not_hide_the_leftover_placeholders(self):
        work = self.applied()
        agents = work / "AGENTS.md"
        version = load_rules()["version"]
        agents.write_text(agents.read_text().replace("baseline:start v%d" % version, "baseline:start v%d" % (version - 1)))
        self.assertEqual(fix_lines(work, "one-rule-file"), [
            "apply: rewrite the baseline block to v%d" % version,
            "you: replace each starter placeholder in AGENTS.md with the project's own text"])

    def test_a_missing_block_rule_does_not_hide_the_missing_prefixes_or_the_hooks(self):
        profile = {k: v for k, v in PROFILE.items() if k != "branch_prefixes"}
        work = self.make(profile=profile)
        self.assertEqual(fix_lines(work, "issue-first"), [
            "apply: rewrite the baseline block so it carries the Jira issue and branch rule",
            "profile: add them to .baseline/profile.json",
            "apply: write the .githooks/pre-push shim and set core.hooksPath to .githooks",
            "apply: write the .githooks/commit-msg shim, executable"])

    def test_next_names_the_branch_to_switch_to_before_apply_on_the_default_branch(self):
        work = self.make(branch=None)
        self.assertEqual(self.last_line(work), "next: switch to a branch named <prefix>/<JIRA-KEY>-<topic>, such as "
                                               "feature/PROJ-123-baseline-setup, then run baseline apply . to write what it can, "
                                               "then run baseline compliance . again")

    def test_next_names_the_copilot_decision_before_apply_when_that_file_holds_text(self):
        work = self.make(files={**FILES, ".github/copilot-instructions.md": "Use tabs.\n"})
        self.assertEqual(self.last_line(work), "next: decide with the team where the rules live and move what stays into AGENTS.md, "
                                               "then run baseline apply . to write what it can, then run baseline compliance . again")


class WorkRuleList(WorkSandbox):
    def test_the_work_block_keeps_the_personal_lines_that_hold_everywhere(self):
        rules = load_rules()
        personal = rules["working_rules"]
        # Size limit, documents and test rules are the same words in both blocks.
        self.assertEqual([r for r in rules["work"]["working_rules"] if r in personal], [personal[3], personal[4], personal[6]])
        self.assertEqual(block.working_rules(rules, {"work": True, "secret_store": "the vault"})[2],
                         "Secrets live in the vault. Never commit one or put one on a command line.")

    def test_a_work_project_never_refuses_on_coverage_whatever_the_rule_form_is(self):
        # Intent: BASE-83's changed-line coverage rule in its report-only form for work projects.
        work = self.make()
        person = Project(work)
        person.rules["coverage"]["form"] = "refuse"
        self.assertEqual(coverage.form(person), "report")
        (work / ".baseline" / "profile.json").write_text(json.dumps({k: v for k, v in PROFILE.items() if k != "work"}))
        other = Project(work)
        other.rules["coverage"]["form"] = "refuse"
        self.assertEqual(coverage.form(other), "refuse")


class CommitMessageHook(WorkSandbox):
    def set_up_clone(self):
        work = self.make()
        self.baseline(work, "apply")
        return work

    def commit(self, work, message, *flags):
        (work / "notes.txt").write_text(message + "\n")
        run(work, "git", "add", "notes.txt")
        return run(work, "git", "commit", "-q", *flags, "-m", message, env=self.env)

    def test_a_subject_without_a_jira_key_is_refused_and_one_with_a_key_is_committed(self):
        work = self.set_up_clone()
        before = self.head(work)
        refused = self.commit(work, "Add totals")
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("must start with the Jira key", refused.stdout + refused.stderr)
        self.assertEqual(self.head(work), before)
        self.assertEqual(self.commit(work, "PROJ-123 - Add totals").returncode, 0)
        self.assertEqual(run(work, "git", "log", "-1", "--format=%s").stdout.strip(), "PROJ-123 - Add totals")

    def test_keys_in_any_separator_style_and_git_written_subjects_pass(self):
        work = self.set_up_clone()
        for subject in ("PROJ-123 / PROJ-456: Add totals", "ABC2-7 Fix it", 'Revert "PROJ-1 - x"', "fixup! PROJ-1 - x"):
            with self.subTest(subject=subject):
                self.assertEqual(self.commit(work, subject).returncode, 0)

    def test_a_bare_key_or_a_lowercase_key_is_refused(self):
        work = self.set_up_clone()
        for subject in ("PROJ-123", "PROJ-123 -", "proj-123 add totals", "123 - add totals"):
            with self.subTest(subject=subject):
                self.assertNotEqual(self.commit(work, subject).returncode, 0)


class PushHook(WorkSandbox):
    def set_up_clone(self):
        work = self.make()
        self.baseline(work, "apply")
        run(work, "git", "add", "-A")
        run(work, "git", "add", "--chmod=+x", ".githooks/pre-push", ".githooks/commit-msg")
        run(work, "git", "commit", "-q", "-m", "PROJ-123 - Set up baseline", env=self.env)
        return work

    def push(self, work, ref):
        # A tmp/ name is never asked for a gate record, but a work project's names are all checked first.
        return run(work, "git", "push", "origin", "HEAD:refs/heads/" + ref, env=self.env)

    def test_a_branch_must_carry_a_prefix_from_the_profile_and_a_key(self):
        work = self.set_up_clone()
        for ref in ("feature/totals", "hotfix/PROJ-1-a", "feat/PROJ-123-x", "PROJ-123-totals"):
            with self.subTest(ref=ref):
                result = self.push(work, ref)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("must be named <prefix>/<JIRA-KEY>-<topic> with a prefix of feature, bugfix", result.stderr)

    def test_a_clean_keyed_branch_needs_the_gate_record_like_any_project(self):
        work = self.set_up_clone()
        result = self.push(work, BRANCH)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no gate record for tree", result.stderr)
        self.assertEqual(self.baseline(work, "gate").returncode, 0)
        self.assertEqual(self.push(work, BRANCH).returncode, 0)

    def test_release_and_hotfix_versions_are_branch_names(self):
        work = self.set_up_clone()
        self.baseline(work, "gate")
        for ref in ("release/1.4.0", "hotfix/1.4.1", "release/2.0.0-rc.1"):
            with self.subTest(ref=ref):
                self.assertEqual(self.push(work, ref).returncode, 0)

    def test_only_the_commits_a_push_adds_are_read(self):
        work = self.set_up_clone()
        # History that reached the remote without a key, as a clone that never turned the hooks on would push it.
        run(work, "git", "commit", "-q", "--allow-empty", "--no-verify", "-m", "old work without a key")
        run(work, "git", "push", "-q", "--no-verify", "origin", "HEAD:refs/heads/" + BRANCH)
        # Without a fetch, a clone's remote-tracking branch can lag behind what the remote holds.
        run(work, "git", "update-ref", "-d", "refs/remotes/origin/" + BRANCH)
        self.assertEqual(run(work, "git", "commit", "-q", "--allow-empty", "-m", "PROJ-123 - Keyed follow-up", env=self.env).returncode, 0)
        self.baseline(work, "gate")
        result = self.push(work, BRANCH)
        self.assertEqual(result.returncode, 0, result.stderr)
        remote = self.tmp / "remote.git"
        self.assertEqual(run(work, "git", "--git-dir", str(remote), "rev-parse", "refs/heads/" + BRANCH).stdout.strip(), self.head(work))

    def test_keyless_commits_already_on_another_remote_branch_and_a_merge_subject_pass(self):
        work = self.set_up_clone()
        # develop holds a commit without a key that is not the pusher's to fix; the pushed branch merges it in.
        run(work, "git", "switch", "-q", "-c", "develop", "main")
        run(work, "git", "commit", "-q", "--allow-empty", "--no-verify", "-m", "old develop work")
        run(work, "git", "push", "-q", "--no-verify", "origin", "develop")
        run(work, "git", "switch", "-q", BRANCH)
        merged = run(work, "git", "merge", "-q", "--no-ff", "develop", "-m", "Merge branch 'develop' into " + BRANCH, env=self.env)
        self.assertEqual(merged.returncode, 0, merged.stderr)
        self.baseline(work, "gate")
        result = self.push(work, BRANCH)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_a_new_commit_without_a_key_is_refused_and_named(self):
        work = self.set_up_clone()
        run(work, "git", "commit", "-q", "--allow-empty", "--no-verify", "-m", "quick fix")
        result = self.push(work, BRANCH)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("commit message 'quick fix' must start with the Jira key", result.stderr)

    def test_a_personal_project_keeps_its_own_branch_names(self):
        work = self.make(profile={k: v for k, v in PROFILE.items() if k != "work"})
        self.baseline(work, "apply")
        result = self.push(work, "feature/PROJ-123-x")
        self.assertIn("must be named <type>/<topic>", result.stderr)


# The guard entry for this checkout, typed from the commands an earlier version wrote into settings.json and
# a Windows test computer still held: one for bash with forward slashes, one for PowerShell that keeps exit 2.
GUARD_SCRIPT = ROOT / "hooks" / "copilot-guard.py"
GUARD_ENTRY = {
    "type": "command",
    "bash": '"$(command -v python3 || command -v python)" "%s"' % GUARD_SCRIPT.as_posix(),
    "powershell": '$global:LASTEXITCODE = 1; python "%s"; exit $LASTEXITCODE' % GUARD_SCRIPT,
    "timeoutSec": 10,
}
# Copilot's hook format, which VS Code's Local session target reads from the same folder.
GUARD_HOOK_FILE = {"version": 1, "hooks": {"preToolUse": [GUARD_ENTRY]}}


class CopilotGuardInstall(WorkSandbox):
    """Intent source: BASE-138, a bug fix. In Git Bash, VS Code's Local session target is the one whose terminal runs Git
    Bash, and it never read the guard from Copilot's settings.json, so its chat ran with no guard. It reads
    ~/.copilot/hooks, which the Copilot target reads too, and the Copilot target runs every copy it finds."""

    def settings(self):
        return json.loads((self.copilot / "settings.json").read_text())

    def hook_file(self):
        return json.loads((self.copilot / "hooks" / "baseline-guard.json").read_text())

    def test_write_puts_the_guard_in_its_hook_file_and_moves_it_out_of_settings(self):
        work = self.make()
        self.copilot.mkdir()
        mine = {"type": "command", "bash": "echo mine"}
        (self.copilot / "settings.json").write_text(json.dumps({
            "theme": "dark", "hooks": {"PreToolUse": [mine, GUARD_ENTRY], "SessionStart": []}}))
        self.assertEqual(self.baseline(work, "guard").returncode, 1)
        self.assertEqual(self.baseline(work, "guard", "--write").returncode, 0)
        self.assertEqual(self.hook_file(), GUARD_HOOK_FILE)
        self.assertEqual(self.settings(), {"theme": "dark", "hooks": {"PreToolUse": [mine], "SessionStart": []}})
        files = [self.copilot / "settings.json", self.copilot / "hooks" / "baseline-guard.json"]
        before = [f.read_bytes() for f in files]
        self.assertEqual(self.baseline(work, "guard", "--write").returncode, 0)
        self.assertEqual([f.read_bytes() for f in files], before)
        self.assertEqual(self.baseline(work, "guard").returncode, 0)

    def test_a_settings_file_that_is_not_json_is_left_alone(self):
        work = self.make()
        self.copilot.mkdir()
        (self.copilot / "settings.json").write_text("{not json")
        result = self.baseline(work, "guard", "--write")
        self.assertEqual(result.returncode, 2)
        self.assertEqual((self.copilot / "settings.json").read_text(), "{not json")
        self.assertFalse((self.copilot / "hooks").exists())

    def test_rule_four_and_doctor_follow_the_guard(self):
        work = self.make()
        gap = "GAP       4 agent-no-push    Copilot's hooks folder has no baseline-guard.json: run baseline guard --write"
        self.assertIn(gap, self.baseline(work, "check").stdout.splitlines())
        doctor = self.baseline(work, "doctor")
        self.assertIn("missing  copilot guard        Copilot's hooks folder has no baseline-guard.json: run baseline guard --write",
                      doctor.stdout.splitlines())
        self.assertEqual(doctor.returncode, 1)
        self.baseline(work, "guard", "--write")
        self.assertIn("PASS      4 agent-no-push    Copilot preToolUse guard refuses --no-verify, force pushes and core.hooksPath changes",
                      self.baseline(work, "check").stdout.splitlines())
        self.assertIn("present  copilot guard        %s" % (self.copilot / "hooks" / "baseline-guard.json"),
                      self.baseline(work, "doctor").stdout.splitlines())

    def test_an_inline_guard_left_in_settings_is_a_gap_until_write_removes_it(self):
        """A computer set up by an earlier version keeps the guard in settings.json, where the Copilot target runs it a
        second time and VS Code flags it as the deprecated Local hook format."""
        work = self.make()
        (self.copilot / "hooks").mkdir(parents=True)
        (self.copilot / "hooks" / "baseline-guard.json").write_text(json.dumps(GUARD_HOOK_FILE))
        (self.copilot / "settings.json").write_text(json.dumps({"theme": "dark", "hooks": {"PreToolUse": [GUARD_ENTRY]}}))
        gap = ("GAP       4 agent-no-push    Copilot's settings.json still holds the inline guard an earlier version wrote, "
               "so it runs twice: run baseline guard --write")
        self.assertIn(gap, self.baseline(work, "check").stdout.splitlines())
        self.assertEqual(self.baseline(work, "guard", "--write").returncode, 0)
        self.assertEqual(self.settings(), {"theme": "dark"})
        self.assertIn("PASS      4 agent-no-push    Copilot preToolUse guard refuses --no-verify, force pushes and core.hooksPath changes",
                      self.baseline(work, "check").stdout.splitlines())


class WorkDoctor(WorkSandbox):
    def test_lists_git_python_hook_path_guard_and_linters_not_the_personal_tools(self):
        work = self.make()
        self.baseline(work, "apply")
        self.baseline(work, "guard", "--write")
        result = self.baseline(work, "doctor")
        names = [l.split(None, 2)[1] if l.startswith(("present", "missing")) else None for l in result.stdout.splitlines()]
        self.assertEqual([n for n in names if n], ["git", "python", "hook", "copilot", "linter"])
        for personal in ("no-mistakes", "backpass", "infisical", "kun", "lavish-axi"):
            self.assertNotIn(personal, result.stdout)
        self.assertEqual(result.returncode, 0)
        self.assertIn("next: nothing is missing on this computer", result.stdout)

    def test_a_new_clone_names_the_command_that_turns_its_hooks_on_and_the_command_works(self):
        """Intent source: a fresh clone of a set-up work project let a commit without a Jira key and its push through,
        while doctor's hook path row pointed at a README section that never named the fix."""
        work = self.make()
        self.baseline(work, "apply")
        run(work, "git", "add", "-A")
        run(work, "git", "add", "--chmod=+x", ".githooks/pre-push", ".githooks/commit-msg")
        run(work, "git", "commit", "-q", "-m", "PROJ-123 - Set up baseline", env=self.env)
        # The pull request's merge on Bitbucket runs no hook of this computer.
        run(work, "git", "-c", "core.hooksPath=/dev/null", "push", "-q", "origin", "HEAD:main")
        remote, clone = self.tmp / "remote.git", self.tmp / "teammate"
        run(self.tmp, "git", "--git-dir", str(remote), "symbolic-ref", "HEAD", "refs/heads/main")
        run(self.tmp, "git", "clone", "-q", str(remote), str(clone))
        self.assertEqual(run(clone, "git", "branch", "--show-current").stdout.strip(), "main")
        self.baseline(clone, "guard", "--write")
        before = self.baseline(clone, "doctor")
        self.assertIn("missing  hook path            run once in this clone: git config core.hooksPath .githooks",
                      before.stdout.splitlines())
        self.assertEqual(before.returncode, 1)
        run(clone, "git", "config", "core.hooksPath", ".githooks")
        after = self.baseline(clone, "doctor")
        self.assertIn("present  hook path            .githooks", after.stdout.splitlines())
        self.assertEqual(after.returncode, 0)
        (clone / "notes.txt").write_text("note\n")
        run(clone, "git", "add", "notes.txt")
        refused = run(clone, "git", "commit", "-q", "-m", "Add notes", env=self.env)
        self.assertIn("must start with the Jira key", refused.stdout + refused.stderr)

    def test_run_from_a_folder_inside_a_work_clone_lists_the_work_pieces(self):
        work = self.make()
        (work / "src").mkdir(exist_ok=True)
        result = baseline(work / "src", "doctor", env=self.env)
        self.assertIn("copilot guard", result.stdout)
        self.assertNotIn("no-mistakes", result.stdout)

    def test_a_linter_that_is_a_windows_program_in_wsl_is_warned_about(self):
        work = self.make()
        lines = []
        with mock.patch.object(doctor, "system", return_value="WSL"), \
                mock.patch.object(doctor.shutil, "which", side_effect=lambda n: "/mnt/c/tools/true.exe" if n == "true" else None), \
                mock.patch.object(doctor.os, "getcwd", return_value=str(work)):
            doctor.run_work(Project(work), lines.append)
        self.assertIn("warning  true resolves to the Windows program /mnt/c/tools/true.exe: install the Linux one in WSL so "
                      "it reads LF files and Linux paths", lines)


if __name__ == "__main__":
    unittest.main()
