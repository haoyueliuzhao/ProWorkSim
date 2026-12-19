"""Read-only supplement to audit_stop_v335. No inference, restores or scoring."""

from collections import Counter
import csv
from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "runs/local-v335"
AUDIT = ROOT / "artifacts/local-v335/stop-audit"
OUT = AUDIT.parent / "review"
EXAMPLE = "django__django-11206"


def read(path):
    return json.loads(path.read_bytes())


def write_csv(name, rows):
    with (OUT / name).open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def late():
    base = ROOT / "runs/local-v333r5/generation/Q-D"
    rows = []
    timeline = []
    for p in sorted(base.glob("*/generation-status.json")):
        st = read(p)
        d = p.parent
        end = read(d / "endpoints.json")
        results = read(d / "episode/result.json")
        calls = read(d / "local-calls.json")
        decisions = Counter(x["status"] for x in results["decisions"])
        assert st["logical_tokens"] == st["opening_tokens"] + sum(x["total_tokens"] for x in calls)
        rows.append(
            dict(
                task=d.name,
                late=d.name.endswith("-14087"),
                finished=datetime.fromtimestamp(
                    st["finished"], tz=timezone(timedelta(hours=8))
                ).isoformat(),
                code=end["code"]["resolved"],
                signed=st["termination"] == "terminal_DELIVERED",
                correct_delivery=end["delivery"]["resolved"],
                empty=end["code"]["empty"],
                team_tokens=st["logical_tokens"],
                inherited=st["opening_tokens"],
                calls=len(calls),
                decisions=sum(decisions.values()),
                changes=decisions["CHANGE"],
            )
        )
        if not rows[-1]["late"]:
            continue
        for i, x in enumerate(read(d / "episode/boundary.json")["outcomes"], 1):
            a = x.get("decision") or {}
            r = x.get("response") or {}
            v = r.get("result") or {}
            test = v.get("versioned_test") or {}
            if a.get("action") not in {
                "replace_file",
                "fix_patch",
                "integrate_patch",
                "run_tests",
                "run_patch_review_tests",
                "submit_integration",
            }:
                continue
            args = a.get("arguments") or {}
            diag = test.get("diagnostic") or {}
            timeline.append(
                dict(
                    step=i,
                    actor=x["worker_id"],
                    action=a["action"],
                    ok=r.get("ok"),
                    patch=v.get("patch_id", args.get("patch_id")),
                    path=args.get("path") or "|".join(v.get("changed_paths") or []),
                    test_state=diag.get("state"),
                    cases=test.get("executed_case_count"),
                    exception=str(diag.get("exception") or "").splitlines()[0][:220]
                    if diag.get("exception")
                    else "",
                    rejection=(r.get("error") or {}).get("message", "")[:180],
                )
            )
    write_csv("r7-closeout.csv", rows)
    write_csv("r7-14087.csv", timeline)


def comparisons():
    with (AUDIT / "runs.csv").open() as f:
        rows = list(csv.DictReader(f))
    with (AUDIT / "openings.csv").open() as f:
        openings = {(x["task"], x["seed"]): x for x in csv.DictReader(f)}
    index = {(x["task"], x["seed"], x["arm"]): x for x in rows}
    paired = []
    boundaries = []
    for (task, seed), o in openings.items():
        arms = {k: index[task, seed, k] for k in "SKID"}
        root = RUN / arms["D"]["path"] / "episode/natural-boundaries"
        for f in sorted(root.glob("*.json")):
            marker = read(f)
            path = root / str(marker["step"])
            boundaries.append(
                dict(
                    seed=seed,
                    task=task,
                    arm_state=arms["D"]["classification"],
                    step=marker["step"],
                    hint=marker["screening_hint"],
                    checkpoint=marker["checkpoint"],
                    directory_present=(path / "checkpoint").is_dir(),
                    remaining=marker["remaining"],
                    qualification="not_restore_tested",
                )
            )
        if not all(x["classification"] == "scored" for x in arms.values()):
            continue
        assert seed == "318"
        row = dict(task=task, opening=o["status"], members=o["size"])
        for arm, x in arms.items():
            row[arm + "_code"] = int(x["code"] == "True")
            if arm != "S":
                row[arm + "_delivery"] = int(x["delivery"] == "True")
            row[arm + "_tokens"] = int(x["tokens"])
        for key in ["tokens", "output", "minutes", "requests", "reasoning"]:
            cast = float if key == "minutes" else int
            row["D_minus_I_" + key] = round(cast(arms["D"][key]) - cast(arms["I"][key]), 2)
        paired.append(row)
    write_csv("matched.csv", paired)
    write_csv("checkpoints.csv", boundaries)
    result = {}
    for name, group in [
        ("all", paired),
        ("without_prefix", [r for r in paired if not r["task"].endswith("-14309")]),
        ("without_xarray_posthoc", [r for r in paired if not r["task"].endswith("-4687")]),
        ("valid", [r for r in paired if r["opening"] == "valid"]),
        ("fallback", [r for r in paired if r["opening"] == "fallback"]),
    ]:
        totals = {
            k: sum(r[k] for r in group)
            for k in paired[0]
            if k.endswith(("_code", "_delivery", "_tokens"))
        }
        result[name] = dict(
            n=len(group),
            **totals,
            D_vs_I_pct=100 * (totals["D_tokens"] / totals["I_tokens"] - 1),
            more_minutes=sum(r["D_minus_I_minutes"] > 0 for r in group),
            median_minutes_delta=median(r["D_minus_I_minutes"] for r in group),
            more_tokens=sum(r["D_minus_I_tokens"] > 0 for r in group),
            median_token_delta=median(r["D_minus_I_tokens"] for r in group),
        )
    (OUT / "subsets.json").write_text(json.dumps(result, indent=2) + "\n")


def prompts():
    parts = [
        "# 附件　v335 实际提示词与成员任务示例",
        "样例取自主种子 Django-11206，以最早的对应请求为准。系统提示为模型实际收到的英文文本。成员分工取自各成员首次行动时的组织上下文，工具列表也只对该请求有效。省略模型思考、完整历史、代码和评分数据。v335.1 未上线，其修订提示见[独立源码](../../../src/proworksim/software_team_v335r1.py)。",
    ]
    unique = {}

    def request(d, sub, c):
        f = d / sub / c["request"] / "http_request.raw"
        req = read(f)
        msg = req["messages"][0]
        assert msg["role"] == "system"
        raw = msg["content"]
        if isinstance(raw, list):
            raw = "\n".join(v["text"] for v in raw if v["type"] == "text")
        return req, raw

    opening = RUN / "generation/openings/Q" / EXAMPLE
    req, s = request(opening, "requests", read(opening / "local-calls.json")[0])
    parts.extend(
        [
            "## 一、独立组织策略 Agent 的开局提示",
            "~~~~text\n" + s + "\n~~~~",
            "## 二、中途判断与岗位提示",
        ]
    )
    for arm in "DKIS":
        d = RUN / ("generation-native-318" if arm == "S" else "generation") / ("Q-" + arm) / EXAMPLE
        seen = set()
        for call in read(d / "local-calls.json"):
            role = call["role"]
            if role not in ("osa", "worker"):
                continue
            member = call["member"] if role == "worker" else "OSA"
            if member in seen:
                continue
            seen.add(member)
            req, raw = request(d / "episode", "osa-api" if role == "osa" else "api", call)
            key = hashlib.sha256(raw.encode()).hexdigest()
            title = arm + " 组 · " + member
            parts.append("### " + title)
            if key not in unique:
                parts.append("~~~~text\n" + raw + "\n~~~~")
                unique[key] = title
            else:
                parts.append("系统提示与 " + unique[key] + " 逐字一致。")
            parts.append(
                "请求编号 `"
                + call["request"]
                + "`。本次工具包括 "
                + "、".join("`" + t["function"]["name"] + "`" for t in req["tools"])
                + "。"
            )
            if role == "worker" and arm == "D":
                state = json.loads(req["messages"][-1]["content"])["organization_context"]
                parts.append(
                    "~~~~json\n"
                    + json.dumps(state["assignments"], ensure_ascii=False, indent=2)
                    + "\n~~~~"
                )
            if role == "osa":
                parts.append(
                    "~~~~json\n"
                    + json.dumps(req["tools"][0]["function"]["parameters"], indent=2)
                    + "\n~~~~"
                )
    (OUT / "prompts.md").write_text("\n\n".join(parts) + "\n")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    late()
    comparisons()
    prompts()
