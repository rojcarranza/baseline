"""Rule 21, crew push: a rule file line that pushes through the gate without the full crew skip list is a gap.

Intent source: issue #66, a project's AGENTS.md said to push with a plain git push no-mistakes, and those pushes
stopped at the gate's test approval while check showed nothing.
The rule files below quote real projects' lines: a Go project's code block, before and after its fix, and a skills
project's prose.
"""
from tests import test_baseline as base
from tests.fixtures import baseline, make, run

PLAIN = """# app - instructions for agents
## Run and test
```bash
make gate                              # set up the no-mistakes gate in this working copy; use it instead of a plain `no-mistakes init`
git push no-mistakes <branch>          # the only way to push: no-mistakes gate (.no-mistakes.yaml), then PR
```
Push through `git push no-mistakes <branch>`, never `origin`: the
`.no-mistakes.yaml` gates need the baseline program on the computer doing the work.
"""
CREW = """# app - instructions for agents
## Run and test
```bash
no-mistakes axi run --skip pr,document,ci,test,intent,review,push --intent-file <file> --wait 9m   # the gate for crew pushes; a plain `git push no-mistakes` pauses at an approval question, so use this, then `git push origin <branch>`
```
People push with `git push -o no-mistakes.skip=pr,document,ci,test,intent,review,push no-mistakes <branch>`, then `git push origin <branch>`.
Once the gate run passes, push the same commit with `git push origin <branch>`.
- Run the quick check, then push once through the gate: no-mistakes.
"""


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
            "GAP      21 crew-push        a plain git push no-mistakes at AGENTS.md:5, AGENTS.md:7 runs the gate's agent steps, "
            "and its test step can stop for an approval: run the gate with the crew skip list "
            "pr,document,ci,test,intent,review,push, then push to origin"))

    def test_a_plain_gate_push_in_claude_md_is_a_gap_too(self):
        work = self.rule_file("CLAUDE.md", "Conventional Commits.\n" + PLAIN)
        self.assertIn(" a plain git push no-mistakes at CLAUDE.md:6, CLAUDE.md:8 runs ", self.crew_push(work))

    def test_lines_that_name_the_full_skip_list_or_push_to_origin_pass(self):
        """The fixed Go project line warns against the plain push on the line that names the skip list."""
        work = self.rule_file("AGENTS.md", CREW)
        self.assertEqual(self.crew_push(work), "PASS     21 crew-push        "
                                               "no rule file line pushes through the gate without the full crew skip list")

    def test_a_short_skip_list_is_a_gap_until_apply_widens_it(self):
        work = self.rule_file("AGENTS.md", "# Notes\n\n- Agents run the gate with `no-mistakes axi run --skip pr,document,ci,test`, then stop.\n")
        self.assertEqual(self.crew_push(work), "GAP      21 crew-push        the crew skip list at AGENTS.md:3 leaves out "
                                               "intent,review,push: run baseline apply . to widen it")
        baseline(work, "apply")
        self.assertTrue(self.crew_push(work).startswith("PASS     21 crew-push "))
