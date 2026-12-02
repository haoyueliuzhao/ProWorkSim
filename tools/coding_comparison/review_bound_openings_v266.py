"""Blind comparison of the originally designated final responses after a label-binding correction."""

import fcntl
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_initial_planning_v266 as phase
from proworksim.software_opening_bindings_v266 import bind
from jsonschema import ValidationError

ART, GEN, read, save = phase.ART, phase.GEN, phase.read, phase.save


def bound_inputs(row):
    task = row["instance_id"]
    p = read(ART / "inputs" / (task + ".json"))
    raw = GEN / "planning" / task / "builder/api"
    matches = []
    for f in raw.glob("*/request.json"):
        if read(f)["payload"]["request_id"].endswith(":repair"):
            matches.append(f.with_name("response.json"))
    if len(matches) != 1:
        raise ValueError("Expected the unique originally designated final planning response")
    response = read(matches[0])
    calls = response["choices"][0]["message"].get("tool_calls") or []
    if len(calls) != 1 or calls[0]["function"]["name"] != "submit_initial_graph":
        raise ValueError("Incomplete original submission")
    proposed = json.loads(calls[0]["function"]["arguments"])
    result = dict(
        task=task,
        project_hash=phase.digest(p),
        original_proposal=proposed,
        source_response=dict(
            path=str(matches[0].relative_to(phase.ROOT)),
            sha256=sha256(matches[0].read_bytes()).hexdigest(),
        ),
        planning_usage=phase.usage(task, "PLAN"),
    )
    try:
        canonical = bind(p, proposed)
        default = bind(p, phase.init.baseline(p))
        result.update(
            status="compiled",
            planned=canonical,
            default=default,
            organization_hash=phase.digest(canonical),
        )
    except (ValueError, ValidationError) as exc:
        result.update(status="graph_rejected", reason=str(exc).splitlines()[0])
    return result


def freeze():
    if (ART / "binding-protocol.json").exists():
        raise ValueError("Binding protocol already frozen")
    original = read(ART / "planning-results.json")
    assert len(original["statuses"]) == 12 and not original["eligible"]
    rows = read(ART / "intake.json")["rows"]
    snapshot = []
    for row in rows:
        r = bound_inputs(row)
        save(ART / "bound-plans" / (r["task"] + ".json"), r)
        snapshot.append(dict(task=r["task"], status=r["status"], sha256=phase.digest(r)))
    save(
        ART / "binding-protocol.json",
        dict(
            rule="Use the unique original repair response for every task, without selecting across attempts. Bind a single arbitrary package name to work_root, keep nonblocking within-package references as annotations, and permit the channel implied by an explicitly assigned cross-member duty. Preserve all raw choices, rejections and charges. No grade used.",
            plans=snapshot,
            code={
                str(f.relative_to(phase.ROOT)): sha256(f.read_bytes()).hexdigest()
                for f in (
                    Path(__file__),
                    phase.ROOT / "src/proworksim/software_opening_bindings_v266.py",
                )
            },
            blind=read(ART / "planning-protocol.json")["blind_labels"],
        ),
    )


def review(row, protocol):
    task = row["instance_id"]
    folder = GEN / "planning" / task / "bound-review"
    folder.mkdir(parents=True, exist_ok=True)
    target = ART / "reviews" / (task + ".json")
    p = read(ART / "inputs" / (task + ".json"))
    plans = read(ART / "bound-plans" / (task + ".json"))
    assert phase.digest(plans) == next(r["sha256"] for r in protocol["plans"] if r["task"] == task)
    with (folder / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if target.exists():
            return read(target)
        result = dict(task=task, status=plans["status"])
        if plans["status"] == "compiled":
            try:
                label = protocol["blind"][task]
                rev = "B" if label == "A" else "A"
                by = {label: plans["planned"], rev: plans["default"]}
                shown = {
                    k: {
                        **{
                            n: by[k]["graph"][n]
                            for n in (
                                "members",
                                "packages",
                                "relations",
                                "schedule",
                                "final_signer",
                            )
                        },
                        "within_package_evidence": by[k]["within_package_evidence"],
                    }
                    for k in ("A", "B")
                }
                client = phase.Client(row, "REVIEW", folder, "compare_openings")
                verdict = phase.audited_call(
                    client,
                    phase.BLIND,
                    dict(project=p, openings=shown),
                    phase.reviewer_schema(p),
                    lambda x: None,
                )
                result.update(
                    status="eligible"
                    if all(verdict[k]["executable"] == "usable" for k in ("A", "B"))
                    else "review_not_admitted",
                    planned_label=label,
                    review=verdict,
                )
            except Exception as exc:
                result.update(status="review_technical_unknown", error=repr(exc)[:700])
        result["usage"] = phase.usage(task, "REVIEW")
        save(target, result)
        return result


if __name__ == "__main__":
    if sys.argv[1] == "freeze":
        freeze()
    else:
        protocol = read(ART / "binding-protocol.json")
        assert all(
            sha256((phase.ROOT / f).read_bytes()).hexdigest() == h
            for f, h in protocol["code"].items()
        )
        rows = read(ART / "intake.json")["rows"]
        with ThreadPoolExecutor(6) as pool:
            reviews = list(pool.map(lambda r: review(r, protocol), rows))
        eligible = [r["task"] for r in reviews if r["status"] == "eligible"]
        save(
            ART / "bound-review-results.json",
            dict(
                statuses={r["task"]: r["status"] for r in reviews},
                eligible=eligible,
                scored_order=eligible[:8],
            ),
        )
        print([(r["task"], r["status"]) for r in reviews], flush=True)
