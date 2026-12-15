"""lint: run every lint step of the project and the baseline's own searches, and list every failure.

A finding is (check, path, line, what). Today's findings sit in a list that may shrink but not grow,
so a new check starts strict without a mass fix first.
"""
import json
import os
import posixpath
import re
import shlex
import subprocess
from pathlib import Path

from . import scan, size
from .project import UsageError, write_lf

LIST_FILE = ".baseline-lint-known"
HEADER = ("# Lint findings when each check was first listed: check, tab, path, tab, findings.\n"
          "# A count may shrink but not grow. A check named alone had no findings then.\n")
STEP = "step:"
# A list counts findings per file, so which one is new is unknown; a file's first few are shown, never thousands.
SHOWN = 10
SEARCHES = ("one-sentence", "test-asserts", "test-sleep", "test-process", "ui-structure", "test-retry")
# A retried test hides its fault, so these findings are never listed: each one fails until it is fixed.
REFUSED = ("test-retry",)
# A step's own output names a finding as path:line, the form compilers and linters share.
# Maven prefixes a line with [ERROR] or [WARN], writes an absolute path and may give the line as :[12,5].
# Maven's absolute path is the physical one, even when the shell reached the project through a symlink,
# so removing the resolved root leaves the path relative to the project.
LOCATION = re.compile(r"^(?:\./)?([^\s:][^:]*?):\[?(\d+)[:,\s\]]")
LEVEL = re.compile(r"^\[(?:ERROR|WARN|WARNING|INFO)\]\s+")
# Ruff's default output, like rustc's and clippy's, writes the message on one line and the place under it as
# " --> path:line:col". The finding is shown as path:line:col: message, as ruff's concise format writes it,
# so a project's list counts the same whichever format its step prints.
ARROW = re.compile(r"^-->\s+")
# rustc and clippy give a finding a second place as a note with an arrow of its own, such as where its lint level
# is set or the called function is defined, often in another file. The note is part of the finding above it,
# as the short format shows by leaving it out, so it is never counted.
NOTES = ("note:", "help:", "info:")
# ESLint's default format, stylish, names a file alone on a line, as its absolute path, and under it each finding as
# "line:col  severity  message  rule", up to a blank line. Only ESLint's two severities count: once listed, a
# counted line lets its failing step pass, so a line that only looks alike, such as a time under a file name, must not.
STYLISH_ROW = re.compile(r"^(\d+):(\d+)\s+((?:error|warning)\s.*)")
# shellcheck's default format, tty, writes "In path line N:", the line itself, which may be empty, and under it
# one caret line per finding, such as "^-- SC2086 (info): message". The caret counts a tab as eight columns
# where the one-line format counts one, so the place is shown without a column.
SHELLCHECK_PLACE = re.compile(r"^In (.+) line (\d+):$")
SHELLCHECK_ROW = re.compile(r"^\^-*\^? (SC\d+ .*)")
LINTERS = {
    "swift": ((".swift",), ("swift-format", "swiftlint")),
    "python": ((".py",), ("ruff",)),
    "go": ((".go",), ("golangci-lint",)),
    "javascript": ((".ts", ".tsx", ".js", ".jsx", ".mjs"), ("eslint", "biome")),
    "shell": ((".sh", ".bash"), ("shellcheck",)),
    "java": ((".java",), ("checkstyle", "spotbugs", "pmd", "spotless", "errorprone")),
    # Rust has two linters and both count: a formatter that only checks, and clippy with every warning an error.
    "rust": ((".rs",), ("cargo fmt --check and cargo clippy -D warnings",)),
}
# A step may run its linter through a package script, such as npm run lint, so the linter is named only in package.json.
PACKAGE_RUNNERS = ("npm", "pnpm", "yarn", "bun")
# npm runs a script only after run; pnpm, yarn and bun also run one named as their first word, such as pnpm lint.
RUN_WORDS = ("run", "run-script")
# Options that run the script from another folder's package.json: npm's --prefix and -C, pnpm's -C and --dir, yarn's and bun's --cwd.
FOLDER_OPTIONS = ("--prefix", "-C", "--dir", "--cwd")
# Options that run the script in a workspace's packages, which the check does not follow: npm's -w, --workspace and
# --workspaces, pnpm's -r and --filter, bun's --filter. pnpm's -w runs it in the workspace root, yet stops the reading too,
# as npm's -w names another package.
WORKSPACE_OPTIONS = ("-w", "--workspace", "-ws", "--workspaces", "-r", "--recursive", "-F", "--filter")
RUST_FORMAT = re.compile(r"\bcargo(?:\s+\+\S+)?\s+fmt\b[^&;|]*--check\b")
RUST_CLIPPY = re.compile(r"\bcargo(?:\s+\+\S+)?\s+clippy\b[^&;|]*(?:-D\s*warnings\b|--deny\s+warnings\b)")


def _runs_linter(name, tools, steps):
    """steps are the lint commands, each read alone: a pattern must not span two steps."""
    if name == "rust":
        return any(RUST_FORMAT.search(c) for c in steps) and any(RUST_CLIPPY.search(c) for c in steps)
    return any(t in c for t in tools for c in steps)


def lint_steps(project):
    """The profile's lint steps as (name, command); a value that is not an object of text is an error."""
    steps = project.profile().get("lint_steps", {})
    if not isinstance(steps, dict) or not all(isinstance(v, str) and v for v in steps.values()):
        raise UsageError("lint_steps in .baseline/profile.json must map each step name to its command")
    return list(steps.items())


def missing_linters(project):
    """Languages with code but no lint step that runs one of their linters."""
    commands = [text for _, c in lint_steps(project) for text in _step_commands(project, c)]
    suffixes = {Path(f).suffix for f in project.code_files()}
    return [name for name, (exts, tools) in LINTERS.items()
            if suffixes.intersection(exts) and not _runs_linter(name, tools, commands)]


def _step_commands(project, command):
    """The step's command and the command of each package script it runs, following a script that runs another by name.
    Each is read alone, as a step is, so a linter's pattern never spans a script and the command that runs it."""
    commands, seen, pending = [command], set(), [("", command)]
    while pending:
        folder, text = pending.pop()
        for run in _scripts_run(folder, text):
            if run in seen:
                continue
            seen.add(run)
            script = _package_scripts(project, run[0]).get(run[1])
            if isinstance(script, str):
                commands.append(script)
                pending.append((run[0], script))
    return commands


def _scripts_run(folder, text):
    """(folder, script name) for each package script the command line runs, the folder from the project's top.
    A cd moves the folder for the commands after it, as sh runs them; a folder outside the project reads no script."""
    lexer = shlex.shlex(text, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    try:
        words = list(lexer)
    except ValueError:
        return []
    runs, command = [], []
    for word in words + [";"]:
        if word.strip("();<>|&"):
            command.append(word)
            continue
        while command and re.match(r"[A-Za-z_]\w*=", command[0]):
            command.pop(0)
        if command[:1] == ["cd"] and len(command) > 1:
            folder = _moved(folder, command[1])
        elif command[:1] and command[0] in PACKAGE_RUNNERS and folder is not None:
            run = _script_run(folder, command)
            if run:
                runs.append(run)
        command = []
    return runs


def _script_run(folder, command):
    """(folder, script name) a package manager's command runs, or None."""
    names, words = [], iter(command[1:])
    for word in words:
        if word == "--":
            break
        option, equals, value = word.partition("=")
        if option in WORKSPACE_OPTIONS:
            return None
        if option in FOLDER_OPTIONS:
            folder = _moved(folder, value if equals else next(words, ""))
        elif not word.startswith("-"):
            names.append(word)
    if names[:1] and names[0] in RUN_WORDS:
        names = names[1:]
    elif command[0] == "npm":
        names = []
    return (folder, names[0]) if names and folder is not None else None


def _moved(folder, path):
    """The folder a relative path leads to from folder, as a path from the project's top, or None outside the project."""
    if folder is None or not path or posixpath.isabs(path):
        return None
    moved = posixpath.normpath(posixpath.join(folder, path))
    return None if moved == ".." or moved.startswith("../") else ("" if moved == "." else moved)


def _package_scripts(project, folder):
    """The scripts of the folder's package.json; an absent or unreadable one has none."""
    try:
        scripts = json.loads(project.read(posixpath.join(folder, "package.json")) or "{}").get("scripts")
    except (ValueError, AttributeError):
        return {}
    return scripts if isinstance(scripts, dict) else {}


# ---- which files are tests

def is_test(rel):
    path = Path(rel)
    name, parts = path.name, path.parts[:-1]
    if path.suffix == ".py":
        return name.startswith("test_") or name.endswith("_test.py") or "tests" in parts
    if path.suffix == ".go":
        return name.endswith("_test.go")
    if path.suffix == ".swift":
        return any(p.endswith("Tests") for p in parts)
    if path.suffix == ".rs":
        # Cargo builds each file in tests/ as a test program; unit tests inside src files are found by their text.
        return "tests" in parts or bool(re.search(r"_tests?\.rs$", name))
    if path.suffix == ".java":
        # Maven keeps tests under src/test; the name rules also catch tests in other layouts, as surefire does.
        return "test" in parts or bool(re.search(r"(Tests?|IT|ITCase)\.java$|^Test\w*\.java$", name))
    if path.suffix in (".ts", ".tsx", ".js", ".jsx", ".mjs"):
        return bool(re.search(r"\.(test|spec)\.", name)) or "__tests__" in parts or "e2e" in parts
    return False


def is_ui_test(rel):
    """UI, end-to-end and integration tests may start programs; only UI tests drive screens."""
    lowered = [p.lower() for p in Path(rel).parts[:-1]]
    return any("uitest" in p or p in ("e2e", "playwright") for p in lowered)


def is_integration(rel):
    # Cargo calls everything in the crate's own tests/ folder an integration test: it uses the crate as a user does.
    # A tests folder inside src holds modules of the crate's unit tests.
    return is_ui_test(rel) or any("integration" in p.lower() for p in Path(rel).parts) \
        or (Path(rel).suffix == ".rs" and "tests" in Path(rel).parts[:-1] and "src" not in Path(rel).parts)


RUST_TEST_ATTRIBUTE = re.compile(r"#\[(?:\w+::)*(?:test|rstest|test_case)\b")


# ---- line searches

SLEEP = {
    ".py": r"\btime\.sleep\(|\basyncio\.sleep\(",
    ".go": r"\btime\.Sleep\(",
    ".swift": r"(?<![\w.])u?sleep\(|\bThread\.sleep\(|\bTask\.sleep\(",
    ".java": r"\bThread\.sleep\(|\bTimeUnit\.\w+\.sleep\(",
    ".rs": r"\bsleep\(",
    "js": r"\bwaitForTimeout\(|\bsetTimeout\(|(?<![\w.])sleep\(",
}
PROCESS = {
    ".py": r"\bsubprocess\.|\bos\.(system|popen)\(",
    ".go": r"\bexec\.Command(Context)?\(",
    ".swift": r"\bProcess\(\)",
    ".java": r"\bnew ProcessBuilder\(|\bRuntime\.getRuntime\(\)\.exec\(",
    ".rs": r"\bCommand::new\(|\bCommand::cargo_bin\(",
    "js": r"\bchild_process\b|\b(execSync|execFileSync|spawnSync)\(",
}
STRUCTURE = {
    ".swift": r"\.element\(boundBy:",
    "js": r"\.nth\(|\.locator\(\s*['\"`][^'\"`]*[.#>\[]",
}


def _kind(rel):
    suffix = Path(rel).suffix
    return "js" if suffix in (".ts", ".tsx", ".js", ".jsx", ".mjs") else suffix


def _line_search(check, table, rel, lines):
    pattern = table.get(_kind(rel))
    if not pattern:
        return []
    found = []
    for number, line in enumerate(lines, 1):
        if "baseline:allow-" + check not in line and re.search(pattern, line):
            found.append((check, rel, number, line.strip()[:80]))
    return found


# ---- no test retries

# Files that hold a test runner's settings, where a retry count is a test retry and not the product's own.
TEST_CONFIG = re.compile(r"^((vitest|jest|playwright|cypress|karma)\.config\.\w+|\.mocharc.*|package\.json|pytest\.ini"
                         r"|pyproject\.toml|setup\.cfg|tox\.ini|.*\.xctestplan|nextest\.toml"
                         r"|pom\.xml|maven\.config|junit-platform\.properties)$")
# Switches that mean nothing but a retry: pytest-rerunfailures, flaky, Jest, Mocha, gotestsum and Xcode.
RETRY_SWITCH = re.compile(r"--reruns\b|pytest-rerunfailures|pytest\.mark\.flaky|^\s*@flaky\b|\bjest\.retryTimes\("
                          r"|\bthis\.retries\(|--rerun-fails\b|retry-tests-on-failure|retryOnFailure"
                          # Surefire's rerun count (a pom.xml tag or -D switch; 0 is off), and the JUnit retry extensions.
                          r"|rerunFailingTestsCount\W+[1-9]|@RetryingTest\b|@Retry\b|@Flaky\b|\bRetryRule\b|\bIRetryAnalyzer\b")
# A nonzero retry count, read only in runner settings and JavaScript tests, as Vitest, Jest, Playwright and Cypress write it.
RETRY_COUNT = re.compile(r"\bretr(y|ies)\s*[:=]\s*(?!0\b|false\b)[^\s,}]|--retr(y|ies)[= ]+[1-9]")


def is_test_config(rel):
    return bool(TEST_CONFIG.match(Path(rel).name))


def _retries(rel, lines):
    counts = is_test_config(rel) or _kind(rel) == "js"
    found = []
    for number, line in enumerate(lines, 1):
        if "baseline:allow-test-retry" in line:
            continue
        if RETRY_SWITCH.search(line) or (counts and RETRY_COUNT.search(line)):
            found.append(("test-retry", rel, number, line.strip()[:80]))
    return found


# ---- every test asserts

ASSERTS = {
    ".py": r"\bassert|\bfail\(|\braises\(",
    ".go": r"\.(Error|Errorf|Fatal|Fatalf|Fail|FailNow)\(|\b(assert|require)\.|\.Run\(|\(t[,)]|,\s*t[,)]",
    ".swift": r"\bXCT(Assert\w*|Fail|Unwrap)\b|#expect\b|#require\b",
    ".java": r"\bassert\w*\(|\bassert\s|\bfail\(|\bverify\w*\(|\.andExpect\(|\bexpect\w*\(|\.(should|isEqualTo|isTrue)\b",
    "js": r"\bexpect\(|\bassert\b",
    # assert!, assert_eq!, insta's assert_snapshot!, panic!, and assert_cmd's .assert().
    ".rs": r"\bassert\w*!|\bpanic!|\.assert\w*\(",
}
TEST_START = {
    ".py": re.compile(r"^(\s*)(?:async\s+)?def (test\w*)\("),
    ".go": re.compile(r"^func (Test\w*)\(\w+ \*testing\.T\)"),
    ".swift": re.compile(r"^\s*(?:@Test\b.*\s)?(?:\w+\s+)*func (test\w*|\w+)\(\)"),
    ".java": re.compile(r"^\s*(?:@\w+(?:\([^)]*\))?\s+)*(?:(?:public|protected|private|static|final)\s+)*void\s+(\w+)\s*\("),
    "js": re.compile(r"^\s*(?:it|test)(?:\.only|\.skip)?\(\s*(['\"`])(.*?)\1"),
    ".rs": re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn (\w+)\s*[<(]"),
}


def _brace_body(lines, start):
    """Lines from start to the line closing the first brace opened on or after it."""
    depth, opened = 0, False
    for end in range(start, len(lines)):
        for char in lines[end]:
            if char == "{":
                depth, opened = depth + 1, True
            elif char == "}":
                depth -= 1
        if opened and depth <= 0:
            return lines[start:end + 1]
    return lines[start:]


def _indent_body(lines, start, indent):
    body = [lines[start]]
    for line in lines[start + 1:]:
        if line.strip() and len(line) - len(line.lstrip()) <= indent:
            break
        body.append(line)
    return body


JUNIT_ANNOTATION = re.compile(r"@(?:Test|ParameterizedTest|RepeatedTest|TestFactory|TestTemplate)\b")


def _junit_method(lines, index):
    """True when the method at lines[index] is a test: a JUnit annotation on its line or the annotation lines above it."""
    if JUNIT_ANNOTATION.search(lines[index]):
        return True
    while index > 0 and lines[index - 1].lstrip().startswith("@"):
        index -= 1
        if JUNIT_ANNOTATION.search(lines[index]):
            return True
    return False


def _rust_attributes(lines, index):
    """The attribute lines directly above lines[index], as one text."""
    found = []
    while index > 0 and lines[index - 1].lstrip().startswith("#["):
        index -= 1
        found.append(lines[index])
    return "\n".join(found)


def rust_tests(lines):
    """The functions a Rust file marks as tests, as (first line number, name, body lines, attributes).
    Rust keeps unit tests beside the product's code, so only these bodies count as test code."""
    found = []
    for number, line in enumerate(lines, 1):
        match = TEST_START[".rs"].match(line)
        if match:
            attributes = _rust_attributes(lines, number - 1)
            if RUST_TEST_ATTRIBUTE.search(attributes):
                found.append((number, match.group(1), _brace_body(lines, number - 1), attributes))
    return found


def _no_assert(rel, lines):
    kind = _kind(rel)
    start_re, assert_re = TEST_START.get(kind), ASSERTS.get(kind)
    if not start_re:
        return []
    if kind == ".rs":
        return [("test-asserts", rel, number, "%s asserts nothing" % name)
                for number, name, body, attributes in rust_tests(lines)
                # #[should_panic] sits above the function, outside its body.
                if "should_panic" not in attributes and not re.search(assert_re, "\n".join(body))
                and "baseline:allow-test-asserts" not in body[0]]
    found = []
    for number, line in enumerate(lines, 1):
        match = start_re.match(line)
        if not match or "baseline:allow-test-asserts" in line:
            continue
        if kind == ".swift" and not match.group(1).startswith("test") and "@Test" not in line \
                and not (number > 1 and "@Test" in lines[number - 2]):
            continue
        if kind == ".java" and not _junit_method(lines, number - 1):
            continue
        if kind == ".py":
            body, name = _indent_body(lines, number - 1, len(match.group(1))), match.group(2)
        else:
            body = _brace_body(lines, number - 1)
            name = match.group(2) if kind == "js" else match.group(1)
        if not re.search(assert_re, "\n".join(body[1:] if kind == ".py" else body)):
            found.append(("test-asserts", rel, number, "%s asserts nothing" % name))
    return found


# ---- one sentence per line in docs

# A sentence ends at . ! or ? and any closing marks, before a space and a capital, a digit or an opening mark.
BOUNDARY = re.compile(r"(?<=[.!?])([*_\"')\]]*)\s+(?=[A-Z0-9*_\"(\[`])")
ABBREVIATIONS = ("e.g.", "i.e.", "etc.", "vs.", "cf.", "Mr.", "Mrs.", "Ms.", "Dr.", "St.", "No.", "approx.")
PREFIX = re.compile(r"^(\s*(?:>\s*)*)((?:[-*+]|\d+[.)])\s+)?")


def _masked(text):
    """The text with inline code and link targets blanked, so their dots are never boundaries."""
    text = re.sub(r"`[^`]*`", lambda m: "x" * len(m.group(0)), text)
    return re.sub(r"\]\([^)]*\)", lambda m: "x" * len(m.group(0)), text)


def _boundaries(line):
    masked = _masked(line)
    # A list number such as 10. ends no sentence; the single-character rule below only covers 1. to 9.
    prefix_end = PREFIX.match(masked).end()
    cuts = []
    for match in BOUNDARY.finditer(masked):
        before = masked[:match.start()]
        if match.start() < prefix_end or before.endswith(ABBREVIATIONS) or re.search(r"(^|\s)\S$", before[:-1]):
            continue
        cuts.append((match.start() + len(match.group(1)), match.end()))
    return cuts


def _prose_lines(lines):
    """Yield (index, line) for lines of prose: not code, tables, headings, HTML or the baseline's own blocks."""
    fence, owned = None, False
    for index, line in enumerate(lines):
        stripped = line.strip()
        if index == 0 and stripped == "---":
            fence = "---"
            continue
        if fence:
            if stripped.startswith(fence):
                fence = None
            continue
        if stripped.startswith(("```", "~~~")):
            fence = stripped[:3]
            continue
        if re.match(r"<!-- baseline:[\w:]*start", stripped):
            owned = True
        if owned:
            owned = not re.match(r"<!-- baseline:[\w:]*end", stripped)
            continue
        if not stripped or stripped.startswith(("|", "#", "<", "[")) or line.startswith(("    ", "\t")):
            continue
        yield index, line


def _sentences(rel, lines):
    found = []
    for index, line in _prose_lines(lines):
        if "baseline:allow-one-sentence" not in line and _boundaries(line):
            found.append(("one-sentence", rel, index + 1, "%d sentences on one line" % (len(_boundaries(line)) + 1)))
    return found


def split_sentences(text):
    """The fixer: one sentence per line, continuation lines indented under a list item or quote."""
    lines = text.split("\n")
    for index, line in reversed(list(_prose_lines(lines))):
        cuts = _boundaries(line)
        if not cuts or "baseline:allow-one-sentence" in line:
            continue
        quote, marker = PREFIX.match(line).groups()
        indent = quote + " " * len(marker or "")
        pieces, last = [], 0
        for end, start in cuts:
            pieces.append(line[last:end])
            last = start
        pieces.append(line[last:])
        lines[index:index + 1] = [pieces[0]] + [indent + p for p in pieces[1:]]
    return "\n".join(lines)


# ---- running it all

def search(project, planned=None):
    """The baseline's own findings in the project's files, read as planned (path to text) where apply will write them."""
    planned = planned or {}
    found = []
    for rel in sorted(set(project.files()) | set(planned)):
        if project.is_skipped(rel):
            continue
        # A changelog is written by release tooling, never by hand.
        is_doc = rel.endswith(".md") and Path(rel).name != "CHANGELOG.md"
        config = is_test_config(rel)
        is_rust = rel.endswith(".rs") and project.is_code(rel)
        if not (is_doc or config or is_rust or (is_test(rel) and project.is_code(rel))):
            continue
        text = planned.get(rel)
        if text is None:
            data = project.read_bytes(rel, scan.MAX_BYTES)
            if data is None:
                continue
            text = data.decode("utf-8", errors="replace")
        lines = text.splitlines()
        if is_doc:
            found += _sentences(rel, lines)
            continue
        searched = lines
        if is_rust and not is_test(rel):
            # Outside tests/ only the marked test functions are test code; the line numbers stay those of the file.
            searched = [""] * len(lines)
            for number, _, body, _ in rust_tests(lines):
                searched[number - 1:number - 1 + len(body)] = body
            if not any(searched):
                continue
        found += _retries(rel, searched)
        if config and not is_test(rel):
            continue
        found += _no_assert(rel, lines)
        found += _line_search("test-sleep", SLEEP, rel, searched)
        if is_ui_test(rel):
            found += _line_search("ui-structure", STRUCTURE, rel, searched)
        if not is_integration(rel):
            found += _line_search("test-process", PROCESS, rel, searched)
    return found


def run_steps(project):
    """Run every lint step, never stopping at a failure. Return (findings, failures without a location)."""
    files = set(project.files())
    found, broken = [], []
    for name, command in lint_steps(project):
        result = subprocess.run(["sh", "-c", command], cwd=project.root, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                stdin=subprocess.DEVNULL, check=False)
        if result.returncode == 0:
            continue
        output = (result.stdout + result.stderr).splitlines()
        located = _located(project, STEP + name, output, files)
        if located:
            found += located
        else:
            broken.append((name, result.returncode, output[-10:]))
    return found, broken


def _from_top(project, text):
    """The text with the project's absolute path taken off its start, so a path a tool writes in full reads from the project's top."""
    for prefix in (project.root.as_posix() + "/", str(project.root) + "/", str(project.root) + os.sep):
        text = text.removeprefix(prefix)
    return text


def _project_path(project, path):
    """A path as a tool wrote it, in full, from ./ or with a Windows tool's backslashes, as the project lists its files."""
    return _from_top(project, path).replace("\\", "/").removeprefix("./")


def _located(project, check, output, files):
    """The findings a step's output places in a project file, each shown in one line from its path on:
    Maven's level and absolute path in front would push the file and line past the 120-character cut."""
    located, above, header, place = [], "", None, None
    for line in output:
        text = LEVEL.sub("", line.strip())
        arrow = ARROW.match(text)
        if arrow:
            text = text[arrow.end():]
        text = _from_top(project, text)
        row, caret = STYLISH_ROW.match(text), SHELLCHECK_ROW.match(text)
        if header and row:
            what = "%s:%s:%s: %s" % (header, row.group(1), row.group(2), re.sub(r"\s{2,}", "  ", row.group(3)))
            located.append((check, header, int(row.group(1)), what[:120]))
        elif place and caret:
            located.append((check, place[0], place[1], ("%s:%d: %s" % (place[0], place[1], caret.group(1)))[:120]))
        else:
            m = LOCATION.match(text)
            path = _project_path(project, m.group(1)) if m else None
            if path in files and not (arrow and above.startswith(NOTES)):
                what = path + text[m.end(1):] + (": " + above if arrow and above else "")
                located.append((check, path, int(m.group(2)), what[:120]))
        alone = _project_path(project, text)
        if alone in files:
            header = alone
        elif not text:
            header = None
        start = SHELLCHECK_PLACE.match(text)
        if start:
            # Findings in a file outside the project, such as one a script sources or a build writes, are not counted.
            path = _project_path(project, start.group(1))
            place = (path, int(start.group(2))) if path in files else None
        above = line.strip()
    return located


def checks_run(project, broken=()):
    """Every check lint runs, less the steps in broken: a step that names no file and line counted nothing."""
    unrun = {name for name, _, _ in broken}
    return list(SEARCHES) + [STEP + name for name, _ in lint_steps(project) if name not in unrun]


def read_list(project):
    """Return (checks named, {(check, path): count})."""
    named, counts = set(), {}
    for line in (project.read(LIST_FILE) or "").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        named.add(parts[0])
        if len(parts) == 3 and parts[2].strip().isdigit():
            counts[(parts[0], parts[1])] = int(parts[2])
    return named, counts


def tally(found):
    counts = {}
    for check, rel, _, _ in found:
        counts[(check, rel)] = counts.get((check, rel), 0) + 1
    return counts


def compare(found, named, listed, run):
    """Return (problems, notes, failing findings) against the list."""
    counts = tally(found)
    problems, notes, failing = [], [], []
    for check in run:
        if check not in named and check not in REFUSED:
            mine = [k for k in counts if k[0] == check]
            if mine:
                problems.append("%s is not on the list yet and has %d findings; fix them, or run baseline apply . to list today's"
                                % (check, sum(counts[k] for k in mine)))
                failing += [f for f in found if f[0] == check]
    for key, count in sorted(counts.items()):
        if key[0] in REFUSED:
            problems.append("%s %s has %d test retry settings; fix the test where the fault is, never retry it" % (key[0], key[1], count))
            failing += [f for f in found if (f[0], f[1]) == key]
            continue
        if key[0] not in named:
            continue
        was = listed.get(key, 0)
        if count > was:
            problems.append("%s %s has %d findings, %d listed" % (key[0], key[1], count, was))
            failing += [f for f in found if (f[0], f[1]) == key]
    for key, was in sorted(listed.items()):
        if key[0] in run and counts.get(key, 0) < was:
            notes.append("%s %s shrank from %d to %d; run baseline apply . to lower the list" % (key[0], key[1], was, counts.get(key, 0)))
    return problems, notes, failing


def render_list(named, counts):
    lines = []
    for check in sorted(named):
        lines.append(check + "\n")
        lines += ["%s\t%s\t%d\n" % (c, rel, n) for (c, rel), n in sorted(counts.items()) if c == check and n]
    return HEADER + "".join(lines)


def updated_list(project, found, broken=()):
    """The list after apply: a check not yet named is added with today's findings; a named one may only fall.

    A broken step, such as a linter missing on this computer, keeps its entries and is not named:
    lowering them would make every finding fail as new where the linter runs.
    """
    named, listed = read_list(project)
    today = tally(found)
    unrun = {STEP + name for name, _, _ in broken}
    counts = {key: n for key, n in today.items() if key[0] not in named and key[0] not in REFUSED}
    counts.update({key: was if key[0] in unrun else min(was, today.get(key, 0))
                   for key, was in listed.items() if key[0] not in REFUSED})
    return render_list(set(checks_run(project, broken)) | named, counts)


def fix_sentences(project, out):
    """Split the doc lines of each file that fails the one-sentence search."""
    named, listed = read_list(project)
    found = [f for f in search(project) if f[0] == "one-sentence"]
    _, _, failing = compare(found, named, listed, ["one-sentence"])
    # A file within its listed count passes and is left as it is, so a fix never turns into the mass fix the list
    # spares the owner. Which finding in a failing file is new is unknown, so a failing file is split whole.
    for rel in sorted({f[1] for f in failing}):
        path = project.root / rel
        write_lf(path, split_sentences(path.read_text(encoding="utf-8")))
        out("fixed: %s" % rel)


def run(project, out, fix=False):
    if fix:
        fix_sentences(project, out)
    found, broken = run_steps(project)
    found += search(project)
    named, listed = read_list(project)
    problems, notes, failing = compare(found, named, listed, checks_run(project, broken))
    _, size_problems, _ = size.measure(project)
    secrets = scan.scan(project)
    shown = {}
    for check, rel, number, what in failing:
        shown[(check, rel)] = shown.get((check, rel), 0) + 1
        if shown[(check, rel)] <= SHOWN:
            # A step's own line already starts with its file and line.
            out("fail: %s %s" % (check, what) if check.startswith(STEP) else "fail: %s %s:%d %s" % (check, rel, number, what))
    for (check, rel), count in shown.items():
        if count > SHOWN:
            out("fail: %s %s: %d more findings in this file, not shown" % (check, rel, count - SHOWN))
    for line in problems:
        out("fail: " + line)
    for name, code, tail in broken:
        out("fail: step %s exited %d without naming a file and line" % (name, code))
        for line in tail:
            out("  " + line)
    for line in size_problems:
        out("fail: size " + line)
    for rel, number, name in secrets:
        out("fail: scan %s:%d %s" % (rel, number, name))
    for line in notes:
        out("note: " + line)
    failures = len(problems) + len(broken) + len(size_problems) + len(secrets)
    out("lint: %d steps and %d searches run, size and scan included, %d failures"
        % (len(lint_steps(project)), len(SEARCHES), failures))
    if failures:
        out("next: fix each failure; baseline lint --fix splits doc lines with more than one sentence; "
            "a line that must stay takes the marker baseline:allow-<check>")
    return 1 if failures else 0

