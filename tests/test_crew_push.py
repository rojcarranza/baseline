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
            "GAP      21 crew-push        a gate start with no skip list at AGENTS.md:5, AGENTS.md:7 (a plain git push no-mistakes, "
            "a bare gate run or a bare rule line) runs the gate's agent steps, "
            "and its test step can stop for an approval: run the gate with the crew skip list "
            "pr,document,ci,test,intent,review,push, then push to origin"))

    def test_a_plain_gate_push_in_claude_md_is_a_gap_too(self):
        work = self.rule_file("CLAUDE.md", "Conventional Commits.\n" + PLAIN)
        self.assertIn(" a gate start with no skip list at CLAUDE.md:6, CLAUDE.md:8 (", self.crew_push(work))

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

    def test_a_short_skip_list_after_intent_file_is_a_gap_until_apply_widens_it(self):
        """Intent: LIS-8, praiselineup-backend's line puts --intent-file before --skip and passed unchecked."""
        work = self.rule_file("AGENTS.md", "- Run `no-mistakes axi run --intent-file <file> --skip pr,document,ci,test`, then `git push origin <branch>`.\n")
        self.assertEqual(self.crew_push(work), "GAP      21 crew-push        the crew skip list at AGENTS.md:1 leaves out "
                                               "intent,review,push: run baseline apply . to widen it")
        baseline(work, "apply")
        self.assertEqual((work / "AGENTS.md").read_text().splitlines()[0],
                         "- Run `no-mistakes axi run --intent-file <file> --skip pr,document,ci,test,intent,review,push`, then `git push origin <branch>`.")

    def test_a_gate_run_or_rule_line_with_no_skip_list_is_a_gap(self):
        """Intent: the baseline's own rule line was bare, `through the gate: no-mistakes`."""
        text = ("- Run the quick check, then push once through the gate: no-mistakes.\n"
                "- Gate: `no-mistakes axi run --intent-file <file>`.\n")
        work = self.rule_file("AGENTS.md", text)
        self.assertIn(" a gate start with no skip list at AGENTS.md:1, AGENTS.md:2 (", self.crew_push(work))

    def test_a_bare_gate_command_in_the_profile_is_a_gap(self):
        work = self.rule_file("AGENTS.md", "# Notes\n")
        (work / ".baseline").mkdir()
        (work / ".baseline" / "profile.json").write_text('{"gate_command": "no-mistakes"}\n')
        self.assertEqual(self.crew_push(work), "GAP      21 crew-push        .baseline/profile.json gate_command starts the gate "
                                               "without the full crew skip list: remove it to use the default")

    def test_apply_writes_the_full_crew_flow_into_the_rule_line_and_check_passes(self):
        """Intent: every project's rule line names the full crew push, then git push origin <branch>."""
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        line = next(l for l in (work / "AGENTS.md").read_text().splitlines() if "push once through the gate" in l)
        self.assertEqual(line, "- Run the quick check, then push once through the gate: "
                               "`no-mistakes axi run --intent-file <file> --skip pr,document,ci,test,intent,review,push`, "
                               "then `git push origin <branch>`.")
        self.assertTrue(self.crew_push(work).startswith("PASS     21 crew-push "))

    def test_another_tools_skip_flag_is_not_a_crew_list_and_apply_leaves_it_alone(self):
        """Intent: review finding, a --skip on git rebase or cargo test is not the gate's and must stay as written."""
        text = "- If it conflicts, run `git rebase --skip` to drop it.\n- Run `cargo test -- --skip slow_tests`.\n"
        work = self.rule_file("AGENTS.md", text)
        self.assertTrue(self.crew_push(work).startswith("PASS     21 crew-push "))
        baseline(work, "apply")
        self.assertEqual((work / "AGENTS.md").read_text().split("<!-- baseline:start")[0], text)
