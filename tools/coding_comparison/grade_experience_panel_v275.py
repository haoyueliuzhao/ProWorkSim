"""Qualify the preselected environment and grade locked predictions in separate grader processes."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_experience_panel_v275 import ART, GEN, VERSION
from prepare_initial_panel_v266 import ROOT, RUN, read, save
from run_offline_scorer_v096 import launch_spec


def grade(iid, method):
    receipt = RUN / "scores" / VERSION / method / iid / "score.json"
    if not receipt.exists() and not receipt.parent.exists():
        cmd, env = launch_spec([str(Path(__file__).resolve()), "one", iid, method])
        scratch = GEN / "scratch"
        scratch.mkdir(parents=True, exist_ok=True)
        env["TMPDIR"] = str(scratch)
        log = GEN / "grading-logs" / (iid + "-" + method + ".log")
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("ab") as stream:
            subprocess.run(cmd, env=env, stdout=stream, stderr=stream, check=False)
    val = (
        read(receipt) if receipt.exists() else dict(resolved=None, reason="missing_grader_receipt")
    )
    return dict(
        resolved=val.get("resolved"),
        reason=val.get("reason"),
        receipt=str(receipt.relative_to(ROOT)),
    )


def qualify():
    rows = read(ART / "intake.json")["rows"]
    slots = [(r["instance_id"], m) for r in rows for m in ("gold", "empty")]
    with ThreadPoolExecutor(3) as pool:
        outcomes = dict(zip(slots, pool.map(lambda x: grade(*x), slots), strict=True))
    records = []
    for r in rows:
        iid = r["instance_id"]
        g, e = (outcomes[iid, m] for m in ("gold", "empty"))
        records.append(
            dict(
                task=iid, admitted=g["resolved"] is True and e["resolved"] is False, gold=g, empty=e
            )
        )
    save(
        ART / "environment-controls.json",
        dict(
            planned=len(rows),
            admitted=sum(x["admitted"] for x in records),
            rows=records,
            worker_calls=0,
        ),
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["qualify"]:
        qualify()
    elif sys.argv[1] == "one":
        from score_verified25 import score

        score(sys.argv[2], sys.argv[3], VERSION, VERSION, frozen_panel=ART / "intake.json")
