"""Validate release inputs before building or staging artifacts."""

import os
import re
import tomllib

from scripts.build_standalone import ROOT


def version() -> str:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "version"
    ]


def release_notes(tag: str, expected: str, changelog: str) -> str:
    if not re.fullmatch(r"v\d+\.\d+\.\d+", tag) or tag != f"v{expected}":
        raise ValueError(f"Expected tag v{expected}, got {tag}")
    sections = re.split(r"^## ", changelog, flags=re.MULTILINE)
    (section,) = [s for s in sections if s.startswith(f"[{expected}]")]
    notes = section.partition("\n")[2].strip()
    if not notes:
        raise ValueError(f"Missing changelog notes for {tag}")
    return notes


if __name__ == "__main__":
    if tag := os.environ.get("RELEASE_TAG"):
        release_notes(tag, version(), (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
