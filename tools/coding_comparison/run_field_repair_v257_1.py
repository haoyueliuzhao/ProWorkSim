"""Matched repair interventions on all previously frozen B drafts and identical review feedback."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import fcntl, json, re, sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_refine_v257 as old
from proworksim import software_osa_field_repair_v257_1 as policy
from proworksim.software_fixed_organization_clone_v131 import clone_function
from jsonschema import Draft202012Validator, ValidationError

V = "osa-field-repair-v257-1"
ART = old.q.ROOT / "artifacts" / V
OUT = old.q.RUN / "generation" / V
read, save, digest = old.read, old.save, old.digest
api = clone_function(old.api, {**old.api.__globals__, "V": V, "OUT": OUT})
ARMS = "RFL"


def sources():
    return {
        str(f.relative_to(old.q.ROOT)): sha256(f.read_bytes()).hexdigest()
        for f in (
            Path(__file__).resolve(),
            Path(policy.__file__),
            Path(old.__file__),
            Path(old.policy.__file__),
            Path(old.policy.current.__file__),
        )
    }


def initial():
    return [t for t in read(old.ART / "decisions.json") if t["arm"] == "B"]


def controls(trial, wire):
    d = trial["draft"]["answer"]
    original = deepcopy(d)
    req = policy.patch_wire(wire, d, "control")
    schema = req["tools"][0]["function"]["parameters"]
    path = "/work_plan/primary_check/method"
    edit = {
        "set_fields": [
            dict(
                field=path, value="Control: compare a separately calculated result for this input."
            )
        ],
        "remove_fields": [],
    }
    new = policy.apply_edits(d, wire, edit, schema)
    copy = deepcopy(new)
    copy["work_plan"]["primary_check"]["method"] = d["work_plan"]["primary_check"]["method"]
    assert copy == d == original
    checks = {}
    for name, patch in [
        ("empty", {"set_fields": [], "remove_fields": []}),
        ("duplicate", {**edit, "set_fields": edit["set_fields"] * 2}),
        ("reselect", {**edit, "set_fields": [dict(field="/choice", value="KEEP")]}),
        (
            "change_authority",
            {**edit, "set_fields": [dict(field="/organization_graph", value="new")]},
        ),
        ("remove_required", {**edit, "remove_fields": ["/work_plan/primary_check"]}),
    ]:
        try:
            policy.apply_edits(d, wire, patch, schema)
        except (ValueError, ValidationError):
            checks[name] = "rejected"
        else:
            raise AssertionError(name)
        assert d == original
    return dict(isolated_leaf=True, original_preserved=True, negative_controls=checks)


def freeze():
    if (ART / "protocol.json").exists():
        raise ValueError("Already frozen")
    ps = read(old.ART / "protocol.json")
    ts = initial()
    assert len(ts) == 36
    cases = []
    for i, t in enumerate(ts):
        pc = next(c for c in ps["cases"] if c["task"] == t["task"])
        w = read(old.PARENT / t["task"] / "B-wire.json")
        assert digest(w) == pc["specs"]["B"]["hash"]
        cases.append(
            dict(
                task=t["task"],
                rep=t["rep"],
                state_hash=pc["state_hash"],
                stratum=pc["stratum"],
                draft_hash=digest(t["draft"]),
                review_hash=digest(t["review"]),
                wire_hash=digest(w),
                order=ARMS[i % 3 :] + ARMS[: i % 3],
            )
        )
    t = next(t for t in ts if t["draft"]["compiled"])
    ctrl = controls(t, read(old.PARENT / t["task"] / "B-wire.json"))
    save(
        ART / "protocol.json",
        dict(
            version=V,
            cap=ps["cap"],
            cases=cases,
            source_sha256=sources(),
            controls=ctrl,
            parent_results_sha256=digest(read(old.ART / "decisions.json")),
            design="All 36 v257 B drafts and their original critiques, including malformed, ACCEPT/ABSTAIN and invalid review. No outcome-based inclusion or new initial draws. R: rules only, whole repair. F/L: identical rule+review feedback, whole vs atomic leaf edits. Existing legal organizational choice is locked in every repair. Missing parseable draft uses full generation once. No reversion to a draft with a known defect. Each arm gets at most one repair. Identical wire within a decision is called once and credited to both arms.",
            grading="Same frozen v257 masked projection and public rubric; reuse only identical wire hashes. Decode unambiguous bare enum labels and one serialized grade object as predeclared. Preserve raw grades. Missing/ambiguous retained as unknown. One masked independent Codex content audit per task on a predetermined rotating condition/rep, plus inspect semantic cases.",
            gate="36 paired plans. For promotion L needs >=35 released, >=31 both released and usable, no more unsupported normal changes and no lower A1 released diagnosis than original v257 A. Also report F/L differences by state and before/after. Development test on reused drafts; a pass still requires prospective confirmation.",
            costs="At most 108 fresh repair calls and 108 fresh rating calls, <=70000 tokens booked per call at 8 yuan/M. Aggregate worst reservation 120.96 yuan, shared cap unchanged. Charge actual marginal usage and report per-condition logical end-to-end usage incl attributed old drafts and, for F/L, original critique. Do not sum shadow costs into new spend.",
        ),
    )


def execute(p):
    data = read(old.ART / "decisions.json")
    assert digest(data) == p["parent_results_sha256"]
    drafts = {(t["task"], t["rep"]): t for t in data if t["arm"] == "B"}

    def one(c):
        t = drafts[c["task"], c["rep"]]
        key = f"{t['task']}/r{t['rep']}"
        st = read(old.PARENT / t["task"] / "state.json")
        wire = read(old.PARENT / t["task"] / "B-wire.json")
        assert (digest(st), digest(wire), digest(t["draft"]), digest(t["review"])) == (
            c["state_hash"],
            c["wire_hash"],
            c["draft_hash"],
            c["review_hash"],
        )
        rows = []
        for arm in c["order"]:
            dest = OUT / "trials" / key / (arm + ".json")
            if dest.exists():
                rows.append(read(dest))
                continue
            call_ids = []

            def call(req, mode):
                identity = key + "/" + digest(req)
                call_ids.append(identity)
                return api(t["task"], "repair/" + mode, identity, req, p["cap"])

            try:
                r = policy.repair(t, arm, st, wire, call)
            except Exception as e:
                r = dict(
                    route="technical_unknown",
                    released=False,
                    final=None,
                    error=str(e)[:350],
                    mode=None,
                )
            row = dict(task=t["task"], rep=t["rep"], arm=arm, call_ids=call_ids, **r)
            save(dest, row)
            rows.append(row)
        return rows

    with ThreadPoolExecutor(12) as pool:
        rows = [r for group in pool.map(one, p["cases"]) for r in group]
    save(ART / "decisions.json", rows)


def decode(body, spec):
    obj, raw, error = old.policy.read_tool(body, "grade_plan")
    validator = Draft202012Validator(spec)
    if not error and validator.is_valid(obj):
        return obj, "strict"
    # Do not interpret narrative text or invent a missing vote.
    calls = body["choices"][0]["message"].get("tool_calls", [])
    if len(calls) != 1 or calls[0]["function"]["name"] != "grade_plan":
        return {}, "unreadable"
    parts = re.split(r'("(?:[^"\\]|\\.)*")', raw)
    for i in range(0, len(parts), 2):
        parts[i] = re.sub(r"(:\s*)(yes|no|unknown)(?=\s*[,}])", r'\1"\2"', parts[i])

    def unique(pairs):
        d = {}
        for k, v in pairs:
            if k in d and d[k] != v:
                raise ValueError("Conflicting grades")
            d[k] = v
        return d

    try:
        obj = json.loads("".join(parts), object_pairs_hook=unique)
        if isinstance(obj, dict) and set(obj) == {"plan"} and isinstance(obj["plan"], str):
            obj = json.loads(obj["plan"], object_pairs_hook=unique)
        if not isinstance(obj, dict):
            return {}, "unreadable"
        obj = {
            k: v
            for k, v in obj.items()
            if not (k in {m + "_reason" for m in old.METRICS} and isinstance(v, str))
        }
        validator.validate(obj)
        return obj, "normalized"
    except (ValueError, ValidationError, TypeError):
        return {}, "unreadable"


def grade(p):
    historic = read(old.ART / "blind-grades.json")["grades"]
    historic.update(
        {k: v["grade"] for k, v in read(old.ART / "grade-decoding-supplement.json").items()}
    )
    rows = read(ART / "decisions.json")
    jobs = {}
    mapping = {}
    strata = {c["task"]: c["stratum"] for c in p["cases"]}
    for r in rows:
        k = f"{r['task']}/r{r['rep']}/{r['arm']}"
        prop = old.project(r["final"]) if r["final"] else None
        if prop is None:
            mapping[k] = None
            continue
        state = read(old.PARENT / r["task"] / "state.json")
        wire = old.grade_wire(state, r["task"], strata[r["task"]], prop)
        ident = digest(wire)
        mapping[k] = ident
        jobs[ident] = (r["task"], wire)

    def one(ident):
        if ident in historic and "usable" in historic[ident]:
            return ident, dict(grade=historic[ident], origin="identical_historical_wire")
        task, wire = jobs[ident]
        try:
            body = api(task, "blind-grade", "grade/" + ident, wire, p["cap"])
            g, kind = decode(body, wire["tools"][0]["function"]["parameters"])
            return ident, dict(grade=g, origin=kind)
        except Exception as e:
            return ident, dict(grade={}, origin="technical_unknown", error=str(e)[:300])

    with ThreadPoolExecutor(12) as pool:
        grades = dict(pool.map(one, sorted(jobs)))
    save(ART / "blind-grades.json", dict(mapping=mapping, grades=grades))


if __name__ == "__main__":
    ART.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "control.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if sys.argv[1] == "freeze":
            freeze()
        else:
            p = read(ART / "protocol.json")
            if p["source_sha256"] != sources():
                raise ValueError("Frozen code mismatch")
            {"execute": execute, "grade": grade}[sys.argv[1]](p)
