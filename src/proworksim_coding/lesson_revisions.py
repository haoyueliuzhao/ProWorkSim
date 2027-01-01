"""Event-sourced changes to reviewed natural-language advice. No implicit vote from scores."""

from .experience import digest
from copy import deepcopy


def snapshot(changes, reviews):
    entries = {}
    tasks = set()
    for row in changes:
        key = row["id"]
        old = entries.get(key)
        op = row["op"]
        if not row.get("reason") or row["revision"] != 1 + (old or {}).get("revision", 0):
            raise ValueError("stale revision or missing rationale")
        if op not in {"add", "edit", "merge", "demote", "expire"} or (op == "add") != (old is None):
            raise ValueError("invalid operation")
        if old and old["state"] in ("merged", "expired"):
            raise ValueError("retired entry")
        sources = set((old or {}).get("sources", []))
        if op in {"demote", "expire"}:
            entries[key] = dict(
                old, revision=row["revision"], state="standby" if op == "demote" else "expired"
            )
            continue
        ref = row["review"]
        proof = reviews[ref]
        if not proof["confirmed"] or proof["card_digest"] != digest(row["card"]):
            raise ValueError("needs independent review of the exact card")
        if op == "merge":
            others = row["merge"]
            if not others or key in others or len(others) != len(set(others)):
                raise ValueError("ambiguous merge")
            for k in others:
                if (
                    entries[k]["state"] not in ("active", "standby")
                    or entries[k]["revision"] != row["parents"][k]
                ):
                    raise ValueError("stale merge")
                sources.update(entries[k]["sources"])
                entries[k] = dict(
                    entries[k], state="merged", successor=key, revision=entries[k]["revision"] + 1
                )
        sources.add(ref)
        tasks.add(proof["task"])
        entries[key] = dict(
            state="active",
            revision=row["revision"],
            card=deepcopy(row["card"]),
            sources=sorted(sources),
        )
    return dict(
        entries=entries, development=sorted(tasks), digest=digest([changes, entries, sorted(tasks)])
    )


def serve(index, instance):
    if instance in index["development"]:
        raise ValueError("source task is excluded even after retirement")
    return [
        dict(deepcopy(v["card"]), id=k)
        for k, v in index["entries"].items()
        if v["state"] == "active"
    ]
