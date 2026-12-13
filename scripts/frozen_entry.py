"""Console entry point for the standalone build."""

import sys

if sys.platform == "win32" and sys.argv[1:2] == ["--luna-shell-helper"]:
    from core.agent.shell._windows_bootstrap import run_frozen_helper

    raise SystemExit(run_frozen_helper(sys.argv[2:]))

from cli.app import run

run()
