"""r5 historical inputs with r6 advisory logic. No model or grading access."""

from pathlib import Path
import csv
import json
from proworksim import software_repair_cycle as cycle
from proworksim import software_coding_surface as surface
from proworksim import software_candidate_history as history

ROOT = Path(__file__).resolve().parents[2]
GEN = ROOT / "runs/local-v333r3/generation/Q-D"
OUT = ROOT / "artifacts" / surface.VERSION


def replay():
    with (ROOT / "artifacts/local-v333r3/outcomes/actions.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    checks = []
    cursors = 0
    pure_merges = 0
    for task in sorted({r["task"] for r in rows}):
        ep = GEN / task / "episode"
        events = json.loads((ep / "boundary.json").read_bytes())["outcomes"]
        for r in (x for x in rows if x["task"] == task):
            if r["cursor_text_none"] == "True" and r["refusal"] == "source_cursor_invalid":
                args = events[int(r["step"]) - 1]["decision"]["arguments"]
                assert "cursor" not in surface.normalize(None, r["member"], r["action"], args)
                cursors += 1
            if r["action"] != "submit_integration" and not r["last_merge"]:
                continue
            wire = json.loads((ep / "api" / r["request"] / "http_request.raw").read_bytes())
            ctx = json.loads(wire["messages"][-1]["content"])["decision_context"]
            names = {f["function"]["name"] for f in wire["tools"]}
            if r["last_merge"] and r["action"] == "diff_workspace":
                assert "before time runs out" in ctx["next_choice"]
                ctx["next_choice"] = "merged"
                history.release_prompt(
                    ctx, dict(kind="non_test_changes", operation="integrate"), names
                )
                assert ctx["next_choice"] == "merged"
                pure_merges += 1
                continue
            risks = ctx["regression_review"]["risks"]
            failed = [
                dict(new_regression=bool((risk.get("contrast") or {}).get("pass_to_failure")))
                for risk in risks
                if risk["relation"] == "CURRENT_FAILED"
            ]
            signal = dict(
                test_only=(ctx.get("candidate_history") or {}).get("kind") == "test_only",
                failures=failed,
                recheck=[],
                needs_repair=bool(failed),
            )
            cycle.advise(ctx, names, dict(repair=signal))
            assert bool(ctx.get("repair_advice")) == bool(failed)
            checks.append(
                dict(
                    task=task,
                    step=int(r["step"]),
                    observed_risk=bool(failed),
                    advice=ctx.get("repair_advice"),
                    signing_allowed="submit_integration" in names,
                )
            )
    assert (
        cursors == 12
        and pure_merges == 1
        and len(checks) == 6
        and sum(r["observed_risk"] for r in checks) == 5
    )
    assert all(r["signing_allowed"] for r in checks)
    return dict(
        scope="Recorded worker observations only. No model response predicted, no live organization state reconstructed.",
        signer=checks,
        invalid_none_cursor_normalized=cursors,
        pure_merge_reminder_removed=pure_merges,
    )


if __name__ == "__main__":
    (OUT / "regression-replay.json").write_text(json.dumps(replay(), indent=2) + "\n")
