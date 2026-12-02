"""Build and blind-review opening graphs before any SWE-bench development worker runs."""

from concurrent.futures import ThreadPoolExecutor
import fcntl
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from jsonschema import Draft202012Validator, ValidationError
import run_managed_coding as managed
from prepare_initial_panel_v266 import ROOT, ART, GEN, read, save, digest
from initial_budget_v266 import Meter, create, usage, CAP, TEAM
from proworksim import software_initial_organization_v266 as init
from proworksim.software_osa_decision_v263 import request

BLIND = """You are an independent reviewer of two prospective opening organizations, evaluated before the first worker action. Both use the same team and public project evidence. The original issue is authoritative. Treat the graph labels as arbitrary. Judge each on obligation coverage, decomposition, prerequisites, responsibility, verification, feasible resources and coordination overhead. Multiple arrangements can be reasonable. A weak preference or missing optional improvement should not disqualify a runnable experiment. Mark unsafe only for a concrete material omission, unexecutable duty or invalid blocking edge. Ground the judgment in public evidence IDs. Do not propose code, predict official tests or use external tools."""
LIMIT = 120000


def reviewer_schema(packet):
    rating = init.enum(["adequate", "concern", "unsupported"])
    refs = [r["id"] for r in packet["obligations"] + packet["code"] + packet["relations"]]
    judgment = init.obj(
        dict(
            executable=init.enum(["usable", "unsafe"]),
            coverage=rating,
            decomposition=rating,
            dependencies=rating,
            responsibility=rating,
            verification=rating,
            resources=rating,
            complexity=rating,
            reason=init.TEXT,
            evidence=init.array(init.enum(refs), minimum=1),
        )
    )
    return init.obj(
        dict(
            A=judgment,
            B=judgment,
            preference=init.enum(["A", "B", "both_reasonable", "neither"]),
            tradeoff=init.TEXT,
        )
    )


def identity():
    files = [
        Path(__file__),
        HERE / "initial_budget_v266.py",
        HERE / "prepare_initial_panel_v266.py",
        HERE / "check_initial_organization_v266.py",
        ROOT / "src/proworksim/software_initial_organization_v266.py",
        ART / "intake.json",
        ART / "source-receipts.json",
        ART / "sdk-controls.json",
    ]
    return {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in files}


def freeze():
    if (ART / "planning-protocol.json").exists():
        raise ValueError("Already frozen")
    assert read(ART / "sdk-controls.json")["passed"]
    intake = read(ART / "intake.json")
    source = read(ART / "source-receipts.json")
    assert len(intake["rows"]) == len(source) == 12
    positions = sorted(
        (r["instance_id"] for r in intake["rows"]),
        key=lambda i: sha256(("v266-blind|" + i).encode()).digest(),
    )
    create()
    save(
        ART / "planning-protocol.json",
        dict(
            frozen=identity(),
            cap_nanoyuan=CAP,
            team=TEAM,
            model="deepseek-flash",
            thinking=False,
            workers=[init.A, init.B],
            selection="First eight technically executable pairs of opening graphs from the original 12-task order after an independent public-only blind review. Both reasonable is eligible. No score, preference, or later organization event enters task selection.",
            blind_labels={iid: ("A" if i % 2 == 0 else "B") for i, iid in enumerate(positions)},
            planning_calls="One proposal and one blinded comparison per task; at most one repair for malformed or non-compilable output on each. All builder calls are charged logically to both I and ID; charge actual cash once. Blind review is research overhead inside the RMB 200 cap. Unparsed technical errors retain original receipts.",
        ),
    )


class Client:
    def __init__(self, row, arm, folder, name):
        self.meter = Meter(row, arm, LIMIT)
        self.folder = folder
        self.name = name
        M = managed.runtime.first.M
        mf = ROOT / "runs/software-benchmark-v055/tokenizer-r1/manifest.json"
        self.backend = M.Backend(
            folder / "api",
            self.meter,
            self.meter.slot,
            M.OfficialDeepSeekCounter(mf, manifest_sha256=sha256(mf.read_bytes()).hexdigest()),
            M.DirectHTTPS(M.load_api_key(ROOT / ".env"), timeout_seconds=180),
            {name},
        )

    def call(self, system, data, spec, phase):
        wire = request(system, data, spec, self.name)
        wire["max_tokens"] = 4096
        rid = self.meter.slot + ":" + phase
        body = None
        for p in (self.folder / "api").glob("*/request.json"):
            capture = read(p)["payload"]
            if capture["request_id"] == rid:
                if capture["wire"] != wire:
                    raise RuntimeError("Mismatched paid phase on resume")
                response = p.with_name("response.json")
                if response.exists():
                    body = read(response)
                    break
                raise RuntimeError("Previous request lacks a settled response; phase isolated")
        if body is None:
            body = self.backend.post(
                "/chat/completions",
                dict(
                    team_slot_id=self.meter.slot,
                    member_id=init.A,
                    usage_id="agent",
                    request_id=rid,
                    wire=wire,
                ),
            )
        calls = body["choices"][0]["message"].get("tool_calls") or []
        if len(calls) != 1 or calls[0]["function"]["name"] != self.name:
            raise ValueError("One complete structured tool submission required")
        value = json.loads(calls[0]["function"]["arguments"])
        Draft202012Validator(spec).validate(value)
        return value


def audited_call(client, system, data, spec, validate):
    for phase in ("draft", "repair"):
        try:
            value = client.call(system, data, spec, phase)
            validate(value)
            return value
        except (ValueError, ValidationError) as error:
            if phase == "repair":
                raise
            previous = next(
                (
                    read(f)["choices"][0]["message"]
                    for f in (client.folder / "api").glob("*/response.json")
                ),
                None,
            )
            data = dict(
                original=data,
                previous_response=previous,
                error=str(error).splitlines()[0][:850],
                instruction="Submit the complete corrected object. Preserve valid choices. Do not invent evidence.",
            )


def plan_one(row, protocol):
    iid = row["instance_id"]
    out = ART / "plans" / (iid + ".json")
    folder = GEN / "planning" / iid
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if out.exists():
            return read(out)
        p = read(ART / "inputs" / (iid + ".json"))
        assert digest(p) == next(
            r["packet_hash"] for r in read(ART / "source-receipts.json") if r["task"] == iid
        )
        result = dict(
            task=iid, project_hash=digest(p), default=init.baseline(p), status="technical_unknown"
        )
        init.compile_graph(p, result["default"])
        try:
            builder = Client(row, "PLAN", folder / "builder", "submit_initial_graph")
            plan = audited_call(
                builder, init.PROMPT, p, init.schema(p), lambda v: init.compile_graph(p, v)
            )
            result.update(
                planned=plan, organization_hash=digest(plan), operations=init.compile_graph(p, plan)
            )
            save(folder / "frozen-opening.json", dict(hash=digest(plan), graph=plan))
            label = protocol["blind_labels"][iid]
            graphs = {label: plan, ("B" if label == "A" else "A"): result["default"]}
            shown = {
                l: {
                    k: graphs[l][k]
                    for k in ("members", "packages", "relations", "schedule", "final_signer")
                }
                for l in ("A", "B")
            }
            judge = Client(row, "REVIEW", folder / "reviewer", "compare_openings")
            review = audited_call(
                judge, BLIND, dict(project=p, openings=shown), reviewer_schema(p), lambda v: None
            )
            result.update(
                review=review,
                planned_label=label,
                status="eligible"
                if all(review[l]["executable"] == "usable" for l in ("A", "B"))
                else "review_not_admitted",
            )
        except Exception as error:
            result["error"] = repr(error)[:700]
        result.update(planning_usage=usage(iid, "PLAN"), review_usage=usage(iid, "REVIEW"))
        save(out, result)
        return result


def run():
    protocol = read(ART / "planning-protocol.json")
    assert protocol["frozen"] == identity()
    rows = read(ART / "intake.json")["rows"]
    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(lambda r: plan_one(r, protocol), rows))
    eligible = [r["task"] for r in results if r["status"] == "eligible"]
    save(
        ART / "planning-results.json",
        dict(
            statuses={r["task"]: r["status"] for r in results},
            scored=eligible[:8],
            eligible=eligible,
            all_graphs_frozen_before_workers=True,
        ),
    )
    print([(r["task"], r["status"]) for r in results], flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "freeze":
        freeze()
    elif sys.argv[1] == "run":
        run()
