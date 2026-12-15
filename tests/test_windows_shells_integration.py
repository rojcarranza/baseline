"""Baseline on a Windows PC in Git Bash and in Ubuntu on WSL.

Intent source: the owner's ask to run baseline from Git Bash and Ubuntu on WSL. A clone made with core.autocrlf=true runs,
the command starts where only `python` exists or `python3` is the Microsoft Store stub, apply keeps the hook
shims in LF, and doctor names the Python and the shell, finds the command where Git Bash finds it, and warns
about a WSL working copy on a Windows drive and a lint tool that is a Windows program.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path
from unittest import mock

from baselinelib import doctor
from tests.fixtures import BASELINE, ROOT, SYSTEM_ENV, baseline, make, run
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
        # Started the way a PATH install starts it; Python itself reads CRLF source without complaint.
        helped = run(clone, "sh", str(clone / "bin" / "baseline"), "help")
        self.assertEqual(helped.stdout.splitlines()[0], FIRST_LINE)
        # With no refs on stdin the hook has nothing to judge; under CRLF sh stops at `then\r` before that.
        hook = run(clone, "sh", str(clone / "hooks" / "pre-push"), "origin", "url")
        self.assertEqual((hook.returncode, hook.stderr), (0, ""))


class Launcher(Sandbox):
    def stub(self, folder, name, body):
        path = folder / name
        path.write_bytes(("#!/bin/sh\n" + body + "\n").encode())
        path.chmod(0o755)

    def start(self, folder):
        return subprocess.run([shutil.which("sh"), str(BASELINE), "help"], capture_output=True, text=True, check=False,
                              stdin=subprocess.DEVNULL, env={"PATH": str(folder), "HOME": str(self.tmp), "USERPROFILE": str(self.tmp), **SYSTEM_ENV})

    def test_starts_on_python_when_python3_is_the_store_stub(self):
        stubs = self.tmp / "bin"
        stubs.mkdir()
        # The Microsoft Store alias for a missing Python prints a hint and exits non-zero.
        self.stub(stubs, "python3", 'echo "Python was not found; run without arguments to install from the Microsoft Store" >&2\nexit 49')
        self.stub(stubs, "python", 'exec "%s" "$@"' % Path(sys.executable).as_posix())
        result = self.start(stubs)
        self.assertEqual((result.returncode, result.stdout.splitlines()[:1], result.stderr), (0, [FIRST_LINE], ""))

    def test_a_python_that_fails_the_version_check_is_passed_over(self):
        stubs = self.tmp / "bin"
        stubs.mkdir()
        self.stub(stubs, "python3", "exit 1")
        self.stub(stubs, "py", 'exec "%s" "$@"' % Path(sys.executable).as_posix())
        result = self.start(stubs)
        self.assertEqual((result.returncode, result.stdout.splitlines()[:1], result.stderr), (0, [FIRST_LINE], ""))

    def test_py_is_never_handed_the_script_to_read_its_shebang(self):
        # py.exe reads a script's `#!/bin/sh` line as a Windows program path and fails with "Unable to create process".
        stubs = self.tmp / "bin"
        stubs.mkdir()
        self.stub(stubs, "py", 'case "$1" in -c) exec "%s" "$@" ;; *) echo "Unable to create process" >&2; exit 103 ;; esac'
                  % Path(sys.executable).as_posix())
        result = self.start(stubs)
        self.assertEqual((result.returncode, result.stdout.splitlines()[:1], result.stderr), (0, [FIRST_LINE], ""))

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

    def test_the_shim_is_committed_executable_even_where_git_ignores_file_modes(self):
        # Git for Windows sets core.fileMode=false, which stages a new file as 100644.
        work = make(self.tmp, "docs")
        run(work, "git", "config", "core.fileMode", "false")
        baseline(work, "apply")
        staged = run(work, "git", "ls-files", "-s", ".githooks/pre-push").stdout
        self.assertEqual(staged.split()[0], "100755")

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


class Utf8(Sandbox):
    def test_apply_keeps_a_right_double_quote_where_the_locale_is_not_utf8(self):
        # Windows Python 3.9 to 3.14 reads and writes cp1252 by default; the C locale without coercion is the same trap on POSIX.
        work = make(self.tmp, "docs")
        (work / "AGENTS.md").write_bytes("# Notes\nSay \u201chello\u201d to \u00e9l.\n".encode())
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: rules")
        env = {"LC_ALL": "C", "PYTHONCOERCECLOCALE": "0", "PYTHONUTF8": "0"}
        # Not baseline(): that starts Python with -I, which ignores these variables.
        result = run(work, sys.executable, "-B", str(BASELINE), "apply", env=env)
        self.assertIn("committed on chore/baseline-setup; nothing was pushed", result.stdout)
        self.assertIn("Say \u201chello\u201d to \u00e9l.\n", (work / "AGENTS.md").read_bytes().decode())


class Utf8Report(Sandbox):
    def test_a_failing_step_that_prints_a_tick_mark_is_reported_not_crashed_on(self):
        # Windows Python prints in the code page; the C locale without coercion is the same trap on POSIX.
        work = make(self.tmp, "docs")
        profile = {"lint_steps": {"ticks": "printf '\\342\\234\\223 checked\\n'; exit 1"}}
        (work / ".baseline").mkdir()
        (work / ".baseline" / "profile.json").write_bytes(json.dumps(profile).encode())
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: profile")
        env = {"LC_ALL": "C", "PYTHONCOERCECLOCALE": "0", "PYTHONUTF8": "0"}
        result = run(work, sys.executable, "-B", str(BASELINE), "lint", ".", env=env)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("fail: step ticks exited 1 without naming a file and line\n  \u2713 checked\n", result.stdout)


class DoctorSystem(Sandbox):
    def test_names_the_python_and_the_shell_it_found(self):
        lines = doctor.environment("Git Bash")
        self.assertEqual(lines[0], "using    %-20s %s (%d.%d.%d)" % ("python", sys.executable, *sys.version_info[:3]))
        self.assertTrue(lines[1].startswith("using    shell                %s (Git Bash)" % shutil.which("sh")))

    def test_a_wsl_copy_on_a_windows_drive_and_a_windows_lint_tool_each_warn(self):
        found = doctor.warnings("WSL", "/mnt/c/Users/me/app", {"shellcheck": "/mnt/c/ProgramData/chocolatey/bin/shellcheck",
                                                               "ruff": "/home/me/.local/bin/ruff", "eslint": None})
        folder = ("warning  working copy /mnt/c/Users/me/app is on a Windows drive: git, the tests and file modes are slow "
                  "or wrong there; clone the project under your Linux home folder instead")
        tool = ("warning  shellcheck resolves to the Windows program /mnt/c/ProgramData/chocolatey/bin/shellcheck: "
                "install the Linux one in WSL so it reads LF files and Linux paths")
        self.assertEqual(found, [folder, tool])

    def test_a_linux_home_copy_with_linux_tools_and_every_other_system_warn_of_nothing(self):
        windows = {"shellcheck": "/mnt/c/x/shellcheck"}
        self.assertEqual(doctor.warnings("WSL", "/home/me/app", {"ruff": "/usr/bin/ruff"}), [])
        self.assertEqual(doctor.warnings("Linux", "/mnt/c/x", windows), [])
        self.assertEqual(doctor.warnings("Git Bash", "/c/Users/me/app", {"shellcheck": "/c/ProgramData/shellcheck"}), [])

    def baseline_on_path(self, folder):
        found = baseline(self.tmp, "doctor", env={"PATH": str(folder), "HOME": str(self.tmp), "USERPROFILE": str(self.tmp)})
        return [line for line in found.stdout.splitlines() if " baseline on PATH " in line]

    def test_the_command_the_readme_puts_on_path_is_present(self):
        # Intent: in Git Bash, doctor said baseline was missing from PATH while command -v found it, because Windows
        # Python finds a command only with an extension such as .exe and the command has none. The install lines in
        # docs/work.md and docs/install.md clone the project into ~/.baseline and put its bin folder on PATH.
        folder = self.tmp / ".baseline" / "bin"
        folder.mkdir(parents=True)
        shutil.copy2(BASELINE, folder / "baseline")
        self.assertEqual(self.baseline_on_path(folder), ["present  baseline on PATH     %s" % (folder / "baseline")])

    def test_a_file_named_baseline_that_git_bash_does_not_count_as_executable_is_missing(self):
        # Intent: the same bug's other side; a plain text file with no extension, which Git Bash's test -x says is not
        # executable, is not the command.
        folder = self.tmp / "notes"
        folder.mkdir()
        (folder / "baseline").write_bytes(b"baseline notes, not a program\n")
        self.assertEqual(self.baseline_on_path(folder),
                         ["missing  baseline on PATH     run install.sh from the baseline project's README"])

    def test_wsl_is_named_from_its_environment(self):
        # Intent: a WSL run where doctor said Linux; it must say WSL.
        with mock.patch.dict("os.environ", {"WSL_DISTRO_NAME": "Ubuntu"}):
            self.assertEqual(doctor.system(), "WSL")
