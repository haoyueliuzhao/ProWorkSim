"""Read-only comparison of the v333 run with the same v331 tasks and opening plans."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
EDITION = "local-v333" if "--pre-dispatch" in sys.argv else "local-v333r1"
WORK = ROOT / "runs" / EDITION
GEN = WORK / "generation"
ART = ROOT / "artifacts" / EDITION
OLD = WORK.with_name("local-v331") / "generation"
EDITS = {"replace_file", "write_file", "create_file", "delete_file", "rename_file"}


def load(path, default=None):
    try:
        return json.loads(path.read_bytes())
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def actions(events):
    counts = Counter()
    seen = {}
    publications = {}
    evidence = []
    for step, row in enumerate(events, 1):
        decision = row.get("decision") or {}
        name = decision.get("action")
        response = row.get("response") or {}
        member = row.get("worker_id")
        if not response.get("ok"):
            code = ((response.get("error") or {}).get("rejection") or {}).get("code")
            if code:
                counts["rejected/" + code] += 1
            continue
        result = response.get("result") or {}
        if name in EDITS:
            counts["edits"] += 1
        if name in {"run_tests", "run_patch_review_tests"} and result.get("executed"):
            counts["executed_tests"] += 1
            counts["tests_missing_receipt"] += int(not result.get("test_receipt"))
        if name == "fix_patch":
            publications[result["patch_id"]] = (member, result["source_reference"])
            counts["publications"] += 1
        if name == "integrate_patch":
            pid = result["patch_id"]
            counts["merges"] += 1
            if pid in publications:
                author, ref = publications[pid]
                key = member, author, ref["object_id"], ref["version_id"]
                if key in seen:
                    counts["same_source_remerged"] += 1
                    evidence.append(dict(step=step, member=member, previous=seen[key], patch=pid))
                seen[key] = pid
            else:
                counts["merges_without_publication_reference"] += 1
        if name == "complete_work":
            counts["confirmed_packages"] += 1
            counts["confirmed_prior_publication"] += int(result.get("patch_id") in publications)
        if name == "request_organization":
            counts["reports"] += 1
        if name == "submit_integration":
            counts["signed"] += 1
    return dict(counts=counts, repeat_details=evidence)


def inspect(task, plan):
    base = GEN / "Q-D" / task
    ep = base / "episode"
    status = load(base / "generation-status.json", {})
    calls = load(base / "local-calls.json", [])
    opening = load(base / "opening.json")
    end = load(base / "endpoints.json", {})
    state = status.get("status", "started" if (base / "started.json").exists() else "waiting")
    result = dict(
        task=task,
        state=state,
        calls=len(calls),
        worker=sum(c["role"] == "worker" for c in calls),
        osa=sum(c["role"] == "osa" for c in calls),
        reasoning_calls=sum(
            bool(c.get("reasoning_present") or c.get("reasoning_tokens")) for c in calls
        ),
        physical_tokens=sum(c["total_tokens"] for c in calls),
        termination=status.get("termination"),
        code=end.get("code", {}).get("resolved"),
        delivery=end.get("delivery", {}).get("resolved"),
    )
    if status.get("error"):
        result["error"] = str(status["error"])[:300]
    if opening:
        if opening != load(OLD / "Q-D" / task / "opening.json"):
            raise ValueError("Different opening")
        result["team_tokens"] = result["physical_tokens"] + opening["tokens"]
    if any(
        not c["thinking"]
        or c["model"] != plan["models"]["Q"]["repo"]
        or c["revision"] != plan["models"]["Q"]["revision"]
        for c in calls
    ):
        raise ValueError("Model or mode drift")
    if state == "closed":
        if (
            result.get("team_tokens") != status["logical_tokens"]
            or status["logical_tokens"] > plan["team_tokens"]
        ):
            raise ValueError("Opening or budget reconciliation failed")
        if end:
            pred = load(base / "prediction.json")
            if sha256(pred["model_patch"].encode()).hexdigest() != end["code"]["patch"]:
                raise ValueError("Candidate identity mismatch")
        result.update(actions(load(ep / "boundary.json")["outcomes"]))
        result["decisions"] = Counter(d["status"] for d in load(ep / "result.json")["decisions"])
        result["worker_input"] = sum(c["input_tokens"] for c in calls if c["role"] == "worker")
    return result


def audit():
    plan = load(ART / "protocol.json") or load(ART / "preregistration.json")
    prior = {r["task"]: r for r in load(OLD / "summary.json")["rows"]}
    if set(plan["pilot"]) != set(prior) or plan["managed_interface"] != "coding-surface-r4":
        raise ValueError("Wrong comparison")
    rows = []
    for task in plan["pilot"]:
        old = prior[task]
        try:
            row = inspect(task, plan)
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            row = dict(task=task, state="audit_unknown", error=str(exc)[:300])
        row["prior"] = dict(
            code=old["code"],
            delivery=old["delivery"],
            team_tokens=old["team_tokens"],
            worker_input=old["by_role"]["worker"]["input_tokens"],
        )
        rows.append(row)
    graded = [r for r in rows if all(type(r.get(k)) is bool for k in ("code", "delivery"))]
    return dict(
        states=Counter(r["state"] for r in rows),
        graded=len(graded),
        code_pass=sum(r["code"] for r in graded),
        correct_delivery=sum(r["delivery"] for r in graded),
        ungraded=len(rows) - len(graded),
        closed_actions=sum((Counter(r.get("counts", {})) for r in rows), Counter()),
        rows=rows,
    )


if __name__ == "__main__":
    if "--wait" in sys.argv:
        deadline = time.monotonic() + 9 * 3600
        while load(GEN / "summary.json") is None and time.monotonic() < deadline:
            time.sleep(60)
    result = audit()
    print(json.dumps({k: v for k, v in result.items() if k != "rows"}, ensure_ascii=False))
    for row in result["rows"]:
        print(
            *(
                row.get(k)
                for k in (
                    "task",
                    "state",
                    "calls",
                    "osa",
                    "team_tokens",
                    "code",
                    "delivery",
                    "error",
                )
            )
        )
    if "--save" in sys.argv:
        if load(GEN / "summary.json") is None:
            raise SystemExit("Final summary not yet available")
        target = GEN / "paired-v331.json"
        target.with_suffix(".tmp").write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + "\n"
        )
        target.with_suffix(".tmp").replace(target)
