"""Archive the actual v371 instruction blocks, without histories or model reasoning."""

from collections import Counter, defaultdict
from pathlib import Path
import json
import sys
import csv

from observe_g2_v371 import ART, read
from proworksim_coding.closure import receipt
from proworksim_coding.pool import POLICY


def content(value):
    if isinstance(value, str):
        return value
    return "".join(p.get("text", "") for p in value if isinstance(p, dict))


def export(data):
    out = ART / "audit"
    out.mkdir(exist_ok=True)
    blocks = defaultdict(Counter)
    totals = defaultdict(Counter)
    examples = {}
    g1 = []
    for stage in ["G1", "G2"]:
        root = data / ("local-v371" + stage.lower())
        for row in read(root / "results.json"):
            arm = row["arm"].split("-")[0]
            task = row["task"]
            base = root / "generation" / row["arm"] / task
            bucket = stage + "-" + arm
            log = read(base / "timeline.json")
            stats = Counter()
            for p in sorted(base.glob("calls/*/*/response.json")):
                who = p.parents[1].name
                r = read(p)
                q = read(p.with_name("request.json"))
                msgs = q["messages"]
                role = (
                    "solo"
                    if arm == "S"
                    else "owner"
                    if who == "A"
                    else "osa"
                    if who == "OSA"
                    else "peer"
                )
                u = r["usage"]
                stats["tokens"] += u["total_tokens"]
                stats[role] += u["total_tokens"]
                stats["calls"] += 1
                stats["inputs"] += u["prompt_tokens"]
                stats["outputs"] += u["completion_tokens"]
                first = content(msgs[0]["content"])
                last = content(msgs[-1]["content"])
                ref = [bucket, task, who, p.parent.name]
                if who == "OSA":
                    assert first.startswith(POLICY + "\n")
                    blocks["osa_system"][POLICY] += 1
                    state = json.loads(msgs[1]["content"])
                    exp = state.get("experience", [])
                    if exp:
                        assert arm in ("DA", "D9")
                    for item in exp:
                        blocks["experience"][json.dumps(item, ensure_ascii=False)] += 1
                    for tool in q["tools"]:
                        f = tool["function"]
                        blocks["osa_tools"][f["name"] + " " + f["description"]] += 1
                    key = "opening" if not exp else arm
                    if (
                        task == "django__django-14539"
                        and key not in examples
                        and (
                            exp
                            or (
                                arm == "DA"
                                and r["id"]
                                == next(
                                    e["request"]
                                    for e in log
                                    if e["event_type"] == "partner_decision"
                                )
                            )
                        )
                    ):
                        examples[key] = dict(
                            source=ref,
                            system=first,
                            user_fields=list(state),
                            signals=state["progress_view"]["signals"],
                            experience=exp,
                        )
                    continue
                if not q.get("tools"):
                    stats["condensations"] += 1
                    assert "<EVENT>" in first and "</EVENT>" in first
                    template = (
                        first.partition("<EVENT>")[0] + "{EVENTS}" + first.rpartition("</EVENT>")[2]
                    )
                    blocks["summary"][template] += 1
                    if "summary" not in examples:
                        examples["summary"] = dict(
                            source=ref, role=msgs[0]["role"], prefix=first[:350]
                        )
                    continue
                blocks["sdk"][first] += 1
                header, common, state_text, guide = last.split("\n", 3)
                assert header == "CURRENT ORGANIZATION"
                state = json.loads(state_text)
                blocks[role + "_header"][common] += 1
                blocks[role + "_guide"][guide] += 1
                for k in ("owner_priority", "next_action"):
                    if state.get(k) and isinstance(state[k], str):
                        blocks[role + "_" + k][state[k]] += 1
                for m in msgs:
                    if m["role"] != "user":
                        continue
                    s = content(m["content"])
                    if s.startswith("LOCAL WORKSPACE\n"):
                        ws = json.loads(s.split("\n", 1)[-1])
                        for k in ("testing_limits", "verification_guide"):
                            if k in ws:
                                blocks[k][ws[k]] += 1
                for tool in q["tools"]:
                    f = tool["function"]
                    if f["name"] in ("decline", "finish", "public_test", "share", "apply_artifact"):
                        blocks["tools"][f["name"] + " " + f["description"]] += 1
                if (
                    role not in examples
                    and task == "django__django-14539"
                    and arm in ["DA", "S"]
                    and len(msgs) <= 5
                ):
                    examples[role] = dict(
                        source=ref,
                        header=common,
                        guide=guide,
                        fields=list(state),
                        assignment=state.get("assignment"),
                        tools=[t["function"]["name"] for t in q["tools"]],
                    )
                if (
                    stage == "G1"
                    and task == "django__django-15022"
                    and who == "A"
                    and "decline" in [t["function"]["name"] for t in q["tools"]]
                ):
                    examples["last_choice"] = dict(
                        source=ref,
                        header=common,
                        guide=guide,
                        tools=q["tools"],
                        response=r["choices"][0]["message"].get("tool_calls"),
                    )
            assert stats["tokens"] == row["tokens"] == stats["inputs"] + stats["outputs"]
            totals[bucket].update(stats)
            if stage == "G1":
                assert not row["unknown"]
                term = read(base / "terminal.json")
                score = root / "scores" / row["arm"] / task
                assert read(score / "score.json")["resolved"] == row["code"]
                report = next(score.rglob("report.json"), None)
                issues = read(report)[task]["tests_status"] if report else {}
                if not report:
                    assert term["empty_candidate"]
                kinds = Counter()
                for e in log:
                    if e["event_type"] in ("check_result", "artifact_review"):
                        cr = receipt(e, log[0]["project_version"])
                        if cr:
                            kinds[cr["signal"]] += 1
                g1.append(
                    dict(
                        task=task,
                        correct=int(row["correct"]),
                        code=int(row["code"]),
                        submitted=int(row["submitted"]),
                        termination=term["termination"],
                        empty=int(term["empty_candidate"]),
                        target_failures=len(issues.get("FAIL_TO_PASS", {}).get("failure", [])),
                        regressions=len(issues.get("PASS_TO_PASS", {}).get("failure", [])),
                        receipts=row["work_receipts"],
                        **stats,
                        **kinds,
                    )
                )
    for name, value in [("prompts", blocks), ("examples", examples), ("usage", totals)]:
        (out / (name + ".json")).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    with (out / "g1.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=list(dict.fromkeys(k for r in g1 for k in r)), lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(g1)


if __name__ == "__main__":
    export(Path(sys.argv[1]))
