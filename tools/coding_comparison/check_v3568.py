"""No-inference SDK acceptance with real cold restores and a rejection recovery."""

from check_v354_sdk import Script, answer, check_surface
from native_v3562 import task_for
from contrast_v3568 import prefix, arm
from pathlib import Path

from concurrent.futures import ThreadPoolExecutor
import json
import sys
from jsonschema import Draft7Validator


class Probe(Script):
    def __init__(self, k, used, passive=False):
        self.passive = passive
        super().__init__(used)
        self.k = k

    def __call__(self, m, wire):
        assert m == "A"
        self.used += 100
        self.calls[m] += 1
        i = self.calls[m]
        s = check_surface(wire)
        api = {t["function"]["name"]: t["function"]["parameters"] for t in wire["tools"]}
        if self.k == "start":
            assert not s.get("pending_comparison")
            if i == 1:
                return answer("terminal", dict(command="head -2 django/forms/fields.py"))
            assert i == 2
            return answer(
                "record_evidence",
                dict(
                    source=s["own_recent_sources"][0]["event"],
                    expected="original",
                    observation="prefix marker",
                    hypothesis="unknown",
                ),
            )
        payload = json.dumps(wire)
        assert "prefix marker" in payload and "record_evidence" not in api
        assert ("report marker" in payload) == (self.k in ("C1", "C2"))
        assert ("attachment marker" in payload) == (self.k == "C2")
        assert ("negative marker" in payload) == (self.k == "C3")
        if i == 1:
            self.menu = sorted(api)
        if self.passive:
            assert "assess_finding" not in api
            return answer("finish", dict(message="finished"))
        if self.k != "C0" and i < 3:
            if i == 2:
                assert "INVALID_FINDING" in payload or "INVALID_EXTRA_FIELD" in payload
            a = dict(finding="F1", decision="defer", changed=False, observation="uncertain")
            assert Draft7Validator(api["assess_finding"]).is_valid(a)
            if i == 1 or self.k == "C3":
                if self.k == "C1":
                    a["undeclared"] = 42
                else:
                    a["finding"] = "F1 and text"
            return answer("assess_finding", a)
        assert "assess_finding" not in api
        return answer("finish", dict(message="end control"))


def run(path):
    task = task_for("django__django-11880", "A1", "ABCD")
    task.update(run_id="owner-script")
    packet = dict(
        head=task["actor_head"],
        report="report marker",
        challenge="negative marker",
        source=["attachment marker"],
    )
    p = prefix(task, Probe("start", 0), path / "common")

    def one(k):
        passive = k.startswith("C")
        cond = k if passive else "C" + k[1:]
        model = Probe(cond, 5000000 - p["remaining"], passive)
        r, t = arm(dict(task, passive_evidence=passive), p, packet, cond, model, path / k)
        assert r["finished"]
        notes = [e for e in t.events if e["event_type"] == "assessment_note"]
        errors = [
            e["error"]["error_code"] for e in t.events if e["event_type"] == "evidence_rejected"
        ]
        assert len(notes) == int(k in ("T1", "T2"))
        assert len(errors) == {"T1": 1, "T2": 1, "T3": 2}.get(k, 0)
        return dict(
            arm=k, errors=errors, notes=len(notes), tree=r["tree"], menu=model.menu, submitted=True
        )

    with ThreadPoolExecutor(2) as pool:
        rows = list(pool.map(one, ["C0", "C1", "C2", "C3", "T1", "T2", "T3"]))
    assert len({r["tree"] for r in rows}) == len({tuple(r["menu"]) for r in rows[:4]}) == 1
    return dict(model_calls=0, rows=rows)


if __name__ == "__main__":
    path = Path(sys.argv[1])
    path.mkdir(exist_ok=False)
    report = run(path)
    out = Path(__file__).resolve().parents[2] / "artifacts/local-v3567/sdk.json"
    out.write_text(json.dumps(report, indent=2) + "\n")
    print([(r["arm"], r["errors"]) for r in report["rows"]])
