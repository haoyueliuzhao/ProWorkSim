"""Organization trial with a common worker protocol and version-bound public evidence."""

from copy import deepcopy
import json
import re
from types import SimpleNamespace

from . import software_team_v325 as prev
from . import software_peer_integrity as peer
from .software_context_builder_v230 import compact, identity
from .software_team_v315 import CITE

mid = prev.mid
prior = prev.prior
integrity = peer
SIGNER = prev.SIGNER
public_progress = prev.public_progress
project_state = prev.project_state
finalize_decision = prev.finalize_decision
OPENING = """
Evaluate complexity, separable obligations, dependencies, verification and integration costs.
Start from two members. A third member needs an additional identifiable outcome that the
pair cannot economically supply, a receiver and a funded opportunity. Avoid duplicate
diagnoses and generic extra testing. Treat two excerpts describing one behavior as one
obligation. Compare with the simplest sufficient pair. Do not give technical guidance."""
MID = """
Use public facts, current unmet obligations and organization only. Would the current owners
resolve this without a change? What new work would another member deliver, to whom, and
what would trigger reassessment? Weigh overlap and transition costs. Your previous graph
edit alone is not evidence of new work. KEEP if aligned, ABSTAIN if uncertain, otherwise
choose one executable change. Leave code, technical hypotheses and test design to workers."""
WORKER = """
1. Follow your current member_assignment, scope, permissions, expected output and recipient.
2. First explore independently where possible. Start from the public issue and source.
3. Form a tentative explanation or check. Prefer evidence that could distinguish alternatives.
4. When sharing, identify the source, version and prior peer influence. Agreement is legitimate.
A note is optional. Do not wait for a partner or invent a disagreement. Send urgent evidence promptly.
5. Publish useful versions. Compare a received change with your own evidence. Check the integrated
behavior and let the signer decide when to submit. A published file alone does not verify a behavior."""


class Strategy(prev.Strategy):
    def assess(self, state, ask):
        def send(wire, phase):
            wire = deepcopy(wire)
            wire["messages"][0]["content"] += "\n" + MID
            return ask(wire, phase)

        return super().assess(state, send)


class Fit(prev.Fit):
    """A new graph version alone must not cause another proposal."""

    def update(self, graph, step, outcome, observation, event, pending, open_findings):
        previous = getattr(self, "last_sent", None)
        item = super().update(graph, step, outcome, observation, event, pending, open_findings)
        if item and previous and not observation and not event:
            a, b = previous["workload"], item["workload"]
            standing = {
                "handoff or dependency outstanding",
                "unresolved peer evidence",
                "work without live owner",
            }
            if (
                a["version"] != b["version"]
                and set(item["possible_gaps"]) <= standing
                and all(a[k] == b[k] for k in ("receipts", "pending", "findings", "blocked"))
            ):
                self.last_sent = previous
                return None
        return item


def test_status(public):
    ex = public.get("execution") or {}
    counts = ex.get("counts") or public.get("counts") or {}
    group = (public.get("groups") or {}).get("public_repository_tests") or {}
    # Some older runners combine the two streams. Never claim split stderr there.
    stderr = ex.get("stderr") or group.get("stderr") or ""
    output = group.get("output") or ex.get("stdout") or ""
    raw = stderr or output
    clean = re.sub(r"\x1b\[[0-9;]*m", "", raw)
    errors = re.findall(
        r"(?m)^(?:E\s+)?([\w.]+(?:Error|Exception|Interrupt)(?::[^\n]*)?)\s*$", clean
    )
    n = counts.get("tests_run")
    rc = ex.get("returncode")
    if ex.get("timed_out") or public.get("timed_out"):
        state = "TIMEOUT"
    elif ex.get("executed") is False or ex.get("command_executed") is False:
        state = "NOT_EXECUTED"
    elif re.search(r"(?im)(ERROR collecting |errors? during collection|collection failed)", clean):
        state = "COLLECTION_ERROR"
    elif not n and (errors or counts.get("errors") or "Traceback (most recent call last)" in clean):
        state = "SETUP_ERROR"
    elif n == 0 and rc in (0, 5) and not (counts.get("errors") or counts.get("failed")):
        state = "ZERO_CASES"
    elif n and counts.get("failed") and re.search(r"(?m)(AssertionError|^E\s+assert\b)", clean):
        state = "ASSERTION_FAILED"
    elif counts.get("errors") and re.search(r"ERROR at setup", clean, re.I):
        state = "SETUP_ERROR"
    elif (
        n
        and rc == 0
        and public.get("passed")
        and counts.get("passed")
        and not (counts.get("errors") or counts.get("failed"))
    ):
        state = "PASSED"
    else:
        state = "UNKNOWN"
    frames = re.findall(r'File "([^"\n]+)", line (\d+)', clean)
    return dict(
        state=state,
        returncode=rc,
        counts=counts,
        exception=errors[-1][:320] if errors else None,
        last_frame=frames[-1] if frames else None,
        stream="stderr" if stderr else "runner_output",
        raw_tail=raw[-560:] if state != "PASSED" else "",
    )


def link(event, tests, ref):
    """Only a unique, same-version receipt or an explicit valid citation may travel."""
    sender = event["actor_id"]
    scope = event.get("fixed_reference") or ref
    valid = {
        r["test_sequence"]: r
        for r in tests
        if r["worker_id"] == sender and r["test_sequence"] < event["sequence"]
    }
    cited = list(dict.fromkeys(int(n) for n in CITE.findall(event.get("body") or "")))[:3]
    if cited:
        chosen = [
            valid[n]
            for n in cited
            if n in valid
            and (not event.get("fixed_reference") or valid[n]["source_reference"] == scope)
        ]
        mode = "explicit" if chosen else "invalid_reference"
    else:
        eligible = [r for r in valid.values() if r["source_reference"] == scope]
        tied = [r for r in eligible if event.get("task_id") in (r.get("work_packages") or [])]
        if tied:
            eligible = tied
        chosen = eligible if len(eligible) == 1 else []
        mode = "unique_version" if chosen else ("ambiguous" if eligible else "no_receipt")
    rows = []
    for t in chosen:
        diag = t.get("diagnostic", {})
        for claim in (t.get("requirement_claims") or [{}])[:3]:
            rows.append(
                dict(
                    source_member=sender,
                    recipient=event["recipient"],
                    source_version=t["source_reference"],
                    test_sequence=t["test_sequence"],
                    requirement_id=claim.get("requirement_id"),
                    public_input=claim.get("public_input"),
                    expected_result=claim.get("expected_result"),
                    observed_result=dict(
                        state=diag.get("state", "UNKNOWN"),
                        counts=diag.get("counts"),
                        returncode=diag.get("returncode"),
                    ),
                    selection=t.get("selection"),
                    current_at_send=t["source_reference"] == ref,
                    verified=bool(claim.get("oracle_verified")),
                )
            )
    return dict(message_sequence=event["sequence"], mode=mode, checks=deepcopy(rows))


def predecessor(events, patches, local, incoming):
    # The existing three-way merger already checks (text, kind, encoding, mode)
    # per path. Supply the proven common ancestor even when unrelated paths differ.
    for pid in reversed(local["included_patch_ids"]):
        old = patches[pid]
        if old["author"] != incoming["author"]:
            continue
        if peer.descends(events, old, incoming):
            return old["source_reference"]
        break
    return peer.update_base(events, patches, local, incoming)


class World(peer.World):
    def _integration_base_reference(self, actor, patch):
        explicit = prior.World._integration_base_reference(self, actor, patch)
        if explicit != patch["base_reference"]:
            return explicit
        return predecessor(
            self.state["software_events"],
            self._software()["patches"],
            self._bundle(actor)[2],
            patch,
        )

    def _save_edit(self, actor, artifact, version, before, after, *, operation, paths):
        if operation == "integrate":
            paths = sorted(
                k
                for k in before["files"].keys() | after["files"].keys()
                if any(
                    before[field].get(k) != after[field].get(k)
                    for field in ("files", "entry_metadata")
                )
            )
        return super()._save_edit(
            actor, artifact, version, before, after, operation=operation, paths=paths
        )

    def test_receipt(self, event, patch_id=None, report=None):
        row = super().test_receipt(event, patch_id, report)
        if "diagnostic" not in row:
            row["diagnostic"] = test_status(event.get("public_execution") or {})
        return row

    def _event(self, actor, kind, **facts):
        if kind == "work_message" and facts.get("recipient"):
            event = dict(**facts, actor_id=actor, sequence=len(self.state["software_events"]) + 1)
            ref = self.org_current_identity(actor)["source_reference"]
            facts["receipt_binding"] = link(event, self.audit_state()["tests"].values(), ref)
        return super()._event(actor, kind, **facts)

    def _tool_project_action(self, actor, project_id, tool, arguments, interface_profile=None):
        result = super()._tool_project_action(actor, project_id, tool, arguments, interface_profile)
        if tool in ("run_tests", "run_patch_review_tests") and result.get("versioned_test"):
            diag = result["versioned_test"]["diagnostic"]
            result["case_status"] = diag["state"]
            result["public_diagnostic"] = diag
        if tool == "send_message" and result.get("message_sequence"):
            event = self.state["software_events"][result["message_sequence"] - 1]
            result["receipt_binding"] = event.get("receipt_binding")
        return result


def collaboration(body, actor, w):
    ctx = body["decision_context"]
    ref = ctx["workspace"]["version"]
    tests = sorted(
        (t for t in w.audit_state()["tests"].values() if t["worker_id"] == actor),
        key=lambda r: r["test_sequence"],
        reverse=True,
    )
    rows = []
    for t in tests[:2]:
        rows.append(
            dict(
                **t["diagnostic"],
                sequence=t["test_sequence"],
                source=t["source_reference"],
                current=ref == t["source_reference"],
                report_id=t["test_id"],
            )
        )
    ctx["verification_review"]["diagnostics"] = rows
    if rows:
        ctx["verification_review"]["read"] = (
            "Use read_test_result(report_id) for the full paged public output. UNKNOWN requires inspection. Zero cases provide no passing evidence."
        )
    bindings = [
        e["receipt_binding"]
        for e in reversed(w.state["software_events"])
        if e["kind"] == "work_message" and e.get("recipient") == actor and e.get("receipt_binding")
    ]
    if bindings:
        ctx["received_evidence"] = dict(
            messages=bindings[:3],
            rule="A matching receipt is not endorsement of a claim. Missing requirement fields are unknown. Verify applicability to your version.",
        )


def workflow(strategy, spec, arm, limit):
    stack = prev.workflow(strategy, spec, arm, limit)

    def install(prepared, owner):
        w = stack.install(prepared, owner)
        w.__class__ = World
        return w

    def view(raw, actor, role, version, history, w, rt):
        shown, meta = stack.view(raw, actor, role, version, history, w, rt)
        if role == "worker":
            messages = shown["messages"]
            if arm == "B":
                messages[0]["content"] = (
                    messages[0]["content"].split("\nFirst explore independently.")[0] + WORKER
                )
            body = json.loads(messages[-1]["content"])
            collaboration(body, actor, w)
            messages[-1]["content"] = compact(body)
            meta.update(
                **prev.evidence.stamps(messages, body["organization_context"], role),
                shown_wire=identity(shown),
                context_version="v327",
            )
            for item in meta.get("snapshots", []):
                i = item["index"]
                meta["items"][i]["shown_hash"] = identity(messages[i])
        return shown, meta

    class Execution(stack.Execution):
        __init__ = prior.clone(
            stack.Execution.__init__, {**stack.Execution.__init__.__globals__, "worker_view": view}
        )

    return SimpleNamespace(
        **{**vars(stack), "view": view, "install": install, "Execution": Execution}
    )
