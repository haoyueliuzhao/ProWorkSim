"""Recognize corroborated, scoped work blockages in public worker receipts."""

from hashlib import sha256
import json


WINDOW = 8
REVIEW_GAPS = {
    "independent_reviewer_missing_or_invalid",
    "independent_current_review",
    "reviewer_missing",
    "review_assignment_missing",
}
OWNER_CODES = {
    "dynamic_owner_required",
    "outside_file_scope",
    "file_scope_reserved",
    "unavailable_file_scope",
}
KNOWN_AUTHORITY = {
    "assign_verification",
    "offer_joint_arrangement",
    "add_collaboration",
    "assign_work",
    "change_dependency",
    "split_work",
}


def _task(e):
    package = e.get("task_id") or e.get("package")
    if not package and len(e.get("task_ids", ())) == 1:
        package = e["task_ids"][0]
    return package


def _edge(e):
    peer = e.get("peer") or e.get("to_member") or e.get("recipient")
    if peer and peer != e["actor"]:
        return tuple(sorted((peer, e["actor"])))
    return ()


def _signals(e):
    """Keys describe a particular obligation; identical exception names alone cannot align two events."""
    task, code, tool = _task(e), e.get("error"), e["tool"]
    if e["actor"] == "unknown":
        return {}
    refused = e["status"] == "refused" and e.get("error_source") in {
        "response.error.rejection.code",
        "response.error.code",
    }
    observations = {}
    if task:
        if (
            refused
            and code in {"graph_authority", "dynamic_owner_required"}
            and tool in KNOWN_AUTHORITY
        ):
            key = {
                "assign_verification": ("verification_assignment", task, ()),
                "offer_joint_arrangement": ("verification_assignment", task, ())
                if e.get("reviewer")
                else ("work_assignment", task, ()),
                "add_collaboration": ("collaboration_channel", task, _edge(e)),
                "assign_work": ("work_assignment", task, ()),
                "split_work": ("work_assignment", task, ()),
                "change_dependency": ("dependency", task, ()),
            }[tool]
            if key[0] != "collaboration_channel" or key[2]:
                observations[key] = code
            if tool == "assign_verification" and e.get("reviewer") and e["reviewer"] != e["actor"]:
                observations["reviewer_contact", task, (e["actor"], e["reviewer"])] = code
        if refused and code == "dynamic_collaboration_required" and _edge(e):
            observations["collaboration_channel", task, _edge(e)] = code
            if tool == "send_message" and e.get("recipient"):
                observations["reviewer_contact", task, (e["actor"], e["recipient"])] = code
        if refused and code in OWNER_CODES:
            observations["work_assignment", task, ()] = code
        if refused and code == "dynamic_dependency_not_ready":
            observations["dependency", task, ()] = code
        if e.get("not_ready"):
            gaps = set(e.get("gaps", ()))
            if gaps & REVIEW_GAPS:
                observations["verification_assignment", task, ()] = sorted(gaps & REVIEW_GAPS)[0]
            if parents := sorted(g for g in gaps if g.startswith("upstream_")):
                observations["dependency", task, ()] = parents[0]
            if "not_owner" in gaps and refused and e["tool"] == "begin_work":
                observations["work_assignment", task, ()] = "not_owner"
    if refused and code == "unknown_published_patch" and e.get("patch_id"):
        observations["published_input", e["patch_id"], (e["actor"],)] = code
    if (
        refused
        and code == "review_requires_adoption"
        and tool == "org_review_patch"
        and e.get("patch_id")
    ):
        observations["review_adoption", e["patch_id"], (e["actor"],)] = code
    return observations


def _recovered(key, e, receipts):
    if e["status"] != "ok" or e.get("request_status") == "pending" or e.get("delivered") is False:
        return False
    kind, scope, who = key
    if kind == "review_adoption":
        return (
            e.get("patch_id") == scope
            and (e["actor"],) == who
            and (e.get("patch_adopted") is True or e.get("review_executed") is True)
        )
    if kind == "published_input":
        return (
            e.get("patch_id") == scope
            and (e["actor"],) == who
            and e["tool"] in {"read_file", "locate_work", "open_patch_review", "integrate_patch"}
        )
    if _task(e) != scope:
        return False
    if e.get("completed_work"):
        return True
    if kind == "reviewer_contact":
        return (
            e.get("assigned_reviewer") == who[1]
            or e.get("channel_opened") is True
            and tuple(sorted(who)) == _edge(e)
            or e.get("delivered") is True
            and who == (e["actor"], e.get("recipient"))
        )
    if kind == "collaboration_channel":
        if who != _edge(e):
            return False
        if e.get("channel_opened") is True:
            return True
        # Native add_collaboration grants both directions. A delivered message proves only its own route.
        return e.get("delivered") is True and any(
            r["actor"] == e["actor"]
            and r["tool"] == e["tool"]
            and (r.get("recipient") or r.get("to_member"))
            == (e.get("recipient") or e.get("to_member"))
            for r in receipts
        )
    if e.get("ready") is True or kind != "verification_assignment" and e["tool"] == "begin_work":
        return True
    if kind == "verification_assignment":
        return bool(e.get("assigned_reviewer"))
    return False


def _reference(e, reason):
    return {
        **{
            k: e[k]
            for k in (
                "id",
                "step",
                "actor",
                "tool",
                "status",
                "command_id",
                "error",
                "error_source",
                "organization_version",
                "work_epoch",
                "task_id",
                "reviewer",
                "recipient",
                "to_member",
                "peer",
                "owner",
                "patch_id",
                "gaps",
            )
            if k in e
        },
        "reason": reason,
    }


class CoordinationObserver:
    """Emit once per incident. A matching recovery closes it; inactivity expires the evidence."""

    def __init__(self):
        self.pending = {}
        self.active = {}
        self.commands = {}
        self.owners = {}
        self.step = 0

    def observe(self, event):
        step = event["step"]
        if step <= self.step:
            return []
        self.step = step
        command = event.get("command_id") or event["id"]
        self.commands = {k: n for k, n in self.commands.items() if step - n < WINDOW}
        duplicate = command in self.commands
        self.commands[command] = step
        self.owners = {k: v for k, v in self.owners.items() if step - v[1] < WINDOW}
        if not duplicate and event.get("observed_owner") and _task(event):
            self.owners[_task(event)] = [event["observed_owner"], step]
        signals = {} if duplicate else _signals(event)
        transitions = []
        for key, refs in list(self.pending.items()):
            versions = [e["organization_version"] for e in refs if "organization_version" in e]
            epochs = [e["work_epoch"] for e in refs if "work_epoch" in e]
            changed = (
                versions
                and "organization_version" in event
                and versions[-1] != event["organization_version"]
                or epochs
                and key[1] == _task(event)
                and "work_epoch" in event
                and epochs[-1] != event["work_epoch"]
            )
            recovered = not duplicate and _recovered(key, event, refs)
            if recovered or changed or step - refs[-1]["step"] >= WINDOW:
                if prior := self.active.pop(key, None):
                    transitions.append(
                        {
                            **prior,
                            "status": "recovered"
                            if recovered
                            else "superseded"
                            if changed
                            else "expired",
                            "at": step,
                            "closing_receipt": event["id"] if recovered or changed else None,
                            "prior_status": prior["status"],
                        }
                    )
                del self.pending[key]
            else:
                self.pending[key] = [e for e in refs if step - e["step"] < WINDOW]
                item = self.active.get(key)
                if (
                    not duplicate
                    and item
                    and item["status"] == "awaiting_owner"
                    and (
                        event["actor"] == item["expected_actor"]
                        and event["status"] in {"ok", "refused"}
                        or step - item["step"] >= 2
                    )
                ):
                    alert = {
                        **item,
                        "status": "candidate",
                        "step": step,
                        "escalation_receipt": event["id"],
                    }
                    self.active[key] = alert
                    transitions.append(alert)
        for key, reason in signals.items():
            refs = self.pending.setdefault(key, [])
            refs.append(_reference(event, reason))
            if key in self.active or len(refs) < 2:
                continue
            if key[0] == "reviewer_contact" and {r["tool"] for r in refs} != {
                "assign_verification",
                "send_message",
            }:
                continue
            # Re-reading one's own status is insufficient. Require a rejected action or corroboration by another member.
            if (
                not any(r["status"] == "refused" for r in refs)
                and len({r["actor"] for r in refs}) < 2
            ):
                continue
            kind, scope, members = key
            first = refs[0]
            ident = sha256(
                json.dumps(
                    [key, first.get("command_id", first["id"]), event["id"]], ensure_ascii=False
                ).encode()
            ).hexdigest()
            data = dict(
                id=ident,
                pattern=kind,
                scope=scope,
                members=list(members),
                member=event["actor"],
                step=step,
                status="candidate",
                observed=[r["id"] for r in refs],
                receipts=list(refs),
            )
            owner = self.owners.get(scope)
            if (
                kind == "collaboration_channel"
                and owner
                and owner[0] in members
                and owner[0] != event["actor"]
                and event.get("error") == "dynamic_owner_required"
            ):
                data.update(status="awaiting_owner", expected_actor=owner[0])
            self.active[key] = data
            transitions.append(data)
        return transitions

    def current(self):
        return sorted(
            (r for r in self.active.values() if r["status"] == "candidate"),
            key=lambda r: (r["step"], r["id"]),
        )

    def checkpoint(self):
        return dict(
            step=self.step,
            commands=dict(self.commands),
            owners=dict(self.owners),
            scopes=[
                dict(
                    pattern=k[0],
                    scope=k[1],
                    members=list(k[2]),
                    receipts=refs,
                    candidate=self.active.get(k),
                )
                for k, refs in self.pending.items()
            ],
        )

    @classmethod
    def restore(cls, saved):
        instance = cls()
        instance.step = saved["step"]
        instance.commands.update(saved["commands"])
        instance.owners.update(saved.get("owners", {}))
        for row in saved["scopes"]:
            key = row["pattern"], row["scope"], tuple(row["members"])
            instance.pending[key] = list(row["receipts"])
            if row["candidate"]:
                instance.active[key] = row["candidate"]
        return instance
