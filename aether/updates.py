"""Display local release notes without network calls or a Markdown/HTML renderer."""

from pathlib import Path


def read_changes() -> list[dict]:
    """Only version headings, section names and plain list items are shown."""
    root = Path(__file__).resolve().parent.parent
    try:
        with (root / "CHANGELOG.md").open("r", encoding="utf-8") as source:
            lines = source.read(128 * 1024).splitlines()
    except (OSError, UnicodeError):
        return []
    return parse_changes(lines)


def parse_changes(lines) -> list[dict]:
    entries = []
    for raw in lines:
        line = raw.replace("**", "").replace("`", "")
        if line.startswith("## "):
            entries.append({"title": line[3:], "sections": []})
        elif entries and line.startswith("### "):
            entries[-1]["sections"].append({"label": line[4:], "items": []})
        elif entries and line.startswith("- ") and entries[-1]["sections"]:
            entries[-1]["sections"][-1]["items"].append(line[2:])
    return [item for item in entries if item["sections"]]
