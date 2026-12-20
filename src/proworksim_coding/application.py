"""Recognize a direct patch application, without accepting a dry run or masked errors."""

import re


def applied_snapshot(command):
    # The observer also checks exit status and resulting tree. A successful
    # && chain with a read-only diff implies the preceding apply succeeded.
    match = re.fullmatch(
        r"(?:cd /testbed && )?git apply (?:-- )?/tmp/pws-share-[a-z0-9_]+/([0-9a-f]{64})\.patch(?:[ \t]+2>&1)?"
        r"(?:[ \t]+&&[ \t]+git diff --stat)?",
        command.strip(),
    )
    return match[1] if match else None
