"""Join the frozen historical selection to the actual first/recovery candidates and public traces."""

from collections import Counter
from hashlib import sha256
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "artifacts"
GEN = ROOT / "runs/coding-baselines-25-20261130/generation"
CURRENT = "osa-original25-online-v299"
RECOVERY = CURRENT + "-observer-r1"
HISTORY = ART / "coding-baselines-25-20261130/osa-through-v271-comparison.json"
FOLDERS = {
    "v265": "osa-full25-v265",
    "v268": "osa-gap3-v268",
    "v269": "osa-gap2-v269",
    "v270": "osa-seaborn-v270",
    "v271": "osa-remaining9-v271",
}


def read(path):
    return json.loads(path.read_bytes())


def ref(path):
    return str(path.relative_to(ROOT))


def evidence(folder, task):
    ep_file = folder / "endpoints.json"
    ep = read(ep_file)
    patch = folder / "locked.patch"
    code = ep["code"]
    data = dict(
        endpoints=ref(ep_file),
        source=code.get("source_reference"),
        empty=code.get("empty"),
        grade={k: ep[k]["resolved"] for k in ("code", "delivery")},
    )
    if patch.is_file():
        data.update(
            patch=ref(patch),
            sha256=sha256(patch.read_bytes()).hexdigest(),
            changed_files=[s[6:] for s in patch.read_text().splitlines() if s.startswith("+++ b/")],
        )
    attempt = code.get("receipt") or next(
        (
            a.get("receipt")
            for a in reversed(code.get("attempts", []))
            if isinstance(a, dict) and a.get("resolved") == code["resolved"]
        ),
        None,
    )
    if attempt:
        (report,) = (ROOT / attempt).parent.glob("logs/**/report.json")
        raw = read(report)[task]
        assert raw["resolved"] == code["resolved"]
        data.update(report=ref(report), output=ref(report.with_name("test_output.txt")))
        return data, raw.get("tests_status", {})
    return data, {}


def trace(folder, source):
    path = folder / "episode/runtime/experience.jsonl"
    public = []
    edits = {}
    integration = []
    closing = []
    for line in path.open():
        if '"tool_call"' not in line:
            continue
        entry = json.loads(line)
        if entry["kind"] != "tool_call":
            continue
        q = entry["payload"]
        tool = q["action"]
        resp = q["response"]
        result = resp.get("result") or {}
        if not isinstance(result, dict):
            result = {}
        args = q.get("arguments") or {}
        step = int(q["opportunity_id"].rsplit("-", 1)[1])
        if (
            tool in ("run_tests", "run_patch_review_tests")
            and resp.get("ok")
            and result.get("source_reference") == source
            and result.get("executed", result.get("command_executed")) is True
        ):
            public.append(
                dict(
                    step=step,
                    actor=entry["worker_id"],
                    passed=result.get("passed"),
                    selection=args.get("selection"),
                )
            )
        if tool in (
            "create_file",
            "replace_file",
            "write_file",
            "delete_file",
            "rename_file",
        ) and resp.get("ok"):
            edits.setdefault(entry["worker_id"], set()).add(
                args.get("path") or args.get("old_path") or ""
            )
        if tool == "integrate_patch":
            integration.append(
                dict(
                    step=step,
                    ok=resp.get("ok"),
                    patch=args.get("patch_id"),
                    conflicts=result.get("conflicts"),
                )
            )
        if tool in ("complete_work", "submit_integration", "complete_evidence"):
            error = resp.get("error") or {}
            closing.append(
                dict(
                    step=step,
                    actor=entry["worker_id"],
                    tool=tool,
                    ok=resp.get("ok"),
                    submitted=result.get("submitted"),
                    delivery_id=result.get("delivery_id"),
                    error=error.get("message") if isinstance(error, dict) else str(error),
                )
            )
    return dict(
        log=ref(path),
        public_on_final=public,
        edited_paths={k: sorted(v) for k, v in edits.items()},
        integrations=integration,
        closing=closing[-4:],
    )


def main():
    h = read(HISTORY)
    old = {r["task"]: r for r in h["rows"]}
    new = read(ART / RECOVERY / "results.json")["final"]
    registered = {r["instance_id"]: r for r in read(ART / CURRENT / "protocol.json")["rows"]}
    assert len(new) == len(old) == 25 and {x["task"] for x in new} == set(old) == set(registered)
    rows = []
    for x in new:
        t = x["task"]
        previous = old[t]
        last = previous["osa_attempts"][-1]
        assert (
            last["batch"] == previous["osa_last"]
            and registered[t]["base_commit"] == previous["base_commit"]
        )
        (old_ep,) = (GEN / FOLDERS[last["batch"]]).glob("*/" + t + "/endpoints.json")
        hist, old_tests = evidence(old_ep.parent, t)
        assert hist["grade"] == {k: last[k] for k in ("code", "delivery")}
        row = dict(
            task=t,
            historical_batch=last["batch"],
            historical=hist,
            v265={k: previous["osa_attempts"][0][k] for k in ("code", "delivery")},
            v297=x["prior"],
            current=x["current"],
            source=x["source"],
            termination=x["termination"],
        )
        folder = GEN / (CURRENT if x["source"] == "first_attempt" else RECOVERY) / "OE" / t
        if x["current"]["code"] is not None:
            actual, tests = evidence(folder, t)
            assert actual["grade"] == x["current"]
            row["selected"] = actual
            row["failures"] = {k: v["failure"] for k, v in tests.items() if v.get("failure")}
            row["current_failures_previously_passed"] = {
                k: sorted(set(v) & set(old_tests.get(k, {}).get("success", [])))
                for k, v in row["failures"].items()
            }
            if not x["current"]["delivery"]:
                row["trace"] = trace(folder, actual["source"])
        rows.append(row)
    pairs = {
        k: dict(Counter(f"{r['historical']['grade'][k]} -> {r['current'][k]}" for r in rows))
        for k in ("code", "delivery")
    }
    green = [
        r["task"]
        for r in rows
        if r["current"]["code"] is False
        and any(t["passed"] is True for t in r["trace"]["public_on_final"])
    ]
    dest = ART / CURRENT / "historical19-audit.json"
    dest.write_text(
        json.dumps(
            dict(
                prior_source=ref(HISTORY),
                latest_source=ref(ART / RECOVERY / "results.json"),
                new_model_calls=0,
                pairs=pairs,
                green_final_failed_official=green,
                rows=rows,
            ),
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )
    print(pairs, green)


if __name__ == "__main__":
    main()
