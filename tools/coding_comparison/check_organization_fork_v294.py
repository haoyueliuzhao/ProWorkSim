"""Verify SDK, organization, public menu, private conversations and budget before a paid fork."""

from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_organization_pilot_v294 import (
    GEN,
    DEST,
    TEAM,
    V,
    VersionTrail,
    former,
    clone_function,
    read,
    save,
    identity,
    row_for,
    eligible_opening,
    make_observer,
    resumed_observer,
    ResumedFeatureBenchActor,
)
from initial_budget_v266 import Meter


def probe(iid):
    row = row_for(iid)
    src = GEN / "OE" / iid
    ep = src / "episode"
    cut = ep / "first-eligible"
    b = read(cut / "boundary.json")
    cp = cut / "checkpoint"
    manifest = read(cp / "manifest.json")
    facts = read(cut / "eligibility.json")
    seed = read(src / "opening.json")
    expected = read(ep / "decisions" / f"{b['step']:04d}" / "state.json")
    dest = DEST / "zero-api-forks" / (iid + ".json")
    remaining = b["remaining_team_tokens"]
    if dest.exists() and read(dest).get("equivalent"):
        return read(dest)
    if remaining != TEAM - seed["tokens"] - manifest["prefix_tokens"] - facts["prefix_osa_tokens"]:
        raise ValueError("Shared prefix inconsistent")

    class Offline(Meter):
        def reserve(self, *args):
            raise RuntimeError("Probe cannot dispatch model calls")

    result = dict(
        task=iid,
        manifest=manifest["identity"],
        remaining=remaining,
        model_calls=0,
        equivalent=False,
    )
    with TemporaryDirectory(dir=GEN) as folder:
        root = Path(folder) / "episode"
        trail = VersionTrail(root)
        trail.ada_candidates = []
        trail.public.extend(expected["project_graph"].get("completed_public_cases", []))
        fn, _ = former.stream.runtime_generate(trail, team_tokens=TEAM - seed["tokens"])
        policy = fn.__globals__["policy"]

        def inspect(state, ask):
            keys = [
                "organization_graph",
                "obligation_graph",
                "project_graph",
                "execution_access",
                "candidates",
                "resources",
            ]
            result["checks"] = {k: identity(state[k]) == identity(expected[k]) for k in keys}
            result["differences"] = {
                k: [
                    x
                    for x in set(state[k]) | set(expected[k])
                    if state[k].get(x) != expected[k].get(x)
                ]
                for k in keys
                if not result["checks"][k]
            }
            given = state["candidates"]
            prior = expected["candidates"]
            result["menu_differences"] = {
                k: {
                    "offered_in_source": k in prior,
                    "offered_in_fork": k in given,
                    "fields": {
                        f: {"saved": prior[k].get(f), "restored": given[k].get(f)}
                        for f in sorted(set(prior[k]) | set(given[k]))
                        if identity(prior[k].get(f)) != identity(given[k].get(f))
                    }
                    if k in prior and k in given
                    else {},
                }
                for k in sorted(set(prior) | set(given))
                if identity(prior.get(k)) != identity(given.get(k))
            }
            result["equivalent"] = all(result["checks"].values())
            raise RuntimeError("Prospective zero-API restore inspection complete")

        runner = clone_function(
            fn, {**fn.__globals__, "policy": SimpleNamespace(**{**vars(policy), "assess": inspect})}
        )
        observer = resumed_observer(
            make_observer(trail, eligible_opening(row), seed, "OE"), trail, cut
        )
        runner(
            row,
            root,
            Offline(row, "restore-control", remaining, version=V),
            mode="O2",
            dynamic=True,
            checkpoint=cp,
            observer_type=observer,
            actor_type=ResumedFeatureBenchActor if row["benchmark"] == "FeatureBench" else None,
        )
        r = read(root / "result.json")
        if "checks" not in result:
            result["error"] = r.get("error")
            result["traceback"] = r.get("traceback")
        if (root / "fork.json").exists():
            result["sdk_proof"] = read(root / "fork.json")["proof"]
        assert not list(root.glob("*/api/*/response.json"))
    save(dest, result)
    return result


if __name__ == "__main__":
    v = probe(sys.argv[1])
    print({k: x for k, x in v.items() if k not in ("sdk_proof", "traceback")})
