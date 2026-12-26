"""Load bundled agent instructions from the procedures directory."""

from functools import cache
from pathlib import Path

BUNDLED_PROCEDURES = Path(__file__).parents[1] / "procedures"
DEFAULT_LANGUAGE = "en"


def prompt_filename(name: str) -> str:
    return f"{name}.{DEFAULT_LANGUAGE}.md"


MAIN_PROMPT_REL = prompt_filename("main_agent")
INIT_PROMPT_REL = prompt_filename("init_memory")


@cache
def bundled_prompt(name: str) -> str:
    """Load a static template shared by all sessions."""
    return load_agent_prompt(BUNDLED_PROCEDURES, prompt_filename(name))


def load_agent_prompt(procedures_root: Path, rel_path: str) -> str:
    """Remove procedure metadata before passing instructions to the model."""
    text = (procedures_root / rel_path).read_text(encoding="utf-8")
    if text.startswith("---"):
        text = text.split("---", 2)[-1]
    return text.strip()
