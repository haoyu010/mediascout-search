# -*- coding: utf-8 -*-
"""MediaScout Search — 独立搜索前端 for 39.106.169.21:6161

登录拿 user_token（Set-Cookie: user_token=...），把 token 存到 /app/data/token.json。
搜索时带 X-User-Token 请求头打 /api/user/resources/1?q=<关键词>。
token 过期/401 自动重新登录重试一次。
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

import requests
from flask import Flask, jsonify, render_template, request

UPSTREAM = os.environ.get("UPSTREAM_BASE", "http://39.106.169.21:6161").rstrip("/")
ACCOUNT_USER = os.environ.get("ACCOUNT_USER", "xiaoxu")
ACCOUNT_PASS = os.environ.get("ACCOUNT_PASS", "bws3b7eh")
TOKEN_FILE = os.environ.get("TOKEN_FILE", "/app/data/token.json")
PORT = int(os.environ.get("PORT", "8000"))
CACHE_TTL = int(os.environ.get("CACHE_TTL", "30"))

app = Flask(__name__)
app.config["JSON_AS_ASCII"] = False


class TokenStore:
    """把 user_token 落盘，容器重启不用重新登录。"""

    def __init__(self, path: str):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._token: str | None = None
        self._load()

    def _load(self):
        try:
            if self.path.exists():
                d = json.loads(self.path.read_text(encoding="utf-8"))
                self._token = d.get("user_token") or None
        except Exception:
            self._token = None

    def get(self) -> str | None:
        with self._lock:
            return self._token

    def save(self, token: str):
        with self._lock:
            self._token = token
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps(
                    {"user_token": token, "saved_at": int(time.time()), "username": ACCOUNT_USER},
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            try:
                os.chmod(self.path, 0o600)
            except Exception:
                pass

    def clear(self):
        with self._lock:
            self._token = None
            try:
                self.path.unlink()
            except FileNotFoundError:
                pass


store = TokenStore(TOKEN_FILE)
_login_lock = threading.Lock()


def login() -> str:
    """POST /api/user/login -> Set-Cookie 里的 user_token。"""
    global store
    with _login_lock:
        r = requests.post(
            f"{UPSTREAM}/api/user/login",
            json={"username": ACCOUNT_USER, "password": ACCOUNT_PASS},
            timeout=20,
        )
        r.raise_for_status()
        d = r.json()
        if not d.get("ok"):
            raise RuntimeError(d.get("msg") or "登录失败")
        token = r.cookies.get("user_token")
        if not token:
            raise RuntimeError("登录成功但没拿到 user_token cookie")
        store.save(token)
        return token


def api_get(path: str, params: dict | None = None):
    """带 token 调上游；401 就重登一次再试。"""
    token = store.get()
    if not token:
        token = login()
    for attempt in range(2):
        r = requests.get(
            f"{UPSTREAM}{path}",
            params=params,
            headers={"X-User-Token": token, "User-Agent": "mediascout-search/1.0"},
            timeout=40,
        )
        if r.status_code == 401 and attempt == 0:
            token = login()
            continue
        r.raise_for_status()
        return r.json()
    raise RuntimeError("上游认证失败")


_cache: dict[str, tuple[float, dict]] = {}
_cache_lock = threading.Lock()


def search_upstream(q: str) -> dict:
    now = time.time()
    with _cache_lock:
        hit = _cache.get(q)
        if hit and now - hit[0] < CACHE_TTL:
            return hit[1]

    # 用户指定：/api/user/resources/1?q=<关键词>
    d = api_get("/api/user/resources/1", {"q": q})
    payload = {
        "ok": bool(d.get("ok", True)),
        "q": q,
        "count": len(d.get("data") or []),
        "unlocked": d.get("unlocked"),
        "cost": d.get("cost"),
        "data": d.get("data") or [],
    }
    with _cache_lock:
        _cache[q] = (now, payload)
        if len(_cache) > 200:
            # 清掉最旧的一批
            for k in sorted(_cache, key=lambda k: _cache[k][0])[:50]:
                _cache.pop(k, None)
    return payload


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/search")
def api_search():
    q = (request.args.get("q") or "").strip()
    if not q:
        return jsonify({"ok": True, "q": "", "count": 0, "data": []})
    try:
        return jsonify(search_upstream(q))
    except Exception as e:  # noqa: BLE001
        return jsonify({"ok": False, "msg": f"搜索失败: {e}"}), 502


@app.get("/api/status")
def api_status():
    """前端顶部状态条：token 是否在、账号名、积分。"""
    try:
        d = api_get("/api/user/me")
        u = d.get("user") or {}
        return jsonify(
            {
                "ok": True,
                "username": u.get("username") or ACCOUNT_USER,
                "credits": u.get("credits"),
                "has_token": bool(store.get()),
            }
        )
    except Exception as e:  # noqa: BLE001
        return jsonify({"ok": False, "msg": str(e)}), 502


@app.post("/api/relogin")
def api_relogin():
    try:
        login()
        return jsonify({"ok": True})
    except Exception as e:  # noqa: BLE001
        return jsonify({"ok": False, "msg": str(e)}), 500


@app.get("/api/health")
def api_health():
    return jsonify({"ok": True, "upstream": UPSTREAM, "has_token": bool(store.get())})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=PORT, threaded=True)
