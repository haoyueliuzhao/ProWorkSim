"""One independent RMB account for planning, blind review and all four task arms."""

import json
import sqlite3
import time

from prepare_initial_panel_v266 import GEN, VERSION
from proworksim.software_benchmark_deepseek_contract_v105 import (
    normalize_usage,
    MISS_NANOYUAN,
    OUTPUT_NANOYUAN,
)

CAP = 200_000_000_000
TEAM = 5_000_000


def db(path=None):
    return sqlite3.connect(path or GEN / "cash.sqlite", timeout=60)


def create(path=None):
    with db(path) as c:
        c.execute(
            "CREATE TABLE IF NOT EXISTS calls(id TEXT PRIMARY KEY, task TEXT, arm TEXT, status TEXT, tokens INTEGER, amount INTEGER, usage TEXT)"
        )
        c.execute("CREATE INDEX IF NOT EXISTS by_task ON calls(task,arm,status)")


def usage(task, arm, *, path=None):
    with db(path) as c:
        return {
            s: dict(calls=n, tokens=t, nanoyuan=v)
            for s, n, t, v in c.execute(
                "SELECT status,count(*),sum(tokens),sum(amount) FROM calls WHERE task=? AND arm=? GROUP BY status",
                (task, arm),
            )
        }


class Meter:
    def __init__(self, row, arm, limit, *, path=None, cash_limit=CAP, version=VERSION):
        self.task = row["instance_id"]
        self.arm = arm
        self.limit = limit
        self.path = path
        self.cash_limit = cash_limit
        self.slot = f"{version}:{arm}:{row['index']}"

    def admit(self, slot, limit):
        if (slot, limit) != (self.slot, self.limit):
            raise ValueError("Unregistered quota or slot")

    def close(self, slot):
        if slot != self.slot:
            raise ValueError("Foreign slot")

    def reserve(self, slot, rid, upper):
        self.admit(slot, self.limit)
        output = min(32768, upper)
        maximum = (upper - output) * MISS_NANOYUAN + output * OUTPUT_NANOYUAN
        while True:
            with db(self.path) as c:
                c.execute("BEGIN IMMEDIATE")
                used = c.execute(
                    "SELECT coalesce(sum(tokens),0) FROM calls WHERE task=? AND arm=?",
                    (self.task, self.arm),
                ).fetchone()[0]
                if used + upper > self.limit:
                    raise ValueError("Task remaining token limit")
                paid, held = c.execute(
                    "SELECT coalesce(sum(CASE WHEN status='settled' THEN amount ELSE 0 END),0),coalesce(sum(CASE WHEN status='pending' THEN amount ELSE 0 END),0) FROM calls"
                ).fetchone()
                if paid + held + maximum <= self.cash_limit:
                    c.execute(
                        "INSERT INTO calls VALUES(?,?,?,'pending',?,?,null)",
                        (rid, self.task, self.arm, upper, maximum),
                    )
                    return
                if paid + maximum > self.cash_limit or not held:
                    raise RuntimeError("Batch cash ceiling")
            time.sleep(2)

    def settle(self, rid, body):
        u = normalize_usage(body)
        with db(self.path) as c:
            c.execute("BEGIN IMMEDIATE")
            cur = c.execute(
                "UPDATE calls SET status='settled',tokens=?,amount=?,usage=? WHERE id=? AND task=? AND arm=? AND status='pending' AND tokens>=? AND amount>=?",
                (
                    u["total_tokens"],
                    u["peak_cost_nanoyuan"],
                    json.dumps(body["usage"]),
                    rid,
                    self.task,
                    self.arm,
                    u["total_tokens"],
                    u["peak_cost_nanoyuan"],
                ),
            )
            if cur.rowcount != 1:
                raise ValueError("Provider receipt did not match reserved request")
        return u

    def http_error(self, rid):
        with db(self.path) as c:
            c.execute(
                "UPDATE calls SET status='http_error',tokens=0,amount=0 WHERE id=? AND task=? AND arm=? AND status='pending'",
                (rid, self.task, self.arm),
            )
