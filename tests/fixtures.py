"""Sample projects built as real git repositories, each with a bare remote that already holds main."""
import atexit
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASELINE = ROOT / "bin" / "baseline"
IDENTITY = {
    "GIT_AUTHOR_NAME": "Baseline Tests", "GIT_AUTHOR_EMAIL": "tests@example.invalid",
    "GIT_COMMITTER_NAME": "Baseline Tests", "GIT_COMMITTER_EMAIL": "tests@example.invalid",
}
PURITY_RULES = "\n".join("Rule line %d: a fact about the app." % i for i in range(1, 36)) + "\n"

SAMPLES = {
    "empty": {},
    "swift": {
        "Package.swift": "// swift-tools-version:5.9\nimport PackageDescription\nlet package = Package(name: \"App\")\n",
        "Sources/App/main.swift": "import Foundation\nprint(\"hello\")\n",
    },
    "go": {
        "go.mod": "module example.invalid/app\n\ngo 1.22\n",
        "main.go": "package main\n\nfunc main() {}\n",
    },
    "python": {
        "pyproject.toml": "[project]\nname = \"app\"\nversion = \"0.1.0\"\n",
        "app.py": "def main():\n    return 1\n",
        "CLAUDE.md": "Run tests with pytest.\nUse type hints.\n",
    },
    "docs": {
        "README.md": "# Notes\n",
        "docs/guide.md": "# Guide\nText.\n",
    },
    "purity-armor": {
        "CLAUDE.md": PURITY_RULES,
        # The real project's gate settings, read from its main branch on 28 November.
        ".no-mistakes.yaml": (Path(__file__).resolve().parent / "fixtures_purity_gate.yaml").read_text(),
        ".githooks/pre-push": "#!/bin/sh\nexit 0\n",
        ".gitignore": ".env\n.build/\n",
        "Sources/PurityArmor/App.swift": "import SwiftUI\n@main struct PurityArmorApp {}\n",
        "Tests/PurityArmorTests/AppTests.swift": "import XCTest\n",
        "scripts/secret-check.sh": "#!/bin/sh\ngrep -rn BEGIN .\n",
    },
}


def clean_environ():
    """os.environ without NO_MISTAKES_GATE: the gate sets it for its agents, and the push hook refuses every push under it."""
    return {k: v for k, v in os.environ.items() if k != "NO_MISTAKES_GATE"}


def run(cwd, *args, env=None, stdin=subprocess.DEVNULL):
    merged = {**clean_environ(), **IDENTITY, **(env or {})}
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, env=merged, stdin=stdin)


# What `no-mistakes axi status --branch` printed in a working copy its gate knows, for a branch with no gate run,
# read from a real gate; only the branch it names is a test's.
NO_RUNS = """schema: branch-publication.v1
scope:
  repository_id: 939f1a9d332d
  branch: inf/task-b
inventory_complete: true
creation_order: "created_at DESC, id DESC"
newest_run_id: null
run: null
runs[0]:
other_running_run_ids[0]:
"""
# What it printed, exiting 1, in a shared clone whose no-mistakes remote named a gate set up from another clone.
NOT_INITIALIZED = ("error: repo not initialized (run 'no-mistakes init' first)\n"
                   "help[1]: Run `no-mistakes init` to set up the gate in this repository\n")


def gate_reader(folder, reading, code=0):
    """A PATH whose no-mistakes is a stand-in in folder that prints reading and exits with code."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stub = folder / "no-mistakes"
    stub.write_text("#!/bin/sh\ncat <<'EOT'\n%sEOT\nexit %d\n" % (reading, code))
    stub.chmod(0o755)
    return "%s%s%s" % (folder, os.pathsep, os.environ["PATH"])


# The push-hook check asks no-mistakes whether it knows the working copy. Unless a test passes its own PATH, the
# program reads a gate that knows every sample, never the gates of the computer the tests run on.
_STAND_INS = Path(tempfile.mkdtemp(prefix="baseline-gate-"))
atexit.register(shutil.rmtree, _STAND_INS, True)
KNOWN_GATE = gate_reader(_STAND_INS, NO_RUNS)


def baseline(cwd, *args, env=None):
    return run(cwd, "python3", "-I", "-B", str(BASELINE), *args, env={"PATH": KNOWN_GATE, **(env or {})})


def make(parent, name):
    """Build sample `name` under `parent`; return the working copy path."""
    parent = Path(parent)
    remote = parent / (name + "-remote.git")
    work = parent / name
    run(parent, "git", "init", "-q", "--bare", str(remote))
    work.mkdir()
    run(work, "git", "init", "-q", "-b", "main")
    for rel, text in SAMPLES[name].items():
        path = work / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        if rel.endswith("pre-push"):
            path.chmod(0o755)
    run(work, "git", "remote", "add", "origin", str(remote))
    if name == "purity-armor":
        run(work, "git", "config", "core.hooksPath", ".githooks")
    run(work, "git", "add", "-A")
    run(work, "git", "commit", "-q", "--allow-empty", "-m", "chore: initial")
    run(work, "git", "push", "-q", "origin", "main")
    return work
