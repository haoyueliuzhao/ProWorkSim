"""Reconcile the independent full runs, forks and next-action probes without resampling."""

import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
A = ROOT / "artifacts"
RUN = ROOT / "runs"
OUT = A / "local-v328r3/consolidated"
PHASES = {"v327": "v327", "v328": "v328", "v328.2": "v328r2"}


def read(p):
    return json.loads(p.read_bytes())


def table(p, rows):
    with p.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def gather():
    rows = []
    prompts = defaultdict(Counter)
    physical = {}
    paired = {}

    def prompt(label, f):
        m = read(f)["messages"][0]
        text = m["content"]
        if m["role"] == "user":
            assert text.startswith("Summarize historical") and "<EVENT>" in text
            text = text.split("<EVENT>")[0].strip()
        else:
            assert m["role"] == "system"
        prompts[text][label] += 1

    for phase, version in PHASES.items():
        root = RUN / ("local-" + version) / "generation"
        artifacts = A / ("local-" + version)
        meta = read(root / "summary.json")
        totals = meta["physical"]
        physical[phase] = {
            k: totals[k]
            for k in ("calls", "input_tokens", "output_tokens", "reasoning_tokens", "tokens")
        }
        if phase == "v327":
            with (artifacts / "comparison/episodes.csv").open() as f:
                originals = {(x["task"], x["arm"]): x for x in csv.DictReader(f)}
            for f in sorted((root / "openings/Q").glob("*/requests/*/http_request.raw")):
                prompt("v327 开局规划", f)
        else:
            prior = read(
                artifacts / "comparison" / ("paired.json" if phase == "v328" else "audit.json")
            )
            branches = {(x["task"], x["arm"]): x for x in prior["rows"]}
        for entry in meta["rows"]:
            task = entry["task"]
            group = entry["group"]
            arm = group.removeprefix("Q-")
            d = root / group / task
            end = read(d / "endpoints.json")
            assert entry["state"] == "closed"
            assert all(type(end[k]["resolved"]) is bool for k in ("code", "delivery"))
            u = entry["usage"]
            fork = phase != "v327"
            if fork:
                b = branches[task, arm]
                assert (
                    b["new_tokens"] == u["tokens"]
                    and b["team_tokens" if phase == "v328" else "logical_tokens"]
                    == entry["team_tokens"]
                )
                assert all(b[k] == end[k]["resolved"] for k in ("code", "delivery"))
                restore = read(d / "episode/restored.json")
                assert paired.setdefault(task, restore) == restore
                assert read(d / "episode/activation.json")["status"] == arm
            else:
                b = originals[task, arm]
                assert int(b["tokens"]) == u["tokens"]
                assert all(b[k] == str(end[k]["resolved"]) for k in ("code", "delivery"))
            role = entry["by_role"]
            opening = role.get("opening", {}).get("tokens", 0)
            row = dict(
                phase=phase,
                task=task,
                arm=arm,
                score_source=end["code"]["status"],
                code=end["code"]["resolved"],
                submitted=entry["termination"] == "terminal_DELIVERED",
                delivery=end["delivery"]["resolved"],
                termination=entry["termination"],
                prefix=entry.get("prefix", 0),
                opening=opening,
                worker=role["worker"]["tokens"],
                osa=role.get("osa", {}).get("tokens", 0),
                summary=role.get("condenser", {}).get("tokens", 0),
                calls=u["calls"],
                input=u["input_tokens"],
                output=u["output_tokens"],
                thinking=u["reasoning_tokens"],
                run_tokens=u["tokens"],
                team_tokens=entry.get("team_tokens", u["tokens"]),
                patch=end["code"]["patch"],
            )
            assert row["team_tokens"] == row["prefix"] + row["run_tokens"] <= 5000000
            assert row["run_tokens"] == row["worker"] + row["osa"] + row["opening"] + row["summary"]
            assert row["run_tokens"] == row["input"] + row["output"]
            rows.append(row)
            seen = set()
            for c in read(d / "local-calls.json"):
                key = (c["role"], c["member"])
                if key[0] == "worker" and key in seen:
                    continue
                seen.add(key)
                kind = {"worker": "成员首请求", "osa": "中途组织决策", "condenser": "历史摘要"}[
                    key[0]
                ]
                folder = "osa-api" if key[0] == "osa" else "api"
                prompt(
                    f"{phase} {arm} {kind}",
                    d / "episode" / folder / c["request"] / "http_request.raw",
                )
    probes = read(A / "local-v328r1/decisions.json")
    for r in probes["rows"]:
        for tag, label in [("old", "旧版"), ("new", "新版")]:
            prompt(
                f"v328.1 {label} " + ("中途组织决策" if r["member"] == "osa" else "成员"),
                RUN / "local-v328r1/requests" / r["label"] / (tag + ".json"),
            )
    physical["v328.1"] = {
        out: sum(a[k] for a in probes["totals"].values())
        for out, k in (
            ("calls", "responses"),
            ("input_tokens", "input_tokens"),
            ("output_tokens", "output_tokens"),
            ("reasoning_tokens", "reasoning_tokens"),
            ("tokens", "total_tokens"),
        )
    }
    return rows, physical, prompts


def summarize(rows, physical):
    lookup = {(r["phase"], r["task"], r["arm"]): r for r in rows}
    assert len(rows) == len(lookup) == 44
    pair_rows = []
    summaries = {}
    for phase in PHASES:
        subset = [r for r in rows if r["phase"] == phase]
        arms = ("S", "K", "I", "D") if phase == "v327" else ("KEEP", "CHANGE")
        pairs = (
            [("K", "S"), ("I", "K"), ("D", "S"), ("D", "K"), ("D", "I")]
            if phase == "v327"
            else [("CHANGE", "KEEP")]
        )
        assert (
            sum(r["run_tokens"] - (r["opening"] if r["arm"] == "D" else 0) for r in subset)
            == physical[phase]["tokens"]
        )
        for arm in arms:
            group = [r for r in subset if r["arm"] == arm]
            summaries[phase + " " + arm] = {
                "n": len(group),
                **{
                    k: sum(r[k] for r in group)
                    for k in (
                        "code",
                        "submitted",
                        "delivery",
                        "worker",
                        "opening",
                        "osa",
                        "summary",
                        "run_tokens",
                        "team_tokens",
                        "input",
                        "output",
                        "calls",
                    )
                },
            }
        for task in sorted({r["task"] for r in subset}):
            for left, right in pairs:
                x, y = [lookup[phase, task, k] for k in (left, right)]
                if left == "D" and right == "I":
                    assert x["opening"] == y["opening"]
                pair_rows.append(
                    dict(
                        phase=phase,
                        comparison=left + "-" + right,
                        task=task,
                        delivery_delta=int(x["delivery"]) - int(y["delivery"]),
                        left_tokens=x["run_tokens"],
                        right_tokens=y["run_tokens"],
                        token_delta=x["run_tokens"] - y["run_tokens"],
                    )
                )
    comparisons = {}
    for key in sorted({(r["phase"], r["comparison"]) for r in pair_rows}):
        group = [r for r in pair_rows if (r["phase"], r["comparison"]) == key]
        comparisons[" ".join(key)] = dict(
            wins=sum(r["delivery_delta"] > 0 for r in group),
            losses=sum(r["delivery_delta"] < 0 for r in group),
            ties=sum(r["delivery_delta"] == 0 for r in group),
            fewer_tokens=sum(r["token_delta"] < 0 for r in group),
            token_delta=sum(r["token_delta"] for r in group),
        )
    return dict(
        groups=summaries,
        comparisons=comparisons,
        scoring=dict(Counter(r["score_source"] for r in rows)),
        physical=physical,
        total={k: sum(x[k] for x in physical.values()) for k in physical["v327"]},
    ), pair_rows


def main():
    rows, physical, prompts = gather()
    summary, pairs = summarize(rows, physical)
    OUT.mkdir(exist_ok=True)
    table(OUT / "episodes.csv", rows)
    table(OUT / "pairs.csv", pairs)
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    appendix = [
        "# v327 至 v328.2 实际提示词原文",
        "",
        "仅提取本地实际请求中的系统说明。成员取每条轨迹各成员的首次请求，开局与中途组织决策含纠错请求。v328.1 取单步对照的请求。摘要服务只保留事件之前的固定指令。相同正文合并，括号中为提取次数。",
        "",
        "成员当前分工、可见证据和工具参数另外随请求提供。本文不包含私有历史、思考正文或评分结果。v328.3 及后续修订只做工程验证。",
    ]
    for i, (text, counts) in enumerate(prompts.items(), 1):
        appendix.extend(
            [
                "",
                f"## {i}　" + "、".join(f"{k}（{n}）" for k, n in counts.items()),
                "",
                f"正文 SHA-256 `{hashlib.sha256(text.encode()).hexdigest()}`",
                "",
                "```text",
                text,
                "```",
            ]
        )
    (OUT / "prompts.md").write_text("\n".join(appendix) + "\n", encoding="utf-8")
    print(summary["total"], summary["scoring"], summary["comparisons"])


if __name__ == "__main__":
    main()
