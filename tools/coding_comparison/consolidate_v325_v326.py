"""Build review tables from completed local experiments. No model or grading calls."""

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "artifacts/local-v326r1/consolidated"
SOURCES = [("v326", "v326", "independence.json"), ("v326.1", "v326r1", "review.json")]


def read(path):
    return json.loads(path.read_bytes())


def columns(rows, path):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        w = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def label(value):
    return {True: "通过", False: "未通过", None: "未定"}[value]


def main():
    OUT.mkdir(exist_ok=True)
    tables = []
    paired = defaultdict(dict)
    totals = {}
    excerpts = [
        "# 两轮成员系统提示词原文",
        "",
        "按每回合两位成员各自首次请求提取。每轮对 8 题 × 4 组 × 2 人共 64 条首请求核对分组与职责。下列英文来自实际发给本地模型的系统消息。任务材料、工具参数、历史和私有笔记未列入。001 与 002 的差异由当前职责和权限提供。C、D 的额外证据在请求末尾的工作视图中，系统提示词与相应对照组共用。",
    ]
    for name, version, file in SOURCES:
        art = ROOT / "artifacts" / ("local-" + version)
        gen = ROOT / "runs/coding-baselines-25-20261130/generation" / ("osa-local-" + version)
        audit = read(art / file)
        summary = read(gen / "summary.json")
        control = read(art / "protocol.json")
        if not totals:
            original = control
        else:
            for k in (
                "pilot",
                "rows",
                "routes",
                "model_manifest",
                "team_tokens",
                "thinking",
                "context",
                "max_input",
                "max_output",
                "seed",
                "temperature",
                "top_p",
            ):
                assert original[k] == control[k], k
        counts = Counter()
        prompts = defaultdict(set)
        raw = {(x["task"], x["group"][-1]): x for x in summary["rows"]}
        overlay = {(r["task"], r["arm"][-1]): r for r in audit.get("evidence_overlay", [])}
        for r in audit["teams"]:
            key = r["task"], r["arm"]
            task, arm = key
            rec = raw[key]
            assert rec["state"] == "closed" and rec["opening"] == "fixed" and not rec["decisions"]
            assert name not in paired[key]
            assert (rec["code"], rec["delivery"]) == (r["code"], r["delivery"])
            assert r["tokens"] == rec["usage"]["tokens"] <= control["team_tokens"]
            assert rec["usage"]["calls"] == rec["usage"]["reasoning_observed_calls"]
            assert r["code"] == r["delivery"]
            verdict = r["delivery"]
            if verdict is None:
                assert overlay[key]["audit_label"] == "candidate_import_failure"
                assert overlay[key]["patch_sha256"] == r["patch_sha256"]
                verdict = False
            base = gen / ("Q-" + arm) / task
            calls = read(base / "local-calls.json")
            for actor, duty in [("member_001", "implement"), ("member_002", "diagnose")]:
                c = next(x for x in calls if x["role"] == "worker" and x["member"] == actor)
                req = read(base / "episode/api" / c["request"] / "http_request.raw")
                prompts["B、D" if arm in "BD" else "A、C"].add(req["messages"][0]["content"])
                context = json.loads(req["messages"][-1]["content"])
                org = context["organization_context"]
                assert org["member"] == actor and any(
                    duty in a["member_assignment"]["duties"] for a in org["assignments"]
                )
                assert ("independent_evidence" in context["task_context"]) == (arm in "CD")
            early = {a for _, a in r["before_exchange"]}
            signer = r["worker_tokens"]["member_001"]
            peer = r["worker_tokens"]["member_002"]
            usage = rec["usage"]
            assert signer + peer <= r["tokens"] == usage["input_tokens"] + usage["output_tokens"]
            out = {
                "版本": name,
                "任务": task,
                "组别": arm,
                "正式提交": int(r["termination"] == "terminal_DELIVERED"),
                "原始代码": label(r["code"]),
                "原始正确交付": label(r["delivery"]),
                "审阅正确交付": label(verdict),
                "请求数": usage["calls"],
                "输入": usage["input_tokens"],
                "输出": usage["output_tokens"],
                "其中思考": usage["reasoning_tokens"],
                "总Token": r["tokens"],
                "001成员请求": signer,
                "002成员请求": peer,
                "历史摘要": r["tokens"] - signer - peer,
                "交流前记录成员数": len(early),
                "普通消息数": len(r["messages"]),
                "签署人合入伙伴补丁": int(any(p["signer_merge"] for p in r["publications"])),
                "合并冲突": int(any("conflict" in m["state"] for m in r["merges"])),
                "冲突起始标记": int(r["conflict_marker"]),
                "补丁SHA256": r["patch_sha256"],
            }
            counts.update({k: v for k, v in out.items() if type(v) is int})
            tables.append(out)
            paired[key][name] = out
        assert (
            len(raw) == len(audit["teams"]) == 32
            and counts["总Token"] == summary["physical"]["tokens"]
        )
        totals[name] = dict(counts)
        excerpts += ["", f"## {name}"]
        for group in ("A、C", "B、D"):
            (text,) = prompts[group]
            excerpts += ["", f"### {group} 组", "", "```text", text, "```"]
    comparisons = []
    assert len(paired) == 32
    for (task, arm), pair in paired.items():
        a, b = pair["v326"], pair["v326.1"]
        comparisons.append(
            {
                "任务": task,
                "组别": arm,
                "首测": a["审阅正确交付"],
                "复测原始": b["原始正确交付"],
                "复测审阅": b["审阅正确交付"],
                "首测Token": a["总Token"],
                "复测Token": b["总Token"],
                "复测减首测Token": b["总Token"] - a["总Token"],
                "首测合并冲突": a["合并冲突"],
                "复测合并冲突": b["合并冲突"],
            }
        )
    columns(tables, OUT / "episodes.csv")
    columns(comparisons, OUT / "paired.csv")
    (OUT / "prompts.md").write_text("\n".join(excerpts) + "\n")
    print(json.dumps(totals, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
