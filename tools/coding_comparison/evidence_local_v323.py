"""Audit-only view of scoped responsibility, artifact order, test identity and resource use."""

from collections import Counter, defaultdict
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_local_v321 import A, RUN, ROOT, workers, endpoints, read, product, EDITS


def links(events):
    result = defaultdict(list)
    for e in events:
        if e["ok"] and e.get("patch_id") and e.get("accepted"):
            result[e["patch_id"]].append(
                dict(step=e["step"], actor=e["actor"], tool=e["tool"], files=e.get("files_sha256"))
            )
    return dict(result)


def roles(graph, task, actor):
    row = graph["work"].get(task)
    if not row or row["completed"] or graph["members"].get(actor) != "live":
        return set()
    s = {k for k in ("owner", "reviewer") if row[k] == actor}
    s.update(v[2] for v in graph["roles"].values() if v[:2] == [task, actor])
    return s


def duties(ep, events):
    decisions = [d for d in read(ep / "result.json")["decisions"] if d["status"] == "CHANGE"]
    assignments = {a["assignment_id"]: a for a in read(ep / "assignment-ledger.json")}
    graphs = {
        d["key"]: read(ep / "graph-objects" / (d["after"] + ".json"))["data"] for d in decisions
    }
    out = []
    for idx, d in enumerate(decisions):
        a = assignments[d["key"]]
        if a["administrative_change"]:
            continue
        actor = a["producer_id"]
        for task in a["work_package_ids"]:
            current = roles(graphs[d["key"]], task, actor)
            relevant = {
                op["operation"]
                for op in d["completed"]
                if op.get("task") == task and op.get("member") == actor
            }
            assigned = set()
            if "OWNER" in relevant:
                assigned.add("owner")
            if "VERIFY" in relevant:
                assigned.add("reviewer")
            assigned.update(
                op["role"]
                for op in d["completed"]
                if op["operation"] == "ROLE"
                and op.get("member") == actor
                and op.get("task") == task
            )
            tracked = assigned or current
            stop = max((e["step"] for e in events), default=0)
            reason = "end"
            for later in decisions[idx + 1 :]:
                other = assignments[later["key"]]
                if tracked and not tracked.issubset(roles(graphs[later["key"]], task, actor)):
                    stop = later["opportunity"]
                    reason = "role_replaced_or_closed"
                    break
                if (
                    task in other["work_package_ids"]
                    and other["producer_id"] == actor
                    and a["expected"] == other["expected"]
                    and not other["administrative_change"]
                ):
                    stop = later["opportunity"]
                    reason = "same_duty_reissued"
                    break
            # Only count products that the assignment journal explicitly binds.
            ids = {x["patch"] for x in a.get("native_products", []) if x.get("patch")}
            acted = []
            for e in events:
                if not d["opportunity"] < e["step"] <= stop:
                    continue
                if e["actor"] == actor:
                    acted.append(e["step"])
                    if e["tool"] == "fix_patch" and e["ok"] and e.get("patch_id") in ids:
                        stop = e["step"]
                        reason = "bound_patch"
                        break
            out.append(
                dict(
                    instance=d["key"],
                    package=task,
                    actor=actor,
                    receiver=a["receiver_id"],
                    expected=a["expected"],
                    responsibilities=sorted(tracked),
                    start=d["opportunity"],
                    end=stop,
                    reason=reason,
                    opportunities=len(acted),
                    bound_products=sorted(ids),
                    journal_artifact_count=len(a["artifacts"]),
                )
            )
    return out


def tests(ep, tree, source):
    rows = []
    for file in sorted((ep / "public-test-rpc").glob("*/response.json")):
        j = read(file)
        r = read(file.parent / "request.json")
        ex = j["execution"]
        rows.append(
            dict(
                actor=r["actor_id"],
                source=r["source_reference"],
                tree=r["tree_sha256"],
                matches_final_tree=r["tree_sha256"] == tree,
                exact_source=r["source_reference"] == source,
                test_identity=[
                    r["tree_sha256"],
                    ex["argv"],
                    ex["cwd"],
                    ex.get("public_dependency_profile"),
                    j["test_evidence"].get("observer_sha256"),
                ],
                command=ex["argv"],
                profile=ex.get("public_dependency_profile"),
                seconds=ex["wall_seconds"],
                cases=j["counts"]["tests_run"],
                returncode=ex["returncode"],
                timed_out=ex["timed_out"],
                observer=j["test_evidence"].get("observer_sha256"),
            )
        )
    for i, row in enumerate(rows):
        row["equivalent_checks"] = [
            n + 1
            for n, peer in enumerate(rows)
            if i != n
            and peer["actor"] != row["actor"]
            and row["profile"]
            and row["observer"]
            and peer["test_identity"] == row["test_identity"]
            and row["cases"]
            and peer["cases"]
            and not row["timed_out"]
            and not peer["timed_out"]
        ]
    return rows


def summarize(base):
    ep = base / "episode"
    end = endpoints(base)
    events = workers(base, end["ref"])
    costs = read(base / "local-calls.json")
    seed = read(base / "opening.json")
    cumulative = seed["tokens"]
    timeline = {}
    for c in costs:
        cumulative += c["total_tokens"]
        if c["role"] == "worker":
            timeline[len(timeline)] = (cumulative, c["finished"])
    st = read(base / "started.json")["time"]
    status = read(base / "generation-status.json")
    assert cumulative == status["logical_tokens"]
    marks = {}
    for i, e in enumerate(events):
        if not e["ok"]:
            continue
        tags = []
        if e["tool"] in EDITS:
            tags.append("any_file_change")
            if any(product(p) for p in e.get("paths", [])):
                tags.append("product_path_change")
        if e["tool"] == "fix_patch":
            tags.append("publication")
        if e["tool"] == "integrate_patch" and e["actor"] == A:
            tags.append("signer_integration")
        for tag in tags:
            tokens, at = timeline[i]
            marks.setdefault(
                tag,
                dict(
                    step=e["step"],
                    actor=e["actor"],
                    logical_tokens=tokens,
                    model_reply_seconds=at - st,
                ),
            )
    return dict(
        **end,
        logical_tokens=cumulative,
        wall_seconds=status["finished"] - st,
        markers=marks,
        usage=Counter(
            {
                k: sum(c.get(k) or 0 for c in costs)
                for k in ("input_tokens", "output_tokens", "cache_hit_tokens")
            }
        ),
        opening_tokens=seed["tokens"],
        patch_timeline=links(events),
        duties=duties(ep, events),
        tests=tests(ep, end["tree"], end["ref"]),
    )


def collect(v):
    gen = RUN / f"generation/osa-local-{v}"
    rows = {}
    for p in sorted(gen.glob("Q-?/*/endpoints.json")):
        base = p.parent
        key = base.parent.name + "/" + base.name
        try:
            rows[key] = summarize(base)
        except Exception as e:
            rows[key] = dict(audit_unknown=repr(e))
    cpu = defaultdict(list)
    f = gen.resolve().parent / "test-cpu-samples.jsonl"
    if f.exists():
        for line in f.read_text().splitlines():
            r = json.loads(line)
            cpu[r["path"]].append(r["cpu_us"])
    samples = {
        k: dict(samples=len(v), sampled_cpu_seconds=(max(v) - min(v)) / 1e6 if len(v) > 1 else None)
        for k, v in cpu.items()
    }
    pairs = {}
    for condition in ["Q-S", "Q-I", "Q-K"]:
        wins = Counter()
        for task in read(ROOT / "artifacts" / f"local-{v}" / "protocol.json")["pilot"]:
            dynamic = rows.get("Q-D/" + task, {})
            reference = rows.get(condition + "/" + task, {})
            for k in ["code", "delivery"]:
                a, b = dynamic.get(k), reference.get(k)
                wins[
                    k
                    + "_"
                    + (
                        "pending_or_unknown"
                        if a is None or b is None
                        else "tie"
                        if a == b
                        else "win"
                        if a
                        else "loss"
                    )
                ] += 1
        pairs["Q-D vs " + condition] = wins
    return dict(
        paired=pairs,
        episodes=rows,
        test_cpu_intervals=samples,
        scope="Bound patch milestones and scoped work opportunities. Missing product evidence stays unknown. CPU deltas cover sampled intervals only. Timings at model reply exclude the ensuing action latency.",
    )


if __name__ == "__main__":
    data = collect("v323")
    if "save" in sys.argv:
        (ROOT / "artifacts/local-v323/observed.json").write_text(json.dumps(data, indent=2) + "\n")
    print(
        len(data["episodes"]),
        "episodes",
        [(k, v["audit_unknown"]) for k, v in data["episodes"].items() if "audit_unknown" in v],
    )
