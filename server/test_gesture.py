"""手势指令链路验证：向电视端发送一次 swipe（向上滚动）。

运行前把电视端停在可滚动页面（如系统设置），然后：
    .venv\\Scripts\\python.exe test_gesture.py
"""

import asyncio
import json
import os

import httpx
import websockets

BASE = "http://127.0.0.1:8080"
WS = "ws://127.0.0.1:8080/ws/web"
DEVICE = os.getenv("TVFLASH_DEVICE", "6c8e52f62d4b4ed4a19816e87a679717")


async def main():
    async with httpx.AsyncClient() as c:
        r = await c.post(BASE + "/api/login", json={"username": "admin", "password": os.getenv("TVFLASH_PASSWORD", "admin123")})
        cookie = "; ".join(f"{k}={v}" for k, v in c.cookies.items())

    try:
        ws = await websockets.connect(WS, additional_headers=[("Cookie", cookie), ("Origin", BASE)])
    except TypeError:
        ws = await websockets.connect(WS, extra_headers=[("Cookie", cookie), ("Origin", BASE)])

    await ws.send(json.dumps({"type": "open_session", "deviceId": DEVICE}))
    await ws.send(json.dumps({
        "type": "swipe",
        "deviceId": DEVICE,
        "x1": 0.5, "y1": 0.7, "x2": 0.5, "y2": 0.3, "durationMs": 300,
    }))
    print("swipe sent")
    for _ in range(5):
        try:
            msg = await asyncio.wait_for(ws.recv(), timeout=2)
            print("resp:", msg if isinstance(msg, str) else f"<{len(msg)}B binary>")
        except asyncio.TimeoutError:
            print("no more resp")
            break
    await ws.close()


asyncio.run(main())
