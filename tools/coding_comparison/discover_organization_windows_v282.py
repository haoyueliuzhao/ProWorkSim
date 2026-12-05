"""Build three disjoint, source-linked samples from published two-worker software trajectories."""

from collections import defaultdict
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from organization_learning_v280 import read, save, identity, digest
from fetch_coordination_traces_v282 import OUT, RAW, REV

SALT = "v282-independent-cooperation-windows-r1"
TARGETS = {"discovery": (20, 20, 20), "revision": (14, 13, 13), "holdout": (18, 16, 16)}
CATEGORIES = ("fixed", "critical", "transition")
PATH = re.compile(r"(?<![\w/])(?:[\w.-]+/)+[\w.-]+\.(?:py|js|go|rs|ts|cpp|h|md|toml|json)(?!\w)")
ERROR = re.compile(
    r"(?im)^(?:[\w./-]+:\s*(?:line \d+:\s*)?)?.{0,100}(?:command not found|no such file or directory|permission denied|not a git repository|could not resolve host|unmerged files|merge conflict|module not found|no module named)|^(?:fatal:|error:|CONFLICT \(|FAILED \S|ERROR collecting|E\s+\w+Error|Traceback \(most recent call last\))"
)


def command_event(message, i, actor):
    body = message.get("content")
    if not isinstance(body, str) or not body.startswith("[command]"):
        return None
    cmd, _, output = body.partition("\n")
    text = cmd.lower()
    if re.search(r"\b(?:pytest|cargo test|go test|npm test|pnpm test|unittest)\b", text):
        tool = "test"
    elif re.search(r"\bgit (?:merge|cherry-pick|rebase|pull)\b", text):
        tool = "integration"
    elif re.search(r"\bgit (?:commit|push)\b", text):
        tool = "publish"
    elif re.search(r"apply_patch|\bsed\s+-i|\btee\s|\bcat\s*>|write_text\(", text):
        tool = "edit"
    elif re.search(r"\b(?:send|task|inbox|message|claim)\b", text) and re.search(
        r"team|agent|shared", text
    ):
        tool = "coordination_command"
    elif re.search(r"\b(?:rg|grep|find)\b", text):
        tool = "locate"
    else:
        tool = "inspect"
    outcome = "recorded"
    receipt = None
    for line in output.splitlines():
        if ERROR.match(line):
            receipt = line.strip()[:230]
            lo = receipt.lower()
            outcome = (
                "missing_tool"
                if "command not found" in lo
                else "permission_denied"
                if "permission denied" in lo
                else "missing_input"
                if "no such file" in lo or "no module named" in lo
                else "merge_conflict"
                if "conflict" in lo or "unmerged" in lo
                else "failure_reported"
            )
            break
    if receipt is None and tool == "test":
        found = re.search(r"(?m)^.{0,70}\b\d+ (?:passed|failed|errors?)\b.{0,90}$", output)
        if found:
            receipt = found[0].strip()
            outcome = (
                "failure_reported"
                if re.search(r"\b[1-9]\d* (?:failed|errors?)\b", receipt)
                else "public_pass_reported"
            )
    paths = list(dict.fromkeys(PATH.findall(cmd)))[:4]
    return dict(
        id=f"{actor}:m{i}",
        actor=actor,
        tool=tool,
        outcome=outcome,
        scope=paths,
        command=cmd[:190],
        receipt=receipt,
        origin=dict(index=i, field="messages", original=identity(message)),
        version=None,
    )


def conversation_event(row, i):
    kind = row.get("kind") or row.get("channel") or "message"
    body = row.get("message", "")
    # Terminal evaluation files and per-run outcomes are deliberately never read. This is only a participant's assertion.
    return dict(
        id=f"team:c{i}",
        actor=row.get("sender"),
        tool=kind,
        outcome="participant_record",
        scope=[str(row["task_id"])] if row.get("task_id") else [],
        recipient=row.get("to") or row.get("recipient"),
        owner=row.get("owner"),
        time=row.get("timestamp"),
        statement=body[:440],
        version=None,
        origin=dict(index=i, field="conversation", original=identity(row)),
    )


def windows():
    manifest = read(OUT / "download.json")
    hashes = {r["path"]: r["sha256"] for r in manifest["sources"] if "sha256" in r}
    plan = read(OUT / "source-plan.json")
    receipts = {}
    candidates = defaultdict(list)
    for r in plan["rows"]:
        for lane, name in (
            ("agent1", "agent1_traj.json"),
            ("agent2", "agent2_traj.json"),
            ("team", "conversation.json"),
        ):
            key = r["path"] + "/" + name
            path = RAW / key
            if key not in hashes or digest(path) != hashes[key]:
                raise ValueError("Unbound source " + key)
            data = read(path)
            events = (
                [e for i, m in enumerate(data["messages"]) if (e := command_event(m, i, lane))]
                if lane != "team"
                else [conversation_event(m, i) for i, m in enumerate(data)]
            )
            receipts[key] = events

            def take(kind, start, end):
                focus = events[start:end]
                wid = identity([SALT, key, focus[0]["id"], focus[-1]["id"]])[:16]
                candidates[r["split"], kind].append(
                    dict(
                        id=wid,
                        task=r["repo"] + "/" + r["task"],
                        repo=r["repo"],
                        lane=lane,
                        source=key,
                        file_sha256=hashes[key],
                        start=start,
                        end=end,
                        focus=[v["id"] for v in focus],
                        stratum=kind,
                    )
                )

            if lane == "team":
                for i, e in enumerate(events):
                    if e["tool"] in {"create", "assign", "claim", "update", "complete", "reassign"}:
                        take("transition", max(0, i - 1), i + 1)
            else:
                for i in range(0, len(events) - 3, 6):
                    take("fixed", i, min(i + 6, len(events)))
                for i, e in enumerate(events):
                    if e["outcome"] not in {"recorded", "public_pass_reported"}:
                        take("critical", max(0, i - 1), i + 1)
    output = {}
    poolstats = {}
    for part, nums in TARGETS.items():
        used = set()
        selected = defaultdict(list)

        def add(kind, limit):
            bytask = defaultdict(list)
            for row in sorted(candidates[part, kind], key=lambda x: identity([SALT, x["id"]])):
                bytask[row["task"]].append(row)
            order = sorted(bytask, key=lambda t: identity([SALT, t]))
            for n in range(max((len(v) for v in bytask.values()), default=0)):
                for t in order:
                    if len(selected[kind]) >= limit:
                        return
                    if n >= len(bytask[t]):
                        continue
                    row = bytask[t][n]
                    ids = {(row["source"], i) for i in row["focus"]}
                    if used & ids:
                        continue
                    used.update(ids)
                    selected[kind].append(row)

        # Prioritize rare evidence. Any shortfall is disclosed and shifted to ordinary bins before labels.
        add("critical", nums[1])
        add("transition", nums[2])
        add("fixed", sum(nums) - len(selected["critical"]) - len(selected["transition"]))
        output[part] = [row for k in CATEGORIES for row in selected[k]]
        poolstats[part] = {
            k: dict(pool=len(candidates[part, k]), sample=len(selected[k])) for k in CATEGORIES
        }
        if len(output[part]) != sum(nums):
            raise ValueError(f"Insufficient distinct focused events for {part}: {poolstats[part]}")
        packets = {}
        for row in output[part]:
            raw = receipts[row["source"]]
            visible = raw[max(0, row["start"] - 5) : row["end"]]
            packets[row["id"]] = dict(
                id=row["id"],
                focus_ids=row["focus"],
                events=[{k: v for k, v in e.items() if k != "origin"} for e in visible],
                observability="Separate publisher lane. Command results are observed textual output; inter-member ordering is only known on the timestamped team log. No trusted candidate version or native OSA menu is available.",
            )
            row["references"] = [e["origin"] for e in raw[row["start"] : row["end"]]]
        save(OUT / (part + "-packets.json"), packets)
    result = dict(
        source_commit=REV,
        public_source_plan=digest(OUT / "source-plan.json"),
        windows=output,
        counts=poolstats,
        definitions=dict(
            fixed="6 observed commands, at least 4 in last bin",
            critical="key command with an observed failure/refusal plus one preceding action",
            transition="team responsibility or scheduling transition and prior team event",
        ),
        unit="Nonoverlapping focus records, separate streams and strata. Context can overlap. Repeated windows from one original task are clustered. One globally ordered team event stream only for conversation events.",
    )
    save(OUT / "panel.json", result)
    return result


def tags(e):
    return [e["tool"] + "/" + e["outcome"]]


def matches(pattern, p):
    events = p["events"]
    width = pattern["gap"]
    a, b = pattern["sequence"]
    out = []
    for i, earlier in enumerate(events):
        if a not in tags(earlier):
            continue
        for later in events[i + 1 : i + width + 2]:
            if b not in tags(later) or later["id"] not in p["focus_ids"]:
                continue
            if pattern["relation"] == "same_scope" and not set(earlier["scope"]) & set(
                later["scope"]
            ):
                continue
            if pattern["relation"] == "different_actor" and earlier["actor"] == later["actor"]:
                continue
            if pattern["relation"] == "same_actor" and earlier["actor"] != later["actor"]:
                continue
            out.append([earlier["id"], later["id"]])
    return out


def procedural():
    f = OUT / "panel.json"
    panel = read(f) if f.exists() else windows()
    p = read(OUT / "discovery-packets.json")
    rows = {v["id"]: v for v in panel["windows"]["discovery"]}
    examples = defaultdict(dict)
    for wid, v in p.items():
        for i, a in enumerate(v["events"]):
            for b in v["events"][i + 1 : i + 4]:
                if b["id"] not in v["focus_ids"]:
                    continue
                key = (
                    tags(a)[0],
                    tags(b)[0],
                    "same_scope"
                    if set(a["scope"]) & set(b["scope"])
                    else "same_actor"
                    if a["actor"] == b["actor"]
                    else "different_actor",
                )
                examples[key][wid] = [a["id"], b["id"]]
    selected = []
    for key, ex in examples.items():
        tasks = {rows[w]["task"] for w in ex}
        if len(tasks) < 2:
            continue
        selected.append(
            dict(
                sequence=list(key[:2]),
                gap=2,
                relation=key[2],
                tasks=len(tasks),
                windows=len(ex),
                example_ids=sorted(ex)[:3],
            )
        )
    selected.sort(
        key=lambda v: (
            -int(
                any(
                    s.split("/")[1]
                    not in ("recorded", "participant_record", "public_pass_reported")
                    for s in v["sequence"]
                )
            ),
            -v["tasks"],
            identity(v),
        )
    )
    save(
        OUT / "discovery-sequences.json",
        dict(
            pool=len(examples),
            replicated=len(selected),
            shortlist=selected[:16],
            labels_used=False,
            criterion="At least two real tasks. A frequent sequence is only a candidate and requires separate positive/negative adjudication.",
        ),
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["prepare"]:
        windows()
        procedural()
