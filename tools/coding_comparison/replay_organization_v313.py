"""Replay recorded OSA replies in order against each archived public menu. No new actions."""

from pathlib import Path
from collections import Counter, defaultdict
import sys, json

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_team_v311 as prev
from proworksim import software_organization_context_v313 as ctx

old = prev.old
OUT = prev.DEST.with_name("osa-context-v313")


def replay():
    decisions = []
    for row in old.read(prev.DEST.with_name("osa-team-v312") / "audit.json")["rows"]:
        if row["arm"] != "D":
            continue
        ep = old.ROOT / row["source"] / "episode"
        docs = defaultdict(dict)
        for path in (ep / "osa-api").glob("*/http_request.raw"):
            payload = json.loads(old.read(path)["messages"][-1]["content"])
            docs[payload["project"]["trigger"]["step"]][
                "organization_repair" if "repair" in payload else "organization"
            ] = path.parent / "http_response.raw"
        for rec in row["decisions"]:
            step = rec["step"]
            loc = ep / "decisions" / f"{step:04}"
            state = old.read(loc / "state.json")
            if rec["status"] == "unassessed_budget":
                continue

            def ask(wire, phase):
                if phase not in docs[step]:
                    raise LookupError("No historical response for this phase")
                return old.read(docs[step][phase])

            try:
                d, trace = ctx.Strategy(True).assess(
                    state, lambda wire, phase: prev.r.transport.send(ask, wire, phase)
                )
                route = d["choice"]
                status = (
                    route if route in ("KEEP", "ABSTAIN", "INVALID") else "valid_change_proposal"
                )
                if trace[0]["phase"] == "no_feasible_change":
                    status = "no_feasible_change"
                if status == "valid_change_proposal":
                    ctx.native.compile_choice(state, d)
            except LookupError:
                status = "missing_response"
                trace = []
            decisions.append(
                dict(
                    task=row["task"],
                    step=step,
                    previous=rec["status"],
                    fallback=rec["fallback"],
                    replayed=status,
                    annotation_flags=[x["audit_flags"] for x in trace if x.get("audit_flags")],
                    changed_menu=[
                        k
                        for k, v in (trace[0].get("menu") or {}).get("removed", {}).items()
                        if v == "inactive party"
                    ]
                    if trace
                    else [],
                )
            )
    result = dict(
        physical_calls=0,
        scope="Historical replies only. Never apply a change or infer a new score.",
        old=Counter(x["previous"] for x in decisions),
        now=Counter(x["replayed"] for x in decisions),
        format_subgroup=Counter(x["replayed"] for x in decisions if x["fallback"] == "format"),
        rows=decisions,
    )
    old.save(OUT / "decision-replay.json", result)
    print(result["old"], result["now"], result["format_subgroup"])


if __name__ == "__main__":
    replay()
