"""Exercise both arms in the real SDK with scripted calls and no inference."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from check_native_team import Script, public_task, run
from proworksim_coding.independent import FIELDS


class Control(Script):
    cutoff = False

    def __init__(self):
        super().__init__(False)
        self.schemas = []
        self.recorded = set()

    def __call__(self, member, wire):
        assert member in ("A", "B")
        text = json.dumps(wire["messages"])
        if wire["tools"][0]["function"]["name"] == "record_analysis":
            assert "[Finding" not in text and self.count[member] == 1
            if member == "A":
                assert "SOLO_TREE" in text
            self.recorded.add(member)
            self.calls.append([member, "record_analysis"])
            fn = dict(
                name="record_analysis", arguments=json.dumps({k: "NOTE_" + member for k in FIELDS})
            )
            return dict(
                usage=dict(total_tokens=100),
                choices=[
                    dict(finish_reason="tool_calls", message=dict(tool_calls=[dict(function=fn)]))
                ],
            )
        self.schemas.append(wire["tools"])
        if self.count[member] and member in self.recorded:
            assert "NOTE_" + member in text
            assert ("NOTE_B" if member == "A" else "NOTE_A") not in text
        if member == "A" and self.count[member] == 4:
            assert "[Finding F1 from B" in text and "probe evidence" in text
        result = super().__call__(member, wire)
        fn = result["choices"][0]["message"]["tool_calls"][0]["function"]
        if fn["name"] == "share":
            args = json.loads(fn["arguments"])
            fn["arguments"] = json.dumps(dict(args, evidence="probe evidence", confidence="high"))
        return result


def check():
    task = public_task("artifacts/local-v335/protocol.json", "pydata__xarray-4687")
    results = {}
    schemas = []
    with TemporaryDirectory() as tmp:
        for arm in ["K0", "K1"]:
            dst = Path(tmp) / arm
            model = Control()
            end = run(task, arm, model, dst)
            schemas.extend(model.schemas)
            events = list(map(json.loads, (dst / "events.jsonl").read_text().splitlines()))
            shares = [x for x in events if x["kind"] == "share"]
            assert end["finished"] and end["digest"] == shares[0]["digest"] != shares[1]["digest"]
            assert [x["mode"] for x in shares] == ["explicit", "automatic_finish"]
            assert [j for x in events for j in x.get("received", [])] == ["F1", "F2"]
            assert not any(x["kind"] == "organization" for x in events)
            assert len(model.recorded) == (2 if arm == "K1" else 0)
            results[arm] = dict(
                briefs=len(model.recorded),
                received=2,
                explicit_patch_adopted=True,
                automatic_patch_adopted=False,
                tree=end["tree"],
            )
    assert all(s == schemas[0] for s in schemas)
    assert results["K0"]["tree"] == results["K1"]["tree"]
    print(
        json.dumps(
            dict(scripted=True, real_model_calls=0, same_tools=True, controls=results), indent=2
        )
    )


if __name__ == "__main__":
    check()
