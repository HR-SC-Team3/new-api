#!/usr/bin/env python3
"""
Check the Alembic migration history. It needs no database.

Two rules:

1. The history has exactly one head. Two heads mean two migrations share a
   parent. Rebase one of them: set its `down_revision` to the other revision.
2. New revision IDs are random (made by `alembic revision -m "..."`), not
   hand-picked numbers like "0008". Two pull requests that both pick the
   next number clash. The old numbered IDs 0001-0007 stay as they are.
"""

import re
import sys
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

ROOT = Path(__file__).resolve().parents[1]

# Numbered IDs up to this value were made before the random-ID rule.
LAST_NUMBERED_REVISION = 7


def numbered_revision_errors(revisions):
    errors = []
    for revision in revisions:
        if re.fullmatch(r"[0-9a-f]{12}", revision):
            continue  # made by `alembic revision`, even if all digits
        if re.fullmatch(r"\d+", revision) and (
            int(revision) > LAST_NUMBERED_REVISION
        ):
            errors.append(
                f"Revision '{revision}' is a hand-picked number. "
                "Create migrations with: "
                'uv run alembic revision -m "<message>"'
            )
    return errors


def head_errors(heads):
    if len(heads) == 1:
        return []
    return [
        f"Found {len(heads)} Alembic heads: {', '.join(sorted(heads))}. "
        "Set the `down_revision` of your migration to the other head."
    ]


def main():
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    script = ScriptDirectory.from_config(config)

    revisions = [rev.revision for rev in script.walk_revisions()]
    errors = head_errors(script.get_heads())
    errors += numbered_revision_errors(revisions)

    for error in errors:
        print(f"ERROR: {error}")
    if errors:
        return 1

    print(f"OK: {len(revisions)} revisions, one head.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
