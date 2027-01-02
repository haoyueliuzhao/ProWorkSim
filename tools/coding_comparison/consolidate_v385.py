"""Read-only v385/v385r run accounting. Export prompt examples, never model reasoning."""

from collections import Counter, defaultdict
from pathlib import Path
import hashlib
import json
from statistics import median

CODE = Path(__file__).resolve().parents[2]
ROOT = CODE.parent / "ProWorkSim/runs"
ART = CODE / "artifacts/local-v385"
CACHE = CODE / "runs/v385"


def read(p):
    return json.loads(p.read_bytes())


def text(m):
    c = m.get("content", "")
    return c if isinstance(c, str) else "\n".join(x.get("text", "") for x in c or [])


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def main():
    prompts = {}
    phases = {}
    systems = {}
    for tag in "cprw":
        base = ROOT / ("local-v385" + tag)
        paths = {}
        if tag in "pr":
            cfg = read((ART if tag == "p" else ART.parent / "local-v385r") / "pilot.json")
            for iid, arm in cfg["jobs"]:
                paths[cfg["pro"][iid]["code"] + "-" + arm.split("-")[0]] = (
                    base / "generation" / arm / iid
                )
        else:
            paths = {
                d.name: d
                for d in (base / ("gate" if tag == "c" else "generation")).iterdir()
                if (d / "calls").exists()
            }
        rows = {}
        fingerprints = Counter()
        for name, d in sorted(paths.items()):
            tokens = Counter()
            roles = Counter()
            calls = {}
            summaries = Counter()
            for path in sorted(d.glob("calls/*/*/response.json")):
                v = read(path)
                m = path.parent.parent.name
                w = read(path.with_name("request.json"))
                req = v["id"]
                assert req not in calls
                calls[req] = v["usage"]["total_tokens"]
                tokens["input"] += v["usage"]["prompt_tokens"]
                tokens["output"] += v["usage"]["completion_tokens"]
                roles[m] += calls[req]
                ms = w["messages"]
                system = text(ms[0]) if ms[0]["role"] == "system" else ""
                key = sha(system)
                fingerprints[m + ":" + key] += 1
                systems.setdefault(key, system)

                def record(label, fields):
                    prompts.setdefault(
                        label,
                        dict(
                            phase=tag,
                            case=name,
                            actor=m,
                            request_id=req,
                            system_sha256=key,
                            **fields,
                        ),
                    )

                if tag == "c" and m == "A":
                    record(name, dict(user=text(ms[0])))
                if tag == "w" and name == "N01":
                    sent = read(d / "sent.json")
                    assert sent["messages"] == ms
                    record(
                        "writer",
                        dict(
                            examples=ms[1:7],
                            user_keys=list(json.loads(text(ms[-1]))),
                            max_tokens=sent["max_tokens"],
                            thinking=sent["thinking_token_budget"],
                        ),
                    )
                if tag not in "pr":
                    continue
                if not system:
                    prompt = text(ms[0])
                    prefix, sep, events = prompt.partition("<EVENT>")
                    assert (
                        prefix.startswith("You are maintaining a context-aware state summary")
                        and sep
                    )
                    summaries["calls"] += 1
                    summaries["tokens"] += calls[req]
                    record(
                        "summary",
                        dict(
                            instructions=prefix.rstrip(),
                            closing="Now summarize the events using the rules above.",
                        ),
                    )
                    assert prompt.endswith(
                        prompts["summary"]["closing"]
                    ) or prompt.rstrip().endswith(prompts["summary"]["closing"])
                    continue
                if m == "OSA":
                    b = json.loads(text(ms[1]))
                    if tag == "p" and name == "C12-D+A" and b["triggers"][0]["kind"] == "start":
                        record("opening", dict(keys=list(b), advice=b.get("experience")))
                    if (
                        tag == "p"
                        and "REVISE_ASSIGNMENT" in system
                        and "ROUTE" in system
                        and "RESUME" in system
                    ):
                        record("ongoing", dict(keys=list(b)))
                    continue
                if (
                    tag == "p"
                    and name.startswith("C12-")
                    and len(ms) == 4
                    and text(ms[-1]).startswith("CURRENT ORGANIZATION")
                ):
                    org = text(ms[-1]).splitlines()
                    record(
                        name + "-" + m,
                        dict(
                            workspace=text(ms[2]),
                            header=org[1],
                            assignment=json.loads(org[2])["assignment"],
                            guide="\n".join(org[3:]),
                        ),
                    )
                if ms[-1]["role"] != "user" or not text(ms[-1]).startswith("CURRENT ORGANIZATION"):
                    continue
                org = text(ms[-1]).splitlines()
                if len(org) < 3:
                    continue
                guide = "\n".join(org[3:])
                if tag == "p" and name == "C12-D+A" and "Decide now." in guide:
                    record("closing", dict(guide=guide))
                if tag == "r" and m == "A" and '"candidate_health"' in org[2]:
                    health = json.loads(org[2]).get("candidate_health")
                    if health and health["status"] in ("regression", "reverted"):
                        record(health["status"], dict(note=health["note"]))
            assert sum(roles.values()) == sum(tokens.values())
            z = rows[name] = dict(tokens=tokens, roles=roles, calls=len(calls))
            if tag not in "pr":
                continue
            z["summaries"] = summaries
            ev = read(d / "timeline.json")
            t = read(d / "terminal.json")
            assert t["tokens"] == sum(roles.values())
            sc = read(base / "scores" / d.parent.name / d.name / "score.json")

            def events(ty):
                return [x for x in ev if x["event_type"] == ty]

            wins = events("decision_window")
            decisions = events("partner_decision")
            z.update(
                seconds=read(d / "arm.json")["seconds"],
                submitted=t["finished"] and t["explicit_finish"] and not t["empty_candidate"],
                code=sc["resolved"],
                parsed=sc["parsed"],
                targets=[
                    sc["fail_to_pass"]["total"] - len(sc["fail_to_pass"]["missing"]),
                    sc["fail_to_pass"]["total"],
                ],
                regressions=[
                    sc["pass_to_pass"]["total"] - len(sc["pass_to_pass"]["missing"]),
                    sc["pass_to_pass"]["total"],
                ],
                terminal=t["termination"],
                windows=len(wins),
                displayed=sum(bool(x["experience_ids"]) for x in wins),
                cards=Counter(c for x in wins for c in x["experience_ids"]),
                opening=decisions[0]["operation"] if decisions else None,
                operations=Counter(
                    x["operation"] if x["status"] == "accepted" else "rejected" for x in decisions
                ),
                assignments=len(events("pool_work")),
                outcomes=Counter(x["status"] for x in events("assignment_result")),
                checks=Counter(x["status"] for x in events("terminal_test")),
            )
            if tag == "p":
                a = read(CACHE / (name + ".json"))
                assert a["tokens"] == t["tokens"]
                fs = [x for x in a["findings"] if x["kind"] == "send"]
                z.update(
                    acted=sum(bool(x["actions"]) for x in a["assigned"].values()),
                    inspected=sum(bool(x["inspections"]) for x in a["assigned"].values()),
                    completed=sum(x["complete"] for x in a["assigned"].values()),
                    independent_completed=sum(
                        bool(x["inspections"]) and x["complete"] for x in a["assigned"].values()
                    ),
                    messages=len(fs),
                    presented=sum(bool(x["presented"]) for x in fs),
                    independent_start=sum(x["independent_start"] for x in fs),
                    cited=sum(bool(x.get("cited")) for x in a["decisions"]),
                    applied=[
                        dict(
                            ref=x["ref"],
                            events=x["applied"],
                            presented=x["presented"],
                            same_tree=x["tree"] == t["tree"],
                            after_tests=x["version_tests"],
                        )
                        for x in fs
                        if x["applied"]
                    ],
                )
        phases[tag] = dict(rows=rows, system_counts=fingerprints)
    windows = read(CACHE / "windows.json")
    samples = {}
    for v in read(CACHE / "writer-map.json").values():
        n = v["key"]
        w = windows[n]
        assert sum(phases["w"]["rows"][n]["roles"].values()) == v["tokens"]
        samples[n] = dict(
            task=w["case"],
            group=w["arm"],
            decision_window=w["window"],
            stratum=w["stratum"],
            displayed=bool(w["displayed"]),
            status=v["status"],
        )
    cards = {x["id"]: x["operation"] for x in read(ART / "astra.json")}
    for name, d in sorted([(k, x) for k, x in phases["p"]["rows"].items() if k.endswith("-D+A")]):
        windows_used = defaultdict(list)
        for a in read(CACHE / (name + ".json"))["decisions"]:
            if a["displayed"]:
                windows_used[a["retrieval"]].append(a)
        d["same_action_windows"] = sum(
            any(
                z["status"] in ("activated", "kept")
                and z["action"] in {cards[c] for c in z["displayed"]}
                for z in attempts
            )
            for attempts in windows_used.values()
        )
    out = dict(phases=phases, reflection=samples)
    common = systems[prompts["opening"]["system_sha256"]].split("\nKEEP {}")[0]
    menus = {k: v[len(common) :] for k, v in systems.items() if v.startswith(common)}
    static = {k: v for k, v in systems.items() if k not in menus}
    for name, data in [
        ("consolidated", out),
        (
            "prompts",
            dict(
                examples=prompts,
                system_by_sha256=static,
                osa_common=common,
                osa_suffix_by_full_sha256=menus,
            ),
        ),
    ]:
        (ART / (name + ".json")).write_text(
            json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
        )
    print(list(prompts), len(systems))
    for t in "cprw":
        v = phases[t]["rows"]
        print(
            t,
            len(v),
            sum(x["calls"] for x in v.values()),
            sum((x["tokens"] for x in v.values()), Counter()),
        )
        if t == "p":
            for a in ("S", "D0", "D+A"):
                vs = [x for k, x in v.items() if k.endswith("-" + a)]
                print(
                    a,
                    sum(x["calls"] for x in vs),
                    sum((x["roles"] for x in vs), Counter()),
                    median(x["seconds"] for x in vs),
                )


if __name__ == "__main__":
    main()
