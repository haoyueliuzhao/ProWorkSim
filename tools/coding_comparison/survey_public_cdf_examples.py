"""Check every CDF invocation actually printed in the public issue on three frozen product trees."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import ast
import sys
import textwrap

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from proworksim import software_public_example_graph as examples
from proworksim import software_public_regressions as public
from proworksim.repository_sources_v054 import tree_manifest
from close_organization_admission_v273_2 import changes, bundle
from prepare_initial_panel_v266 import ROOT, read, save
from run_managed_coding import Actor, runtime
import diagnose_public_abc_v273_4 as prior

ART = prior.ART / "all-public-examples"
GEN = prior.GEN / "all-public-examples"
PLAN = ART / "protocol.json"
PATH = "sympy/stats/tests/test_pws_public_example_survey.py"
# Bound the source parser to the public issue's distribution constructors and numerical literals.
NAMES = {
    "Arcsin",
    "Dagum",
    "Erlang",
    "Frechet",
    "Gamma",
    "GammaInverse",
    "Kumaraswamy",
    "Laplace",
    "Logistic",
    "Nakagami",
    "StudentT",
    "UniformSum",
}


def number(n):
    if isinstance(n, ast.Constant) and type(n.value) in (int, float):
        return repr(n.value)
    if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
        return "(-" + number(n.operand) + ")"
    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div):
        return "(" + number(n.left) + "/" + number(n.right) + ")"
    if (
        isinstance(n, ast.Call)
        and isinstance(n.func, ast.Name)
        and n.func.id == "S"
        and len(n.args) == 1
        and not n.keywords
    ):
        return "S(" + number(n.args[0]) + ")"
    raise ValueError("Unsupported argument in the public example")


def extract(issue):
    cells = []
    for raw in examples.expression_nodes(issue):
        tree = ast.parse(textwrap.dedent(raw["verbatim"]).strip())
        node = tree.body[-1].value
        if not (
            isinstance(node, ast.Call)
            and len(node.args) == 1
            and not node.keywords
            and isinstance(node.func, ast.Call)
            and isinstance(node.func.func, ast.Name)
            and node.func.func.id == "cdf"
            and len(node.func.args) == 1
            and not node.func.keywords
        ):
            raise ValueError("Unrecognized public expression")
        dist = node.func.args[0]
        if not (
            isinstance(dist, ast.Call)
            and isinstance(dist.func, ast.Name)
            and dist.func.id in NAMES
            and not dist.keywords
            and isinstance(dist.args[0], ast.Constant)
            and dist.args[0].value == "x"
        ):
            raise ValueError("Unrecognized public distribution")
        cells.append(
            dict(
                id=raw["id"],
                kind=dist.func.id,
                args=[number(x) for x in dist.args[1:]],
                point=number(node.args[0]),
                public_lines=raw["lines"],
                source_sha256=raw["source_sha256"],
            )
        )
    if {c["kind"] for c in cells} != NAMES or len(cells) != len(NAMES):
        raise ValueError("Incomplete public list")
    return cells


BASE = """from contextlib import contextmanager
import math
import signal
import time
from sympy import Float, Integral, N, Rational, S
from sympy.stats import cdf, density, {names}

@contextmanager
def probe_window():
    def expired(signum, frame):
        raise RuntimeError("public diagnostic time bound reached")
    previous = signal.getsignal(signal.SIGALRM)
    old_delay, interval = signal.getitimer(signal.ITIMER_REAL)
    if 0 < old_delay <= 8:
        raise RuntimeError("pre-existing test timer too short for diagnostic")
    started = time.monotonic()
    signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, 8)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
        if old_delay:
            signal.setitimer(signal.ITIMER_REAL, max(0.00001, old_delay-(time.monotonic()-started)), interval)

def observed(expr):
    assert not expr.has(Integral), "unevaluated Integral"
    numeric = float(N(expr, 35))
    assert math.isfinite(numeric), "nonfinite result"
    return numeric

def compute(build, x, require_exact):
    with probe_window():
        value = cdf(build())(x)
        p = observed(value)
        assert -1e-12 <= p <= 1 + 1e-12, "outside probability range"
        if require_exact:
            assert not value.has(Float), "inexact Float for integer Erlang parameters"

def local_consistency(build, x):
    with probe_window():
        X = build()
        cumulative = cdf(X)
        h = Rational(1, 100000) * max(1, abs(x))
        slope = observed((cumulative(x+h)-cumulative(x-h))/(2*h))
        pdf = observed(density(X)(x))
        assert abs(slope-pdf) <= 1e-6 + 5e-4*abs(pdf), (slope, pdf)
"""


def module(cells):
    parts = [BASE.format(names=", ".join(sorted(NAMES)))]
    for c in cells:
        build = "lambda: " + c["kind"] + "('x', " + ", ".join(c["args"]) + ")"
        parts.extend(
            [
                f"def test_public_{c['kind']}():\n    compute({build}, {c['point']}, {c['kind'] == 'Erlang'})",
                f"def test_local_{c['kind']}():\n    local_consistency({build}, {c['point']})",
            ]
        )
    result = "\n\n".join(parts) + "\n"
    compile(result, PATH, "exec")
    return result


def freeze():
    if PLAN.is_file():
        return read(PLAN)
    p = read(prior.parent.PLAN)
    spec = p["cases"][prior.parent.SYMPY]
    issue = read(spec["row"]["configuration"]["path"])["public_task"]["problem_statement"]
    cells = extract(issue)
    src = module(cells)
    snapshots = {}
    for arm in (prior.parent.CURRENT, prior.parent.DESIGN):
        ep = (
            ROOT / read(prior.parent.ART / "runs" / arm / (prior.parent.SYMPY + ".json"))["episode"]
        )
        lk = read(ep / "closure/terminal-code/lock.json")
        snapshots[arm] = dict(
            episode=str(ep.relative_to(ROOT)), source=lk["source_reference"], tree=lk["tree_sha256"]
        )
    GEN.mkdir(parents=True, exist_ok=True)
    (GEN / "survey-module.py").write_text(src)
    spec = dict(
        task=prior.parent.SYMPY,
        snapshots=snapshots,
        cells=cells,
        module=sha256(src.encode()).hexdigest(),
        source_issue_sha256=sha256(issue.encode()).hexdigest(),
        design="All 12 public issue calls in source order. Stock image only, same module on original product and both locked products. Each call has two independently collected tests. No hidden cases, known answers or previous probes are used.",
        primary="Return a finite probability in [0,1], without an unevaluated Integral, at the exact published input; require no Float for the explicitly exact integer Erlang example.",
        secondary="Central finite difference vs public density(X)(x), step 1e-5*max(1,abs(x)), tolerance 1e-6+5e-4*abs(pdf). One point does not prove correctness of a distribution.",
        each_check_seconds=8,
        runtime="original interpreter and warning policy, fresh public-only actor per product, max two actors",
        api_calls=0,
        inference="Post-run researcher diagnostic only. No results or modules supplied to the autonomous teams. A timeout or runner error leaves the corresponding behavior unresolved.",
    )
    save(PLAN, spec)
    return spec


def evaluate(arm, p, keyword, expected):
    target = ART / "groups" / arm / (keyword + ".json")
    if target.exists():
        return read(target)
    snapshot = p["snapshots"].get(arm, p["snapshots"][prior.parent.DESIGN])
    ep = ROOT / snapshot["episode"]
    public_case = read(prior.parent.PLAN)["cases"][p["task"]]
    req = read(next(iter(sorted((ep / "public-test-rpc").glob("*/request.json")))))
    code = (GEN / "survey-module.py").read_text()
    if sha256(code.encode()).hexdigest() != p["module"]:
        raise ValueError("Diagnostic module changed")
    out = dict(product=arm, status="technical_unknown", model_calls=0)
    with TemporaryDirectory(dir=GEN, prefix=arm + "-") as tmp:
        d = Path(tmp) / "actor"
        actor = Actor(public_case["row"], d)
        try:
            actor.start()
            actor.world = SimpleNamespace(
                scheduled_member="member_001", live_members=lambda: ("member_001",)
            )
            deadline = runtime.first.M.DispatchDeadline(soft_seconds=245, hard_seconds=280)
            actor.bind_deadline(deadline)
            base = actor.baseline
            files = dict(base["files"])
            md = dict(base["entry_metadata"])
            prod = []
            if arm != "original":
                cand = bundle(ep, snapshot["source"], snapshot["tree"])
                prod = [k for k in changes(base, cand) if not public.is_test_module(k)]
                for k in prod:
                    if k in cand["files"]:
                        files[k] = cand["files"][k]
                        md[k] = cand["entry_metadata"][k]
                    else:
                        del files[k]
                        del md[k]
            if PATH in files:
                raise ValueError("Diagnostic path collision")
            files[PATH] = code
            md[PATH] = dict(kind="file", encoding="utf-8", mode="100644")
            tree = tree_manifest(files, md)["tree_sha256"]
            sel = dict(kind="sympy", targets=[PATH], keywords=[keyword])
            raw = actor.test(
                files=files,
                entry_metadata=md,
                request={
                    **req,
                    "actor_id": "member_001",
                    "call_index": 1,
                    "tree_sha256": tree,
                    "source_reference": {"object_id": "public-cdf-survey", "version_id": tree},
                    "public_test_selection": sel,
                    "hard_deadline_monotonic": deadline.hard_at,
                },
            )
            ex = raw["execution"]
            nodes, errors = public.case_facts(raw, files)
            if (
                ex.get("hidden_evaluator")
                or ex["input_tree_sha256"] != tree
                or ex["public_test_selection"] != sel
                or not ex["command_executed"]
            ):
                raise ValueError("Unbound public execution")
            out.update(
                status="executed" if set(nodes) == set(expected) else "partial",
                nodes=nodes,
                errors=errors,
                product_paths=prod,
                tree=tree,
                argv=ex["argv"],
                observer=ex["test_evidence"].get("observer_sha256"),
                counts=ex["counts"],
                stdout_sha256=ex["stdout_sha256"],
                wall_seconds=ex["wall_seconds"],
            )
        except Exception as e:
            out["error"] = repr(e)[:500]
        finally:
            actor.close()
            out["removed"] = read(d / "cleanup.json").get("owned_actor_removed") is True
    save(target, out)
    return out


def layout():
    p = read(PLAN)
    labels = [c["kind"] for c in p["cells"]]
    # SymPy's native keyword selector is a substring match. Assign each named case to one group.
    filters = [n for n in labels if not any(a != n and a in n for a in labels)]
    groups = {
        n: [
            PATH + "::test_" + k + "_" + label
            for label in labels
            if n in label
            for k in ("public", "local")
        ]
        for n in filters
    }
    members = [s for cases in groups.values() for s in cases]
    if len(members) != 24 or len(set(members)) != 24:
        raise ValueError("A public case is not assigned exactly once")
    target = ART / "runtime-layout.json"
    plan = dict(
        groups=groups,
        concurrency=2,
        source_sha256=prior.parent.file_sha(__file__),
        note="Before any execution, partition the frozen 24 checks to fit a Docker RPC deadline, with one fresh isolated actor per product/group. Counts and public assertions are unchanged.",
    )
    if target.exists() and read(target) != plan:
        raise ValueError("Diagnostic layout changed")
    save(target, plan)
    return plan


def run():
    p = read(PLAN)
    groups = layout()["groups"]
    products = ("original", prior.parent.CURRENT, prior.parent.DESIGN)
    jobs = [(a, p, kw, nodes) for kw, nodes in groups.items() for a in products]
    with ThreadPoolExecutor(2) as pool:
        done = list(pool.map(lambda j: evaluate(*j), jobs))
    rows = []
    for arm in products:
        records = [r for r in done if r["product"] == arm]
        nodes = {k: v for r in records for k, v in r.get("nodes", {}).items()}
        errors = {k: v for r in records for k, v in r.get("errors", {}).items()}
        summary = dict(
            product=arm,
            status="executed"
            if all(r["status"] == "executed" for r in records) and len(nodes) == 24
            else "partial",
            nodes=nodes,
            errors=errors,
            removed=all(r["removed"] for r in records),
            groups=len(records),
        )
        rows.append(summary)
        save(ART / (arm + ".json"), summary)
    cases = []
    for c in p["cells"]:
        v = {"distribution": c["kind"]}
        for r in rows:
            d = {}
            for k in ("public", "local"):
                n = PATH + "::test_" + k + "_" + c["kind"]
                err = r.get("errors", {}).get(n, {})
                d[k] = dict(
                    observed=r.get("nodes", {}).get(n, "unknown"),
                    reason=err.get("exception"),
                    detail=err.get("detail"),
                )
            v[r["product"]] = d
        cases.append(v)
    save(
        ART / "results.json",
        dict(
            cases=cases,
            summary={
                r["product"]: {
                    k: sum(c[r["product"]][k]["observed"] == "passed" for c in cases)
                    for k in ("public", "local")
                }
                for r in rows
            },
            status={r["product"]: r["status"] for r in rows},
            planned_checks_per_product=24,
            api_calls=0,
            all_owned_removed=all(r["removed"] for r in rows),
        ),
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        freeze()
    elif sys.argv[1:] == ["layout"]:
        layout()
    elif sys.argv[1:] == ["run"]:
        run()
