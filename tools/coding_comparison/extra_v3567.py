"""Automatic notifications are a separate audit stratum, not explicit peer speech."""

from blind_v3567 import DATA, PACK, PRIVATE, read, save, calls, actions, OUT


def extra():
    records = read(PRIVATE / "key.json")
    out = {}
    index = {}
    for d in sorted((DATA / "generation").glob("B2_*/*")):
        msgs = {
            k: v for k, v in records.items() if v["arm"] == d.parent.name and v["task"] == d.name
        }
        events = read(d / "timeline.json")
        for e in events:
            if e["actor"] != "B" or e["event_type"] != "send" or e["mode"] == "explicit":
                continue
            idx = calls(d)
            ev = next(
                j
                for j in events
                if j["event_type"] == "presented" and j["source_event"] == e["event_id"]
            )
            q = read(idx[ev["request"]].with_name("request.json"))
            text = " ".join(
                i["content"]
                if isinstance(i["content"], str)
                else " ".join(m.get("text", "") for m in i["content"])
                for i in q["messages"]
                if i["role"] == "user"
            )
            body = (
                text.split("[Finding " + e["finding"] + " from B,")[-1]
                .split("check before use. ")[1]
                .split("\nSent from ")[0]
            )
            a = [x for x in events if x["actor"] == "A" and x["event_id"] < ev["event_id"]]
            item = f"Y{len(out) + 1:02}"
            prior = [
                k
                for k, v in msgs.items()
                if v["presented"]
                and v["presented"] < ev["event_id"]
                and v["request"] != ev["request"]
            ]
            own = [
                str(args)[:170]
                for x in a
                if x["event_type"] == "action"
                for n, args in actions(x, idx)
                if n in ("file_editor", "terminal", "public_test")
            ]
            lead = next(x["assessment"] for x in a if x["event_type"] == "initial_assessment")
            data = dict(initial=lead, own_recent=own[-4:], prior=prior, claim=body)
            if msgs:
                data["panel"] = next(iter(msgs)).split("-")[0]
            if e["mode"] == "checkpoint":
                path = (
                    d
                    / "patches"
                    / (
                        next(
                            x["digest"]
                            for x in events
                            if x["event_type"] == "private_snapshot"
                            and x["project_version"] == e["project_version"]
                        )
                        + ".diff"
                    )
                )
                data["diff_excerpt"] = path.read_text(errors="replace")[:800]
                data["earlier_same_owner_tree"] = any(
                    x["project_version"] == e["project_version"] for x in a
                )
            out[item] = data
            index[item] = dict(
                task=d.name,
                arm=d.parent.name,
                mode=e["mode"],
                event=e["event_id"],
                presented=ev["event_id"],
                request=ev["request"],
                tree=e["project_version"],
            )
    assert len(out) == 14
    save(PACK / "extra.json", out)
    save(OUT / "extra-key.json", index)


def merge():
    a, b = [read(PRIVATE / (k + "-extra.json")) for k in ("alpha", "beta")]
    index = read(OUT / "extra-key.json")
    assert a.keys() == b.keys() == index.keys() and len(index) == 14
    from collections import Counter

    for k, v in index.items():
        assert len(a[k]) == len(b[k]) == 6
        v.update(alpha=a[k], beta=b[k], consensus=a[k][0] if a[k][0] == b[k][0] else "disputed")
    print(Counter((v["mode"], v["consensus"]) for v in index.values()))
    save(OUT / "automatic.json", index)


if __name__ == "__main__":
    extra()
    if all((PRIVATE / (k + "-extra.json")).exists() for k in ("alpha", "beta")):
        merge()
