"""Paired public menu audit. No worker restarts and no use of hidden scores."""

from collections import Counter
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from proworksim import software_product_flow as flow


def read(path):
    return json.loads(path.read_bytes())


def scan(version):
    rows = []
    totals = Counter()
    for ep in sorted((ROOT / ("runs/local-" + version) / "generation/Q-D").glob("*/episode")):
        totals["tasks"] += 1
        for p in sorted((ep / "decisions").glob("*/assessment.json")):
            trace = read(p)
            if not trace or trace[0]["phase"] != "organization":
                continue
            totals["windows"] += 1
            state = read(p.with_name("state.json"))
            work = state["organization_graph"]["work"]
            choices = trace[0]["menu"]["available"]
            blocked = [
                key
                for key in choices
                if flow.would_block_own_input(work, state["candidates"][key]["operations"])
            ]
            decision = read(p.with_name("decision.json"))
            actual = decision["completed"]
            if blocked:
                totals["affected_windows"] += 1
                totals["affected_choices"] += len(blocked)
                activated = flow.would_block_own_input(work, actual)
                totals["activated"] += activated
                rows.append(
                    dict(
                        task=ep.parent.name,
                        step=decision["opportunity"],
                        removed=blocked,
                        activated=activated,
                        retained=len(choices) - len(blocked),
                    )
                )
            for op in actual:
                if op["operation"] == "OWNER":
                    job = work.get(op["task"], {})
                    sources = flow.review_inputs(work)
                    if any(op["task"] in sources.get(u, []) for u in job.get("dependencies", ())):
                        totals["owner_changes_while_waiting_on_review"] += 1
    return dict(counts=totals, windows=rows)


if __name__ == "__main__":
    result = {v: scan(v) for v in ("v330r2", "v331")}
    print({k: v["counts"] for k, v in result.items()})
    if "--save" in sys.argv:
        assert (ROOT / "runs/local-v331/generation/summary.json").is_file()
        (ROOT / "artifacts/local-v331/product-flow-audit.json").write_text(
            json.dumps(result, indent=2) + "\n"
        )
