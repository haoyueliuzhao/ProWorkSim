"""Direct Flash calls with atomic batch and per-task reservations (integer nanoyuan)."""

import json
from pathlib import Path
import sqlite3
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "runs/coding-baselines-25-20261130"
CAP = 400_000_000_000
LIMIT = 5_000_000


def completion(method, iid, config, *, cap_nanoyuan=CAP):
    body = {**config, "model": "deepseek-flash", "thinking": {"type": "disabled"}}
    if any(t.get("type") != "function" for t in body.get("tools", [])) or body.get("n", 1) != 1:
        raise ValueError("This text transport accepts one answer with no server tools")
    body.setdefault("max_tokens", 32768)
    raw = json.dumps(body, ensure_ascii=False).encode()
    out = body.get("max_tokens", 32768)
    upper_in = min(1_000_000, len(raw) + 1024)
    hold = upper_in * 2000 + out * 8000
    key = uuid.uuid4().hex
    with sqlite3.connect(RUN / "cash.sqlite", timeout=45) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS calls(id TEXT PRIMARY KEY,method TEXT,task TEXT,status TEXT,tokens INTEGER,amount INTEGER,usage TEXT)"
        )
        db.execute("BEGIN IMMEDIATE")
        cash = db.execute("SELECT coalesce(sum(amount),0) FROM calls").fetchone()[0]
        used = db.execute(
            "SELECT coalesce(sum(tokens),0) FROM calls WHERE method=? AND task=?", (method, iid)
        ).fetchone()[0]
        if cash + hold > cap_nanoyuan or used + upper_in + out > LIMIT:
            raise RuntimeError("Budget admission limit")
        db.execute(
            "INSERT INTO calls VALUES(?,?,?,'pending',?,?,NULL)",
            (key, method, iid, upper_in + out, hold),
        )
    token = next(
        v.partition("=")[2].strip().strip('"').strip("'")
        for v in (ROOT / ".env").read_text().splitlines()
        if v.startswith("DEEPSEEK_API_KEY=")
    )
    req = urllib.request.Request(
        "https://api.deepseek.com/chat/completions",
        data=raw,
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + token},
    )
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
        req, timeout=300
    ) as resp:
        response = json.load(resp)
    u = response["usage"]
    inp = u["prompt_tokens"]
    hit = u.get("prompt_cache_hit_tokens", 0)
    output = u["completion_tokens"]
    cost = 40 * hit + 2000 * (inp - hit) + 8000 * output
    with sqlite3.connect(RUN / "cash.sqlite", timeout=45) as db:
        db.execute(
            "UPDATE calls SET status='settled',tokens=?,amount=?,usage=? WHERE id=?",
            (inp + output, cost, json.dumps(u), key),
        )
    return response
