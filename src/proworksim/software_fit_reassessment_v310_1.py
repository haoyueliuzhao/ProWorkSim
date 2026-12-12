"""Post-pilot observer candidate. No effect on the frozen online v310 queue."""

from .software_live_fit_v310 import Fit as Original

# A successful read or a private note can update the worker's knowledge. Neither
# publishes new evidence to OSA. Keep any independent public signal authoritative.
PRIVATE = {
    "read_file",
    "search_file",
    "list_files",
    "search_repository",
    "dynamic_status",
    "work_todo",
    "work_note",
    "read_test_result",
    "read_work_event",
    "diff_workspace",
}


def own_update_only(last, proposed, outcome, observation):
    if not last or not proposed or observation or proposed.get("public_signal"):
        return False
    decision = outcome.get("decision") or {}
    if (
        decision.get("action") not in PRIVATE
        or (outcome.get("response") or {}).get("ok") is not True
    ):
        return False
    prior = proposed.get("previous_assessment") or {}
    if prior.get("status") != "CHANGE" or not prior.get("completed"):
        return False
    if any(
        o["operation"] not in {"ROLE", "REMOVE_ROLE", "LINK", "REMOVE_LINK", "TURN"}
        for o in prior["completed"]
    ):
        return False
    a, b = last["workload"], proposed["workload"]
    if prior.get("version") != b["version"] or a["version"] >= b["version"]:
        return False
    signals = set(proposed["possible_gaps"])
    if not signals or not signals <= {
        "unresolved peer evidence",
        "handoff or dependency outstanding",
    }:
        return False
    return signals.issubset(last["possible_gaps"]) and {**a, "version": b["version"]} == b


class Fit(Original):
    def update(self, graph, step, outcome, observation, event, pending, open_findings):
        previous = getattr(self, "last_sent", None)
        proposal = super().update(graph, step, outcome, observation, event, pending, open_findings)
        if not event and own_update_only(previous, proposal, outcome, observation):
            self.last_sent = previous
            return None
        return proposal
