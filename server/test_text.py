"""文字输入链路验证：向被控端聚焦的输入框写入文字。

运行前请先在被控端点击一个输入框使其聚焦，然后：
    .venv\\Scripts\\python.exe test_text.py "hello 测试"
"""

import asyncio
import json
import os
import sys

import httpx
import websockets

BASE = "http://127.0.0.1:8080"
WS = "ws://127.0.0.1:8080/ws/web"
DEVICE = os.getenv("TVFLASH_DEVICE", "6c8e52f62d4b4ed4a19816e87a679717")


async def main():
    value = sys.argv[1] if len(sys.argv) > 1 else "hello"
    async with httpx.AsyncClient() as c:
        await c.post(BASE + "/api/login", json={"username": "admin", "password": os.getenv("TVFLASH_PASSWORD", "admin123")})
        cookie = "; ".join(f"{k}={v}" for k, v in c.cookies.items())

    try:
        ws = await websockets.connect(WS, additional_headers=[("Cookie", cookie), ("Origin", BASE)])
    except TypeError:
        ws = await websockets.connect(WS, extra_headers=[("Cookie", cookie), ("Origin", BASE)])

    await ws.send(json.dumps({"type": "open_session", "deviceId": DEVICE}))
    await ws.send(json.dumps({"type": "text", "deviceId": DEVICE, "value": value, "enter": False}))
    print("text sent:", value)
    await asyncio.sleep(1)
    await ws.close()


asyncio.run(main())
