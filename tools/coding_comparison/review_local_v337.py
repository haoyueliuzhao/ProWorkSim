"""Read-only summary. No decision, evidence receipt, tool or signature implies adoption."""

import json
import sys
from pathlib import Path
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_local_v337 import ARMS, TASKS, WORK, GEN, ART, read, experiment
from run_local_v335 import digest


def report(runs):
    by_arm = {}
    for a in ["R0", "R1"]:
        rows = [x for x in runs if x["arm"] == a]
        assert len(rows) == len({x["task"] for x in rows}) == 8
        totals = {k: sum(x[k] for x in rows) for k in ["tokens", "calls", "output", "thinking"]}
        totals.update(
            input=totals["tokens"] - totals["output"],
            statuses=dict(Counter(x["status"] for x in rows)),
            corrected=sum(bool(x["correction"]) for x in rows),
            usable_after_correction=sum(
                bool(x["correction"]) and x["status"] in {"CHANGE", "KEEP", "ABSTAIN"} for x in rows
            ),
        )
        by_arm[a] = totals
    return by_arm


def audit(name, root, out):
    runs = read(root / "results.json")
    pairs = []
    for s in read(experiment.PROTOCOL)["sites"]:
        task = s["task"]
        pair = {}
        for a in ["R0", "R1"]:
            folder = root / a / task
            row = read(folder / "decision.json")
            calls = read(folder / "local-calls.json")
            assert row in runs and row["step"] == s["step"]
            refs = []
            for c in calls:
                req = folder / "api" / c["request"]
                wire = read(req / "http_request.raw")
                body = json.loads(wire["messages"][-1]["content"])
                if a == "R0":
                    assert body["independent_evidence"] == {}
                else:
                    assert len(body["independent_evidence"]) == s["evidence"]
                if row.get("basis", "NONE") != "NONE":
                    assert row["basis"] in body["independent_evidence"]
                refs.append(
                    dict(
                        request=digest(req / "http_request.raw"),
                        response=digest(req / "http_response.raw"),
                        finish=read(req / "http_response.raw")["choices"][0]["finish_reason"],
                    )
                )
            assert len(refs) == row["calls"]
            pair[a] = dict(row, raw_hashes=refs)
        comparable = all(v["status"] in {"CHANGE", "KEEP", "ABSTAIN"} for v in pair.values())
        pairs.append(
            dict(
                task=task,
                step=s["step"],
                valid_pair=comparable,
                choice_changed=(pair["R0"]["choice"] != pair["R1"]["choice"])
                if comparable
                else None,
                **pair,
            )
        )
    data = dict(
        version=name,
        totals=report(runs),
        valid_pairs=sum(x["valid_pair"] for x in pairs),
        different_choices=sum(x["choice_changed"] is True for x in pairs),
        pairs=pairs,
    )
    print(
        name,
        data["totals"],
        "valid pairs",
        data["valid_pairs"],
        "different",
        data["different_choices"],
    )
    save(out, data)


def save(path, data):
    if path.exists():
        assert read(path) == data
    else:
        experiment.archive(path, data)


def maybe(p):
    return read(p) if p.exists() else {}


def transfer_facts(outcomes, producer, recipient):
    """Conservative evidence trail. A merge alone says nothing about inclusion at signing."""
    events = []
    published = {}
    for index, x in enumerate(outcomes, 1):
        action = x.get("decision") or {}
        op = action.get("action")
        worker = x.get("worker_id")
        response = x.get("response") or {}
        data = response.get("result") or {}
        if not response.get("ok"):
            continue
        event = dict(index=index, worker=worker, op=op)
        patch = data.get("patch_id")
        if op == "fix_patch" and patch:
            published[patch] = worker
            event.update(
                patch=patch, source=data.get("source_reference"), diff=data.get("diff_sha256")
            )
        elif op == "integrate_patch":
            event.update(
                patch=patch,
                author=published.get(patch),
                source=data.get("source_reference"),
                conflicts=data.get("conflict_count"),
            )
        elif op == "send_message":
            event.update(
                sequence=data.get("message_sequence"),
                recipient=data.get("recipient"),
                finding=bool(data.get("public_finding")),
            )
        elif op in {"run_patch_review_tests", "run_tests"}:
            t = data.get("versioned_test") or {}
            event.update(
                patch=patch,
                source=t.get("source_reference"),
                tree=t.get("tree_hash"),
                status=t.get("execution_status"),
                receipt=t.get("test_sequence"),
                named=t.get("executed_case_count"),
                counts=t.get("count_evidence"),
            )
        elif op != "submit_integration":
            continue
        events.append(event)
    return dict(
        producer=producer,
        recipient=recipient,
        observations=events,
        new_publications_seen_in_recipient_merges=[
            e["patch"]
            for e in events
            if e["op"] == "integrate_patch"
            and producer
            and e["author"] == producer
            and e["worker"] == recipient
        ],
        independent_contribution=None,
        adopted_in_signed_candidate=None,
    )


def review():
    items = []
    for t in TASKS:
        pair = {}
        r = read(WORK / "decisions/R1" / t / "decision.json")
        for a in ARMS:
            p = GEN / a / t
            ep = p / "episode"
            status = maybe(p / "generation-status.json")
            endpoints = maybe(p / "endpoints.json")
            if status.get("status") == "closed" and not endpoints:
                raise RuntimeError("Missing score for " + str(p))
            code, delivery = (endpoints.get(k) or {} for k in ("code", "delivery"))
            log = ep / "follow-through.jsonl"
            actions = [json.loads(s) for s in log.read_text().splitlines()] if log.exists() else []
            tests = Counter()
            events = ep / "event-links.jsonl"
            activity = (
                Counter(json.loads(v)["kind"] for v in events.read_text().splitlines())
                if events.exists()
                else Counter()
            )
            outcomes = maybe(ep / "boundary.json").get("outcomes", [])
            for x in outcomes:
                result = (x.get("response") or {}).get("result") or {}
                v = result.get("versioned_test")
                if (
                    v
                    and v.get("tree_hash") == code.get("tree")
                    and v.get("source_reference") == code.get("source_reference")
                ):
                    tests[v.get("execution_status")] += 1
            pair[a] = dict(
                status=status.get("status", "not_started"),
                error=status.get("error"),
                termination=status.get("termination"),
                tokens={
                    k: status.get(k)
                    for k in ("inherited_tokens", "decision_tokens", "new_tokens", "logical_tokens")
                },
                activation=maybe(ep / "activation.json").get("status"),
                actor_actions=Counter(x["actor"] for x in actions),
                first_actions=actions[:5],
                transfer=transfer_facts(outcomes, r.get("producer"), r.get("recipient")),
                events=activity,
                final_candidate_checks=tests,
                tree=code.get("tree"),
                code=code.get("resolved"),
                delivery=delivery.get("resolved"),
                delivery_status=delivery.get("status"),
                score=code.get("receipt"),
                reflection={key: dict(judgment=None, evidence=[]) for key in experiment.ROLES},
            )
        x, y = pair.values()
        items.append(
            dict(
                task=t,
                decision=r["status"],
                target=r.get("producer"),
                product=r.get("expected_product"),
                different_candidate=(x["tree"] != y["tree"]) if x["tree"] and y["tree"] else None,
                **pair,
            )
        )
    save(ART / "continuations.json", items)


def reflection_inputs():
    """One bundle per original site. No raw private statements, teacher answers or hidden tests."""
    source = read(experiment.ART / "decisions.json")["pairs"]
    records = []
    for s, pair in zip(read(experiment.PROTOCOL)["sites"], source, strict=True):
        t = s["task"]
        ep = experiment.PARENT / "generation/Q-D" / t / "episode"
        req = read(ep / "osa-api" / s["request"] / "http_request.raw")
        d = json.loads(req["messages"][-1]["content"])["decision_state"]
        peer = d["independent_evidence"]
        review = dict(
            organization=dict(
                checkpoint=s["checkpoint"],
                obligations=list(d["work_obligations"]),
                available=len(json.loads(req["messages"][-1]["content"])["choices"]),
            ),
            implementation=dict(
                owners={k: v.get("owner") for k, v in d["work_obligations"].items()}
            ),
            diagnosis=dict(
                findings=[
                    {
                        k: x.get(k)
                        for k in (
                            "sequence",
                            "producer",
                            "recipient",
                            "work_package",
                            "source_version",
                        )
                    }
                    for x in peer["findings"]
                ]
            ),
            verification=dict(
                reviewers={k: v.get("reviewer") for k, v in d["work_obligations"].items()}
            ),
            integration=dict(
                public_products=len(peer["products"]),
                recipients={
                    k: v.get("product_recipient") for k, v in d["work_obligations"].items()
                },
            ),
            system=dict(
                remaining=s["remaining"],
                first_decision={a: pair[a]["status"] for a in ("R0", "R1")},
            ),
        )
        assert set(review) == set(experiment.ROLES)
        records.append(
            dict(
                task=t,
                step=s["step"],
                roles={
                    k: dict(observation=x, judgment=None, contrary_evidence=[], reuse_enabled=False)
                    for k, x in review.items()
                },
            )
        )
    save(experiment.ART / "reflection-inputs.json", records)


def baseline_inventory():
    """Audit the first worker request in each main arm, without replaying an episode."""
    profile = read(experiment.ROOT / "artifacts/local-v335/protocol.json")
    records = []
    for a in "SKID":
        gen = (
            experiment.PARENT / ("generation-native-318" if a == "S" else "generation") / ("Q-" + a)
        )
        for task in profile["primary"]:
            base = gen / task
            first = next(c for c in read(base / "local-calls.json") if c["role"] == "worker")
            raw = base / "episode/api" / first["request"] / "http_request.raw"
            wire = read(raw)
            assert first["revision"] == profile["revision"]
            assert (
                wire["model"] == profile["model"]
                and wire["temperature"] == profile["temperature"]
                and wire["top_p"] == profile["top_p"]
            )
            assert wire["chat_template_kwargs"]["enable_thinking"] and wire["seed"] == 318
            assert wire["max_tokens"] == profile["max_output"]
            records.append(
                dict(
                    task=task,
                    arm=a,
                    request=digest(raw),
                    tools=[x["function"]["name"] for x in wire.get("tools", [])],
                )
            )
    save(
        experiment.ART / "baseline.json",
        dict(
            first_worker_requests=records,
            shared_settings={
                k: profile[k]
                for k in [
                    "model",
                    "revision",
                    "thinking",
                    "context",
                    "max_input",
                    "max_output",
                    "temperature",
                    "top_p",
                    "team_tokens",
                ]
            },
            fully_equivalent_permissions=False,
        ),
    )


def dimensions():
    """Count menu bundles separately from selected dimensions and activations."""
    pairs = read(ART / "decisions.json")["pairs"]
    counts = []
    for r in pairs:
        folder = WORK / "decisions/R1" / r["task"]
        rid = read(folder / "local-calls.json")[0]["request"]
        req = read(folder / "api" / rid / "http_request.raw")
        data = json.loads(req["messages"][-1]["content"])
        menu = data["choices"]
        options = Counter(
            dim for c in menu.values() for dim in set(op["dimension"] for op in c["operations"])
        )
        row = dict(
            task=r["task"],
            choices=len(menu),
            offered=options,
            findings=len(data["independent_evidence"]),
        )
        for a in ["R0", "R1"]:
            decision = r[a]
            ops = decision.get("operations", [])
            row[a] = sorted({op["dimension"] for op in ops})
            if decision["status"] == "CHANGE":
                assert ops == menu[decision["choice"]]["operations"]
        counts.append(row)
    totals = []
    for j in range(8):
        dim = f"D{j}"
        totals.append(
            dict(
                dimension=dim,
                sites=sum(bool(q["offered"][dim]) for q in counts),
                bundles=sum(q["offered"][dim] for q in counts),
                R0=sum(dim in q["R0"] for q in counts),
                R1=sum(dim in q["R1"] for q in counts),
            )
        )
    save(
        ART / "dimensions.json",
        dict(total_choices=sum(r["choices"] for r in counts), totals=totals, sites=counts),
    )


def paired_controls():
    out = []
    for s in read(experiment.PROTOCOL)["sites"][:4]:
        t = s["task"]
        r = read(WORK / "decisions/R1" / t / "decision.json")
        row = dict(
            task=t, step=s["step"], status=r["status"], decision_tokens=r["tokens"], admitted=False
        )
        if r["status"] in {"CHANGE", "ABSTAIN", "KEEP"}:
            proof = WORK / "checks" / (t + ".json")
            if not proof.exists():
                if not (WORK / "summary.json").exists():
                    return
                row.update(reason="no paired proof")
            else:
                check = read(proof)
                root = WORK / "dry/paired"
                keep = read(root / "KEEP" / t / "episode/restored.json")
                other = read(root / "ADAPT" / t / "episode/restored.json")
                assert keep == other and keep["identity"] == s["checkpoint"]
                assert keep["remaining"] == s["remaining"] - r["tokens"]
                assert check["charge"] == r["tokens"]
                activation = read(root / "ADAPT" / t / "episode/activation.json")
                row.update(
                    admitted=True,
                    matched=check,
                    remaining=keep["remaining"],
                    members=len(keep["sessions"]),
                    test_calls=keep["public_test_calls"],
                    completed=activation["completed"],
                    version_before=activation["version_before"],
                    version_after=activation["version_after"],
                )
        else:
            row.update(reason=r.get("error"))
        out.append(row)
    save(ART / "paired-controls.json", out)


if __name__ == "__main__":
    baseline_inventory()
    audit("v336", experiment.WORK, experiment.ART / "decisions.json")
    reflection_inputs()
    if (WORK / "decisions/results.json").exists():
        audit("v336.1", WORK / "decisions", ART / "decisions.json")
        dimensions()
        paired_controls()
    if (WORK / "summary.json").exists():
        review()
