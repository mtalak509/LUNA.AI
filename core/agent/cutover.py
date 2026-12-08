"""One-time retirement of pre-catalog data after the old processes have stopped."""

from __future__ import annotations

import argparse
import re
import shutil
from pathlib import Path

from core.agent.catalog import cleanup_legacy
from core.agent.ownership import Lease
from core.config import LUNA_HOME


def retire_legacy(home: Path) -> None:
    with Lease(home / ".cutover-v1.lock"):
        sessions = home / "sessions"
        if sessions.is_dir() and not sessions.is_symlink():
            for path in sessions.glob(".creating-*"):
                if (
                    re.fullmatch(r"\.creating-[a-z0-9_]{8}", path.name)
                    and not path.is_symlink()
                    and path.is_dir()
                ):
                    shutil.rmtree(path)
        done = home / ".cutover-v1.done"
        if done.exists():
            return
        cli = home / "cli"
        if not cli.is_symlink() and (
            (cli / "dev/workspace").is_dir() or (cli / ".legacy-dev").is_dir()
        ):
            (cli / "history").unlink(missing_ok=True)
        cleanup_legacy(home)
        done.touch(exist_ok=False)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--retire-legacy",
        action="store_true",
        required=True,
        help="Delete recognised legacy conversations after stopping all CLI and web processes.",
    )
    parser.parse_args()
    retire_legacy(LUNA_HOME)


if __name__ == "__main__":
    main()
