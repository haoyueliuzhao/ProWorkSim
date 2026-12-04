"""Common paths, bounded provider calls and evidence for the v276–v279 studies."""

from concurrent.futures import ThreadPoolExecutor
import fcntl
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_initial_panel_v266 import ROOT, RUN, read, save
from initial_budget_v266 import Meter, usage
from proworksim.software_osa_decision_v263 import request as model_request
from proworksim.software_organization_experience import identity

V = "osa-adaptation-v276-v279"
ART = ROOT / "artifacts" / V
GEN = RUN / "generation" / V
OLD = ROOT / "artifacts/osa-issue-example-verification-v273-5"
LIB = ROOT / "artifacts/osa-experience-v274-2/library.json"
CORPUS = ROOT / "artifacts/osa-experience-v274/evidence.json"
PANEL = ROOT / "artifacts/osa-experience-v275"
PLAN = ART / "protocol.json"
_counter_lock = threading.Lock()
_counter = None


def token_counter():
    from run_managed_coding import runtime

    global _counter
    with _counter_lock:
        if _counter is None:
            f = ROOT / "runs/software-benchmark-v055/tokenizer-r1/manifest.json"
            _counter = runtime.first.M.OfficialDeepSeekCounter(f, manifest_sha256=digest(f))
    return _counter


def digest(path):
    h = sha256()
    with Path(path).open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def rel(p):
    return str(Path(p).resolve().relative_to(ROOT))


def repo(task):
    return task.rsplit("-", 1)[0].replace("__", "/", 1)


def account():
    old = read(OLD / "protocol.json")
    with sqlite3.connect("file:" + str(ROOT / old["ledger"]) + "?mode=ro", uri=True) as db:
        paid, held = db.execute(
            "select coalesce(sum(case when status='settled' then amount else 0 end),0),coalesce(sum(case when status='pending' then amount else 0 end),0) from calls"
        ).fetchone()
    return dict(
        ledger=old["ledger"],
        ceiling=old["cash_ceiling_nanoyuan"],
        paid=paid,
        pending=held,
        remaining=old["cash_ceiling_nanoyuan"] - paid - held,
    )


def freeze():
    if PLAN.is_file():
        return read(PLAN)
    cash = account()
    if cash["pending"]:
        raise ValueError("Unreconciled original account")
    snapshots = [
        CORPUS,
        LIB,
        PANEL / "intake.json",
        PANEL / "environment-controls.json",
        OLD / "final-verdict.json",
        OLD / "batch-account.json",
        ROOT / "artifacts/osa-v273-v275-audit/summary.json",
        ROOT / "artifacts/osa-experience-v275-qualified-view/status.json",
    ]
    selection = read(PANEL / "intake.json")["rows"]
    pilot = [
        min(
            (r for r in selection if r["stratum"] == s),
            key=lambda r: identity(["v279-pilot-public-1", r["instance_id"]]),
        )["instance_id"]
        for s in (
            "normal_control",
            "dependency_integration",
            "multiple_components",
            "regression_risk",
        )
    ]
    reserve = (cash["remaining"] + 4) // 5
    plan = dict(
        version=V,
        history={rel(p): digest(p) for p in snapshots},
        opening_account=cash,
        protected_nanoyuan=reserve,
        spending_ceiling=cash["ceiling"] - reserve,
        order=[
            "v276 native engineering",
            "v277 blind historical anomaly discovery and two libraries",
            "v278 frozen decision contrasts",
            "v279 gated four-arm pilot",
        ],
        v276=dict(
            cases=[
                "scikit-learn__scikit-learn-14629",
                "pylint-dev__pylint-4970",
                "sympy__sympy-13878",
            ],
            criteria=[
                "named source-bound case survives a timed-out command, available to authorized parties at the next action",
                "authentic native handoff/test/accept/submit and discriminating positive-control witnesses",
                "follow-up after evidence in a real SymPy team, same-product verification and legal delivery tracked separately",
                "three version-linked graphs, immutable decision windows and all real provider/tool outcomes",
                "SDK membership, reassignment, dependencies, productive scheduling and closing reserve",
            ],
            experience_allowed=False,
        ),
        v277=dict(
            population=47,
            windows={"discovery": 100, "revision": 50, "holdout": 50},
            allocation="Whole repositories and tasks exclusive. Sample non-overlapping raw history segments round-robin by task before any label, outcome or detector review. Two independently dispatched masked model reviewers and a third adjudicator on disagreements; report missing and UNKNOWN.",
            discovery="existing five seeds, recurrent action sequences across distinct discovery tasks, open induction with quoted event IDs, executable predicates, alternative and disconfirmation. Revise on revision split only. Holdout labels never enter ADA or library fitting.",
            evidence_scale={
                "E1": "versioned fact",
                "E2": "mechanism hypothesis",
                "E3": "supported comparative effect; requires a matched contrast with relevant outcomes",
            },
        ),
        v278=dict(
            arms={"A": [], "B": ["mapping"], "C": ["response"], "D": ["mapping", "response"]},
            target_states=12,
            design="Six openings and six intermediate archived states on different held-out tasks if available. Stage-irrelevant libraries have zero content; canonical exposure recorded. Equal native model, menu/schema, tokens and snapshots. Do not average openings and intermediate decisions as 12 independent estimates of each library effect. Historical proposal replay alone does not establish physical adoption or delivery.",
        ),
        v279=dict(
            pilot=pilot,
            arms=["K", "OSA-I", "OSA-ID", "OSA-ID-E"],
            initial="I and ID reuse one frozen paid opening; account its physical cost once and logical cost to both. ID-E plans independently using frozen experience. K has fixed organization.",
            design="One block is all four arms on the same original task, 5M team tokens per logical arm. Freeze source-identical common tools and the two OSA operation spaces before admission. Keep normal cases without incident. Hold at least 20 percent of opening cash; report cash-censored attempts and unstarted blocks separately.",
            gate="Only after v276 native acceptance and v278 reviewed legal/comparable decision experiments. No old 36-run dispatch. v280 is not included in this funded pilot.",
        ),
        model="deepseek-flash",
        thinking=False,
        training=False,
        cn_update=False,
    )
    save(PLAN, plan)
    return plan


def paid(role, key, system, payload, schema, *, output=2600):
    """A stored logical call is reused only with the identical wire; uncertain transport is retained."""
    import run_managed_coding as managed
    from jsonschema import Draft202012Validator

    plan = read(PLAN)
    arm = V + "-" + role
    wire = model_request(system, payload, schema, "record_result")
    wire["max_tokens"] = output
    area = GEN / "decisions" / role / key
    area.mkdir(parents=True, exist_ok=True)
    target = area / "record.json"
    wh = identity(wire)
    with (area / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if target.exists():
            result = read(target)
            if result["wire"] != wh:
                raise ValueError("Input changed for a sealed call")
            return result
        ledger = ROOT / plan["opening_account"]["ledger"]
        meter = Meter(
            {"instance_id": key, "index": key},
            arm,
            180000,
            path=ledger,
            cash_limit=plan["spending_ceiling"],
            version=V,
        )
        result = dict(wire=wh, status="unknown", role=role, key=key)
        try:
            old = list((area / "api").glob("*/response.json"))
            if old:
                if (
                    len(old) != 1
                    or read(old[0].with_name("request.json"))["payload"]["wire"] != wire
                ):
                    raise ValueError("Ambiguous saved request")
                body = read(old[0])
            elif (area / "started.json").exists():
                raise ValueError("Previously dispatched logical call has no response")
            else:
                M = managed.runtime.first.M
                server = M.Backend(
                    area / "api",
                    meter,
                    meter.slot,
                    token_counter(),
                    M.DirectHTTPS(M.load_api_key(ROOT / ".env"), timeout_seconds=120),
                    {"record_result"},
                )
                save(area / "started.json", {"wire": wh})
                body = server.post(
                    "/chat/completions",
                    dict(
                        team_slot_id=meter.slot,
                        member_id="member_001",
                        usage_id="agent",
                        request_id=meter.slot + ":decision",
                        wire=wire,
                    ),
                )
            msg = body["choices"][0]["message"]
            calls = msg.get("tool_calls") or []
            if len(calls) != 1 or calls[0]["function"]["name"] != "record_result":
                raise ValueError("No unique structured result")
            content = json.loads(calls[0]["function"]["arguments"])
            Draft202012Validator(schema).validate(content)
            result.update(status="recorded", answer=content, response_id=body.get("id"))
        except Exception as exc:
            result["reason"] = str(exc).splitlines()[0][:220]
        result["usage"] = usage(key, arm, path=ledger)
        save(target, result)
        return result


def jobs(sequence, fn, *, workers=8):
    """Independent slots never cancel their peers; collate errors as missing evidence."""

    def run(x):
        try:
            return fn(x)
        except Exception as e:
            return dict(status="unknown", reason=repr(e)[:350], slot=str(x)[:90])

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(run, sequence))


def obj(fields):
    return dict(type="object", properties=fields, required=list(fields), additionalProperties=False)


if __name__ == "__main__":
    freeze()
