"""Public arithmetic checks on two disputed verdicts, separate from official repository grading."""

from pathlib import Path
import json
import sympy
from sympy.combinatorics import Permutation

root = Path(__file__).resolve().parents[2]
art = root / "artifacts/osa-self-refine-v257"
rows = json.loads((art / "decisions.json").read_bytes())


def plan(task, arm, rep):
    r = next(x for x in rows if (x["task"], x["arm"], x["rep"]) == (task, arm, rep))
    return r["final"]["answer"]["work_plan"]["primary_check"]


p = plan("sympy__sympy-12481", "C", 1)
assert "Permutation(2)" in p["expected"]
actual = Permutation([[0, 1], [0, 1]])
other = Permutation(2)
keys = json.loads((art / "cross-check.json").read_bytes())
entry = next(r for r in keys["rows"] if r["id"] == "ab991c532f")
task, rep, arm, _ = entry["key"].split("/")
f = plan(task, arm, int(rep[1:]))
assert "65536" in f["input"] and "131072" in f["input"]
n = 65536
pair_count = 2 * n * (n - 1)
data = dict(
    usage="Retrospective CPU checks, no benchmark patch or official score.",
    permutation=dict(
        library_version=sympy.__version__,
        input_array_form=actual.array_form,
        comparator_array_form=other.array_form,
        same=actual == other,
    ),
    identical_labels=dict(
        clusters=2,
        cluster_size=n,
        ordered_distinct_pairs=pair_count,
        model_claim=131072,
        correct_Fowlkes_Mallows=1,
    ),
)
(art / "example-controls.json").write_text(json.dumps(data, indent=2) + "\n")
print(data)
