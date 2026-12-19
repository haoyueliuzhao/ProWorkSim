"""Local-only inference for ProWorkSim. One fresh Python process per team."""

import copy
import http.client
import json
import os
import socket
import sys
import time
import uuid
from functools import lru_cache
from types import SimpleNamespace
from fetch_local_v318 import WORK, MODELS, ROOT as ROOT

WEIGHTS = WORK
SUMMARY_EVENTS = 48
VERSION = "local-v318"
REPLICA = None
WINDOW = 65536
OUTPUT = 8192
INPUT = WINDOW - OUTPUT
SEED = 318
ROUTES = {
    "G-S": (None, "G"),
    "Q-S": (None, "Q"),
    "G-K": (None, "G"),
    "Q-K": (None, "Q"),
    "G-G": ("G", "G"),
    "Q-Q": ("Q", "Q"),
    "Q-G": ("Q", "G"),
    "G-Q": ("G", "Q"),
}


def role_model(group, role):
    if role not in ("opening", "osa", "worker", "condenser"):
        raise ValueError(role)
    osa, worker = ROUTES[group]
    result = osa if role in ("opening", "osa") else worker
    if not result:
        raise ValueError("A fixed team cannot request OSA")
    return result


def dump(path, doc):
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def model(key):
    return MODELS[key]["repo"]


def thinking(key):
    return (
        VERSION
        in (
            "local-v326",
            "local-v326r1",
            "local-v327",
            "local-v328",
            "local-v328r1",
            "local-v328r2", "local-v330", "local-v330r2", "local-v331", "local-v333", "local-v333r1", "local-v333r3", "local-v333r4", "local-v333r5",
        )
        and key == "Q"
    )


def translate(key, wire):
    out = dict(
        model=model(key),
        messages=copy.deepcopy(wire["messages"]),
        stream=False,
        temperature=1.0,
        top_p=1.0,
        seed=SEED,
        max_tokens=min(OUTPUT, wire["max_tokens"]),
        chat_template_kwargs=dict(enable_thinking=thinking(key)),
    )
    if thinking(key):
        out["include_reasoning"] = True
    if wire.get("tools"):
        out.update(tools=wire["tools"], tool_choice="auto")
    return out


# Keep native OpenHands outside the managed tool schema and prompt adapters.
_base_translate = translate


def native_translate(key,wire):
    payload = _base_translate(key,wire)
    if payload.get("tools") and wire.get("tool_choice") is not None:
        payload["tool_choice"] = wire["tool_choice"]
    return payload


class Connection(http.client.HTTPConnection):
    def connect(self):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(self.timeout)
        try:
            s.connect(str(self.endpoint))
        except BaseException:
            s.close()
            raise
        self.sock = s


def request(key, path, data=None):
    if path not in ("/v1/models", "/v1/chat/completions", "/tokenize"):
        raise ValueError(path)
    c = Connection("localhost", timeout=3600 if thinking(key) else 900)
    slot = REPLICA
    if VERSION in ("local-v333r1", "local-v333r3", "local-v333r4", "local-v333r5") and WORK.name == VERSION:
        from peer_trial_v326 import physical_slot
        slot = physical_slot(VERSION.removeprefix("local-"), REPLICA)
    suffix = "" if slot is None else f"-{slot}"
    c.endpoint = WORK / ("runtime-" + key + suffix) / "inference.sock"
    try:
        c.request(
            "POST" if data is not None else "GET",
            path,
            json.dumps(data, ensure_ascii=False).encode() if data is not None else None,
            {"Content-Type": "application/json"},
        )
        r = c.getresponse()
        body = r.read()
        if r.status != 200:
            raise RuntimeError(
                f"local {key} status {r.status}: " + body[:700].decode(errors="replace")
            )
        return json.loads(body)
    finally:
        c.close()


@lru_cache(maxsize=2)
def tokenizer(key):
    from transformers import AutoTokenizer

    return AutoTokenizer.from_pretrained(
        str(WEIGHTS / key), local_files_only=True, trust_remote_code=False
    )


def estimate(key, wire, *, native=False):
    # Reconstruct the structured arguments expected by the official Jinja templates.
    req = native_translate(key, wire) if native else translate(key, wire)
    for message in req["messages"]:
        for call in message.get("tool_calls") or []:
            fn = call["function"]
            if isinstance(fn["arguments"], str):
                fn["arguments"] = json.loads(fn["arguments"])
    tok = tokenizer(key)
    text = tok.apply_chat_template(
        req["messages"],
        tools=req.get("tools"),
        add_generation_prompt=True,
        tokenize=False,
        **req["chat_template_kwargs"],
    )
    return len(tok.encode(text, add_special_tokens=False))


def normalized(body):
    u = body["usage"]
    prompt, output, total = (u[k] for k in ("prompt_tokens", "completion_tokens", "total_tokens"))
    if (
        not all(type(v) is int and v >= 0 for v in [prompt, output, total])
        or total != prompt + output
    ):
        raise ValueError("Local usage mismatch")
    cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens")
    return dict(
        input_tokens=prompt,
        output_tokens=output,
        total_tokens=total,
        provider_response_id=body["id"],
        provider_model=body["model"],
        cache_hit_tokens=cached,
        cache_miss_tokens=None if cached is None else prompt - cached,
        reasoning_tokens=(u.get("completion_tokens_details") or {}).get("reasoning_tokens"),
        peak_cost_nanoyuan=0,
    )


class Meter:
    def __init__(self, row, group, limit, folder):
        self.slot = f"{VERSION}:{group}:{row['instance_id']}"
        self.group = group
        self.limit = limit
        self.folder = folder
        self.tokens = 0
        self.calls = []

    def admit(self, slot, limit):
        if slot != self.slot or limit != self.limit:
            raise ValueError("Bad team admission")

    def close(self, slot):
        self.admit(slot, self.limit)

    def call(self, wire, role, member, folder, estimate_n, *, native=False):
        if (
            VERSION
            in {
                "local-v319",
                "local-v320",
                "local-v321",
                "local-v322",
                "local-v323",
                "local-v324",
                "local-v326",
                "local-v326r1",
                "local-v327",
                "local-v328",
                "local-v328r2", "local-v330", "local-v330r2", "local-v331", "local-v333", "local-v333r1", "local-v333r3", "local-v333r4", "local-v333r5",
            }
            and (WORK / "generation/PAUSE").exists()
        ):
            raise RuntimeError("user_pause_before_local_dispatch")
        key = role_model(self.group, role)
        payload = native_translate(key, wire) if native else translate(key, wire)
        if payload["max_tokens"] + estimate_n > min(WINDOW, self.limit - self.tokens):
            raise ValueError("Insufficient local context/team allowance")
        ident = uuid.uuid4().hex
        d = folder / ident
        d.mkdir(parents=True)
        t = time.time()
        entry = dict(
            request=ident,
            role=role,
            member=member,
            model=payload["model"],
            revision=MODELS[key]["revision"],
            started=t,
            estimated_input=estimate_n,
            replica=REPLICA,
            thinking=thinking(key),
        )
        dump(d / "request.json", dict(**entry, payload=dict(wire=payload, member_id=member)))
        dump(d / "http_request.raw", payload)
        body = request(key, "/v1/chat/completions", payload)
        dump(d / "http_response.raw", body)
        used = normalized(body)
        choice = body["choices"][0]
        msg = choice["message"]
        has_reasoning = bool(msg.get("reasoning_content") or msg.get("reasoning"))
        if thinking(key):
            entry.update(
                reasoning_present=has_reasoning,
                finish_reason=choice.get("finish_reason"),
                reasoning_only=has_reasoning
                and not msg.get("tool_calls")
                and not (msg.get("content") or "").strip(),
            )
        if not native and VERSION in (
            "local-v320",
            "local-v321",
            "local-v322",
            "local-v323",
            "local-v324",
            "local-v326",
            "local-v326r1",
            "local-v327",
            "local-v328",
            "local-v328r2", "local-v330", "local-v330r2", "local-v331", "local-v333", "local-v333r1", "local-v333r3", "local-v333r4", "local-v333r5",
        ):
            choice = body["choices"][0]
            calls = choice["message"].get("tool_calls") or []
            if any(c.get("function", {}).get("name") == "submit_integration" for c in calls):
                entry["submission"] = (
                    "empty"
                    if (
                        len(calls) == 1
                        and choice["finish_reason"] == "tool_calls"
                        and calls[0]["function"]["arguments"].strip() == "{}"
                    )
                    else "invalid"
                )
        self.tokens += used["total_tokens"]
        self.calls.append(dict(**entry, **used, seconds=time.time() - t, finished=time.time()))
        dump(self.folder / "local-calls.json", self.calls)
        if (
            body["model"] != model(key)
            or used["input_tokens"] > estimate_n
            or used["output_tokens"] > payload["max_tokens"]
            or (used["reasoning_tokens"] and not thinking(key))
        ):
            raise ValueError("Local response contract mismatch: " + str(self.calls[-1]))
        if not native and VERSION in (
            "local-v320",
            "local-v321",
            "local-v322",
            "local-v323",
            "local-v324",
            "local-v326",
            "local-v326r1",
            "local-v327",
            "local-v328",
            "local-v328r2", "local-v330", "local-v330r2", "local-v331", "local-v333", "local-v333r1", "local-v333r3", "local-v333r4", "local-v333r5",
        ):
            from local_tools_v320 import require_complete_submission

            require_complete_submission(body["choices"][0])
        msg = body["choices"][0]["message"]
        if thinking(key):
            n = used["reasoning_tokens"]
            if n is not None and (type(n) is not int or not 0 <= n <= used["output_tokens"]):
                raise ValueError("Invalid vLLM reasoning token count")
            # Preserve the provider receipt in http_response.raw and local-calls.json.
            # The historical SDK accepts only a public message and aggregate usage.
            details = body["usage"].get("completion_tokens_details")
            if details is not None:
                details.pop("reasoning_tokens", None)
        elif has_reasoning:
            raise ValueError("Unexpected thinking")
        # Only the standard OpenAI assistant fields are part of the historical SDK view.
        for k in list(msg):
            if k not in ("role", "content", "tool_calls"):
                msg.pop(k)
        if not msg.get("tool_calls"):
            msg.pop("tool_calls", None)
        for c in msg.get("tool_calls", []):
            c.pop("index", None)
        return body


def configure(worker):
    """Called before the harness is imported, only inside this single-use episode."""
    os.environ.update(
        LITELLM_LOCAL_MODEL_COST_MAP="True",
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        TOKENIZERS_PARALLELISM="false",
    )
    from proworksim import software_benchmark_managed_v064 as limits
    from proworksim import software_benchmark_deepseek_adapter_v105 as sdk

    limits.CONTEXT_LIMIT, limits.MAX_INPUT_TOKENS, limits.MAX_OUTPUT_TOKENS = WINDOW, INPUT, OUTPUT
    sdk.api.MODEL = sdk.DeepSeekEpisodeAdapter.model = model(worker)
    sdk.api.CONTEXT_TOKENS, sdk.api.MAX_INPUT_TOKENS, sdk.api.MAX_OUTPUT_TOKENS = (
        WINDOW,
        INPUT,
        OUTPUT,
    )
    sdk.api.normalize_usage = normalized
    from proworksim import software_benchmark_history_v110 as history

    history.CONDENSER_PARAMETERS = dict(history.CONDENSER_PARAMETERS, max_size=SUMMARY_EVENTS)
    from proworksim import software_team_v316 as current

    current.last.BOUND = WINDOW
    # All role reservations have the same single-call upper bound.
    for module in list(sys.modules.values()):
        if (
            getattr(module, "__name__", "").startswith("proworksim.software_")
            and vars(module).get("CALL_BOUND") == 131072
        ):
            module.CALL_BOUND = WINDOW


def runtime(base, team, spec, group):
    from proworksim.storage import digest, json_bytes

    old = base.old
    layer = base.runtime(team, spec)
    key = role_model(group, "worker")
    osa = ROUTES[group][0]

    class Counter:
        def __init__(self, *args, **kwargs):
            self.cache = {}

        def measure(self, wire, chosen=None):
            chosen = chosen or (
                osa
                if [t["function"]["name"] for t in wire.get("tools", [])]
                == ["activate_organization"]
                else key
            )
            h = digest(json_bytes(wire))
            if (chosen, h) not in self.cache:
                n = estimate(chosen, wire)
                self.cache[chosen, h] = dict(
                    request_sha256=h,
                    method="local_chat_template_" + VERSION,
                    prompt_tokens=n + 64,
                    local_encoded_prompt_tokens=n,
                    reservation_margin_tokens=64,
                )
            return self.cache[chosen, h]

    class Backend:
        def __init__(self, folder, meter, slot, counter, transport, names, *, members):
            self.folder = folder
            self.counter = counter
            self.meter = meter
            self.slot = slot
            self.members = set(members)
            if VERSION in ("local-v330", "local-v330r2", "local-v331", "local-v333", "local-v333r1", "local-v333r3", "local-v333r4", "local-v333r5") and group in {"Q-I","Q-D"}:
                self.members.add("member_004")
            # The original launcher prepares names from a historical profile before
            # installing the coding SDK. Use the active strategy's exact tool set
            # for its worker channel only. Keep the controller separately scoped.
            if folder.name == "api" and hasattr(team, "worker_tool_names"):
                names = team.worker_tool_names
            self.names = frozenset(names)
            self.requests = 0

        def post(self, route, payload):
            if payload["member_id"] not in self.members or payload["team_slot_id"] != self.slot:
                raise ValueError("Foreign actor")
            wire = payload["wire"]
            role = (
                "osa"
                if self.folder.name == "osa-api"
                else "worker"
                if wire.get("tools")
                else "condenser"
            )
            m = self.counter.measure(wire, role_model(group, role))
            if route == "/tokenize":
                return m
            if route == "/tokenize-prefix":
                return dict(m, count_only_not_dispatchable=True)
            if route != "/chat/completions":
                raise ValueError("No external provider")
            if any(
                t["type"] != "function" or t["function"]["name"] not in self.names
                for t in wire.get("tools", [])
            ):
                raise ValueError("Unauthorized tool")
            self.requests += 1
            return self.meter.call(
                wire, role, payload["member_id"], self.folder, m["prompt_tokens"]
            )

    def generate(trail, **kw):
        fn, actor = layer.stream.runtime_generate(trail, **kw)
        rt = fn.__globals__["runtime"]
        M = rt.first.M

        def content(*unused, **kwargs):
            tok = tokenizer(key)
            return lambda text: len(tok.encode(text, add_special_tokens=False)), dict(
                tokenizer_id=MODELS[key]["revision"]
            )

        def make(*args, **kwargs):
            kwargs["identity"] = dict(
                model=model(key),
                policy_version=VERSION,
                thinking=thinking(key),
                revision=MODELS[key]["revision"],
            )
            return M.native.build_team_owner(*args, **kwargs)

        mod = SimpleNamespace(
            **{
                **vars(M),
                "OfficialDeepSeekCounter": Counter,
                "load_official_content_counter": content,
                "load_api_key": lambda _: None,
                "DirectHTTPS": lambda *args, **kwargs: None,
                "Backend": Backend,
                "native": SimpleNamespace(**{**vars(M.native), "build_team_owner": make}),
            }
        )
        first = SimpleNamespace(**{**vars(rt.first), "M": mod})
        return old.bind(fn, runtime=SimpleNamespace(**{**vars(rt), "first": first})), actor

    return SimpleNamespace(
        **{
            **vars(layer),
            "stream": SimpleNamespace(**{**vars(layer.stream), "runtime_generate": generate}),
        }
    )
