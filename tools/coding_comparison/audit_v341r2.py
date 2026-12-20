"""Compare the matched B8 runs using actual requests, action receipts and official grading."""

from collections import Counter
from pathlib import Path
import hashlib
import json
import sys

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src")]
from audit_repeat_v341 import audit_wire
from flow_v341 import report, load
from retest_v341r2 import ART, PROTOCOL, PREVIOUS, write
from proworksim_coding.worker import script_command

RUN = ROOT / "runs/local-v341r2"


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def inspect(folder, seed):
    seen = {}
    calls = {}
    refs = {}
    for f in folder.glob("calls/*/*/response.json"):
        r = load(f)
        q = load(f.with_name("request.json"))
        assert q["seed"] == seed
        m = f.parents[1].name
        for msg in q["messages"]:
            if msg["role"] == "tool" and msg.get("tool_call_id"):
                seen.setdefault((m, msg["tool_call_id"]), str(msg["content"]))
        for x in r["choices"][0]["message"].get("tool_calls") or []:
            try:
                args = json.loads(x["function"]["arguments"])
            except (TypeError, ValueError):
                continue
            if not isinstance(args, dict):
                continue
            ident = (m, x["id"])
            calls[ident] = (x["function"]["name"], args)
            refs[ident] = r["id"]
    events = load(folder / "timeline.json")
    cut = next(e["event_id"] for e in events if e["event_type"] == "resume")
    conversions = {}
    for e in events[cut:]:
        for obj in e.get("script_commands", []):
            key = e["actor"], obj["call"]
            cmd = calls[key][1]["command"]
            assert obj["original"] == sha(cmd) and obj["executed"] == sha(script_command(cmd))
            conversions[obj["call"]] = dict(
                actor=e["actor"], event=e["event_id"], exit_codes=e["exit_codes"]
            )
    counts = Counter()
    evidence = []
    for pair, (name, args) in calls.items():
        feedback = seen.get(pair, "")
        if name == "share" and "version" in args:
            counts["version_sent_as_claim"] += 1
        if name not in ("share", "terminal"):
            continue
        if name == "terminal" and script_command(args.get("command")):
            counts["script_pairs"] += 1
        for code, marker in [
            ("missing_file", "can't open file"),
            ("setup_error", "ImproperlyConfigured:"),
            ("multi_rejected", "Cannot execute multiple commands at once."),
            ("schema_error", "Error validating tool"),
            ("delivery_refused", "No delivery."),
        ]:
            if marker in feedback:
                counts[code] += 1
                evidence.append(dict(code=code, actor=pair[0], call=pair[1], response=refs[pair]))
    return dict(observed=counts, converted=conversions, receipts=evidence)


def main():
    p = load(PROTOCOL)
    old = load(PREVIOUS)
    assert all(
        p[k] == old[k]
        for k in ("identity", "remaining_each", "order", "model", "revision", "operation", "seed")
    )
    results = {}
    for name, root, protocol in (
        ("before", ROOT / "runs/local-v341r1", PREVIOUS),
        ("after", RUN, PROTOCOL),
    ):
        log = list(map(json.loads, (root / "progress.jsonl").read_text().splitlines()))
        assert log[-1]["event"] == "finished"
        results[name] = {}
        for iid, arm in p["jobs"]:
            d = report(arm, protocol=protocol, work=root)
            assert d["token_gap"] == 0 and d["terminal"]["tokens"] <= p["remaining_each"]
            times = {e["event"]: e["time"] for e in log if e.get("arm") == arm}
            d.update(
                generation_seconds=round(times["generate_end"] - times["generate"], 2),
                wire=audit_wire(root, p, arm),
                diagnostic=inspect(root / "generation" / arm / iid, p["seed"]),
            )
            results[name][arm] = d
            print(
                name,
                arm,
                d["usage"],
                d["generation_seconds"],
                d["official"],
                d["terminal"]["tree"][:10],
                d["diagnostic"]["observed"],
                d["peer_returns"],
            )
    write(ART / "audit.json", results)


if __name__ == "__main__":
    main()
