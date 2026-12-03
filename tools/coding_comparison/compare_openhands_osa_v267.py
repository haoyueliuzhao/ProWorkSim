"""Pair the frozen Single r3 and full O2 task results and account for both token endpoints."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).resolve().parent), str(ROOT / "tools")]
BASE = ROOT / "artifacts/coding-baselines-25-20261130"
RUN = ROOT / "runs/coding-baselines-25-20261130"
OSA = ROOT / "artifacts/osa-full25-v265"
OUT = ROOT / "artifacts/osa-contract-v267"


def read(path):
    return json.loads(path.read_bytes())


def receipt(path):
    return {"path": str(path.relative_to(ROOT)), "sha256": sha256(path.read_bytes()).hexdigest()}


def native_work(episode):
    actions, refused, tests = Counter(), Counter(), []
    reads = {}
    for o in read(episode / "boundary.json")["outcomes"]:
        d, resp = o.get("decision") or {}, o.get("response") or {}
        name, actor = d.get("action"), o["worker_id"]
        if not name:
            continue
        actions[name] += 1
        args = d.get("arguments") or {}
        if resp.get("ok") and name == "read_file" and args.get("path"):
            reads.setdefault(actor, set()).add(args["path"])
        if resp.get("ok") is False:
            error = resp.get("error") or {}
            refused[
                (error.get("rejection") or {}).get("code") or error.get("code", "unspecified")
            ] += 1
        if name in {"run_tests", "run_patch_review_tests"}:
            v = resp.get("result") or {}
            tests.append(
                dict(
                    member=actor,
                    tool=name,
                    selection=args.get("selection"),
                    accepted=resp.get("ok"),
                    version=v.get("source_reference"),
                    passed=v.get("passed"),
                    matches_signer_version=v.get("matches_delivery_candidate"),
                )
            )
    common = sorted(reads.get("member_001", set()) & reads.get("member_002", set()))
    return dict(actions=actions, rejected=refused, public_tests=tests, files_read_by_both=common)


def single_usage(db, task):
    total = Counter()
    calls = db.execute(
        "SELECT status,tokens,amount,usage FROM calls WHERE method=? AND task=?",
        ("r3/OpenHands-Single", task),
    )
    for status, tokens, cost, raw in calls:
        if status != "settled":
            raise ValueError(f"Unsettled OpenHands call for {task}")
        u = json.loads(raw)
        inp, out, hit = u["prompt_tokens"], u["completion_tokens"], u["prompt_cache_hit_tokens"]
        assert tokens == inp + out and cost == 40 * hit + 2000 * (inp - hit) + 8000 * out
        total.update(calls=1, input=inp, output=out, hit=hit, tokens=tokens, nanoyuan=cost)
    return total


def prefix_profile(episode):
    """Compare exact tool declarations and message prefixes within each worker's real request stream."""

    def signature(value):
        return sha256(
            json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
        ).digest()

    streams = {}
    for path in (episode / "api").glob("*/request.json"):
        req = read(path)
        payload = req["payload"]
        if payload["usage_id"] != "agent":
            continue
        wire = payload["wire"]
        res = read(path.with_name("response.json"))["usage"]
        streams.setdefault(payload["member_id"], []).append(
            (
                req["time"],
                signature(wire.get("tools", [])),
                [signature(m) for m in wire["messages"]],
                res["prompt_tokens"],
                res["prompt_cache_hit_tokens"],
            )
        )
    totals = {}
    for history in streams.values():
        prev = None
        for _, tools, messages, tokens, hit in sorted(history):
            if prev is None:
                category = "first"
            elif tools != prev[0]:
                category = "changed_tools"
            elif messages[: len(prev[1])] == prev[1]:
                category = "stable_tools_append_only_messages"
            else:
                category = "stable_tools_changed_prior_messages"
            totals.setdefault(category, Counter()).update(calls=1, input=tokens, cache_hit=hit)
            prev = (tools, messages)
    return totals


def main():
    panel = read(BASE / "panel.json")["rows"]
    o2 = {r["task"]: r for r in read(OSA / "results.json")["rows"]}
    protocol = {r["instance_id"]: r for r in read(OSA / "protocol.json")["rows"]}
    assert {r["instance_id"] for r in panel} == set(o2) == set(protocol) and len(o2) == 25
    details = []
    with sqlite3.connect(f"file:{RUN}/cash.sqlite?mode=ro", uri=True) as db:
        for row in panel:
            t = row["instance_id"]
            g = RUN / "generation/r3/OpenHands-Single" / t
            raw = read(g / "task.json")
            assert all(
                raw[k] == row[k] == protocol[t][k] for k in ("repo", "base_commit", "image_name")
            )
            score = RUN / "scores/r3/OpenHands-Single" / t / "score.json"
            locked = g / "prediction.json"
            oh = read(score)["resolved"] if score.is_file() else None
            if oh is not None:
                assert isinstance(oh, bool) and locked.is_file()
            z = o2[t]
            code, delivery = [z["endpoints"][k]["resolved"] for k in ("code", "delivery")]
            group = (
                "single_unknown"
                if oh is None
                else "both"
                if oh and code
                else "only_single"
                if oh
                else "only_osa"
                if code
                else "neither"
            )
            stage = ROOT / z["records"]["episode"]["path"]
            u = z["usage"]["usage"]
            single = dict(
                code=oh,
                status=read(g / "status.json"),
                usage=single_usage(db, t),
                prediction=receipt(locked) if locked.exists() else None,
                score=receipt(score) if score.exists() else None,
            )
            team = dict(
                code=code,
                delivery=delivery,
                termination=z["termination"],
                decisions=z["decisions"],
                usage=dict(
                    calls=u["calls"],
                    input=u["input_tokens"],
                    output=u["output_tokens"],
                    hit=u["cache_hit_input"],
                    tokens=u["total_tokens"],
                    nanoyuan=u["peak_cost_nanoyuan"],
                ),
                public_work=native_work(stage.parent),
                worker_prefixes=prefix_profile(stage.parent),
                official_tests=z["scorer"]["tests"],
                prediction=receipt(stage.parent.parent / "prediction.json"),
                scorer=z["scorer"]["path"],
            )
            if code and not delivery:
                from report_initial_factorial_v266 import closed_world

                team["final_work_state"] = closed_world(stage.parent)[0]
            details.append(
                dict(
                    task=t,
                    repo=row["repo"],
                    base_commit=row["base_commit"],
                    image=row["image_name"],
                    pair=group,
                    single=single,
                    osa=team,
                )
            )
    totals = {
        k: sum((Counter(r[k]["usage"]) for r in details), Counter()) for k in ("single", "osa")
    }
    groups = Counter(r["pair"] for r in details)
    prefixes = {
        k: sum((Counter(x["osa"]["worker_prefixes"].get(k, {})) for x in details), Counter())
        for k in sorted({k for x in details for k in x["osa"]["worker_prefixes"]})
    }
    result = dict(
        version="v267-openhands-r3-osa-v265",
        endpoint="Locked final code, official SWE-bench Verified tests",
        sources=[
            receipt(f)
            for f in (
                BASE / "panel.json",
                OSA / "protocol.json",
                OSA / "results.json",
                OSA / "organization-audit.json",
            )
        ],
        planned=len(details),
        pairs=groups,
        totals=totals,
        worker_prefixes=prefixes,
        rows=details,
    )
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "paired25.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(dict(pairs=groups, totals=totals)))


if __name__ == "__main__":
    main()
