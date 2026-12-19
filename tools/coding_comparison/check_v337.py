"""No model invocation. Use real pre-activation inputs, old receipts and synthetic stream controls."""

import json
import sys
from types import SimpleNamespace
from tempfile import TemporaryDirectory
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import decision_v336b as revised
import run_local_v336 as old
from proworksim.software_stream_retention_v276 import Reader
from proworksim.software_team_v337 import count_evidence


def reply(**args):
    fn = dict(name="activate_organization", arguments=json.dumps(args))
    return dict(
        choices=[dict(finish_reason="tool_calls", message=dict(tool_calls=[dict(function=fn)]))]
    )


def check():
    for site in old.read(old.PROTOCOL)["sites"]:
        both, opts = old.inputs(site)
        for data in both:
            options = revised.options_for(data, opts)
            citations = revised.citations(data)
            wire = revised.wire(data, options)
            assert (
                wire["tools"][0]["function"]["parameters"]["properties"]["citation"]["enum"]
                == citations
            )
            choice = dict(choice="ABSTAIN")
            good, bad = revised.parse(
                reply(decision=choice, review=opts["review"][0], citation="F99|conflict"),
                data,
                options,
            )
            assert list(bad) == ["citation"] and good["choice"] == "ABSTAIN"
            repair = revised.wire(data, options, good, bad)
            assert repair["tools"][0]["function"]["parameters"]["required"] == ["citation"]
            ok, errors = revised.parse(reply(citation=citations[-1]), data, options, good, bad)
            assert not errors and ok["choice"] == "ABSTAIN"
            try:
                revised.parse(reply(choice="KEEP", citation="NONE"), data, options, good, bad)
            except ValueError:
                pass
            else:
                raise AssertionError("changed locked field")
    records = []
    for group, step in [("generation/Q-D", 132), ("generation-319/Q-I", 58)]:
        traj = old.read(old.PARENT / group / "django__django-11206/episode/boundary.json")
        row = traj["outcomes"][step - 1]["response"]["result"]["versioned_test"]
        obs = count_evidence(row)
        assert obs["assertion_without_named_cases"] and obs["runner_failures"] == 7
        assert not count_evidence(dict(row, diagnostic={"state": "COLLECTION_ERROR"}))[
            "assertion_without_named_cases"
        ]
        records.append(dict(group=group, step=step, **obs))
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "report"
        start = (
            json.dumps(
                dict(
                    event="start",
                    token="local",
                    run_id="abc",
                    pgid=123,
                    pid=124,
                    version="v141-session-bound-framework-observer-r1",
                    framework="pytest",
                )
            ).encode()
            + b"\n"
        )
        path.write_bytes(start + b'{"event":"end","data":"' + b"a" * 2**22)
        Path(str(path) + ".progress").touch()
        proc = SimpleNamespace(pid=123)
        r = Reader("test")
        r.poll(path, "local", proc, True)
        assert not r.problem and r.root_offset == len(start)
        with path.open("ab") as f:
            f.write(b'"}\n')
        r.poll(path, "local", proc, True)
        assert not r.problem and r.root_offset == path.stat().st_size
        with path.open("ab") as f:
            f.write(start)
        r.poll(path, "local", proc, True)
        assert "ambiguous" in r.problem
        path.write_bytes(start)
        r = Reader("test")
        r.poll(path, "local", proc, True)
        path.write_bytes(b"")
        r.poll(path, "local", proc, True)
        assert r.problem
    print(
        json.dumps(
            dict(
                django=records,
                paired_inputs=16,
                large_split_record=True,
                duplicate_root_rejected=True,
                truncation_rejected=True,
                model_calls=0,
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    check()
