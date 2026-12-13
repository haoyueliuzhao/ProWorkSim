"""Extract actual system messages and role conflicts from the two closed batches, offline."""

import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "artifacts/osa-prompt-review-v311-v312"


def read(path):
    return json.loads(path.read_bytes())


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def save_table(name, data):
    with (OUT / name).open("w", encoding="utf-8-sig", newline="") as out:
        w = csv.DictWriter(out, fieldnames=list(data[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(data)


def main():
    OUT.mkdir(exist_ok=True)
    index, openings = [], []
    archive = {}
    seen = set()
    for stage in [311, 312]:
        base = ROOT / "artifacts" / f"osa-team-v{stage}"
        protocol, audit = read(base / "protocol.json"), read(base / "audit.json")
        prompts = protocol["prompts"]
        generation = ROOT / "runs/coding-baselines-25-20261130/generation" / base.name
        for r in audit["rows"]:
            task, arm = r["task"], r["arm"]
            episode = ROOT / r["source"] / "episode"
            paths = list(episode.glob("*api/*/http_request.raw"))
            if arm == "I":
                paths += list(
                    (generation / "shared" / task / "opening-api").glob("*/api/*/http_request.raw")
                )
            for f in sorted(paths):
                wire = read(f)
                s = wire["messages"][0]["content"]
                tag = arm
                if "opening-api" in f.parts:
                    kind = "opening"
                    tag = "shared" if stage == 312 else "I"
                    assert s == prompts["opening"]
                elif f.parents[1].name == "osa-api":
                    kind = "mid"
                    assert arm == "D" and s == prompts["mid"]
                elif not wire.get("tools"):
                    kind = "summary"
                    assert s.startswith(prompts["summary"])
                    # Strip historical payload, keeping just instructions and the active roles.
                    prefix, sep, events = s.partition("<EVENT>")
                    assert sep and "</EVENT>" in events
                    s = prefix.rstrip()
                else:
                    kind = "worker"
                    assert prompts["common"] in s and prompts["worker"] in s
                key = digest(s)
                archive[key] = s
                req = f.parent.name
                assert req not in seen
                seen.add(req)
                legacy = [
                    m
                    for m in wire["messages"]
                    if m["role"] in {"system", "user"}
                    and "Multiple code authors require independent review"
                    in (m.get("content") or "")
                ]
                if kind == "worker":
                    assert all(
                        m["role"] == "user"
                        and m["content"].startswith("[Derived private history summary.")
                        for m in legacy
                    )
                index.append(
                    dict(
                        stage=stage,
                        task=task,
                        arm=tag,
                        kind=kind,
                        member=read(f.parent / "request.json")["payload"]["member_id"]
                        if kind in ("summary", "worker")
                        else "OSA",
                        model=wire["model"],
                        thinking=wire["thinking"]["type"],
                        max_tokens=wire["max_tokens"],
                        temperature=wire["temperature"],
                        top_p=wire["top_p"],
                        request=req,
                        prompt_sha256=key,
                        legacy_summary_requirement=kind == "summary"
                        and "Multiple code authors require independent review"
                        in wire["messages"][0]["content"],
                        legacy_worker_requirement=kind == "worker" and bool(legacy),
                    )
                )
            for member, first in r["first"].items():
                f = (ROOT / first["request"]).parent / "http_request.raw"
                msgs = read(f)["messages"]
                packages = [
                    q
                    for m in msgs
                    if m["role"] == "user" and m["content"].startswith('{"member":')
                    for q in json.loads(m["content"]).get("own_packages", [])
                    if q["owner"] == member
                ]
                selection = read(base / "openings" / (task + ".json"))["selection"] or {}
                mode = selection.get("duty", "fallback") if arm in ("I", "D") else arm
                edits = [e for e in r["timeline"] if e.get("path")]
                paths = [
                    {e["path"] for e in edits if e["who"] == who}
                    for who in ["member_001", "member_002"]
                ]
                for q in packages or [{}]:
                    prod = q.get("product", "")
                    openings.append(
                        dict(
                            stage=stage,
                            task=task,
                            arm=arm,
                            mode=mode,
                            member=member,
                            package=q.get("id", ""),
                            duties=" ".join(q.get("duties", [])),
                            scope=" ".join(q.get("scope", [])),
                            product=prod,
                            noncoding_product_with_implement_label="implement"
                            in q.get("duties", [])
                            and prod.startswith(("diagnosis:", "verification:", "confirmation:")),
                            shared_paths=" ".join(sorted(paths[0] & paths[1])),
                            request=f.parent.name,
                            system_sha256=digest(msgs[0]["content"]),
                        )
                    )
    assert len(index) == 3729
    save_table("requests.csv", index)
    save_table("initial-duties.csv", openings)
    (OUT / "system-and-summary-prompts.json").write_text(
        json.dumps(archive, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )
    print(Counter((x["stage"], x["kind"]) for x in index), len(archive))
    print(
        Counter(
            (x["stage"], x["arm"], x["mode"], x["member"])
            for x in openings
            if x["noncoding_product_with_implement_label"]
        )
    )
    print(
        Counter(
            (x["stage"], x["kind"])
            for x in index
            if x["legacy_summary_requirement"] or x["legacy_worker_requirement"]
        )
    )


if __name__ == "__main__":
    main()
