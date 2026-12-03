"""Offline v266 audit of paired costs, model-visible input sources and binding refusals."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from jsonschema import Draft202012Validator

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from prepare_initial_panel_v266 import ART, ROOT, read, save
from report_access_v264_1 import software_events
from report_react_v264 import CHECK, state_piece
from proworksim.software_collaboration_observation_v141 import load_official_content_counter
from proworksim.software_context_builder_v230 import identity
from proworksim.software_benchmark_deepseek_contract_v105 import normalize_usage

ARMS = ("K", "I", "D", "ID")
TOKENIZER_MANIFEST_SHA256 = "5c48a716a8042bda9c3c651405b2b347956a29dda24e9427b491f0a13b6fb5e6"
ALLOWED_EVIDENCE = {
    "test",
    "patch_fixed",
    "navigation_v221:public_check_bound",
    "navigation_v221:located",
    "organization_v141:candidate_reviewed",
}


def attributed_output(calls, actor, count, billed):
    """Count the emitted tool names and raw argument strings, including rejected calls."""
    weights = Counter()
    for call in calls:
        fn = call["function"]
        tool = fn["name"]
        arguments = fn["arguments"]
        if tool in ("send_message", "handoff_patch"):
            try:
                values = json.loads(arguments)
            except ValueError:
                values = {}
            receiver = values.get("recipient") or values.get("to_member")
            if receiver in ("member_001", "member_002") and receiver != actor:
                category = "addressed_peer_tool"
            elif receiver == "organization_strategy":
                category = "message_to_osa"
            else:
                category = "other_message_tool"
        elif tool in CHECK:
            category = "validation_tool"
        else:
            continue
        weights[category] += count(tool) + count(arguments)
    scale = max(billed, sum(weights.values()), 1)
    out = Counter({key: billed * value // scale for key, value in weights.items()})
    out["other_completion"] += billed - sum(out.values())
    return out


def refused_calls(row, ep):
    refusals = row["work"]["binding_refusals"]
    if not refusals:
        return {}
    boundary = read(ep / "boundary.json")["outcomes"]
    found = {}
    for refusal in refusals:
        out = boundary[refusal["step"] - 1]
        call = out["decision"]
        response = out["response"]
        if response["command_id"] != refusal["command"] or response["ok"]:
            raise ValueError("Binding refusal and native opportunity differ")
        found[call["model_tool_call_id"]] = dict(
            step=refusal["step"],
            command=refusal["command"],
            producer=out["worker_id"],
            tool=refusal["tool"],
            code=refusal["code"],
            native_args=call["arguments"],
        )
    return found


def reconcile_refusal(native, call, wire, request_id, physical_id):
    fn = call["function"]
    args = json.loads(fn["arguments"])
    if fn["name"] != native["tool"] or args != native["native_args"]:
        raise ValueError("The model reply and the recorded world action differ")
    schema = next(
        t["function"]["parameters"]
        for t in wire["tools"]
        if t["function"]["name"] == native["tool"]
    )
    props = schema["properties"]
    rec = {k: v for k, v in native.items() if k != "native_args"}
    rec.update(
        request=request_id,
        physical_id=physical_id,
        tool_call=call["id"],
        wire_sha256=identity(wire),
        valid_under_shown_schema=Draft202012Validator(schema).is_valid(args),
    )
    if native["code"] == "unknown_published_patch":
        parameter = props.get("patch_id")
        rec.update(
            supplied=args.get("patch_id"),
            patch_parameter=(
                "omitted"
                if parameter is None
                else "enumerated"
                if "enum" in parameter
                else "unrestricted_string"
            ),
        )
    else:
        wp = args["work_product"]
        fields = props.get("work_product", {}).get("properties", {})
        rec.update(
            task=args["task_id"],
            recipient=args["recipient"],
            order=wp["order"],
            order_in_shown_enum=wp["order"] in fields.get("order", {}).get("enum", []),
            requirement=wp["requirement"],
            requirement_enum=fields.get("requirement", {}).get("enum"),
            evidence_sequences=wp["evidence_sequences"],
        )
    return rec


def trace_evidence(ep, refusals):
    needs = [r for r in refusals if r["code"] == "unbound_product_evidence"]
    if not needs:
        return
    journal = state_piece(ep)["patch_journal"]
    events = {e["sequence"]: e for e in software_events(ep / "prepared/world/control/state.json")}
    for r in needs:
        after = journal[r["order"]]["after_sequence"]
        r["order_after_sequence"] = after
        r["cited_events"] = []
        for seq in r["evidence_sequences"]:
            e = events.get(seq, {})
            r["cited_events"].append(
                dict(
                    sequence=seq,
                    found=bool(e),
                    kind=e.get("kind"),
                    actor=e.get("actor_id"),
                    producer_matches=e.get("actor_id") == r["producer"],
                    after_assignment=seq > after,
                    accepted_event_type=e.get("kind") in ALLOWED_EVIDENCE,
                )
            )


def inspect_episode(row, count):
    ep = ROOT / row["episode"]
    generation = read(ep / "result.json")
    activations = [d for d in generation["decisions"] if d["status"] == "CHANGE"]
    operations = Counter(op["operation"] for d in activations for op in d["completed"])
    if len(activations) != len(row["change_evidence"]):
        raise ValueError("Different activation counts")
    manifests = {}
    for f in sorted((ep / "telemetry").glob("*/*/manifest.json")):
        m = read(f)
        if "request_id" in m:
            manifests[m["request_id"]] = (m["shown_wire"], m["source_estimates"], m["local_input"])
    errors = refused_calls(row, ep)
    linked = []
    roles = {}
    parts = Counter()
    outputs = Counter()
    coverage = Counter()
    for area in ("api", "osa-api"):
        for f in sorted((ep / area).glob("*/response.json")):
            req = read(f.with_name("request.json"))
            payload = req["payload"]
            wire = payload["wire"]
            rid = payload["request_id"]
            actor = payload["member_id"]
            res = read(f)
            u = normalize_usage(res)
            inp = u["input_tokens"]
            out = u["output_tokens"]
            calls = res["choices"][0]["message"].get("tool_calls") or []
            role = "osa" if area == "osa-api" else payload["usage_id"] + ":" + actor
            roles.setdefault(role, Counter()).update(
                calls=1,
                input=inp,
                output=out,
                cache_hit=u["cache_hit_tokens"],
                nanoyuan=u["peak_cost_nanoyuan"],
            )
            if area == "osa-api":
                parts["osa_prompt"] += inp
                outputs["osa_completion"] += out
                continue
            coverage["eligible_worker_or_summary_calls"] += 1
            if rid in manifests and identity(wire) == manifests[rid][0]:
                _, weights, local = manifests[rid]
                denominator = max(sum(weights.values()), local or 0, inp, 1)
                values = {k: inp * v // denominator for k, v in weights.items()}
                parts.update(values)
                parts["template_and_unassigned"] += inp - sum(values.values())
                coverage["matched_shown_wire_calls"] += 1
            else:
                parts["manifest_unavailable"] += inp
            outputs.update(attributed_output(calls, actor, count, out))
            for call in calls:
                if call["id"] in errors:
                    linked.append(
                        reconcile_refusal(
                            errors.pop(call["id"]), call, wire, rid, req["physical_id"]
                        )
                    )
    if errors:
        raise ValueError("Unlinked model tool-call IDs")
    total = sum(roles.values(), Counter())
    assert (
        total["calls"] == row["physical"]["calls"]
        and total["nanoyuan"] == row["physical"]["nanoyuan"]
    )
    assert (
        sum(parts.values()) == total["input"]
        and sum(outputs.values()) == total["output"]
        and total["input"] + total["output"] == row["physical"]["tokens"]
    )
    trace_evidence(ep, linked)
    first = {d["first"]["opportunity"]: d for d in row["change_evidence"] if d["first"]}
    for rec in linked:
        change = first.get(rec["step"])
        rec["first_after_change"] = change["key"] if change else None
        rec["first_tool_matched"] = change["matched"] if change else None
    packet = read(ART / "inputs" / (row["task"] + ".json"))
    known_files = {r["path"] for r in packet["code"]}
    leads = []
    for lead in row["work"]["possible_informal_use"]:
        references = [p.split("::", 1)[0] for p in lead["paths"]]
        leads.append(
            dict(
                **lead,
                already_in_opening_file_list=[p for p in references if p in known_files],
                already_in_issue_text=[p for p in references if p in packet["issue"]],
            )
        )
    return dict(
        task=row["task"],
        arm=row["arm"],
        roles=roles,
        input_estimate=parts,
        output_estimate=outputs,
        manifest_coverage=coverage,
        activated_operations=operations,
        informal_use_candidates=leads,
        refusals=sorted(linked, key=lambda v: v["step"]),
    )


def main():
    src = ART / "results.json"
    panel = read(src)
    manifest = ROOT / "runs/software-benchmark-v055/tokenizer-r1/manifest.json"
    count, _ = load_official_content_counter(manifest, manifest_sha256=TOKENIZER_MANIFEST_SHA256)
    audited = [inspect_episode(r, count) for r in panel["rows"]]
    per_arm = {}
    for arm in ARMS:
        group = [r for r in audited if r["arm"] == arm]
        roles = {}
        for r in group:
            for role, tallies in r["roles"].items():
                roles.setdefault(role, Counter()).update(tallies)
        per_arm[arm] = dict(
            roles=roles,
            **{
                k: sum((r[k] for r in group), Counter())
                for k in (
                    "input_estimate",
                    "output_estimate",
                    "manifest_coverage",
                    "activated_operations",
                )
            },
        )
    tasks = {}
    opening_operations = Counter()
    for task in panel["paired"]:
        rows = {r["arm"]: r for r in panel["rows"] if r["task"] == task}
        logical = {a: r["logical_tokens"] for a, r in rows.items()}
        bound = read(ART / "bound-plans" / (task + ".json"))["planned"]
        opening_operations.update(op["operation"] for op in bound["operations"])
        tasks[task] = dict(
            logical_tokens=logical,
            token_differences={
                f"{a}-{b}": logical[a] - logical[b]
                for a, b in [("I", "K"), ("D", "K"), ("ID", "I"), ("ID", "D")]
            },
            endpoints={a: r["endpoints"] for a, r in rows.items()},
        )
        if all(r["endpoints"]["code"] is False for r in rows.values()):
            tasks[task]["failure_evidence"] = {a: failure_evidence(r) for a, r in rows.items()}
    output = dict(
        source=dict(path=str(src.relative_to(ROOT)), sha256=sha256(src.read_bytes()).hexdigest()),
        method=dict(
            billing="Exact provider usage reconciled to the existing account for each task/arm. Logical planning debit stays separate.",
            input="Use the request-specific v232 field estimates only when the shown payload hash equals the dispatched payload. Scale each field by billed input divided by max(billed input, local encoding, sum of segmented fields). Keep the remainder explicit. Repeated inputs and cache hits count once per request.",
            output="For identified peer send/handoff, messages to OSA and validation tools, count the emitted tool name and raw arguments with the pinned local content tokenizer. Bound their sum by billed output. Ordinary prose, template overhead and other actions remain unassigned to those purposes. These are estimates of visible content, not a causal decomposition.",
            refusals="Join native action, model tool-call ID, provider response and the exact exposed schema. For evidence refusals compare cited original events with the assigned producer and order time.",
            tokenizer_manifest_sha256=TOKENIZER_MANIFEST_SHA256,
        ),
        arms=per_arm,
        unique_scored_opening_operations=opening_operations,
        paired_tasks=tasks,
        episodes=audited,
    )
    save(ART / "detailed-audit.json", output)
    print(
        "Audited",
        len(audited),
        "episodes and",
        sum(len(r["refusals"]) for r in audited),
        "recorded binding refusals.",
    )


def failure_evidence(row):
    scorer = row["scorer"]
    path = (ROOT / scorer["path"]).with_name("test_output.txt")
    raw = path.read_bytes()
    decoded = re.sub(r"\x1b\[[0-9;]*m", "", raw.decode(errors="replace"))
    assertions = {}
    for node in scorer["tests"]["FAIL_TO_PASS"]["failed"]:
        name = node.rsplit("::", 1)[-1].split("[", 1)[0]
        start = decoded.rfind("def " + name + "(")
        if start >= 0:
            block = decoded[start:].split("\n\n\n", 1)[0].splitlines()[:70]
            assertions[node] = next(
                (line.lstrip("> ").strip() for line in block if line.startswith(">")), None
            )
    return dict(
        path=str(path.relative_to(ROOT)),
        sha256=sha256(raw).hexdigest(),
        target_assertions=assertions,
    )


if __name__ == "__main__":
    main()
