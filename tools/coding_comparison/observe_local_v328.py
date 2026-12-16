"""Inspect v328 continuations without exposing evaluation output to workers."""

from collections import Counter
import json
import sys
import time
from run_local_v328 import GEN, ROWS, ARMS, CUTS, WORK, read
from report_local_v318 import usage
from audit_local_v321 import parse_call, product
from review_local_v322_v324 import content


def lines(path):
    if not path.is_file():
        return []
    return [json.loads(s) for s in path.read_text().splitlines(keepends=True) if s.endswith("\n")]


def merges(ep, body, end):
    # Include a patch published before the fork. Compare signer content
    # immediately before/after and at lock. Never infer adoption from a call.
    events = body["outcomes"]
    # A resumed runtime may serialize earlier events too. Count only the
    # completed post-cut actions, excluding a final no-action budget marker.
    current = lines(ep / "follow-through.jsonl")
    if not current:
        return []
    events = events[-len(current) :]
    assert [s.get("worker_id") for s in events] == [s["worker"] for s in current]
    prior = read(ep / "restored.json")["versions"]["member_001"]["source_reference"]
    final = end["code"]["source_reference"]
    items = []
    for step in events:
        if step["worker_id"] != "member_001":
            continue
        r = step.get("response") or {}
        data = r.get("result") or {}
        if not r.get("ok"):
            continue
        tool = (step.get("decision") or {}).get("action")
        after = data.get("source_reference")
        if not after or after["object_id"] != prior["object_id"]:
            continue
        if tool == "integrate_patch" and not data.get("channel_request"):
            folder = ep / "prepared/world/control/versions"

            def files(ref):
                return read(next((folder / ref["object_id"] / ref["version_id"]).glob("*.json")))[
                    "files"
                ]

            left = files(prior)
            right = files(after)
            touched = sorted(k for k in left.keys() | right.keys() if left.get(k) != right.get(k))
            del left
            locked = content(ep, final, touched) if touched else {}
            items.append(
                dict(
                    patch=data.get("patch_id"),
                    conflict=data.get("conflict_count"),
                    changed=touched,
                    product_values_retained=[
                        k for k in touched if product(k) and locked.get(k) == right.get(k)
                    ],
                )
            )
            del right
        if tool in {
            "integrate_patch",
            "create_file",
            "delete_file",
            "rename_file",
            "write_file",
            "replace_file",
        }:
            prior = after
    return items


def row(task, arm, full, *, generation=GEN):
    base = generation / arm / task
    ep = base / "episode"
    rec = read(base / "generation-status.json", {})
    end = read(base / "endpoints.json", {})
    calls = read(base / "local-calls.json", [])
    history = lines(ep / "follow-through.jsonl")
    start = read(base / "started.json")
    seed = CUTS[task]
    report = dict(
        task=task,
        arm=arm,
        checkpoint=seed["checkpoint"],
        status=rec.get("status", "active" if start else "waiting"),
        restored=bool(read(ep / "restored.json")),
        intervention=read(ep / "activation.json", {}).get("status"),
        remaining_at_start=seed["remaining"],
        calls=len(calls),
        new_tokens=usage(calls)["tokens"],
        turns=Counter(c["member"] for c in calls if c["role"] == "worker"),
        notes=Counter(x["self_report"] for x in history if x["self_report"]),
        messages=sum(bool(x["message"]) for x in history),
        tests=Counter(x["check"] for x in history if x["check"]),
        target_tests=[x["step"] for x in history if x["decision_source_test"]],
        code=end.get("code", {}).get("resolved"),
        delivery=end.get("delivery", {}).get("resolved"),
        error=rec.get("error"),
    )
    if rec.get("status") == "closed":
        assert rec["new_tokens"] == report["new_tokens"] <= seed["remaining"]
        if full and end:
            try:
                report["merges"] = merges(ep, read(ep / "boundary.json"), end)
            except Exception as exc:
                report["merge_audit_error"] = repr(exc)[:200]
            report["actions"] = [
                parse_call(read(ep / "api" / c["request"] / "http_response.raw"))[0]
                for c in calls
                if c["role"] == "worker"
            ]
    return report


def main():
    if sys.argv[1:] == ["--on-completion"]:
        while not read(GEN / "summary.json"):
            time.sleep(45)
    full = sys.argv[1:] in (["--final"], ["--on-completion"])
    rows = [row(t, a, full) for t in ROWS for a in ARMS]
    if full:
        assert (GEN / "summary.json").is_file()
        (WORK / "paired-audit.json").write_text(json.dumps(rows, indent=2) + "\n")
    for r in rows:
        print(json.dumps(r))


if __name__ == "__main__":
    main()
