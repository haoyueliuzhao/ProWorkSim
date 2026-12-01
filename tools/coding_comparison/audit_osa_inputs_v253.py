"""Audit actual sent requests and bind contract reports to recipient actions in event order."""

import json
from collections import Counter
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "runs/coding-baselines-25-20261130/generation/osa-contract-v252/coverage"
DEST = ROOT / "artifacts/osa-evidence-v254"
read = lambda f: json.loads(f.read_bytes())
# Conservative manual reading of the public issue, report and recipient trace.
notes = {
    "astropy__astropy-13033": {
        31: "负责人已编辑并运行测试；公共例子相同，新增诊断未确证",
        54: "再次讨论 flux 缺失和旧套件通过；负责人已测试",
        64: "补充用户入口和调用链；负责人此前已修改同类路径",
        69: "重复要求异常文本指出缺失列；证据的新颖性未证",
        76: "再次要求输出指明 flux；未见负责人显式引用",
    },
    "pallets__flask-5014": {
        12: "回读后负责人定位 blueprints.py 并修改；题面已点名入口，消息是否首次提供具体位置未知",
        46: "负责人此前已修改并运行测试；伙伴在旧版本确认空名称约束",
    },
    "pylint-dev__pylint-4604": {
        20: "回读后负责人打开并修改 variables.py；存在定位影响线索，无法排除已独立找到"
    },
    "scikit-learn__scikit-learn-10908": {20: "负责人已改代码；伙伴对原始版本的异常作独立核对"},
    "sympy__sympy-12419": {
        30: "负责人此前已搜索求和实现；回读后继续查找，多层求和结论是否新增未知",
        41: "复核已提出的对角和与总和差异",
        55: "沿同一入口补充描述，并复用既有测试回执",
    },
    "sympy__sympy-12481": {
        22: "负责人此前已多次读 permutations.py；回读后修改同文件，入口本身已经可见",
        51: "质疑展平后重复元素判断；负责人已多次修改和测试",
        73: "针对后续版本给出具体改法，但引用与上一份相同的旧测试回执，未证明已验证新版本",
    },
}


def main():
    items = []
    counts = Counter()
    errors = []
    requests = []
    for ep in sorted(BASE.glob("*/episode")):
        task = ep.parent.name
        events = list(map(json.loads, (ep / "coverage-lifecycle.jsonl").read_text().splitlines()))
        actions = read(ep / "boundary.json")["outcomes"]
        for f in sorted(ep.glob("osa-api/*/request.json")):
            w = read(f)["payload"]["wire"]
            s = json.loads(w["messages"][-1]["content"])
            coverage = s["project_graph"].get("coverage", {})
            requests.append(
                dict(
                    task=task,
                    source=str(f.relative_to(ROOT)),
                    key=s["decision_key"],
                    evidence=list(s["project_graph"]),
                    coverage_fields=list(coverage),
                    earlier_contract_receipts="previous_products" in s
                    or "previous_products" in coverage,
                    menu=len(s["candidates"]),
                    system_chars=len(w["messages"][0]["content"]),
                )
            )
        for f in ep.glob("decisions/*/decision.json"):
            d = read(f)
            if d["status"] != "rejected":
                continue
            first = d["error"].splitlines()[0]
            kind = (
                "action_plan_mismatch"
                if first.startswith("Only CHANGE")
                else "tool_call_count"
                if "values to unpack" in first
                else "json_syntax"
                if first.startswith("Extra data")
                else "schema_fields"
            )
            errors.append(dict(task=task, decision=f.parent.name, reason=first, kind=kind))
        for e in events:
            if e["status"] != "ARTIFACT_PRODUCED":
                continue
            step = e["opportunity"]
            seq = e["sequence"]
            origin = actions[step - 9]
            a = origin["decision"]["arguments"]
            body = json.loads(a["body"])
            assert origin["response"]["result"]["message_sequence"] == seq
            prior = []
            later = []
            references = []
            for j, action in enumerate(actions, 9):
                if action["worker_id"] != a["recipient"] or not (action.get("response") or {}).get(
                    "ok"
                ):
                    continue
                d = action.get("decision") or {}
                op = d.get("action")
                args = d.get("arguments", {})
                desc = dict(
                    step=j,
                    action=op,
                    path=args.get("path"),
                    receipt=action["response"].get("command_id"),
                )
                if j < step:
                    prior.append(desc)
                if j > step and op in {
                    "replace_file",
                    "run_tests",
                    "fix_patch",
                    "submit_integration",
                    "integrate_patch",
                }:
                    later.append(desc)
                    if e["evidence_id"] in str(args) or e["decision_key"] in str(args):
                        references.append(desc)
            items.append(
                dict(
                    task=task,
                    step=step,
                    sequence=seq,
                    producer=origin["worker_id"],
                    recipient=a["recipient"],
                    report=body,
                    recipient_prior_knowledge=notes[task][seq],
                    prior_actions=prior,
                    reads=[
                        x["opportunity"]
                        for x in events
                        if x["status"] == "ARTIFACT_READ" and x["sequence"] == seq
                    ],
                    later_engineering_actions=later,
                    explicit_id_references=references,
                    information_value=(
                        "independent_confirmation_candidate"
                        if (task, seq)
                        in {
                            ("astropy__astropy-13033", 54),
                            ("pallets__flask-5014", 46),
                            ("scikit-learn__scikit-learn-10908", 20),
                        }
                        else "overlapping_evidence"
                        if (task, seq)
                        in {
                            ("astropy__astropy-13033", 69),
                            ("astropy__astropy-13033", 76),
                            ("sympy__sympy-12419", 41),
                            ("sympy__sympy-12419", 55),
                        }
                        else "possible_new_location"
                        if (task, seq)
                        in {("pallets__flask-5014", 12), ("pylint-dev__pylint-4604", 20)}
                        else "insufficient_evidence"
                    ),
                    semantic_adoption="unknown",
                    validated_effect="unknown",
                )
            )
    assert (
        len(items) == 15
        and sum(len(i["reads"]) for i in items) == 4
        and len(errors) == 28
        and len(requests) == 86
    )
    result = dict(
        requests=requests,
        rejections=errors,
        rejection_classes=Counter(r["kind"] for r in errors),
        products=items,
    )
    (DEST / "historical-audit.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    )
    print(
        result["rejection_classes"],
        "later_actions_with_identifier",
        sum(len(i["explicit_id_references"]) for i in items),
    )


if __name__ == "__main__":
    main()
