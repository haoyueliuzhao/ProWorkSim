"""One paid next-decision contrast for the same member; no resampling of the historical test choice."""

from copy import deepcopy
from hashlib import sha256
import fcntl
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_initial_panel_v266 import ROOT, read, save
from initial_budget_v266 import Meter, usage
from proworksim.software_organization_experience import identity
import public_case_progress_feedback as present
import qualify_partial_public_feedback as control
import run_managed_coding as managed

study = control.replay.study
EP = control.replay.EP
TASK = control.replay.TASK
ARM = "osa-v2735-partial-next-member"
ART = study.ART / "member-receipt-replay"
PLAN = ART / "protocol.json"
OUT = ART / "result.json"
GEN = study.GEN / "member-receipt-replay"


def locate():
    if not read(control.ART / "results.json")["passed"]:
        raise ValueError("Authentic reporter controls missing")
    q = read(control.replay.REQUEST)
    sample = read(control.ART / "progress-reporter-group.json")
    orig = read(control.replay.REQUEST.with_name("response.json"))
    ex = orig["execution"]
    if (
        sample["argv"] != ex["argv"]
        or sample["tree"] != q["tree_sha256"]
        or sample["source"] != q["source_reference"]
        or not ex["timed_out"]
    ):
        raise ValueError("Isolated receipt does not bind the member's exact timed-out command")
    calls = [
        r
        for r in read(EP / "boundary.json")["outcomes"]
        if (r.get("decision") or {}).get("action") in {"run_tests", "run_patch_review_tests"}
        and ((r.get("response") or {}).get("result") or {}).get("executed")
    ]
    ref = calls[q["call_index"] - 1]
    actor = q["actor_id"]
    tid = ref["decision"]["model_tool_call_id"]
    if (
        ref["worker_id"] != actor
        or ref["response"]["result"]["versioned_test"]["tree_hash"] != sample["tree"]
    ):
        raise ValueError("Wrong member or candidate at the original action")
    copies = []
    for f in (EP / "api").glob("*/request.json"):
        raw = read(f)
        p = raw["payload"]
        if (
            p["member_id"] == actor
            and p["usage_id"] == "agent"
            and any(m.get("tool_call_id") == tid for m in p["wire"]["messages"])
            and f.with_name("response.json").is_file()
        ):
            copies.append((raw["time"], f))
    _, first = min(copies)
    original = read(first)["payload"]["wire"]
    if original["messages"][-1]["role"] != "user" or "role_task" not in json.loads(
        original["messages"][-1]["content"]
    ):
        raise ValueError("Original member opportunity changed")
    wire = deepcopy(original)
    provenance = "Independent replay of your complete public selection with the same command, source and candidate. The diagnostic command timed out at 65 seconds."
    message = present.member_message(
        actor, sample["source"], sample["tree"], sample["feedback_scope"], provenance=provenance
    )
    if not message:
        raise ValueError("No scoped progress")
    wire["messages"].insert(-1, message)
    return first, original, wire, message


def freeze():
    if PLAN.exists():
        return read(PLAN)
    f, original, wire, msg = locate()
    p = read(study.PLAN)
    slot = study.lane(study.parent.DESIGN)
    with sqlite3.connect("file:" + str(ROOT / p["ledger"]) + "?mode=ro", uri=True) as db:
        (rid,) = db.execute(
            "select rowid from calls where id=? and arm=? and status='settled'",
            (read(f)["physical_id"], slot),
        ).fetchone()
        (prefix,) = db.execute(
            "select sum(tokens) from calls where arm=? and task=? and rowid<? and status='settled'",
            (slot, TASK, rid),
        ).fetchone()
    bindings = [
        Path(__file__),
        Path(present.__file__),
        f,
        f.with_name("response.json"),
        control.ART / "progress-reporter-group.json",
        control.ART / "results.json",
        control.replay.REQUEST,
        control.replay.REQUEST.with_name("response.json"),
    ]
    plan = dict(
        original_next_request=str(f.relative_to(ROOT)),
        original_wire=identity(original),
        changed_wire=identity(wire),
        additional_message=msg,
        prior_charged_tokens=prefix,
        maximum_new_tokens=p["team_tokens"] - prefix,
        ledger=p["ledger"],
        cash_ceiling_nanoyuan=p["cash_ceiling_nanoyuan"],
        task=TASK,
        arm=ARM,
        hashes={
            str(b.resolve().relative_to(ROOT)): sha256(b.read_bytes()).hexdigest() for b in bindings
        },
        scope="Use the original first settled request to the member after test-0004 as the already-paid baseline. In a single independent provider call, insert only the version-bound separate native replay result before the same scheduled role instruction. Source, tools, history, sampling and failure status are preserved; model action is recorded, not executed. This is a wire-level transfer and response diagnostic, not a Worker episode or retroactive admission.",
        no_retries=True,
    )
    save(PLAN, plan)
    return plan


def choice(response):
    message = response["choices"][0]["message"]
    return [
        dict(name=t["function"]["name"], arguments=t["function"]["arguments"])
        for t in message.get("tool_calls") or []
    ]


def run():
    p = read(PLAN)
    f, _, wire, msg = locate()
    if (
        identity(wire) != p["changed_wire"]
        or p["additional_message"] != msg
        or any(sha256((ROOT / b).read_bytes()).hexdigest() != h for b, h in p["hashes"].items())
    ):
        raise ValueError("Replay sources changed")
    GEN.mkdir(parents=True, exist_ok=True)
    row = read(study.PLAN)["cases"][TASK]["row"]
    with (GEN / "attempt.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if OUT.exists():
            return
        if (GEN / "dispatch.json").exists():
            raise RuntimeError("Already dispatched; reconcile the existing response")
        meter = Meter(
            row,
            ARM,
            p["maximum_new_tokens"],
            path=ROOT / p["ledger"],
            cash_limit=p["cash_ceiling_nanoyuan"],
            version=ARM,
        )
        M = managed.runtime.first.M
        mf = ROOT / "runs/software-benchmark-v055/tokenizer-r1/manifest.json"
        names = {t["function"]["name"] for t in wire["tools"]}
        server = M.Backend(
            GEN / "api",
            meter,
            meter.slot,
            M.OfficialDeepSeekCounter(mf, manifest_sha256=sha256(mf.read_bytes()).hexdigest()),
            M.DirectHTTPS(M.load_api_key(ROOT / ".env"), timeout_seconds=180),
            names,
        )
        actor = read(f)["payload"]["member_id"]
        save(GEN / "dispatch.json", dict(wire=p["changed_wire"], member=actor))
        result = dict(
            status="technical_unknown",
            baseline_choice=choice(read(f.with_name("response.json"))),
            worker_action_executed=False,
        )
        try:
            answer = server.post(
                "/chat/completions",
                dict(
                    team_slot_id=meter.slot,
                    member_id=actor,
                    usage_id="agent",
                    request_id=meter.slot + ":next",
                    wire=wire,
                ),
            )
            (archived,) = list((GEN / "api").glob("*/request.json"))
            if (
                read(archived)["payload"]["wire"] != wire
                or read(archived.with_name("response.json")) != answer
            ):
                raise ValueError("Provider capture mismatch")
            result.update(
                status="settled",
                replay_choice=choice(answer),
                wire=identity(wire),
                message_sha256=sha256(msg["content"].encode()).hexdigest(),
            )
        except Exception as exc:
            result["error"] = repr(exc)[:400]
        result["new_usage"] = usage(TASK, ARM, path=ROOT / p["ledger"])
        save(OUT, result)


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        freeze()
    elif sys.argv[1:] == ["run"]:
        run()
