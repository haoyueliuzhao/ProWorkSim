"""Read live r7 model receipts and order transitions; preserve the separate user-stopped r6 run."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import time

from audit_live_v333r4 import ROOT, load, task, WORK as PREVIOUS

ART = ROOT / "artifacts/local-v333r5"
WORK = ROOT / "runs/local-v333r5"
GEN = WORK / "generation"


def write(path, data):
    with path.open("x") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


def stopped():
    gen = PREVIOUS / "generation"
    pause = gen / "PAUSE"
    rows = []
    for d in sorted((gen / "Q-D").iterdir()):
        status = load(d / "generation-status.json")
        calls = load(d / "local-calls.json")
        cleanup = load(d / "episode/actor/cleanup.json")
        end = load(d / "endpoints.json", {})
        tokens = sum(c["total_tokens"] for c in calls)
        assert cleanup["owned_actor_removed"] and not cleanup["transport_errors"]
        assert tokens + status["inherited_tokens"] == status["logical_tokens"]
        if status["status"] == "technical_unknown":
            with (d / "episode/runtime/experience.jsonl").open() as log:
                assert any("user_pause_before_local_dispatch" in line for line in log)
            assert not end
            state = "user_stopped"
        else:
            assert status["status"] == "closed"
            if end["code"]["status"] == "empty_candidate":
                assert end["code"]["resolved"] is False and not (d / "locked.patch").read_bytes()
            else:
                assert end["code"]["status"] == "official_report"
            state = "graded"
        rows.append(
            dict(
                task=d.name,
                state=state,
                original_status=status["status"],
                endpoint=end.get("code", {}).get("status"),
                code=end.get("code", {}).get("resolved"),
                delivery=end.get("delivery", {}).get("resolved"),
                actor_removed=cleanup["owned_actor_removed"],
                calls=len(calls),
                physical_tokens=tokens,
                team_tokens=status["logical_tokens"],
            )
        )
    logs = list(PREVIOUS.glob("runtime-Q-*/service.log"))
    assert (
        len(rows) == 8
        and len(logs) == 4
        and all("Application shutdown complete" in p.read_text(errors="replace") for p in logs)
    )
    return dict(
        pause=datetime.fromtimestamp(pause.stat().st_mtime, timezone.utc).isoformat(),
        scope="Stopped on request. Never include unfinished tasks in the scored denominator.",
        states=Counter(r["state"] for r in rows),
        services_closed=len(logs),
        physical=load(gen / "summary.json")["physical"],
        rows=rows,
    )


def inspect_request(row, worker, wire, body):
    if not worker:
        if "decision_state" in body:
            row["progress_visible"] = "repair_progress" in body["decision_state"]
        return
    if "contract" not in row:
        schemas = {t["function"]["name"]: t["function"]["parameters"] for t in wire["tools"]}
        read = schemas.get("read_file", {})
        row["contract"] = bool(read.get("not") and read["properties"]["path"].get("pattern"))
    order = body.get("decision_context", {}).get("repair_order")
    if order:
        row["orders_shown"] = row.get("orders_shown", 0) + 1
        if order.get("correction") == "pending":
            row["correction_views"] = row.get("correction_views", 0) + 1


def transitions(iid):
    records = {}
    log = GEN / "Q-D" / iid / "episode/runtime/experience.jsonl"
    if not log.exists():
        return []
    with log.open() as stream:
        for line in stream:
            if not line.endswith("\n"):
                break
            if "repair_assigned_r7" not in line[:500] and "repair_progress_r7" not in line[:500]:
                continue
            e = json.loads(line)
            if e["kind"] not in ("repair_assigned_r7", "repair_progress_r7"):
                continue
            p = e["payload"]
            key = (p["editor"], p["id"])
            rec = records.setdefault(
                key, dict(editor=p["editor"], signal=p["id"], version=p["start_version"], events=[])
            )
            status = (
                p["stage"],
                p["correction"],
                p.get("last_rejection"),
                p.get("last_test"),
                p.get("product_version"),
            )
            if rec.get("last") != status:
                rec["events"].append(
                    dict(
                        sequence=e["sequence"],
                        stage=p["stage"],
                        correction=p["correction"],
                        tool=p.get("last_action"),
                        version=p.get("product_version"),
                        test=p.get("last_test"),
                        last_rejection=p.get("last_rejection"),
                    )
                )
            rec["last"] = status
    for r in records.values():
        r.pop("last")
    return list(records.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    for name in ("stop-record", "snapshot", "watch", "final"):
        mode.add_argument("--" + name, action="store_true")
    args = parser.parse_args()
    if args.stop_record:
        data = stopped()
        write(ART.parent / "local-v333r4/user-stop.json", data)
        print(data["states"])
        return
    if args.watch:
        while not load(GEN / "summary.json"):
            time.sleep(60)
    plan = load(ART / "protocol.json")
    if not plan:
        raise SystemExit("Waiting for deployment")
    assert plan["managed_interface"] == "coding-surface-r7"
    rows = []
    for iid in plan["pilot"]:
        try:
            r = task(iid, plan, gen=GEN, inspect_request=inspect_request)
            if args.final or args.watch or r.get("orders_shown"):
                r["orders"] = transitions(iid)
        except (KeyError, ValueError, TypeError, OSError, IndexError) as exc:
            r = dict(task=iid, state="audit_error", calls=0, error=str(exc)[:300])
        rows.append(r)
    totals = dict(
        states=Counter(r["state"] for r in rows),
        calls=sum(r["calls"] for r in rows),
        contracts=sum(bool(r.get("contract")) for r in rows),
        effects=sum(bool(r.get("effect")) for r in rows),
        osa=sum(bool(r.get("progress_visible")) for r in rows),
        graded=sum(type(r.get("code")) is bool for r in rows),
        code=sum(r.get("code") is True for r in rows),
        delivery=sum(r.get("delivery") is True for r in rows),
        orders=sum(len(r.get("orders", [])) for r in rows),
        correction_views=sum(r.get("correction_views", 0) for r in rows),
    )
    data = dict(time=datetime.now(timezone.utc).isoformat(), totals=totals, rows=rows)
    if args.snapshot:
        assert totals["effects"] > 0
        write(ART / "live-start.json", data)
    if args.final or args.watch:
        assert load(GEN / "summary.json")
        write(WORK / "repair-audit.json" if args.watch else ART / "outcomes.json", data)
    print(json.dumps(totals if args.watch else data))


if __name__ == "__main__":
    main()
