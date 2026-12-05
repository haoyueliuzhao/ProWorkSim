"""Collect short equal-treatment native team prefixes; no strategy, grading or outcome selection."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json, re, subprocess, sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import organization_learning_v280 as eng
import run_managed_coding as managed
from organization_learning_v280 import ROOT, digest, identity, read, save, rel
from initial_budget_v266 import Meter
from run_offline_scorer_v096 import launch_spec

OUT = ROOT / "artifacts/osa-pattern-index-v287"
RUN = eng.RUN / "generation/osa-pattern-index-v287"
PLAN = OUT / "v288/protocol.json"
SALT = "v288-new-native-prefix-first-20261205-r1"
SOCKET = "unix://" + str(ROOT / "runs/software-panel-v053/docker/docker.sock")


def freeze():
    if PLAN.exists():
        return read(PLAN)
    old = ROOT / "artifacts/osa-response-retrieval-v284"
    previous = {
        r["task"]
        for f in (old / "protocol.json", old / "task-disjoint-confirmation/protocol.json")
        for r in read(f)["rows"]
    }
    # Any native historical OSA task, including older layouts, is ineligible for confirmation.
    for f in (eng.RUN / "generation").glob("osa-*"):
        for pattern in ("*", "*/*", "*/*/*"):
            previous.update(
                v.name for v in f.glob(pattern) if re.fullmatch(r"[\w.-]+__[\w.-]+-\d+", v.name)
            )
    prior_hist = eng.OLD / "history/archives.json"
    previous.update(r["task"] for r in read(prior_hist).values())
    available = set(
        subprocess.check_output(
            ["docker", "-H", SOCKET, "image", "ls", "--quiet", "--no-trunc"], text=True
        ).split()
    )
    groups = defaultdict(list)
    for f in (ROOT / "runs/software-benchmark-v064/full-verified-r1/configs").glob("*.json"):
        c = read(f)
        if c["group_id"] != "DEEPSEEK_PROJECT_B5000K" or c["instance_id"] in previous:
            continue
        t = c["public_task"]
        issue = t["problem_statement"]
        if (
            not c["public_test_entry"]["admitted"]
            or c["hidden_material_in_actor_payload"]
            or re.search(
                r"(?i)\b(?:CVE-\d|vulnerabilit\w*|exploits?|malware|payload injection|bypass authentication|remote code execution|privilege escalation|denial of service)\b",
                issue,
            )
        ):
            continue
        mapping = read(c["scorer_request_base"]["baseline_mapping"]["path"])
        if (
            not mapping["actor_tree_equals_official_tree"]
            or mapping["actor_image_id"] not in available
            or t["base_commit"] != mapping["dataset_base"]
        ):
            continue
        # One public obligation covers the original issue, without invented decomposition clues.
        groups[t["repo"]].append(
            dict(
                instance_id=c["instance_id"],
                repo=t["repo"],
                base_commit=t["base_commit"],
                requirements=[dict(id="scope_1", exact_public_quote=issue)],
                actor_image=mapping["actor_image_id"],
                actor_head=mapping["actor_head"],
                base_tree=mapping["actor_tree"],
                image_name=c["scorer_request_base"]["image"]["image_id"],
                configuration=dict(path=str(f), bytes=f.stat().st_size, sha256=digest(f)),
            )
        )
    rows = []
    for g in groups.values():
        g.sort(key=lambda r: identity([SALT, r["instance_id"]]))
    for depth in range(max(map(len, groups.values()))):
        for repo, g in sorted(groups.items()):
            if depth < len(g) and len(rows) < 40:
                i = len(rows)
                rows.append(dict(g[depth], index=i, cut=[4, 6, 8, 10][i % 4]))
    if len(rows) != 40 or len({r["repo"] for r in rows}) < 8:
        raise ValueError("Insufficient qualifying fresh tasks")
    start = eng.campaign.account()
    ceiling = min(start["paid"] + 45_000_000_000, eng.freeze()["spending_ceiling"])
    p = dict(
        rows=rows,
        eligible=sum(map(len, groups.values())),
        excluded_previous_tasks=sorted(previous),
        opening_account=start,
        spending_ceiling=ceiling,
        prefix_ceiling=ceiling - 9_000_000_000,
        selection="Equal-repository round-robin, fixed hash within repository; complete original issue only, no evaluations or patches read. No substitution after dispatch. Independent task identities; SWE Verified repositories and base model may be familiar.",
        cutoff="4/6/8/10 genuine worker opportunities fixed by index. Preserve all closures/technical unknowns. No OSA or coding grades. One team trajectory shared across retrieval conditions.",
        ceiling_new_yuan=45,
        model="DeepSeek Flash non-thinking",
        reference="Independent blank-context Codex and DeepSeek; disputed and unknown labels separately; do not promote on a development replay.",
    )
    save(PLAN, p)
    return p


def public_anchors():
    amendment = OUT / "v288/prefix-inputs-r1.json"
    if amendment.exists():
        return read(amendment)
    rows = read(PLAN)["rows"]
    inputs = {}
    for r in rows:
        issue = r["requirements"][0]["exact_public_quote"].strip()
        match = re.search(r"\n\s*\S|(?<=[.!?])\s+(?=\S)", issue)
        cut = (
            match.start()
            if match
            else next(m.start() for m in re.finditer(r"\s+", issue) if m.start() >= len(issue) // 3)
        )
        parts = [issue[:cut].strip(), issue[cut:].strip()]
        if not all(parts) or len(set(parts)) != 2:
            raise ValueError("Need two original public anchors")
        inputs[r["instance_id"]] = [
            dict(id="scope_" + str(i + 1), exact_public_quote=v) for i, v in enumerate(parts)
        ]
    result = dict(
        inputs=inputs,
        parent=digest(PLAN),
        reason="First zero-model startup identified the native two-anchor requirement. Split the same public issue into two contiguous literal excerpts; task selection, cut and budget unchanged.",
    )
    save(amendment, result)
    return result


def worker(i):
    p = read(PLAN)
    row = dict(p["rows"][i])
    row["requirements"] = public_anchors()["inputs"][row["instance_id"]]
    root = RUN / "prefixes-r1" / row["instance_id"]
    output = root / "episode"
    receipt = OUT / "v288/prefix-receipts-r1" / (str(i) + ".json")
    if receipt.exists():
        return
    if output.exists():
        raise ValueError("Prior attempt requires reconciliation; cannot issue a second prefix")
    root.mkdir(parents=True, exist_ok=True)
    last = {}

    class Capture(managed.Observer):
        def observe(self, outcome, facts):
            filtered = super().observe(outcome, facts)
            last.clear()
            last.update(filtered or facts or {})
            return {}

        def after_event(self, prepared, rt, outcome, osa_tokens):
            if self.w.protocol()["terminal"]:
                return None
            if rt.opportunities < row["cut"]:
                return None
            facts = dict(last)
            facts.setdefault(
                "coverage", self.envelope("prespecified independent decision boundary")
            )
            state = managed.policy.public_state(self.w, rt, facts, "O-DYNAMIC")
            save(OUT / "v288/states" / (str(i) + ".json"), state)
            save(
                root / "capture.json",
                dict(
                    task=row["instance_id"],
                    opportunity=rt.opportunities,
                    osa_tokens=osa_tokens,
                    state=identity(state),
                    actual_worker_tokens=rt.owner.adapter.ledger.actual,
                ),
            )
            return "independent_observation_captured"

    try:
        managed.generate(
            row,
            output,
            Meter(
                row,
                "v288-prefix",
                managed.runtime.first.LIMIT,
                path=ROOT / p["opening_account"]["ledger"],
                cash_limit=p["prefix_ceiling"],
                version="v288",
            ),
            mode="O2",
            observer_type=Capture,
        )
        r = read(output / "result.json")
        frame = root / "capture.json"
        save(
            receipt,
            dict(
                task=row["instance_id"],
                repo=row["repo"],
                status=r["status"],
                reason=r.get("error"),
                cleanup=r.get("cleanup_errors", []),
                source=rel(output / "result.json"),
                capture=read(frame) if frame.exists() else None,
            ),
        )
    except Exception as exc:
        save(
            receipt,
            dict(
                task=row["instance_id"],
                repo=row["repo"],
                status="technical_unknown",
                reason=str(exc)[:350],
                capture=None,
            ),
        )


def batch():
    p = read(PLAN)
    public_anchors()

    def invoke(row):
        i = row["index"]
        logs = RUN / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        cmd, env = launch_spec([str(Path(__file__).resolve()), "worker", str(i)])
        with (logs / (str(i) + ".log")).open("ab") as f:
            return subprocess.run(cmd, env=env, cwd=ROOT, stdout=f, stderr=f).returncode

    with ThreadPoolExecutor(4) as pool:
        codes = list(pool.map(invoke, p["rows"]))
    save(OUT / "v288/dispatch.json", dict(planned=len(codes), subprocess_exit=codes))


if __name__ == "__main__":
    if sys.argv[1] == "freeze":
        freeze()
    elif sys.argv[1] == "worker":
        worker(int(sys.argv[2]))
    elif sys.argv[1] == "batch":
        batch()
