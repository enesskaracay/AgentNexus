"""File operations shared by the seeder, checkpoint capture, and renderer."""

from pathlib import Path
from tempfile import NamedTemporaryFile


HANDOFF_TEMPLATE = """# Handoff

## Task and goal

No handoff recorded yet.

## Completed and remaining work

## Changed files and decisions

## Tests, results, and errors

## Git state

## Next steps and constraints
"""
HANDOFF_MARKER = "<!-- agentnexus:generated-handoff -->\n"
HANDOFF_PATHS = ("HANDOFF.md", ".agentnexus/HANDOFF.md")
HANDOFF_TEMP_PREFIX = ".handoff-"


def owns_handoff(path: Path) -> bool:
    try:
        with path.open(encoding="utf-8") as stream:
            prefix = stream.read(len(HANDOFF_TEMPLATE) + 1)
    except (OSError, UnicodeError):
        return False
    return prefix.startswith(HANDOFF_MARKER) or prefix == HANDOFF_TEMPLATE


def write_text_atomic(path: Path, content: str, *, staging_directory: Path | None = None) -> None:
    stream = NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="\n", dir=staging_directory or path.parent,
        prefix=HANDOFF_TEMP_PREFIX if staging_directory is not None else ".agentnexus-", delete=False,
    )
    temporary = Path(stream.name)
    try:
        with stream:
            stream.write(content)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
