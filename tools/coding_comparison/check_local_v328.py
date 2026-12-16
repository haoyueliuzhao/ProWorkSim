"""Replay the exact dispatch mistakes and check the revised worker tools without model calls."""

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_inference_v318 as local
import local_tools_v320 as tools
from check_local_v327 import Scenario
import check_local_v318 as sdk
from audit_local_v321 import parse_call
from report_local_v318 import read
from collections import Counter


def replay(team):
    gen = local.ROOT / "runs/local-v327/generation"
    from jsonschema import Draft7Validator

    counts = Counter()
    for f in sorted(gen.glob("Q-?/*/local-calls.json")):
        ep = f.parent / "episode"
        calls = [x for x in read(f) if x["role"] == "worker"]
        receipts = []
        for c, out in zip(calls, read(ep / "boundary.json")["outcomes"]):
            where = ep / "api" / c["request"]
            name, args = parse_call(read(where / "http_response.raw"))
            if name not in ("run_tests", "record_public_check"):
                continue
            msg = read(where / "http_request.raw")
            peer = [x for x in receipts if x["actor"] == c["member"]]
            # Historical replay covers actual sequence ownership; exact paths
            # are supplied by the live world, not reconstructed from hidden tests.
            team.present(msg, peer)
            spec = next(
                (
                    t["function"]["parameters"]
                    for t in msg["tools"]
                    if t["function"]["name"] == name
                ),
                None,
            )
            valid = bool(spec and Draft7Validator(spec).is_valid(args))
            ok = (out.get("response") or {}).get("ok") is True
            counts[
                f"{name}_{'accepted' if ok else 'refused'}_{'allowed' if valid else 'excluded'}"
            ] += 1
            if ok and name == "run_tests":
                row = out["response"]["result"]["versioned_test"]
                if out["response"]["result"].get("executed"):
                    receipts.append(dict(actor=c["member"], test_sequence=row["test_sequence"]))
    assert not any("accepted_excluded" in k and v for k, v in counts.items()), counts
    data = dict(
        scope="Archived selections and own receipt IDs. Legal syntax does not imply path existence or semantic coverage. No regenerated model calls.",
        counts=counts,
    )
    local.dump(local.ROOT / "artifacts/local-v328/replay.json", data)
    print(counts)


if __name__ == "__main__":
    tools.install(local, 0, max_replicas=4)
    local.VERSION = "local-v328"
    local.configure("Q")
    from proworksim import software_team_v328 as team

    if sys.argv[1:] == ["replay"]:
        replay(team)
    else:
        trial = Scenario(team.prev)
        trial.team = SimpleNamespace(
            Strategy=team.prev.Strategy,
            workflow=lambda s, spec, unused, n: team.workflow(s, spec, n),
        )
        sdk.test("Q", submit=True, scenario=trial)
