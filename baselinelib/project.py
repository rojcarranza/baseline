"""Reading a project: its files, its profile and the rule list."""
import json
import os
import subprocess
import tempfile
from pathlib import Path, PurePosixPath

HOME = Path(__file__).resolve().parent.parent

CODE_EXTENSIONS = {
    ".swift", ".go", ".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".sh", ".bash", ".nix",
    ".rs", ".kt", ".java", ".c", ".h", ".cc", ".cpp", ".m", ".rb", ".lua",
}
# Dependency, build and bundle output never counts as project-written code.
# "target" is the build output folder of cargo, and of Maven too.
SKIPPED_PARTS = {"node_modules", "vendor", "dist", "build", "Pods", ".build", "DerivedData", "third_party", "target"}
SKIPPED_SUFFIXES = (".min.js", ".bundle.js", ".pb.go", ".generated.swift")


class UsageError(Exception):
    """A clear error the program reports with exit code 2."""


def load_rules():
    return json.loads((HOME / "rules" / "rules.json").read_text(encoding="utf-8"))


def write_lf(path, text):
    """Write text with LF line endings on every system; Path.write_text turns \\n into CRLF on Windows, which breaks a shim."""
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def git(root, *args, check=True):
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and result.returncode != 0:
        raise UsageError("git %s failed: %s" % (" ".join(args), result.stderr.strip()))
    return result


class Project:
    def __init__(self, path):
        self.root = Path(path).resolve()
        if not self.root.is_dir():
            raise UsageError("not a folder: %s" % path)
        top = git(self.root, "rev-parse", "--show-toplevel", check=False)
        if top.returncode != 0 or Path(top.stdout.strip()).resolve() != self.root:
            raise UsageError("not the top of a git working copy: %s" % self.root)
        self.rules = load_rules()
        self._profile = None

    def is_work(self):
        """True when the profile's work fact is true: a work project on a team's own host, with its own rules."""
        return self.profile().get("work") is True

    def read(self, rel):
        path = self.root / rel
        return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else None

    def read_bytes(self, rel, limit=None):
        """The file's bytes, or None when it is not a file here or is longer than limit.

        Every reader of file content goes through this, so a check can read a commit; the size is checked before the
        content is read, so a large tracked binary is never held in memory.
        """
        path = self.root / rel
        if not path.is_file() or (limit is not None and path.stat().st_size > limit):
            return None
        return path.read_bytes()

    def ignores(self, rel):
        """True when git ignores the path: the clone's own .gitignore files, its info/exclude and the user's global ignore file."""
        return git(self.root, "check-ignore", "-q", rel, check=False).returncode == 0

    def exists(self, rel):
        return (self.root / rel).exists()

    def files(self):
        """Tracked files plus untracked files that are not ignored."""
        out = git(self.root, "ls-files", "-z", "--cached", "--others", "--exclude-standard").stdout
        names = sorted(set(n for n in out.split("\0") if n))
        return [n for n in names if (self.root / n).is_file()]

    def generated_folders(self):
        """The profile's generated_folders as path parts: folders a tool writes, such as a design tool's export."""
        value = self.profile().get("generated_folders", [])
        folders = [PurePosixPath(v).parts for v in value if isinstance(v, str)] if isinstance(value, list) else None
        # "." has no parts and would match every file, so it is refused with paths outside the project.
        if folders is None or len(folders) != len(value) or any(not f or f[0] == "/" or ".." in f for f in folders):
            raise UsageError("generated_folders in .baseline/profile.json must list folder paths inside the project, "
                             "such as [\"docs/design-export\"]")
        return folders

    def is_skipped(self, rel):
        """True for dependency, build and bundle output, and for files in a folder the profile names as generated."""
        parts = PurePosixPath(rel).parts
        if any(p in SKIPPED_PARTS for p in parts) or rel.endswith(SKIPPED_SUFFIXES):
            return True
        return any(parts[:len(f)] == f for f in self.generated_folders())

    def is_code(self, rel):
        return not self.is_skipped(rel) and Path(rel).suffix in CODE_EXTENSIONS

    def code_files(self):
        return [f for f in self.files() if self.is_code(f)]

    def profile(self):
        """The profile the skill writes in .baseline/profile.json; absent means the program derives what it can."""
        if self._profile is None:
            text = self.read(".baseline/profile.json")
            try:
                self._profile = json.loads(text) if text else {}
            except ValueError:
                raise UsageError(".baseline/profile.json is not valid JSON")
            if "checks_file" in self._profile:
                self._profile = {**self._profile, **self._checks_from_file(self._profile)}
        return self._profile

    def _checks_from_file(self, profile):
        """The commands of the project's own check file, named by the profile's checks_file: a TOML file whose
        [checks] table maps a name to a command. The name test is the test entry and every other name is a lint
        step, so the profile holds no second copy of a command the project already keeps."""
        rel = profile["checks_file"]
        if not isinstance(rel, str) or not rel or PurePosixPath(rel).is_absolute() or ".." in PurePosixPath(rel).parts:
            raise UsageError("checks_file in .baseline/profile.json must be a file path inside the project, such as \"roj.toml\"")
        text = self.read(rel)
        if text is None:
            raise UsageError("checks_file %s is not in the project" % rel)
        # Imported here because tomllib is Python 3.11 and newer, and every other command runs on 3.9.
        try:
            import tomllib
        except ImportError:
            raise UsageError("checks_file needs Python 3.11 or newer to read %s" % rel)
        try:
            table = tomllib.loads(text).get("checks")
        except tomllib.TOMLDecodeError as error:
            raise UsageError("%s is not valid TOML: %s" % (rel, error))
        if not isinstance(table, dict) or not table or not all(isinstance(v, str) and v.strip() for v in table.values()):
            raise UsageError("%s needs a [checks] table that maps each check name to its command" % rel)
        held = [k for k in ("test_command", "lint_steps") if k in profile]
        if held:
            raise UsageError("%s names the checks, so .baseline/profile.json must not also hold %s: remove the copy"
                             % (rel, " or ".join(held)))
        found = {}
        if "test" in table:
            found["test_command"] = table["test"]
        steps = {k: v for k, v in table.items() if k != "test"}
        if steps:
            found["lint_steps"] = steps
        return found


class CommitProject(Project):
    """A project read from one commit instead of its working copy, so a reader answers for what a push carries."""

    def __init__(self, path, commit):
        super().__init__(path)
        self.commit = commit
        if git(self.root, "cat-file", "-e", commit + "^{commit}", check=False).returncode != 0:
            raise UsageError("not a commit in this working copy: %s" % commit)

    def read(self, rel):
        out = git(self.root, "cat-file", "blob", "%s:%s" % (self.commit, rel), check=False)
        return out.stdout if out.returncode == 0 else None

    def read_bytes(self, rel, limit=None):
        with subprocess.Popen(["git", "-C", str(self.root), "cat-file", "blob", "%s:%s" % (self.commit, rel)],
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
            data = proc.stdout.read() if limit is None else proc.stdout.read(limit + 1)
            if limit is not None and len(data) > limit:
                proc.kill()
                return None
        return data if proc.returncode == 0 else None

    def ignores(self, rel):
        """Whether the commit's own .gitignore files ignore the path, a tracked file counting as not ignored.

        They are copied into a scratch repository, so the answer holds the commit's content and never the folder's.
        The clone's info/exclude and the user's global ignore file are left out, as they say nothing about the commit.
        """
        if self.exists(rel):
            return False
        with tempfile.TemporaryDirectory() as scratch:
            git(scratch, "init", "-q")
            for name in self.files():
                if PurePosixPath(name).name == ".gitignore":
                    target = Path(scratch) / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(self.read_bytes(name) or b"")
            return git(scratch, "-c", "core.excludesFile=", "check-ignore", "--no-index", "-q", rel, check=False).returncode == 0

    def exists(self, rel):
        return git(self.root, "cat-file", "-e", "%s:%s" % (self.commit, rel), check=False).returncode == 0

    def files(self):
        out = git(self.root, "ls-tree", "-r", "--name-only", "-z", self.commit).stdout
        return sorted(n for n in out.split("\0") if n)
