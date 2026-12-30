"""Runs inside a networkless actor. Discover from the current public checkout only."""

import os
from pathlib import Path
import re
import shlex
import signal
import subprocess
import tempfile
import time
import hashlib

if __name__ != "__main__":
    from .evidence import structured_check, check_feedback


def words(text):
    parts = re.sub("([a-z])([A-Z])", r"\1 \2", text).lower()
    return set(re.findall("[a-z0-9]{3,}", parts)) - {
        "tests",
        "test",
        "models",
        "django",
        "model",
        "the",
        "and",
        "for",
        "with",
        "from",
    }


def targets(files, runner):
    result = set()
    for path in files:
        if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_./-]*\.py", path) or ".." in path:
            continue
        file = Path(path)
        if runner == "django":
            if (
                len(file.parts) >= 3
                and file.parts[0] == "tests"
                and file.name.startswith("test")
                and file.parts[1].isidentifier()
            ):
                result.add(file.parts[1])
        elif file.name.startswith("test_") or file.name.endswith("_test.py"):
            result.add(path)
    return sorted(result)


def ranked(names, query):
    """Never backfill with unrelated short labels. A selector can suggest a file only."""
    path = query.strip().split("::", 1)[0].removeprefix("/testbed/")
    keys = words(path) - {"init", "src", "lib"}
    # Repository names and shared directories alone rarely identify the behavior.
    # Preserve short Python module names such as cm.py or fu.py as whole tokens.
    file_terms = set()
    for stem in re.findall(r"([a-zA-Z_][a-zA-Z_0-9]*)[.]py\b", path):
        file_terms.update(
            w
            for w in re.findall("[a-z0-9]{2,}", stem.lower())
            if w not in {"test", "init", "tests"}
        )
    matches = []
    for name in names:
        exact = name == path
        basename = Path(name).name == Path(path).name
        stem_terms = set(re.findall("[a-z0-9]{2,}", Path(name).stem.lower()))
        hits = (file_terms & stem_terms) if file_terms else (words(name) & keys)
        if exact or basename or hits:
            matches.append(
                (
                    not exact,
                    not basename,
                    -len(hits),
                    -sum(map(len, hits)),
                    len(name),
                    name,
                    sorted(hits),
                )
            )
    return [dict(target=name, matched=hits, via="name") for *_, name, hits in sorted(matches)[:6]]


def symbol_hits(names, query, tree, runner, *, root="/testbed"):
    """Count a literal Python identifier in public test modules at this exact tree."""
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]{2,95}", query) or not re.fullmatch(
        "[0-9a-f]{40}", tree
    ):
        return []
    paths = (
        ["tests/*/test*.py"] if runner == "django" else ["test_*.py", "*/test_*.py", "*_test.py"]
    )

    # Test names are much stronger evidence of intent than frequent incidental calls.
    # Count matches inside git; only file paths and counts leave the subprocess.
    def counts(flags, pattern):
        found = subprocess.run(
            ["git", "grep", "--threads=1", "-I", "-c", *flags, "-e", pattern, tree, "--", *paths],
            cwd=root,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=4,
        )
        if found.returncode not in (0, 1):
            raise ValueError("test search unavailable")
        out = {}
        for line in found.stdout.decode(errors="replace").splitlines():
            file, _, count = line.removeprefix(tree + ":").rpartition(":")
            if count.isdecimal() and int(count) > 0:
                out[file] = int(count)
        return out

    try:
        direct = counts(
            ["-i", "-E"],
            r"^[[:space:]]*(async[[:space:]]+)?def[[:space:]]+test_([[:alnum:]_]+_)?"
            + query
            + r"(_[[:alnum:]_]*)?[[:space:]]*[(]",
        )
        uses = counts(["-w", "-F"], query)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    labels = set(names)
    best = {}
    for file in sorted(direct.keys() | uses.keys()):
        for label in targets([file], runner):
            if label not in labels:
                continue
            rank = (direct.get(file, 0), uses.get(file, 0))
            if label not in best or rank > best[label][0]:
                best[label] = (rank, file)
    order = sorted(best, key=lambda n: (-best[n][0][0], -best[n][0][1], n))
    return [
        dict(
            target=name,
            via="test_name" if best[name][0][0] else "identifier",
            matched=[query],
            file=best[name][1],
        )
        for name in order[:6]
    ]


def discover(names, query, tree, entry):
    label = query.strip()
    by_name = ranked(names, label)
    if label in names or (by_name and Path(by_name[0]["target"]).name == label):
        return by_name
    hits = symbol_hits(names, label, tree, entry.get("runner"))
    suggestions = {r["target"]: r for r in (hits or [])}
    for r in by_name:
        suggestions.setdefault(r["target"], r)
    return list(suggestions.values())[:6] if suggestions or hits is not None else None


def test_index(base, tree, entry, issue):
    def git_text(*args):
        return subprocess.check_output(["git", *args], cwd="/testbed").decode(errors="replace")

    files = git_text("ls-tree", "-r", "--name-only", tree).splitlines()
    names = targets(files, entry["runner"])
    diff = git_text("diff", "--name-only", base, tree)
    return names, ranked(names, diff or issue)


def materialize(root, tree):
    # A temporary Git index preserves the worker's actual files and staging area.
    env = dict(os.environ, GIT_INDEX_FILE=str(root.parent / "idx"))
    root.mkdir()
    for args in (["read-tree", tree], ["checkout-index", "--all", "--prefix=" + str(root) + "/"]):
        subprocess.run(
            ["git", *args],
            cwd="/testbed",
            env=env,
            check=True,
            stdout=subprocess.DEVNULL,
            timeout=25,
        )


def added_probe(base, local, candidate, target, runner):
    """One new regular Python test from the local snapshot. Never replace existing source."""
    if (
        not isinstance(target, str)
        or len(target) > 240
        or not re.fullmatch(r"(?:[A-Za-z_0-9][A-Za-z_0-9.-]*/)*test_[a-zA-Z_0-9]+[.]py", target)
    ):
        return None
    if runner == "django" and (not target.startswith("tests/") or len(target.split("/")) < 3):
        return None
    if any(not re.fullmatch("[0-9a-f]{40}", v) for v in (base, local, candidate)):
        return None

    def git(*args):
        return subprocess.check_output(["git", *args], cwd="/testbed", timeout=10)

    def item(version):
        return git("ls-tree", version, "--", target)

    try:
        if item(base):
            return None
        row = item(local)
        if not row.startswith((b"100644 blob ", b"100755 blob ")) or item(candidate) not in (
            b"",
            row,
        ):
            return None
        blob = row.split()[2].decode()
        if int(git("cat-file", "-s", blob)) > 256 * 1024:
            return None
        return dict(target=target, tree=local, blob=blob, body=git("cat-file", "blob", blob))
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def install_probe(root, probe):
    path = root / probe["target"]
    for part in path.relative_to(root).parents:
        if (root / part).is_symlink():
            raise ValueError("unsafe test directory")
    if path.is_symlink():
        raise ValueError("unsafe test file")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if not path.is_file() or path.read_bytes() != probe["body"]:
            raise ValueError("conflicting test file")
    else:
        with path.open("xb") as f:
            f.write(probe["body"])


def execute_public(entry, target, tree, *, seconds=90, probe=None):
    with tempfile.TemporaryDirectory(prefix="public-check-") as work:
        root = Path(work) / "repo"
        materialize(root, tree)
        if probe:
            install_probe(root, probe)
            if entry["runner"] == "django":
                target = target.removeprefix("tests/").removesuffix(".py").replace("/", ".")
        args = shlex.split(entry["command"].removeprefix("cd /testbed && ")) + [target]
        env = dict(
            os.environ, PYTHONPATH=str(root), PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1"
        )
        # Bind the selected test content too. Equal commands can run edited tests.
        selected = target.split("::")[0]
        if entry["runner"] == "django":
            selected = "tests/" + selected.replace(".", "/")
            if (root / (selected + ".py")).is_file():
                selected += ".py"
        path = root / selected
        test_hash = None
        if path.is_file() and not path.is_symlink():
            test_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        elif path.is_dir() and not path.is_symlink():
            tree_entry = subprocess.run(["git","rev-parse","--verify",tree+":"+selected],
                                        stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
            if tree_entry.returncode==0:
                test_hash = hashlib.sha256(tree_entry.stdout).hexdigest()
        start = time.monotonic()
        with tempfile.TemporaryFile() as log, tempfile.TemporaryFile() as err:
            proc = subprocess.Popen(
                args,
                cwd=root,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=err,
                start_new_session=True,
            )
            try:
                code = proc.wait(timeout=seconds)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
                code = -1
            def tail(file):
                size=file.tell()
                file.seek(max(0,size-16000))
                return file.read().decode(errors="replace").replace(str(root), "<snapshot>"), size
            stdout,nout=tail(log)
            stderr,nerr=tail(err)
        return dict(tree=tree,exit_code=code,output=(stdout+"\n"+stderr).strip(),
                    stdout=stdout,stderr=stderr,stdout_bytes=nout,stderr_bytes=nerr,
                    test_hash=test_hash,duration=round(time.monotonic()-start,4))


def check_public(entry, base, tree, mode, target, names, *, seconds=90, local_probe_tree=None):
    probe = None
    if local_probe_tree and mode == "compare" and tree != base:
        probe = added_probe(base, local_probe_tree, tree, target, entry["runner"])
        if probe:
            names = [*names, target]
    if mode not in ("run", "compare") or target not in names:
        choices = discover(names, target, tree, entry)
        invalid = mode != "find"
        record = dict(invalid=True, target=target, mode=mode) if invalid else None
        if invalid:
            record["available"] = [x["target"] for x in (choices or [])[:4]]
        if choices:
            tip = "Copy ONE exact target from available into run or compare. A name or identifier match does not establish coverage."
        else:
            tip = (
                ("Lookup unavailable." if choices is None else "No matching target.")
                + " Try find with a public function or class name, or inspect the test directory. Use terminal for standalone scripts."
            )
        return record, dict(
            status="invalid_target" if invalid else "discovery",
            outcome="target_not_found" if invalid else "discovery",
            executed=False,
            available=choices or [],
            note="No test ran. " + tip,
        )
    rows = []
    for version in dict.fromkeys([base, tree] if mode == "compare" else [tree]):
        try:
            result = execute_public(
                entry, target, version, seconds=seconds, **({"probe": probe} if probe else {})
            )
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            result = dict(
                tree=version,
                exit_code=None,
                output="Checkout or runner unavailable: " + type(exc).__name__,
            )
        rows.append(result)
    receipt = dict(target=target, mode=mode, runs=rows)
    if probe:
        receipt.update(probe_tree=probe["tree"], probe_blob=probe["blob"])
    display = [
        dict(tree=r["tree"], exit_code=r["exit_code"], tail=r["output"][-2400:]) for r in rows
    ]
    result = structured_check(receipt, entry, tree, tree)
    return receipt, dict(
        verification=check_feedback(result),
        **(dict(same_added_test=probe["blob"], test_source=probe["tree"]) if probe else {}),
        target=target,
        base=base,
        checkout=tree,
        runs=display,
        note="Compare observed behavior. Exit -1 means timeout. A setup error or zero cases cannot establish correctness.",
    )


PUBLIC_MAX_SECONDS = 90


def public_schema(function):
    """Exact on-wire public_test contract shared by the owner and investigator."""
    params = function["parameters"]
    props = params["properties"]
    props.pop("rejection", None)
    props["timeout"] = dict(
        anyOf=[
            dict(type="integer", minimum=1, maximum=PUBLIC_MAX_SECONDS),
            dict(type="string", pattern=r"^(?:[1-9]|[1-8][0-9]|90)$"),
        ],
        description="Optional seconds per checkout (1 to 90, default 90).",
    )
    props["target"].update(minLength=1, pattern=r"\S")
    params.update(required=["mode", "target"], additionalProperties=False)
    if "finding" in props:
        params["dependencies"] = {"finding": {"properties": {"mode": {"enum": ["compare"]}}}}
    function["description"] += (
        " Use mode and target, never command or flags. Example: public_test(mode='compare', target='<one listed target>')."
    )


def public_arguments(params, raw):
    """Never execute a model command through the constrained public launcher."""

    def error(field, expected):
        return {
            "field": field,
            "expected": expected,
            "status": "rejected",
            "executed": False,
            "hint": "Use mode and target only, e.g. mode=find with target set to a keyword. Use terminal for shell commands.",
        }

    props = params["properties"]
    if not isinstance(raw, dict):
        return error("arguments", "JSON object")
    for k in raw:
        if k not in props:
            return error(k, list(props))
    for k, p in props.items():
        if k not in raw and k not in params["required"]:
            continue
        v = raw.get(k)
        if k == "timeout":
            if isinstance(v, str) and re.fullmatch(p["anyOf"][1]["pattern"], v):
                continue
            bounds = p["anyOf"][0]
            if type(v) is not int or not bounds["minimum"] <= v <= bounds["maximum"]:
                return error(k, "1 to 90 seconds")
        elif (
            not isinstance(v, str)
            or ("enum" in p and v not in p["enum"])
            or (k == "target" and not v.strip())
        ):
            return error(k, p.get("enum", "nonempty text"))
    if "finding" in raw and raw["mode"] != "compare":
        return error("mode", "compare with finding")
    return None


def public_contract(function, peer_ids=(), *, peer_search=False):
    """Build the final, post-SDK schema. Keep only SDK metadata from the projection."""
    old = function["parameters"]["properties"]
    props = {name: old[name] for name in ("summary", "security_risk") if name in old}
    props.update(
        mode=dict(
            type="string",
            enum=["find", "run", "compare"],
            description="find lists targets. run checks this checkout. compare checks base then candidate, once if identical.",
        ),
        target=dict(
            type="string",
            minLength=1,
            pattern=r"\S",
            description="For find use a public identifier or test filename. For run/compare copy ONE exact name from suggested_public_targets or find. No command, flags or shell.",
        ),
        timeout=dict(
            anyOf=[
                dict(type="integer", minimum=1),
                dict(type="string", pattern=r"^[1-9][0-9]{0,8}(?![\s\S])"),
            ],
            description=f"Optional seconds per checkout. Omit by default. Requests above {PUBLIC_MAX_SECONDS} are capped at {PUBLIC_MAX_SECONDS}.",
        ),
    )
    params = dict(
        type="object", properties=props, required=["mode", "target"], additionalProperties=False
    )
    if peer_ids:
        props["finding"] = dict(
            type="string",
            enum=list(peer_ids),
            description="Only with compare. Select a received snapshot instead of your checkout.",
        )
        modes = ["compare"]
        if peer_search:
            modes.append("find")
            props["finding"]["description"] = (
                "With find, search this received tree. With compare, use the SAME finding and one returned target to check base vs that tree. Omit for local work."
            )
        params["dependencies"] = {"finding": {"properties": {"mode": {"enum": modes}}}}
    function.update(
        parameters=params,
        description=(
            "Public repository tests only. Supply "
            + " and ".join(params["required"])
            + '. Example {"mode":"find","target":"parser"}. Use terminal for shell commands. A pass alone does not establish issue coverage.'
        ),
    )


def checked_public(params, raw):
    """Validate exactly the displayed schema and normalize only the requested time limit."""
    from jsonschema import Draft7Validator

    error = next(Draft7Validator(params).iter_errors(raw), None)
    if error:
        props = params["properties"]
        field = next(iter(error.path), None)
        if not field and isinstance(raw, dict):
            field = next((k for k in raw if k not in props), None) or next(
                (k for k in params["required"] if k not in raw), None
            )
        return dict(
            field=field or "arguments",
            expected=props.get(field, {}).get("description", list(props)),
            status="rejected",
            executed=False,
            hint="Use "
            + " and ".join(params["required"])
            + ' only. Example {"mode":"find","target":"parser"}. Use terminal for shell commands. '
            + error.message[:180],
        )
    if "timeout" in raw:
        raw["timeout"] = min(PUBLIC_MAX_SECONDS, int(raw["timeout"]))
    return None


def bounded_public(
    cache, entry, base, tree, mode, target, names, *, seconds, local_probe_tree, request
):
    """One worker, immutable inputs. A cache hit does not issue another run receipt."""
    import json

    identity = json.dumps(
        [entry["runner"], entry["command"], base, tree, mode, target, seconds, local_probe_tree],
        separators=(",", ":"),
    )
    if identity in cache:
        return None, dict(
            cache[identity],
            executed=False,
            reused=True,
            note="Same input and versions. This is a previous result, not a new execution. Choose a different behavior or change the candidate.",
        )
    record, display = check_public(
        entry, base, tree, mode, target, names, seconds=seconds, local_probe_tree=local_probe_tree
    )
    if record and not record.get("invalid"):
        result = structured_check(record, entry, tree, tree)
        both = [result] + ([result["reference"]] if result.get("reference") else [])
        if all(
            r.get("tests")
            and r.get("status") in ("passed", "failed")
            and not r.get("load_failure")
            and not r.get("import_issue")
            for r in both
        ):
            if len(both) == 2 and result["status"] == both[1]["status"] == "passed":
                display["note"] = (
                    "Both versions pass. This input does not demonstrate a repair. Seek an observable counterexample or preserved boundary."
                )
            if len(cache) >= 24:
                cache.pop(next(iter(cache)))
            cache[identity] = dict(display, original_request=request)
    return record, display
