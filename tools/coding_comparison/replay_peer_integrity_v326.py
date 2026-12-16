"""Replay each archived conflict in memory, never rewriting candidates or calling models."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_local_v326 import GEN, DEST, read
from proworksim import software_peer_integrity as integrity
from proworksim.software_benchmark_world_v054 import SoftwareCollaborationWorld
from proworksim.tool_outcomes import ToolRejection


class Replay:
    def __init__(self, folder, events, patches, local):
        self.folder = folder
        self.events = events
        self.patches = patches
        self.local = local
        self.after = None

    def tree(self, ref):
        (f,) = (self.folder / "versions" / ref["object_id"] / ref["version_id"]).glob("*.json")
        return read(f)

    def _patch(self, pid):
        return self.patches[pid]

    def _bundle(self, actor, reference=None, write=False):
        return None, None, self.tree(reference) if reference else self.local

    def _integration_base_reference(self, actor, patch):
        self.selected = integrity.update_base(self.events, self.patches, self.local, patch)
        return self.selected

    def _save_edit(self, actor, artifact, version, before, after, **kwargs):
        self.after = after
        return {}

    def attempt(self, actor, pid):
        try:
            result = SoftwareCollaborationWorld._action_integrate_patch(
                self, actor, integrity.base.PROJECT, pid
            )
        except ToolRejection as e:
            assert e.rejection["code"] == "structural_merge_conflict"
            return "structural_conflict"
        if result["conflict_count"]:
            return "text_conflict"
        incoming = self.tree(self.patches[pid]["source_reference"])
        assert all(self.after[k] == incoming[k] for k in ["files", "entry_metadata"])
        return "matches_incoming"


def review(row):
    actor = integrity.base.SIGNER
    folder = GEN / ("Q-" + row["arm"]) / row["task"] / "episode" / "prepared" / "world" / "control"
    s = read(folder / "state.json")
    sw = s["projects"][integrity.base.PROJECT]["software"]
    patches = sw["patches"]
    events = s["software_events"]
    obj = next(k for k, v in s["artifacts"].items() if v["alias"] == actor)
    results = []
    for m in row["merges"]:
        if "conflict" not in m["state"]:
            continue
        pid = m["patch"]
        # Only use the author's lineage known when this update was published.
        sent = next(
            i for i, e in enumerate(events) if e["kind"] == "patch_fixed" and e["patch_id"] == pid
        )
        probe = Replay(folder, events[: sent + 1], patches, None)
        probe.local = probe.tree(dict(object_id=obj, version_id=m["signer_version"]))
        state = probe.attempt(actor, pid)
        assert state == ("matches_incoming" if m["signer_equals_prior_peer_tree"] else m["state"])
        results.append(dict(step=m["step"], before=m["state"], after=state, base=probe.selected))
    final = probe.tree(read(folder.parents[3] / "endpoints.json")["code"]["source_reference"])
    unresolved = integrity.unresolved(
        actor,
        sw["protocol_v216"]["integrations"],
        events,
        final,
        probe.tree(patches[pid]["base_reference"]),
        patches,
    )
    assert bool(unresolved) == row["conflict_marker"]
    return dict(
        task=row["task"], arm=row["arm"], attempts=results, original_final_blockers=unresolved
    )


def replay_checks(rows):
    checks = []
    for row in rows:
        episode = GEN / ("Q-" + row["arm"]) / row["task"] / "episode"
        for i, c in enumerate(read(episode / "boundary.json")["outcomes"], 1):
            if (c.get("decision") or {}).get("action") != "run_tests":
                continue
            t = ((c.get("response") or {}).get("result") or {}).get("versioned_test")
            if not t:
                continue
            d = integrity.check_status(t, t["source_reference"])
            checks.append(
                dict(
                    task=row["task"],
                    arm=row["arm"],
                    step=i,
                    sequence=d["sequence"],
                    stage=d["stage"],
                    cases=d["cases"],
                )
            )
    assert len(checks) == sum(len(row["tests"]) for row in rows)
    return checks


if __name__ == "__main__":
    rows = read(DEST / "independence.json")["teams"]
    folder = DEST.with_name("local-v326.1")
    folder.mkdir(exist_ok=True)
    (folder / "checks.json").write_text(json.dumps(replay_checks(rows), indent=2) + "\n")
    if sys.argv[1:] == ["--checks-only"]:
        sys.exit(0)
    result = [review(row) for row in rows if any("conflict" in m["state"] for m in row["merges"])]
    (folder / "conflicts.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        len(result), "teams", sum(len(r["attempts"]) for r in result), "independent replay points"
    )
