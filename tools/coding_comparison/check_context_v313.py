"""Replay frozen inputs plus real SDK transitions. Never access a provider."""

from pathlib import Path
import sys, json
from collections import Counter
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_team_v311 as base
from check_team_v311 import fixture, choose
from proworksim import software_organization_context_v313 as ctx
from proworksim import software_sdk_resume_v203_3_4 as sdk

old = base.old
DEST = base.DEST.with_name("osa-context-v313")
ROOT = old.ROOT
prev = ctx.previous


def replay():
    counts = Counter()
    for stage in [311, 312]:
        batch = old.read(ROOT / f"artifacts/osa-team-v{stage}/audit.json")
        for row in batch["rows"]:
            ep = ROOT / row["source"] / "episode"
            if row["arm"] != "S":
                graph = old.read(ep / "opening-contract.json")["receipt"]["after"]
                for who in row["first"]:
                    view = ctx.organization(graph, who)
                    for q in view["work_packages"]:
                        original = graph["work"][q["package_id"]]
                        assert q["primary_scope"] == original["scope"]
                        if original["owner"] == who and q["expected_product"].startswith(
                            ("diagnosis:", "confirmation:", "verification:")
                        ):
                            assert "implement" not in q["duties"]
                            counts["corrected_nonimplementation"] += 1
                    counts["initial_members"] += 1
            for f in (ep / "api").glob("*/http_request.raw"):
                wire = old.read(f)
                if not wire.get("tools"):
                    counts["summaries"] += 1
                    assert ctx.LEGACY not in ctx.clean_history(wire["messages"][0]["content"])
                else:
                    counts["workers"] += 1
                    msgs = wire["messages"]
                    counts["legacy_before"] += any(
                        ctx.LEGACY in (m.get("content") or "")
                        for m in msgs
                        if m["role"] in ["system", "user"]
                    )
                    ctx.clean_messages(msgs)
                    assert not any(
                        ctx.LEGACY in (m.get("content") or "")
                        for m in msgs
                        if m["role"] in ["system", "user"]
                    )
            for f in (ep / "osa-api").glob("*/http_request.raw"):
                wire = old.read(f)
                fn = wire["tools"][0]["function"]
                schema = fn["parameters"]
                res = old.read(f.parent / "http_response.raw")
                counts["responses"] += 1
                try:
                    (call,) = res["choices"][0]["message"].get("tool_calls") or []
                    assert call["function"]["name"] == fn["name"]
                    payload = prev.shared._strict_json(call["function"]["arguments"])
                except (ValueError, TypeError, KeyError):
                    counts["bad_structure"] += 1
                    continue
                valid = prev.shared.Draft202012Validator(schema).is_valid(payload)
                data, reason, flags = ctx.separate_reason(payload)
                schema["required"].remove("audit_reason")
                del schema["properties"]["audit_reason"]
                now = prev.shared.Draft202012Validator(schema).is_valid(data)
                counts["formerly_valid"] += valid
                counts["structurally_valid"] += now
                counts["annotation_only"] += now and not valid
                assert not valid or now
    assert counts["corrected_nonimplementation"] == 35 and counts["responses"] == 249
    return counts


def exercise(arm, root, cut=None):
    team = ctx.Strategy(False)
    stack = ctx.workflow(team, base.r.base.scope(base.r.base.TASKS[0]), arm)
    received = []

    def action(who, wire):
        card = json.loads(wire["messages"][-1]["content"])
        assert ctx.LEGACY not in str(wire)
        assert (ctx.COMPLEMENT in wire["messages"][0]["content"]) == (arm in ("B", "D"))
        assert ("evidence_view" in card["task_context"]) == (arm in ("C", "D"))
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
            plan = ctx.construct(pk, base.r.base.graph(pk), choose("partner_implements"))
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
            o = rt.step()
            if "response" not in o:
                print("OBSERVED", str(o)[:650], flush=True)
            assert o["response"]["ok"], str(o["response"])[:360]
            actor = o["worker_id"]
            assert (
                o["response"]["result"]["organization_context"]
                == received[-1]["organization_context"]
                == ctx.current(w, actor)
            )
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
    print(common, branches, flush=True)
    s = ctx.validation({"id": "v2"}, ["f"], [{"source_reference": {"id": "v1"}}], signed_tree=True)
    assert not s["latest"] and s["stage"] == "integrated_candidate"
    assert (
        ctx.validation({"id": "v1"}, [], [], signed_tree=True)["stage"] == "baseline_reproduction"
    )
    assert (
        ctx.validation({"id": "v2"}, ["f"], [], signed_tree=False)["stage"] == "private_candidate"
    )
    counts = replay()
    print(counts)
    old.save(
        DEST / "checks.json",
        dict(
            passed=True, api=0, source=old.digest(Path(ctx.__file__)), replay=counts, sdk=branches
        ),
    )


if __name__ == "__main__":
    if len(sys.argv) > 1:
        _, _, k, path = sys.argv
        root = Path(path)
        old.save(root / (k + ".json"), exercise(k, root / k, root / "prefix/checkpoint"))
    else:
        check()
