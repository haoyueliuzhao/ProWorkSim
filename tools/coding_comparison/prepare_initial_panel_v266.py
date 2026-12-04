"""Freeze a new public-only organization panel and index the pinned actor's initial source."""

import ast
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[2]
VERSION = "osa-initial-v266"
ART = ROOT / "artifacts" / VERSION
RUN = ROOT / "runs/coding-baselines-25-20261130"
GEN = RUN / "generation" / VERSION
POOL = ("member_001", "member_002")
# Order and literal public obligations fixed before constructing or reviewing any organization.
# First eight eligible in this order form the scored development panel.
CASES = [
    (
        "django__django-14373",
        "low",
        ("always return a four-digit year padded with zeros", "year < 1000"),
    ),
    (
        "pytest-dev__pytest-7571",
        "regression",
        (
            "The log levels set are restored automatically at the end of the test",
            'It prints "0" for pytest<6, "42" after.',
        ),
    ),
    (
        "pydata__xarray-3677",
        "modules",
        ("expected = xr.merge([ds, da])  # works fine", "ds.merge(da)  # fails"),
    ),
    (
        "sympy__sympy-24539",
        "compatibility",
        (
            "pass the wrong number of symbols, and get an error message",
            "pass the right number of symbols, and it ignores them",
        ),
    ),
    (
        "scikit-learn__scikit-learn-14053",
        "low",
        (
            "`export_text` returns `IndexError` when there is single feature.",
            "export_text(tree, feature_names=['sepal_length'])",
        ),
    ),
    (
        "sphinx-doc__sphinx-8721",
        "modules",
        ("viewcode_enable_epub=False", "module pages should not be created for epub by default."),
    ),
    (
        "pydata__xarray-6938",
        "regression",
        (
            "`.swap_dims()` can modify the original object",
            "# ^ Produces a Dataset with dimension coordinate 'lev'",
            "I expected it not to modify the original object.",
        ),
    ),
    (
        "scikit-learn__scikit-learn-25747",
        "multistage",
        (
            "use a custom transformer in a feature union which aggregates data",
            "When I use default `numpy` output it works fine.",
            "No error is thrown when using `pandas` transform output.",
        ),
    ),
    (
        "matplotlib__matplotlib-24570",
        "low",
        (
            "the options `top` and `bottom` seems reversed",
            "pack = HPacker(children=[da1, da2], pad=10, sep=10, align=align)",
        ),
    ),
    (
        "django__django-11964",
        "compatibility",
        (
            "def test_created_object_is_str(self):",
            "def test_retrieved_object_is_str(self):",
            'self.assertEqual(str(my_object.my_str_value), "first")',
        ),
    ),
    (
        "scikit-learn__scikit-learn-12682",
        "modules",
        (
            "`SparseCoder` doesn't expose `max_iter` for `Lasso`",
            "It sets some of the `Lasso`'s parameters, but not `max_iter`",
        ),
    ),
    (
        "django__django-17084",
        "multistage",
        (
            "aggregates over Window functions",
            'DJR_total=Sum("DJR")',
            'cumul_DJR_total=Sum("cumul_DJR")',
        ),
    ),
]


def read(p):
    return json.loads(Path(p).read_bytes())


def save(p, value):
    import os

    p.parent.mkdir(parents=True, exist_ok=True)
    temp = p.with_name(p.name + f".{os.getpid()}.tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    temp.replace(p)


def digest(value):
    return sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def freeze():
    if (ART / "intake.json").exists():
        raise ValueError("Task intake already frozen")
    old = {
        r["instance_id"]
        for r in read(ROOT / "artifacts/coding-baselines-25-20261130/osa-retest.json")["rows"]
    }
    for tag in ("osa-react-v264", "osa-react-v264-1"):
        old.update(r["task"] for r in read(ROOT / "artifacts" / tag / "results.json")["rows"])
    ids = {iid for iid, _, _ in CASES}
    assert not (ids & old) and len(ids) == 12
    configs = {}
    for p in (ROOT / "runs/software-benchmark-v064/full-verified-r1/configs").glob("*.json"):
        c = read(p)
        if c["instance_id"] in ids and c["group_id"] == "DEEPSEEK_PROJECT_B5000K":
            assert c["instance_id"] not in configs
            configs[c["instance_id"]] = p, c
    rows = []
    for i, (iid, stratum, quotes) in enumerate(CASES):
        path, c = configs[iid]
        t = c["public_task"]
        mapping = read(c["scorer_request_base"]["baseline_mapping"]["path"])
        if not (
            all(s in t["problem_statement"] for s in quotes)
            and c["public_test_entry"]["admitted"]
            and not c["hidden_material_in_actor_payload"]
            and mapping["actor_tree_equals_official_tree"]
            and t["base_commit"] == mapping["dataset_base"]
        ):
            raise ValueError(f"Public provenance or environment mismatch for {iid}")
        rows.append(
            dict(
                index=i,
                instance_id=iid,
                repo=t["repo"],
                stratum=stratum,
                base_commit=t["base_commit"],
                image_name=c["scorer_request_base"]["image"]["image_id"],
                configuration=dict(
                    path=str(path),
                    bytes=path.stat().st_size,
                    sha256=sha256(path.read_bytes()).hexdigest(),
                ),
                requirements=[
                    dict(id=f"R{n + 1}", exact_public_quote=s) for n, s in enumerate(quotes)
                ],
                actor_image=mapping["actor_image_id"],
                actor_head=mapping["actor_head"],
                base_tree=mapping["actor_tree"],
            )
        )
    save(
        ART / "intake.json",
        dict(
            version=VERSION,
            rows=rows,
            excluded_v265_and_scored_development=True,
            selection="Purposive public issue and executable tests; complexity strata and order fixed before graph generation. New to these OSA panels, historically exposed Verified development data.",
            strata=dict(Counter(r["stratum"] for r in rows)),
            scored_target=8,
            planning_target=12,
        ),
    )


def source_packet(row, *, generation=None, artifacts=None, container_label="proworksim.v266.intake"):
    iid = row["instance_id"]
    cfg = read(row["configuration"]["path"])
    issue = cfg["public_task"]["problem_statement"]
    dest = (generation or GEN) / "source" / iid / "initial.tar.gz"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        tmp = dest.with_suffix(".partial")
        socket = "unix://" + str(ROOT / "runs/software-panel-v053/docker/docker.sock")
        cmd = [
            "docker",
            "-H",
            socket,
            "run",
            "--rm",
            "--pull=never",
            "--label",
            container_label + "=" + iid,
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--cpus=1",
            "--memory=1g",
            "--pids-limit=96",
            "--entrypoint",
            "git",
            row["actor_image"],
            "-C",
            "/testbed",
            "archive",
            "--format=tar.gz",
            row["actor_head"],
        ]
        with tmp.open("wb") as stream:
            subprocess.run(cmd, stdout=stream, check=True, timeout=210)
        tmp.replace(dest)
    # Rank code using names in the public issue. Keep source and test examples separately.
    words = set(
        re.findall(
            r"[A-Za-z_]\w{3,}", issue.partition("### Environment")[0].partition("#### Versions")[0]
        )
    )
    common = {
        "test",
        "self",
        "this",
        "that",
        "print",
        "return",
        "from",
        "import",
        "class",
        "None",
        "True",
        "False",
        "name",
        "Description",
        "Expected",
        "Results",
        "version",
    }
    words -= common
    ranked = {False: [], True: []}
    tops = Counter()
    module_paths = set()
    with tarfile.open(dest, "r|gz") as archive:
        for member in archive:
            p = PurePosixPath(member.name)
            tops[p.parts[0]] += 1
            if not member.isfile() or p.suffix != ".py" or member.size > 700_000:
                continue
            module_paths.add(str(p))
            raw = archive.extractfile(member).read()
            text = raw.decode("utf-8", errors="replace")
            test = any(k.lower().startswith(("test_", "tests")) for k in p.parts)
            symbols = set(re.findall(r"^\s*(?:class|def)\s+([A-Za-z_]\w*)", text, re.M))
            hits = sorted(words & symbols)
            path_hit = sum(1 for w in words if len(w) > 4 and w.lower() in str(p).lower())
            citations = str(p) in issue
            rank = 80 * citations + sum(min(len(w), 20) for w in hits) + 5 * min(6, path_hit)
            if test and rank < 4:
                rank += sum(1 for w in sorted(words) if len(w) > 5 and w in text)
            if rank <= 0:
                continue
            group = ranked[test]
            group.append((rank, str(p), hits, text, sha256(raw).hexdigest()))
            group.sort(key=lambda e: (-e[0], e[1]))
            del group[4 if not test else 2 :]
    facts = []
    edges = []
    for _, p, hits, code, file_hash in ranked[False] + ranked[True]:
        try:
            tree = ast.parse(code)
        except (SyntaxError, ValueError):
            continue
        symbols = []
        imports = []
        lines = code.splitlines()
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)) and (
                n.name in hits or (not hits and len(symbols) < 3)
            ):
                symbols.append(
                    dict(name=n.name, line=n.lineno, declaration=lines[n.lineno - 1].strip()[:190])
                )
            elif isinstance(n, ast.ImportFrom) and n.module:
                imports.append((n.module, n.lineno))
        ref = "F" + str(len(facts) + 1)
        facts.append(
            dict(
                id=ref,
                kind="tracked_source",
                path=p,
                sha256=file_hash,
                symbols=symbols[:10],
                basis="initial_tree",
            )
        )
        for module, no in imports:
            rel = module.replace(".", "/") + ".py"
            matches = [k for k in module_paths if k == rel or k.endswith("/" + rel)]
            if len(matches) == 1:
                edges.append(
                    dict(
                        id=f"E{len(edges) + 1}",
                        source=p,
                        target=matches[0],
                        line=no,
                        rank="static_candidate",
                        meaning="source import, task ordering unproven",
                    )
                )
                if sum(e["source"] == p for e in edges) >= 3:
                    break
    if not facts:
        raise ValueError(f"No public source evidence for {iid}")
    packet = dict(
        task=iid,
        repo=row["repo"],
        base_commit=row["base_commit"],
        base_tree=row["base_tree"],
        issue=issue,
        repository_roots=sorted(tops, key=lambda k: (-tops[k], k))[:20],
        code=facts,
        relations=edges,
        confirmed_prerequisites=[],
        test_entry=cfg["public_test_entry"]["argv"],
        obligations=row["requirements"],
        member_pool=[
            dict(
                id=m,
                available=True,
                observed_skill_samples=0,
                capability="same coding model; repository editing and public tests",
            )
            for m in POOL
        ],
        candidate_member=dict(id="member_003", active=False),
        team_tokens=5000000,
        final_signer=POOL[0],
    )
    save((artifacts or ART) / "inputs" / (iid + ".json"), packet)
    return dict(
        task=iid,
        packet_hash=digest(packet),
        files=len(facts),
        candidate_imports=len(edges),
        repository_tree=row["base_tree"],
    )


if __name__ == "__main__":
    if sys.argv[1] == "freeze":
        freeze()
    elif sys.argv[1] == "sources":
        rows = read(ART / "intake.json")["rows"]
        with ThreadPoolExecutor(3) as pool:
            receipts = list(pool.map(source_packet, rows))
        save(ART / "source-receipts.json", receipts)
