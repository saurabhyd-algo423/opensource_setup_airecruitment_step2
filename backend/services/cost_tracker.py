"""
cost_tracker.py
===============
Live Azure OpenAI / Foundry usage + cost tracking.

Every call made through the shared client in config.py is transparently
wrapped here so that:

  - blocking calls: the `usage` object on the response is captured
  - streaming calls: `stream_options={"include_usage": True}` is injected and
    the final usage-only chunk is captured (call sites already skip chunks
    with empty `choices`, so this is invisible to them)

Each call becomes one cost event kept in an in-memory ring buffer (fast,
always available) and, best-effort, persisted to a Cosmos container
(`llm_cost_events`) so data survives container restarts.

`cost_summary(minutes)` aggregates the last N minutes (default 60) into
totals, per-purpose, per-model and per-session buckets with a USD estimate
based on env-configurable token rates.

This module must NOT import config.py (circular import) — it reads Cosmos
settings straight from cosmos_db.client.
"""

import datetime
import itertools
import os
import queue
import threading
import time
import uuid
from collections import deque
from contextlib import contextmanager

# ══════════════════════════════════════════════════════════════════════════════
# CONFIG
# ══════════════════════════════════════════════════════════════════════════════

COST_CONTAINER = os.getenv("COSMOS_COST_CONTAINER", "llm_cost_events")

# Default rates match gpt-4o-mini pay-as-you-go (USD per 1M tokens).
# Override in .env to match your actual deployment pricing.
DEFAULT_INPUT_RATE_PER_1M = float(os.getenv("OPENAI_INPUT_PRICE_PER_1M", "0.15"))
DEFAULT_OUTPUT_RATE_PER_1M = float(os.getenv("OPENAI_OUTPUT_PRICE_PER_1M", "0.60"))

# Per-model rates: "model_prefix=in,out;model_prefix2=in,out" (USD / 1M tokens).
# Longest-prefix match against the deployment name; falls back to defaults.
# Example: MODEL_RATES="gpt-4o=2.50,10.00;gpt-4o-mini=0.15,0.60"
_MODEL_RATES_RAW = os.getenv("OPENAI_MODEL_RATES", "")


def _rates_for(model: str) -> tuple:
    """Return (input_rate, output_rate) USD per 1M tokens for a model."""
    best = None
    for entry in _MODEL_RATES_RAW.split(";"):
        entry = entry.strip()
        if not entry or "=" not in entry:
            continue
        prefix, prices = entry.split("=", 1)
        if model and model.startswith(prefix.strip()):
            if best is None or len(prefix) > len(best[0]):
                best = (prefix, prices)
    if best:
        try:
            in_r, out_r = best[1].split(",", 1)
            return float(in_r), float(out_r)
        except (ValueError, TypeError):
            pass
    return DEFAULT_INPUT_RATE_PER_1M, DEFAULT_OUTPUT_RATE_PER_1M


def current_rates() -> dict:
    """Rates used for the USD estimates (exposed via the dashboard endpoint)."""
    return {
        "default_input_per_1m_usd": DEFAULT_INPUT_RATE_PER_1M,
        "default_output_per_1m_usd": DEFAULT_OUTPUT_RATE_PER_1M,
        "model_rates": _MODEL_RATES_RAW,
        "note": "Set OPENAI_INPUT_PRICE_PER_1M / OPENAI_OUTPUT_PRICE_PER_1M / OPENAI_MODEL_RATES in .env",
    }


# ══════════════════════════════════════════════════════════════════════════════
# THREAD-LOCAL CALL CONTEXT  (purpose / session attribution)
# ══════════════════════════════════════════════════════════════════════════════

_ctx = threading.local()


def set_cost_context(purpose=None, session_id=None, resume_id=None) -> None:
    _ctx.purpose = purpose
    _ctx.session_id = session_id
    _ctx.resume_id = resume_id


def clear_cost_context() -> None:
    _ctx.purpose = None
    _ctx.session_id = None
    _ctx.resume_id = None


@contextmanager
def cost_context(purpose=None, session_id=None, resume_id=None):
    """Attribute all client calls made inside this block to the given context."""
    set_cost_context(purpose, session_id, resume_id)
    try:
        yield
    finally:
        clear_cost_context()


def _snapshot_context() -> dict:
    return {
        "purpose": getattr(_ctx, "purpose", None) or "unknown",
        "session_id": getattr(_ctx, "session_id", None) or "unknown",
        "resume_id": getattr(_ctx, "resume_id", None) or "",
    }


# ══════════════════════════════════════════════════════════════════════════════
# EVENT STORE  (in-memory ring + best-effort Cosmos persistence)
# ══════════════════════════════════════════════════════════════════════════════

_events: deque = deque(maxlen=10000)
_events_lock = threading.Lock()
_write_queue: "queue.Queue" = queue.Queue(maxsize=5000)


def _record(event: dict) -> None:
    with _events_lock:
        _events.append(event)
    try:
        _write_queue.put_nowait(event)
    except queue.Full:
        pass  # in-memory copy is still authoritative


def _cosmos_writer():
    """Background worker: persists queued events to Cosmos, best-effort."""
    client_cache = None
    while True:
        event = _write_queue.get()
        try:
            if client_cache is None:
                from cosmos_db.client import get_cosmos_client, COSMOS_DATABASE
                client_cache = (
                    get_cosmos_client()
                    .get_database_client(COSMOS_DATABASE)
                    .get_container_client(COST_CONTAINER)
                )
            client_cache.create_item(event)
        except Exception as e:
            # One-shot failures are fine — in-memory data keeps the dashboard live.
            print(f"[CostTracker] Cosmos persist skipped: {e}")
            if _is_auth_or_conn_error(e):
                client_cache = None  # force reconnect next time
        finally:
            _write_queue.task_done()


def _is_auth_or_conn_error(e: Exception) -> bool:
    name = type(e).__name__
    return name in ("ConnectionError", "PermissionError", "EnvironmentError", "ServiceRequestError")


def _get_cosmos_recent(cutoff_epoch: float, limit: int = 5000) -> list:
    """Fallback source when the in-memory buffer is empty (e.g. after restart)."""
    try:
        from cosmos_db.client import _query
        safe_cut = str(cutoff_epoch).replace("'", "")
        rows = _query(
            COST_CONTAINER,
            f"SELECT * FROM c WHERE c.ts_epoch >= {safe_cut} ORDER BY c.ts_epoch DESC OFFSET 0 LIMIT {limit}",
        )
        return rows
    except Exception as e:
        print(f"[CostTracker] Cosmos fallback read skipped: {e}")
        return []


def _events_since(cutoff_epoch: float) -> list:
    with _events_lock:
        in_memory = [e for e in _events if e.get("ts_epoch", 0) >= cutoff_epoch]
    if in_memory:
        return list(in_memory)
    # In-memory empty (fresh container) — fall back to Cosmos history.
    return [e for e in _get_cosmos_recent(cutoff_epoch)]


threading.Thread(target=_cosmos_writer, daemon=True, name="cost-tracker-writer").start()


# ══════════════════════════════════════════════════════════════════════════════
# USAGE RECORDING
# ══════════════════════════════════════════════════════════════════════════════

_id_counter = itertools.count()


def record_usage(usage, meta: dict) -> dict:
    """Turn an OpenAI usage object into a cost event and store it."""
    try:
        prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
        completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
        total_tokens = int(getattr(usage, "total_tokens", 0) or (prompt_tokens + completion_tokens))
    except (TypeError, ValueError):
        prompt_tokens = completion_tokens = total_tokens = 0

    model = meta.get("model") or "unknown"
    in_rate, out_rate = _rates_for(model)
    cost_usd = (prompt_tokens * in_rate + completion_tokens * out_rate) / 1_000_000.0

    now_epoch = time.time()
    event = {
        "id": f"cost_{int(now_epoch * 1000)}_{next(_id_counter):06d}_{uuid.uuid4().hex[:8]}",
        "ts_epoch": now_epoch,
        "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "session_id": meta.get("session_id") or "unknown",
        "resume_id": meta.get("resume_id") or "",
        "purpose": meta.get("purpose") or "unknown",
        "model": model,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
        "cost_usd": round(cost_usd, 6),
        "latency_ms": int(meta.get("latency_ms") or 0),
        "stream": bool(meta.get("stream")),
    }
    _record(event)
    return event


# ══════════════════════════════════════════════════════════════════════════════
# OPENAI CLIENT WRAPPER  (transparent proxy around AzureOpenAI)
# ══════════════════════════════════════════════════════════════════════════════

class _TrackedStream:
    """Delegating iterator that captures the final usage chunk of a stream."""

    def __init__(self, stream, meta: dict):
        self._stream = stream
        self._meta = meta
        self._recorded = False

    def __iter__(self):
        return self

    def __next__(self):
        try:
            chunk = next(self._stream)
        except StopIteration:
            self._finish(None)
            raise
        usage = getattr(chunk, "usage", None)
        if usage is not None and (getattr(usage, "total_tokens", 0) or 0) > 0:
            self._finish(usage)
        return chunk

    def _finish(self, usage):
        if self._recorded:
            return
        self._recorded = True
        if usage is not None:
            record_usage(usage, self._meta)
        else:
            # Stream ended without a usage chunk — log a zero-token marker so
            # the call count on the dashboard stays accurate.
            record_usage(type("U", (), {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0})(), self._meta)

    def __getattr__(self, name):
        return getattr(self._stream, name)


class _TrackedChatCompletions:
    def __init__(self, inner):
        self._inner = inner

    def create(self, *args, **kwargs):
        meta = _snapshot_context()
        is_stream = bool(kwargs.get("stream"))
        meta["stream"] = is_stream
        meta["model"] = kwargs.get("model") or "unknown"

        injected_stream_options = False
        if is_stream:
            # Ask the API for a final usage-only chunk. Call sites skip chunks
            # with empty `choices`, so this is transparent to them.
            kwargs.setdefault("stream_options", {"include_usage": True})
            injected_stream_options = True

        t0 = time.perf_counter()
        try:
            resp = self._inner.create(*args, **kwargs)
        except Exception as e:
            # Older API versions reject stream_options — retry without it.
            if injected_stream_options and getattr(e, "status_code", None) == 400 \
                    and "stream_options" in str(e):
                kwargs.pop("stream_options", None)
                resp = self._inner.create(*args, **kwargs)
            else:
                raise
        meta["latency_ms"] = (time.perf_counter() - t0) * 1000

        if is_stream:
            return _TrackedStream(resp, meta)

        usage = getattr(resp, "usage", None)
        if usage is not None:
            record_usage(usage, meta)
        return resp

    def __getattr__(self, name):
        return getattr(self._inner, name)


class _TrackedChat:
    def __init__(self, inner_chat):
        self._inner_chat = inner_chat
        self.completions = _TrackedChatCompletions(inner_chat.completions)

    def __getattr__(self, name):
        return getattr(self._inner_chat, name)


class CostTrackedOpenAI:
    """Proxy around an OpenAI/AzureOpenAI client that tracks chat usage.

    Only `chat.completions` is intercepted; every other attribute (embeddings,
    images, etc.) is delegated unchanged.
    """

    def __init__(self, client):
        self._client = client
        self.chat = _TrackedChat(client.chat)

    def __getattr__(self, name):
        return getattr(self._client, name)


# ══════════════════════════════════════════════════════════════════════════════
# AGGREGATION
# ══════════════════════════════════════════════════════════════════════════════

def _new_bucket() -> dict:
    return {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0,
            "total_tokens": 0, "cost_usd": 0.0}


def _add(bucket: dict, e: dict) -> None:
    bucket["calls"] += 1
    bucket["prompt_tokens"] += e.get("prompt_tokens", 0)
    bucket["completion_tokens"] += e.get("completion_tokens", 0)
    bucket["total_tokens"] += e.get("total_tokens", 0)
    bucket["cost_usd"] = round(bucket["cost_usd"] + e.get("cost_usd", 0.0), 6)


def cost_summary(minutes: int = 60) -> dict:
    """Aggregate cost events for the last `minutes` (clamped 1..1440)."""
    minutes = max(1, min(int(minutes or 60), 1440))
    cutoff = time.time() - minutes * 60
    events = _events_since(cutoff)
    events.sort(key=lambda e: e.get("ts_epoch", 0))

    totals = _new_bucket()
    by_purpose: dict = {}
    by_model: dict = {}
    by_session: dict = {}

    for e in events:
        _add(totals, e)
        _add(by_purpose.setdefault(e.get("purpose", "unknown"), _new_bucket()), e)
        _add(by_model.setdefault(e.get("model", "unknown"), _new_bucket()), e)
        session_key = e.get("session_id") or "unknown"
        sb = by_session.setdefault(session_key, _new_bucket())
        _add(sb, e)
        if e.get("resume_id") and not sb.get("resume_id"):
            sb["resume_id"] = e["resume_id"]

    for session in by_session.values():
        session["cost_usd"] = round(session["cost_usd"], 4)

    recent = [
        {
            "ts": e.get("ts"),
            "purpose": e.get("purpose"),
            "model": e.get("model"),
            "session_id": e.get("session_id"),
            "prompt_tokens": e.get("prompt_tokens"),
            "completion_tokens": e.get("completion_tokens"),
            "cost_usd": e.get("cost_usd"),
            "latency_ms": e.get("latency_ms"),
            "stream": e.get("stream"),
        }
        for e in events[-50:]
    ]

    return {
        "window_minutes": minutes,
        "window_start": datetime.datetime.now(datetime.timezone.utc)
            .isoformat(timespec="seconds")
            .replace("+00:00", "Z"),
        "since_epoch": cutoff,
        "totals": totals,
        "by_purpose": by_purpose,
        "by_model": by_model,
        "by_session": by_session,
        "recent": recent,
        "rates": current_rates(),
    }
