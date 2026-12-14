"""Baseline on a Windows PC in Git Bash and in Ubuntu on WSL.

Intent source: the approved plan's part windows-shells (BASE-66): a clone made with core.autocrlf=true runs,
the command starts where only `python` exists or `python3` is the Microsoft Store stub, apply keeps the hook
shims in LF, and doctor names the Python and the shell and warns about a WSL working copy on a Windows drive
and a lint tool that is a Windows program.
"""
import shutil
import subprocess
import sys
from pathlib import Path
from unittest import mock

from baselinelib import doctor
from tests.fixtures import BASELINE, ROOT, baseline, make, run
from tests.test_baseline import Sandbox

FIRST_LINE = "baseline - one standard setup for personal projects"
# The files a clone runs or reads as text: the hook, the shim, the command, the test entry, a sample's report.
SHELL_FILES = ["hooks/pre-push", "templates/pre-push.shim", "bin/baseline", "scripts/gate", ".githooks/pre-push",
               "tests/expected/go.check.txt"]


class CrlfClone(Sandbox):
    def test_a_clone_made_with_autocrlf_true_still_runs_the_command_and_the_hook(self):
        clone = self.tmp / "clone"
        made = run(self.tmp, "git", "-c", "core.autocrlf=true", "clone", "-q", "--no-hardlinks", str(ROOT), str(clone))
        self.assertEqual(made.returncode, 0, made.stderr)
        crlf = [rel for rel in SHELL_FILES if b"\r" in (clone / rel).read_bytes()]
        self.assertEqual(crlf, [])
        helped = run(clone, sys.executable, "-I", "-B", str(clone / "bin" / "baseline"), "help")
        self.assertEqual(helped.stdout.splitlines()[0], FIRST_LINE)
        # With no refs on stdin the hook has nothing to judge; a CRLF interpreter line fails it before that.
        hook = run(clone, "sh", str(clone / "hooks" / "pre-push"), "origin", "url")
        self.assertEqual((hook.returncode, hook.stderr), (0, ""))


class Launcher(Sandbox):
    def stub(self, folder, name, body):
        path = folder / name
        path.write_bytes(("#!/bin/sh\n" + body + "\n").encode())
        path.chmod(0o755)

    def start(self, folder):
        return subprocess.run([shutil.which("sh"), str(BASELINE), "help"], capture_output=True, text=True, check=False,
                              stdin=subprocess.DEVNULL, env={"PATH": str(folder)})

    def test_starts_on_python_when_python3_is_the_store_stub(self):
        stubs = self.tmp / "bin"
        stubs.mkdir()
        # The Microsoft Store alias for a missing Python prints a hint and exits non-zero.
        self.stub(stubs, "python3", 'echo "Python was not found; run without arguments to install from the Microsoft Store" >&2\nexit 49')
        self.stub(stubs, "python", 'exec "%s" "$@"' % Path(sys.executable).as_posix())
        result = self.start(stubs)
        self.assertEqual((result.returncode, result.stdout.splitlines()[0], result.stderr), (0, FIRST_LINE, ""))

    def test_a_python_that_fails_the_version_check_is_passed_over(self):
        stubs = self.tmp / "bin"
        stubs.mkdir()
        self.stub(stubs, "python3", "exit 1")
        self.stub(stubs, "py", 'exec "%s" "$@"' % Path(sys.executable).as_posix())
        result = self.start(stubs)
        self.assertEqual((result.returncode, result.stdout.splitlines()[0]), (0, FIRST_LINE))

    def test_no_usable_python_says_what_was_tried(self):
        stubs = self.tmp / "bin"
        stubs.mkdir()
        self.stub(stubs, "python3", "exit 49")
        result = self.start(stubs)
        message = "baseline: no Python 3.9 or newer found (tried python3, python and py). Install Python, then run baseline again.\n"
        self.assertEqual((result.returncode, result.stdout, result.stderr), (1, "", message))


class ApplyGitattributes(Sandbox):
    def test_apply_keeps_the_hook_shims_in_lf_and_a_second_run_changes_nothing(self):
        work = make(self.tmp, "docs")
        first = baseline(work, "apply")
        self.assertIn("wrote .gitattributes\n", first.stdout)
        self.assertEqual((work / ".gitattributes").read_bytes(), b".githooks/* text eol=lf\n")
        self.assertEqual(run(work, "git", "ls-files", ".gitattributes").stdout, ".gitattributes\n")
        second = baseline(work, "apply")
        self.assertEqual(second.stdout.splitlines()[0], "nothing to do: every piece apply writes is already in place")

    def test_an_existing_line_is_kept_and_a_file_without_one_gets_it_on_its_own_line(self):
        for name, before, after in (
                ("covered", "* text=auto eol=lf\n", "* text=auto eol=lf\n"),
                ("own-line", "*.png binary\n.githooks/* eol=lf\n", "*.png binary\n.githooks/* eol=lf\n"),
                ("no-newline", "*.png binary", "*.png binary\n.githooks/* text eol=lf\n"),
                ("other-eol", "* text=auto\n", "* text=auto\n.githooks/* text eol=lf\n")):
            with self.subTest(case=name):
                parent = self.tmp / name
                parent.mkdir()
                work = make(parent, "docs")
                (work / ".gitattributes").write_bytes(before.encode())
                run(work, "git", "add", "-A")
                run(work, "git", "commit", "-qm", "chore: attributes")
                baseline(work, "apply")
                self.assertEqual((work / ".gitattributes").read_bytes(), after.encode())


class DoctorSystem(Sandbox):
    def test_names_the_python_and_the_shell_it_found(self):
        lines = doctor.environment("Git Bash")
        self.assertEqual(lines[0], "using    %-20s %s (%d.%d.%d)" % ("python", sys.executable, *sys.version_info[:3]))
        self.assertTrue(lines[1].startswith("using    shell                %s (Git Bash)" % shutil.which("sh")))

    def test_a_wsl_copy_on_a_windows_drive_and_a_windows_lint_tool_each_warn(self):
        found = doctor.warnings("WSL", "/mnt/c/Users/me/app", {"shellcheck": "/mnt/c/ProgramData/chocolatey/bin/shellcheck.exe",
                                                               "ruff": "/home/me/.local/bin/ruff", "eslint": None})
        folder = ("warning  working copy /mnt/c/Users/me/app is on a Windows drive: git, the tests and file modes are slow "
                  "or wrong there; clone the project under your Linux home folder instead")
        tool = ("warning  shellcheck resolves to the Windows program /mnt/c/ProgramData/chocolatey/bin/shellcheck.exe: "
                "install the Linux one in WSL so it reads LF files and Linux paths")
        self.assertEqual(found, [folder, tool])

    def test_a_linux_home_copy_with_linux_tools_and_every_other_system_warn_of_nothing(self):
        windows = {"shellcheck": "/mnt/c/x/shellcheck.exe"}
        self.assertEqual(doctor.warnings("WSL", "/home/me/app", {"ruff": "/usr/bin/ruff"}), [])
        self.assertEqual(doctor.warnings("Linux", "/mnt/c/x", windows), [])
        self.assertEqual(doctor.warnings("Git Bash", "/c/Users/me/app", {"shellcheck": "/c/ProgramData/shellcheck.exe"}), [])

    def test_wsl_is_named_from_its_environment(self):
        # Intent: AGS-108's WSL run - doctor must say WSL, not Linux.
        with mock.patch.dict("os.environ", {"WSL_DISTRO_NAME": "Ubuntu"}):
            self.assertEqual(doctor.system(), "WSL")
