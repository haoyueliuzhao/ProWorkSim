"""A bounded verification-only task: develop and execute two public checks on an already locked product."""

import ast
import fcntl
import json
from pathlib import Path
import re
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ROOT, account, digest, read, rel, save
from validate_adaptation_decisions import DecisionClient
from initial_budget_v266 import usage
from proworksim import software_repair_verification as repair
from proworksim import software_public_regressions as regressions
from proworksim.software_public_probe_examples import usage_examples
from proworksim.software_osa_decision_v263 import request as model_request
from proworksim.repository_sources_v054 import tree_manifest
from close_organization_admission_v273_2 import bundle
from verify_public_repair_probe import ART, GEN, TASK, PATH, PRIOR, GOAL
import run_managed_coding as managed

LANE = "osa-public-repair-test-design-v276-2"
D = GEN / "test-design"
LABEL = re.compile(r"test_[A-Za-z0-9_]{1,90}\Z")
SYSTEM = (
    "You are writing a public behavioral regression check for a repository bug. The product candidate is locked. "
    "Your only deliverable is two pytest tests, any necessary test-local imports and helpers, appended to the indicated public test module. "
    "Use the repository's actual issue entry and setting, with the same fixture and observable for the reported input and working positive control. "
    "If two versions can print the same answer while doing different work, measure the requested operation directly while invoking the public entry. "
    "Any probe of real computation must delegate to the real implementation or passively count it; mocking a returned product result would invalidate the check. "
    "Make each final observable assertion in its named test. Use the supplied original public examples and symbols to choose the method yourself. "
    "Do not change product code, weaken an existing check or inspect previous solutions, scores, git history or the environment outside the test. Return the complete addition."
)
schema = dict(
    type="object",
    additionalProperties=False,
    properties={
        k: {"type": "string"} for k in ("source", "target_node", "control_node", "observable")
    },
    required=["source", "target_node", "control_node", "observable"],
)


def materials(spec):
    original = read(ROOT / spec["episode"] / "actor/initial-tree.json")["files"]
    frozen = bundle(ROOT / spec["episode"], spec["source"], spec["tree"])["files"]
    old = regressions.test_definitions(original[PATH])
    fn = ast.parse(frozen[PATH])
    tests = [
        n
        for n in fn.body
        if isinstance(n, ast.FunctionDef)
        and n.name.startswith("test_")
        and old.get(n.name) != ast.dump(n)
    ]
    helpers = {
        n.name: n
        for n in fn.body
        if isinstance(n, ast.FunctionDef) and not n.name.startswith("test_")
    }
    for name in sorted(
        {
            c.func.id
            for n in tests
            for c in ast.walk(n)
            if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)
        }
    ):
        if name in helpers:
            tests.append(helpers[name])
    concrete = []
    for e in usage_examples(original, GOAL["route"]):
        lines = original[e["path"]].splitlines()
        a = max(min(e["public_call_line"], e["option_line"]) - 3, 0)
        b = min(len(lines), max(e["public_call_line"], e["option_line"]) + 4)
        concrete.append(dict(**e, original_usage="\n".join(lines[a:b])))
    imported = set()
    for n in fn.body:
        if isinstance(n, ast.ImportFrom) and n.module:
            for name in n.names:
                path = "/".join((n.module + "." + name.name).split(".")) + ".py"
                if path in original:
                    imported.add(path)
    symbols = {}
    for f in sorted(imported):
        tree = ast.parse(original[f])
        symbols[f] = [
            (n.name, ast.unparse(n.args))
            if isinstance(n, ast.FunctionDef)
            else (n.name, [m.name for m in n.body if isinstance(m, ast.FunctionDef)])
            for n in tree.body
            if isinstance(n, (ast.ClassDef, ast.FunctionDef))
        ]
    return dict(
        task=TASK,
        public_issue=read(ROOT / spec["episode"] / "actor/source-manifest.json")["tasks"][0][
            "problem_statement"
        ],
        append_to=PATH,
        original_test_imports=[
            ast.unparse(n) for n in fn.body if isinstance(n, (ast.Import, ast.ImportFrom))
        ],
        available_module_constants=[
            ast.unparse(n)[:550]
            for n in fn.body
            if isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id.isupper() for t in n.targets)
        ][:35],
        prior_member_checks=[ast.get_source_segment(frozen[PATH], n) for n in tests],
        examples=concrete,
        public_symbols_in_imported_modules=symbols,
        configuration_source=GOAL["route"]["ini"],
        observation_scope="An actual in-process call to the reported public API or its direct CLI, through the issue's configuration. Independent scored checks use the same test source on both products.",
    )


def plan():
    f = ART / "test-design-protocol.json"
    if f.exists():
        return read(f)
    spec = read(ART / "qualification-protocol.json")["case"]
    material = materials(spec)
    save(D / "material.json", material)
    p = dict(
        phase="Separate single-author verification-design diagnostic; no historical or current official score, no change to either team world.",
        specimen=spec["source"],
        tree=spec["tree"],
        input=rel(D / "material.json"),
        input_sha256=digest(D / "material.json"),
        max_calls=2,
        team_tokens=60000,
        public_test_rounds=2,
        ceiling=read(PRIOR / "protocol.json")["spending_ceiling"],
        rule="One proposed pair. At most one complete replacement if it falls short or cannot execute, after actual public diagnostics. Preserve both attempts, their costs and original sources. Count no generated result without an isolated native comparison.",
        prompt=SYSTEM,
        source=digest(__file__),
    )
    save(f, p)
    return p


def verify(spec, text, names, slot):
    home = D / slot
    src = bundle(ROOT / spec["episode"], spec["source"], spec["tree"])
    if any(not LABEL.fullmatch(n) for n in names) or len(set(names)) != 2:
        raise ValueError("Two distinct test names required")
    parsed = ast.parse(text)
    funcs = [n.name for n in parsed.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    if len(set(funcs)) != len(funcs) or not set(names) <= set(funcs):
        raise ValueError("Named test definitions are missing or duplicated")
    orig = ast.parse(src["files"][PATH])
    orig_names = {
        n.name
        for n in orig.body
        if isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef))
    }
    if set(funcs) & orig_names:
        raise ValueError("Define independent test/helper names and preserve pre-existing behavior")
    files = {**src["files"], PATH: src["files"][PATH] + "\n\n" + text + "\n"}
    request = read(ROOT / spec["episode"] / "public-test-rpc/test-0001/request.json")
    tree = tree_manifest(files, src["entry_metadata"])["tree_sha256"]
    actor = managed.ComparedActor(spec["row"], home / "actor")
    try:
        actor.start()
        dl = managed.runtime.first.M.DispatchDeadline(soft_seconds=240, hard_seconds=300)
        actor.bind_deadline(dl)
        actor.world = SimpleNamespace(
            scheduled_member="member_001", live_members=lambda: ("member_001",)
        )
        selection = dict(kind="pytest", targets=[PATH], keyword=" or ".join(names))
        resp = actor.test(
            files=files,
            entry_metadata=src["entry_metadata"],
            request={
                **request,
                "actor_id": "member_001",
                "call_index": 1,
                "tree_sha256": tree,
                "source_reference": {"object_id": "test-design-candidate", "version_id": tree},
                "public_test_selection": selection,
                "hard_deadline_monotonic": dl.hard_at,
            },
        )
        save(home / "response.json", resp)
        c = resp.get("baseline_comparison") or {}
        control = c.get("test_file_control") or {}
        original = actor.baseline["tree"]["tree_sha256"]
        proof = repair.assess(
            [dict(test_sequence=1, baseline_comparison=c, tree_hash=tree, selection=selection)],
            tree,
            repair.objective(spec["row"]),
            original,
        )
        _, errors = regressions.case_facts(resp, files)
        ref = (
            home
            / "actor/baseline-comparisons"
            / str(control.get("comparison_id"))
            / "observations.json"
        )
        rows = (control.get("repair_verification") or {}).get("cases", [])
        result = dict(
            proof=proof,
            cases=rows,
            candidate_errors=errors,
            reference_errors=read(ref)["errors"] if ref.is_file() else {},
            executed=resp["execution"]["command_executed"],
            validation=resp["execution"]["validation_status"],
            source=rel(home / "response.json"),
        )
        result["met"] = (
            proof["status"] == "demonstrated"
            and PATH + "::" + names[0] in proof["target_witnesses"]
            and PATH + "::" + names[1] in proof["positive_controls"]
        )
        if not rows:
            lines = resp["groups"]["public_repository_tests"]["output"].splitlines()
            result["collection_detail"] = [
                s[:300] for s in lines if "Error" in s or s.startswith("E ")
            ][:5]
    finally:
        actor.close()
    result["removed"] = read(home / "actor/cleanup.json")["owned_actor_removed"]
    return result


def run():
    p = plan()
    f = ART / "test-design-result.json"
    D.mkdir(parents=True, exist_ok=True)
    with (D / "lock").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if f.exists():
            return
        if digest(__file__) != p["source"] or digest(ROOT / p["input"]) != p["input_sha256"]:
            raise ValueError("Changed preregistered design input")
        spec = read(ART / "qualification-protocol.json")["case"]
        ctx = read(ROOT / p["input"])
        client = DecisionClient(D / "model", spec["row"], LANE, p["team_tokens"], p["ceiling"])
        attempts = []
        for phase in ("design", "repair"):
            stage = D / phase
            stage.mkdir(exist_ok=True)
            terminal = stage / "evaluation.json"
            if terminal.exists():
                result = read(terminal)
            else:
                wire = model_request(SYSTEM, ctx, schema, "submit_test_pair")
                wire["max_tokens"] = 4300
                body = client.ask(wire, phase)
                msg = body["choices"][0]["message"]
                calls = msg.get("tool_calls") or []
                if len(calls) != 1 or calls[0]["function"]["name"] != "submit_test_pair":
                    result = dict(met=False, error="No single structured test pair")
                else:
                    try:
                        proposal = json.loads(calls[0]["function"]["arguments"])
                        save(stage / "proposal.json", proposal)
                        result = verify(
                            spec,
                            proposal["source"],
                            [proposal["target_node"], proposal["control_node"]],
                            phase,
                        )
                    except (ValueError, SyntaxError, KeyError) as e:
                        result = dict(met=False, error=str(e)[:400])
                save(terminal, result)
            attempts.append(result)
            if result["met"]:
                break
            ctx = dict(
                public_task=read(ROOT / p["input"]),
                previous_proposal=read(stage / "proposal.json")
                if (stage / "proposal.json").exists()
                else None,
                public_result={
                    k: v
                    for k, v in result.items()
                    if k
                    in (
                        "cases",
                        "candidate_errors",
                        "reference_errors",
                        "collection_detail",
                        "error",
                        "validation",
                    )
                },
                next="Write a corrected full addition with fresh test/helper names. A target assertion must exercise and distinguish the reported behavior; a nearby working control must positively detect it.",
            )
        ledger = account()
        save(
            f,
            dict(
                met=attempts[-1]["met"],
                attempts=attempts,
                usage=usage(TASK, LANE, path=ROOT / ledger["ledger"]),
                proposals=[
                    rel(D / s / "proposal.json")
                    for s in ("design", "repair")
                    if (D / s / "proposal.json").exists()
                ],
                product_edited=False,
                team_delivery=None,
            ),
        )


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        plan()
    elif sys.argv[1:] == ["run"]:
        run()
