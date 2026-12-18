"""Compare the same SDK script against two fixed source revisions, one process per revision."""

from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
DEST = ROOT / "artifacts/coding-surface-r3/audit"
REVISIONS = {
    "v331": "41c9f0efaeb510f95f2890f3ec0bc93b4ab47690",
    "v332": "ddb552210f72ffb329cb971c05237c3bd0b3a736",
}


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def load_revision(key, tmp):
    import proworksim

    # The two snapshots differ in a small subset of modules, none of which derives paths
    # from __file__. Keep the normal location of the remaining code and runtime resources.
    rev = REVISIONS[key]
    for path in git("diff", "--name-only", rev, "--", "src/proworksim").decode().splitlines():
        if not path.endswith(".py") or not git("ls-tree", rev, "--", path):
            continue
        assert Path(path).parent == Path("src/proworksim")
        (tmp / Path(path).name).write_bytes(git("show", rev + ":" + path))
    proworksim.__path__.insert(0, str(tmp))
    sys.path.insert(0, str(Path(__file__).parent))
    import check_coding_surface as fixture

    assert fixture.coding.VERSION == ("coding-surface-r2" if key == "v331" else "coding-surface-r3")
    return fixture


def observe(w, rt, run):
    """Measure actual receiver calls, not base-class presence. Ignore model timing."""
    mon = sys.monitoring
    tid = mon.PROFILER_ID
    classes = type(w).__mro__[:-1]
    store = w.store
    codes = {}

    def label(cls):
        return cls.__module__.rsplit(".", 1)[-1] + "." + cls.__name__

    for cls in (*classes, *type(store).__mro__[:-1]):
        for name, fn in vars(cls).items():
            if hasattr(fn, "__code__"):
                codes.setdefault(fn.__code__, label(cls) + "." + name)
    visible = {label(c): [n for n in vars(c) if n.startswith("_action_")] for c in classes}
    steps = []
    entries = Counter()
    inside = Counter()
    active = 0

    def start(code, offset):
        nonlocal active
        obj = sys._getframe(1).f_locals.get("self")
        if obj is not w and obj is not store:
            return
        if code.co_name == "_tool_project_action":
            active += 1
        name = codes[code]
        entries[name] += 1
        if active:
            inside[name] += 1

    def end(code, offset, result):
        nonlocal active
        if sys._getframe(1).f_locals.get("self") is w:
            active -= 1

    step = rt.step
    state = store.control / "state.json"

    def watch():
        entries.clear()
        inside.clear()
        size = state.stat().st_size
        outcome = step()
        assert active == 0
        steps.append(
            dict(
                actor=outcome["worker_id"],
                tool=outcome["decision"]["action"],
                before_bytes=size,
                after_bytes=state.stat().st_size,
                step=dict(entries),
                within_dispatch=dict(inside),
            )
        )
        return outcome

    mon.use_tool_id(tid, "sdk-scope")
    mon.register_callback(tid, mon.events.PY_START, start)
    mon.register_callback(tid, mon.events.PY_RETURN, end)
    try:
        for code in codes:
            events = mon.events.PY_START
            if code.co_name == "_tool_project_action":
                events |= mon.events.PY_RETURN
            mon.set_local_events(tid, code, events)
        with patch.object(rt, "step", watch):
            run()
    finally:
        for code in codes:
            mon.set_local_events(tid, code, 0)
        mon.free_tool_id(tid)
    reached = {name.rsplit(".", 1)[0] for s in steps for name in s["step"]}
    assert steps and any(s["within_dispatch"] for s in steps)
    return dict(
        world_classes=len(classes),
        world_reached=sorted(set(visible) & reached),
        store=label(type(store)),
        store_mro=[label(c) for c in type(store).__mro__[:-1]],
        steps=steps,
    )


def main(key):
    with TemporaryDirectory() as folder:
        tmp = Path(folder)
        fixture = load_revision(key, tmp)
        local = fixture.local
        fixture.tools.install(local, 0, max_replicas=4)
        local.VERSION = "local-v330r2"
        local.configure("Q")

        class Pair(fixture.Pair):
            def control(self, w, rt, result):
                self.report = observe(w, rt, lambda: fixture.Pair.control(self, w, rt, result))

        pair = Pair()

        def schema(wire, dynamic, name, args):
            catalog = {t["function"]["name"]: t["function"]["parameters"] for t in wire["tools"]}
            fixture.Draft202012Validator(catalog[name]).validate(args)
            return name, args

        with (
            patch.object(fixture, "choose", schema),
            patch.object(fixture, "DEST", tmp),
            patch.object(local, "dump", lambda *args: None),
        ):
            fixture.sdk.test("Q", submit=True, scenario=pair)
        result = dict(
            revision=REVISIONS[key],
            scenario="scripted SDK, fixed pair, own world and store only, rt.step excludes scheduling",
            **pair.report,
        )
        DEST.mkdir(exist_ok=True, parents=True)
        (DEST / (key + ".json")).write_text(json.dumps(result, indent=2) + "\n")
        print("OK", key, len(result["steps"]), len(result["world_reached"]))


if __name__ == "__main__":
    main(sys.argv[1])
