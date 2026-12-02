"""Audit archived OSA worker interfaces, refusals and fixed-input schema cost on CPU."""

from collections import Counter, defaultdict
from functools import cache
from hashlib import sha256
import json
from pathlib import Path

from proworksim.software_benchmark_deepseek_tokenizer_v055 import OfficialDeepSeekCounter
from proworksim.software_graph_controller_v228 import ORGANIZING

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "artifacts"
RUN = ROOT / "runs/coding-baselines-25-20261130/generation"
DEST = ART / "osa-workflow-constraints-audit/metrics.json"
# FairWorld permits this maintenance operation in a required, vacant review slot.
UNAVAILABLE = ORGANIZING - {"assign_verification"}
STATUS_VIEWS = {
    "work_readiness",
    "dynamic_status",
    "org_status",
    "delivery_status",
    "delivery_checklist",
    "delivery_readiness",
}
OLD_CHOICE = "member_001 must call select_arrangement"
CURRENT_REVIEW = "Independent review is optional for ordinary single-author contributions"
OLD_PREFIX = "First split the original public requirements into 2 meaningful"
EDGE = "dynamic_collaboration_required"
AUTHORITY = "graph_authority"
USAGE_FIELDS = (
    "input_tokens",
    "output_tokens",
    "cache_hit_tokens",
    "total_tokens",
    "peak_cost_nanoyuan",
)


def read(path):
    return json.loads(path.read_bytes())


@cache
def tokenizer():
    manifest = ROOT / "runs/software-benchmark-v055/tokenizer-r1/manifest.json"
    return OfficialDeepSeekCounter(
        manifest, manifest_sha256=sha256(manifest.read_bytes()).hexdigest()
    )


def account(total, usage):
    total["requests"] += 1
    total.update({key: usage[key] for key in USAGE_FIELDS})


def inspect_episode(ep, recent):
    body = (ep / "boundary.json").read_bytes()
    boundary = json.loads(body)
    offset = boundary["opportunities"] - len(boundary["outcomes"])
    world, ok, failures = Counter(), Counter(), Counter()
    rejected = defaultdict(Counter)
    denied_actions = {}
    examples = []
    statuses = Counter()
    for step, event in enumerate(boundary["outcomes"], offset + 1):
        statuses[event["status"]] += 1
        decision = event.get("decision") or {}
        tool = decision.get("action")
        if not tool:
            continue
        world[tool] += 1
        reply = event["response"]
        if reply["ok"]:
            ok[tool] += 1
            continue
        error = reply.get("error") or {}
        reason = (error.get("rejection") or {}).get("code") or error.get("type") or "other"
        rejected[tool][reason] += 1
        failures[reason] += 1
        if reason in (EDGE, AUTHORITY):
            denied_actions[decision["model_tool_call_id"]] = (tool, reason)
        current_example = recent and (
            tool in {"record_public_check", "open_patch_review", "create_file"}
            or reason == AUTHORITY
        )
        historical_example = ep.parent.name == "astropy__astropy-13977" and step in (
            10,
            14,
            72,
            74,
            76,
        )
        if current_example or historical_example:
            args = decision["arguments"]
            examples.append(
                dict(
                    step=step,
                    member=event["worker_id"],
                    tool=tool,
                    reason=reason,
                    detail=error.get("message"),
                    arguments={
                        k: args[k]
                        for k in (
                            "task_id",
                            "peer",
                            "recipient",
                            "to_member",
                            "patch_id",
                            "check_path",
                            "test_sequence",
                        )
                        if k in args
                    },
                )
            )
    offers, chosen, ddl, flags = Counter(), Counter(), Counter(), Counter()
    groups, matched = defaultdict(Counter), defaultdict(Counter)
    local = Counter()
    linked_calls = set()
    osa_required = Counter()
    for folder in ("api", "osa-api"):
        for receipt in sorted((ep / folder).glob("*/usage.json")):
            path = receipt.parent
            usage = read(receipt)
            if folder == "osa-api":
                account(groups["osa"], usage)
                if recent:
                    w = read(path / "http_request.raw")
                    schema = w["tools"][0]["function"]["parameters"]
                    plan = schema["properties"]["work_plan"]
                    if "work_plan" in schema["required"] and "primary_check" in plan["required"]:
                        osa_required["primary_check"] += 1
                    if (
                        "outcome_actions" in plan["required"]
                        and len(plan["properties"]["outcome_actions"]["required"]) == 5
                    ):
                        osa_required["five_contingencies"] += 1
                continue
            wire = read(path / "http_request.raw")
            tools = wire.get("tools") or []
            if not tools:
                kind = read(path / "request.json")["payload"]["usage_id"]
                account(groups["worker_no_tools/" + kind], usage)
                continue
            account(groups["worker_action"], usage)
            names = [t["function"]["name"] for t in tools]
            offers.update(names)
            ddl[
                sha256(
                    json.dumps(tools, ensure_ascii=False, separators=(",", ":")).encode()
                ).hexdigest()
            ] += 1
            messages = [
                m["content"]
                for m in wire["messages"]
                if m["role"] in {"system", "user"} and isinstance(m.get("content"), str)
            ]
            old = any(OLD_CHOICE in m for m in messages)
            new = any(CURRENT_REVIEW in m for m in messages)
            flags["legacy_choice_in_messages"] += old
            flags["current_review_in_messages"] += new
            flags["both_in_same_request"] += old and new
            flags["prescribed_two_packages_in_messages"] += any(OLD_PREFIX in m for m in messages)
            flags["single_call_in_system"] += (
                "Choose exactly ONE function call" in wire["messages"][0]["content"]
            )
            response = read(path / "http_response.raw")
            linked = set()
            for call in response["choices"][0]["message"].get("tool_calls") or []:
                name = call["function"]["name"]
                chosen[name] += 1
                cid = call.get("id")
                if cid in denied_actions:
                    assert name == denied_actions[cid][0] and cid not in linked_calls
                    linked_calls.add(cid)
                    linked.add(denied_actions[cid][1])
            for reason in linked:
                account(matched[reason], usage)
            if recent:
                assert UNAVAILABLE <= set(names)
                short = {
                    **wire,
                    "tools": [t for t in tools if t["function"]["name"] not in UNAVAILABLE],
                }
                full_n = tokenizer().measure(wire)["local_encoded_prompt_tokens"]
                reduced_n = tokenizer().measure(short)["local_encoded_prompt_tokens"]
                local.update(requests=1, baseline=full_n, hide_only_unavailable=reduced_n)
    return dict(
        instance=read(ep / "result.json")["instance_id"],
        episode=str(ep.relative_to(ROOT)),
        boundary_sha256=sha256(body).hexdigest(),
        start_opportunity=offset,
        opportunities=len(boundary["outcomes"]),
        outcome_status=statuses,
        world_actions=world,
        successful=ok,
        rejections=rejected,
        rejection_codes=failures,
        tools_offered=offers,
        tools_selected_by_model=chosen,
        ordered_schema_hashes=ddl,
        prompt_flags=flags,
        physical_usage=groups,
        usage_of_calls_with_authority_or_edge_refusal=matched,
        unlinked_authority_or_edge_refusals=len(denied_actions) - len(linked_calls),
        local_full_wire_replay=local,
        osa_required_fields=osa_required,
        examples=examples,
    )


def total(rows, field):
    return sum((Counter(r[field]) for r in rows), Counter())


def summarize(rows):
    offers, chosen, world, ok = (
        total(rows, k)
        for k in ("tools_offered", "tools_selected_by_model", "world_actions", "successful")
    )
    reasons = total(rows, "rejection_codes")
    distributions = {}
    for f in ("rejections", "physical_usage", "usage_of_calls_with_authority_or_edge_refusal"):
        keys = sorted(set().union(*(r[f] for r in rows)))
        distributions[f] = {
            k: sum((Counter(r[f].get(k, {})) for r in rows), Counter()) for k in keys
        }

    def unique(pred):
        return len({r["instance"] for r in rows if pred(r)})

    local = total(rows, "local_full_wire_replay")
    if local:
        local["difference"] = local["baseline"] - local["hide_only_unavailable"]
    return dict(
        branches=len(rows),
        tasks=unique(lambda r: True),
        opportunities=sum(r["opportunities"] for r in rows),
        recorded_actions=sum(world.values()),
        recorded_rejections=sum(reasons.values()),
        rejection_codes=reasons,
        affected_tasks_by_code={
            k: unique(lambda r: r["rejection_codes"].get(k, 0) > 0) for k in reasons
        },
        tasks_attempting_add_collaboration=unique(
            lambda r: r["world_actions"].get("add_collaboration", 0) > 0
        ),
        distinct_offered=len(offers),
        distinct_selected=len(chosen),
        distinct_dispatched=len(world),
        never_selected=sorted(set(offers) - set(chosen)),
        never_dispatched=sorted(set(offers) - set(world)),
        tools={
            k: dict(
                requests_offering=offers[k],
                model_selections=chosen[k],
                dispatches=world[k],
                succeeded=ok[k],
                tasks_dispatched=unique(lambda r: r["world_actions"].get(k, 0) > 0),
            )
            for k in sorted(set(offers) | set(chosen) | set(world))
        },
        status_view_actions=sum(world[k] for k in STATUS_VIEWS),
        schema_hashes=total(rows, "ordered_schema_hashes"),
        prompt_flags=total(rows, "prompt_flags"),
        osa_required_fields=total(rows, "osa_required_fields"),
        local_full_wire_replay=local,
        unlinked_authority_or_edge_refusals=sum(
            r["unlinked_authority_or_edge_refusals"] for r in rows
        ),
        **distributions,
    )


def main():
    main_pair = "osa-structural-pair-v260-1"
    preedit = "osa-structural-preedit-v260-1"
    run_plan = read(ART / main_pair / "protocol.json")
    modern = [RUN / main_pair / arm / "episode" for arm in run_plan["arms"]]
    for case in read(ART / preedit / "protocol.json")["screen"]:
        if case["pre_edit"]:
            modern.extend(
                RUN / preedit / case["task"] / arm / "episode" for arm in run_plan["arms"]
            )
    closeout = read(ART / "coding-baselines-25-20261130/osa-closeout25-final-audit.json")
    fresh = [
        RUN / "osa-closeout25-v1/OSA-closeout" / c["instance"] / "episode" for c in closeout["rows"]
    ]
    result = dict(
        source_revision="91e063ec687f436b0ea29f011fa86cd43a63ab2a",
        unavailable_worker_tools=sorted(UNAVAILABLE),
        conditional_exception="assign_verification is available to an eligible owner for a required, vacant review slot.",
        method="Only original paid HTTP bodies and terminal outcome records. Current cohort starts at the shared checkpoints. Fresh cohort starts from the public task. No model, grader or Docker calls. Local sensitivity re-encodes the same HTTP body twice, preserving messages and retained tool order; reported local counts exclude the reservation margin.",
    )
    for label, paths in (("current_six", modern), ("fresh_25", fresh)):
        rows = [inspect_episode(ep, label == "current_six") for ep in paths]
        summary = summarize(rows)
        assert len(rows) == (6 if label == "current_six" else 25)
        assert not summary["unlinked_authority_or_edge_refusals"]
        assert all(not summary["tools"][name]["succeeded"] for name in UNAVAILABLE)
        result[label] = dict(summary=summary, branches=rows)
    DEST.parent.mkdir(parents=True, exist_ok=True)
    DEST.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(DEST.relative_to(ROOT))


if __name__ == "__main__":
    main()
