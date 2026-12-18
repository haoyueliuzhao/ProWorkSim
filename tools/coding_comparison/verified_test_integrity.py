"""Restore each tracked evaluation path independently in the disposable testbed."""

import re
import shlex
from proworksim.software_benchmark_test_reset_v099 import test_paths

MARKER = "PWS_VERIFIED_TEST_PATCH_APPLIED_V1"


def protect(lines, commit):
    """Do not let a new path disable checkout of all existing regression tests."""
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("Invalid evaluation revision")
    starts = [i for i, line in enumerate(lines) if line.startswith("git apply ") and "<<" in line]
    if len(starts) != 1:
        raise ValueError("Unexpected official test patch")
    apply = starts[0]
    checkout = "git checkout " + commit + " "
    before = [i for i in range(apply) if lines[i].startswith(checkout)]
    if not before:
        raise ValueError("Missing official test reset")
    # Test paths come from the frozen evaluator. No model-provided command or path.
    paths = shlex.split(lines[before[-1]][len(checkout) :])
    if paths[:1] == ["--"]:
        paths = paths[1:]
    delimiter = shlex.split(lines[apply].split("<<", 1)[1])
    if len(delimiter) != 1:
        raise ValueError("Unknown evaluation heredoc")
    end = lines.index(delimiter[0], apply + 1)
    # Include both sides of renames even when checkout only names the destination.
    patch_paths = test_paths("\n".join(lines[apply + 1 : end]))
    if not paths or not set(paths) <= set(patch_paths):
        raise ValueError("Unrecognized official test paths")
    paths = list(dict.fromkeys([*paths, *patch_paths]))
    words = " ".join(map(shlex.quote, paths))
    # Only touch the specific paths in the pinned recipe. Newly created files
    # must be absent before git apply, otherwise this score is indeterminate.
    restore = f"""for pws_test in {words}; do
  if git cat-file -e {commit}:"$pws_test" 2>/dev/null; then
    git --literal-pathspecs checkout {commit} -- "$pws_test" || exit 87
  elif [ -e "$pws_test" ] || [ -L "$pws_test" ]; then
    echo 'Evaluation fixture collides with a new candidate path' >&2
    exit 87
  fi
done"""
    lines[before[-1]] = restore
    lines[apply] += " || exit 87"
    lines.insert(end + 1, f"echo {MARKER}")
    return paths
