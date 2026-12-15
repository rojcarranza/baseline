"""Rule crew-push, crew push: the rule file carries the line run baseline gate, then git push origin, and no line starts a no-mistakes run.

Intent source: BASE-46 part one-gate, which replaces issue #66's crew skip list. The rule files below quote real
projects' lines: a Go project's code block, whole, before its fix, and a skills project's prose.
"""
from tests import test_baseline as base
from tests.fixtures import baseline, fix_lines, make, run

PLAIN = """# app - instructions for agents
## Run and test
```bash
make gate                              # set up the no-mistakes gate in this working copy; use it instead of a plain `no-mistakes init`
git push no-mistakes <branch>          # the only way to push: no-mistakes gate (.no-mistakes.yaml), then PR
```
Push through `git push no-mistakes <branch>`, never `origin`: the
`.no-mistakes.yaml` gates need the baseline program on the computer doing the work.
"""
OLD_CREW = """# app - instructions for agents
## Run and test
```bash
no-mistakes axi run --skip pr,document,ci,test,intent,review,push --intent-file <file> --wait 9m   # the gate for crew pushes; a plain `git push no-mistakes` pauses at an approval question, so use this, then `git push origin <branch>`
```
People push with `git push -o no-mistakes.skip=pr,document,ci,test,intent,review,push no-mistakes <branch>`, then `git push origin <branch>`.
Once the gate run passes, push the same commit with `git push origin <branch>`.
"""
PASS = "PASS     19 crew-push        the rule file runs baseline gate, then git push origin <branch>, and no line starts a no-mistakes run"


class CrewPush(base.Sandbox):
    def crew_push(self, work):
        return next(l for l in baseline(work, "check").stdout.splitlines() if " crew-push " in l)

    def rule_file(self, name, text):
        work = make(self.tmp, "docs")
        (work / name).write_text(text)
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "docs: rule file")
        return work

    def test_a_plain_gate_push_in_a_code_block_or_in_prose_is_a_gap_naming_each_line(self):
        work = self.rule_file("AGENTS.md", PLAIN)
        self.assertEqual(self.crew_push(work), (
            "GAP      19 crew-push        a line at AGENTS.md:5, AGENTS.md:7 starts a no-mistakes run or pushes to its remote: change each line to run baseline gate, then git push origin <branch>"))
        self.assertEqual(fix_lines(work, "crew-push"), ["you: change each line to run baseline gate, then git push origin <branch>"])

    def test_a_plain_gate_push_in_claude_md_is_a_gap_too(self):
        work = self.rule_file("CLAUDE.md", "Conventional Commits.\n" + PLAIN)
        self.assertIn("a line at CLAUDE.md:6, CLAUDE.md:8 starts a no-mistakes run", self.crew_push(work))

    def test_an_old_gate_run_line_is_a_gap_until_apply_rewrites_it(self):
        work = self.rule_file("AGENTS.md", OLD_CREW)
        # Apply rewrites line 6's run command; line 4 also holds a plain push in a comment, which stays, so it is listed apart.
        self.assertIn("a line at AGENTS.md:6 starts a no-mistakes run", self.crew_push(work))
        self.assertIn("a line at AGENTS.md:4 starts a no-mistakes run", self.crew_push(work))
        baseline(work, "apply")
        text = (work / "AGENTS.md").read_text()
        self.assertIn("baseline gate   # the gate for crew pushes; a plain `git push no-mistakes` pauses", text)
        self.assertIn("People push with `baseline gate`, then `git push origin <branch>`.", text)
        # The plain push named inside the comment stays as written, because the words around it change with it.
        self.assertIn("a line at AGENTS.md:4 starts a no-mistakes run", self.crew_push(work))

    def test_apply_writes_the_crew_line_into_the_block_and_check_passes(self):
        """Intent: every project's rule line says run baseline gate, then git push origin <branch>."""
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        self.assertIn("- Run `baseline gate`, then `git push origin <branch>`.\n", (work / "AGENTS.md").read_text())
        self.assertEqual(self.crew_push(work), PASS)

    def test_a_profile_gate_command_is_a_gap_because_nothing_reads_it_any_more(self):
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        (work / ".baseline").mkdir()
        (work / ".baseline" / "profile.json").write_text('{"gate_command": "no-mistakes"}\n')
        self.assertEqual(self.crew_push(work),
                         "GAP      19 crew-push        .baseline/profile.json still holds gate_command, which nothing reads: remove gate_command from .baseline/profile.json")
        self.assertEqual(fix_lines(work, "crew-push"), ["profile: remove gate_command from .baseline/profile.json"])

    def test_another_tools_skip_flag_is_left_alone_by_apply(self):
        """Intent: review finding, a --skip on git rebase or cargo test is not the gate's and must stay as written."""
        text = "- If it conflicts, run git rebase --skip to drop it.\n- Run `cargo test -- --skip slow_tests`.\n"
        work = self.rule_file("AGENTS.md", text)
        self.assertTrue(self.crew_push(work).startswith("PASS     19 crew-push "))
        baseline(work, "apply")
        self.assertEqual((work / "AGENTS.md").read_text().split("<!-- baseline:start")[0], text)
