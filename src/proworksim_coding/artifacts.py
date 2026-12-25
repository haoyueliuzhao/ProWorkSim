"""Per-team immutable products, versioned delivery receipts and observable use.

The scheduler owns the JSON state. Payloads stay in the run's content-addressed patch
directory. No shared mutable Git checkout, task grading input, or OSA access to patch text.
"""

from base64 import b64encode
from collections import Counter
from hashlib import sha256
from pathlib import PurePosixPath
from .contracts import recipients


def classify(path):
    f = PurePosixPath(path)
    if set(f.parts[:-1]) & {"test", "tests", "testing", "__tests__"}:
        return "test"
    if len(f.parts) == 1 and f.name.startswith(("test_", "debug_", "repro", "scratch_")):
        return "possible_probe"
    if f.name.startswith("test_") or f.name.endswith("_test.py"):
        return "test"
    if f.suffix in {".py", ".pyx", ".c", ".h", ".cpp", ".js", ".ts", ".rs", ".java"}:
        return "source"
    return "other"


class Registry(dict):
    def __init__(self):
        super().__init__(items={}, latest={}, checkpoints=[], current_files={})

    def checkpoint(self, t, kind, m, **data):
        eid = t.emit("artifact_checkpoint", m, status=kind, **data)
        self["checkpoints"].append(
            dict(
                step=len(self["checkpoints"]) + 1,
                kind=kind,
                event=eid,
                actor=m,
                tree=t.current[m],
                graph=t.graph_version,
                **data,
            )
        )
        return eid

    def safe_transfer(self, t, dest):
        """Never discard an edit. Allow only additional, untracked probe-like scripts."""
        old = t.plan["integrator"]
        files = self["current_files"]
        if old not in files and t.current[old] != t.task["base_tree"]:
            return False
        previous = files.get(old, {})
        new = files.get(dest, {})
        extra = new.keys() - previous.keys()
        return (
            bool(extra)
            and previous.items() <= new.items()
            and all(
                classify(path) == "possible_probe"
                and path in self.get("additions", {}).get(dest, [])
                for path in extra
            )
        )

    def create(self, t, m, candidate):
        if candidate["tree"] != t.current[m]:
            raise ValueError("wrong producer tree")
        files = candidate["manifest"]
        self.setdefault("additions", {})[m] = candidate.get("additions", [])
        previous = self["current_files"].get(m, {})
        self["current_files"][m] = files
        changes = sorted(
            k for k in files.keys() | previous.keys() if files.get(k) != previous.get(k)
        )
        e = self.checkpoint(
            t,
            "created" if files else "reverted",
            m,
            paths=changes,
            action=t.last_action[m],
            tokens=t.cost[m][-1],
        )
        parent = self["latest"].pop(m, None)
        if not files:
            return
        key = f"V{e}"
        self["items"][key] = dict(
            id=key,
            author=m,
            package=t.package[m],
            graph=t.graph_version,
            base=t.task["base_tree"],
            tree=t.current[m],
            digest=candidate["digest"],
            created=e,
            files=files,
            kinds=dict(Counter(map(classify, files))),
            deliveries=[],
        )
        if t.task.get("evidence_arm"):
            self["items"][key].update(
                uid=f"{t.task['run_id']}/{key}",
                parent_artifact=parent,
                base_commit=t.task["actor_head"],
            )
        self["latest"][m] = key

    def register(self, t, fid, item):
        msg = t.messages[fid]
        producer = msg["author"]
        key = self["latest"].get(producer)
        row = self["items"].get(key)
        if not msg["patch"] or not row or row["digest"] != msg["digest"]:
            key = f"R{msg['sent']}"
            files = item.get("manifest", {}) if msg["patch"] else {}
            row = dict(
                id=key,
                author=producer,
                package=msg["package"],
                graph=t.graph_version,
                base=t.task["base_tree"],
                tree=msg["tree"],
                created=msg["sent"],
                digest=msg.get("digest") or sha256(item["message"].encode()).hexdigest(),
                files=files,
                kinds=dict(Counter(map(classify, files))) or {"report": 1},
                deliveries=[],
            )
            self["items"][key] = row
        if t.task.get("evidence_arm"):
            row.setdefault("uid", f"{t.task['run_id']}/{key}")
            row.setdefault("parent_artifact", None)
            row.setdefault("base_commit", t.task["actor_head"])
        row["deliveries"].append(fid)
        msg.update(
            artifact=key,
            report=item.get("mode", "explicit") == "explicit",
            integrator_at_send=t.plan["integrator"],
        )
        t.events[msg["sent"] - 1].update(
            artifact=key,
            has_patch=msg["patch"],
            integrator=t.plan["integrator"],
            mode=item.get("mode", "explicit"),
        )
        if msg["report"]:
            t.emit("report_published", producer, msg["recipient"], source=msg["sent"], artifact=key)

    def route(self, t, folder, inbox):
        """Publish new stages and reroute still-current products after a graph edit."""
        for m, key in list(self["latest"].items()):
            if m not in t.package:
                continue
            row = self["items"][key]
            if set(row["kinds"]) == {"possible_probe"} and set(row["files"]) <= set(
                self["additions"][m]
            ):
                continue
            if t.task.get("reliable") and set(row["files"]) <= set(self["additions"][m]):
                from .reliability import relevant_files

                if not relevant_files(row):
                    # Keep in the workspace and evidence log. Do not auto-forward transport copies.
                    continue
            destinations = recipients(t.plan, m, "patch")
            if t.task.get("evidence_arm"):
                from .independence import routes

                destinations = routes(t, m, destinations)
            for dest in destinations:
                if dest in t.closed or t.current[dest] == row["tree"]:
                    continue
                if (t.task.get("product_review") or t.task.get("pool")) and m != "A" and dest == "A":
                    from .work_product import duplicate

                    if duplicate(t, row["tree"],m):
                        continue
                if any(
                    t.messages[f]["recipient"] == dest and t.messages[f]["package"] == t.package[m]
                    for f in row["deliveries"]
                ):
                    continue
                self.publish_to(t,folder,inbox,row,dest)

    def publish_to(self,t,folder,inbox,row,dest):
        m,key=row["author"],row["id"]
        raw = (folder / "patches" / (row["digest"] + ".diff")).read_bytes()
        if sha256(raw).hexdigest() != row["digest"]:
            raise ValueError("registry payload changed")
        fid = f"F{len(t.messages) + 1}"
        item = dict(
            id=fid,
            author=m,
            recipient=dest,
            mode="checkpoint",
            tree=row["tree"],
            sent_at=t.clock,
            digest=row["digest"],
            patch=b64encode(raw).decode(),
            workspace=t.task["instance_id"] + "/" + m,
            organization_version=t.graph_version,
            message=f"{key} from {row['package']} is available for inspection. {row['kinds']}. Draft, not a test result.",
        )
        t.send(item)
        t.messages[fid]["verbatim"] = item["message"]
        inbox[dest].append(item)

    def record(self, t, m, r):
        for fid, request in r.get("attachments_seen", {}).items():
            x = t.messages[fid]
            if x["recipient"] == m and x["patch"] and not x.get("file_seen"):
                x["file_seen"] = t.emit(
                    "attachment_presented",
                    m,
                    fid,
                    source=x["sent"],
                    request=request,
                    tree=x["tree"],
                )
        for a in r.get("applications", []):
            fid = a["finding"]
            msg = t.messages.get(fid)
            if (
                not msg
                or msg["recipient"] != m
                or not (msg.get("file_seen") or msg["seen"])
                or not msg["patch"]
            ):
                raise ValueError("application without receipt")
            if a["status"] != "applied":
                self.checkpoint(t, "conflict", m, finding=fid, reason=a["reason"])
                continue
            if a["tree"] != t.current[m]:
                self.checkpoint(t, "changed_within_turn", m, finding=fid)
                continue
            if a["digest"] != msg["digest"]:
                raise ValueError("application version mismatch")
            files = self["items"][msg["artifact"]]["files"]
            if not files or not files.items() <= self["current_files"][m].items():
                raise ValueError("application did not preserve the supplied file versions")
            msg["applied"] = self.checkpoint(
                t, "applied", m, finding=fid, source=msg.get("file_seen") or msg["seen"]
            )
            if m == t.plan["integrator"]:
                msg["integrated"] = self.checkpoint(
                    t, "integrated", m, finding=fid, source=msg["applied"]
                )
            if msg.get("matched") and msg["tree"] == t.current[m]:
                t.receipts(m, t.current[m], t.last_action[m], "adopted")
        if r.get("apply_digest"):
            for fid, msg in t.messages.items():
                if (
                    msg["recipient"] == m
                    and msg.get("matched")
                    and msg["digest"] == r["apply_digest"]
                    and msg["tree"] == t.current[m]
                    and t.events[msg["matched"] - 1]["action"] == t.last_action[m]
                ):
                    msg["applied"] = self.checkpoint(
                        t, "applied", m, finding=fid, source=msg["matched"]
                    )
                    if m == t.plan["integrator"]:
                        msg["integrated"] = self.checkpoint(
                            t, "integrated", m, finding=fid, source=msg["applied"]
                        )
        if r.get("check"):
            check = t.checks[m][-1]
            if (
                check["status"] in ("passed", "failed")
                and check["tests"]
                and check["tree"] == t.current[m]
            ):
                self.checkpoint(t, "tested", m, result=check["status"], source=check["event"])
                for msg in t.messages.values():
                    if msg["recipient"] == m and msg.get("applied") and self.retained(t, msg, m):
                        msg["last_check"] = dict(
                            tree=check["tree"],
                            status=check["status"],
                            event=check["event"],
                            target=check.get("target"),
                            tests=check["tests"],
                        )

    def retained(self, t, msg, m):
        files = self["items"][msg["artifact"]]["files"]
        return bool(files) and files.items() <= self["current_files"].get(m, {}).items()

    def view(self, t, member=None):
        team = t.plan["team"] if t.plan else []
        visible = {p["member"] for p in team}
        if member:
            from .coordination import edges

            visible = (
                {member}
                | {a for a, b in edges(t.plan) if b == member}
                | {b for a, b in edges(t.plan) if a == member}
            )
        products = []
        for m, k in self["latest"].items():
            if m not in visible:
                continue
            row = self["items"][k]
            products.append(
                dict(
                    id=k,
                    producer=m,
                    package=row["package"],
                    kinds=row["kinds"],
                    files=list(row["files"])[:5],
                    tree=row["tree"][:12],
                    in_final_owner=self.retained(t, {"artifact": k}, t.plan["integrator"]),
                )
            )
        transfers = []
        for fid, msg in t.messages.items():
            if member and member not in (msg["author"], msg["recipient"]):
                continue
            check = msg.get("last_check", {})
            transfers.append(
                dict(
                    id=fid,
                    product=msg["artifact"],
                    by=msg["author"],
                    to=msg["recipient"],
                    received=bool(msg["seen"]),
                    file_presented=bool(msg.get("file_seen")),
                    producer_still_on_version=t.current[msg["author"]] == msg["tree"],
                    applied=bool(msg.get("applied")),
                    integrated=bool(msg.get("integrated")),
                    retained=self.retained(t, msg, t.plan["integrator"])
                    if msg.get("integrated")
                    else None,
                    selected_check=check.get("status")
                    if check.get("tree") == t.current[msg["recipient"]]
                    else None,
                    reported_use=msg.get("reported_use"),
                )
            )
        return dict(
            products=products,
            transfers=transfers[-8:],
            recent=[
                {k: v for k, v in x.items() if k not in ("paths", "tree")}
                for x in self["checkpoints"]
                if x["actor"] in visible
            ][-5:],
        )

    def activity(self, t):
        summary = {}
        for m in t.package:
            events = [e for e in t.events if e["actor"] == m]
            recent = [e["path"] for e in events if e["event_type"] == "file_view_attempt"][-4:]
            items = [x for x in t.messages.values() if x["author"] == m]
            summary[m] = dict(
                recent_views=recent,
                recent_tokens=sum(t.cost[m][-5:]),
                published_versions=len({x["digest"] for x in items if x["patch"]}),
                applied_by_recipient=sum(bool(x.get("applied")) for x in items),
                present_in_candidate=sum(
                    self.retained(t, x, t.plan["integrator"]) for x in items if x.get("applied")
                ),
                attempted_actions=len(t.cost[m]),
            )
        return summary

    def final(self, t):
        lead = t.plan["integrator"]
        receipts = {}
        for f, x in t.messages.items():
            receipts[f] = {
                k: x.get(k)
                for k in (
                    "artifact",
                    "author",
                    "recipient",
                    "sent",
                    "seen",
                    "file_seen",
                    "applied",
                    "integrated",
                    "last_check",
                    "reported_use",
                )
            }
            receipts[f]["files_in_export"] = self.retained(t, x, lead)
            check = x.get("last_check", {})
            receipts[f]["tested_on_export"] = bool(
                check and check["tree"] == t.current[lead] and receipts[f]["files_in_export"]
            )
        return dict(self, receipts=receipts, export_owner=lead, export_tree=t.current[lead])
