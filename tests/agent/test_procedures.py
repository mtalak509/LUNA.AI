"""Check the bundled translations and model-facing tool descriptions."""

import re
from pathlib import Path
from string import Formatter

from core.agent.pool import FULL_POOL
from core.agent.procedures import BUNDLED_PROCEDURES as ROOT
from core.agent.procedures import load_agent_prompt


def test_prompt_pairs_share_sections_and_placeholders() -> None:
    files = {file.relative_to(ROOT) for file in ROOT.rglob("*.md")}
    bases = {file.with_suffix("").with_suffix("") for file in files}
    assert files == {Path(f"{base}.{lang}.md") for base in bases for lang in ("en", "ru")}
    for base in bases:
        en, ru = (f"{base}.{lang}.md" for lang in ("en", "ru"))
        english, russian = (load_agent_prompt(ROOT, path) for path in (en, ru))
        assert english and russian and english != russian
        # The truncation marker is a literal from the file tool protocol.
        assert not re.search("[а-яё]", english.replace("вывод обрезан", ""), re.I), base
        assert re.search("[а-яё]", russian, re.I), base
        tags = r"^</?[a-z_]+>$"
        assert re.findall(tags, english, re.M) == re.findall(tags, russian, re.M), base
        if base.name.startswith("attachments"):
            assert fields(english) == fields(russian)


def fields(text: str) -> set[str]:
    return {name for _, name, _, _ in Formatter().parse(text) if name}


def test_tools_have_english_descriptions() -> None:
    assert not [t.name for t in FULL_POOL if re.search("[а-яё]", t.description, re.I)]
