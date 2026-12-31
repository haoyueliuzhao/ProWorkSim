"""Pure retrieval over the current public four-view projection, with no grader data."""

from collections import Counter
from .experience import digest
from .evidence import verification_outcome
from .artifacts import classify
from .reliability import relevant_files


def source_key(files):
    code = {k: v for k, v in relevant_files({"files": files}).items() if classify(k) == "source"}
    return digest(code) if code else None


# One slot per distinct gap. Do not rotate on a timer or reward early library IDs.
ORDER = (
    "regression",
    "applied_unverified",
    "repeated_check",
    "unreturned",
    "new_candidate",
    "blocked",
)
SCOPES = {
    "blocked": {
        "setup",
        "import",
        "target",
        "collection",
        "timeout",
        "probe",
        "stuck",
        "reverted",
        "behavior",
    },
    "repeated_check": {"any", "paired_pass", "inconclusive"},
    "unreturned": {"any", "no_check", "with_check"},
    "applied_unverified": {"any"},
    "regression": {"any"},
    "new_candidate": {"any", "no_check", "paired_pass"},
}


def blocker(e):
    rec = e.get("result", e)
    status = verification_outcome(rec)
    return {
        "dependency": "import",
        "test_setup": "setup",
        "sdk_stuck": "stuck",
        "import_error": "import",
        "target_not_found": "target",
        "zero_collected": "collection",
        "runner_error": "setup",
        "probe_error": "probe",
        "timeout": "timeout",
        "not_run": "setup",
        "failed": "behavior",
        "test_error": "behavior",
        "assertion_failed": "behavior",
    }.get(status, "other")


def conditions(data, events, source):
    """Use only the prefix ending at a decision. Facts identify when advice becomes stale."""
    state = data["progress_view"]
    checks = data["open_checks"]
    tree = data["owner_tree"]
    reasons = {}

    def add(tag, scope, identity):
        reasons.setdefault(tag, {}).setdefault(scope, []).append(identity)

    for f in checks["open_failures"]:
        if f["signal"] == "passed_to_failed":
            add("regression", "any", [f["tree"], f["input_id"], f.get("probe_blob")])
        else:
            add("blocked", "behavior", [f["tree"], f["input_id"]])
    if source and "new_candidate" in state["signals"]:
        add("new_candidate", "any", source)
        if not checks["current_checks"]:
            add("new_candidate", "no_check", source)
        if any(v["signal"] == "passed_to_passed" for v in checks["current_checks"]):
            add("new_candidate", "paired_pass", source)
    if "applied_unverified" in state["signals"] and state["last_adoption"]["tree"] == tree:
        add("applied_unverified", "any", state["last_adoption"]["event"])
    last = next(
        (
            e
            for e in reversed(events)
            if e["event_type"] == "artifact_checkpoint"
            and e["actor"] == "A"
            and e["status"] in ("created", "applied", "reverted")
        ),
        None,
    )
    if last and last["status"] == "reverted" and last["project_version"] == tree:
        add("blocked", "reverted", last["event_id"])
    # An outgoing assignment can have real results even when no report was sent.
    for e in reversed(events):
        if e["actor"] == "A" and e["event_type"] == "context_presented":
            break
        if e["event_type"] == "assignment_result" and e["status"] == "unreturned":
            hand = e.get("handoff") or {}
            add(
                "unreturned",
                "with_check" if hand.get("receipts") else "no_check",
                e["work_package"],
            )
    for m, active in state["active"].items():
        p = data["members"][m]["progress"]
        w = active["work"]
        if p.get("blocker"):
            e = events[p["blocker"] - 1]
            add(
                "blocked",
                blocker(e),
                [w, e.get("module"), e.get("test_target"), e.get("project_version")],
            )
        if p.get("review_gap") and not p.get("report_event"):
            add("unreturned", "with_check" if p.get("last_check") else "no_check", w)
        if p.get("repeat_inputs"):
            recent = p.get("last_check") or {}
            add("repeated_check", "any", [w, recent.get("event")])
            if recent.get("comparison") == "passed_to_passed":
                add("repeated_check", "paired_pass", [w, recent["event"]])
            elif not recent or p.get("blocker"):
                add("repeated_check", "inconclusive", w)
    return reasons


def select(cards, reasons, history):
    seen = set()
    counts = Counter()
    for h in history:
        seen.update(h.get("advice_keys", []))
        counts.update(h.get("experience_ids", []))
    choices = []
    matched = []
    for c in cards:
        tag = c["trigger"]
        scope = c.get("scope", "any")
        facts = reasons.get(tag, {})
        if scope not in SCOPES[tag] or not facts or (scope != "any" and scope not in facts):
            continue
        matched.append(c["id"])
        signature = digest([tag, facts if scope == "any" else {scope: facts[scope]}])
        if signature in seen:
            continue
        quality = c.get("trigger_score", 1)
        choices.append(
            (
                ORDER.index(tag),
                scope == "any",
                -quality,
                counts[c["id"]],
                digest([c["action"], c["expected"]]),
                signature,
                c,
            )
        )
    selected = []
    used = set()
    keys = []
    for *_, key, card in sorted(choices, key=lambda x: x[:-1]):
        tag = card["trigger"]
        if tag in used:
            continue
        used.add(tag)
        selected.append({k: card[k] for k in ("id", "trigger", "action", "expected", "unless")})
        keys.append(key)
        if len(keys) == 2:
            break
    return selected, dict(matched_ids=matched, advice_keys=keys)


def transfer(cards, triggers, history):
    """G2: match only already visible trigger identities, once per kind per decision."""
    seen=set()
    counts=Counter()
    for event in history:
        seen.update(event.get("advice_keys",[]))
        counts.update(event.get("experience_ids",[]))
    # Preserve the controller's ordering. Never consult outcomes, case labels or model names.
    states={}
    for event in triggers:
        states.setdefault(event["kind"],[]).append(event["event"])
    matched=[]
    selected=[]
    keys=[]
    for kind,ids in states.items():
        pool=[c for c in cards if c["trigger"]==kind]
        matched.extend(c['id'] for c in pool)
        sig=digest([kind,ids])
        if not pool or sig in seen or len(selected)>=2:
            continue
        # Rotate among relevant alternatives. Suppress repeated display within one trajectory.
        pool=[c for c in pool if not counts[c["id"]]]
        if not pool:continue
        choice=min(pool,key=lambda c:digest([c['action'],c['expected'],c['unless']]))
        selected.append({k:choice[k] for k in ("id","trigger","action","expected","recipient","latest_useful_stage","unless")})
        keys.append(sig)
    return selected,dict(matched_ids=matched,advice_keys=keys)
