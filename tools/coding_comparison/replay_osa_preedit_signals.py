"""Exploratory screening of pre-edit work using frozen traces; no live queue dependency."""

from collections import Counter
import json
from report_osa_coverage_pair import ART, OUT, ROOT, RUN

BUDGETS = (200_000, 300_000, 400_000)


def screen(ep):
    first = {}
    failures = Counter()
    end_reason = "end of available trace"
    seen = set()
    repeats = 0
    for line in (ep / "runtime/experience.jsonl").open():
        event = json.loads(line)
        kind = event["kind"]
        p = event["payload"]
        if kind == "tool_call":
            op = p["action"]
            r = p["response"]
            result = r.get("result") or {}
            if not r.get("ok"):
                failures["tool_rejected"] += 1
            elif op in {
                "replace_file",
                "write_file",
                "delete_file",
                "create_file",
                "rename_file",
            } and result.get("source_reference"):
                end_reason = "first edit"
                break
            elif (
                op in {"run_tests", "run_patch_review_tests"}
                and result.get("executed")
                and result.get("command_executed", True)
            ):
                end_reason = "executed public test"
                break
            elif op in {"fix_patch", "complete_evidence", "handoff_patch", "integrate_patch"}:
                end_reason = "artifact or handoff"
                break
            elif op in {
                "read_file",
                "search_file",
                "search_repository",
                "list_files",
            } and result.get("source_reference"):
                key = json.dumps(
                    [event["worker_id"], op, p["arguments"], result["source_reference"]],
                    sort_keys=True,
                )
                repeats += key in seen
                seen.add(key)
        elif kind == "model_format_error":
            failures["format_refusal"] += 1
        elif kind == "organization_work_opportunity_v049" and p["phase"] == "after":
            step = p["opportunity_ordinal"]
            spent = p["team_budget"]["charged_tokens"]
            if step > 32 or spent > 1_000_000:
                end_reason = "prefix window"
                break
            if sum(failures.values()) + repeats >= 2:
                for floor in BUDGETS:
                    if spent >= floor and floor not in first:
                        first[floor] = dict(
                            opportunity=step,
                            charged_tokens=spent,
                            distinct_reads=len(seen),
                            repeat_reads=repeats,
                            rejections=dict(failures),
                        )
    return dict(sites=first, stopped_at=end_reason)


if __name__ == "__main__":
    control = [d for d in (RUN / "generation/osa-closeout25-v1/OSA-closeout").glob("*/episode")]
    prospective = [p for p in (OUT / "prefix").glob("*/episode") if (p / "result.json").exists()]
    rows = {
        label: {ep.parent.name: screen(ep) for ep in seq}
        for label, seq in (("historical", control), ("prospective", prospective))
    }
    (ART / "preedit-sensitivity.json").write_text(
        json.dumps(
            dict(
                rule="Within first 32 opportunities / 1M tokens, before first executed test, edit or artifact; >=2 tool/format rejections or exact same-member/version/arguments repeated reads. Sensitivity sweep; no inference of true stagnation.",
                rows=rows,
            ),
            indent=2,
        )
        + "\n"
    )
    for label, data in rows.items():
        print(
            label,
            len(data),
            {floor: sum(floor in r["sites"] for r in data.values()) for floor in BUDGETS},
            [k for k, r in data.items() if 300000 in r["sites"]],
        )
