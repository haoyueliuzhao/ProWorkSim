"""Replay recorded public decisions, communication schemas and signing alerts without inference."""

from collections import Counter
from pathlib import Path
import json
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jsonschema import Draft202012Validator
from audit_product_flow_v331 import ROOT, read
from proworksim import software_product_flow as flow
from proworksim import software_coding_surface as coding
from proworksim.software_coding_router import parse_warnings
from proworksim.software_organization_fit_v310 import shadow_guard


def decisions(version):
    counts = Counter()
    blocked = []
    for ep in sorted((ROOT / ("runs/local-" + version) / "generation/Q-D").glob("*/episode")):
        plan = read(ep.parent / "opening.json")["graph"]
        for path in sorted((ep / "decisions").glob("*/assessment.json")):
            menu = read(path)
            if not menu or menu[0]["phase"] != "organization":
                continue
            counts["windows"] += 1
            state = read(path.with_name("state.json"))
            work = state["organization_graph"]["work"]
            flow.bind_products(plan, work)
            removed = []
            for key in menu[0]["menu"]["available"]:
                ops = state["candidates"][key]["operations"]
                counts["choices"] += 1
                if shadow_guard(state, ops) == flow.BLOCKED:
                    removed.append(key)
            counts["removed"] += len(removed)
            counts["affected_windows"] += bool(removed)
            decision = read(path.with_name("decision.json"))
            if flow.would_block_own_input(work, decision["completed"]):
                blocked.append([ep.parent.name, decision["opportunity"]])
    return dict(counts=counts, previously_activated=blocked)


def messages(folder):
    counts = Counter()
    alerts = []
    for c in read(folder / "local-calls.json"):
        if c["role"] != "worker":
            continue
        q = folder / "episode/api" / c["request"]
        calls = read(q / "http_response.raw")["choices"][0]["message"].get("tool_calls") or []
        for entry in calls:
            f = entry["function"]
            if f["name"] != "send_message":
                continue
            args = json.loads(f["arguments"])
            counts["original"] += 1
            if args.get("recipient") == coding.OSA:
                req = args.get("organization_request") or {}
                if isinstance(req, str):
                    counts["nested_string"] += 1
                    counts["needs_clarification"] += 1
                    continue
                if not req and "body" in args:
                    counts["body_only"] += 1
                    req = dict(blocker=args["body"])
                if "task_id" in args:
                    req["task_id"] = args["task_id"]
                check = Draft202012Validator(coding.organization_tool()["parameters"])
                counts["blocker_schema_ok" if check.is_valid(req) else "needs_clarification"] += 1
            else:
                if "organization_request" in args:
                    counts["mixed_route"] += 1
                    continue
                t = next(
                    t
                    for t in read(q / "http_request.raw")["tools"]
                    if t["function"]["name"] == "send_message"
                )
                schema = coding.declarations([t])[0]["function"]["parameters"]
                counts[
                    "peer_schema_ok"
                    if Draft202012Validator(schema).is_valid(args)
                    else "needs_clarification"
                ] += 1
        if c["member"] == "member_001":
            ctx = json.loads(read(q / "http_request.raw")["messages"][-1]["content"])[
                "decision_context"
            ]
            coding.signing_alerts(ctx)
            alerts.append({k: ctx[k] for k in ("private_drafts", "unresolved_checks") if k in ctx})
    return counts, alerts[-1]


def syntax_case(folder):
    path = "sklearn/linear_model/logistic.py"
    with (
        tarfile.open(folder / "episode/actor/baseline.tar") as archive,
        TemporaryDirectory() as tmp,
    ):
        file = Path(tmp) / path
        file.parent.mkdir(parents=True)
        file.write_bytes(archive.extractfile("testbed/" + path).read())
        file.chmod(0o755)
        assert not parse_warnings({path: file.read_text()}, [path])
        subprocess.run(
            ["git", "apply", "--include=" + path, str(folder / "locked.patch")], cwd=tmp, check=True
        )
        warning = parse_warnings({path: file.read_text()}, [path])
        assert warning
        return warning


if __name__ == "__main__":
    results = {v: decisions(v) for v in ("v330r2", "v331")}
    print(results, flush=True)
    totals = Counter()
    alerts = {}
    for folder in sorted((ROOT / "runs/local-v331/generation/Q-D").glob("*__*")):
        counts, alerts[folder.name] = messages(folder)
        totals.update(counts)
        if folder.name.endswith("-14087"):
            results["syntax_replay"] = syntax_case(folder)
    assert totals["original"] == 118
    results.update(messages=dict(totals), last_signer_alerts=alerts)
    print(totals)
    (ROOT / "artifacts" / coding.VERSION / "routes.json").write_text(
        json.dumps(results, indent=2) + "\n"
    )
