"""L0 through L3. Record work and use after activation without imputing causality."""

import json
from export_review_v313_v315 import ART, GEN, B, C, OUT, task_log, load


def spans(row):
    ep = GEN / (B if row["stage"] == "315" else C) / "D" / row["task"] / "episode"
    history = list(map(json.loads, (ep / "graph-history.jsonl").read_text().splitlines()))
    chain = {
        x["chain"]: x["event"]
        for x in map(json.loads, (ep / "event-links.jsonl").read_text().splitlines())
    }
    events = task_log(ep)
    patches = {x["id"] for x in row["peer_patches"]}
    for change in row["changes"]:
        n = change["step"]
        stop = change["next_change_or_end"]
        start = next(r for r in history if r["opportunity"] == n and r["reason"] == "OSA")
        finish = next(r for r in history if r["opportunity"] == stop and r["reason"] == "worker")
        lo = chain[start["evidence"]["project_event_chain"]]
        hi = chain[finish["evidence"]["project_event_chain"]] if stop > n else lo
        work = [
            e for e in events if lo < e["sequence"] <= hi and e["actor_id"] == change["producer"]
        ]
        published = [e["patch_id"] for e in work if e["kind"] == "patch_fixed"]
        direct = sorted(set(published) & patches)
        output = [
            dict(event=e["sequence"], kind=e["kind"], source=e.get("source_reference"))
            for e in work
            if e["kind"]
            in ["work_message", "handoff", "patch_fixed", "edit", "submit", "patch_integrated"]
            or e["kind"] == "test"
            and e.get("executed")
            and ((e["public_execution"]["execution"].get("counts") or {}).get("tests_run") or 0) > 0
        ]
        yield dict(
            stage=row["stage"],
            task=row["task"],
            step=n,
            stop=stop,
            producer=change["producer"],
            L0=dict(offered_dimensions=change["dims"], actual_graph_fields=change["fields"]),
            L1=dict(
                turns=change["turns"],
                actions=change["actions"],
                priority_next=change.get("priority_next"),
            ),
            L2=dict(recorded_events=output, published=published, incremental_value=None),
            L3=dict(
                included_new_peer_patch=direct,
                terminal_delivery=row["delivery"],
                causal_impact=None,
            ),
        )


def main():
    rows = [x for row in load(OUT / "episode-evidence.json") if row["changes"] for x in spans(row)]
    counts = {}
    for stage in ("315", "315.2"):
        sub = [x for x in rows if x["stage"] == stage]
        counts[stage] = dict(
            changes=len(sub),
            graph_changes=sum(bool(x["L0"]["actual_graph_fields"]) for x in sub),
            op_success=sum(bool(x["L1"]["actions"]) for x in sub),
            events=sum(bool(x["L2"]["recorded_events"]) for x in sub),
            peer_patch_included=sum(bool(x["L3"]["included_new_peer_patch"]) for x in sub),
        )
    print(counts)
    (ART / "osa-context-v316" / "activation-review.json").write_text(
        json.dumps(dict(counts=counts, rows=rows), indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
