"""Reconcile the full O2 panel with the old same-task endpoints and physical request accounting."""

from collections import Counter
from decimal import Decimal
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_osa_panel25_v265 as run


def concurrency(intervals):
    events = [(s, 1) for s, e in intervals if s < e] + [(e, -1) for s, e in intervals if s < e]
    active = peak = 0
    for _, delta in sorted(events):
        active += delta
        peak = max(peak, active)
    return peak


def collect_calls(episode):
    usage = Counter()
    roles = Counter()
    wires = Counter()
    returned = Counter()
    spans = []
    for directory in ("api", "osa-api"):
        for folder in (episode / directory).glob("*"):
            path = folder / "request.json"
            if not path.is_file():
                continue
            req = run.read(path)
            payload = req["payload"]
            response = folder / "response.json"
            end = response if response.exists() else folder / "error.json"
            if end.exists():
                spans.append((req["time"], end.stat().st_mtime))
            wires[
                (payload["wire"]["model"], (payload["wire"].get("thinking") or {}).get("type"))
            ] += 1
            if not response.exists():
                continue
            body = run.read(response)
            clean = run.normalize_usage(body)
            for field in ("input_tokens", "output_tokens", "total_tokens", "peak_cost_nanoyuan"):
                usage[field] += clean[field]
            usage["cache_hit_input"] += body["usage"].get(
                "prompt_cache_hit_tokens",
                (body["usage"].get("prompt_tokens_details") or {}).get("cached_tokens", 0),
            )
            usage["calls"] += 1
            role = (
                "osa"
                if directory == "osa-api"
                else payload["usage_id"] + ":" + payload["member_id"]
            )
            roles[role] += clean["total_tokens"]
            returned[body["model"]] += 1
    return dict(
        usage=usage,
        role_tokens=roles,
        wire_settings=[dict(model=k[0], thinking=k[1], calls=v) for k, v in wires.items()],
        provider_models=returned,
    ), spans


def test_details(code, task):
    for attempt in reversed(code.get("attempts", [])):
        if type(attempt.get("resolved")) is not bool or not attempt["receipt"]:
            continue
        folder = (run.ROOT / attempt["receipt"]).parent
        reports = list(folder.glob("logs/run_evaluation/*/*/*/report.json"))
        if len(reports) == 1:
            r = run.read(reports[0]).get(task, {})
            return dict(
                path=str(reports[0].relative_to(run.ROOT)),
                sha256=run.digest(reports[0]),
                tests={
                    k: dict(passed=len(v.get("success", [])), failed=v.get("failure", []))
                    for k, v in r.get("tests_status", {}).items()
                },
            )
    return None


def paired(rows, end):
    counts = Counter()
    groups = {key: [] for key in ("both", "gained", "lost", "neither", "unknown")}
    for r in rows:
        before = r["previous"][end]
        now = r["endpoints"].get(end, {}).get("resolved")
        if type(now) is not bool or type(before) is not bool:
            group = "unknown"
        else:
            group = ("both" if before else "gained") if now else ("lost" if before else "neither")
        counts[group] += 1
        groups[group].append(r["task"])
    return {k: dict(count=counts[k], tasks=v) for k, v in groups.items()}


def summarize():
    if not (run.ART / "queue-closed.json").exists():
        raise ValueError("Wait for the full queue to drain")
    plan = run.read(run.PLAN)
    historical = run.read(run.HIST)
    old = {r["instance"]: r for r in historical["rows"]}
    details = []
    spans = []
    windows = []
    remaining_errors = []
    for spec in plan["rows"]:
        task = spec["instance_id"]
        root = run.GEN / run.METHOD / task
        gp = root / "generation-status.json"
        gen = (
            run.read(gp)
            if gp.exists()
            else {"status": "technical_unknown", "error": "missing generation receipt"}
        )
        ep = run.ROOT / gen["episode"] if gen.get("episode") else root / "episode"
        scores = run.read(root / "endpoints.json") if (root / "endpoints.json").exists() else {}
        raw = run.read(ep / "result.json") if (ep / "result.json").exists() else {}
        boundary = run.read(ep / "boundary.json") if (ep / "boundary.json").exists() else {}
        records = {
            name: dict(path=str(path.relative_to(run.ROOT)), sha256=run.digest(path))
            for name, path in (
                ("episode", ep / "result.json"),
                ("candidate_lock", ep / "candidate-lock.json"),
                ("scores", root / "endpoints.json"),
            )
            if path.is_file()
        }
        calls, intervals = collect_calls(ep)
        spans.extend(intervals)
        if intervals:
            windows.append((min(x[0] for x in intervals), max(x[1] for x in intervals)))
        bills = run.usage(task)
        settled = bills.get("settled", dict(tokens=0, nanoyuan=0, calls=0))
        if (
            calls["usage"]["total_tokens"] != settled["tokens"]
            or calls["usage"]["peak_cost_nanoyuan"] != settled["nanoyuan"]
            or calls["usage"]["calls"] != settled["calls"]
        ):
            remaining_errors.append(dict(task=task, discrepancy="response_and_settlement_mismatch"))
        if gen.get("status") == "closed" and (
            gen.get("prefix_tokens") != 0 or gen.get("logical_tokens") != settled["tokens"]
        ):
            remaining_errors.append(dict(task=task, discrepancy="full_run_logical_usage_mismatch"))
        identities = [r for r in scores.values() if r.get("tree")]
        if scores and raw.get("status") == "closed":
            locked = run.read(run.checked(run.read(ep / "candidate-lock.json")))
            for name, key in (("code", "terminal_code"), ("delivery", "last_legal_delivery")):
                if name in scores:
                    h = run.read(run.checked(locked[key]))["tree_sha256"] if locked[key] else None
                    if h != scores[name]["tree"]:
                        raise ValueError("Grade endpoint differs from the frozen tree")
        decisions = raw.get("decisions", [])
        stat = Counter(v.get("status") for v in decisions)
        ops = Counter(
            o["operation"]
            for v in decisions
            if v["status"] == "CHANGE"
            for o in v.get("completed", [])
        )
        cleanup = ep / "actor/cleanup.json"
        details.append(
            dict(
                task=task,
                repo=spec["repo"],
                index=spec["index"],
                generation=gen["status"],
                attempt=gen.get("attempt"),
                generation_error=gen.get("error"),
                termination=gen.get("termination"),
                began=gen.get("started"),
                ended=gen.get("finished"),
                previous={k: old[task][k] for k in ("code", "delivery", "tokens", "nanoyuan")},
                endpoints=scores,
                records=records,
                scorer=test_details(scores.get("code", {}), task),
                genuine_trees=len({s["tree"] for s in identities}),
                physical=settled,
                usage=calls,
                requests_not_settled=bills.get("pending", {}),
                decisions=stat,
                activated_operations=ops,
                action_opportunities=boundary.get("opportunities"),
                actions=boundary.get("actions"),
                born_members=boundary.get("born_members", []),
                cash_censored=boundary.get("cash_censored"),
                member_stop_causes={
                    member: detail.get("cause") or detail.get("status")
                    for member, detail in boundary.get("terminal_details", {}).items()
                },
                cleanup=run.read(cleanup) if cleanup.exists() else {},
            )
        )
    totals = Counter()
    for row in details:
        totals.update(row["usage"]["usage"])
    compares = {k: paired(details, k) for k in ("code", "delivery")}
    tallies = {
        k: dict(
            success=sum(r["endpoints"].get(k, {}).get("resolved") is True for r in details),
            failure=sum(r["endpoints"].get(k, {}).get("resolved") is False for r in details),
            unknown=compares[k]["unknown"]["count"],
        )
        for k in compares
    }
    money = sum(r["physical"]["nanoyuan"] for r in details)
    uncertain = sum(r["requests_not_settled"].get("nanoyuan", 0) for r in details)
    assert money + uncertain <= run.CASH
    decisions = Counter()
    roles = Counter()
    terminations = Counter()
    for r in details:
        decisions.update(r["decisions"])
        roles.update(r["usage"]["role_tokens"])
        terminations[r["termination"] or "unknown"] += 1
    now = run.read(run.ART / "queue-closed.json")
    start = min((r["began"] for r in details if r["began"]), default=None)
    generation_spans = [(r["began"], r["ended"]) for r in details if r["began"] and r["ended"]]
    old_runs = [run.read(run.ROOT / r["result"]["path"]) for r in old.values()]
    old_spans = [(r["started"], r["finished"]) for r in old_runs]

    def range_minutes(ranges):
        return (max(b for _, b in ranges) - min(a for a, _ in ranges)) / 60 if ranges else None

    data = dict(
        planned=25,
        closed=sum(r["generation"] == "closed" for r in details),
        outcomes=tallies,
        paired=compares,
        correct_code_without_correct_delivery=sum(
            r["endpoints"].get("code", {}).get("resolved") is True
            and r["endpoints"].get("delivery", {}).get("resolved") is False
            for r in details
        ),
        historical=dict(
            code=historical["totals"]["code_passed"],
            delivery=historical["totals"]["delivery_passed"],
            correct_code_without_correct_delivery=historical["totals"]["correct_without_delivery"],
            calls=sum(r["calls"] for r in old.values()),
            tokens=sum(r["tokens"] for r in old.values()),
            cny=str(Decimal(sum(r["nanoyuan"] for r in old.values())) / 10**9),
            decisions=historical["organization_decisions"],
            generation_wall_minutes=range_minutes(old_spans),
            peak_generation_episodes=concurrency(old_spans),
        ),
        cost=dict(
            limit_cny="200",
            settled_cny=str(Decimal(money) / 10**9),
            unsettled_reserved_cny=str(Decimal(uncertain) / 10**9),
            available_cny=str(Decimal(run.CASH - money - uncertain) / 10**9),
            authoritative=totals,
            role_tokens=roles,
        ),
        concurrency=dict(
            configured=run.GENERATION,
            warming_limit=run.STARTUPS,
            grader_limit=run.GRADERS,
            queue_peaks=now["peaks"],
            peak_between_first_and_last_api_requests=concurrency(windows),
            peak_overlapping_physical_request_intervals=concurrency(spans),
            peak_generation_episodes=concurrency(generation_spans),
            generation_wall_minutes=range_minutes(generation_spans),
            queue_wall_minutes=(now["time"] - start) / 60 if start else None,
        ),
        policy=dict(
            decisions=decisions,
            tasks_with_decisions=sum(bool(r["decisions"]) for r in details),
            tasks_with_repeat_decisions=sum(sum(r["decisions"].values()) > 1 for r in details),
            tasks_with_change=sum(bool(r["decisions"].get("CHANGE")) for r in details),
            tasks_with_added_worker=sum(len(r["born_members"]) > 2 for r in details),
        ),
        terminations=terminations,
        billing_checks=remaining_errors,
        actor_environments_removed=sum(
            r["cleanup"].get("owned_actor_removed") is True for r in details
        ),
        rows=details,
    )
    run.save(run.ART / "results.json", data)
    return data


if __name__ == "__main__":
    data = summarize()
    print(data["outcomes"], data["cost"]["settled_cny"], data["concurrency"], flush=True)
