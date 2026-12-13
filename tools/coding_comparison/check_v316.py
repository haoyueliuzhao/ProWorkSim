"""Real SDK restore and historical wire replay. This script has no live provider."""

from pathlib import Path
from collections import Counter
import json
import sys
import csv
import mmap
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_windows_v314 as prior
from check_context_v313 import fixture, base, choose, sdk, prev
from proworksim import software_team_v316 as new

old = prior.old
ROOT = old.ROOT
DEST = ROOT / "artifacts/osa-context-v316"


def receipts(ep):
    p = ep / "prepared/world/control/state.json"
    if not p.exists():
        return []
    with p.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as raw:
        marker = b'\n            "tests": '
        start = raw.find(marker)
        if start < 0:
            return []
        pos = start + len(marker)
        if raw[pos : pos + 2] == b"{}":
            return []
        end = raw.find(b"\n            }", pos)
        assert end > pos
        return list(json.loads(raw[pos : end + 14]).values())


def cases():
    ref = dict(object_id="own", version_id="v2")
    spec = dict(
        P1=dict(input="offset 1", expected="preserved", requirements=["R1"]),
        P2=dict(input="other", expected="normal", requirements=["R2"]),
    )

    def build(n, base=False, fail=False):
        c = dict(
            requirement_id="R1",
            public_input="offset 1",
            expected_result="preserved",
            check_path="test.py",
            matched_nodes={"test.py::probe": "failed" if fail else "passed"},
            oracle_verified=not fail,
        )
        return dict(
            worker_id="member_001",
            source_reference=ref if not base else dict(ref, version_id="v1"),
            tree_hash=str(n),
            test_sequence=n,
            execution_status="FAILED" if fail else "PASSED",
            on_baseline_content=base,
            executed_case_count=1,
            selected_files=["test.py"],
            test_command=["pytest", "test.py"],
            requirement_claims=[c],
        )

    a, b = build(1, True, True), build(2)
    observed = {}
    for state, src, tests in [
        ("NOT_CHECKED", ref, [dict(b, executed_case_count=0)]),
        ("UNMAPPED", ref, [dict(b, requirement_claims=[])]),
        ("BASELINE_REPRODUCED", a["source_reference"], [a]),
        (
            "CANDIDATE_CHECKED",
            ref,
            [dict(b, requirement_claims=[dict(b["requirement_claims"][0], oracle_verified=False)])],
        ),
        ("PARTIALLY_SUPPORTED", ref, [b]),
        ("DISCRIMINATING_PASS", ref, [a, b]),
        ("COUNTEREVIDENCE", ref, [a, b, build(3, False, True)]),
        ("STALE", ref, [a]),
    ]:
        out = new.coverage(src, tests, spec)
        assert out["behavior_status"]["R1"]["status"] == state, (state, out)
        assert out["behavior_status"]["R2"]["status"] in ("NOT_CHECKED", "UNMAPPED")
        observed[state] = out["behavior_status"]
    assert (
        new.coverage(ref, [dict(a, test_command=["other"]), b], spec)["behavior_status"]["R1"][
            "status"
        ]
        == "PARTIALLY_SUPPORTED"
    )
    return observed


def replay():
    counts = Counter()

    results = []
    environments = Counter()
    lookup = {}
    for s, d in [("314", prior.V), ("315", "osa-team-v315"), ("315.2", "osa-team-v315-2-retest")]:
        lookup[s] = prior.GEN.with_name(d)
    with (ROOT / "artifacts/osa-audit-v313-v315-2/requests.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    last = None
    for r in rows:
        if r["role"] not in ("worker", "summary"):
            continue
        arm = r["arm"]
        ep = lookup[r["stage"]] / arm / r["task"] / "episode"
        if ep != last:
            graphs = [
                g["data"]
                for g in map(old.read, (ep / "graph-objects").glob("*.json"))
                if g["kind"] == "organization"
            ]
            tests = receipts(ep)
            counts["receipts"] += len(tests)
            counts["with_claims"] += sum(bool(t.get("requirement_claims")) for t in tests)
            if tests:
                sample = next(
                    d
                    for d in map(old.read, (ep / "api").glob("*/http_request.raw"))
                    if d.get("tools")
                )
                if sample.get("tools"):
                    spec = json.loads(sample["messages"][-1]["content"])["task_context"][
                        "public_scope"
                    ]
                    for idx, t in enumerate(tests):
                        actor = [x for x in tests[: idx + 1] if x["worker_id"] == t["worker_id"]]
                        state = new.coverage(t["source_reference"], actor, spec)["receipts"][-1]
                        environments[state["state"]] += 1
            last = ep
        msgs = old.read(ep / "api" / r["request"] / "http_request.raw")["messages"]
        if r["role"] == "summary":
            new.compile_messages(msgs, {}, "D", "condenser", 0)
            assert "Haiku count" not in msgs[0]["content"]
            counts["summary"] += 1
            continue
        card = json.loads(msgs[-1]["content"])
        org = card["organization_context"]
        member = r["member"]
        target = new.project(org, card["decision_context"].get("priority", []))
        observed = {
            k: v for k, v in target.items() if k not in ("verification_targets", "priority")
        }
        valid = False
        for g in graphs:
            if g["version"] == org["organization_version"] and g["members"].get(member) == "live":
                proj = new.organization(g, member)
                proj.pop("priority")
                if proj == observed:
                    valid = True
                    break
        if arm == "S" and not graphs:
            assert (
                org["members"] == {"member_001": "live"}
                and member == "member_001"
                and not org["channels"]
            )
            counts["fixed_solo_no_graph_log"] += 1
            valid = None
        else:
            counts["graph_match" if valid else "graph_unmatched"] += 1
        mode = "S" if arm == "S" else "D"
        new.compile_messages(msgs, target, mode, "worker", 5000000)
        assert msgs[0]["content"].count(new.CORE) == 1
        assert not any(
            new.CORE in (new.object_text(m.get("content")) or {}).get("role_task", "")
            for m in msgs[1:]
        )
        assert json.loads(msgs[-1]["content"])["organization_context"] == target
        counts["deduplicated"] += r["duplicate_core"] == "True"
        counts["worker"] += 1
        results.append(
            dict(request=r["request"], graph_match=valid, **new.stamps(msgs, target, "worker"))
        )
    assert counts["deduplicated"] == 4022 and counts["worker"] == 4493
    old.save(DEST / "replay.json", dict(counts=counts, receipt_states=environments, rows=results))
    print(counts, flush=True)
    return counts


ctx = new


def exercise(arm, root, cut=None):
    team = ctx.Strategy(False)
    stack = ctx.workflow(team, base.r.base.scope(base.r.base.TASKS[0]), arm)
    received = []

    def action(who, wire):
        card = json.loads(wire["messages"][-1]["content"])
        assert new.ctx.LEGACY not in str(wire)
        assert (ctx.INDEPENDENT in wire["messages"][0]["content"]) == (arm in ("B", "D"))
        assert ("evidence_view" in card["task_context"]) == (arm in ("C", "D"))
        assert wire["messages"][0]["content"].count(new.CORE) == 1
        for job in card["organization_context"]["assignments"]:
            assert job["member_assignment"]["member"] == who
        received.append(card)
        return "dynamic_status", {}

    def control(w, rt, out):
        req = [dict(id=k, exact_public_quote=k) for k in w.dynamic()["work"]["work_root"]["scope"]]
        pk = dict(
            task="fixture",
            issue="fixture",
            obligations=req,
            confirmed_prerequisites=[],
            code=[],
            relations=[],
            candidate_member={"eligible": True},
            team_tokens=5000000,
            base_commit="fixture",
        )
        if cut is None:
            w.freeze_worker_graph()
            plan = ctx.ctx.construct(pk, base.r.base.graph(pk), choose("partner_implements"))
            prev.prior.opening.activate(w, rt, pk, plan)
            for actor in rt.labels:
                rt.policies[actor].conversation.send_message(
                    json.dumps(ctx.opening_card(w, actor, pk))
                )
        else:
            sdk.restore_world(rt.prepared, cut)
            rt.sync_members()
            sdk.restore_runtime(rt.prepared, rt, cut)
        before = rt.opportunities
        for _ in range(2):
            rt.select_next()
            at_dispatch = ctx.native.snapshot(w)
            o = rt.step()
            if "response" not in o:
                print("OBSERVED", str(o)[:650], flush=True)
            assert o["response"]["ok"], str(o["response"])[:360]
            actor = o["worker_id"]
            assert (
                o["response"]["result"]["organization_context"]
                == received[-1]["organization_context"]
                == ctx.organization(at_dispatch, actor)
            )
            after = ctx.current(w, actor)
            assert after["assignments"] == received[-1]["organization_context"]["assignments"]
        assert before == (0 if cut is None else 2)
        if cut is None:
            sdk.save(rt.prepared, rt, root / "checkpoint", control_state={})
        return dict(
            before=before,
            after=rt.opportunities,
            views=[old.identity(c["organization_context"]) for c in received],
        )

    def respond(member, payload):
        import uuid

        uid = uuid.uuid4().hex
        tool, args = action(member, payload["wire"])
        return dict(
            id=uid,
            model="deepseek-flash",
            object="chat.completion",
            created=0,
            choices=[
                dict(
                    index=0,
                    finish_reason="tool_calls",
                    message=dict(
                        role="assistant",
                        content=None,
                        tool_calls=[
                            dict(
                                id=uid,
                                type="function",
                                function=dict(name=tool, arguments=json.dumps(args)),
                            )
                        ],
                    ),
                )
            ],
            usage=dict(
                prompt_tokens=256,
                completion_tokens=25,
                total_tokens=281,
                prompt_cache_hit_tokens=0,
                prompt_cache_miss_tokens=256,
            ),
        )

    return old.bind(fixture.exercise, install=stack.install)(
        root, graph_control=control, recorded_response=respond, execution_factory=stack.Execution
    )


def check():
    DEST.mkdir(exist_ok=True)
    with TemporaryDirectory() as folder:
        root = Path(folder)
        common = exercise("A", root / "prefix")
        from run_offline_scorer_v096 import launch_spec
        from concurrent.futures import ThreadPoolExecutor
        import subprocess

        def worker(k):
            cmd, env = launch_spec([__file__, "child", k, str(root)])
            subprocess.run(cmd, env=env, check=True)
            return k, old.read(root / (k + ".json"))

        with ThreadPoolExecutor(4) as pool:
            branches = dict(pool.map(worker, "ABCD"))
        assert len({str(v) for v in branches.values()}) == 1

    evidence = cases()
    counts = replay()
    old.save(
        DEST / "checks.json",
        dict(
            api=0,
            sdk=branches,
            common=common,
            states=evidence,
            history=counts,
            passed=not counts["graph_unmatched"],
            source=old.digest(Path(new.__file__)),
        ),
    )


if __name__ == "__main__":
    if len(sys.argv) > 1:
        _, _, k, path = sys.argv
        root = Path(path)
        old.save(root / (k + ".json"), exercise(k, root / k, root / "prefix/checkpoint"))
    else:
        check()
