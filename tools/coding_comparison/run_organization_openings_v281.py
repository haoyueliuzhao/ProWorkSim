"""Prospective four-condition trial of organization planning on repository-disjoint public tasks."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import organization_learning_v280 as eng
from adaptation_campaign import ROOT, identity, digest, rel, read, save
from proworksim.software_osa_decision_v263 import request
from validate_adaptation_decisions import DecisionClient

DEST = eng.ART / "v281"
RUN = eng.GEN / "v281"
ARMS = ("A", "B", "C", "D")
STRATA = (
    "dependency",
    "independent_verification",
    "multiple_scopes",
    "coordination",
    "single_scope",
)
REPOS = (
    "internetarchive/openlibrary",
    "navidrome/navidrome",
    "qutebrowser/qutebrowser",
    "NodeBB/NodeBB",
    "mlflow/mlflow",
    "huggingface/transformers",
    "pandas-dev/pandas",
    "Lightning-AI/pytorch-lightning",
    "pydantic/pydantic",
    "linkedin/Liger-Kernel",
)
RUBRIC = (
    "requirement_coverage",
    "work_decomposition",
    "accountability",
    "dependency_accuracy",
    "member_count",
    "verification_integration",
    "resource_fit",
    "execution",
)
FAULTS = (
    "missed_split",
    "unnecessary_split",
    "unnecessary_member",
    "missing_member",
    "wrong_dependency",
    "missing_verifier",
    "role_conflict",
    "clear_resource_waste",
)
SALT = "v281-independent-public-openings-1"


def eligible_strata(text, reqs):
    out = []
    if re.search(
        r"\b(before|prerequisite|requires? .* first|depend(?:s|ent|ency)|once .* complete|after .{0,45} complet)",
        text,
        re.I,
    ):
        out.append("dependency")
    if re.search(
        r"\b(regression|edge cases?|backward.compatib|validat(?:e|ion)|preserv(?:e|ing)|round.trip)",
        text,
        re.I,
    ):
        out.append("independent_verification")
    if len(reqs) >= 3 and re.search(
        r"\b(both|separat\w*|multiple|components?|independent\w*)\b", text, re.I
    ):
        out.append("multiple_scopes")
    if re.search(
        r"\b(pipeline|downstream|upstream|integrat\w*|across|between|interoper\w*)\b", text, re.I
    ):
        out.append("coordination")
    if len(text) < 3500:
        out.append("single_scope")
    return out


def blocks(text):
    parts = [
        x.strip()
        for x in re.split(r"\n(?=\s*[-*]\s+|\s*\d+[.)]\s+|#+\s)|\n\s*\n", text)
        if x.strip()
    ]
    # Preserve every source unit. Long specifications use at most six addressable work anchors.
    n = min(6, len(parts))
    return ["\n".join(parts[i * len(parts) // n : (i + 1) * len(parts) // n]) for i in range(n)]


def public_pool():
    pool = []
    for dataset in ("SWE-bench_Pro", "FeatureBench"):
        src = ROOT / "runs/benchmark-intake-20261130/public" / dataset / "test.jsonl"
        for line_no, line in enumerate(src.open(), 1):
            row = json.loads(line)
            if row["repo"] not in REPOS:
                continue
            issue = row["problem_statement"]
            requirements = row.get("requirements") or issue
            if not isinstance(requirements, str):
                continue
            raw = (
                issue
                + ("\n" + requirements if requirements != issue else "")
                + "\n"
                + (row.get("interface") or "")
            )
            if len(raw) > 27000 or re.search(
                r"\b(CVE-\d+|vulnerabilit\w*|exploit\w*|penetration testing|malware|weapon\w*|securit[yY] bypass)\b",
                raw,
                re.I,
            ):
                continue
            units = blocks(requirements)
            if not units:
                continue
            scopes = eligible_strata(
                issue if dataset == "FeatureBench" else issue + "\n" + requirements, units
            )
            packet = dict(
                task=row["instance_id"],
                repo=row["repo"],
                base_commit=row["base_commit"],
                issue=issue,
                public_interface=row.get("interface") or "",
                obligations=[
                    dict(
                        id=f"R{i}",
                        exact_public_quote=q,
                        basis="complete grouped public requirements",
                    )
                    for i, q in enumerate(units, 1)
                ],
                code=[
                    dict(
                        id=f"F{i}",
                        path=s,
                        basis="path cited in public specification; source contents not independently inspected",
                    )
                    for i, s in enumerate(
                        dict.fromkeys(
                            re.findall(
                                r"(?<![\w/])(?:[\w.-]+/)+[\w.-]+\.(?:py|js|go|ts|tsx)(?!\w)", raw
                            )
                        ),
                        1,
                    )
                ][:12],
                confirmed_prerequisites=[],
                relations=[],
                team_tokens=5_000_000,
                candidate_member=dict(eligible=True),
                public_scope="Decision only. Requirement references do not establish work-package precedence.",
            )
            pool.append(
                dict(
                    packet=packet,
                    dataset=dataset,
                    line=line_no,
                    source=rel(src),
                    source_row_sha256=identity(row),
                    strata=scopes,
                )
            )
    return pool


def select(pool):
    import networkx as nx

    graph = nx.DiGraph()
    index = {}
    for r in sorted(pool, key=lambda v: identity([SALT, v["packet"]["task"]])):
        p = r["packet"]
        repo = ("repo", p["repo"])
        rev = (
            "feature",
            p["repo"],
            p["task"].split(".lv")[0] if r["dataset"] == "FeatureBench" else p["base_commit"],
        )
        task = ("task", p["task"])
        index[task] = r
        graph.add_edge("source", repo, capacity=2, weight=0)
        graph.add_edge(repo, rev, capacity=1, weight=0)
        graph.add_edge(rev, task, capacity=1, weight=0)
        for s in r["strata"]:
            preference = (
                len(r["strata"]) * 1000000 + int(identity([SALT, s, p["task"]])[:8], 16) % 1000000
            )
            graph.add_edge(task, ("stratum", s), capacity=1, weight=preference)
    for s in STRATA:
        graph.add_edge(("stratum", s), "sink", capacity=4, weight=0)
    flow = nx.max_flow_min_cost(graph, "source", "sink")
    chosen = [(end[1], index[t]) for t in index for end, x in flow[t].items() if x]
    if len(chosen) != 20:
        raise ValueError(f"Public panel provided {len(chosen)}/20 slots")
    return sorted(chosen, key=lambda v: identity([SALT, v[1]["packet"]["task"]]))


def intake():
    path = DEST / "panel.json"
    if path.exists():
        return read(path)
    pool = public_pool()
    older = read(eng.OLD / "history/index.json")["repositories"]
    rows = []
    for i, (stratum, row) in enumerate(select(pool)):
        pk = row["packet"]
        if pk["repo"] in older:
            raise ValueError("Previously used organization research repository")
        out = DEST / "packets" / (f"{i:02}.json")
        save(out, pk)
        rows.append(
            dict(
                index=i,
                task=pk["task"],
                repo=pk["repo"],
                stratum=stratum,
                other_observed_cues=row["strata"],
                source=row["source"],
                public_row=row["line"],
                row_hash=row["source_row_sha256"],
                dataset=row["dataset"],
                packet=rel(out),
                packet_hash=identity(pk),
                prior_organization_repository=False,
                benchmark_intake_exposure=True,
            )
        )
    panel = dict(
        salt=SALT,
        eligible=len(pool),
        rows=rows,
        selection="Two distinct public tasks per repository, excluding sibling FeatureBench levels of the same feature. FeatureBench uses a common base per repo. Ten repositories outside all v277 repositories; four public cue strata slots plus four single-scope slots. Extract all public requirement units before partitioning into up to six anchors. Public cue is a screening stratum, not a reference judgment about the best graph.",
        judgments="Eight 0/1/2 dimensions, maximum 16. An invalid final graph receives 0 on executable quality; raw judgment separate. Positive repository-macro paired main effect for refine or experience and no higher mean count of clear role conflicts and resource waste. Missing records give uncertainty bounds and cannot prove a positive gate.",
    )
    save(path, panel)
    return panel


def final_panel():
    path = DEST / "design-panel.json"
    if path.exists():
        return read(path)
    original = intake()
    rows = []
    for row in original["rows"]:
        p = read(ROOT / row["packet"])
        if row["dataset"] == "FeatureBench":
            # Benchmark boilerplate tells a solver how it will be scored. It is not a work duty.
            sections = re.split(r"\*\*NOTE\*\*\s*:?", p["issue"], flags=re.I, maxsplit=1)
            engineering = sections[0].strip()
            if len(sections) > 1:
                tail = re.search(r"(?im)^#{2,4}\s+Interface Description\s*1?\b", sections[1])
                p["public_interface"] = sections[1][tail.start() :].strip() if tail else ""
            p["issue"] = engineering
            units = [
                u
                for u in blocks(engineering)
                if re.search(r"[A-Za-z]{3}", u)
                and u.strip().casefold() not in {"## task", "**task statement:**"}
            ]
            if len(units) == 1:
                sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", units[0])
                if 1 < len(sentences) <= 6:
                    units = sentences
            p["obligations"] = [
                dict(
                    id=f"R{i}",
                    exact_public_quote=s,
                    basis="public functional statement; complete published interface supplied separately",
                )
                for i, s in enumerate(units, 1)
            ]
            p["code"] = [f for f in p["code"] if f["path"] in (p["issue"] + p["public_interface"])]
        for a in p["obligations"]:
            text = a["exact_public_quote"]
            symbol = re.search(r"`([A-Za-z_]\w*)` constructor must accept", text)
            if not symbol:
                continue
            token = symbol[0].split(" constructor")[0]
            for b in p["obligations"]:
                claim = b["exact_public_quote"]
                if (
                    a != b
                    and token in claim
                    and re.search(r"build and inject|pass .+ argument .+ (?:into|to)", claim, re.I)
                ):
                    p["confirmed_prerequisites"].append(
                        dict(
                            id=f"D{len(p['confirmed_prerequisites']) + 1}",
                            upstream_obligation=a["id"],
                            downstream_obligation=b["id"],
                            upstream_quote=text,
                            downstream_quote=claim,
                            meaning="The public caller integration needs the specified argument interface; preparation can proceed in parallel.",
                        )
                    )
        f = DEST / "inputs" / (f"{row['index']:02}.json")
        save(f, p)
        rows.append(dict(row, packet=rel(f), packet_hash=identity(p), initial_packet=row["packet"]))
    val = dict(
        original,
        rows=rows,
        source_intake=identity(original),
        amendment="Pre-generation normalization removes template-only duties. Public caller-versus-interface integration precedence is grounded in both literal anchors; no task was replaced.",
    )
    save(path, val)
    return val


def freeze():
    p = DEST / "protocol.json"
    if p.exists():
        return read(p)
    gate = read(eng.ART / "gate.json")
    if not gate["passed"]:
        raise ValueError("Engineering qualification incomplete")
    panel = final_panel()
    lib = eng.build_library()
    cap = eng.freeze()
    plan = dict(
        panel=identity(panel),
        gate=digest(eng.ART / "gate.json"),
        library=lib["revision"],
        arms=ARMS,
        model="deepseek-flash",
        thinking=False,
        max_output=4500,
        logical_cap=100000,
        cash_ceiling=cap["spending_ceiling"],
        physical_opening=eng.campaign.account()["paid"],
        factors=dict(A=[False, False], B=[True, False], C=[False, True], D=[True, True]),
        prompts=[identity(eng.design.BASE_PROMPT), identity(eng.design.REFINE_PROMPT)],
        implementation={
            rel(f): digest(f)
            for f in (Path(__file__), Path(eng.design.__file__), Path(eng.memory.__file__))
        },
        judge_dimensions=RUBRIC,
        judge_flags=FAULTS,
        quality_endpoint="Sum of eight blinded dimensions. Substitute 0 only for an actual invalid design. Unknown ratings remain bounded, complete-pair sensitivity separate. Average arms within each paired task and repositories equally.",
        blind="Condition labels, cards, refinement history and outcome omitted. Two complementary blind opinions where available. Cross-family results reported separately; unresolved disagreement retained.",
    )
    save(p, plan)
    return plan


def one(row, arm, plan, records):
    root = RUN / arm / str(row["index"])
    f = DEST / "decisions" / arm / (str(row["index"]) + ".json")
    if f.exists():
        return read(f)
    packet = read(ROOT / row["packet"])
    if identity(packet) != row["packet_hash"]:
        raise ValueError("Changed task packet")
    refine, with_memory = plan["factors"][arm]
    cards = eng.memory.retrieve(records, "opening", packet) if with_memory else []
    client = DecisionClient(
        root,
        dict(index=row["index"], instance_id=row["task"]),
        f"v281-opening-{arm}",
        plan["logical_cap"],
        plan["cash_ceiling"],
    )
    material = dict(
        public_project={**packet, "task": "public-site-" + str(row["index"])},
        organization_experience=cards,
    )
    schema = eng.design.schema(packet)
    phases = []
    prior = None
    start = time.time()
    for phase in ["draft", "refine"] if refine else ["draft"]:
        data = (
            material
            if phase == "draft"
            else dict(**material, draft=prior, diagnostic=phases[-1]["diagnostic"])
        )
        system = (
            eng.design.BASE_PROMPT
            if phase == "draft"
            else eng.design.BASE_PROMPT + " " + eng.design.REFINE_PROMPT
        )
        wire = request(system, data, schema, "submit_organization")
        wire["max_tokens"] = plan["max_output"]
        try:
            resp = client.ask(wire, phase)
        except Exception as e:
            phases.append(dict(phase=phase, technical=str(e)[:250], wire=identity(wire)))
            break
        try:
            offered = eng.design.parse(resp)
            diagnostic = eng.design.diagnosis(packet, offered)
        except (ValueError, KeyError, TypeError) as e:
            offered = None
            diagnostic = dict(message=str(e)[:240])
        prior = (
            offered
            if offered is not None
            else (resp["choices"][0]["message"].get("tool_calls") or [])[:1]
        )
        phases.append(
            dict(
                phase=phase,
                wire=identity(wire),
                offered=offered,
                diagnostic=diagnostic,
                usage=resp["usage"],
                provider_response=resp.get("id"),
            )
        )
    last = phases[-1]
    status = "unknown" if "technical" in last else "invalid" if last["diagnostic"] else "valid"
    out = dict(
        task=row["task"],
        arm=arm,
        source_packet=row["packet_hash"],
        phases=phases,
        status=status,
        cards=cards,
        library=plan["library"],
        elapsed_s=time.time() - start,
    )
    if status == "valid":
        graph, ops = eng.design.compile_design(packet, last["offered"])
        out.update(native_graph=graph, operations=ops)
    save(f, out)
    return out


def run():
    plan = freeze()
    if any(digest(ROOT / f) != h for f, h in plan["implementation"].items()):
        raise ValueError("Unexpected change after v281 freeze")
    records = eng.memory.load(eng.LIBRARY, plan["library"])
    jobs = [(r, a) for r in final_panel()["rows"] for a in ARMS]
    with ThreadPoolExecutor(12) as pool:
        results = list(pool.map(lambda j: one(*j, plan, records), jobs))
    save(
        DEST / "dispatch.json",
        dict(planned=80, recorded=len(results), status=Counter(x["status"] for x in results)),
    )


if __name__ == "__main__":
    {"intake": intake, "freeze": freeze, "run": run}[sys.argv[1]]()
