"""Check the historical public runner's actual input against the tree the official scorer received."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def read(path):
    return json.loads(path.read_bytes())


def replay():
    archive = read(ROOT / "artifacts/osa-v260-v261-audit/evidence.json")
    result = {}
    for task, branch in archive["v261_full_trajectories"].items():
        ep = ROOT / branch["archived_branch"]
        originals = {}
        for label, entry in branch["sources"].items():
            data = (ROOT / entry["path"]).read_bytes()
            assert hashlib.sha256(data).hexdigest() == entry["sha256"]
            originals[label] = json.loads(data)
        locked = originals["terminal_code_lock"]
        assert locked["tree_sha256"] == originals["code_score"]["candidate_tree_sha256"]
        public = branch["public_tests"]
        physical = sorted((ep / "public-test-rpc").glob("test-*/response.json"))
        assert len(public) == len(physical)
        rows = []
        for event, path in zip(public, physical, strict=True):
            res = read(path)
            exe = res["execution"]
            req = read(path.with_name("request.json"))
            assert exe["executed"] and not exe["hidden_evaluator"]
            assert event["member"] == req["actor_id"] == exe["actor_id"]
            assert event["source_reference"] == req["source_reference"] == exe["source_reference"]
            assert exe["input_tree_sha256"] == req["tree_sha256"]
            assert event["passed"] == res["passed"]
            matches = (
                exe["input_tree_sha256"] == locked["tree_sha256"]
                and exe["source_reference"] == locked["source_reference"]
                and event["files_sha256"] == locked["files_sha256"]
            )
            rows.append(
                dict(
                    step=event["step"],
                    member=event["member"],
                    version=exe["source_reference"],
                    tested_tree=exe["input_tree_sha256"],
                    matches_final=matches,
                    passed=res["passed"],
                    receipt=str(path.relative_to(ROOT)),
                )
            )
        result[task] = dict(
            final_tree=locked["tree_sha256"],
            final_version=locked["source_reference"],
            public_runs=len(rows),
            exact_passing=sum(r["matches_final"] and r["passed"] for r in rows),
            rows=rows,
            official_code=originals["code_score"]["resolved"],
        )
    dest = ROOT / "artifacts/osa-contract-v262/archive-version-replay.json"
    dest.write_text(json.dumps(result, indent=2) + "\n")
    print({task: (r["exact_passing"], r["public_runs"]) for task, r in result.items()})


if __name__ == "__main__":
    replay()
