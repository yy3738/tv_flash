import ipaddress
import time
import uuid

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.sessions import SessionMiddleware

from .auth import (
    ensure_admin, hash_password, hash_token, new_token, validate_password, verify_password,
)
from .config import (
    ALLOWED_ORIGINS, ALLOW_LEGACY_TV_QUERY_TOKEN, SECRET_KEY, SESSION_HTTPS_ONLY,
    SESSION_MAX_AGE, WEB_DIST, validate_production_config,
)
from .db import db, init_db
from .hub import Hub
from .validation import (
    command_rate_limit_exceeded, decode_json_message, validate_control_message,
    validate_identifier, validate_snapshot,
)

app = FastAPI(title="TV Flash")
app.add_middleware(
    SessionMiddleware,
    secret_key=SECRET_KEY,
    https_only=SESSION_HTTPS_ONLY,
    same_site="lax",
    max_age=SESSION_MAX_AGE,
)
hub = Hub()


@app.middleware("http")
async def secure_cookie_on_https(request: Request, call_next):
    response = await call_next(request)
    cookie = response.headers.get("set-cookie", "")
    if request.url.scheme == "https" and cookie and "secure" not in cookie.lower():
        response.headers["set-cookie"] = cookie + "; Secure"
    return response


@app.on_event("startup")
def _startup():
    validate_production_config()
    init_db()
    ensure_admin()


def _session_account(session: dict):
    uid = session.get("uid")
    if not uid:
        return None
    with db() as conn:
        row = conn.execute(
            "SELECT id, version, force_change FROM sys_account "
            "WHERE id=? AND deleted=1",
            (uid,),
        ).fetchone()
    if row is None or session.get("auth_version") != row["version"]:
        return None
    return row


def require_login(request: Request, allow_password_change: bool = False):
    row = _session_account(request.session)
    if row is None:
        request.session.clear()
        raise HTTPException(status_code=401, detail="unauthorized")
    if row["force_change"] and not allow_password_change:
        raise HTTPException(status_code=403, detail="must_change_password")
    return row["id"]


def _device_for_account(device_id: str, uid: str):
    try:
        validate_identifier(device_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="设备不存在") from exc
    with db() as conn:
        row = conn.execute(
            "SELECT id FROM biz_device WHERE id=? AND account_id=? AND deleted=1",
            (device_id, uid),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="设备不存在")
    return row["id"]


# ---------------- 登录限流（进程内固定窗口） ----------------

_LOGIN_FAILS: dict = {}
LOGIN_WINDOW = 60.0
LOGIN_MAX_FAILS = 5
LOGIN_MAX_TRACKED = 1024


def _client_ip(request: Request) -> str:
    # uvicorn 的 ProxyHeadersMiddleware 已验证代理来源并还原真实客户端；
    # 这里不再自行解析 X-Forwarded-For，避免信任错误的代理链端点。
    return request.client.host if request.client else "unknown"


def _rate_limit_key(ip: str) -> str:
    try:
        parsed = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if parsed.version == 6:
        return str(ipaddress.ip_network(f"{ip}/64", strict=False))
    return ip


def _login_blocked(ip: str) -> bool:
    rec = _LOGIN_FAILS.get(ip)
    if rec is None:
        return False
    fails, window_start = rec
    if time.time() - window_start > LOGIN_WINDOW:
        _LOGIN_FAILS.pop(ip, None)
        return False
    return fails >= LOGIN_MAX_FAILS


def _record_login_fail(ip: str) -> None:
    now = time.time()
    for key, (_, started) in list(_LOGIN_FAILS.items()):
        if now - started > LOGIN_WINDOW:
            _LOGIN_FAILS.pop(key, None)
    if len(_LOGIN_FAILS) >= LOGIN_MAX_TRACKED and ip not in _LOGIN_FAILS:
        _LOGIN_FAILS.pop(next(iter(_LOGIN_FAILS)))
    rec = _LOGIN_FAILS.get(ip)
    if rec is not None:
        _LOGIN_FAILS[ip] = (rec[0] + 1, rec[1])
    else:
        _LOGIN_FAILS[ip] = (1, now)


# ---------------- REST ----------------

class LoginIn(BaseModel):
    username: str
    password: str


class DeviceIn(BaseModel):
    name: str


class PasswordIn(BaseModel):
    old_password: str
    new_password: str


@app.post("/api/login")
def login(body: LoginIn, request: Request):
    ip = _rate_limit_key(_client_ip(request))
    if _login_blocked(ip):
        raise HTTPException(status_code=429, detail="尝试过于频繁，请稍后再试")
    with db() as conn:
        row = conn.execute(
            "SELECT id, password_hash, version, force_change FROM sys_account "
            "WHERE deleted=1 AND username=?",
            (body.username,),
        ).fetchone()
    if row is None or not verify_password(body.password, row["password_hash"]):
        _record_login_fail(ip)
        raise HTTPException(status_code=401, detail="账号或密码错误")
    _LOGIN_FAILS.pop(ip, None)
    request.session.clear()
    request.session["uid"] = row["id"]
    request.session["auth_version"] = row["version"]
    return {"ok": True, "must_change_password": bool(row["force_change"])}


@app.post("/api/logout")
async def logout(request: Request):
    request.session.clear()
    await hub.close_browser_sessions(None)
    return {"ok": True}


@app.get("/api/account")
def account(request: Request):
    row = _session_account(request.session)
    if row is None:
        raise HTTPException(status_code=401, detail="unauthorized")
    return {"ok": True, "must_change_password": bool(row["force_change"])}


@app.post("/api/password")
async def change_password(body: PasswordIn, request: Request):
    uid = require_login(request, allow_password_change=True)
    with db() as conn:
        row = conn.execute(
            "SELECT username, password_hash, version FROM sys_account "
            "WHERE id=? AND deleted=1",
            (uid,),
        ).fetchone()
        if row is None or not verify_password(body.old_password, row["password_hash"]):
            raise HTTPException(status_code=401, detail="旧密码错误")
        error = validate_password(body.new_password, row["username"])
        if error:
            raise HTTPException(status_code=400, detail=error)
        version = row["version"] + 1
        conn.execute(
            "UPDATE sys_account SET password_hash=?, version=?, force_change=0, "
            "update_time=? WHERE id=?",
            (hash_password(body.new_password), version, int(time.time() * 1000), uid),
        )
    request.session["auth_version"] = version
    await hub.close_browser_sessions(version)
    return {"ok": True}


@app.get("/api/devices")
def list_devices(request: Request):
    uid = require_login(request)
    with db() as conn:
        rows = conn.execute(
            "SELECT id, name, online, last_seen FROM biz_device "
            "WHERE deleted=1 AND account_id=? ORDER BY create_time DESC",
            (uid,),
        ).fetchall()
    return {"ok": True, "devices": [dict(r) for r in rows]}


@app.post("/api/devices")
def create_device(body: DeviceIn, request: Request):
    uid = require_login(request)
    name = body.name.strip()
    if not name or len(name) > 64:
        raise HTTPException(status_code=400, detail="设备名需为 1～64 字符")
    token = new_token()
    device_id = uuid.uuid4().hex
    now = int(time.time() * 1000)
    with db() as conn:
        conn.execute(
            "INSERT INTO biz_device "
            "(id, account_id, name, token_hash, online, version, deleted, create_time, update_time) "
            "VALUES (?, ?, ?, ?, 0, 0, 1, ?, ?)",
            (device_id, uid, name, hash_token(token), now, now),
        )
    return {"ok": True, "deviceId": device_id, "token": token}


@app.post("/api/devices/{device_id}/token")
async def reset_device_token(device_id: str, request: Request):
    uid = require_login(request)
    device_id = _device_for_account(device_id, uid)
    token = new_token()
    with db() as conn:
        conn.execute(
            "UPDATE biz_device SET token_hash=?, online=0, version=version+1, "
            "update_time=? WHERE id=? AND account_id=? AND deleted=1",
            (hash_token(token), int(time.time() * 1000), device_id, uid),
        )
    await hub.close_device(device_id)
    return {"ok": True, "deviceId": device_id, "token": token}


@app.post("/api/devices/{device_id}/kick")
async def kick_device(device_id: str, request: Request):
    uid = require_login(request)
    device_id = _device_for_account(device_id, uid)
    with db() as conn:
        conn.execute(
            "UPDATE biz_device SET online=0 WHERE id=? AND account_id=? AND deleted=1",
            (device_id, uid),
        )
    await hub.close_device(device_id, code=1000)
    return {"ok": True}


@app.delete("/api/devices/{device_id}")
async def delete_device(device_id: str, request: Request):
    uid = require_login(request)
    device_id = _device_for_account(device_id, uid)
    with db() as conn:
        conn.execute(
            "UPDATE biz_device SET deleted=2, online=0, version=version+1 "
            "WHERE id=? AND account_id=? AND deleted=1",
            (device_id, uid),
        )
    await hub.close_device(device_id)
    return {"ok": True}


# ---------------- WebSocket ----------------

def _tv_token(ws: WebSocket) -> str:
    authorization = ws.headers.get("authorization")
    if authorization is not None:
        scheme, separator, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not separator or any(c.isspace() for c in token):
            return ""
        return token
    return ws.query_params.get("token", "") if ALLOW_LEGACY_TV_QUERY_TOKEN else ""


@app.websocket("/ws/web")
async def ws_web(ws: WebSocket):
    session = ws.scope.get("session") or {}
    account_row = _session_account(session)
    origin = ws.headers.get("origin", "")
    # 先完成握手，浏览器才能收到明确的 4401/4403 而不是被统一成 1006。
    await ws.accept()
    if account_row is None:
        await ws.close(code=4401)
        return
    if account_row["force_change"] or origin not in ALLOWED_ORIGINS:
        await ws.close(code=4403)
        return
    hub.register_web(ws, account_row["version"])
    command_times: list[float] = []
    try:
        while True:
            current = _session_account(session)
            if current is None or current["version"] != account_row["version"]:
                await ws.close(code=4401)
                break
            data = await ws.receive()
            if data.get("type") == "websocket.disconnect":
                break
            if command_rate_limit_exceeded(command_times, time.monotonic()):
                await ws.send_json({"type": "error", "message": "操作过于频繁"})
                await ws.close(code=4408)
                break
            text = data.get("text")
            if text is None:
                await ws.send_json({"type": "error", "message": "浏览器只能发送 JSON 文本指令"})
                continue
            try:
                mtype, device_id, forwarded = validate_control_message(
                    decode_json_message(text)
                )
                _device_for_account(device_id, account_row["id"])
            except ValueError as exc:
                await ws.send_json({"type": "error", "message": str(exc)})
                continue
            except HTTPException:
                await ws.send_json({"type": "error", "message": "设备不存在"})
                continue

            if mtype == "open_session":
                hub.subscribe(device_id, ws)
                await ws.send_json({
                    "type": "session_state",
                    "deviceId": device_id,
                    "state": "active" if hub.is_online(device_id) else "offline",
                })
                await hub.send_to_tv(device_id, {"type": "open_session"})
            elif mtype == "close_session":
                await hub.send_to_tv(device_id, {"type": "close_session"})
                hub.unsubscribe(device_id, ws)
            elif not await hub.send_to_tv(device_id, {"type": mtype, **forwarded}):
                await ws.send_json({"type": "error", "message": "device offline"})
    except WebSocketDisconnect:
        pass
    except RuntimeError:
        pass
    finally:
        hub.unsubscribe_all(ws)
        hub.unregister_web(ws)


@app.websocket("/ws/tv")
async def ws_tv(ws: WebSocket):
    token = _tv_token(ws)
    if not token or len(token) > 512:
        await ws.close(code=4403)
        return
    with db() as conn:
        row = conn.execute(
            "SELECT id FROM biz_device WHERE deleted=1 AND token_hash=?",
            (hash_token(token),),
        ).fetchone()
    if row is None:
        await ws.close(code=4403)
        return

    device_id = row["id"]
    await ws.accept()
    hub.register_tv(device_id, ws)
    with db() as conn:
        conn.execute(
            "UPDATE biz_device SET online=1, last_seen=? WHERE id=?",
            (int(time.time() * 1000), device_id),
        )
    await hub.notify_status(device_id, True)

    try:
        while True:
            data = await ws.receive()
            if data.get("type") == "websocket.disconnect":
                break
            if data.get("bytes") is not None:
                try:
                    validate_snapshot(data["bytes"])
                except ValueError:
                    await ws.close(code=1009)
                    break
                await hub.broadcast_bytes(device_id, data["bytes"])
            elif data.get("text") is not None:
                try:
                    decode_json_message(data["text"])
                except ValueError:
                    await ws.close(code=1008)
                    break
                await hub.broadcast_raw_text(device_id, data["text"])
    except WebSocketDisconnect:
        pass
    except RuntimeError:
        pass
    finally:
        hub.unregister_tv(device_id, ws)
        with db() as conn:
            conn.execute("UPDATE biz_device SET online=0 WHERE id=?", (device_id,))
        await hub.notify_status(device_id, False)


# ---------------- 静态前端 ----------------

@app.get("/")
def index():
    index_file = WEB_DIST / "index.html"
    if not index_file.exists():
        raise HTTPException(status_code=404, detail="web not built")
    # 不缓存入口文件，保证更新后普通刷新即可加载新构建（assets 文件名带 hash）
    return FileResponse(index_file, headers={"Cache-Control": "no-cache"})

if WEB_DIST.exists():
    app.mount("/", StaticFiles(directory=str(WEB_DIST), html=True), name="web")
