"""The one secret scanner. It reports file, line and pattern name, never the matched value."""
import re

PATTERNS = [
    ("private key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY")),
    ("AWS access key id", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{50,}\b")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b")),
    ("Anthropic or OpenAI key", re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_-]{32,}\b")),
    ("credential in URL", re.compile(r"://[^/\s:@]+:[^/\s:@]{6,}@[A-Za-z0-9.-]+")),
    # The pattern starts at the keyword, with no word characters before it: a search finds the same lines,
    # and a leading [a-z0-9_]* retried a long run of letters and digits, such as base64 in an SVG, from every start.
    ("hard-coded secret", re.compile(
        r"""(?i)(?:api[_-]?key|secret|token|password|passwd)[a-z0-9_]*['"]?\s*[:=]\s*"""
        r"""(?:['"][A-Za-z0-9/+_=.-]{16,}['"]|"""
        # An unquoted value must mix letters and digits, so a variable name is not mistaken for a secret.
        r"""(?=[A-Za-z0-9/+_=.-]*\d)(?=[A-Za-z0-9/+_=.-]*[A-Za-z])[A-Za-z0-9/+_=.-]{16,}\s*(?:#.*)?$)""")),
]
MAX_BYTES = 1_000_000


def scan_text(text):
    """Yield (line number, pattern name) for each suspected secret."""
    for number, line in enumerate(text.splitlines(), 1):
        if "baseline:allow-secret" in line:
            continue
        for name, pattern in PATTERNS:
            if pattern.search(line):
                yield number, name
                break


def is_env_file(rel):
    name = rel.rsplit("/", 1)[-1]
    return (name == ".env" or name.startswith(".env.")) and not name.endswith((".example", ".sample", ".template"))


def scan(project):
    findings = []
    for rel in project.files():
        if is_env_file(rel):
            findings.append((rel, 1, "tracked env file"))
            continue
        path = project.root / rel
        if path.stat().st_size > MAX_BYTES:
            continue
        data = path.read_bytes()
        if b"\0" in data[:4096]:
            continue
        for number, name in scan_text(data.decode("utf-8", errors="replace")):
            findings.append((rel, number, name))
    return findings
