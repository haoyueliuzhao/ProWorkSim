"""Exercise public source text through the actual OSA registry and handler."""

import json
from types import SimpleNamespace
import pytest
from pydantic import ValidationError
from proworksim_coding.public_scopes import excerpts, clean
from proworksim_coding import pool
from test_native_v3562 import timeline


def test_quotes_and_no_rebinding():
    text = """Lookup on a related key fails
### **Description**
Hi,
```python
test_should_be_ignored()
```
Example:
class Person(Model):
The result should preserve the key.
- The result should preserve the key.
Description should be optional.
"""
    selected = excerpts(text)
    assert list(selected.values()) == [
        "Lookup on a related key fails",
        "The result should preserve the key.",
        "Description should be optional.",
    ]
    old = {"R1": "Header must render", "R2": "Description", "R3": "A value is missing"}
    assert clean(old) == {"R1": old["R1"], "R3": old["R3"]}
    assert len(old) == 3


def test_pro_prefers_actual_section():
    text = """# Title
- unrelated text
## Requirements
- Description
- Empty strings should fail
- Valid inputs keep their value
## New Interfaces
- Helper name
"""
    assert list(excerpts(text, pro=True).values()) == [
        "- Empty strings should fail",
        "- Valid inputs keep their value",
    ]


@pytest.mark.parametrize("remaining", [{}, {"R3": "Field must keep its type."}])
def test_runtime_menu_and_validation(tmp_path, monkeypatch, remaining):
    from proworksim_coding import flow_runtime

    monkeypatch.setattr(flow_runtime, "execute", lambda task, *args, **kwargs: [task])
    p = dict(
        instance_id="demo",
        issue="Description\nField must keep its type.",
        requirements={"R2": "Description", **remaining},
        base_tree="base",
        actor_image="",
        actor_head="",
        public_tests=None,
    )
    task = pool.run(p, "D0", SimpleNamespace(model="test", budget=5_000_000), tmp_path)
    assert task["requirements"] == remaining and "R2" in p["requirements"]
    t = timeline()
    t.task.update(task)
    pool.opening(t)
    menu = pool.registry(t, 5_000_000)
    wire = pool.wire(menu, {"requirements": task["requirements"]})
    assert "R2" not in json.dumps(wire)
    assert "input_case=issue" in wire["messages"][0]["content"]
    for k in ["issue", *remaining]:
        spec = dict(job="cause", input_case=k)
        assert pool.make_spec(t, spec)["input_case"] == k
        menu["ADD_MEMBER"].schema.model_validate(dict(assignments=[spec]))
    bad = dict(job="cause", input_case="R2")
    with pytest.raises(ValidationError):
        menu["ADD_MEMBER"].schema.model_validate(dict(assignments=[bad]))
    with pytest.raises(ValueError, match="Unknown public scope"):
        pool.make_spec(t, bad)


def test_osa_profile_does_not_change_worker_sampling(tmp_path):
    from proworksim_coding.model import Local

    records = []

    class Stub(Local):
        def post(self, path, body):
            if path == "/tokenize":
                return dict(count=16)
            records.append(body)
            return dict(id="stub", model=self.model, usage=dict(total_tokens=18))

    payload = {"messages": [{"role": "user", "content": "test"}], "max_tokens": 256}
    normal = Stub(None, tmp_path, seed=38301)
    probe = Stub(tmp_path / "private.sock", tmp_path, seed=38301, isolated_osa=True)
    for client, member in [(normal, "OSA"), (probe, "A"), (probe, "OSA"), (probe, "OSA")]:
        client(member, payload)
    assert records[0] == records[1]
    assert records[0]["temperature"] == 1 and "cache_salt" not in records[0]
    assert records[2]["cache_salt"] != records[3]["cache_salt"]
    assert all(
        {k: v for k, v in x.items() if k != "cache_salt"} == dict(records[0], temperature=0)
        for x in records[2:]
    )


def test_invalid_decisions_never_count_as_repeatable(monkeypatch):
    from pathlib import Path

    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[1] / "tools/coding_comparison")
    )
    from readout_v384 import score

    invalid = dict(status="schema", decision="null", answer="x")
    assert score([invalid] * 3)["stable"] == 0
    valid = dict(status="valid", decision="KEEP", answer="x")
    s = score([valid, dict(valid, answer="y"), valid])
    assert s["stable"] == 1 and s["strict"] == 0


def test_one_slot_per_socket_and_release_after_failure(tmp_path):
    import fcntl
    from proworksim_coding.model import Local

    client = Local(tmp_path / "server.sock", tmp_path, isolated_osa=True)
    other = Local(tmp_path / "other.sock", tmp_path, isolated_osa=True)
    with client._inference_slot("A"), client._inference_slot("B"), other._inference_slot("OSA"):
        with (tmp_path / "server.sock.osa.lock").open("r+") as fd:
            with pytest.raises(BlockingIOError):
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    with pytest.raises(RuntimeError):
        with client._inference_slot("OSA"):
            with (tmp_path / "server.sock.osa.lock").open("r+") as fd:
                with pytest.raises(BlockingIOError):
                    fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            raise RuntimeError("inference failed")
    with (tmp_path / "server.sock.osa.lock").open("r+") as fd:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
