"""Read only published runs and worker/OSA request envelopes. Never feed audit data to workers."""

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

CODE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CODE / "src"))
from proworksim_coding.review_focus import receipt_kind  # noqa: E402

OUT = CODE / "artifacts/local-v357-v362-audit"
PHASES = [
    ("357", "357r1", "357/protocol"),
    ("358A", "358a5", "358/a"),
    ("358B", "358b", "358/b"),
    ("358r1A", "358r1recover", "358r1/a"),
    ("358r1B", "358r1b", "358r1/b"),
    ("358r2A", "358r2fix/a", "358r2/a"),
    ("358r2B", "358r2fix/b", "358r2/b"),
    *[(v, v, v + "/protocol") for v in ("359", "360", "361", "362")],
]
EMPTY = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


def read(p, default=None):
    return json.loads(p.read_bytes()) if p.exists() else default


def flat(c):
    return c if isinstance(c, str) else "".join(t["text"] for t in c if t.get("type") == "text")


def dump(name, x):
    (OUT / name).write_text(json.dumps(x, ensure_ascii=False, indent=2) + "\n")


def extract(req, who, add):
    ms = req["messages"]
    system = flat(ms[0]["content"])
    if who == "OSA":
        add("osa", system)
        state = json.loads(ms[1]["content"])
        if state.get("correction"):
            add("correction", state["correction"].get("instruction"))
        return
    if not req.get("tools"):
        pre, sep, tail = system.partition("<EVENT>")
        if sep and "</EVENT>" in tail:
            add("summary", pre + "{{EVENTS}}" + tail.rsplit("</EVENT>", 1)[-1])
        else:
            add("other", ms[0]["role"])
        return
    add("system", system)
    last = flat(ms[-1]["content"])
    if not last.startswith("CURRENT ORGANIZATION\n"):
        add("other", "no organization message")
        return
    _, common, payload, guide = last.split("\n", 3)
    state = json.loads(payload)
    add("common", common)
    add("guide", guide)
    for fld in ["access", "next_action", "next_priority", "candidate_status"]:
        add(fld, state.get(fld))
    add("comparison", (state.get("independent_comparison") or {}).get("prompt"))
    add("reporting", state.get("coordination", {}).get("reporting"))
    local = flat(ms[-2]["content"])
    if local.startswith("LOCAL WORKSPACE\n"):
        area = json.loads(local.split("\n", 1)[1])
        for fld in ("verification_guide", "review_guide", "patch_note", "runner_note"):
            add(fld, area.get(fld))
    for msg in ms[2:]:
        if msg["role"] == "user":
            content = flat(msg["content"])
            if content.startswith(
                (
                    "Your text did not submit.",
                    "A finish was requested.",
                    "Your prior finish coincided",
                    "Review outstanding handoffs",
                    "A new assignment is active.",
                    "Your checkout has no changes",
                    "The SDK paused",
                    "Your prior decision",
                    "Your last action",
                )
            ):
                add("reminder", content.splitlines()[0].split("[Finding ")[0])


def main(runs):
    OUT.mkdir(exist_ok=True)
    prompts = defaultdict(lambda: defaultdict(Counter))
    records = []
    seen = set()

    def audit(phase, folder, task, arm, kind="main", source=None):
        d = source or (folder / "generation" / arm / task)
        grade = read(folder / "scores" / arm / task / "score.json", {})
        term = read(d / "terminal.json", {})
        if d.exists():
            assert d.resolve() not in seen, d
            seen.add(d.resolve())
        role_totals = Counter()
        calls = Counter()
        tokens = Counter()
        for file in sorted(d.glob("calls/*/*/request.json")):
            who = file.parents[1].name
            k = phase + "/" + arm + "/" + who

            def add(label, value):
                if isinstance(value, str) and value:
                    prompts[label][value][k] += 1

            req = read(file)
            extract(req, who, add)
            if phase == "362" and who == "OSA":
                sample = json.loads(req["messages"][1]["content"])
                if any(k["kind"] == "wait_expired" and k["event"] == 54 for k in sample["trigger"]):
                    # One actual decision packet, without issue text or any model outputs.
                    sample["original_issue"] = "{{ORIGINAL_ISSUE}}"
                    sample["original_requirements"] = {
                        k: "{{PUBLIC_EXCERPT}}" for k in sample["original_requirements"]
                    }
                    dump(
                        "osa-input-v362.json",
                        dict(user=sample, tools=req["tools"], tool_choice=req["tool_choice"]),
                    )
            calls["requests"] += 1
            resp = read(file.with_name("response.json"), {})
            u = resp.get("usage")
            if not u:
                calls["missing"] += 1
                continue
            calls["returned"] += 1
            assert u["total_tokens"] == u["prompt_tokens"] + u["completion_tokens"]
            role_totals[who] += u["total_tokens"]
            tokens.update(
                total=u["total_tokens"], inputs=u["prompt_tokens"], outputs=u["completion_tokens"]
            )
        score = grade.get("resolved")
        if kind == "main" and score is None:
            assert phase == "357"
            kind = "stopped" if calls["requests"] else "not_started"
        if kind in ("main", "diagnosis"):
            assert type(score) is bool and term["tokens"] == tokens["total"], (
                d,
                term.get("tokens"),
                tokens,
            )
        finished = bool(term.get("finished") and term.get("explicit_finish", True))
        empty = term.get(
            "empty_candidate",
            term.get("digest") == EMPTY or grade.get("reason") == "empty_candidate",
        )
        ok = score and finished and not empty if type(score) is bool else None
        ev = read(d / "timeline.json", [])
        c = Counter()
        base = next((e.get("project_version") for e in ev if e.get("project_version")), None)
        for e in ev:
            tag = e["event_type"]
            if tag == "partner_decision":
                c["decisions"] += 1
                c["invalid"] += int(e["status"] == "invalid")
                if e.get("attempt", 1) > 1:
                    c["retry"] += 1
                    c["repaired"] += int(e["status"] == "accepted")
            elif tag == "decision_window":
                c["windows"] += 1
            elif tag == "organization_result":
                c[e.get("operation") or e["status"]] += 1
            elif tag == "assignment_presented" and e["actor"] == "B" and e.get("available"):
                c["peer_readable_prompts"] += 1
            elif tag == "artifact_review" and e["actor"] == "B":
                c["reviews"] += 1
                c[receipt_kind(e, base, e["project_version"])] += 1
            elif tag in (
                "owner_recovery",
                "partner_recalled",
                "implementation_handoff",
                "attachment_reused",
            ):
                c[tag] += 1
            elif tag == "send" and e["actor"] == "B":
                c["partner_sends"] += 1
                if e.get("has_patch"):
                    c["partner_attachments"] += 1
        records.append(
            dict(
                phase=phase,
                arm=arm,
                task=task,
                kind=kind,
                source=str(d.relative_to(runs)),
                termination=term.get("termination"),
                code=score,
                finish=finished if term else None,
                empty=empty if term else None,
                delivery=ok,
                usage=tokens,
                roles=role_totals,
                calls=calls,
                events=c,
            )
        )

    for phase, name, protocol in PHASES:
        manifest = read(CODE / f"artifacts/local-v{protocol}.json")
        for task, arm in manifest["jobs"]:
            audit(phase, runs / ("local-v" + name), task, arm)
    for name in ("358r1a", "358r2a"):
        folder = runs / ("local-v" + name)
        for d in sorted(folder.glob("generation/*/*")):
            if not (d / "terminal.json").exists():
                audit(name[:-1] + "A", folder, d.name, d.parent.name, "interrupted")
    folder = runs / "local-v358r2fix/diagnostic"
    for d in folder.glob("generation/*/*"):
        audit("358r2A", folder, d.name, d.parent.name, "diagnosis")
    for arm in ("C", "D"):
        folder = runs / "v358-probe1"
        audit("358A", folder, "probe", arm, "probe", folder / arm)
    summary = []
    for p, _, _ in PHASES:
        for arm in ("S", "F", "C", "D"):
            g = [r for r in records if r["phase"] == p and r["arm"] == arm and r["kind"] == "main"]
            if not g:
                continue
            agg = {
                k: sum((Counter(x[k]) for x in g), Counter())
                for k in ("calls", "usage", "events", "roles")
            }
            summary.append(
                dict(
                    phase=p,
                    arm=arm,
                    n=len(g),
                    code=sum(r["code"] for r in g),
                    correct=sum(r["delivery"] for r in g),
                    nonempty=sum(r["finish"] and not r["empty"] for r in g),
                    mean_tokens=agg["usage"]["total"] / len(g),
                    **agg,
                )
            )
    dump("summary.json", summary)
    dump("attempts.json", records)
    dump(
        "prompts.json",
        {
            label: [dict(text=value, counts=counts) for value, counts in variants.items()]
            for label, variants in prompts.items()
        },
    )
    print(Counter(r["kind"] for r in records))
    print({k: len(v) for k, v in prompts.items()})


if __name__ == "__main__":
    main(Path(sys.argv[1]))
