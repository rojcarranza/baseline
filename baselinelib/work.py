"""A work project: its Jira key rule for branches and commit subjects, and the facts the profile holds for it.

The profile's `work` fact turns these on. Nothing here names an employer: the key pattern is Jira's own, the branch
prefixes come from each project's profile, and the secret store is the project's own words.
"""
import re

from .project import UsageError, git

# A Jira key is capital letters or digits starting with a letter, a hyphen and a number.
KEY = r"[A-Z][A-Z0-9]+-[0-9]+"
KEYS = KEY + r"(?:\s*(?:/|,|&|\+)\s*" + KEY + r")*"
# The keys, then any separator a team likes (" - ", ": ", a space) and then any other character, so a bare key,
# or a key and separators alone, fails.
SUBJECT = re.compile(KEYS + r"(?![A-Za-z0-9])[\s:,./|-]*[^\s:,./|-]")
# Subjects git or Bitbucket write themselves, and the ones git rebase --autosquash folds away.
EXEMPT = re.compile(r'(?:Merge |Merged in |Revert "|(?:fixup|squash|amend)! )')
EXAMPLE = 'such as "PROJ-123 - Add totals" or "PROJ-123 / PROJ-456: Add totals"'
VERSION = r"[0-9]+(?:\.[0-9]+)+(?:-[-.a-zA-Z0-9]+)?"
VERSIONED = ("release", "hotfix")
ZERO = "0" * 40
PREFIX = re.compile(r"[a-z]+")


def subject_problem(subject):
    """Why a commit subject is refused, or None."""
    if EXEMPT.match(subject) or SUBJECT.match(subject):
        return None
    return "commit message '%s' must start with the Jira key, then what changed, %s" % (subject, EXAMPLE)


def message_problem(text):
    """The first line of a commit message that git has not commented out."""
    for line in text.splitlines():
        if line.startswith("#") or not line.strip():
            continue
        return subject_problem(line.rstrip())
    return None


def prefixes(p):
    """The profile's branch_prefixes, or None when it names none; a value that is not lowercase words is an error."""
    value = p.profile().get("branch_prefixes")
    if value is None:
        return None
    if not isinstance(value, list) or not value or not all(isinstance(v, str) and PREFIX.fullmatch(v) for v in value):
        raise UsageError("branch_prefixes in .baseline/profile.json must list lowercase prefixes such as [\"feature\", \"bugfix\"]")
    return value


def seen_prefixes(p):
    """The prefixes of the branches the remote already holds whose names carry a Jira key, most used first."""
    out = git(p.root, "for-each-ref", "--format=%(refname:short)", "refs/remotes").stdout.splitlines()
    counts = {}
    for name in out:
        found = re.fullmatch(r"[^/]+/([a-z]+)/" + KEY + r"[-._a-zA-Z0-9]*", name)
        if found:
            counts[found.group(1)] = counts.get(found.group(1), 0) + 1
    return sorted(counts, key=lambda k: (-counts[k], k))


def branch_pattern(p):
    named = r"(?:{})/{}[-._a-zA-Z0-9]*|(?:{})/{}".format("|".join(prefixes(p) or ["feature"]), KEY, "|".join(VERSIONED), VERSION)
    default = p.profile().get("default_branch")
    if isinstance(default, str) and default:
        named += "|" + re.escape(default)
    return re.compile(named)


def branch_problem(p, branch):
    """Why a branch name is refused, or None."""
    if branch_pattern(p).fullmatch(branch):
        return None
    names = prefixes(p) or ["feature"]
    return ("branch '%s' must be named <prefix>/<JIRA-KEY>-<topic> with a prefix of %s, such as %s/PROJ-123-short-topic, "
            "or release/<version> or hotfix/<version>, such as release/1.4.0" % (branch, ", ".join(names), names[0]))


def key_in(branch):
    """The Jira key a branch name carries, or None."""
    found = re.search(r"(?<![A-Za-z0-9])(" + KEY + r")", branch)
    return found.group(1) if found else None


def problems(p, revisions):
    """One line per commit in the revision list (rev-list arguments) whose subject has no key; merges are skipped."""
    run = git(p.root, "log", "--no-merges", "--format=%h%x09%s", *revisions, "--", check=False)
    if run.returncode != 0:
        raise UsageError("could not read the commits: " + run.stderr.strip())
    found = []
    for line in run.stdout.splitlines():
        short, _, subject = line.partition("\t")
        problem = subject_problem(subject)
        if problem:
            found.append("%s: %s" % (short, problem))
    return found


def pushed(p, sha, remote_sha):
    """Problems in the commits a push adds: the ones the remote's side of the branch lacks, or that no remote branch holds.

    A commit already on any remote branch, such as develop merged into the pushed branch, is not the pusher's to fix."""
    known = remote_sha != ZERO and git(p.root, "cat-file", "-e", remote_sha + "^{commit}", check=False).returncode == 0
    return problems(p, [sha, "--not", remote_sha, "--remotes"] if known else [sha, "--not", "--remotes"])


def commit_msg(path, out):
    """The commit-msg hook's entry: refuse a message file whose subject has no Jira key."""
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    except OSError as error:
        raise UsageError("cannot read the commit message file: %s" % error)
    problem = message_problem(text)
    if problem:
        out("refused: " + problem)
        return 1
    return 0


def push_check(p, ref, sha, remote_sha, out):
    """The pre-push hook's question about one pushed ref. The first line says whether the project is work or personal;
    a work project then gets each refusal on a line of its own, and exit 1 when there is one.
    Tags and other refs that are not branches are not checked; a deleted branch never reaches here."""
    try:
        is_work = p.is_work()
    except UsageError:
        # A profile that cannot be read is no work fact: the personal checks go on as they did.
        is_work = False
    if not is_work:
        out("personal")
        return 0
    out("work")
    if not ref.startswith("refs/heads/"):
        return 0
    found = []
    problem = branch_problem(p, ref[len("refs/heads/"):])
    if problem:
        found.append(problem)
    found += pushed(p, sha, remote_sha)
    for line in found:
        out("refused: " + line)
    return 1 if found else 0
