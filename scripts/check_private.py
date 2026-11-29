"""Fail if a private string appears in a tracked or staged file, or in the git log.

Patterns are read, one per line, from an ignored file. Matching is case-insensitive on fixed strings.
Exit codes: 0 clean, 1 hit (prints where), 2 pattern file missing or empty.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATTERNS = ROOT / "_private_plans" / "personal_strings.txt"


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True).stdout


def main() -> int:
    try:
        lines = PATTERNS.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        lines = []
    patterns = [line.strip().casefold() for line in lines if line.strip()]
    if not patterns:
        print(f"pattern file missing or empty: {PATTERNS.relative_to(ROOT)}", file=sys.stderr)
        return 2

    def hit(data: bytes) -> bool:
        text = data.decode("utf-8", errors="replace").casefold()
        return any(pattern in text for pattern in patterns)

    found = []
    for name in git("ls-files", "-z").decode().split("\0")[:-1]:
        path = ROOT / name
        # Check the staged content and the working copy: either one can differ from the other.
        staged = git("cat-file", "blob", f":{name}")
        working = path.read_bytes() if path.is_file() and not path.is_symlink() else b""
        if hit(name.encode()) or hit(staged) or hit(working):
            found.append(name)
    # --all covers every branch, tag and stash, not just HEAD.
    if hit(git("log", "--all", "--format=%an %ae %cn %ce %B")):
        found.append("git log")

    for name in found:
        print(name)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
