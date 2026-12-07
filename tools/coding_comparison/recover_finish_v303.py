"""Recover a completed, explicitly submitted v302 contract after legacy selector rejection."""

from pathlib import Path
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_verification_v303 import old, pilot, GEN, V
from audit_osa_closeout_v271 import frozen_world
from proworksim import software_finish_v302 as finish
from proworksim.repository_sources_v054 import RepositorySources
from proworksim.software_role_baseline_runtime_v141 import lock_fixed_candidates


def recover(gen, iid, arm):
    folder = gen / arm / iid
    ep = folder / "episode"
    rec = old.read(folder / "generation-status.json")
    original = folder / "generation-before-export-repair.json"
    end = old.read(ep / "boundary.json")
    if rec["status"] == "closed":
        return
    roster_error = rec.get("error") == "ValueError('Inconsistent dynamic closing roster')"
    if roster_error and arm != "S":
        raise ValueError("Unexpected team roster")
    if not roster_error and rec.get("error") not in (
        "ValueError('Last delivery lacks its same-version executed public test')",
        "ValueError('Last delivery lacks its exact fixed patch')",
    ):
        raise ValueError("Unrecognized export exception")
    assert end["termination_class"] == "terminal_DELIVERED"
    w = frozen_world(ep, pilot.row_for(iid))
    w.__class__ = finish.World
    w.source_provider = RepositorySources(ep / "actor/source-manifest.json")
    assert w.protocol()["terminal"] == "DELIVERED" and len(w._software()["deliveries"]) == 1
    old.freeze_file(original, rec)
    prepared = SimpleNamespace(
        world=w, case=w._software()["case"], source_provider=w.source_provider
    )
    locked = ep / "candidate-lock.json"
    if not locked.exists():
        old.save(
            locked, lock_fixed_candidates(prepared, ep / "closure-export-repair", sdk_closed=True)
        )
    updated = {
        **rec,
        "status": "closed",
        "termination": "terminal_DELIVERED",
        "error": None,
        "export_repair": "Original terminal submission; scoring only, no new model call.",
    }
    old.save(folder / "generation-status.json", updated)


if __name__ == "__main__":
    if sys.argv[1] == "single":
        from run_team_value_v303 import GEN as team_gen
        recover(team_gen, sys.argv[2], "S")
    else:
        recover(GEN, *sys.argv[1:])
