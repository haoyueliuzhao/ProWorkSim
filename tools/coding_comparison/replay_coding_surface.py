"""Change presentation only on the first and last historical Worker call in each closed team."""

from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_solo_v330 import ROOT, folder, read
import local_inference_v318 as local
from proworksim import software_coding_surface as coding
from proworksim.software_context_builder_v230 import object_text


def project(wire, arm, issue):
    original = wire["messages"]
    new = deepcopy(wire)
    msgs = new["messages"]
    body = json.loads(msgs[-1]["content"])
    org = body["organization_context"]
    member = org["member"]
    owned = [a["package"]["id"] for a in org["assignments"] if a["package"]["owner"] == member]
    deps = {p for a in org["assignments"] for p in a["package"]["dependencies"]}
    s = dict(
        dynamic=arm == "D",
        editable=owned if any(t["function"]["name"] == "begin_work" for t in wire["tools"]) else [],
        selected=None,
        downstream=sorted(set(owned) & deps),
        reopen=[],
        evidence=False,
        peers=[m for m, v in org["members"].items() if v == "active" and m != member],
    )
    snapshots = []
    for i, m in enumerate(msgs):
        if m["role"] == "user":
            b = object_text(m["content"])
            if b and ("observation" in b or "observation_delta" in b):
                snapshots.append(dict(index=i))
    coding.project(new, body, snapshots, s, 5000000)
    needle = json.dumps(issue, ensure_ascii=False)[1:-1]
    assert any(needle in (m["content"] or "") for m in msgs)
    for m, old in zip(msgs, original, strict=True):
        if m["role"] in {"assistant", "tool"}:
            assert m == old
    for snap in snapshots:

        def facts(m):
            b = object_text(m[snap["index"]]["content"])
            obs = b.get("observation") or b.get("observation_delta", {}).get("changed", {})
            return {
                k: obs[k]
                for k in (
                    "messages",
                    "handoffs",
                    "patches",
                    "workspace_reference",
                    "initial_public_feedback",
                )
                if k in obs
            }

        assert facts(msgs) == facts(original)
    a = json.loads(original[-1]["content"])
    b = json.loads(msgs[-1]["content"])
    assert a["task_context"] == b["task_context"]
    for k in (
        "workspace",
        "budget",
        "verification_review",
        "regression_review",
        "verification_follow_up",
    ):
        v = deepcopy(a["decision_context"].get(k))
        if k == "verification_review" and v and "registration" not in b["decision_context"][k]:
            assert not v.pop("registration", {}).get("own")
        elif (
            k == "verification_review"
            and v
            and not b["decision_context"][k].get("registration", {}).get("rule")
        ):
            v.get("registration", {}).pop("rule", None)
        assert b["decision_context"].get(k) == v
    assert (
        a["organization_context"]["organization_version"]
        == b["organization_context"]["organization_version"]
    )
    return new


def main():
    local.VERSION = "local-v330r2"
    local.OUTPUT = 32768
    rows = []
    tools = Counter()
    rejected = Counter()
    for task in read(ROOT / "artifacts/local-v330/protocol.json")["pilot"]:
        issue = read(ROOT / "artifacts/local-v330/inputs" / (task + ".json"))["issue"]
        for arm in "KID":
            src = folder(330, arm, task)
            actions = read(src / "episode/boundary.json")["outcomes"]
            for r in actions:
                name = (r.get("decision") or {}).get("action")
                if name:
                    tools[name] += 1
                    if not (r.get("response") or {}).get("ok"):
                        rejected[name] += 1
            calls = [r for r in read(src / "local-calls.json") if r["role"] == "worker"]
            for phase, c in [("first", calls[0]), ("last", calls[-1])]:
                w = read(src / "episode/api" / c["request"] / "http_request.raw")
                new = project(w, arm, issue)
                rows.append(
                    dict(
                        task=task,
                        arm=arm,
                        phase=phase,
                        before=len(w["tools"]),
                        after=len(new["tools"]),
                        original_tokens=local.estimate("Q", w, native=True),
                        projected_tokens=local.estimate("Q", new, native=True),
                    )
                )
                assert rows[-1]["original_tokens"] == c["input_tokens"]
    total = {
        phase: {
            k: sum(x[k] for x in rows if x["phase"] == phase)
            for k in ("original_tokens", "projected_tokens")
        }
        for phase in ("first", "last")
    }
    print(total)
    print(tools, rejected)
    local.dump(
        ROOT / "artifacts/coding-surface-r1/replay.json",
        dict(
            scope="24 final teams. Fixed old inputs, first and last Worker calls only. Local template estimates. Eligibility reconstructed from visible assignments and tools, no assumed completed packages. No inference or score.",
            recorded_input_matched=len(rows),
            phases=total,
            actions=tools,
            rejections=rejected,
            rows=rows,
        ),
    )


if __name__ == "__main__":
    main()
