"""cloud-lab: REST API (Flask + PostgreSQL).

Сутності: users, posts. Конфігурація лише через змінні середовища:
  DATABASE_URL  - рядок підключення до PostgreSQL (обов'язково)
  JWT_SECRET    - ключ підпису JWT-токенів (обов'язково)
  CACHE_TTL     - термін дії кешу GET /posts у секундах; 0 вимикає кеш
"""
import json
import logging
import os
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from functools import wraps

import jwt
from flask import Flask, g, jsonify, request
from psycopg2.extras import RealDictCursor
from psycopg2.pool import ThreadedConnectionPool

DATABASE_URL = os.environ["DATABASE_URL"]
JWT_SECRET = os.environ["JWT_SECRET"]
CACHE_TTL = int(os.environ.get("CACHE_TTL", "30"))
APP_VERSION = os.environ.get("APP_VERSION", "dev")

logging.basicConfig(stream=sys.stdout, level=logging.INFO, format="%(message)s")
log = logging.getLogger("cloudlab")

app = Flask(__name__)
pool = ThreadedConnectionPool(1, 10, DATABASE_URL)

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id         SERIAL PRIMARY KEY,
    name       TEXT NOT NULL,
    email      TEXT NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS posts (
    id         SERIAL PRIMARY KEY,
    author_id  INTEGER NOT NULL REFERENCES users(id),
    title      TEXT NOT NULL,
    body       TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS posts_created_idx ON posts (created_at DESC);
"""


def query(sql, params=(), one=False, commit=False):
    conn = pool.getconn()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, params)
            rows = cur.fetchall() if cur.description else None
        if commit:
            conn.commit()
        else:
            conn.rollback()
        g.db_queries = g.get("db_queries", 0) + 1
        if rows is None:
            return None
        return (rows[0] if rows else None) if one else rows
    except Exception:
        conn.rollback()
        raise
    finally:
        pool.putconn(conn)


def init_db():
    # кілька воркерів gunicorn стартують одночасно - advisory lock від гонки
    conn = pool.getconn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_lock(42)")
            cur.execute(SCHEMA)
            cur.execute("SELECT pg_advisory_unlock(42)")
        conn.commit()
    finally:
        pool.putconn(conn)


# ---------- кеш (cache-aside, у пам'яті процесу) ----------
class TTLCache:
    def __init__(self, ttl):
        self.ttl = ttl
        self.data = {}
        self.lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    def get(self, key):
        with self.lock:
            item = self.data.get(key)
            if item and item[0] > time.monotonic():
                self.hits += 1
                return item[1]
            self.misses += 1
            return None

    def set(self, key, value):
        with self.lock:
            self.data[key] = (time.monotonic() + self.ttl, value)


cache = TTLCache(CACHE_TTL)


# ---------- JWT ----------
def require_auth(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return jsonify(error="missing bearer token"), 401
        try:
            claims = jwt.decode(header[7:], JWT_SECRET, algorithms=["HS256"])
        except jwt.PyJWTError as e:
            return jsonify(error=f"invalid token: {e}"), 401
        g.user_id = int(claims["sub"])
        return fn(*args, **kwargs)

    return wrapper


# ---------- логування запитів (для p95 у Log Analytics) ----------
@app.before_request
def _start_timer():
    g.t0 = time.perf_counter()


@app.after_request
def _log_request(resp):
    ms = (time.perf_counter() - g.t0) * 1000
    resp.headers["X-App-Version"] = APP_VERSION
    if request.path != "/health":
        log.info(json.dumps({
            "type": "request", "method": request.method, "path": request.url_rule.rule if request.url_rule else request.path,
            "status": resp.status_code, "duration_ms": round(ms, 2),
            "db_queries": g.get("db_queries", 0), "cache": resp.headers.get("X-Cache", "-"),
        }))
    return resp


def iso(row):
    return {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in row.items()}


# ---------- ендпоінти ----------
@app.get("/health")
def health():
    query("SELECT 1", one=True)
    return jsonify(status="ok", version=APP_VERSION)


@app.get("/")
def index():
    return jsonify(service="cloud-lab", message="Hello from Azure Container Apps, deployed by GitHub Actions",
                   version=APP_VERSION, docs="/docs")


@app.post("/users")
def create_user():
    data = request.get_json(silent=True) or {}
    if not data.get("name") or not data.get("email"):
        return jsonify(error="name and email are required"), 400
    row = query(
        "INSERT INTO users (name, email) VALUES (%s, %s) "
        "ON CONFLICT (email) DO UPDATE SET name = EXCLUDED.name RETURNING *",
        (data["name"], data["email"]), one=True, commit=True)
    return jsonify(iso(row)), 201


@app.get("/users/<int:user_id>")
def get_user(user_id):
    row = query("SELECT * FROM users WHERE id = %s", (user_id,), one=True)
    if not row:
        return jsonify(error="user not found"), 404
    return jsonify(iso(row))


@app.post("/auth/token")
def issue_token():
    data = request.get_json(silent=True) or {}
    row = query("SELECT id FROM users WHERE email = %s", (data.get("email", ""),), one=True)
    if not row:
        return jsonify(error="unknown user"), 401
    now = datetime.now(timezone.utc)
    token = jwt.encode({"sub": str(row["id"]), "iat": now, "exp": now + timedelta(hours=1)},
                       JWT_SECRET, algorithm="HS256")
    return jsonify(access_token=token, token_type="Bearer", expires_in=3600)


@app.post("/posts")
@require_auth
def create_post():
    data = request.get_json(silent=True) or {}
    if not data.get("title") or not data.get("body"):
        return jsonify(error="title and body are required"), 400
    row = query("INSERT INTO posts (author_id, title, body) VALUES (%s, %s, %s) RETURNING *",
                (g.user_id, data["title"], data["body"]), one=True, commit=True)
    return jsonify(iso(row)), 201


@app.get("/posts")
def list_posts():
    limit = min(int(request.args.get("limit", 20)), 100)
    key = f"posts:{limit}"
    if CACHE_TTL > 0:
        cached = cache.get(key)
        if cached is not None:
            resp = jsonify(cached)
            resp.headers["X-Cache"] = "HIT"
            return resp
    rows = query(
        "SELECT p.*, u.name AS author_name FROM posts p JOIN users u ON u.id = p.author_id "
        "ORDER BY p.created_at DESC LIMIT %s", (limit,))
    data = [iso(r) for r in rows]
    if CACHE_TTL > 0:
        cache.set(key, data)
    resp = jsonify(data)
    resp.headers["X-Cache"] = "MISS" if CACHE_TTL > 0 else "OFF"
    return resp


@app.get("/posts/<int:post_id>")
def get_post(post_id):
    row = query("SELECT * FROM posts WHERE id = %s", (post_id,), one=True)
    if not row:
        return jsonify(error="post not found"), 404
    return jsonify(iso(row))


@app.get("/cache/stats")
def cache_stats():
    total = cache.hits + cache.misses
    return jsonify(ttl=CACHE_TTL, hits=cache.hits, misses=cache.misses,
                   hit_ratio=round(cache.hits / total, 4) if total else None,
                   pid=os.getpid())


# ---------- OpenAPI / Swagger UI ----------
@app.get("/openapi.json")
def openapi():
    with open(os.path.join(os.path.dirname(__file__), "openapi.json"), encoding="utf-8") as f:
        return app.response_class(f.read(), mimetype="application/json")


@app.get("/docs")
def swagger_ui():
    return """<!DOCTYPE html><html><head><title>cloud-lab API</title>
<link rel="stylesheet" href="https://unpkg.com/swagger-ui-dist@5.17.14/swagger-ui.css"></head>
<body><div id="ui"></div><script src="https://unpkg.com/swagger-ui-dist@5.17.14/swagger-ui-bundle.js"></script>
<script>SwaggerUIBundle({url: '/openapi.json', dom_id: '#ui'});</script></body></html>"""


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)
