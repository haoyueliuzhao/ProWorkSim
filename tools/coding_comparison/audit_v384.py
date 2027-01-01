"""Rebuild the v381-v384 audit index from archived local requests; no inference."""

from pathlib import Path
from collections import Counter, defaultdict
import json, csv, hashlib

CODE = Path(__file__).resolve().parents[2]
DATA = CODE.parent / "ProWorkSim" / "runs"
OUT = CODE / "artifacts/local-v384"


def load(p):
    return json.loads(p.read_bytes())


def art(v, name):
    return load(CODE / f"artifacts/local-v{v}/{name}.json")


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def save_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def calls():
    for stage, role in [("m", "M9"), ("t", "M9"), ("o", "OSA")]:
        for req in sorted(
            (DATA / f"local-v381{stage}/generation/{role}").glob("*/calls/*/*/request.json")
        ):
            yield 381, stage, req.parents[3].name, req, req.with_name("response.json")
    for v, run in [(382, "382m"), (383, "383r")]:
        for req in sorted((DATA / f"local-v{run}/generation").glob("*/*/sent.json")):
            (res,) = req.parent.glob("calls/*/*/response.json")
            yield v, req.parent.parent.name, req.parent.name, req, res
    for req in sorted((DATA / "local-v384m").glob("Z*/Z*/sent.json")):
        yield 384, "stable", req.parent.name, req, req.with_name("response.json")
    for req in sorted((DATA / "local-v384v").glob("Z*/calls/OSA/*/request.json")):
        yield 384, "menu", req.parents[3].name, req, req.with_name("response.json")


def build():
    systems = {}
    menus = {}
    demos = {}
    rows = []
    labels = {}
    groups = defaultdict(Counter)
    seen = set()
    for v, stage, key, req, res in calls():
        x = load(req)
        y = load(res)
        u = y["usage"]
        assert (v, stage, key) not in seen
        seen.add((v, stage, key))
        m = x["messages"]
        role = "OSA" if x.get("tools") else "writer"
        system = m[0]["content"]
        treatment = ""
        if role == "OSA":
            base, sep, tail = system.partition("\nKEEP {}")
            assert sep
            menu = sep[1:] + tail
            sid = systems.setdefault(
                base, "O" + str(1 + sum(k.startswith("O") for k in systems.values()))
            )
            mid = menus.setdefault(menu, f"M{len(menus) + 1:02}")
            body = json.loads(m[-1]["content"])
            hints = body.get("experience", [])
            treatment = "none" if not hints else ("full" if "action" in hints[0] else "no_action")
            if v in (381, 382, 383):
                labels[v, key] = body["requirements"]
        else:
            sid = systems.setdefault(
                system, "W" + str(1 + sum(k.startswith("W") for k in systems.values()))
            )
            mid = ""
            if len(m) > 2:
                assert len(m) == 8
                demos[json.dumps(m[1:-1], ensure_ascii=False)] = "examples"
        group = (
            stage
            if v != 384 or stage != "stable"
            else ("prime" if "-00-" in key else "target" if key[:3] == key[-3:] else "background")
        )
        cost = dict(
            input=u["prompt_tokens"],
            output=u["completion_tokens"],
            total=u["total_tokens"],
            cached=(u.get("prompt_tokens_details") or {}).get("cached_tokens", 0),
            thinking=(u.get("completion_tokens_details") or {}).get("reasoning_tokens", 0),
        )
        assert cost["total"] == cost["input"] + cost["output"]
        groups[v, group].update(cost)
        groups[v, group]["n"] += 1
        rows.append(
            dict(
                version=v,
                phase=group,
                case=key,
                role=role,
                system=sid,
                menu=mid,
                experience=treatment,
                system_sha256=digest(system),
                seed=x["seed"],
                temperature=x["temperature"],
                **cost,
            )
        )
    assert Counter(r["version"] for r in rows) == {381: 106, 382: 292, 383: 252, 384: 222}
    assert len(demos) == 1
    audit = dict(
        by_stage={f"{v}-{k}": t for (v, k), t in groups.items()},
        totals=sum(groups.values(), Counter()),
        headings={},
    )
    save_csv(OUT / "audit-calls.csv", rows)
    collection = dict(
        systems={k: s for s, k in systems.items()},
        menus={k: s for s, k in menus.items()},
        examples=json.loads(next(iter(demos))),
    )
    (OUT / "audit-prompts.json").write_text(
        json.dumps(collection, ensure_ascii=False, indent=2) + "\n"
    )
    for v in (381, 382, 383):
        cases = {}
        for (vv, k), refs in labels.items():
            if vv == v:
                cases[k[:3]] = refs
        if v == 381:
            actions = art(v, "decisions")["rows"]
        else:
            actions = art(v, "actions")
            scope = art(v, "scope")
        hits = {}
        for k, a in actions.items():
            op = a["action" if v == 381 else "proposal"]
            if not op or op["operation"] not in ("REVISE_ASSIGNMENT", "ADD_MEMBER"):
                continue
            args = op["arguments"]
            refs = cases[k[:3]]
            bad = [
                p["input_case"]
                for p in args.get("assignments", [args])
                if refs.get(p["input_case"], "").strip().casefold() == "description"
            ]
            if bad:
                uid = None if v == 381 else scope["cases"].get(k)
                hits[k] = (bad, [scope[review][uid]["fit"] for review in "ab"] if uid else [])
        audit["headings"][v] = dict(
            cases=len(cases),
            affected_windows=sum(
                any(t.strip().casefold() == "description" for t in m.values())
                for m in cases.values()
            ),
            actions=hits,
        )
    for row in rows:
        prompt = collection["systems"][row["system"]]
        if row["menu"]:
            prompt += "\n" + collection["menus"][row["menu"]]
        assert digest(prompt) == row["system_sha256"]
    (OUT / "audit-summary.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n")
    print(audit["totals"])


if __name__ == "__main__":
    build()
