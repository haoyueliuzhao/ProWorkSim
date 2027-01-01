"""Render all 60 comparisons, not just wins. IDs refer to the Pro V2 default table."""

from inputs_v378 import ART, read
import csv


def render():
    stats = read(ART / "G2-audit.json")
    claims = read(ART / "information.json")["by_arm"]
    with (ART / "pairs.csv").open("w", encoding="utf-8-sig", newline="") as f:
        fields = [
            "任务簇",
            "原表行号",
            "仓库",
            "种子",
            "S正确交付",
            "D0正确交付",
            "D+A正确交付",
            "S消耗",
            "D0消耗",
            "D+A消耗",
            "D0首次决定",
            "D+A首次决定",
            "D0增员次数",
            "D+A增员次数",
            "D0直接交接",
            "D+A直接交接",
            "D0应用次数",
            "D+A应用次数",
            "D0有效文字采用数",
            "D+A有效文字采用数",
            "D+A展示不同卡数",
            "零解析待核日志",
        ]
        out = csv.writer(f, lineterminator="\n")
        out.writerow(fields)
        for row in stats["rows"]:
            for s in ["37701", "37702"]:
                q = row[s]
                detail = [row["cluster"], row["row"], row["repo"], s]
                for k in ["passed", "tokens", "first", "added", "sent", "applications"]:
                    detail.extend(
                        q[g][k]
                        for g in (
                            ["S", "D0", "D+A"] if k in ("passed", "tokens") else ["D0", "D+A"]
                        )
                    )
                detail.extend(
                    sum(
                        e["seed"] == s and e["cluster"] == row["cluster"]
                        for e in claims[g]["direct_evidence"]
                    )
                    for g in ["D0", "D+A"]
                )
                detail.extend(
                    [
                        q["D+A"]["cards"],
                        ",".join(
                            z["arm"] + " " + z["cause"]
                            for z in stats["parser_review"]
                            if z["cluster"] == row["cluster"] and z["seed"] == s
                        ),
                    ]
                )
                assert len(fields) == len(detail)
                out.writerow(detail)


if __name__ == "__main__":
    render()
