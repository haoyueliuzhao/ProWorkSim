"""Offline audit. Keep public instructions and aggregate evidence, never export private histories."""

import csv
import hashlib
import json
import mmap
import sqlite3
from pathlib import Path
from collections import Counter, defaultdict

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "artifacts"
GEN = ROOT / "runs/coding-baselines-25-20261130/generation"
OUT = ART / "osa-audit-v313-v315-2"
A = "osa-complement-v314"
B = "osa-team-v315"
C = "osa-team-v315-2-retest"


def load(path):
    return json.loads(path.read_bytes())


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def write(name, rows):
    with (OUT / name).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v
                    for k, v in row.items()
                }
            )


def save(name, value):
    (OUT / name).write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def task_log(ep):
    with (
        (ep / "prepared/world/control/state.json").open("rb") as f,
        mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as w,
    ):
        pos = w.rfind(b'\n  "software_events":')
        assert pos > 0
        return json.loads(b"{" + w[pos:])["software_events"]


def graph_checks(ep, events, logs):
    history = [json.loads(line) for line in (ep / "graph-history.jsonl").open()]
    workers = {
        e["opportunity"]: e["evidence"]["details"] for e in history if e["reason"] == "worker"
    }
    decisions = {e["opportunity"]: e for e in history if e["reason"] == "OSA"}
    chain = {x["chain"]: x["event"] for x in map(json.loads, (ep / "event-links.jsonl").open())}
    for i, r in enumerate(logs):
        n = r["step"]
        directory = ep / "decisions" / f"{n:04d}"
        state = load(directory / "state.json")
        before = state["organization_graph"]
        decision = decisions[n]
        after = load(ep / "graph-objects" / (decision["refs"]["organization"] + ".json"))["data"]
        rec = load(directory / "decision.json")
        assert (before["version"], after["version"]) == (
            rec["version_before"],
            rec["version_after"],
        )
        changed = [
            k
            for k in ("members", "roles", "priority", "collaboration", "work")
            if before[k] != after[k]
        ]
        stop = logs[i + 1]["step"] if i + 1 < len(logs) else max(workers)
        key = load(directory / "proposal.json")["choice"]
        producer = state["candidates"][key]["producer"]
        follow = [v for t, v in workers.items() if n < t <= stop and v["member"] == producer]
        r.update(
            fields=changed,
            producer=producer,
            next_change_or_end=stop,
            turns=len(follow),
            successful_actions=sum(bool(x.get("ok")) for x in follow),
            actions=[x["action"] for x in follow if x.get("ok")],
        )
        for op in r["operations"]:
            if op["operation"] == "TURN":
                r["priority_next"] = workers.get(n + 1, {}).get("member") == op["member"]
            if op["operation"] == "VERIFY":
                target = state["project_graph"]["structural_facts"]["owner_versions"][op["task"]]
                owner = before["work"][op["task"]]["owner"]
                context = state["execution_access"][owner]
                assert context["workspace"] == target["object_id"] + "/" + target["version_id"]
                cutoff = chain[decision["evidence"]["project_event_chain"]]
                tests = [
                    e
                    for e in events
                    if e["kind"] == "test"
                    and e.get("executed")
                    and e["sequence"] > cutoff
                    and e["actor_id"] == op["member"]
                ]
                positive = [
                    e
                    for e in tests
                    if (
                        (e["public_execution"]["execution"].get("counts") or {}).get("tests_run")
                        or 0
                    )
                    > 0
                ]
                r["verification"] = dict(
                    reviewer=op["member"],
                    target=target,
                    cutoff=cutoff,
                    any_positive=bool(positive),
                    same_object=any(e["source_reference"] == target for e in positive),
                    identical_tree=any(
                        e["public_execution"]["execution"].get("input_tree_sha256")
                        == context["workspace_tree"]
                        for e in positive
                    ),
                )


def inspect_episode(stage, arm, task, ep):
    events = task_log(ep)
    status = load(ep.parent / "generation-status.json")
    ends = load(ep.parent / "endpoints.json")
    ref = ends["code"].get("source_reference")
    final = []
    tests = []
    for e in events:
        if e["kind"] != "test" or not e.get("executed"):
            continue
        count = (e.get("public_execution", {}).get("execution", {}).get("counts") or {}).get(
            "tests_run"
        ) or 0
        tests.append((e["actor_id"], count))
        if ref and e.get("source_reference") == ref:
            final.append(("pass" if e.get("passed") else "nonpass") if count else "no_count")
    submissions = [e for e in events if e["kind"] == "submit"]
    patches = {e["patch_id"]: e for e in events if e["kind"] == "patch_fixed"}
    adopted = []
    if submissions:
        for pid in submissions[-1]["included_patch_ids"]:
            patch = patches[pid]
            if patch["author"] != submissions[-1]["actor_id"]:
                adopted.append(dict(id=pid, author=patch["author"], paths=patch["changed_paths"]))
    status_ok = status["status"] == "closed"
    logs = []
    for file in sorted((ep / "decisions").glob("*/decision.json")):
        d = load(file)
        if d["status"] == "CHANGE":
            logs.append(
                dict(
                    step=d["opportunity"],
                    operations=d["completed"],
                    dims=sorted({o["dimension"] for o in d["completed"]}),
                )
            )
    if logs:
        graph_checks(ep, events, logs)
    actions = Counter()
    for a in logs:
        actions.update(a["dims"])
    return dict(
        stage=stage,
        arm=arm,
        task=task,
        status=status["status"],
        end=status.get("termination"),
        submitted=bool(submissions) if status_ok else None,
        code=ends["code"].get("resolved") if status_ok else None,
        delivery=ends["delivery"].get("resolved") if status_ok else None,
        peer_test=any(a != "member_001" and n > 0 for a, n in tests),
        test_calls=len(tests),
        no_positive_count=sum(n == 0 for a, n in tests),
        final_check=final[-1] if final else "no_receipt",
        peer_patches=adopted,
        work_messages=sum(e["kind"] == "work_message" for e in events),
        handoffs=sum(e["kind"] == "handoff" for e in events),
        change_dims=actions,
        changes=logs,
    )


def main():
    OUT.mkdir(exist_ok=True)
    core = load(ART / B / "protocol.json")["prompts"]["core"]
    with sqlite3.connect(
        (ROOT / load(ART / B / "protocol.json")["ledger"]).as_uri() + "?mode=ro", uri=True
    ) as conn:
        money = {
            rid: (status, tok, n)
            for rid, status, tok, n, arm in conn.execute(
                "SELECT id,status,tokens,amount,arm FROM calls"
            )
            if arm.startswith((A + "-", B + "-", C + "-", "osa-315-2-draft-"))
        }
    records = []
    prompts = {}
    samples = {}
    notices = defaultdict(Counter)
    episodes = []
    seen = set()
    for label, version in [("314", A), ("315", B), ("315.2", C)]:
        root = GEN / version
        for path in sorted(root.glob("*/*/episode")):
            arm, task = path.parts[-3:-1]
            if arm not in list("ABCD" if version == A else "SKID"):
                continue
            row = inspect_episode(label, arm, task, path)
            episodes.append(row)
        for pattern, kind in [
            ("*/*/episode/*api/*/http_request.raw", "episode"),
            ("shared/*/opening-api/*/api/*/http_request.raw", "opening"),
            ("matched*/*/*/*/api/*/http_request.raw", "probe"),
        ]:
            for f in sorted(root.glob(pattern)):
                if kind == "episode":
                    arm, task = f.parts[-6:-4]
                    role = "mid" if f.parts[-3] == "osa-api" else "worker"
                elif kind == "opening":
                    arm, task, role = "shared", f.parts[-6], "opening"
                else:
                    arm, task, role = f.parts[-7], f.parts[-6], "probe"
                data = load(f)
                req = load(f.with_name("request.json"))
                rid = req["physical_id"]
                assert rid not in seen
                seen.add(rid)
                status, tokens, cost = money[rid]
                s = data["messages"][0]["content"]
                assert data["messages"][0]["role"] == ("system" if data.get("tools") else "user")
                member = req["payload"]["member_id"] if role == "worker" else "OSA"
                verbatim = sha(s)
                if role == "worker" and not data.get("tools"):
                    role = "summary"
                    prefix, sep, rest = s.partition("<EVENT>")
                    assert sep and "</EVENT>" in rest
                    line = next(
                        x for x in prefix.splitlines() if x.startswith('{"organization_context"')
                    )
                    s = (
                        prefix.replace(line, "{{current_organization_context}}")
                        + "{{history_events}}"
                        + rest.rsplit("</EVENT>", 1)[-1]
                    )
                duplicate = False
                cited = 0
                sent = 0
                unbound = 0
                verified = 0
                statuses = Counter()
                max_core_copies = 0
                if role == "worker":
                    msgs = data["messages"]
                    c = json.loads(msgs[-1]["content"])
                    org = c["organization_context"]
                    assert org["member"] == member
                    decision = c["decision_context"]
                    task_context = c["task_context"]
                    references = task_context.get("evidence_view", {}).get(
                        "delivered_peer_references", []
                    )
                    sent = len(references)
                    cited = sum(bool(item.get("cited_checks")) for item in references)
                    unbound = sum(bool(item.get("unbound_test_ids")) for item in references)
                    statuses.update(
                        r.get("status", "missing")
                        for r in task_context["validation_scope"]
                        .get("behavior_status", {})
                        .values()
                    )
                    verified = int(statuses["VERIFIED"] > 0)
                    if decision.get("next_choice"):
                        notices["closing"][decision["next_choice"]] += 1
                    rule = task_context.get("evidence_view", {}).get("rule")
                    if rule:
                        notices["evidence"][rule] += 1
                    interp = task_context.get("validation_scope", {}).get("interpretation")
                    if interp:
                        notices["validation"][interp] += 1
                    for m in msgs:
                        txt = m.get("content") or ""
                        if m["role"] == "user" and '"role_task"' in txt and txt.startswith("{"):
                            try:
                                rt = json.loads(txt).get("role_task", "")
                            except ValueError:
                                continue
                            max_core_copies = max(max_core_copies, rt.count(core))
                            if rt.count(core) > 1:
                                duplicate = True
                    if version == B and arm == "D" and task == "pydata__xarray-6599":
                        key = f"{member}-{org['organization_version']}"
                        if key not in samples:
                            samples[key] = dict(request=f.parent.name, organization_context=org)
                if role in ("probe", "mid", "opening"):
                    payload = json.loads(data["messages"][-1]["content"])
                    if "repair" in payload and isinstance(payload["repair"], dict):
                        samples.setdefault(
                            "repair", dict(request=f.parent.name, repair=payload["repair"])
                        )
                    samples.setdefault(
                        label + "-" + role,
                        dict(
                            request=f.parent.name,
                            user_keys=list(payload),
                            schema=data["tools"][0]["function"]["parameters"],
                        ),
                    )
                h = sha(s)
                prompts[h] = s
                records.append(
                    dict(
                        stage=label,
                        arm=arm,
                        task=task,
                        role=role,
                        member=member,
                        request=f.parent.name,
                        prompt=h,
                        wire_system_hash=verbatim,
                        duplicate_core=duplicate,
                        max_role_core_copies=max_core_copies,
                        behavior_statuses=dict(statuses),
                        peer_items=sent,
                        peer_cited=cited,
                        peer_unbound=unbound,
                        any_verified_requirement=verified,
                        status=status,
                        tokens=tokens,
                        nanoyuan=cost,
                        max_output=data["max_tokens"],
                        model=data["model"],
                        thinking=data["thinking"]["type"],
                    )
                )
        print(label, len(records), len(prompts), flush=True)
    assert not (money.keys() - seen), len(money.keys() - seen)
    save("prompts.json", prompts)
    save("context-examples.json", dict(samples=samples, notices=notices))
    write("requests.csv", records)
    write("episodes.csv", episodes)
    save("episode-evidence.json", episodes)


if __name__ == "__main__":
    main()
