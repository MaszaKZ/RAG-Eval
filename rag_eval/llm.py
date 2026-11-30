"""OpenAI calls behind a SQLite cache, so reruns of an evaluation cost nothing."""
import hashlib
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
        _conn = sqlite3.connect(config.CACHE_PATH, check_same_thread=False)
        _conn.execute("CREATE TABLE IF NOT EXISTS cache (k TEXT PRIMARY KEY, v TEXT)")
    return _conn


def _get(key):
    with _lock:
        row = _db().execute("SELECT v FROM cache WHERE k=?", (key,)).fetchone()
    return json.loads(row[0]) if row else None


def _put(key, value):
    with _lock:
        _db().execute("INSERT OR REPLACE INTO cache VALUES (?,?)", (key, json.dumps(value)))
        _db().commit()


def _key(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def client():
    global _client
    if _client is None:
        from openai import OpenAI  # reads OPENAI_API_KEY from the environment
        _client = OpenAI()
    return _client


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
        resp = client().embeddings.create(model=model, input=[texts[i] for i in idx])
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
    resp = client().chat.completions.create(
        model=model,
        temperature=temperature,
        response_format={"type": "json_object"},
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
    )
    result = json.loads(resp.choices[0].message.content)
    _put(key, result)
    return result
