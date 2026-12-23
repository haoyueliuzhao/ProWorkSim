"""Real isolated SDK calls with scripted actions. No model, grader or issue answers."""

import json
from pathlib import Path
import sys
from concurrent.futures import ThreadPoolExecutor
from check_v35611 import task, execute, Script, answer
from check_v354_sdk import check_surface

ART = Path(__file__).resolve().parents[2] / "artifacts/local-v35612"


def observation(wire):
    msg = next(x for x in reversed(wire["messages"]) if x["role"] == "tool")
    content = msg["content"]
    return json.loads(content if isinstance(content, str) else content[0]["text"])


def run(root, iid, symbol):
    proof = {}

    class Probe(Script):
        def __call__(self, m, wire):
            self.calls[m] += 1
            self.used += 100
            n = self.calls[m]
            state = check_surface(wire)
            if n == 1:
                return answer("public_test", dict(mode="compare", target=symbol))
            if n == 2:
                invalid = observation(wire)
                assert invalid["status"] == "invalid_target" and not invalid["executed"]
                assert state["last_verification"]["status"] == "invalid_target"
                proof["recovery"] = invalid["available"]
                return answer("public_test", dict(mode="find", target=symbol))
            if n == 3:
                found = observation(wire)
                assert proof["recovery"] == found["available"] and not found["executed"]
                self.label = found["available"][0]["target"]
                return answer("public_test", dict(mode="run", target=self.label))
            if n == 4:
                out = observation(wire)
                assert out["verification"]["counted"] and out["verification"]["tests"] > 0, out
                assert state["last_verification"]["status"] == out["verification"]["status"]
                proof["actual"] = dict(target=self.label, **out["verification"])
                return answer("public_test", dict(mode="find", target="UnlistedWidget79Alpha"))
            if n == 5:
                empty = observation(wire)
                assert not empty["available"] and "No matching target" in empty["note"]
                proof["empty"] = empty
            assert n <= 6
            return answer("finish", dict(message="fixture complete"))

    t = dict(task(iid, "S"), run_id="v356r12/control/" + iid)
    term, _ = execute(t, "S", Probe(), root / iid)
    assert term["finished"]
    return dict(task=iid, symbol=symbol, **proof)


def verify_pair(root):
    # A script claims a pass. An invalid peer verification must still reach A and OSA.
    iid = "django__django-11749"
    proof = {}

    class Peer(Script):
        def __call__(self, m, wire):
            self.calls[m] += 1
            self.used += 100
            n = self.calls[m]
            if m == "OSA":
                state = json.loads(wire["messages"][1]["content"])
                gap = state["unresolved_work"]
                if gap["current_obstacles"].get("invalid_target"):
                    proof["osa_obstacles"] = gap["current_obstacles"]
                    assert not gap["last_counted_by_member"]
                    report = gap["latest_partner_report"]
                    if report and report["claim"] == "Fixture claim: passed":
                        assert report["presented"] and proof.get("owner_saw_both")
                        proof["osa_saw_conflict"] = True
                return answer("KEEP", {})
            state = check_surface(wire)
            if m == "A":
                if n == 1:
                    return answer(
                        "terminal",
                        dict(command="echo '# fixture' >> django/core/management/__init__.py"),
                    )
                for review in state.get("version_reviews", []):
                    if review["result"]["status"] == "invalid_target" and review["current"]:
                        proof["owner_review"] = review["id"]
                        if "Fixture claim: passed" in json.dumps(wire["messages"]):
                            proof["owner_saw_both"] = True
                if n >= 12 or "osa_saw_conflict" in proof:
                    return answer("finish", dict(message="fixture"))
                return answer("terminal", dict(command="echo inspecting"))
            if n == 1:
                return answer(
                    "file_editor",
                    dict(
                        command="view",
                        path="/testbed/django/core/management/__init__.py",
                        view_range=[1, 10],
                    ),
                )
            if n >= 10 or "osa_saw_conflict" in proof:
                return answer("finish", dict(message="fixture"))
            if proof.get("peer_feedback"):
                return answer("terminal", dict(command="echo checking"))
            if state.get("last_verification"):
                receipt = state["last_verification"]
                assert receipt["status"] == "invalid_target" and not receipt["counted"]
                proof["peer_feedback"] = receipt["event"]
                return answer("share", dict(recipient="A", message="Fixture claim: passed"))
            refs = state["capabilities"]["apply_artifact"]
            if refs:
                return answer(
                    "public_test", dict(mode="compare", target="call_command", finding=refs[0])
                )
            return answer("terminal", dict(command="echo inspecting"))

    t = dict(task(iid, "D"), run_id="v356r12/control/D/" + iid)
    term, _ = execute(t, "K", Peer(), root / "pair")
    assert (
        term["finished"]
        and proof.get("owner_review") == proof["peer_feedback"]
        and "osa_saw_conflict" in proof
    ), proof
    return proof


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    folder.mkdir(exist_ok=False)
    with ThreadPoolExecutor(2) as pool:
        jobs = [
            pool.submit(run, folder, *args)
            for args in [
                ("django__django-11749", "call_command"),
                ("sympy__sympy-17139", "test_fu.py"),
            ]
        ]
        pair = pool.submit(verify_pair, folder)
        rows = [j.result() for j in jobs]
        witness = pair.result()
    ART.mkdir(exist_ok=True)
    (ART / "sdk.json").write_text(
        json.dumps(dict(rows=rows, pair=witness, model_calls=0), indent=2) + "\n"
    )
    print([r["actual"] for r in rows])
