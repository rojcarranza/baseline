"""baseline compliance: each rule's fixes, the figure and the first step.

Intent source: the owner's ask that baseline say how compliant a project is and what it must do to be fully
compliant (BASE-89), as a new command beside check. Every expected line is typed by hand from the rule list's wording;
the sample reports live in tests/expected/<sample>.compliance.txt and <sample>.after.compliance.txt.
"""
import re
from unittest import mock

from baselinelib import apply, cli, lint, report
from tests import test_baseline as base
from tests.fixtures import SAMPLES, baseline, make, run
from tests.test_crew_push import OLD_CREW

ROW = re.compile(r"(PASS|GAP|WARNING|NOT YET)\s+(\d+) ")
FIX = re.compile(r"FIX\s+(\d+) \S+\s+(apply|profile|you): ")
# Samples whose report after apply still holds a gap, so compliance exits 1; docs and empty are met in full.
GAPS_AFTER_APPLY = {"go", "purity-armor", "python", "rust", "swift"}


def fix_lines(work, rule):
    return [l.split(None, 3)[3] for l in baseline(work, "compliance").stdout.splitlines() if re.match(r"FIX\s+%d " % rule, l)]


class SampleReports(base.Sandbox):
    def test_each_sample_prints_its_exact_report_and_changes_nothing(self):
        for name in SAMPLES:
            with self.subTest(sample=name):
                work = make(self.tmp, name)
                before = (base.tree_hash(work), run(work, "git", "status", "--porcelain").stdout)
                result = baseline(work, "compliance")
                self.assertEqual(result.stdout, (base.EXPECTED / (name + ".compliance.txt")).read_text())
                self.assertEqual(result.returncode, 1)
                self.assertEqual((base.tree_hash(work), run(work, "git", "status", "--porcelain").stdout), before)

    def test_each_sample_after_apply_prints_its_exact_report(self):
        for name in SAMPLES:
            with self.subTest(sample=name):
                work = make(self.tmp, name)
                baseline(work, "apply")
                result = baseline(work, "compliance")
                self.assertEqual(result.stdout, (base.EXPECTED / (name + ".after.compliance.txt")).read_text())
                self.assertEqual(result.returncode, 1 if name in GAPS_AFTER_APPLY else 0)

    def test_every_gap_and_warning_in_the_samples_has_a_fix(self):
        for name in SAMPLES:
            for stage in ("compliance", "after.compliance"):
                with self.subTest(sample=name, stage=stage):
                    lines = (base.EXPECTED / ("%s.%s.txt" % (name, stage))).read_text().splitlines()
                    open_rules = {int(m.group(2)) for m in map(ROW.match, lines) if m and m.group(1) in ("GAP", "WARNING")}
                    fixed = {int(m.group(1)) for m in map(FIX.match, lines) if m}
                    self.assertEqual(open_rules, fixed)

    def test_a_pass_or_not_yet_rule_has_no_fix(self):
        lines = (base.EXPECTED / "python.compliance.txt").read_text().splitlines()
        passing = {int(m.group(2)) for m in map(ROW.match, lines) if m and m.group(1) in ("PASS", "NOT YET")}
        self.assertEqual(passing & {int(m.group(1)) for m in map(FIX.match, lines) if m}, set())

    def test_after_apply_the_next_step_names_the_profile_not_apply(self):
        out = baseline(make_applied(self, "python"), "compliance").stdout.splitlines()[-1]
        self.assertEqual(out, "next: add the profile facts listed above to .baseline/profile.json, then run baseline compliance . again")

    def test_apply_leaves_no_fix_that_names_apply(self):
        for name in SAMPLES:
            with self.subTest(sample=name):
                out = baseline(make_applied(self, name), "compliance").stdout
                self.assertNotIn("apply: ", out)

    def test_check_prints_no_fix_and_no_figure(self):
        out = baseline(make(self.tmp, "python"), "check").stdout
        self.assertNotIn("FIX", out)
        self.assertNotIn("compliance:", out)

    def test_the_report_runs_no_lint_or_test_command_and_never_plans_an_apply(self):
        work = make(self.tmp, "python")
        lines = []
        with mock.patch.object(apply, "plan", side_effect=AssertionError("plan called")), \
                mock.patch.object(lint, "run_steps", side_effect=AssertionError("lint ran")):
            code = cli.main(["compliance", str(work)], lines.append)
        self.assertEqual(code, 1)
        self.assertEqual(lines[-3], "compliance: 3 of 11 rules met (27%)")


def make_applied(test, name):
    work = make(test.tmp, name)
    baseline(work, "apply")
    return work


class Causes(base.Sandbox):
    def test_crew_push_lists_every_cause_with_who_clears_it(self):
        work = make(self.tmp, "docs")
        (work / "AGENTS.md").write_text(OLD_CREW)
        (work / ".baseline").mkdir()
        (work / ".baseline" / "profile.json").write_text('{"gate_command": "no-mistakes"}\n')
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "docs: old gate line")
        self.assertEqual(fix_lines(work, 19), [
            "apply: let apply rewrite each line: a run text to baseline gate, a stale baseline block whole",
            "you: change each line to run baseline gate, then git push origin <branch>",
            "profile: remove gate_command from .baseline/profile.json"])

    def test_crew_push_names_a_block_that_lacks_the_crew_line(self):
        work = make_applied(self, "docs")
        agents = work / "AGENTS.md"
        agents.write_text(agents.read_text().replace("- Run `baseline gate`, then `git push origin <branch>`.\n", ""))
        run(work, "git", "commit", "-qam", "chore: drop the crew line")
        self.assertEqual(fix_lines(work, 19), ["apply: rewrite the baseline block so it carries the crew push line"])

    def test_no_secrets_reports_the_unignored_env_and_the_secret_together(self):
        work = make(self.tmp, "docs")
        (work / "k.txt").write_text("token = '%s'\n" % ("ghp_" + "a" * 36))
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "feat: add")
        row = next(l for l in baseline(work, "compliance").stdout.splitlines() if " no-secrets " in l and l.startswith("GAP"))
        self.assertEqual(row, "GAP       5 no-secrets       .env is not ignored in .gitignore; 1 suspected secrets")
        self.assertEqual([f.split(":")[0] for f in fix_lines(work, 5)], ["apply", "you"])

    def test_the_old_block_warning_no_longer_hides_the_placeholders(self):
        work = make_applied(self, "docs")
        agents = work / "AGENTS.md"
        agents.write_text(agents.read_text().replace("baseline:start v3", "baseline:start v0"))
        run(work, "git", "commit", "-qam", "chore: age the block")
        self.assertEqual(fix_lines(work, 1), [
            "apply: rewrite the baseline block to v3",
            "you: replace each starter placeholder in AGENTS.md with the project's own text"])

    def test_a_project_own_hook_is_the_owners_and_a_missing_one_is_applys(self):
        work = make(self.tmp, "purity-armor")
        self.assertEqual(fix_lines(work, 3)[0].split(":")[0], "you")
        self.assertEqual(fix_lines(make(self.tmp, "go"), 3)[0].split(":")[0], "apply")


class WhatApplyClears(base.Sandbox):
    """A fix names apply only for a cause apply's whole rewrite clears; each case here ran apply and compared."""

    def commit(self, work, message="chore: change"):
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", message)

    def test_a_plain_push_inside_an_old_block_is_applys(self):
        work = make_applied(self, "docs")
        agents = work / "AGENTS.md"
        agents.write_text(agents.read_text().replace("<!-- baseline:end -->", "- Push with `git push no-mistakes <branch>`.\n<!-- baseline:end -->"))
        self.commit(work)
        self.assertEqual([f.split(":")[0] for f in fix_lines(work, 19)], ["apply"])
        baseline(work, "apply")
        self.assertEqual(fix_lines(work, 19), [])

    def test_a_run_line_in_claude_md_is_applys_while_agents_md_is_missing(self):
        work = make(self.tmp, "docs")
        (work / "CLAUDE.md").write_text("# app\n```\nno-mistakes axi run --wait 9m\n```\n")
        self.commit(work)
        self.assertEqual([f.split(":")[0] for f in fix_lines(work, 19)], ["apply"])
        baseline(work, "apply")
        self.assertEqual(fix_lines(work, 19), [])

    def test_a_blank_claude_md_is_applys_and_apply_writes_the_pointer(self):
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        (work / "CLAUDE.md").write_text("  \n")
        self.commit(work)
        placeholders = "you: replace each starter placeholder in AGENTS.md with the project's own text"
        self.assertEqual(fix_lines(work, 1), ["apply: write CLAUDE.md as the one line @AGENTS.md", placeholders])
        baseline(work, "apply")
        self.assertEqual((work / "CLAUDE.md").read_text(), "@AGENTS.md\n")
        self.assertEqual(fix_lines(work, 1), [placeholders])

    def test_an_untracked_env_file_is_cleared_by_ignoring_it_and_a_tracked_one_is_not(self):
        work = make(self.tmp, "docs")
        (work / ".env").write_text("A=1\n")
        self.assertEqual(fix_lines(work, 5), ["apply: add .env to .gitignore"])
        (work / ".gitignore").write_text(".env\n")
        self.assertEqual(fix_lines(work, 5), [])

    def test_a_committed_env_file_stays_the_owners(self):
        work = make(self.tmp, "docs")
        (work / ".env").write_text("A=1\n")
        self.commit(work, "chore: env")
        self.assertEqual([f.split(":")[0] for f in fix_lines(work, 5)], ["apply", "you"])


class Figure(base.Sandbox):
    def results(self, *statuses):
        return [(n, "rule-%d" % n, s, "detail", []) for n, s in enumerate(statuses, 1)]

    def test_rules_met_over_rules_that_apply_rounded_down(self):
        results = self.results("pass", "pass", "gap", "not yet", "not yet")
        self.assertEqual(report.figure_text(results), "2 of 3 rules met (66%)")

    def test_a_warning_applies_and_is_not_met(self):
        self.assertEqual(report.figure_text(self.results("pass", "warning")), "1 of 2 rules met (50%)")

    def test_a_project_where_nothing_applies_is_whole(self):
        self.assertEqual(report.figure_text(self.results("not yet")), "0 of 0 rules met (100%)")

    def test_next_names_apply_while_it_would_write_then_the_profile_then_the_owner(self):
        apply_fix, profile_fix, you_fix = ("apply", "x"), ("profile", "y"), ("you", "z")
        both = [(1, "a", "gap", "d", [profile_fix, you_fix]), (2, "b", "gap", "d", [apply_fix])]
        self.assertEqual(report.next_step(both), "run baseline apply . to write what it can, then run baseline compliance . again")
        self.assertEqual(report.next_step(both[:1]), "add the profile facts listed above to .baseline/profile.json, then run baseline compliance . again")
        self.assertEqual(report.next_step([(1, "a", "gap", "d", [you_fix])]),
                         "the owner's items listed above need a decision or a change; apply and the profile cannot do them")
        self.assertEqual(report.next_step(self.results("pass")), "nothing to fix")
