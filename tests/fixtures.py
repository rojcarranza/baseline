"""Sample projects built as real git repositories, each with a bare remote that already holds main."""
import json
import os
import subprocess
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
    "rust": {
        "Cargo.toml": "[package]\nname = \"app\"\nversion = \"0.1.0\"\nedition = \"2024\"\n",
        "src/main.rs": "fn main() {\n    println!(\"hello\");\n}\n",
        "tests/cli.rs": "#[test]\nfn prints_hello() {\n    assert_eq!(1 + 1, 2);\n}\n",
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


def baseline(cwd, *args, env=None):
    return run(cwd, "python3", "-I", "-B", str(BASELINE), *args, env=env)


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


def counted(parent):
    """A set-up docs sample whose test entry appends one line to a counter file, so a test can count suite runs.
    Returns (working copy, counter file); apply left the working copy on chore/baseline-setup with a clean tree."""
    work = make(parent, "docs")
    counter = Path(parent) / "suite-runs"
    (work / ".baseline").mkdir()
    (work / ".baseline" / "profile.json").write_text(json.dumps({
        "test_command": "echo run >> %s" % counter}))
    run(work, "git", "add", "-A")
    run(work, "git", "commit", "-qm", "chore: profile")
    baseline(work, "apply")
    return work, counter


def suite_runs(counter):
    return len(counter.read_text().splitlines()) if counter.exists() else 0
