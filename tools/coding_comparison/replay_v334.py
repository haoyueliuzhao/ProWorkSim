"""Differential checks of the final projection on the four prior classes of problems."""

from pathlib import Path
from unittest.mock import patch
import sys
import json
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jsonschema import Draft202012Validator
from proworksim import software_team_v334 as v
from audit_budget_r7 import history, load, RUN, ROOT


def main():
    failures = []
    windows = []
    for d in sorted((RUN / "generation/Q-D").iterdir()):
        if d.name.split("-")[-1] not in ("11141", "11211", "14087", "7233", "25232"):
            continue
        ep = d / "episode"
        ids, actions, replies, _, _ = history(ep)
        calls = [r for r in load(d / "local-calls.json") if r["role"] == "worker"]
        for n, c in enumerate(calls, 1):
            cid = ids.get(c["provider_response_id"])
            if not cid:
                continue
            e = ((replies.get(cid) or {}).get("error") or {}).get("rejection") or {}
            if e.get("code") == "stale_structure_selection" and e["context"]["conflicts"] == {}:
                intent = actions[cid]["arguments"]
                pid = intent["patch_id"]
                w = load(ep / "api" / c["request"] / "http_request.raw")
                body = json.loads(w["messages"][-1]["content"])
                options = body["decision_context"]["workspace"]["available"]
                assert pid in [x["id"] for x in options]
                # Hold original choices fixed. This measures the no-conflict parameter rule alone.
                with (
                    patch.object(v.old.tools, "wire", return_value=None),
                    patch.object(
                        v.evidence,
                        "exposed",
                        return_value=[{"patch": x["id"], "state": "published"} for x in options],
                    ),
                    patch.object(v.repair, "conflicts", return_value=(e["context"]["current"], {})),
                ):
                    v.wire(w, body, [], dict(source_world=None, actor=c["member"]), 5000000)
                fields = next(
                    t["function"]["parameters"]
                    for t in w["tools"]
                    if t["function"]["name"] == "integrate_patch"
                )
                validator = Draft202012Validator(fields)
                assert not validator.is_valid(intent) and validator.is_valid(dict(patch_id=pid))
                failures.append(
                    dict(
                        task=d.name,
                        step=n,
                        request=c["request"],
                        old_rejected=True,
                        new_omits_structure=True,
                        patch_only_valid=True,
                    )
                )
            if (d.name.split("-")[-1], n) in [("11211", 169), ("7233", 148)]:
                w = load(ep / "api" / c["request"] / "http_request.raw")
                body = json.loads(w["messages"][-1]["content"])
                with (
                    patch.object(v.old.tools, "wire", return_value=None),
                    patch.object(v.evidence, "exposed", return_value=[]),
                ):
                    v.wire(w, body, [], dict(source_world=None, actor=c["member"]), 5000000)
                has = any(t["function"]["name"] == "submit_integration" for t in w["tools"])
                assert has == (n == 148)
                windows.append(
                    dict(
                        task=d.name,
                        step=n,
                        signing_tool=has,
                        choice=body["decision_context"]["next_choice"],
                    )
                )
    assert len(failures) == 14 and len(windows) == 2
    fake = SimpleNamespace(_editable_packages=lambda _: ["implementation"])
    with patch.object(v.history, "share_state", return_value=dict(version="v1")):
        assert not v.evidence.can_repair(
            fake,
            dict(role="repair_candidate", member=v.B, version="v1"),
            dict(failures=[dict(member=v.A, version="v2")], review_failures=[]),
        )
    result = dict(
        scope="Historical projected requests, holding visible publications fixed. Not new model outcomes.",
        merges=failures,
        signing=windows,
        foreign_draft_repair_allowed=False,
    )
    (ROOT / "artifacts/local-v335/replay.json").write_text(json.dumps(result, indent=2) + "\n")
    print(len(failures), len(windows))


if __name__ == "__main__":
    main()
