"""Compare row-level evidence checks with whole-plan admission on every archived state."""

from collections import Counter
import json
from pathlib import Path

from proworksim import software_osa_reference_v255_5 as sections
from proworksim import software_osa_verification_v255_4 as paired

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "artifacts"
RUN = ROOT / "runs/coding-baselines-25-20261130/generation"


def audit(version):
    folder = ART / version
    results = json.loads((folder / "results.json").read_bytes())
    by_task = []
    total = Counter()
    for task, responses in results.items():
        state = json.loads((RUN / version / task / "state.json").read_bytes())
        sources = sections.passages(state)
        counts = Counter(plans=3, baseline_valid=sum(z["valid"] for z in responses["A"]))
        for z in responses["B"]:
            counts["valid"] += z["valid"]
            a = z.get("answer") or {}
            plan = a.get("work_plan")
            choice = a.get("choice")
            if not isinstance(plan, dict) or not isinstance(choice, str):
                continue
            binding = paired.preflight.prior.options(state).get(choice)
            if binding is None:
                continue
            checks = plan.get("checks")
            if not isinstance(checks, list) or not checks:
                continue
            counts["with_check_rows"] += 1
            good = bad = 0
            for row in checks:
                counts["total_rows"] += 1
                if not isinstance(row, dict) or not isinstance(row.get("reference"), str):
                    counts["malformed_rows"] += 1
                    bad += 1
                    continue
                ref = row["reference"]
                if version.endswith("-4") and row.get("basis") == "issue":
                    kind = "quote"
                elif version.endswith("-5") and "@expected" in ref.casefold():
                    kind = "section"
                else:
                    kind = "method"
                try:
                    if kind == "quote":
                        paired.quoted_reference(state, binding[1], ref)
                    elif kind == "section":
                        passage = sources[ref.strip()]
                        paired.quoted_reference(state, binding[1], passage)
                    else:
                        if version.endswith("-4") and row.get("basis") != "derive":
                            raise ValueError("Missing basis")
                        if (
                            not ref.strip()
                            or ref.strip() == row.get("input", "").strip()
                            or paired.preflight.SCALAR.fullmatch(ref.strip())
                        ):
                            raise ValueError("Missing independent method")
                        paired.preflight.render_expected(ref.strip(), state, binding[1])
                    counts[kind + "_typed"] += 1
                    good += 1
                except (KeyError, ValueError):
                    counts[kind + "_rejected"] += 1
                    bad += 1
            if bad:
                counts["plans_with_reference_error"] += 1
                counts["mixed_reference_plans"] += bool(good)
                counts["typed_rows_in_mixed_plans"] += good
        total.update(counts)
        by_task.append(dict(task=task, has_labeled_section=bool(sources), counts=dict(counts)))
    return dict(totals=dict(total), by_task=by_task)


if __name__ == "__main__":
    data = {v: audit("osa-verification-" + v) for v in ("v256-4", "v256-5")}
    data["unit"] = (
        "All first B responses per task. Typed rows satisfy the reference field checks only; independent method quality is reviewed separately."
    )
    (ART / "osa-verification-v256-5/reference-coverage.json").write_text(
        json.dumps(data, indent=2) + "\n"
    )
