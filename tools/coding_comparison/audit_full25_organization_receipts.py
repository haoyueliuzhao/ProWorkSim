"""Apply the saved-point pilot's product and action measures to the 25 full O2 episodes."""

from collections import Counter
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import json
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from report_react_v264 import ROOT, products, read, save
from proworksim.software_benchmark_deepseek_contract_v105 import (
    HIT_NANOYUAN,
    MISS_NANOYUAN,
    OUTPUT_NANOYUAN,
)


def cost_breakdown(panel):
    path = ROOT / "runs/coding-baselines-25-20261130/cash.sqlite"
    summary = {}
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        for label, release, field in (
            ("previous", "osa-closeout25-v1/OSA-closeout", "previous"),
            ("current", "osa-full25-v265/O2", "physical"),
        ):
            counts = Counter()
            for raw, fee in db.execute(
                "SELECT usage, amount FROM calls WHERE method=? AND status='settled'", (release,)
            ):
                u = json.loads(raw)
                hit = u.get(
                    "prompt_cache_hit_tokens",
                    (u.get("prompt_tokens_details") or {}).get("cached_tokens"),
                )
                miss = u["prompt_tokens"] - hit
                output = u["completion_tokens"]
                if hit * HIT_NANOYUAN + miss * MISS_NANOYUAN + output * OUTPUT_NANOYUAN != fee:
                    raise ValueError(f"Usage and settled price differ for {release}")
                counts.update(hit=hit, miss=miss, output=output, nanoyuan=fee, calls=1)
            if counts["nanoyuan"] != sum(r[field]["nanoyuan"] for r in panel["rows"]):
                raise ValueError(f"Account and scored task list differ for {release}")
            summary[label] = dict(method=release, **counts)
    return summary


def main():
    directory = ROOT / "artifacts/osa-full25-v265"
    panel_path = directory / "results.json"
    panel = read(panel_path)
    triggers = Counter()
    change_triggers = Counter()
    choices = Counter()
    totals = Counter()
    first_rejections = Counter()
    tasks = []
    for row in panel["rows"]:
        task = row["task"]
        root = (ROOT / row["records"]["episode"]["path"]).parent
        decisions, experience, stats = products(
            root, task, "O2", row["endpoints"], {"new_tokens": row["physical"]["tokens"]}
        )
        by_key = {d["id"]: d for d in decisions}
        status_counts = Counter(d["status"] for d in decisions)
        if status_counts != Counter(row["decisions"]) or len(decisions) != len(by_key):
            raise ValueError(f"Decision records do not match the closed episode for {task}")
        choices.update(status_counts)
        triggers.update(d["event"]["type"] for d in decisions)
        boundary = read(root / "boundary.json") if experience else {}
        changes = []
        for e in experience:
            d = by_key[e["decision_key"]]
            if not e["actor"] or not e["patch"] or not d["expected"]:
                raise ValueError(f"Change lacks a bound producer, patch or product in {task}")
            activity = e["observed_worker_activity"]
            first = e["actual_first_action"]
            rejection = None
            if first and not first["ok"]:
                window_start = boundary["opportunities"] - len(boundary["outcomes"]) + 1
                outcome = boundary["outcomes"][first["opportunity"] - window_start]
                if (
                    outcome["worker_id"] != e["actor"]
                    or outcome["decision"]["action"] != first["tool"]
                ):
                    raise ValueError(f"First action does not match its work opportunity in {task}")
                error = outcome["response"]["error"]
                rejection = dict(
                    code=error["rejection"]["code"], command=outcome["response"]["command_id"]
                )
                if first["tool"] == "read_file":
                    rejection["supplied_patch_id"] = outcome["decision"]["arguments"].get(
                        "patch_id"
                    )
                first_rejections[rejection["code"]] += 1
            change_triggers[d["event"]["type"]] += 1
            changes.append(
                dict(
                    decision=e["decision_key"],
                    opportunity=d["opportunity"],
                    trigger=d["event"]["type"],
                    product_kind=d["expected"]["kind"],
                    producer=e["actor"],
                    receiver=d["expected"].get("receiver"),
                    planned_first_tool=d["expected"].get("first_tool"),
                    first_action=first,
                    first_rejection=rejection,
                    first_tool_matched=d["first_matched"],
                    window_end=activity["window_end"],
                    accepted_tools=activity["accepted_tools"],
                    messages_to_receiver=activity["sends_to_intended_recipient"],
                    product_receipt=e["product_receipt"],
                )
            )
        if (
            len(changes) != stats["activated_with_expected"]
            or len(changes) != status_counts["CHANGE"]
        ):
            raise ValueError(f"Incomplete change journal for {task}")
        counts = dict(
            changes=len(changes),
            producer_acted=sum(bool(c["first_action"]) for c in changes),
            producer_had_accepted_action=sum(bool(c["accepted_tools"]) for c in changes),
            first_tool_matched=sum(c["first_tool_matched"] for c in changes),
            first_tool_matched_and_accepted=sum(
                bool(c["first_tool_matched"] and c["first_action"]["ok"]) for c in changes
            ),
            messaged_intended_receiver=sum(bool(c["messages_to_receiver"]) for c in changes),
            formed=stats["product_formed"],
            adopted=stats["documented_adoptions"],
            validated=stats["contract_validated"],
            controller_abstentions=sum(d["controller_abstention"] for d in decisions),
        )
        totals.update(counts)
        tasks.append(
            dict(task=task, episode=str(root.relative_to(ROOT)), counts=counts, changes=changes)
        )

    if totals["changes"] != panel["policy"]["decisions"]["CHANGE"]:
        raise ValueError("Panel and per-task change counts disagree")
    save(
        directory / "organization-audit.json",
        dict(
            source=panel_path.name,
            source_sha256=sha256(panel_path.read_bytes()).hexdigest(),
            method="report_react_v264.products; actor actions until the next activated change or the episode boundary. Product receipts use the existing order-specific formation, adoption and verification contracts.",
            scope="Retrospective read-only audit of the 25 existing episodes. No new generations or scores.",
            decisions=choices,
            decision_triggers=triggers,
            activated_triggers=change_triggers,
            first_rejections=first_rejections,
            settled_pricing_inputs=cost_breakdown(panel),
            counts=totals,
            tasks=tasks,
        ),
    )
    print(dict(totals))


if __name__ == "__main__":
    main()
