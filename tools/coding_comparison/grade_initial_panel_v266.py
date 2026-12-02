"""Grade an isolated, locked candidate using the pinned Verified targets and per-task image."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from prepare_initial_panel_v266 import ART, GEN, RUN, VERSION, read, save
from run_offline_scorer_v096 import launch_spec


def grade(iid, label):
    tries = []
    for revision in (VERSION, VERSION + "-locked-retry"):
        out = RUN / "scores" / revision / label / iid
        receipt = out / "score.json"
        if not out.exists():
            cmd, env = launch_spec(
                [str(Path(__file__).resolve()), "official", iid, label, revision]
            )
            env["TMPDIR"] = str(GEN / "scratch")
            log = GEN / "scoring-logs" / iid / (label + "-" + revision + ".log")
            log.parent.mkdir(parents=True, exist_ok=True)
            with log.open("ab") as writer:
                subprocess.run(cmd, env=env, stdout=writer, stderr=writer, check=False)
        r = (
            read(receipt)
            if receipt.is_file()
            else dict(resolved=None, reason="Missing scorer receipt")
        )
        tries.append(dict(revision=revision, path=str(receipt.relative_to(ART.parents[1])), **r))
        if type(r.get("resolved")) is bool:
            break
    return dict(resolved=tries[-1]["resolved"], attempts=tries)


def qualify():
    order = read(ART / "bound-review-results.json")["eligible"]
    selected = []
    records = {}
    with ThreadPoolExecutor(6) as pool:
        for offset in range(0, len(order), 8):
            slots = 8 - len(selected)
            if not slots:
                break
            wave = order[offset : offset + 8]
            jobs = {(iid, k): pool.submit(grade, iid, k) for iid in wave for k in ("gold", "empty")}
            for iid in wave:
                checks = {k: jobs[iid, k].result() for k in ("gold", "empty")}
                qualified = (
                    checks["gold"]["resolved"] is True and checks["empty"]["resolved"] is False
                )
                records[iid] = dict(qualified=qualified, checks=checks)
                if qualified and len(selected) < 8:
                    selected.append(iid)
            save(
                ART / "scoring-controls.json",
                dict(order=order, selected=selected, controls=records),
            )
    save(
        ART / "scoring-controls.json",
        dict(order=order, selected=selected, controls=records, closed=True),
    )
    print("Qualified", selected, flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "qualify":
        qualify()
    elif sys.argv[1] == "official":
        from score_verified25 import score

        task, label, revision = sys.argv[2:]
        assert revision in (VERSION, VERSION + "-locked-retry") and label in (
            "gold",
            "empty",
            "K",
            "I",
            "D",
            "ID",
            "K-delivery",
            "I-delivery",
            "D-delivery",
            "ID-delivery",
        )
        assert task in {r["instance_id"] for r in read(ART / "intake.json")["rows"]}
        score(task, label, revision, generation=VERSION, frozen_panel=ART / "intake.json")
