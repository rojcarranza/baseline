"""Reading a project: its files, its profile and the rule list."""
import json
import os
import subprocess
from pathlib import Path, PurePosixPath

HOME = Path(__file__).resolve().parent.parent

CODE_EXTENSIONS = {
    ".swift", ".go", ".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".sh", ".bash", ".nix",
    ".rs", ".kt", ".java", ".c", ".h", ".cc", ".cpp", ".m", ".rb", ".lua",
}
# Dependency, build and bundle output never counts as project-written code.
SKIPPED_PARTS = {"node_modules", "vendor", "dist", "build", "Pods", ".build", "DerivedData", "third_party"}
SKIPPED_SUFFIXES = (".min.js", ".bundle.js", ".pb.go", ".generated.swift")


# Part 4's crew flow: the gate runs as a check only, then the same commit goes to origin.
CREW_SKIPS = ("pr", "document", "ci", "test", "intent", "review", "push")
# The words a rule file line carries when a profile names no gate_command of its own.
DEFAULT_GATE = "`no-mistakes axi run --intent-file <file> --skip %s`, then `git push origin <branch>`" % ",".join(CREW_SKIPS)


class UsageError(Exception):
    """A clear error the program reports with exit code 2."""


def gates_section(lines):
    """Where the gates key of .no-mistakes.yaml sits in lines: (start, end, entries), or None with no gates key.
    entries holds each block list entry's lines, comment lines kept; it is None when gates is written inline."""
    start = next((i for i, l in enumerate(lines) if l.startswith("gates:")), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(lines)) if lines[i][:1] not in (" ", "\t", "", "#", "-")), len(lines))
    if lines[start].split("#")[0].strip() != "gates:":
        return start, end, None
    entries, current = [], None
    for line in lines[start + 1:end]:
        if line.lstrip().startswith("- "):
            current = []
            entries.append(current)
        if current is not None:
            current.append(line)
        else:
            entries.append([line])
    return start, end, entries


def runs_pr_agent(lines):
    """True when lines, comments left out, run the PR-Agent review: they name pr-agent or call review-gate.py.
    The bare review-gate folder name is not enough: a suite that tests that script reads the folder,
    and it is a test gate that stays."""
    live = "\n".join(l for l in lines if not l.lstrip().startswith("#"))
    return "pr-agent" in live or "review-gate.py" in live


def load_rules():
    return json.loads((HOME / "rules" / "rules.json").read_text())


def git(root, *args, check=True):
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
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

    def read(self, rel):
        path = self.root / rel
        return path.read_text(errors="replace") if path.is_file() else None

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
        return self._profile

    def gate_commands(self):
        """Top-level commands: entries of .no-mistakes.yaml, read line by line (no YAML package)."""
        text = self.read(".no-mistakes.yaml") or ""
        commands, inside = {}, False
        for line in text.splitlines():
            if line.startswith("commands:"):
                inside = True
            elif inside and line[:1] not in (" ", "\t", "") and not line.startswith("#"):
                inside = False
            elif inside and line.strip() and not line.strip().startswith("#"):
                key, _, value = line.strip().partition(":")
                commands[key.strip()] = value.strip().strip("'\"")
        return commands

    AUTO_FIX_STEPS = ("rebase", "lint", "test", "document", "ci", "review")

    def auto_fix(self):
        """The auto_fix block of .no-mistakes.yaml as a dict of step to text; None when it is not a plain block."""
        lines = (self.read(".no-mistakes.yaml") or "").splitlines()
        start = next((i for i, l in enumerate(lines) if l.startswith("auto_fix:")), None)
        if start is None:
            return {}
        if lines[start].split("#")[0].strip() != "auto_fix:":
            return None
        found = {}
        for line in lines[start + 1:]:
            if line.strip() and not line.startswith((" ", "\t", "#")):
                break
            body = line.split("#")[0].strip()
            if body:
                key, _, value = body.partition(":")
                found[key.strip()] = value.strip().strip("'\"")
        return found

    def gates(self):
        """The gates: entries of .no-mistakes.yaml as dicts of name, after and command, read line by line."""
        entries, inside, current = [], False, None
        for line in (self.read(".no-mistakes.yaml") or "").splitlines():
            if line.startswith("gates:"):
                inside = True
                continue
            if inside and line[:1] not in (" ", "\t", "", "#", "-"):
                break
            body = line.strip()
            if not inside or not body or body.startswith("#"):
                continue
            if body.startswith("- "):
                current = {}
                entries.append(current)
                body = body[2:].strip()
            key, _, value = body.partition(":")
            if current is not None and key in ("name", "after", "command"):
                current[key] = value.strip().strip("'\"")
        return entries

    def has_pr_agent_gate(self):
        """True when a gates entry of .no-mistakes.yaml runs the PR-Agent review, in any list style."""
        lines = self.gate_text().splitlines()
        found = gates_section(lines)
        if found is None:
            return False
        start, end, entries = found
        return runs_pr_agent(lines[start:end]) if entries is None else any(runs_pr_agent(e) for e in entries)

    def gate_text(self):
        return self.read(".no-mistakes.yaml") or ""

    def has_top_key(self, text, key):
        return any(line.startswith(key + ":") for line in text.splitlines())

    def gate_command(self):
        return self.profile().get("gate_command", DEFAULT_GATE)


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

    def exists(self, rel):
        return git(self.root, "cat-file", "-e", "%s:%s" % (self.commit, rel), check=False).returncode == 0

    def files(self):
        out = git(self.root, "ls-tree", "-r", "--name-only", "-z", self.commit).stdout
        return sorted(n for n in out.split("\0") if n)
