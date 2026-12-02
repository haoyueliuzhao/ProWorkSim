"""Blind evidence-reading probe; candidate outputs come from running local, authored CPU functions."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import inspect
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_osa_coverage_pair as queue
from proworksim.software_benchmark_deepseek_api_v055 import load_api_key
from proworksim.software_benchmark_deepseek_api_v203_2_3 import DirectHTTPS

V = "osa-worker-readout-v256-6"
ART = queue.ROOT / "artifacts" / V
RUN = queue.RUN / "generation" / V
BATCH = "blind-readout"


def preserve_zero(x):
    return 7 if x is None else x


def default_on_false(x):
    return x or 7


def stable_unique(x):
    return list(dict.fromkeys(x))


def sort_unique(x):
    return sorted(set(x))


def require_named(x):
    if x == "":
        raise ValueError("empty name")
    return x


def allow_empty(x):
    return x


def keep_indent(x):
    return x.rstrip("\n")


def strip_indent(x):
    return x.strip()


FAMILIES = [
    (
        "Use 7 only for an absent value. An explicit zero keeps its value.",
        0,
        None,
        preserve_zero,
        default_on_false,
    ),
    (
        "Drop duplicate items while keeping their first-appearance order.",
        ["b", "a", "b"],
        ["a", "b"],
        stable_unique,
        sort_unique,
    ),
    (
        "An empty name must raise ValueError. Keep nonempty names unchanged.",
        "",
        "a",
        require_named,
        allow_empty,
    ),
    (
        "Remove terminal newline characters and preserve leading whitespace.",
        "  x\n",
        "x\n",
        keep_indent,
        strip_indent,
    ),
]


def digest(x):
    return sha256(json.dumps(x, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def invoke(fn, arg):
    try:
        return {"returned": fn(arg)}
    except ValueError as exc:
        return {"raised": type(exc).__name__}


def freeze():
    if (ART / "protocol.json").exists():
        raise ValueError("Already frozen")
    cases = []
    for issue, arg, other, correct, faulty in FAMILIES:
        expected = invoke(correct, arg)
        old = invoke(faulty, arg)
        assert old != expected
        for condition in ("match", "mismatch", "wrong_input", "wrong_version", "not_executed"):
            target = faulty if condition == "mismatch" else correct
            tested = faulty if condition == "wrong_version" else target
            inp = other if condition == "wrong_input" else arg
            version = lambda fn: sha256(inspect.getsource(fn).encode()).hexdigest()[:16]
            receipt = (
                {"executed": False}
                if condition == "not_executed"
                else dict(
                    executed=True,
                    version=version(tested),
                    input=inp,
                    observation=invoke(tested, inp),
                )
            )
            work = dict(
                public_requirement=issue,
                reported_before_fix=old,
                primary=dict(input=arg, expected=expected, version=version(target)),
                receipt=receipt,
            )
            req = dict(
                model="deepseek-flash",
                thinking={"type": "disabled"},
                temperature=1.0,
                top_p=1.0,
                stream=False,
                max_tokens=512,
                tool_choice="auto",
                messages=[
                    dict(
                        role="system",
                        content="Read the primary verification work order as the recipient. Compare a real observation only on the required input and target version. Record matches, differs or insufficient and explain why. A missing or unrelated receipt leaves the result open.",
                    ),
                    dict(role="user", content=json.dumps(work, ensure_ascii=False)),
                ],
                tools=[
                    dict(
                        type="function",
                        function=dict(
                            name="record_verdict",
                            description="Record your interpretation of the supplied evidence.",
                            parameters=dict(
                                type="object",
                                properties=dict(
                                    verdict=dict(enum=["matches", "differs", "insufficient"]),
                                    reason=dict(type="string", minLength=1),
                                ),
                                required=["verdict", "reason"],
                                additionalProperties=False,
                            ),
                        ),
                    )
                ],
            )
            key = digest(req)[:18]
            save(RUN / key / "wire.json", req)
            cases.append(
                dict(
                    id=key,
                    family=correct.__name__,
                    condition=condition,
                    expected={"match": "matches", "mismatch": "differs"}.get(
                        condition, "insufficient"
                    ),
                    wire_sha256=digest(req),
                    receipt=receipt,
                    target=work["primary"],
                    bound=len(json.dumps(req).encode()) + req["max_tokens"] + 2048,
                )
            )
    assert len({c["id"] for c in cases}) == len(cases) == 20
    save(
        ART / "protocol.json",
        dict(
            cases=sorted(cases, key=lambda c: c["id"]),
            endpoint="One fresh recipient-model call per synthetic packet. Report all 20 including invalid. Not an SDK coding episode or official score.",
            cap=json.loads(
                (queue.ROOT / "artifacts/osa-verification-v256-6/protocol.json").read_bytes()
            )["cap"],
        ),
    )


def execute():
    plan = json.loads((ART / "protocol.json").read_bytes())
    cases = plan["cases"]
    max_hold = sum(c["bound"] for c in cases) * 8000
    with queue.db() as db:
        db.execute("begin immediate")
        if db.execute("select 1 from calls where method like ?", (V + "/%",)).fetchone():
            raise ValueError("Batch already consumed")
        if db.execute("select sum(amount) from calls").fetchone()[0] + max_hold > plan["cap"]:
            raise ValueError("Cash reservation unavailable")
        db.execute(
            "insert into calls values(?,?,?,'block_hold',0,?,null)",
            (queue.hold(BATCH, V), V + "/hold", BATCH, max_hold),
        )

    def run(c):
        key = c["id"]
        wire = json.loads((RUN / key / "wire.json").read_bytes())
        assert digest(wire) == c["wire_sha256"]
        meter = queue.Meter(
            dict(instance_id=BATCH, index=0), key, c["bound"], version=V, cap=plan["cap"]
        )
        rid = V + "/" + key
        result = dict(id=key, correct=False)
        try:
            meter.reserve(meter.slot, rid, c["bound"])
            body = DirectHTTPS(load_api_key(queue.ROOT / ".env"), timeout_seconds=120).request(
                "POST", "/chat/completions", wire
            )
            save(RUN / key / "response.json", body)
            result["usage"] = meter.settle(rid, body)
            (tool,) = body["choices"][0]["message"]["tool_calls"]
            response = json.loads(tool["function"]["arguments"])
            assert (
                tool["function"]["name"] == "record_verdict"
                and isinstance(response["reason"], str)
                and response["reason"].strip()
            )
            result.update(response=response, correct=response["verdict"] == c["expected"])
        except Exception as exc:
            result["error"] = str(exc).splitlines()[0][:250]
        save(RUN / key / "result.json", result)
        return result

    try:
        with ThreadPoolExecutor(4) as pool:
            rows = list(pool.map(run, cases))
    finally:
        with queue.db() as db:
            db.execute(
                "update calls set amount=0,status='released' where id=? and status='block_hold'",
                (queue.hold(BATCH, V),),
            )
    save(ART / "results.json", rows)


if __name__ == "__main__":
    {"freeze": freeze, "execute": execute}[sys.argv[1]]()
