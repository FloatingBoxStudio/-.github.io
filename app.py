#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ASTER 卡密管理网站（Python 3 标准库，无第三方依赖，JSON 文件存储）

启动: python app.py
访问: http://<IP>:8000/
主密码: FloatingBoxStudio
备用密码: nb:FloatingBoxStudio
"""
import json
import os
import re
import secrets
import string
import threading
import time
import urllib.parse
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE, "data.json")
UPLOAD_DIR = os.path.join(BASE, "uploads")
TEMPLATES = os.path.join(BASE, "templates")
STATIC = os.path.join(BASE, "static")

MAIN_PASSWORD = "FloatingBoxStudio"
BACKUP_PASSWORD = "nb:FloatingBoxStudio"
MAX_CONSECUTIVE = 3
MAX_DAILY_WRONG = 16
HOST = "0.0.0.0"
PORT = 8000
SESSION_TTL = 6 * 3600

UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "mo": 2592000, "y": 31536000}

_lock = threading.Lock()
_sessions = {}
KEY_RE = re.compile(r"^[A-Za-z0-9]+(-[A-Za-z0-9]+){2}$")


def today():
    return date.today().isoformat()


def load_data():
    if not os.path.isfile(DATA_FILE):
        return {"keys": {}, "records": [], "users": {}, "auth": {}}
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        for k, v in (("keys", {}), ("records", []), ("users", {}), ("auth", {})):
            if not isinstance(d.get(k), type(v)):
                d[k] = v
        return d
    except Exception:
        return {"keys": {}, "records": [], "users": {}, "auth": {}}


def save_data(d):
    tmp = DATA_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, DATA_FILE)


def calc_expire(value, unit):
    try:
        v = float(value or 0)
    except Exception:
        v = 0
    if v <= 0:
        return 0
    return int(time.time() + v * UNITS.get(unit, 86400))


def new_client_id(d):
    n = 0
    for cid in d["users"]:
        try:
            n = max(n, int(str(cid)[1:]))
        except Exception:
            pass
    return "A%04d" % (n + 1)


def gen_key(seg_len=6):
    alnum = string.ascii_letters + string.digits
    segs = ["".join(secrets.choice(alnum) for _ in range(seg_len)) for _ in range(3)]
    return "-".join(segs)


def ensure_user(d, device, app="", key=""):
    users = d["users"]
    cid = None
    for k, u in users.items():
        if device and u.get("device") == device:
            cid = k
            break
    if cid is None:
        cid = new_client_id(d)
        users[cid] = {"device": device or "未知设备", "app": app or "", "key": key or "",
                      "admin": False, "banned": False, "first": int(time.time()), "last": int(time.time())}
    u = users[cid]
    if app:
        u["app"] = app
    if key:
        u["key"] = key
    u["last"] = int(time.time())
    return cid, u


def add_record(d, cid, app, key, device):
    d["records"].append({"client_id": cid, "app": app, "key": key,
                         "device": device, "time": int(time.time())})
    if len(d["records"]) > 5000:
        d["records"] = d["records"][-5000:]


def safe_name(name):
    name = os.path.basename(str(name or "")).strip()
    return name if name and name not in (".", "..") else None


class Handler(BaseHTTPRequestHandler):
    server_version = "AsterSite/1.0"

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n else b"{}"
            return json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            return {}

    def _cookie(self, name):
        raw = self.headers.get("Cookie") or ""
        for part in raw.split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                if k.strip() == name:
                    return v.strip()
        return ""

    def _authed(self):
        sid = self._cookie("sid")
        exp = _sessions.get(sid)
        return bool(exp and exp > time.time())

    def _static(self, path):
        rel = path[len("/static/"):]
        fp = os.path.normpath(os.path.join(STATIC, rel))
        if not fp.startswith(STATIC + os.sep) or not os.path.isfile(fp):
            return self._send(404, "404", "text/plain")
        ctype = {"html": "text/html; charset=utf-8", "css": "text/css; charset=utf-8",
                 "js": "application/javascript; charset=utf-8", "png": "image/png",
                 "svg": "image/svg+xml"}.get(fp.rsplit(".", 1)[-1], "application/octet-stream")
        with open(fp, "rb") as f:
            return self._send(200, f.read(), ctype)

    def _page(self, name):
        fp = os.path.join(TEMPLATES, name)
        with open(fp, "r", encoding="utf-8") as f:
            return self._send(200, f.read(), "text/html; charset=utf-8")

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        path = u.path
        if path == "/static" or path.startswith("/static/"):
            return self._static(path)
        if path == "/login":
            return self._page("login.html")
        if path == "/":
            return self._page("dashboard.html" if self._authed() else "login.html")
        if path == "/api/ping":
            return self._send(200, {"ok": True, "name": "aster-site"})
        if path == "/api/dashboard":
            if not self._authed():
                return self._send(401, {"ok": False, "message": "未登录"})
            with _lock:
                d = load_data()
            files = []
            if os.path.isdir(UPLOAD_DIR):
                for n in sorted(os.listdir(UPLOAD_DIR)):
                    fp = os.path.join(UPLOAD_DIR, n)
                    if os.path.isfile(fp):
                        files.append({"name": n, "size": os.path.getsize(fp), "time": int(os.path.getmtime(fp))})
            return self._send(200, {"ok": True, "keys": d["keys"], "records": d["records"][-500:],
                                    "users": d["users"], "files": files})
        if path == "/api/search":
            if not self._authed():
                return self._send(401, {"ok": False, "message": "未登录"})
            q = (urllib.parse.parse_qs(u.query).get("q") or [""])[0].strip().lower()
            with _lock:
                d = load_data()
            if not q:
                return self._send(200, {"ok": True, "records": d["records"][-500:], "users": d["users"]})
            recs = [r for r in d["records"] if q in (str(r.get("client_id", "")) + " " + str(r.get("app", "")) + " " + str(r.get("key", ""))).lower()]
            users = {k: v for k, v in d["users"].items()
                     if q in (k + " " + str(v.get("app", "")) + " " + str(v.get("key", "")) + " " + str(v.get("device", ""))).lower()}
            return self._send(200, {"ok": True, "records": recs[-500:], "users": users})
        if path == "/api/files/download":
            if not self._authed():
                return self._send(401, {"ok": False, "message": "未登录"})
            name = safe_name((urllib.parse.parse_qs(u.query).get("name") or [""])[0])
            fp = os.path.join(UPLOAD_DIR, name) if name else None
            if not fp or not os.path.isfile(fp):
                return self._send(404, "404", "text/plain")
            with open(fp, "rb") as f:
                data = f.read()
            return self._send(200, data, "application/octet-stream",
                              extra={"Content-Disposition": 'attachment; filename="%s"' % name})
        return self._send(404, "404 Not Found", "text/plain; charset=utf-8")

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path

        if path == "/api/files/upload":
            if not self._authed():
                return self._send(401, {"ok": False, "message": "未登录"})
            name = safe_name((urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("name") or [""])[0])
            if not name:
                return self._send(200, {"ok": False, "message": "文件名无效"})
            n = int(self.headers.get("Content-Length") or 0)
            os.makedirs(UPLOAD_DIR, exist_ok=True)
            with open(os.path.join(UPLOAD_DIR, name), "wb") as f:
                remain = n
                while remain > 0:
                    chunk = self.rfile.read(min(65536, remain))
                    if not chunk:
                        break
                    f.write(chunk)
                    remain -= len(chunk)
            return self._send(200, {"ok": True})

        body = self._read_json()

        if path == "/api/login":
            return self._login(body)
        if path == "/api/logout":
            sid = self._cookie("sid")
            _sessions.pop(sid, None)
            return self._send(200, {"ok": True}, extra={"Set-Cookie": "sid=; Path=/; Max-Age=0"})

        if path == "/api/verify":
            k = str(body.get("key") or "").strip()
            dev = str(body.get("device") or "").strip()
            app = str(body.get("app") or "").strip()
            if not k:
                return self._send(200, {"ok": False, "message": "请输入卡密"})
            with _lock:
                d = load_data()
                e = d["keys"].get(k)
                if not e:
                    return self._send(200, {"ok": False, "message": "卡密不存在"})
                exp = int(e.get("expire") or 0)
                now = int(time.time())
                if exp and now >= exp:
                    return self._send(200, {"ok": False, "message": "卡密已过期", "expire_at": exp})
                cid, u = ensure_user(d, dev, app, k)
                if u.get("banned"):
                    return self._send(200, {"ok": False, "message": "该用户已被解除"})
                add_record(d, cid, app, k, dev)
                save_data(d)
            rem = (exp - now) if exp else -1
            return self._send(200, {"ok": True, "message": "验证成功", "client_id": cid,
                                    "expire_at": exp, "remaining_seconds": rem})

        if path == "/api/report":
            app = str(body.get("app") or "").strip()
            k = str(body.get("key") or "").strip()
            dev = str(body.get("device") or "").strip()
            with _lock:
                d = load_data()
                cid, u = ensure_user(d, dev, app, k)
                add_record(d, cid, app, k, dev)
                save_data(d)
            return self._send(200, {"ok": True, "client_id": cid})

        if not self._authed():
            return self._send(401, {"ok": False, "message": "未登录"})

        if path == "/api/keys/generate":
            cnt = max(1, min(10000, int(body.get("count") or 1)))
            seg_len = max(2, min(16, int(body.get("seg_len") or 6)))
            value = body.get("value") or 0
            unit = str(body.get("unit") or "d")
            with _lock:
                d = load_data()
                out = []
                tries = 0
                while len(out) < cnt and tries < cnt * 20:
                    tries += 1
                    k = gen_key(seg_len)
                    if k in d["keys"]:
                        continue
                    d["keys"][k] = {"created": int(time.time()), "expire": calc_expire(value, unit)}
                    out.append(k)
                save_data(d)
            return self._send(200, {"ok": True, "keys": out})

        if path == "/api/keys/add":
            k = str(body.get("key") or "").strip()
            if not KEY_RE.match(k):
                return self._send(200, {"ok": False, "message": "卡密格式必须是 Xxx-Xxx-Xxx（三段字母数字，用 - 连接）"})
            with _lock:
                d = load_data()
                if k in d["keys"]:
                    return self._send(200, {"ok": False, "message": "卡密已存在"})
                d["keys"][k] = {"created": int(time.time()),
                                "expire": calc_expire(body.get("value") or 0, str(body.get("unit") or "d"))}
                save_data(d)
            return self._send(200, {"ok": True})

        if path == "/api/keys/update":
            k = str(body.get("key") or "").strip()
            with _lock:
                d = load_data()
                if k not in d["keys"]:
                    return self._send(200, {"ok": False, "message": "卡密不存在"})
                e = d["keys"][k]
                if "value" in body or "unit" in body:
                    e["expire"] = calc_expire(body.get("value") or 0, str(body.get("unit") or "d"))
                nk = str(body.get("new_key") or "").strip()
                if nk and nk != k:
                    if not KEY_RE.match(nk):
                        return self._send(200, {"ok": False, "message": "新卡密格式必须是 Xxx-Xxx-Xxx"})
                    if nk in d["keys"]:
                        return self._send(200, {"ok": False, "message": "新卡密已存在"})
                    d["keys"][nk] = e
                    d["keys"].pop(k, None)
                    for u in d["users"].values():
                        if u.get("key") == k:
                            u["key"] = nk
                    for r in d["records"]:
                        if r.get("key") == k:
                            r["key"] = nk
                save_data(d)
            return self._send(200, {"ok": True})

        if path == "/api/keys/delete":
            k = str(body.get("key") or "").strip()
            with _lock:
                d = load_data()
                if k in d["keys"]:
                    d["keys"].pop(k, None)
                    save_data(d)
                    return self._send(200, {"ok": True})
            return self._send(200, {"ok": False, "message": "卡密不存在"})

        if path == "/api/files/delete":
            name = safe_name(body.get("name"))
            fp = os.path.join(UPLOAD_DIR, name) if name else None
            if fp and os.path.isfile(fp):
                os.remove(fp)
                return self._send(200, {"ok": True})
            return self._send(200, {"ok": False, "message": "文件不存在"})

        if path in ("/api/users/admin", "/api/users/ban", "/api/users/remove"):
            cid = str(body.get("client_id") or "").strip()
            with _lock:
                d = load_data()
                if cid not in d["users"]:
                    return self._send(200, {"ok": False, "message": "用户不存在"})
                if path == "/api/users/admin":
                    d["users"][cid]["admin"] = bool(body.get("admin"))
                elif path == "/api/users/ban":
                    d["users"][cid]["banned"] = bool(body.get("banned"))
                else:
                    d["users"].pop(cid, None)
                    d["records"] = [r for r in d["records"] if r.get("client_id") != cid]
                save_data(d)
            return self._send(200, {"ok": True})

        return self._send(404, "404 Not Found", "text/plain; charset=utf-8")

    def _login(self, body):
        ip = self.client_address[0]
        pw = str(body.get("password") or "")
        with _lock:
            d = load_data()
            st = d["auth"].setdefault(ip, {})
            if st.get("date") != today():
                st.update({"date": today(), "wrong": 0, "consecutive": 0, "banned": False, "locked": False})
            if st.get("banned"):
                save_data(d)
                return self._send(200, {"ok": False, "message": "你已被剔除，今天无法访问，明天自动恢复"})
            if st.get("locked"):
                if pw == BACKUP_PASSWORD:
                    st["consecutive"] = 0
                    save_data(d)
                    return self._new_session()
                return self._send(200, {"ok": False, "message": "今天只能用备用密码登录"})
            if pw == MAIN_PASSWORD or pw == BACKUP_PASSWORD:
                st["consecutive"] = 0
                save_data(d)
                return self._new_session()
            st["wrong"] = int(st.get("wrong", 0)) + 1
            st["consecutive"] = int(st.get("consecutive", 0)) + 1
            if st["consecutive"] >= MAX_CONSECUTIVE:
                st["banned"] = True
                save_data(d)
                return self._send(200, {"ok": False, "message": "密码连续错 3 次，你已被剔除，今天无法访问"})
            if st["wrong"] >= MAX_DAILY_WRONG:
                st["locked"] = True
                save_data(d)
                return self._send(200, {"ok": False, "message": "今日 16 次机会用完，请使用备用密码登录"})
            left = MAX_DAILY_WRONG - st["wrong"]
            save_data(d)
            return self._send(200, {"ok": False, "message": "密码错误，今天还剩 %d 次机会" % left})

    def _new_session(self):
        sid = secrets.token_hex(16)
        _sessions[sid] = time.time() + SESSION_TTL
        return self._send(200, {"ok": True}, extra={"Set-Cookie": "sid=%s; Path=/; HttpOnly; Max-Age=%d" % (sid, SESSION_TTL)})


def main():
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    print("ASTER 网站已启动: http://<IP>:%d/" % PORT)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
