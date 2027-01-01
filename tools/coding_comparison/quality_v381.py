"""Provisional cross-task matching. No grade or hidden test names enter writer or OSA inputs."""

from inputs_v381 import ART, CACHE, PREV, read, fixed
from intake_v376 import TASKS, sha
from collections import Counter
import ast

PICKS = [
    629,
    618,
    609,
    434,
    58,
    78,
    40,
    413,
    376,
    453,
    429,
    417,
    608,
    592,
    593,
    103,
    248,
    247,
    466,
    488,
    176,
    212,
    193,
    499,
    180,
    137,
    169,
    37,
    16,
    161,
]


def main():
    old = ART.parent / "local-v376"
    rows = read(old / "catalog.json")["rows"]
    cohorts = read(old / "cohorts.json")["clusters"]
    used = {x["row"] for x in rows if x["previous"]} | {
        n for c in cohorts for n in c["stages"].values()
    }
    for f in (old / "G1.json", PREV / "G2.json"):
        iids = read(f)["pro"]
        used.update(x["row"] for x in rows if x["iid"] in iids)

    def patch(n):
        d = TASKS / rows[n]["iid"]
        return sha(
            b"\n".join(
                x
                for x in (d / "solution/gold_patch.diff").read_bytes().splitlines()
                if not x.startswith((b"index ", b"@@"))
            )
        )

    issues = {rows[i]["issue"] for i in used}
    trees = {(rows[i]["repo"], rows[i]["base"]) for i in used}
    patches = {patch(i) for i in used}
    panel = {}
    inspection = {}
    for group, n in zip(cohorts, PICKS, strict=True):
        r = rows[n]
        root = TASKS / r["iid"]
        marker = (r["repo"], r["base"])
        key = patch(n)
        cfg = read(root / "tests/config.json")

        def cases(k):
            return ast.literal_eval(cfg[k]) if isinstance(cfg[k], str) else cfg[k]

        ft, pt = cases("fail_to_pass"), cases("pass_to_pass")
        if (
            r["issue"] in issues
            or marker in trees
            or key in patches
            or not ft
            or r["lang"] != rows[group["stages"]["G1"]]["lang"]
        ):
            print(
                "conflict",
                group["cluster"],
                n,
                n in used,
                r["issue"] in issues,
                marker in trees,
                key in patches,
                len(ft),
                len(pt),
                r["lang"],
                rows[group["stages"]["G1"]]["lang"],
            )
            continue
        issues.add(r["issue"])
        trees.add(marker)
        patches.add(key)
        g = group["cluster"]
        panel[g] = dict(
            row=n,
            repo=r["repo"],
            title=r["title"],
            mechanism=group["mechanism"],
            contract=group["contract"],
            issue=r["issue"],
            normalized_patch=key,
            targets=len(ft),
            regressions=len(pt),
            regression_control_required=not bool(pt),
        )
        inspection[g] = dict(
            row=n,
            mechanism=group["mechanism"],
            contract=group["contract"],
            issue=(root / "instruction.md").read_text(),
            target_names=ft[:25],
            target_count=len(ft),
            regressions=len(pt),
            regression_control_required=not bool(pt),
        )
    if len(panel) == 30:
        fixed(ART / "shortlist.json", panel)
        fixed(CACHE / "quality.json", inspection)
        print(Counter(x["repo"] for x in panel.values()))


if __name__ == "__main__":
    main()
