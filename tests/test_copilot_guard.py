"""The Copilot preToolUse guard, run as Copilot runs it: the tool call as JSON on stdin, a deny as exit 2 and a decision on stdout.

Intent source: the approved BASE-66 part work-projects, rule 4 for a work project: the guard refuses --no-verify,
force pushes and core.hooksPath changes, with the alias, line-continuation and quoted-command forms PR #155's guard covered,
so the pre-push and commit-msg hooks cannot be skipped by the agent.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

from tests.fixtures import ROOT, run

GUARD = ROOT / "hooks" / "copilot-guard.py"


def call(command, tool="bash", key="command"):
    return json.dumps({"tool_name": tool, "tool_input": {key: command}})


def guard(payload):
    return run(ROOT, sys.executable, "-I", "-B", str(GUARD), input=payload)


class Refused(unittest.TestCase):
    CASES = {  # noqa: RUF012
        "no-verify last": "git push origin feature/PROJ-1-a --no-verify",
        "no-verify first": "git push --no-verify origin feature/PROJ-1-a",
        "abbreviated option": "git push --no-v origin x",
        "force": "git push -f origin x",
        "force clustered": "git push -uf origin x",
        "force with lease": "git push --force-with-lease origin x",
        "force refspec": "git push origin +feature/PROJ-1-a",
        "mirror": "git push --mirror origin",
        "global hooks path": "git -c core.hooksPath=/dev/null push origin x",
        "config hooks path": "git config core.hooksPath /tmp/hooks",
        "hooks path outside git config": "GIT_CONFIG_PARAMETERS=\"'core.hooksPath=/dev/null'\" git push origin x",
        "alias for push": "git config alias.p 'push --no-verify'",
        "shell alias": "git -c alias.p='!git push --no-verify' p origin x",
        "alias from a variable": "git -c alias.p=\"$X\" p origin x",
        "after a separator": "echo done; git push --no-verify origin x",
        "inside bash -c": "bash -c \"git push origin x --no-verify\"",
        "bash line continuation": "git push origin x \\\n  --no-verify",
        "powershell line continuation": "git push origin x `\n  --no-verify",
        "git exe": "git.exe push --no-verify origin x",
        "commit without the hook": "git commit --no-verify -m 'PROJ-1 x'",
        "commit short form": "git commit -n -m 'PROJ-1 x'",
        "commit short form before the message": "git commit -nm 'PROJ-1 x'",
        "commit short form after another flag": "git commit -an -m 'PROJ-1 x'",
        "commit short form in a longer cluster": "git commit -anm 'PROJ-1 x'",
    }

    def test_each_form_is_denied_with_exit_2_and_a_reason_the_agent_is_shown(self):
        for name, command in self.CASES.items():
            with self.subTest(name):
                result = guard(call(command))
                self.assertEqual(result.returncode, 2, result.stdout)
                decision = json.loads(result.stdout)
                self.assertEqual(decision["permissionDecision"], "deny")
                self.assertEqual(decision["hookSpecificOutput"]["permissionDecision"], "deny")
                self.assertTrue(decision["permissionDecisionReason"].startswith("baseline: refused: "))
                self.assertIn("baseline: refused: ", result.stderr)

    def test_a_command_inside_a_json_string_is_read_too(self):
        wrapped = json.dumps({"tool_name": "bash", "tool_input": json.dumps({"command": "git push --no-verify"})})
        self.assertEqual(guard(wrapped).returncode, 2)

    def test_the_refusal_tells_the_agent_to_stop_and_never_to_push(self):
        reason = json.loads(guard(call("git push --no-verify")).stdout)["permissionDecisionReason"]
        self.assertIn("Stop and ask the owner", reason)
        self.assertNotIn("Push without", reason)

    def test_the_reason_names_what_was_refused(self):
        self.assertIn("--no-verify skips the pre-push hook", json.loads(guard(call("git push --no-verify")).stdout)["permissionDecisionReason"])
        self.assertIn("force push", json.loads(guard(call("git push -f")).stdout)["permissionDecisionReason"])
        self.assertIn("core.hooksPath", json.loads(guard(call("git config core.hooksPath x")).stdout)["permissionDecisionReason"])


class Allowed(unittest.TestCase):
    CASES = {  # noqa: RUF012
        "a plain push": call("git push origin feature/PROJ-1-a"),
        "a push with upstream": call("git push -u origin feature/PROJ-1-a"),
        "a keyed commit": call("git commit -m 'PROJ-1 - Add totals'"),
        "a commit that stages tracked files": call("git commit -am 'PROJ-1 - Add totals'"),
        "the hook path the project commits": call("git config core.hooksPath .githooks"),
        "reading the hook path": call("git config --get core.hooksPath"),
        "a comment after the command": call("git push origin x # never --no-verify"),
        "a file edit that mentions the words": json.dumps({"tool_name": "edit", "tool_input": {"path": "NOTES.md", "content": "git push --no-verify is refused"}}),
        "a command that is not git": call("mvn -B -q verify"),
        "input that is not JSON and holds no git": "just text",
    }

    def test_each_is_allowed_with_exit_0_and_nothing_on_stdout(self):
        for name, payload in self.CASES.items():
            with self.subTest(name):
                result = guard(payload)
                self.assertEqual((result.returncode, result.stdout), (0, ""))


class AgentCommitsAtWork(unittest.TestCase):
    """The owner's words: nothing commits, pushes or opens a pull request by itself in a work project."""

    def folder(self, work):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        profile = Path(tmp.name) / ".baseline" / "profile.json"
        profile.parent.mkdir()
        profile.write_text(json.dumps({"work": work}))
        (Path(tmp.name) / "src").mkdir()
        return tmp.name

    def call_in(self, folder, command):
        return guard(json.dumps({"tool_name": "bash", "tool_input": {"command": command}, "cwd": folder}))

    def test_a_plain_commit_or_push_is_refused_in_a_work_project_even_from_a_subfolder(self):
        work = self.folder(True)
        for command in ("git commit -m 'PROJ-1 - Add totals'", "git commit -am 'PROJ-1 x'", "git push origin feature/PROJ-1-a",
                        "git add -A && git commit -m 'PROJ-1 x'", "bash -c \"git push\"",
                        "git merge develop", "git pull --rebase", "git rebase main", "git revert HEAD",
                        "git cherry-pick abc1234", "git am fix.patch"):
            for folder in (work, work + "/src"):
                with self.subTest(command=command, folder=folder[-4:]):
                    result = self.call_in(folder, command)
                    self.assertEqual(result.returncode, 2, result.stdout)
                    reason = json.loads(result.stdout)["permissionDecisionReason"]
                    self.assertIn("never runs git", reason)
                    self.assertIn("Stop and ask the owner", reason)

    def test_a_payload_without_a_folder_uses_the_folder_the_hook_starts_in(self):
        work = self.folder(True)
        payload = json.dumps({"tool_name": "bash", "tool_input": {"command": "git commit -m 'PROJ-1 x'"}})
        result = run(Path(work), sys.executable, "-I", "-B", str(GUARD), input=payload)
        self.assertEqual(result.returncode, 2, result.stdout)

    def test_other_git_commands_are_allowed_in_a_work_project(self):
        work = self.folder(True)
        for command in ("git status", "git diff --stat", "git log --oneline -5", "git add -- README.md", "git switch -c x"):
            with self.subTest(command=command):
                self.assertEqual(self.call_in(work, command).returncode, 0)

    def test_the_same_commands_are_allowed_where_the_profile_does_not_say_work(self):
        for folder in (self.folder(False), tempfile.gettempdir()):
            for command in ("git commit -m 'x'", "git push origin x", "git merge develop", "git pull", "git rebase main"):
                with self.subTest(command=command):
                    self.assertEqual(self.call_in(folder, command).returncode, 0)


if __name__ == "__main__":
    unittest.main()
