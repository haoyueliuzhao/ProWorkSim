"""Task-paired execution and adoption audit. Outcome unknowns stay in the planned denominator."""

from collections import Counter
from pathlib import Path
import sys
import fcntl
import json

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_gain_v310_2 import GEN, DEST, CASH, PLAN, TASKS, V, ARMS, old, D
import audit_adaptive_v309 as ref
import audit_effects_v310 as effects
import audit_live_fit_v310 as live
import audit_reassess_v310_1 as gate


def enrich(row, records):
    ep = GEN / row["arm"] / row["task"] / "episode"
    row["products"] = effects.products(row)
    row["cleanup"] = ref.read(ep / "actor/cleanup.json")
    end = ref.read(ep.parent / "endpoints.json")
    row["scoring"] = {
        k: {key: v.get(key) for key in ("patch", "status", "empty", "receipt")}
        for k, v in end.items()
        if isinstance(v, dict)
    }
    row["peer_tests"] = [
        e["at"]
        for e in row["timeline"]
        if e["tool"] in ("run_tests", "run_patch_review_tests") and e["who"] != "member_001"
    ]
    row["peer_patches_in_delivery"] = row["products"]["adopted"]
    if row["arm"] != D:
        return
    windows = old.bind(effects.inspect, guarded_menu=live.replay)
    row["gate"] = gate.verify(ep, row)
    cards = live.requests(ep)
    seen = windows(row)
    for w in seen:
        if "check" not in w:
            continue
        t = w["step"]
        d = old.read(ep / "decisions" / f"{t:04}" / "decision.json")
        info = w["check"]
        target = next(b for b in d["verification_targets"] if b["task"] == info["task"])
        info["presented"] = (
            cards[target["task"], target["reviewer"], target["target"], "assigned"] > 0
        )
        info["review_test"] = [
            e["at"]
            for e in row["timeline"]
            if e["tool"] == "run_patch_review_tests"
            and e["at"] > t
            and e["who"] == info["reviewer"]
            and e.get("source") == info["target"]
        ]
        info["verified_on_target"] = bool(
            info["review_test"] or info["matches_by_content"] or info["exact"]
        )
    row["records"] = seen
    records.extend(seen)


def audit():
    p = old.read(PLAN)
    inspect = old.bind(ref.inspect_branch, DEST=DEST, P=p)
    data = old.bind(ref.audit, V=V, P=p, GEN=GEN, DEST=DEST, inspect_branch=inspect)(True)
    records = []
    for row in data["rows"]:
        if row["status"] != "closed" or row["flags"]:
            continue
        try:
            enrich(row, records)
        except Exception as exc:
            data["errors"].append((row["task"], row["arm"], str(exc)[:250]))
    for arm in ARMS:
        group = [r for r in data["rows"] if r["arm"] == arm and "products" in r]
        data["by_arm"][arm]["evidence"] = dict(
            audited=len(group),
            peer_test_tasks=sum(bool(x.get("peer_tests")) for x in group),
            messages=sum(r["sent"] for r in group),
            presented=sum(r["matched"] for r in group),
            repeated_checks=sum(r["same_actor_source_selection_repeats"] for r in group),
            included_peer_patch_tasks=sum(bool(r["products"]["adopted"]) for r in group),
            physical_strategy_calls=sum(r["by_part"].get("OSA", {}).get("calls", 0) for r in group),
            physical_strategy_tokens=sum(
                r["by_part"].get("OSA", {}).get("tokens", 0) for r in group
            ),
        )
    checks = [d["check"] for d in records if "check" in d]
    data["mechanism"] = effects.summarize(records)
    data["mechanism"]["verification"].update(
        presented=sum(c["presented"] for c in checks),
        including_review_test=sum(c["verified_on_target"] for c in checks),
    )
    data["gate_hits"] = {r["task"]: r["gate"]["suppressed"] for r in data["rows"] if "gate" in r}
    for group in data["paired"].values():
        group["directions"] = Counter(
            "undetermined" if low != high else {0: "tie", 1: "gain", -1: "loss"}[low]
            for low, high in group["tasks"].values()
        )
    data["opening_status"] = Counter(
        ref.read(DEST / "openings" / (t + ".json")).get("status", "unavailable") for t in TASKS
    )
    return data


if __name__ == "__main__":
    with (CASH.parent / "queue.lock").open("r") as lock:
        fcntl.flock(lock, fcntl.LOCK_SH)
        if not (DEST / "queue.json").exists():
            raise RuntimeError("Wait for queue closure")
        result = audit()
        old.save(DEST / "audit.json", result)
        print(json.dumps([result["by_arm"], result["errors"]], ensure_ascii=False))
