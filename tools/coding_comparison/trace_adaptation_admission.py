"""Publish every durable graph version and retain native action/provider links for admission replay."""

from pathlib import Path
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ROOT, digest, identity, read, rel, save
import adaptation_runtime as runtime
import run_adaptation_admission_v276 as admission
from proworksim.software_fixed_organization_clone_v131 import clone_function


class VersionTrail(runtime.Trail):
    def snapshot(self, w, step, reason, evidence=None):
        if self.latest is None:
            self.previous_version = w.control()["version"]
            self.seq = len(w.state["software_events"])
            self.event_head = identity(
                [
                    "archive-entry",
                    self.seq,
                    w.state["software_events"][-1].get("sequence") if self.seq else 0,
                ]
            )
            native = w.store.save

            def saved(state):
                native(state)
                after = w.control()["version"]
                if after != self.previous_version:
                    before = self.previous_version
                    self.previous_version = after
                    key = getattr(w, "_workflow_decision", None)
                    rec = w.control().get("receipts", {}).get(key, {})
                    self.snapshot(
                        w,
                        self.rt.opportunities,
                        "committed_graph_version",
                        dict(
                            key=key,
                            prior=before,
                            commit=after,
                            completed=rec.get("completed", []),
                            source="native store commit",
                        ),
                    )

            w.store.save = saved
        events = w.state["software_events"]
        for idx in range(self.seq, len(events)):
            ev = events[idx]
            h = identity(ev)
            self.event_head = identity([self.event_head, h])
            runtime.append(
                self.out / "event-links.jsonl",
                dict(
                    index=idx,
                    event=ev.get("sequence"),
                    kind=ev.get("kind"),
                    actor=ev.get("actor_id"),
                    source=ev.get("source_reference"),
                    task=ev.get("task_id"),
                    operation=ev.get("operation_id"),
                    sha256=h,
                    chain=self.event_head,
                ),
            )
        self.seq = len(events)
        super().snapshot(
            w, step, reason, dict(details=evidence, project_event_chain=self.event_head)
        )


def record_protocol():
    p = admission.DEST / "trajectory-protocol.json"
    if not p.exists():
        save(
            p,
            dict(
                public_controls_sha256=digest(admission.DEST / "controls.json"),
                engineering_protocol=digest(admission.PLAN),
                execution_sha256=digest(__file__),
                trace="Native commit hook observes every durable organization version; project event rows refer to the original event index, hash and chain. Worker and OSA native request/response files retained separately. All operations, including refusals and no-action opportunities, are indexed after closure. Appended observation only; no change to public test actor used in the controls.",
            ),
        )
    return read(p)


def worker(t):
    p = record_protocol()
    if p["execution_sha256"] != digest(__file__) or p["public_controls_sha256"] != digest(
        admission.DEST / "controls.json"
    ):
        raise ValueError("Changed trajectory contract")
    layer = SimpleNamespace(**{**vars(runtime), "Trail": VersionTrail})
    return clone_function(admission.worker, {**vars(admission), "new": layer})(t)


if __name__ == "__main__":
    if sys.argv[1:] == ["run"]:
        record_protocol()
        clone_function(admission.dispatch, {**vars(admission), "__file__": __file__})()
    elif sys.argv[1:2] == ["worker"]:
        worker(sys.argv[2])
