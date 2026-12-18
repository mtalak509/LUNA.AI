"""Display the read-only journal view without replaying agent events."""

from typing import Any

from rich.console import Console
from rich.text import Text

from cli.render import console, markdown_lines, tool_call_lines, tool_result_lines


def _visible_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    parts = []
    for block in content:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict) and block.get("type") in ("text", "output_text", None):
            if isinstance(text := block.get("text"), str):
                parts.append(text)
    return "".join(parts)


def render_history(history: dict[str, Any], out: Console = console) -> None:
    """Print the most recent summary and the messages retained after it."""
    if summary := history.get("summary"):
        out.print(Text("Summary", style="bold"))
        for line in markdown_lines(
            out, _visible_text(summary["data"]["content"]), preserve_breaks=True
        ):
            out.print(line)

    previous = ""
    for item in history["messages"]:
        role, data = item["type"], item["data"]
        text = _visible_text(data.get("content"))
        if role == "tool":
            lines = tool_result_lines(text, data.get("name"), data.get("status") == "error")
            if previous != "tools":
                out.print()
            for line in lines:
                out.print(line)
            previous = "tools"
            continue
        if text.strip():
            out.print()
            if role == "ai":
                for line in markdown_lines(out, text, preserve_breaks=True):
                    out.print(line)
            elif role == "human":
                out.print(Text.assemble(("> ", "bold yellow"), text))
            else:
                out.print(Text(f"{role}: {text}"))
            previous = role
        if role == "ai":
            for call in data.get("tool_calls") or []:
                if previous != "tools":
                    out.print()
                for line in tool_call_lines(call.get("name") or "?", call.get("args")):
                    out.print(line)
                previous = "tools"
