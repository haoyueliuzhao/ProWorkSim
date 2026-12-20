"""Offline audit. Prefixes belong to the original run. Only new requests are charged."""

import json
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import sys

from review_v343_v344 import flat, dump

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "artifacts/local-v344-v348-review"
VERSIONS = (344, 345, 347, 348)


def read(p):
    return json.loads(p.read_bytes()) if p.exists() else {}


def wall(intervals):
    ahead = 0
    total = 0
    for s, e in sorted(intervals):
        total += max(0, e - max(ahead, s))
        ahead = max(ahead, e)
    return round(total, 3)


def collect_calls(d, tag, task, events, prompts, examples, seen):
    counts = Counter()
    actors = defaultdict(Counter)
    invalid = {
        x["request"] for x in events if x["event_type"] == "assessment" and x["status"] == "invalid"
    }
    waits = defaultdict(list)
    for p in sorted(d.glob("calls/*/*/response.json"), key=lambda f: f.stat().st_mtime_ns):
        r = read(p)
        qp = p.with_name("request.json")
        q = read(qp)
        rid = r["id"]
        assert rid not in seen and q
        seen.add(rid)
        who = p.parts[-3]
        kind = "OSA" if who == "OSA" else "worker" if q.get("tools") else "summary"
        u = r["usage"]
        assert u["total_tokens"] == u["prompt_tokens"] + u["completion_tokens"]
        for c in [counts, actors[who]]:
            c.update(
                calls=1,
                tokens=u["total_tokens"],
                input=u["prompt_tokens"],
                output=u["completion_tokens"],
                reasoning=(u.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0,
                cached=(u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0,
            )
            c[kind + "_calls"] += 1
            c[kind + "_tokens"] += u["total_tokens"]
        interval = qp.stat().st_mtime, p.stat().st_mtime
        waits["model"].append(interval)
        if who == "OSA":
            waits["OSA"].append(interval)
            counts["osa_output"] += u["completion_tokens"]
            if rid in invalid:
                waits["invalid"].append(interval)
                counts["invalid_tokens"] += u["total_tokens"]
        ref = dict(group=tag, task=task, member=who, request=rid)

        def add(k, x):
            val = prompts[k].setdefault(x, dict(example=ref, counts=Counter()))
            val["counts"][tag] += 1

        msgs = q["messages"]
        raw = flat(msgs[0]["content"])
        if kind == "summary":
            a, sep, b = raw.partition("<EVENT>")
            assert sep and "</EVENT>" in b
            add("summary", a.rstrip() + "\n\n{{EVENTS}}\n\n" + b.rsplit("</EVENT>", 1)[1].strip())
        elif kind == "OSA":
            add("OSA", raw)
            state = json.loads(msgs[1]["content"])
            if state.get("correction"):
                add("correction", state["correction"])
            stage = "update" if state["organization"] else "opening"
            examples.setdefault(
                tag + "-" + stage, dict(ref=ref, fields=list(state), tools=q["tools"])
            )
        else:
            add("system", raw)
            header, common, body, guide = flat(msgs[-1]["content"]).split("\n", 3)
            assert header == "CURRENT ORGANIZATION"
            state = json.loads(body)
            assert state["you"] == who
            add("common", common)
            label = state["package"]["role"] + (
                " / lead" if who == state["integrator"] else " / peer"
            )
            add(label, guide)
            ctx = state["coordination"]
            for f in ["convention", "interpretation", "reporting"]:
                if ctx.get(f):
                    add(f, ctx[f])
            if ctx.get("selected_events"):
                counts["focus_shown"] += 1
            local = flat(msgs[-2]["content"])
            if local.startswith("LOCAL WORKSPACE\n"):
                materials = json.loads(local.split("\n", 1)[1])
                for f in ("patch_note", "verification_guide"):
                    if materials.get(f):
                        add(f, materials[f])
            for msg in msgs:
                if msg["role"] != "user":
                    continue
                s = flat(msg["content"])
                if s.startswith(
                    (
                        "A finish was requested.",
                        "Review outstanding handoffs",
                        "Your prior finish coincided",
                    )
                ):
                    add("end_notice", s.split("[Finding ")[0].splitlines()[0])
            for f in q["tools"]:
                tool = f["function"]
                name = tool["name"]
                add("description/" + name, tool["description"])
                examples.setdefault(tag.split("/")[0] + "/" + name, dict(ref=ref, tool=tool))
            if task.endswith("-9711") and tag.startswith("347/"):
                examples.setdefault(
                    tag + "-" + who,
                    dict(
                        ref=ref,
                        assignment={
                            k: state[k]
                            for k in (
                                "you",
                                "integrator",
                                "package",
                                "work_package",
                                "expected_output",
                                "output_contract",
                                "direct",
                                "verification",
                            )
                            if k in state
                        },
                        fields=list(state),
                        coordination_fields=list(ctx),
                    ),
                )
    return counts, actors, {k: wall(v) for k, v in waits.items()}


def run(dest):
    dest.mkdir(parents=True, exist_ok=True)
    seen = set()
    prompts = defaultdict(dict)
    examples = {}
    all_rows = []
    stages = {}
    for v in VERSIONS:
        base = ROOT / f"runs/local-v{v}"
        log = [json.loads(s) for s in (base / "progress.jsonl").read_text().splitlines()]
        jobs = defaultdict(dict)
        for e in log:
            if e.get("arm"):
                jobs[e["task"], e["arm"]][e["event"]] = e["time"]
        stages[v] = {
            k: datetime.fromtimestamp(t, ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds")
            for k, t in [
                ("first_generate", min(j["generate"] for j in jobs.values())),
                ("end", log[-1]["time"]),
            ]
        }
        for rec in read(base / "summary.json"):
            i, a = rec["task"], rec["arm"]
            d = base / "generation" / a / i
            job = jobs[i, a]
            if not job:
                assert v == 345 and (base / "PAUSE").exists()
                continue
            terminal = rec["terminal"] or {}
            interruption = read(d / "interruption.json")
            assert terminal or interruption
            timeline = read(d / "timeline.json")
            start = (
                max(e["event_id"] for e in timeline if e["event_type"] == "resume")
                if v in (345, 348)
                else 0
            )
            events = timeline[start:]
            elapsed = round(job["generate_end"] - job["generate"], 3)
            score_time = round(job["score_end"] - job["score"], 3) if "score_end" in job else None
            counts, actors, waits = collect_calls(d, f"{v}/{a}", i, events, prompts, examples, seen)
            assert counts["tokens"] == (terminal or interruption)["tokens"], (v, a, i)
            official = rec["score"].get("resolved")
            reason = rec["score"].get("reason")
            if v == 344 and i.endswith("-7440") and a == "K":
                revision = read(
                    ROOT
                    / "runs/coding-baselines-25-20261130/scores/local-v344-byte-recovery-v346"
                    / a
                    / i
                    / "score.json"
                )
                (patch,) = (
                    ROOT
                    / "runs/coding-baselines-25-20261130/scores/local-v344-byte-recovery-v346"
                    / a
                    / i
                ).rglob("patch.diff")
                assert (
                    official is None
                    and sha256(patch.read_bytes()).hexdigest() == terminal["digest"]
                )
                official = revision["resolved"]
                reason = "byte-recovery-v346"
            correct = bool(official and terminal["finished"]) if official is not None else None
            initial = next(e for e in timeline if e["event_type"] == "opening")
            decisions = [x for x in events if x["event_type"] == "assessment"]
            actions = Counter(x.get("decision", {}).get("action", "invalid") for x in decisions)
            assert len(decisions) == counts["OSA_calls"], (i, a, v, actions)
            changes = []
            for x in events:
                if x["event_type"] != "proposal" or not set(x["structural"]) - {"D7"}:
                    continue
                active = next(
                    (
                        e["event_id"]
                        for e in events
                        if e["event_type"] == "transition"
                        and e["source_event"] == x["event_id"]
                        and e["status"] == "ACTIVE"
                    ),
                    None,
                )
                changes.append(
                    dict(
                        proposal=x["event_id"],
                        active=active,
                        dims=x["structural"],
                        graph=x["graph"],
                    )
                )
            registry = read(d / "organization.json").get("registry", {})
            flow = Counter()
            transfers = []
            for fid, r in registry.get("receipts", {}).items():
                if not any(
                    (r.get(k) or 0) > start
                    for k in ("sent", "seen", "applied", "integrated", "file_seen")
                ):
                    continue
                product = registry["items"][r["artifact"]]
                patch = bool(product["files"])
                kind = "patch" if patch else "text"
                for k in ("sent", "seen", "file_seen", "applied", "integrated", "reported_use"):
                    if (r.get(k) or 0) > start:
                        flow[kind + "_" + k] += 1
                if (r.get("integrated") or 0) > start and r["files_in_export"]:
                    flow["retained"] += 1
                    if r.get("tested_on_export"):
                        flow["tested_retained"] += 1
                transfers.append(dict(id=fid, kind=kind, files=list(product["files"]), **r))
            final = registry.get("current_files", {}).get(registry.get("export_owner"), {})
            origin = {
                p: [
                    (o["created"], o["author"])
                    for o in registry["items"].values()
                    if o["files"].get(p) == blob
                ]
                for p, blob in final.items()
            }
            row = dict(
                version=v,
                task=i,
                arm=a,
                resumed_after=start,
                code=official,
                correct=correct,
                finished=terminal.get("finished"),
                explicit=terminal.get("explicit_finish"),
                termination=terminal.get("termination", interruption.get("error")),
                reason=reason,
                digest=terminal.get("digest"),
                duration_s=elapsed,
                score_s=score_time,
                wait_s=waits,
                usage=counts,
                actors=actors,
                opening=initial["graph"],
                fallback=any(e["event_type"] == "opening_fallback" for e in events),
                decisions=actions,
                invalid=Counter(e["reason"] for e in decisions if e["status"] == "invalid"),
                missing=Counter(
                    e["decision"]["missing"]
                    for e in decisions
                    if e.get("decision", {}).get("action") == "ABSTAIN"
                ),
                focused_keeps=sum(
                    e.get("decision", {}).get("action") == "KEEP"
                    and bool(e["decision"]["focus_events"] or e["decision"]["order"])
                    for e in decisions
                ),
                changes=changes,
                flow=flow,
                transfers=transfers,
                final_file_versions=final,
                matching_events=origin,
                events=Counter(e["event_type"] for e in events),
                checks=Counter(e["status"] for e in events if e["event_type"] == "check_result"),
            )
            all_rows.append(row)
    for name, obj in [
        ("outcomes", dict(stages=stages, unique_responses=len(seen), rows=all_rows)),
        (
            "prompts",
            {k: [dict(text=t, **x) for t, x in group.items()] for k, group in prompts.items()},
        ),
        ("examples", examples),
    ]:
        (dest / (name + ".json")).write_text(dump(obj) + "\n")
    print(stages, len(all_rows), len(seen))


if __name__ == "__main__":
    run(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT)
