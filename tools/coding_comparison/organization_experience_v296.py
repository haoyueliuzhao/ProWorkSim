"""Evidence-qualified reference cards. Keep blocked communication and technical work separate."""

from proworksim import software_organization_dual_index as dual
from proworksim import software_organization_pattern_index as patterns
from proworksim.software_adaptation_memory import features
from organization_pilot_v294 import ROOT, read, retrieval_state, cases as original_cases
from prepare_initial_panel_v266 import digest as content_hash
from adaptation_campaign import digest as file_hash


def cases():
    records = original_cases()
    for case in records:
        if case["stage"] != "opening" or case["expected"].get("artifact"):
            continue
        # Only an activated, hash-bound original plan can supply a missing intended route.
        path, checksum = case["source"][1]
        receipt_path = ROOT / path
        book = ROOT / "artifacts/osa-initial-v266/bound-plans" / (case["task"] + ".json")
        if not book.is_file() or not receipt_path.is_file() or file_hash(receipt_path) != checksum:
            continue
        receipt = read(receipt_path)
        plan = read(book).get("planned" if receipt["arm"] in ("I", "ID") else "default")
        if not plan or content_hash(plan) != receipt["bound_hash"]:
            continue
        routes = [
            dict(
                artifact=q["product"],
                producer=q["owner"],
                receiver=q["reviewer"],
                verification=q["verify_behavior"],
                package=q["id"],
            )
            for q in plan["graph"]["packages"]
            if q["reviewer"] not in ("none", q["owner"])
        ]
        if len(routes) == 1:
            case["expected"] = routes[0]
    return records


def opening_cards(records, state, repo):
    tags = set(features(state))
    ranked = []
    for case in records:
        if case["stage"] != "opening" or case["repo"] == repo:
            continue
        expected = case["expected"]
        if not all(expected.get(k) for k in ("producer", "receiver", "artifact")):
            continue
        prior = set(case["signature"]["project"])
        shared = tags & prior
        # Count a concrete issue characteristic; packet size alone is not an analogy.
        if not shared.intersection(
            {
                "compatibility",
                "exception",
                "public_output",
                "type_contract",
                "shape_index",
                "config_path",
                "numeric_edge",
            }
        ):
            continue
        family = case["family"]
        when, exception, _ = patterns.FAMILIES[family]
        outcomes = case["actual"]
        support = sum(
            outcomes.get(k) is True for k in ("formed", "delivered", "adopted", "verified")
        )
        if outcomes.get("formed") is False or outcomes.get("verified") is False:
            continue
        card = dict(
            id=case["id"],
            family=family,
            expected=expected,
            applicability=when,
            exception=exception,
            common_public_features=sorted(shared),
            outcome=outcomes,
            evidence_level="historical receipts" if support else "weak; proposed product only",
        )
        ranked.append((dual.overlap(tags, prior), support, case["id"], card))
    chosen = []
    for _, _, _, card in sorted(ranked, key=lambda r: (-r[0], -r[1], r[2])):
        if all(c["family"] != card["family"] for c in chosen):
            chosen.append(card)
        if len(chosen) == 2:
            break
    return chosen


def cards(records, stage, state, repo):
    if stage == "opening":
        return opening_cards(records, state, repo)
    state = retrieval_state(state)
    hits = dual.retrieve(records, state, "R3", repo, all_families=True)
    by_id = {c["id"]: c for c in records}
    accepted = []
    for hit in hits:
        case = by_id[hit["source"]]
        family = hit["family"]
        if family == "retain" and not any(
            case["actual"].get(k) is True for k in ("formed", "adopted", "verified")
        ):
            # Continuing without a card is already possible. An open owner alone supplies
            # no historical product evidence to recommend KEEP over independent work.
            continue
        bound = patterns.bind(state, hit["choice"])
        candidate = state["candidates"].get(hit["choice"], {})
        if family != "retain" and not all(
            candidate.get(k) for k in ("producer", "consumer", "artifact")
        ):
            continue
        target = state["project_graph"].get("candidate_validation") or {}
        public = state["project_graph"].get("coverage") or {}
        role = candidate.get("role_product") or {}
        missing = [
            r
            for r in role.get("requirements", [])
            if public.get("public_binding_counts", {}).get(r) == 0
        ]
        reason = hit["reason"]
        if hit["applicability"] != "Applicable":
            if not (
                family == "validate"
                and target.get("patch_id")
                and target.get("source_reference")
                and target.get("semantic_status") != "VERIFIED"
                and missing
            ):
                continue
            reason = f"Fixed {target['patch_id']}; no public behavior binding recorded for {missing}. Check the target before assigning a second test."
        product = candidate.get("artifact")
        kind = {
            "handoff": "unblock_exchange",
            "validate": "verify_behavior",
            "diagnosis": "obtain_independent_evidence",
            "retain": "continue_current_work",
        }.get(family, family)
        card = dict(
            id=case["id"],
            pattern=hit["pattern"],
            choice=hit["choice"],
            family=family,
            purpose=kind,
            dimensions=sorted({o["dimension"] for o in bound["operations"]}),
            applicability=hit["applicability"],
            reason=reason,
            exception=patterns.FAMILIES[family][1],
            expected=product,
            producer=candidate.get("producer"),
            receiver=candidate.get("consumer"),
            outcome=case["actual"],
            evidence_level="historical analogy; verify the proposed product in this task",
        )
        if family == "validate":
            card["check"] = (
                "Name the public issue behavior, accessible version and test that would distinguish the original implementation from the repair."
            )
        accepted.append((hit["score"], card))
    # The best supported technical response and the best exchange can both be shown.
    # KEEP remains a model choice on every menu, even when no historical card qualifies.
    selected = []
    occupied = set()
    for _, card in sorted(accepted, key=lambda row: -row[0]):
        lane = "technical" if card["family"] in {"validate", "diagnosis"} else card["purpose"]
        if lane not in occupied:
            occupied.add(lane)
            selected.append(card)
        if len(selected) == 2:
            break
    return selected
