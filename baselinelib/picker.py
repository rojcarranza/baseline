"""The test picker: run only the tests a change reaches, inside the project's time budget.

A test reaches a changed file when its text names that file: its path, its file name, or its
name without the extension as a whole word. Go tests also reach every file of their own package, and a Java test named like a class (OrderServiceTest, OrderServiceIT) reaches it.
Imports are never followed further; the nightly full suite catches what this misses.
"""
import fnmatch
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
from pathlib import PurePosixPath

from .project import UsageError, git

BASES = ("origin/HEAD", "origin/main", "origin/master", "main", "master")
# A change to any of these can move every test, so it runs the full suite.
SHARED = (
    "package.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lockb", "tsconfig*.json",
    "vitest.config.*", "vite.config.*", "jest.config.*", "playwright.config.*", "go.mod", "go.sum",
    "Package.swift", "Package.resolved", "*.xcodeproj/*", "*.xcworkspace/*", "*.xctestplan",
    "pyproject.toml", "setup.cfg", "setup.py", "requirements*.txt", "conftest.py", "Makefile",
    "Cargo.toml", "Cargo.lock", "pom.xml", ".mvn/*", "maven.config", "junit-platform.properties", ".baseline/profile.json",
)
# A file in one of these folders that is not itself a test is a helper or fixture other tests share.
TEST_FOLDERS = {"tests", "test", "__tests__", "spec", "specs", "testdata", "fixtures", "__fixtures__", "__mocks__", "e2e"}
PLACEHOLDERS = ("{files}", "{dirs}", "{modules}", "{only}", "{classes}", "{tests}")
EDITED_ROUNDS = 3
# A change that edits more test files than this runs them apart in this many groups, not one run each: every run
# pays the runner's full setup, so one run per file made a wide test edit cost hours.
MAX_ALONE_RUNS = 10
# Windows Python has no SIGHUP, no process groups and no /bin/sh, so runs there take their own path.
WINDOWS = os.name == "nt"


def problems(profile):
    """What is wrong with the profile's picker block, as sentences; empty when it can run."""
    block = profile.get("picker")
    if not isinstance(block, dict):
        return ["the profile has no picker block: add picker to .baseline/profile.json"]
    found = []
    for key in ("test_files", "shared"):
        value = block.get(key, [] if key == "shared" else None)
        if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value) or (key == "test_files" and not value):
            found.append("picker.%s must be a list of file patterns" % key)
    for key in ("run", "run_all"):
        if not isinstance(block.get(key), str) or not block[key].strip():
            found.append("picker.%s must be a command" % key)
    if isinstance(block.get("run"), str) and not any(p in block["run"] for p in PLACEHOLDERS):
        found.append("picker.run must name the tests with one of %s" % ", ".join(PLACEHOLDERS))
    budget = block.get("budget_seconds")
    if isinstance(budget, bool) or not isinstance(budget, (int, float)) or budget <= 0:
        found.append("picker.budget_seconds must be a number of seconds above 0")
    return found


def _matches(rel, patterns):
    """fnmatch's * also crosses /; a pattern with no / matches the file name in any folder."""
    name = PurePosixPath(rel).name
    return any(fnmatch.fnmatchcase(rel if "/" in p else name, p) for p in patterns)


def _base(root, base):
    """The first of the named base or the default bases that resolves, or None."""
    tried = [base] if base else list(BASES)
    return next((r for r in tried if git(root, "rev-parse", "--verify", "--quiet", r + "^{commit}", check=False).returncode == 0), None), tried


def settings_for(project, base):
    """Return (picker block, where it came from).

    The block comes from the base branch, so a change cannot loosen its own gate by editing its count,
    patterns or budget; the branch's own block is used only while the base has none.
    """
    # A broken block on this branch fails its own run, even though main's block decides it; once merged,
    # it would otherwise stop every later run, the repair included.
    if project.profile().get("picker") is not None:
        found = problems(project.profile())
        if found:
            raise UsageError("the picker block on this branch: %s" % "; ".join(found))
    ref, _ = _base(project.root, base)
    if ref is not None:
        shown = git(project.root, "show", "%s:.baseline/profile.json" % ref, check=False)
        try:
            block = json.loads(shown.stdout).get("picker") if shown.returncode == 0 else None
        except (ValueError, AttributeError):
            block = None
        if block is not None:
            found = problems({"picker": block})
            if found:
                raise UsageError("the picker block on %s: %s" % (ref, "; ".join(found)))
            return block, "settings from %s" % ref
    found = problems(project.profile())
    if found:
        raise UsageError("; ".join(found))
    where = ("%s has no picker block" % ref) if ref else "no base branch resolves"
    return project.profile()["picker"], "settings from this branch: %s" % where


def read_change(root, base):
    """Return (base used, changed paths) or (None, reason) when the change cannot be read."""
    ref, tried = _base(root, base)
    if ref is None:
        return None, "no base branch resolves (tried %s)" % ", ".join(tried)
    fork = git(root, "merge-base", "HEAD", ref, check=False)
    if fork.returncode != 0:
        return None, "this branch shares no history with %s" % ref
    lists = (
        ("diff", "--name-only", "--no-renames", "-z", fork.stdout.strip(), "HEAD"),
        ("diff", "--name-only", "--no-renames", "-z", "HEAD"),
        ("ls-files", "--others", "--exclude-standard", "-z"),
    )
    paths = set()
    for args in lists:
        result = git(root, *args, check=False)
        if result.returncode != 0:
            return None, "git %s failed: %s" % (args[0], result.stderr.strip())
        paths.update(n for n in result.stdout.split("\0") if n)
    return ref, sorted(paths)


def _names(rel):
    """How a test can name a changed file: (substrings, whole words)."""
    path = PurePosixPath(rel)
    words = {path.name.split(".")[0]} - {""}
    if path.name.split(".")[0] in ("index", "__init__", "mod") and path.parent.name:
        words.add(path.parent.name)
    return (rel, path.name), words


def _java_stem(test):
    """The class a Java test is named for: OrderServiceTest, OrderServiceTests and OrderServiceIT give OrderService."""
    return re.sub(r"(Tests?|ITCase|IT)$", "", PurePosixPath(test).stem)


def _reads(test, text, changed):
    """The first changed file this test names, or None."""
    for rel in changed:
        if rel.endswith(".go") and test.endswith("_test.go"):
            folder = str(PurePosixPath(rel).parent)
            if str(PurePosixPath(test).parent) == folder or (folder != "." and folder in text):
                return rel
        if rel.endswith(".java") and test.endswith(".java") and _java_stem(test) == PurePosixPath(rel).stem:
            return rel
        subs, words = _names(rel)
        if any(s in text for s in subs) or any(re.search(r"(?<![\w$])%s(?![\w$])" % re.escape(w), text) for w in words):
            return rel
    return None


def select(project, settings, changed):
    """Return (shared file or None, edited tests, [(test, reason)] picked, count of all tests)."""
    globs = settings["test_files"]
    files = set(project.files())
    # A helper cargo builds no test from is not a test, and a change to it can move every test.
    tests = [f for f in sorted(files) if _matches(f, globs) and not _rust_helper(f, files)]
    for rel in changed:
        folders = PurePosixPath(rel).parts[:-1]
        in_test_folder = any(p in TEST_FOLDERS or p.endswith("Tests") for p in folders)
        if _matches(rel, SHARED + tuple(settings.get("shared", []))) or _rust_helper(rel, files) \
                or (in_test_folder and not _matches(rel, globs)):
            return rel, [t for t in tests if t in changed], [], len(tests)
    edited = [t for t in tests if t in changed]
    picked = [(t, "edited") for t in edited]
    others = [rel for rel in changed if rel not in edited]
    for test in tests:
        if test in edited:
            continue
        try:
            text = (project.root / test).read_text(encoding="utf-8", errors="replace")
        except OSError:
            picked.append((test, "could not be read, so it runs"))
            continue
        rel = _reads(test, text, others)
        if rel:
            picked.append((test, "reads " + rel))
    return None, edited, picked, len(tests)


def _swift_classes(text):
    """Test classes and suites declared at the top level of a Swift file; empty when it declares none."""
    found, previous = [], ""
    for line in text.splitlines():
        match = re.match(r"(?:(?:@\w+(?:\([^)]*\))?|public|internal|final|open)\s+)*(?:class|struct)\s+(\w+)([^{]*)", line)
        if match and (("XCTestCase" in match.group(2)) or match.group(1).endswith(("Tests", "Test"))
                      or previous.startswith("@Suite") or line.startswith("@Suite")):
            found.append(match.group(1))
        if line.strip():
            previous = line.strip()
    return found


def _target(rel):
    """The Xcode test target: the innermost folder named like one (AppTests, AppUITests), else the top folder."""
    folders = PurePosixPath(rel).parts[:-1]
    return next((p for p in reversed(folders) if p.endswith("Tests")), folders[0] if folders else "")


def _rust_targets(files):
    """The cargo test targets of the picked files: tests/name.rs is target name, and a file in a folder
    of tests/ is the folder's target, which select only picks when the folder holds a main.rs."""
    found = []
    for rel in files:
        parts = PurePosixPath(rel).parts
        if "tests" in parts[:-1]:
            found.append(PurePosixPath(parts[parts.index("tests") + 1]).stem)
    return list(dict.fromkeys(found))


def _rust_helper(rel, files):
    """A Rust file in a folder of tests/ whose folder has no main.rs: cargo builds no test target from it, so it is
    a helper such as tests/common/mod.rs, shared setup that runs the whole suite."""
    parts = PurePosixPath(rel).parts
    if not rel.endswith(".rs") or "tests" not in parts[:-2]:
        return False
    folder = "/".join(parts[:parts.index("tests") + 2])
    return folder + "/main.rs" not in files

def fill(root, template, files):
    """Put the picked tests into a command: paths, Go packages, Python modules, Xcode -only-testing arguments, Java class names or cargo --test targets."""
    def only():
        args = []
        for rel in files:
            try:
                text = (root / rel).read_text(encoding="utf-8", errors="replace")
            except OSError:
                text = ""
            # A file with no test type, such as one of top-level @Test functions, runs its whole target.
            classes = _swift_classes(text)
            args += ["-only-testing:%s/%s" % (_target(rel), c) for c in classes] or ["-only-testing:" + _target(rel)]
        return list(dict.fromkeys(args))

    values = {
        "{files}": lambda: list(files),
        "{dirs}": lambda: sorted({"./" + str(PurePosixPath(f).parent) if "/" in f else "." for f in files}),
        "{modules}": lambda: [str(PurePosixPath(f).with_suffix("")).replace("/", ".") for f in files],
        "{only}": only,
        # Surefire's -Dtest takes one comma-separated list of class names.
        "{classes}": lambda: [",".join(PurePosixPath(f).stem for f in files)],
        "{tests}": lambda: [w for t in _rust_targets(files) for w in ("--test", t)],
    }
    for placeholder, value in values.items():
        if placeholder in template:
            template = template.replace(placeholder, " ".join(shlex.quote(v) for v in value()))
    return template


def plan(project, settings, base):
    """Return (lines that say what was chosen and why, [(label, command)] in run order)."""
    ref, change = read_change(project.root, base)
    root, lines, runs = project.root, [], []
    if ref is None:
        lines.append("tests: runs everything: the change could not be read: %s" % change)
        return lines, [("the full suite", settings["run_all"])]
    lines.append("tests: change against %s: %s" % (ref, _count(len(change), "file")))
    if not change:
        lines.append("tests: runs everything: the change is empty")
        return lines, [("the full suite", settings["run_all"])]
    shared, edited, picked, total = select(project, settings, change)
    if shared:
        lines.append("tests: runs everything: %s is shared setup" % shared)
        runs.append(("the full suite", settings["run_all"]))
    elif not picked:
        lines.append("tests: no test reads this change; nothing to run")
        return lines, []
    else:
        lines.append("tests: picked %d of %d test files" % (len(picked), total))
        lines += ["  %s: %s" % pair for pair in picked]
        label = "round 1 of %d, edited and reading tests" % EDITED_ROUNDS if edited else "once"
        runs.append((label, fill(root, settings["run"], [t for t, _ in picked])))
    for number in range(2, EDITED_ROUNDS + 1) if edited else ():
        runs.append(("round %d of %d, edited tests" % (number, EDITED_ROUNDS), fill(root, settings["run"], edited)))
    if len(edited) <= MAX_ALONE_RUNS:
        for test in edited:
            runs.append(("alone, " + test, fill(root, settings["run"], [test])))
    else:
        lines.append("tests: %d edited tests run apart in %d groups, not one by one" % (len(edited), MAX_ALONE_RUNS))
        for number, group in enumerate(_groups(edited, MAX_ALONE_RUNS), 1):
            runs.append(("apart, group %d of %d" % (number, MAX_ALONE_RUNS), fill(root, settings["run"], group)))
    return lines, runs


def _groups(items, count):
    """Split items, in order, into count runs of near-equal size (the first ones one longer)."""
    size, extra = divmod(len(items), count)
    groups, start = [], 0
    for number in range(count):
        end = start + size + (1 if number < extra else 0)
        groups.append(items[start:end])
        start = end
    return groups


def execute(root, runs, budget, out):
    """Run in order; stop at the first failure or at the budget. Nothing is retried."""
    start = time.monotonic()
    shell = _shell()
    # A cancelled gate run stops this program with SIGTERM or SIGHUP; exiting through Python runs the
    # finally below, so the runner does not outlive the working copy the gate then removes.
    handlers = {s: signal.signal(s, _exit_on) for s in _stop_signals()}
    try:
        for label, command in runs:
            out("run %s: %s" % (label, command))
            left = budget - (time.monotonic() - start)
            if left <= 0:
                out("fail: the %g-second budget ran out before %s" % (budget, label))
                return 1
            sys.stdout.flush()
            process, stop = _start([shell, "-c", command], root)
            try:
                code = process.wait(timeout=left)
            except subprocess.TimeoutExpired:
                out("fail: stopped %s at the %g-second budget" % (label, budget))
                return 1
            finally:
                stop()
            if code != 0:
                out("fail: %s exited %d; later runs are skipped and nothing is retried" % (label, code))
                return 1
    finally:
        for number, handler in handlers.items():
            signal.signal(number, handler)
    out("tests: %s passed in %.0f of %g seconds" % (_count(len(runs), "run"), time.monotonic() - start, budget))
    return 0


def _shell():
    """The sh that runs the profile's commands: /bin/sh, or on Windows the one Git Bash puts on PATH."""
    if not WINDOWS:
        return "/bin/sh"
    found = shutil.which("sh")
    if found is None:
        raise UsageError("no sh on PATH to run the tests with: run baseline tests from Git Bash")
    return found


def _stop_signals():
    """The signals that stop a cancelled run: SIGTERM, and SIGHUP where the platform has it."""
    return [getattr(signal, name) for name in ("SIGTERM", "SIGHUP") if hasattr(signal, name)]


def _exit_on(number, frame):
    raise SystemExit(128 + number)


def _start(argv, root):
    """Start a run; return (process, stop), where stop() ends it and every process it started."""
    if WINDOWS:
        return _start_in_job(argv, root)
    # Its own session, so one kill ends the runner's children too, and Ctrl-C reaches only this program.
    process = subprocess.Popen(argv, cwd=str(root), stdin=subprocess.DEVNULL, start_new_session=True)
    return process, lambda: _kill_group(process)


def _kill_group(process):
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    process.wait()


def _start_in_job(argv, root):
    """Start a run inside a new Windows job object, which holds every process the run starts.

    The process starts suspended and joins the job before its first instruction, so nothing it starts
    escapes the job. The job ends its processes when its last handle closes, so a picker that is
    killed outright, which is how Windows cancels a program, takes its runner with it.
    """
    import ctypes
    from ctypes import wintypes

    CREATE_SUSPENDED, KILL_ON_JOB_CLOSE, EXTENDED_LIMIT_INFORMATION = 0x4, 0x2000, 9
    TERMINATE, SET_QUOTA, SUSPEND_RESUME = 0x0001, 0x0100, 0x0800
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    for name, result, args in (
        ("CreateJobObjectW", wintypes.HANDLE, (ctypes.c_void_p, wintypes.LPCWSTR)),
        ("SetInformationJobObject", wintypes.BOOL, (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)),
        ("OpenProcess", wintypes.HANDLE, (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)),
        ("AssignProcessToJobObject", wintypes.BOOL, (wintypes.HANDLE, wintypes.HANDLE)),
        ("TerminateJobObject", wintypes.BOOL, (wintypes.HANDLE, wintypes.UINT)),
        ("CloseHandle", wintypes.BOOL, (wintypes.HANDLE,)),
    ):
        function = getattr(kernel32, name)
        function.restype, function.argtypes = result, args
    # subprocess closes the new process's thread handle, so the whole process is resumed through ntdll.
    resume = ctypes.WinDLL("ntdll").NtResumeProcess
    resume.restype, resume.argtypes = ctypes.c_long, (wintypes.HANDLE,)

    class Limits(ctypes.Structure):
        # JOBOBJECT_EXTENDED_LIMIT_INFORMATION with its basic limits and I/O counters laid out flat.
        _fields_ = [(name, ctypes.c_int64) for name in ("PerProcessUserTimeLimit", "PerJobUserTimeLimit")] + [
            ("LimitFlags", ctypes.c_uint32), ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", ctypes.c_uint32),
            ("Affinity", ctypes.c_size_t), ("PriorityClass", ctypes.c_uint32), ("SchedulingClass", ctypes.c_uint32),
        ] + [(name, ctypes.c_uint64) for name in ("ReadOperations", "WriteOperations", "OtherOperations",
                                                  "ReadBytes", "WriteBytes", "OtherBytes")] + [
            (name, ctypes.c_size_t) for name in ("ProcessMemoryLimit", "JobMemoryLimit",
                                                 "PeakProcessMemoryUsed", "PeakJobMemoryUsed")]

    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    limits = Limits(LimitFlags=KILL_ON_JOB_CLOSE)
    if not kernel32.SetInformationJobObject(job, EXTENDED_LIMIT_INFORMATION, ctypes.byref(limits), ctypes.sizeof(limits)):
        error = ctypes.get_last_error()
        kernel32.CloseHandle(job)
        raise ctypes.WinError(error)
    process = subprocess.Popen(argv, cwd=str(root), stdin=subprocess.DEVNULL, creationflags=CREATE_SUSPENDED)
    handle = kernel32.OpenProcess(TERMINATE | SET_QUOTA | SUSPEND_RESUME, False, process.pid)
    try:
        if not handle or not kernel32.AssignProcessToJobObject(job, handle):
            raise ctypes.WinError(ctypes.get_last_error())
        status = resume(handle)
        if status:
            raise OSError("NtResumeProcess failed with status 0x%08x" % (status & 0xFFFFFFFF))
    except BaseException:
        # A process that never joined or never resumed would wait suspended forever.
        process.kill()
        process.wait()
        kernel32.CloseHandle(job)
        raise
    finally:
        if handle:
            kernel32.CloseHandle(handle)

    def stop():
        if not kernel32.TerminateJobObject(job, 1):
            process.kill()
        process.wait()
        kernel32.CloseHandle(job)
    return process, stop


def _count(number, noun):
    return "%d %s%s" % (number, noun, "" if number == 1 else "s")


def run(project, base, listing, out):
    settings, source = settings_for(project, base)
    out("tests: " + source)
    lines, runs = plan(project, settings, base)
    for line in lines:
        out(line)
    if listing or not runs:
        for label, command in runs:
            out("would run %s: %s" % (label, command))
        return 0
    return execute(project.root, runs, settings["budget_seconds"], out)
