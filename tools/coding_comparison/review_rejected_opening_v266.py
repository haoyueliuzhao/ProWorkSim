"""Complete blind qualitative review of structurally rejected graphs, outside the locked roster."""

import fcntl
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_initial_planning_v266 as planning
from prepare_initial_panel_v266 import ART, GEN, read, save, digest


def main():
    protocol = read(ART / "binding-protocol.json")
    tasks = read(ART / "intake.json")["rows"]
    locked = read(ART / "factorial-protocol.json")
    frozen_ids = {r["instance_id"] for r in locked["rows"]}
    for row in tasks:
        iid = row["instance_id"]
        plan = read(ART / "bound-plans" / (iid + ".json"))
        if plan["status"] != "graph_rejected":
            continue
        if iid in frozen_ids:
            raise ValueError("A rejected opening entered the scored roster")
        path = ART / "supplemental-review" / (iid + ".json")
        folder = GEN / "planning" / iid / "nonexecution-review"
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if path.exists():
                continue
            public = read(ART / "inputs" / (iid + ".json"))
            label = protocol["blind"][iid]
            graphs = {
                label: plan["original_proposal"],
                ("B" if label == "A" else "A"): planning.init.baseline(public),
            }
            shown = {
                k: {
                    **{
                        n: graphs[k][n]
                        for n in ("members", "packages", "relations", "schedule", "final_signer")
                    },
                    "within_package_evidence": [],
                }
                for k in ("A", "B")
            }
            evidence = dict(
                task=iid,
                planned_label=label,
                public_hash=digest(public),
                original_graph_hash=digest(plan["original_proposal"]),
                scored_roster_hash=digest(locked),
                use="Supplemental evaluation of the original proposal only, after the scored roster was frozen. No score or compiler verdict in the reviewer input; cannot change eligibility.",
            )
            save(folder / "intent.json", evidence)
            client = planning.Client(row, "REVIEW", folder, "compare_openings")
            try:
                verdict = planning.audited_call(
                    client,
                    planning.BLIND,
                    dict(project=public, openings=shown),
                    planning.reviewer_schema(public),
                    lambda x: None,
                )
                evidence.update(status="reviewed", review=verdict)
            except Exception as exc:
                evidence.update(status="technical_unknown", error=repr(exc)[:600])
            save(path, {**evidence, "usage": planning.usage(iid, "REVIEW")})
            print(iid, evidence["status"])


if __name__ == "__main__":
    main()
