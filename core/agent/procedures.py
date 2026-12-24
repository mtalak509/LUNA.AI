"""Load bundled agent instructions from the procedures directory."""

from pathlib import Path

MAIN_PROMPT_REL = "main_agent.ru.md"


def load_agent_prompt(procedures_root: Path, rel_path: str) -> str:
    """Remove procedure metadata before passing instructions to the model."""
    text = (procedures_root / rel_path).read_text(encoding="utf-8")
    if text.startswith("---"):
        text = text.split("---", 2)[-1]
    return text.strip()
