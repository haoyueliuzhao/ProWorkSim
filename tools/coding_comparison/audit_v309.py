"""Offline v309 channel checks, locked-version evidence, counterfactual bounds and costs."""

from collections import Counter, defaultdict
import fcntl
from hashlib import sha256
import json
import sqlite3
import sys
from report_v303 import ROOT, read, summarize
from audit_v308 import stream

NAME = "osa-factorial-v309"
DEST = ROOT / "artifacts" / NAME
GEN = ROOT / "runs/coding-baselines-25-20261130/generation" / NAME
P = read(DEST / "protocol.json")
REV = NAME + "-r1"
FIX = DEST.with_name(REV)
RGEN = GEN.with_name(REV)
DELIVERY = NAME + "-r2"
BINDING = {"A": NAME, "B": DELIVERY, "C": REV, "D": DELIVERY}
WEIGHTS = {
    "B-A": [-1, 1, 0, 0],
    "D-C": [0, 0, -1, 1],
    "C-A": [-1, 0, 1, 0],
    "D-B": [0, -1, 0, 1],
    "guidance": [-0.5, 0.5, -0.5, 0.5],
    "organization": [-0.5, -0.5, 0.5, 0.5],
    "interaction": [1, -1, -1, 1],
}


def digest(x):
    return sha256(json.dumps(x, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def bounds(values, weights):
    known = sum(w * v for v, w in zip(values, weights, strict=True) if v is not None)
    unknown = [w for v, w in zip(values, weights, strict=True) if v is None]
    return [known + sum(min(0, w) for w in unknown), known + sum(max(0, w) for w in unknown)]


def effects(rows):
    if len(rows) != len(P["pilot"]) * 4:
        raise ValueError("Wrong panel")
    by_id = {(r["task"], r["arm"]): r for r in rows}
    result = {}
    for outcome in ["code", "delivery"]:
        table = {}
        for key, weights in WEIGHTS.items():
            paired = [bounds([by_id[i, a][outcome] for a in "ABCD"], weights) for i in P["pilot"]]
            table[key] = dict(
                bounds=[sum(k) / len(paired) for k in zip(*paired)],
                complete_tasks=sum(lo == hi for lo, hi in paired),
                by_task=dict(zip(P["pilot"], paired)),
            )
        result[outcome] = table
    return result


def evidence(ep, locked):
    final = locked.get("code", {}).get("source_reference")
    records = [
        x for x in stream(ep / "verification.jsonl") if final and x["summary"]["source"] == final
    ]
    if not records:
        return dict(source=final, status="no_matching_snapshot")
    return dict(status="exact_source", **records[-1])


def profile(row, ledger):
    arm, iid = row["arm"], row["task"]
    root = ROOT / row["source"]
    ep = root / "episode"
    allowed = P["factors"][arm]
    totals = defaultdict(Counter)
    notes = {}
    first = {}
    flags = []
    planner = []
    cost = set()
    signer_views = []
    locked = read(root / "endpoints.json")
    actual = read(ep / "opening-contract.json")
    if actual and actual["plan"] != P["graphs"][iid]:
        flags.append("opening mismatch")
    for folder in ["api", "osa-api"]:
        for path in (ep / folder).glob("*/request.json"):
            q = read(path)
            rec = ledger.get(q["physical_id"])
            if not rec or rec["status"] != "settled":
                continue
            if (
                rec["arm"] != root.parents[1].name + "-" + arm
                or rec["task"] != iid
                or rec["id"] in cost
            ):
                raise ValueError("Unbound request")
            cost.add(rec["id"])
            data = q["payload"]
            wire = data["wire"]
            if folder == "osa-api":
                names = [x["function"]["name"] for x in wire["tools"]]
                if names != ["activate_organization"]:
                    flags.append("unregistered tool")
                phase = data["request_id"].rsplit(":", 1)[-1]
                part = phase.removesuffix("_repair")
                if not allowed.get(part) or wire["messages"][0]["content"] != P["instructions"].get(
                    part
                ):
                    flags.append("strategy channel mismatch")
                keys = set(wire["tools"][0]["function"]["parameters"]["properties"])
                expected = {
                    "organization": {"choice", "review", "gap", "audit_reason"},
                    "guidance": {"recipient", "suggestion"},
                }
                if keys != expected.get(part):
                    flags.append("mixed decision schema")
                planner.append(phase)
            elif not wire.get("tools"):
                part = "summary"
            else:
                part = data["member_id"]
                system = wire["messages"][0]["content"]
                if not all(
                    v in system
                    for v in (
                        P["instructions"]["common"],
                        P["instructions"]["worker"],
                        "Active duties for " + part,
                    )
                ):
                    flags.append("role prompt mismatch")
                text = wire["messages"][-1]["content"]
                if not text.startswith(P["instructions"]["view"] + "\n"):
                    flags.append("missing evidence view")
                card = json.loads(text.split("\n", 1)[1])
                view = card["public_behavior_summary"]
                if view["public_scope"] != P["public_behaviors"][iid]:
                    flags.append("different scope")
                if part == "member_001":
                    signer_views.append((q["time"], view.get("source")))
                if part not in first or q["time"] < first[part]["time"]:
                    first[part] = dict(
                        time=q["time"],
                        tools=digest(wire["tools"]),
                        role=digest(system),
                        request=str(path.relative_to(ROOT)),
                    )
                if note := card.get("optional_technical_guidance"):
                    if not allowed["guidance"]:
                        flags.append("guidance leakage")
                    notes[note["decision"]] = dict(recipient=part, hash=digest(note["suggestion"]))
            u = json.loads(rec["usage"])
            totals[part].update(
                requests=1,
                tokens=rec["tokens"],
                input=u["prompt_tokens"],
                output=u["completion_tokens"],
                cached=u["prompt_cache_hit_tokens"],
                nanoyuan=rec["amount"],
            )
    if row["status"] == "closed" and sum(v["tokens"] for v in totals.values()) != row["new_tokens"]:
        flags.append("unmatched ledger")
    decisions = []
    for file in sorted((ep / "decisions").glob("*/decision.json")):
        z = read(file)
        key = read(file.parent / "state.json")["decision_key"]
        reply = read(file.parent / "assessment.json") or []
        sent = next(
            (
                x["reply"]
                for x in reply
                if x.get("reply")
                and x["phase"].startswith("guidance")
                and x["reply"].get("recipient") != "NONE"
            ),
            None,
        )
        got = notes.pop(key, None)
        if got and (
            not sent or got != {"recipient": sent["recipient"], "hash": digest(sent["suggestion"])}
        ):
            flags.append("wrong guidance recipient or content")
        active = z["status"] == "CHANGE" and z.get("version_after") != z.get("version_before")
        if not allowed["organization"] and (active or z.get("completed")):
            flags.append("unexpected activation")
        decisions.append(
            dict(
                step=z["opportunity"],
                decision=key,
                organization=z["status"] if allowed["organization"] else "disabled",
                applied=active,
                proposed_change=any(
                    o["phase"].startswith("organization")
                    and o.get("reply", {}).get("choice") not in (None, "KEEP", "ABSTAIN")
                    for o in reply
                ),
                error=z.get("error"),
                ops=z.get("completed", []),
                guidance=bool(sent),
                presented=bool(got),
                source=z.get("disposition_source"),
                tokens=z["tokens"],
            )
        )
    if notes and row["status"] == "closed":
        flags.append("advice without a decision")
    if row["status"] != "closed":
        row.update(
            diagnostic_only=dict(code=row["code"], delivery=row["delivery"]),
            code=None,
            delivery=None,
        )
    version = evidence(ep, locked)
    return dict(
        first=first,
        by_part=totals,
        strategist_requests=Counter(planner),
        decisions=decisions,
        coverage=version,
        last_signer_view_on_final=bool(
            signer_views
            and max(signer_views, key=lambda v: v[0])[1] == version.get("source")
            and version.get("source")
        ),
        flags=sorted(set(flags)),
        semantic_review="pending; never infer adoption or novelty from presentation",
    )


def main(mode):
    if mode == "after-queue":
        with (ROOT / P["ledger"]).with_name("queue.lock").open("r") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            if not (DEST / "queue.json").is_file():
                raise ValueError("queue has not closed")
        with (RGEN / "queue.lock").open("r") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            if not (FIX / "queue.json").is_file():
                raise ValueError("revision in progress")
        with (GEN.with_name(DELIVERY) / "queue.lock").open("r") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            if not (DEST.with_name(DELIVERY) / "queue.json").is_file():
                raise ValueError("delivery revision still running")
    d = summarize(NAME, "factorial")
    v = summarize(REV, "adapter")
    w = summarize(DELIVERY, "delivery")
    all_rows = [
        dict(r, version=name)
        for name, batch in [(NAME, d), (REV, v), (DELIVERY, w)]
        for r in batch["rows"]
    ]
    d["queue"] = {"base": d["queue"], "adapter": v["queue"], "delivery": w["queue"]}
    d["excluded_setup"] = [
        {
            k: r[k]
            for k in (
                "task",
                "arm",
                "calls",
                "new_tokens",
                "nanoyuan",
                "source",
                "status",
                "version",
            )
        }
        for r in all_rows
        if r["version"] != BINDING[r["arm"]]
    ]
    d["rows"] = [r for r in all_rows if r["version"] == BINDING[r["arm"]]]
    assert len(set((r["task"], r["arm"]) for r in d["rows"])) == 24
    with sqlite3.connect((ROOT / P["ledger"]).as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        ledger = {
            x["id"]: x for x in db.execute("select * from calls where arm like ?", (NAME + "-%",))
        }
    for r in d["rows"]:
        try:
            r.update(profile(r, ledger))
            if mode != "status" and r["status"] == "closed":
                from final_audit_v308 import chronology

                events = chronology(ROOT / r["source"] / "episode")
                r["timeline"] = events
                r["communication"] = dict(
                    sent=sum(t["tool"] == "send_message" for t in events),
                    matched=sum(t.get("presented") is not None for t in events),
                )
                source = r["coverage"].get("source")
                r["on_final_tests"] = [
                    x["at"] for x in events if "passed" in x and source and x["source"] == source
                ]
                if r["coverage"]["status"] == "exact_source":
                    target = ROOT / r["source"] / "locked-public-verification.json"
                    lock = read(ROOT / r["source"] / "endpoints.json")
                    target.write_text(
                        json.dumps(
                            dict(
                                tree=lock["code"]["tree"],
                                patch=lock["code"]["patch"],
                                advisory=True,
                                **r["coverage"],
                            ),
                            ensure_ascii=False,
                            indent=2,
                        )
                        + "\n"
                    )

        except (ValueError, KeyError, TypeError, OSError, IndexError) as e:
            r["audit_error"] = str(e)[:300]
            if r["status"] != "closed":
                r.update(code=None, delivery=None)
    d["channel_errors"] = [
        (r["task"], r["arm"], r.get("flags"), r.get("audit_error"))
        for r in d["rows"]
        if r.get("audit_error") or r.get("flags")
    ]
    for iid in P["pilot"]:
        for actor in ("member_001", "member_002"):
            ready = [
                r["first"][actor]
                for r in d["rows"]
                if r["task"] == iid and actor in r.get("first", {})
            ]
            if len({x["tools"] for x in ready}) > 1:
                d["channel_errors"].append([iid, actor, "different initial tool definitions"])
    d["effects"] = effects(d["rows"])
    d["complete_and_channel_checks_passed"] = not d["channel_errors"] and all(
        r["status"] == "closed" and r.get("coverage", {}).get("status") == "exact_source"
        for r in d["rows"]
    )
    d["by_arm"] = {}
    for arm in P["arms"]:
        arr = [r for r in d["rows"] if r["arm"] == arm]
        decisions = [x for r in arr for x in r.get("decisions", [])]
        fees = sum(r["nanoyuan"] for r in arr)
        passes = sum(r["delivery"] is True for r in arr)
        d["by_arm"][arm] = dict(
            planned=len(arr),
            closed=sum(r["status"] == "closed" for r in arr),
            code=sum(r["code"] is True for r in arr),
            delivery=passes,
            unresolved_slots=sum(r["delivery"] is None for r in arr),
            technical_unknown=sum(r["status"] == "technical_unknown" for r in arr),
            new_tokens=sum(r["new_tokens"] for r in arr),
            cash=fees / 1e9,
            average_tokens_per_planned_slot=sum(r["new_tokens"] for r in arr) / len(arr),
            average_tokens_closed=(
                sum(r["new_tokens"] for r in arr if r["status"] == "closed")
                / sum(r["status"] == "closed" for r in arr)
            )
            if any(r["status"] == "closed" for r in arr)
            else None,
            confirmed_version_links=sum(
                r.get("coverage", {}).get("status") == "exact_source" for r in arr
            ),
            changes_proposed=sum(z["proposed_change"] for z in decisions),
            cash_per_observed_success=fees / 1e9 / passes if passes else None,
            guide_proposed=sum(x["guidance"] for x in decisions),
            guide_presented=sum(x["presented"] for x in decisions),
            graph_changed=sum(x["applied"] for x in decisions),
        )
    d["batch_settled_nanoyuan"] = sum(
        x["amount"] for x in ledger.values() if x["status"] == "settled"
    )
    d["excluded_setup_nanoyuan"] = sum(x["nanoyuan"] for x in d["excluded_setup"])
    d["analysis_nanoyuan"] = sum(x["nanoyuan"] for x in d["rows"])
    terminal = all(d["queue"].values())
    if terminal:
        assert d["analysis_nanoyuan"] + d["excluded_setup_nanoyuan"] == d["batch_settled_nanoyuan"]
    target = DEST if terminal and mode != "status" else GEN
    (target / "audit.json").write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n")
    print(d["by_arm"], d["channel_errors"])


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "status")
