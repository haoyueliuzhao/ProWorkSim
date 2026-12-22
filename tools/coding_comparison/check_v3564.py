"""C: use the actual historic candidate, live SDK and public tests only. No model, no hidden tests."""

import base64
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from check_v354_sdk import Script, answer, execute, check_surface
from native_v3562 import task_for, read

CASES = {
    "17139": ("V137", "sympy/simplify/tests/test_fu.py", "sympy/simplify/fu.py"),
    "24562": ("V736", "sympy/core/tests/test_numbers.py", "sympy/core/numbers.py"),
    "7910": ("V359", "tests/test_ext_napoleon.py", "sphinx/ext/napoleon/__init__.py"),
    "18211": ("V245", "sympy/core/tests/test_relational.py", "sympy/core/relational.py"),
}


class Review(Script):
    def __init__(self, raw, tree, target, path):
        super().__init__()
        self.tree, self.target, self.path = tree, target, path
        self.patch = base64.b64encode(raw).decode()
        self.review = None
        self.seen = False
        self.stale = False

    def __call__(self, m, wire):
        self.used += 100
        self.calls[m] += 1
        n = self.calls[m]
        assert n < 95, (m, self.calls)
        v = check_surface(wire)
        area = json.loads(wire["messages"][-2]["content"].split("\n", 1)[1])
        menu = {t["function"]["name"] for t in wire["tools"]}
        if n <= 2:
            assert (
                not v["capabilities"]["share"]
                and not area.get("review_targets")
                and "active_products" not in v
            )
            if n == 1:
                assert "record_evidence" not in menu
                return answer("terminal", dict(command="head -n 2 " + self.path))
            assert "record_evidence" in menu
            return answer(
                "record_evidence",
                dict(
                    source=v["own_recent_sources"][0]["event"],
                    expected="Preserve issue requirements",
                    observation="Source inspected",
                    hypothesis="Unknown",
                ),
            )
        if m == "A":
            if n == 3:
                assert "share" in menu
                return answer(
                    "terminal",
                    dict(command="echo " + self.patch + " | base64 -d | git apply --binary -"),
                )
            assert self.seen or v["current_tree"] == self.tree
            if v.get("version_reviews"):
                rev = v["version_reviews"][-1]
                assert rev["tree"] == self.tree and rev["reviewer"] == "B"
                if not self.seen:
                    assert rev["current"] and rev["result"]["reference"]["tree"] != self.tree
                    self.seen = True
                    return answer("terminal", dict(command="echo stale > pws_sdk_drift"))
                assert not rev["current"]
                self.stale = True
                return answer("finish", dict(message="End the version control."))
        elif self.review:
            if n == self.review + 1:
                return answer(
                    "public_test", dict(mode="compare", finding=self.fid, target=self.target)
                )
            if n == self.review + 2:
                return answer(
                    "share",
                    dict(recipient="A", message="Review complete, refer to the versioned result."),
                )
            return answer("finish", dict(message="End review."))
        elif area.get("review_targets"):
            self.fid = next(iter(area["review_targets"]))
            assert area["review_targets"][self.fid]["tree"] == self.tree
            assert "public_test" in menu and area["checkout_tree"] != self.tree
            self.review = n
            return answer(
                "terminal", dict(command="git show " + self.tree + ":" + self.path + " >/dev/null")
            )
        return answer("terminal", dict(command=f"echo poll-{m}-{n} && sleep 2"))


def run(number):
    key, target, path = CASES[number]
    orig = next(Path("runs/local-v356r2/generation/A2_356").glob("*-" + number))
    old = read(orig / "organization.json")["registry"]["items"][key]
    task = task_for(orig.name, "A1", "ABCD")
    assert old["base"] == task["base_tree"]
    task.update(evidence_arm="B2", run_id="cpu-" + number)
    model = Review(
        (orig / "patches" / (old["digest"] + ".diff")).read_bytes(), old["tree"], target, path
    )
    with TemporaryDirectory() as tmp:
        d = Path(tmp) / "control"
        try:
            term, t = execute(task, "K", model, d)
            assert term["finished"] and model.seen and model.stale
            events = t.events
            reviews = [e for e in events if e["event_type"] == "artifact_review"]
            (rev,) = reviews
            assert any(
                e["event_type"] == "review_presented"
                and e["actor"] == "A"
                and e["source_event"] == rev["event_id"]
                and e["request"]
                for e in events
            )
            assert rev["result"]["tests"] and rev["result"]["reference"]["tests"]
            assert rev["result"]["status"] in {"passed", "failed"}
            assert rev["result"]["reference"]["status"] in {"passed", "failed"}
            b = [e for e in events if e["actor"] == "B" and e["event_type"] == "action"]
            assert all(x["project_version"] == task["base_tree"] for x in b)
            assert b[model.review - 1]["exit_codes"] == [0]
            assert len([e for e in events if e["event_type"] == "initial_assessment"]) == 2
            assert [
                json.loads(x)["event_id"] for x in (d / "events.jsonl").read_text().splitlines()
            ] == list(range(1, len(events) + 1))
            return dict(
                task=orig.name,
                source=key,
                tree=old["tree"],
                patch=old["digest"],
                read_full_file=True,
                isolated=True,
                masked_first=True,
                review=rev["result"],
                visible_to_owner=True,
                stale_excluded=True,
                submitted=True,
            )
        except Exception:
            for f in d.glob("*.log"):
                print(f.name, f.read_text(errors="replace")[-850:], file=sys.stderr)
            raise


if __name__ == "__main__":
    with ThreadPoolExecutor(2) as pool:
        print(
            json.dumps(
                dict(model_calls=0, controls=list(pool.map(run, sys.argv[1:] or CASES))), indent=2
            )
        )
