"""OpenAI calls behind a SQLite cache, so reruns of an evaluation cost nothing.

Uses OPENAI_API_KEY when set; otherwise OPENROUTER_API_KEY through OpenRouter's
OpenAI-compatible endpoint, with model names prefixed "openai/"."""
import hashlib
import os
import time
import json
import sqlite3
import threading

from . import config

_lock = threading.Lock()
_conn = None
_client = None


def _db():
    global _conn
    if _conn is None:
        config.DATA.mkdir(parents=True, exist_ok=True)
        _conn = sqlite3.connect(config.CACHE_PATH, check_same_thread=False, timeout=30)
        _conn.execute("CREATE TABLE IF NOT EXISTS cache (k TEXT PRIMARY KEY, v TEXT)")
    return _conn


def _get(key):
    if os.environ.get("RAG_NO_CACHE") == "1":
        return None  # force real calls, e.g. to measure latency
    with _lock:
        row = _db().execute("SELECT v FROM cache WHERE k=?", (key,)).fetchone()
    return json.loads(row[0]) if row else None


def _put(key, value):
    if os.environ.get("RAG_NO_CACHE") == "1":
        return  # a timing run must not replace the answers the saved results came from
    with _lock:
        _db().execute("INSERT OR REPLACE INTO cache VALUES (?,?)", (key, json.dumps(value)))
        _db().commit()


def _key(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def _openrouter():
    return not os.environ.get("OPENAI_API_KEY") and bool(os.environ.get("OPENROUTER_API_KEY"))


def client():
    global _client
    if _client is None:
        from openai import OpenAI
        if _openrouter():
            _client = OpenAI(base_url="https://openrouter.ai/api/v1",
                             api_key=os.environ["OPENROUTER_API_KEY"], max_retries=5)
        else:
            _client = OpenAI(max_retries=5)  # reads OPENAI_API_KEY
    return _client


def _remote(model):
    """Model name as the provider expects it. The cache keys stay unprefixed."""
    return f"openai/{model}" if _openrouter() and "/" not in model else model


def embed(texts, model=None, batch_size=128):
    model = model or config.EMBED_MODEL
    out = [None] * len(texts)
    missing = []
    for i, t in enumerate(texts):
        hit = _get(_key("embed", model, t))
        if hit is None:
            missing.append(i)
        else:
            out[i] = hit
    for s in range(0, len(missing), batch_size):
        idx = missing[s:s + batch_size]
        resp = client().embeddings.create(model=_remote(model), input=[texts[i] for i in idx])
        for i, d in zip(idx, resp.data):
            out[i] = d.embedding
            _put(_key("embed", model, texts[i]), d.embedding)
    return out


def chat_json(system, user, model=None, temperature=0.0):
    """Return the model's reply parsed as a JSON object."""
    model = model or config.CHAT_MODEL
    key = _key("chat", model, temperature, system, user)
    hit = _get(key)
    if hit is not None:
        return hit
    waits = (0, 2, 6, 15, 30)  # seconds before each attempt
    for attempt, wait in enumerate(waits):
        if wait:
            time.sleep(wait)
        resp = client().chat.completions.create(
            model=_remote(model),
            temperature=temperature,
            response_format={"type": "json_object"},
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        )
        choice = resp.choices[0] if resp.choices else None
        text = (choice.message.content or "") if choice else ""
        try:
            result = _parse_json(text)
            break
        except (json.JSONDecodeError, ValueError):
            # The router now and then returns a reply with no JSON in it (usually
            # empty). Asking again at once tends to get the same; wait, and if it
            # never recovers say what came back, so the cause can be seen.
            if attempt == len(waits) - 1:
                raise ValueError(
                    f"no JSON from {model} after {len(waits)} attempts: finish_reason="
                    f"{getattr(choice, 'finish_reason', None)!r}, provider={getattr(resp, 'provider', None)!r}, "
                    f"{len(text)} characters, starts {text[:80]!r}") from None
    _put(key, result)
    return result


def _parse_json(text):
    """Parse a JSON object, tolerating code fences or text around it."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        return json.loads(text[start:end + 1])
