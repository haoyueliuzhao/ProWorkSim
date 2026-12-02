"""Passive v258 trigger feasibility on archived suffixes, without branching or model calls."""

from collections import Counter
from pathlib import Path
import json
from proworksim.software_failure_graph_v246 import failure_targets
from proworksim.software_anomaly_graph_v226 import TESTS

ROOT = Path(__file__).resolve().parents[2]
read = lambda p: json.loads(p.read_bytes())


class TestIncidents:
    """One assessment per open target until a matching executed pass is observed."""

    def __init__(self):
        self.last = {}
        self.active = set()
        self.seen = set()

    def observe(self, event, step):
        action = (event.get("decision") or {}).get("action")
        response = event.get("response") or {}
        r = response.get("result") or {}
        ref = r.get("source_reference") or {}
        cmd = response.get("command_id")
        who = event.get("worker_id")
        if (
            action not in TESTS
            or not who
            or not cmd
            or cmd in self.seen
            or not response.get("ok")
            or r.get("executed") is not True
            or r.get("command_executed") is False
            or not ref.get("object_id")
            or not ref.get("version_id")
            or (r.get("report_event") or {}).get("operation_id", cmd) != cmd
        ):
            return []
        self.seen.add(cmd)
        fail, passed = failure_targets(r)
        out = []
        scope = (who, ref["object_id"], action)
        # A named test result is required. A passing module alone cannot clear a named failure.
        for target in passed:
            key = (*scope, "test", target)
            if key in self.active:
                out.append(dict(event="resolved", step=step, key=key, command=cmd, reference=ref))
                self.active.remove(key)
            self.last.pop(key, None)
        for kind, target in fail:
            key = (*scope, kind, target)
            current = dict(command=cmd, reference=ref, files_sha256=r.get("files_sha256"))
            prev = self.last.get(key)
            if (
                key not in self.active
                and prev
                and prev["reference"]["version_id"] != ref["version_id"]
                and (
                    not prev["files_sha256"]
                    or not current["files_sha256"]
                    or prev["files_sha256"] != current["files_sha256"]
                )
            ):
                self.active.add(key)
                out.append(
                    dict(
                        event="cross_version_failure",
                        step=step,
                        key=key,
                        first=prev,
                        second=current,
                    )
                )
            self.last[key] = current
        return out


def controls():
    target = "example.py::test_behavior"

    def event(seq, version, passed=False, actor="w1", selected=target):
        result = dict(
            executed=True,
            passed=passed,
            counts={"tests_run": 1, "passed": int(passed)},
            source_reference={"object_id": "tree", "version_id": version},
            files_sha256=version,
            selection_normalization={"executed": {"targets": [selected]}},
            diagnostic_summary={
                "failed_tests": []
                if passed
                else [{"nodeid": target, "phase": "call", "outcome": "failed"}]
            },
        )
        return {
            "worker_id": actor,
            "decision": {"action": "run_tests"},
            "response": {"ok": True, "command_id": str(seq), "result": result},
        }

    g = TestIncidents()
    assert not g.observe(event(1, "v1"), 1) and not g.observe(event(2, "v1"), 2)
    assert not g.observe(event(3, "v2", actor="w2"), 3)
    fire = g.observe(event(4, "v2"), 4)
    assert [z["event"] for z in fire] == ["cross_version_failure"]
    assert not g.observe(event(4, "v2"), 4) and not g.observe(event(5, "v3"), 5)
    assert not g.observe(event(6, "v3", True, selected="example.py"), 6)
    clear = g.observe(event(7, "v3", True), 7)
    assert [z["event"] for z in clear] == ["resolved"] and not g.observe(event(8, "v3", True), 8)
    return {
        "first_failure_and_same_version_quiet": True,
        "no_cross_actor_join": True,
        "one_open_event": True,
        "passing_module_does_not_clear": True,
        "one_exact_resolution": True,
    }


def main():
    panel = read(ROOT / "artifacts/osa-verification-v256-6/protocol.json")["cases"]
    rows = []
    totals = Counter()
    for case in panel:
        path = ROOT / case["source"]
        root = path.parents[5]
        ep = path.parents[2]
        cut = read(root / "checkpoints" / case["task"] / "eligibility.json")["coverage"][
            "activity"
        ]["step"]
        receipts = read(ep / "boundary.json")["outcomes"]
        g = TestIncidents()
        events = []
        counts = Counter()
        for i, e in enumerate(receipts, cut + 1):
            counts["worker_opportunities"] += 1
            action = (e.get("decision") or {}).get("action")
            out = g.observe(e, i)
            if action in ("read_file", "search_repository", "search_file"):
                counts["read_or_search"] += 1
                assert not out
            if out:
                counts["trigger_opportunities"] += 1
            for item in out:
                counts[item["event"]] += 1
            events.extend(out)
        inc = read(path)["project_graph"].get("incident") or {}
        recovered = any(
            v["event"] == "cross_version_failure"
            and v["step"] <= case["step"]
            and v["key"][-1] == inc.get("target")
            and v["second"]["command"] in inc.get("receipts", [])
            for v in events
        )
        if case["stratum"] == "A1":
            counts["archived_A1_with_matching_trigger"] += int(recovered)
        totals.update(counts)
        rows.append(
            dict(
                task=case["task"],
                stratum=case["stratum"],
                anchor=case["step"],
                cut=cut,
                counts=counts,
                events=events,
            )
        )
    art = ROOT / "artifacts/osa-field-repair-v257-1/react-passive-replay.json"
    art.write_text(
        json.dumps(
            dict(
                scope="Recorded post-checkpoint suffixes only. Same actor/workspace/tool/named target across distinct versions. No offline imputation of passing summaries, no activation. Conflict/dependency/membership signals not assessed.",
                totals=totals,
                synthetic_controls=controls(),
                rows=rows,
            ),
            indent=2,
        )
        + "\n"
    )
    print(totals)


if __name__ == "__main__":
    main()
