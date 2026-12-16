"""Conservative post-grading evidence for changed Python lines. Never modify official logs."""

from pathlib import Path
import re
import json
import hashlib


def changed_lines(patch):
    removed_start = False
    result = set()
    path = pos = None
    for line in patch.splitlines():
        if line.startswith("diff --git "):
            path = pos = None
            removed_start = False
        elif pos is None and line.startswith("+++ b/"):
            path = line[6:]
        elif line.startswith("@@ "):
            m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", line)
            pos = int(m[1]) if m else None
        elif path and pos is not None:
            if line.startswith("-") and pos == 1:
                removed_start = True
            if line.startswith("+") or (
                line.startswith(" ") and pos == 1 and removed_start and line[1:2] in (" ", "\t")
            ):
                result.add((path, pos, line[1:].strip()))
            if line.startswith((" ", "+")):
                pos += 1
    return result


def evidence(folder, iid, patch, *, named_frames=False):
    reports = list(folder.rglob("report.json"))
    if not patch or len(reports) != 1:
        return None
    directory = reports[0].parent
    raw = json.loads(reports[0].read_bytes())[iid]
    if not (
        raw.get("resolved") is False
        and raw.get("infra_failure") is False
        and raw.get("patch_exists") is True
        and raw.get("patch_successfully_applied") is False
    ):
        return None
    if (directory / "patch.diff").read_bytes() != patch:
        return None
    log = (directory / "run_instance.log").read_text(errors="replace")
    text = (directory / "test_output.txt").read_text(errors="replace")
    if (
        ">>>>> Start Test Output" not in text
        or ">>>>> End Test Output" not in text
        or not re.search(r"^>>>>> Test Exit Code: [1-9]\d*$", text, re.M)
    ):
        return None
    body = text.partition(">>>>> Start Test Output")[2].partition(">>>>> End Test Output")[0]
    frame = r"(?:<module>|[A-Za-z_]\w*)" if named_frames else "<module>"
    frames = list(
        re.finditer(
            r'^\s*File "/testbed/([^"\n]+\.py)", line (\d+)(?:, in ' + frame + r')?\n[ \t]+([^\n]+)\n(?:[ \t]*[~^]+\n)?(SyntaxError|IndentationError|TabError|NameError): ([^\n]+)',
            body,
            re.M,
        )
    )
    if not frames:
        return None
    path, num, source, kind, detail = frames[-1].groups()
    if ("Applied patch " + path + " cleanly.") not in log or (
        path,
        int(num),
        source.strip(),
    ) not in changed_lines(patch.decode()):
        return None
    return dict(
        reason="candidate_import_failure",
        file=path,
        line=int(num),
        exception=kind,
        detail=detail[:180],
        patch_sha256=hashlib.sha256(patch).hexdigest(),
        report=reports[0].relative_to(folder).as_posix(),
    )


def historical():
    root = Path(__file__).resolve().parents[2]
    gen = root / "runs/coding-baselines-25-20261130/generation/osa-local-v320"
    rows = []
    for item in sorted(gen.glob("?-?/*/endpoints.json")):
        d = item.parent
        ends = json.loads(item.read_bytes())
        for name, record in ends.items():
            if record["resolved"] is not None:
                continue
            receipt = root / record["receipt"]
            patch = (d / "locked.patch").read_bytes()
            assert hashlib.sha256(patch).hexdigest() == record["patch"]
            review = evidence(receipt.parent, d.name, patch)
            rows.append(
                dict(
                    task=d.name,
                    arm=d.parent.name,
                    endpoint=name,
                    recorded=None,
                    reviewed=False if review else None,
                    evidence=review,
                )
            )
    print([(x["task"], x["endpoint"], x["reviewed"]) for x in rows])
    (root / "artifacts/local-v321/review-v320.json").write_text(json.dumps(rows, indent=2) + "\n")


if __name__ == "__main__":
    historical()
