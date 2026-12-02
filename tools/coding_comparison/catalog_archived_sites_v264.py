"""Check additional predecision checkpoint families for replayability and missing event types."""

from collections import Counter
from pathlib import Path
import json
import mmap

ROOT = Path(__file__).resolve().parents[2]


def load(path):
    return json.loads(path.read_bytes())


def registrations(state):
    counts = []
    with state.open("rb") as fd, mmap.mmap(fd.fileno(), 0, access=mmap.ACCESS_READ) as data:
        i = data.find(b'"agent_tools",')
        while i != -1:
            pos = data.find(b"[", i)
            width = 65536
            while True:
                try:
                    tools, _ = json.JSONDecoder().raw_decode(data[pos : pos + width].decode())
                    break
                except (json.JSONDecodeError, UnicodeDecodeError):
                    if pos + width >= len(data):
                        raise
                    width *= 2
            counts.append(len(tools))
            i = data.find(b'"agent_tools",', pos + 1)
    if not counts:
        raise ValueError(f"No saved SDK tool registrations in {state}")
    return counts


def catalog():
    known = {
        r["identity"]
        for r in load(ROOT / "artifacts/osa-decision-v263/screen.json")["screened_exact"]
    }
    primary = load(ROOT / "artifacts/osa-react-v264/protocol.json")
    current = registrations(ROOT / primary["cases"][0]["path"] / "state.json")
    assert set(current) == {57}
    required = current[0]
    records = {}
    for base in sorted((ROOT / "runs").glob("software-benchmark-v2*")):
        for directory in ("PREFIX", "COMMON"):
            for manifest in sorted(base.glob(f"*/*/{directory}/checkpoint/manifest.json")):
                cp = manifest.parent
                m = load(manifest)
                if m["identity"] in known or m["identity"] in records:
                    continue
                row = dict(
                    path=str(cp.relative_to(ROOT)), registrations=registrations(cp / "state.json")
                )
                records[m["identity"]] = row
                if set(row["registrations"]) != {required}:
                    row["finding"] = "different_saved_sdk_tool_registrations"
                    continue
                task = load(cp.parent / "result.json").get("instance_id")
                # Only read public prefix facts. Neither suffix nor evaluator inputs are opened.
                state = load(cp / "world/control/state.json")
                events = state["software_events"]
                tests = [
                    dict(
                        actor=e["actor_id"],
                        source=e.get("source_reference"),
                        passed=e.get("passed"),
                    )
                    for e in events
                    if e.get("kind") == "test" and e.get("executed")
                ]
                relations = cp.parent / "decision-state.json"
                current_conflict = (
                    load(relations).get("conflict_count") if relations.exists() else None
                )
                row.update(
                    task=task,
                    executed_tests=tests,
                    conflicts_at_cut=current_conflict,
                    public_event_types=dict(Counter(e["kind"] for e in events)),
                    declared_trigger=load(cp.parent / "eligibility.json")
                    if (cp.parent / "eligibility.json").exists()
                    else None,
                )
    return {
        "expected_registrations": required,
        "earlier_distinct_cut_count": len(known),
        "additional": records,
    }


if __name__ == "__main__":
    result = catalog()
    out = ROOT / "artifacts/osa-react-v264/prospective/additional-archive-inventory.json"
    out.write_text(json.dumps(result, indent=2) + "\n")
    print(Counter(r.get("finding", "compatible") for r in result["additional"].values()))
