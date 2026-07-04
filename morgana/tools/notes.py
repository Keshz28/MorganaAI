"""Notes lookup — answer questions from the user's local notes.

Read-only. The notes folder is set in config.yaml (paths.notes_dir) and can
point anywhere — e.g. an Obsidian vault or a Documents subfolder.
"""

from pathlib import Path

from ..config import PROJECT_ROOT

_EXTENSIONS = {".md", ".txt"}
_MAX_MATCHES = 20
_MAX_NOTE_CHARS = 8000


def _notes_dir(config: dict) -> Path:
    raw = Path(config["paths"]["notes_dir"])
    return raw if raw.is_absolute() else PROJECT_ROOT / raw


def tools(config: dict):
    from . import Tool

    def search_notes(query: str) -> str:
        root = _notes_dir(config)
        if not root.exists():
            return f"The notes folder does not exist yet: {root}"
        # A line matches if it contains every word of the query, in any order —
        # "wifi password" should find "the wifi router password is...".
        words = [w for w in query.lower().split() if w]
        if not words:
            return "Empty search query."
        matches = []
        for path in sorted(root.rglob("*")):
            if path.suffix.lower() not in _EXTENSIONS or not path.is_file():
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for line_no, line in enumerate(text.splitlines(), 1):
                line_l = line.lower()
                if all(w in line_l for w in words):
                    rel = path.relative_to(root)
                    matches.append(f"{rel}:{line_no}: {line.strip()}")
                    if len(matches) >= _MAX_MATCHES:
                        return "\n".join(matches) + "\n(more matches truncated)"
        return "\n".join(matches) if matches else f"No notes matching '{query}'."

    def read_note(filename: str) -> str:
        root = _notes_dir(config)
        path = (root / filename).resolve()
        # Never read outside the notes folder, whatever the model passes in.
        if not path.is_relative_to(root.resolve()):
            return "That path is outside the notes folder — refused."
        if not path.is_file():
            return f"No note named '{filename}' in {root}."
        text = path.read_text(encoding="utf-8", errors="replace")
        if len(text) > _MAX_NOTE_CHARS:
            text = text[:_MAX_NOTE_CHARS] + "\n(note truncated)"
        return text

    return [
        Tool(
            name="search_notes",
            description=(
                "Search the user's notes folder for lines containing a keyword or phrase. "
                "Use when the user asks a question their notes might answer. Returns "
                "file names, line numbers, and matching lines."
            ),
            schema={"query": str},
            func=search_notes,
        ),
        Tool(
            name="read_note",
            description=(
                "Read the full text of one note by its relative filename (as returned by "
                "search_notes). Use after searching, to get the surrounding context."
            ),
            schema={"filename": str},
            func=read_note,
        ),
    ]
