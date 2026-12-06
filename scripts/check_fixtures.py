#!/usr/bin/env python3
"""Check that the tests hold no real email address (the charity's privacy plan of December 2026, Part C, item 7).

    python3 scripts/check_fixtures.py

Every tracked file under the test folders is read, and each email address in it must be one that can belong to
nobody: at example.org, example.com or example.net, under a reserved ending (.example, .test, .invalid), or one of
the Where They Stand sites' own. Anything else is listed and the check fails, so a real person's address copied
from a report, a statement or a source cannot stay in the repository, which is public.

An address that has to stay (the code under test treats its domain specially, say) goes in
scripts/fixtures-allow.txt, one to a line with the reason after a "#". Only the standard library is used, and the
same file serves every Where They Stand repository: change it in one, then copy it.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# where tests and their recorded files live, in any of the family's repositories
FOLDERS = ("tests", "test", "web/tests", "web/src/__tests__", "eval")
ALLOW_FILE = ROOT / "scripts" / "fixtures-allow.txt"
# the sites' own domains: an address at one of these is the site's, not a person's
OWN = {"wheretheystand.uk", "wherempsstand.com", "wherecouncilsstand.com", "wherecountriesstand.com",
       "wherelandlordsstand.com", "wherelivesstand.com"}
RESERVED_DOMAINS = {"example.org", "example.com", "example.net"}
RESERVED_ENDINGS = (".example", ".test", ".invalid", ".localhost")
# an address: the domain in lower case, ending in letters (so "action@v4" and "name@2.0.1" are not one)
ADDRESS = re.compile(r"(?<![A-Za-z0-9._%+-])([A-Za-z0-9._%+-]+)@((?:[a-z0-9-]+\.)+[a-z]{2,})(?![a-z0-9-])")
BINARY = re.compile(r"\.(png|jpe?g|gif|ico|webp|woff2?|parquet|gz|zip|pdf|docx?|sqlite|db|lance|bin)$", re.I)


def allowed_domain(domain: str) -> bool:
    return (domain in OWN or domain in RESERVED_DOMAINS or domain.endswith(RESERVED_ENDINGS)
            or any(domain.endswith("." + own) for own in OWN | RESERVED_DOMAINS))


def allow_list(path: Path = ALLOW_FILE) -> set[str]:
    if not path.is_file():
        return set()
    lines = (line.split("#", 1)[0].strip().lower() for line in path.read_text(encoding="utf-8").splitlines())
    return {line for line in lines if line}


def tracked(root: Path = ROOT) -> list[Path]:
    """The files git tracks under the test folders (every file there, where git is not to be had)."""
    there = [folder for folder in FOLDERS if (root / folder).is_dir()]
    if not there:
        return []
    try:
        out = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--", *there], capture_output=True,
                             check=True).stdout.decode()
        names = [name for name in out.split("\0") if name]
    except (OSError, subprocess.CalledProcessError):
        names = [str(p.relative_to(root)) for folder in there for p in (root / folder).rglob("*") if p.is_file()]
    return [root / name for name in names if not BINARY.search(name) and "__pycache__" not in name]


def found(files: list[Path], allow: set[str], root: Path = ROOT) -> list[tuple[str, int, str]]:
    """(file, line, address) for each address that is not one nobody can have, in order."""
    out = []
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for number, line in enumerate(text.splitlines(), 1):
            for match in ADDRESS.finditer(line):
                address = f"{match[1]}@{match[2]}".lower()
                if not allowed_domain(match[2]) and address not in allow:
                    out.append((str(path.relative_to(root)), number, address))
    return out


def main() -> int:
    problems = found(tracked(), allow_list())
    for name, number, address in problems:
        print(f"{name}:{number}: {address}")
    if problems:
        print(f"\n{len(problems)} email address(es) in the tests that could be a real person's. Use an address at "
              "example.org (or under .example), or, if it must stay, add it to scripts/fixtures-allow.txt with the "
              "reason.")
        return 1
    print("The tests hold no email address that could be a real person's.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
