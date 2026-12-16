"""Version, validation and evidence boundaries of the local team after v326."""

from collections import Counter
from copy import deepcopy

from . import software_team_v324 as base
from .storage import digest, json_bytes
from .tool_outcomes import ToolRejection


def descends(events, old, new):
    """Walk actual persisted edit edges. Version numbers alone say nothing about ancestry."""
    ref, stamp = new["source_reference"], new["source_sha256"]
    if (
        old["author"] != new["author"]
        or old["base_reference"] != new["base_reference"]
        or old["source_reference"]["object_id"] != ref["object_id"]
        or old["source_reference"] == ref
    ):
        return False
    for e in reversed(events):
        if e["kind"] != "edit" or e.get("source_reference") != ref:
            continue
        if e["actor_id"] != new["author"] or e.get("after_sha256") != stamp:
            return False
        ref, stamp = e["previous_reference"], e["before_sha256"]
        if ref["object_id"] != new["source_reference"]["object_id"]:
            return False
        if ref == old["source_reference"]:
            return stamp == old["source_sha256"]
    return False


def update_base(events, patches, local, incoming):
    for pid in reversed(local["included_patch_ids"]):
        prior = patches[pid]
        if prior["author"] != incoming["author"]:
            continue
        if descends(events, incoming, prior):
            raise ToolRejection(
                f"{pid} already includes a newer revision from this author. Read the older version without merging it.",
                code="superseded_patch",
                category="business_constraint",
            )
        if descends(events, prior, incoming) and all(
            digest(json_bytes(local[key])) == prior[key + "_sha256"]
            for key in ("files", "entry_metadata")
        ):
            return prior["source_reference"]
        # Do not search backwards for an incidental content match after a divergence.
        break
    return incoming["base_reference"]


LABELS = {"<<<<<<< working-copy", "||||||| frozen-base", ">>>>>>> incoming-patch"}


def markers(text):
    return Counter(line for line in text.splitlines() if line in LABELS)


def unresolved(actor, records, events, current, baseline, patches):
    """Only diff3 markers above the original count on recorded conflict paths or their renames."""
    known = {}
    for row in records:
        if row["actor"] != actor:
            continue
        paths = row["paths"]
        if row["reported_count"] > len(paths):
            paths = patches[row["patch_id"]]["changed_paths"]
        for path in paths:
            known[path] = path
    if not known:
        return []
    for e in events:
        if e["actor_id"] == actor and e["kind"] == "edit" and e.get("operation") == "rename":
            src, dst = e["paths"]
            if src in known:
                known[dst] = known[src]
    return sorted(
        path
        for path, src in known.items()
        if current["entry_metadata"].get(path, {}).get("encoding") == "utf-8"
        and markers(current["files"][path]) - markers(baseline["files"].get(src, ""))
    )


class World(base.World):
    def _integration_base_reference(self, actor, patch):
        parent = super()._integration_base_reference(actor, patch)
        if parent != patch["base_reference"]:
            return parent  # Preserve the explicit reviewed handover contract.
        local = self._bundle(actor)[2]
        return update_base(self.state["software_events"], self._software()["patches"], local, patch)

    def _conflicts(self, actor):
        records = self.protocol()["integrations"]
        if not any(r["actor"] == actor for r in records):
            return []
        return unresolved(
            actor,
            records,
            self.state["software_events"],
            self._bundle(actor)[2],
            self._bundle(actor, baseline=True)[2],
            self._software()["patches"],
        )

    def _action_delivery_readiness(self, actor, project_id):
        info = super()._action_delivery_readiness(actor, project_id)
        if (
            actor == base.SIGNER
            and not self.protocol()["terminal"]
            and (paths := self._conflicts(actor))
        ):
            info.update(
                ready_to_submit=False,
                explicit_submission_available=False,
                state="BLOCKED",
                gaps=[dict(kind="unresolved_integration_conflict", paths=paths)],
                next_actions=[dict(actor=actor, tool="read_file", path=paths[0])],
            )
        return info

    def _tool_project_action(self, actor, project_id, tool, arguments, interface_profile=None):
        # The direct finish contract bypasses the legacy _action_submit_integration.
        if (
            project_id == base.PROJECT
            and not self.protocol()["terminal"]
            and (tool == "fix_patch" or (tool == "submit_integration" and actor == base.SIGNER))
        ):
            paths = self._conflicts(actor)
            if paths:
                self.org_reject(
                    "Resolve the recorded merge markers before publishing or submitting. "
                    "Inspect the affected files and edit the current version. No submission was saved.",
                    "unresolved_integration_conflict",
                    paths=paths[:10],
                    count=len(paths),
                )
        try:
            result = super()._tool_project_action(
                actor, project_id, tool, arguments, interface_profile
            )
        except ToolRejection as exc:
            if tool == "integrate_patch" and exc.rejection["code"] == "structural_merge_conflict":
                self.org_reject(
                    "Both versions changed a file structure or non-text entry. No files changed. "
                    "Compare the published patch with your local file using read_file with and without patch_id. "
                    "Reconcile the desired changes explicitly. Retrying the same merge cannot resolve it.",
                    "structural_merge_conflict",
                    patch_id=arguments["patch_id"],
                )
            raise
        if tool == "integrate_patch" and result.get("conflict_count"):
            result["repair_instructions"] = (
                "Resolve the listed conflict markers in your workspace before signing or publishing. Recheck the repaired version."
            )
        return result


def check_status(t, ref):
    """Describe the failure location without claiming to know which behavior is correct."""
    counts = (t.get("observed") or {}).get("counts") or {}
    n = t.get("executed_case_count")
    if n is None:
        n = counts.get("tests_run")
    failures = (
        (t.get("public_failure_summary") or {}).get("groups") or t.get("named_failures") or []
    )
    failure = failures[0] if failures else {}
    kind = failure.get("exception")
    node = failure.get("node") or ""
    target = node.split("::")[0]
    location = (failure.get("project_site") or "").split(":")[0]
    status = t["execution_status"]
    if not n:
        stage = (
            "COLLECTION_OR_SETUP"
            if counts.get("errors") or kind == "test_start_error"
            else "ZERO_CASES"
            if n == 0
            else "NO_COUNT"
        )
    elif status == "PASSED":
        stage = "PASS_SCOPE_ONLY"
    elif status != "FAILED":
        stage = "INCONCLUSIVE"
    elif counts.get("errors") and not counts.get("failed"):
        stage = "SETUP_OR_EXECUTION_ERROR"
    elif kind == "AssertionError":
        stage = "ASSERTION_FAILED"
    elif location and location == target:
        stage = "TEST_CODE_ERROR"
    else:
        stage = "FAILURE_UNATTRIBUTED"
    # A named assertion in a changed test can be a setup assertion. Only
    # an independently bound node is evidence for a particular requirement.
    matches = [
        c["requirement_id"]
        for c in t.get("requirement_claims", [])
        if status == "FAILED"
        and n
        and c.get("requirement_id")
        and c.get("oracle_verified") is True
        and node
        and (c.get("matched_nodes") or {}).get(node) == "failed"
    ]
    return dict(
        sequence=t["test_sequence"],
        version=t["source_reference"]["version_id"],
        current=t["source_reference"] == ref,
        stage=stage,
        cases=n,
        first_failure={
            k: str(failure[k])[:160]
            for k in ("node", "exception", "detail", "project_site", "classification")
            if failure.get(k)
        },
        linked_failed_requirements=matches,
        advice=advice(stage, matches)
        if t["source_reference"] == ref
        else "Different version. Do not transfer this verdict to the current tree.",
    )


def advice(stage, matches):
    if stage in {"COLLECTION_OR_SETUP", "ZERO_CASES", "NO_COUNT"}:
        return "No confirmed case. Check the target, imports and collection before editing the product."
    if stage in {"TEST_CODE_ERROR", "SETUP_OR_EXECUTION_ERROR"}:
        return (
            "Inspect the test and its setup first. Do not assume the product caused this exception."
        )
    if stage == "ASSERTION_FAILED" and not matches:
        return "Check which assertion ran. Separate the fixture or control from the requested behavior before changing code."
    if stage == "PASS_SCOPE_ONLY":
        return "Only the executed checks passed. Verify the expectation against the issue, especially after editing a test."
    return "Inspect the failure on this version before acting. Check the public expectation independently."


def remember(state, step, outcome, exposure):
    """Record opportunity and provenance only. No note text or inferred adoption."""
    tool = (outcome.get("decision") or {}).get("action")
    response = outcome.get("response") or {}
    if exposure:
        state.setdefault("first_peer_signal", dict(step=step, **exposure))
    if not response.get("ok"):
        return
    if tool in ("fix_patch", "handoff_patch", "send_message"):
        result = response.get("result") or {}
        if tool != "send_message" or result.get("message_sequence") is not None:
            state.setdefault("first_share", step)
    elif tool in (
        "work_note",
        "run_tests",
        "read_file",
        "replace_file",
        "create_file",
        "write_file",
    ):
        item = dict(
            step=step,
            tool=tool,
            prior_to_exchange=not ("first_peer_signal" in state or "first_share" in state),
        )
        if tool == "work_note":
            key = (outcome["decision"].get("arguments") or {}).get("key")
            state.setdefault("first_note", item)
            if key in ("peer_use", "peer_challenge", "peer_skip") and "first_peer_signal" in state:
                state["reported_response"] = dict(step=step, kind=key)
        elif tool == "read_file":
            state.setdefault("first_read", item)
        elif tool == "run_tests":
            record = (response.get("result") or {}).get("versioned_test") or {}
            item.update(
                sequence=record.get("test_sequence"), cases=record.get("executed_case_count")
            )
            state.setdefault("first_test", item)
            if item["cases"] and record.get("execution_status") in {"PASSED", "FAILED"}:
                state.setdefault("first_executed_test", item)
        else:
            state.setdefault("first_edit", item)


class Runtime(base.Runtime):
    def _step(self):
        before = self.opportunities
        self.peer_signals = {}
        outcome = super()._step()
        actor = outcome.get("worker_id")
        if self.opportunities != before and actor in self.roles:
            state = self.roles[actor].setdefault("peer_sequence", {})
            old = deepcopy(state)
            remember(state, self.opportunities, outcome, self.peer_signals.get(actor))
            if state != old:
                self.recorder.record("peer_sequence_v326_1", deepcopy(state), worker_id=actor)
        return outcome


def enrich(body, actor, w, rt, tests, independent):
    ctx = body["decision_context"]
    ws = ctx["workspace"]
    visible = [p["id"] for p in ws["available"] if p["author"] != actor]
    # Only already visible paths. Unpublished peer files must never be queried.
    overlaps = [
        dict(patch=p["id"], paths=paths[:4])
        for p in ws["available"]
        if p["author"] != actor
        and (paths := sorted(set(p.get("paths", [])) & set(ws.get("paths", []))))
    ]
    if overlaps:
        ctx["overlapping_changes"] = dict(
            patches=overlaps[:3],
            advice="Compare the listed published files with your workspace before integrating. Check for redundant fixes, independent same-name files or a newer revision.",
        )
    addressed = next(
        (
            e["sequence"]
            for e in reversed(w.state["software_events"])
            if e["kind"] == "work_message"
            and e.get("recipient") == actor
            and e["actor_id"] != actor
        ),
        None,
    )
    signal = {}
    if visible:
        signal["patch"] = visible[0]
    if addressed is not None:
        signal["addressed_message"] = addressed
    if hasattr(rt, "peer_signals"):
        rt.peer_signals[actor] = signal
    if independent:
        history = rt.roles[actor].get("peer_sequence", {})
        if signal or history.get("first_peer_signal"):
            cue = "Peer material available. Compare against your own evidence. Check a counterexample before reusing a proposed fix. Distinguish received claims from prior work."
        elif history.get("first_share"):
            cue = "You already shared a result. Report new evidence or yield."
        elif any(k in history for k in ("first_note", "first_edit", "first_executed_test")):
            cue = "Report the concrete finding, version and limits if useful. Do not wait for a reply."
        else:
            cue = "Use public sources first. Record a falsifiable expectation in work_note(key='hypothesis', text=...) or obtain firsthand evidence. Urgent corrections can be sent immediately."
        ctx["independent_work"] = dict(history=history, signal=signal, guide=cue)
    for row in body["task_context"].get("evidence_view", {}).get("delivered_peer_references", []):
        if not row.get("cited_checks"):
            row["verification"] = (
                "Unverified claim. Request the sender's actual test_sequence=N and version if material."
            )
    if tests:
        rows = sorted(tests, key=lambda t: t["test_sequence"], reverse=True)
        ctx["verification_review"]["diagnostics"] = [
            check_status(t, ws["version"]) for t in rows[:2]
        ]
    conflicts = w._conflicts(actor)
    if conflicts:
        ctx["conflicts"] = conflicts[:10]
        ctx["next_choice"] = (
            "Resolve the merge markers in conflicts before submission or publication. Read the files, reconcile both changes and recheck."
        )
        if "current_delivery" in ctx:
            ctx["current_delivery"]["rule"] = ctx["next_choice"]
