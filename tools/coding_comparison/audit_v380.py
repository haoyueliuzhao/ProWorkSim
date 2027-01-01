"""Offline consolidation. Run from the code checkout with the archive at ../ProWorkSim/runs."""

import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
A = ROOT / "artifacts/local-v379"
B = ROOT / "artifacts/local-v380"
ARCHIVE = ROOT.parent / "ProWorkSim/runs"
REPORT = ROOT / "docs/experiments/v379-v380-consolidated-audit.md"
MARKER = "<!-- archived prompts -->"


def read(f):
    return json.loads(f.read_bytes())


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def save(name, rows):
    with (B / name).open("w", encoding="utf-8-sig", newline="") as file:
        w = csv.DictWriter(file, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def generation():
    prev = read(A / "verification.json")["rows"]
    current = read(B / "review.json")["records"]
    warnings = read(B / "semantics.json")["warnings"]
    subset = read(B / "source.json")["cases"]
    rows = []
    raw = {}
    for v, base in [(379, A), (380, B)]:
        plan = read(base / "source.json")
        systems = set()
        for w, meta in sorted(plan["cases"].items()):
            d = ARCHIVE / f"local-v{v}m/generation/M9" / w
            (path,) = d.glob("calls/gen/*/request.json")
            request = read(path)
            result = read(path.with_name("response.json"))
            s, u = request["messages"]
            assert (
                s["role"] == "system"
                and u["role"] == "user"
                and sha(u["content"]) == meta["projection"]
            )
            assert (
                request["model"] == plan["model"]
                and request["seed"] == plan["seed"]
                and request["max_tokens"] == plan["cap"]
            )
            assert request["chat_template_kwargs"]["enable_thinking"]
            systems.add(s["content"])
            use = result["usage"]
            assert use["prompt_tokens"] + use["completion_tokens"] == use["total_tokens"]
            original = next(z for z in prev if z["window"] == w and z["arm"] == "M9")
            astra = next(z for z in prev if z["window"] == w and z["arm"] == "MA")
            paired = next(
                (z for z in current.values() if z["w"] == w and z["version"] == str(v)), None
            )
            row = original if v == 379 else paired
            if paired:
                assert paired["usage"]["total_tokens"] == use["total_tokens"]
            if v == 379:
                assert original["tokens"] == use["total_tokens"]
            rows.append(
                dict(
                    版本=v,
                    窗口=w,
                    抽样情境=meta["stratum"],
                    复测子集=int(w in subset),
                    输入=use["prompt_tokens"],
                    缓存命中含于输入=use["prompt_tokens_details"]["cached_tokens"],
                    输出=use["completion_tokens"],
                    思考含于输出=use["completion_tokens_details"]["reasoning_tokens"],
                    总量=use["total_tokens"],
                    结束=result["choices"][0]["finish_reason"],
                    程序检查=row["gate"],
                    Astra原同窗通过=int(astra["confirmed"]) if v == 379 else "",
                    当轮双审通过=int(row["confirmed"]) if row["votes"] else "",
                    配对复审通过=int(paired["confirmed"]) if paired and paired["votes"] else "",
                    配对事实双满分=int(all(b["scores"][0] == 2 for b in paired["ballots"]))
                    if paired and paired["votes"]
                    else "",
                    追加复核提示=" ".join(warnings.get(w, [])) if v == 380 else "",
                    系统提示SHA256=sha(s["content"]),
                    窗口输入SHA256=meta["projection"],
                )
            )
        (system,) = systems
        assert system.startswith(plan["prompt"]) and system.endswith(
            json.dumps(plan["examples"], ensure_ascii=False)
        )
        raw[v] = system
    assert len(rows) == 67
    save("audit-generation.csv", rows)
    for group in [
        [r for r in rows if r["版本"] == 379],
        [r for r in rows if r["版本"] == 379 and r["复测子集"]],
        [r for r in rows if r["版本"] == 380],
    ]:
        print(
            len(group),
            [
                sum(r[k] for r in group)
                for k in ["输入", "缓存命中含于输入", "输出", "思考含于输出", "总量"]
            ],
        )
    return raw


def replay():
    cards = read(ROOT / "artifacts/local-v377/libraries.json")["MA"]

    def refs(numbers):
        return " ".join(cards[n]["id"] for n in numbers)

    old = read(A / "queries.json") | read(A / "additional.json")
    tags = read(A / "relevance.json") | read(A / "extra-relevance.json")
    pred = read(A / "additional-predictions.json")["rows"]
    for k, r in read(A / "predictions.json")["predictions"].items():
        pred[k]["lexical"] = r["lexical"]
    patched = read(B / "sensitivity.json")["additional_predictions"]
    for suffix in ("", "-next"):
        group = read(B / f"predictions{suffix}.json")
        old.update(group)
        tags.update(read(B / f"labels{suffix}.json")["consensus"])
        for k, v in group.items():
            pred[k] = v["predictions"] | patched.get(k, {})
    assert len({(v["iid"], v["arm"], v["window"]) for v in old.values()}) == len(old) == 180
    assert tags.keys() == pred.keys() == old.keys()
    rows = []
    for k in sorted(old, key=lambda i: ("QHXY".index(i[0]), int(i[1:]))):
        meta = old[k]
        yes = set(tags[k]["yes"])
        unclear = set(tags[k]["unknown"])
        for mode, r in sorted(pred[k].items()):
            x = set(r["display"])
            rows.append(
                dict(
                    窗口=k,
                    任务=meta["iid"],
                    分支=meta["arm"],
                    事件=meta["window"],
                    方法=mode,
                    事后分析=int(
                        (k.startswith("X") and mode in ("unrestricted", "state_change"))
                        or (k.startswith("Q") and mode == "context")
                    ),
                    适用数=len(yes),
                    适用编号=refs(sorted(yes)),
                    前三=refs(r["top"]),
                    前三命中数=len(yes & set(r["top"])),
                    展示=refs(r["display"]),
                    展示数=len(x),
                    命中=len(x & yes),
                    不确定=len(x & unclear),
                    明确错误=len(x - yes - unclear),
                )
            )
    save("audit-retrieval.csv", rows)
    print(Counter(r["窗口"][0] for r in rows))


def append_prompts(raw):
    text = REPORT.read_text().split(MARKER)[0].rstrip() + "\n\n" + MARKER + "\n"
    for v, system in raw.items():
        prompt, examples = system.rsplit("\n", 1)
        text += f"\n### v{v} 本地 9B 系统提示及三条范例\n\n实际系统消息的 SHA-256 为 `{sha(system)}`。下文仅对末行范例 JSON 重新缩进，字段顺序和字符串不变。\n\n~~~text\n{prompt}\n~~~\n\n~~~json\n{json.dumps(json.loads(examples), ensure_ascii=False, indent=2)}\n~~~\n"
    REPORT.write_text(text)


if __name__ == "__main__":
    raw = generation()
    replay()
    if REPORT.exists():
        append_prompts(raw)
