"""登录限流 + 修改密码 单元验证（临时库，无需服务运行）。

在 server/ 目录运行：
    .venv\\Scripts\\python.exe test_auth.py
"""

import os
import tempfile

os.environ["TVFLASH_ENV"] = "development"
os.environ["TVFLASH_DATA"] = tempfile.mkdtemp(prefix="tvflash_auth_")

from fastapi.testclient import TestClient  # noqa: E402

import app.main as m  # noqa: E402

from app.main import app  # noqa: E402


def main():
    with TestClient(app) as c:
        # 1) 同 IP 连续失败 5 次后触发限流
        for i in range(5):
            r = c.post("/api/login", json={"username": "admin", "password": "wrong"})
            assert r.status_code == 401, r.text
        r = c.post("/api/login", json={"username": "admin", "password": "wrong"})
        assert r.status_code == 429, r.text
        # 限流期间正确密码也被拒
        r = c.post("/api/login", json={"username": "admin", "password": "admin123"})
        assert r.status_code == 429, r.text

        # 2) 重置限流（白盒），正常登录
        m._LOGIN_FAILS.clear()
        r = c.post("/api/login", json={"username": "admin", "password": "admin123"})
        assert r.status_code == 200, r.text

        # 3) 改密：旧密码错误 → 401，不修改
        r = c.post("/api/password", json={"old_password": "bad", "new_password": "Safe-pass-2026-test"})
        assert r.status_code == 401, r.text

        # 4) 改密：新密码过短 → 400
        r = c.post("/api/password", json={"old_password": "admin123", "new_password": "123"})
        assert r.status_code == 400, r.text

        # 5) 改密成功 → 新密码可登录、旧密码失败
        r = c.post("/api/password", json={"old_password": "admin123", "new_password": "Safe-pass-2026-test"})
        assert r.status_code == 200, r.text
        c.post("/api/logout")
        r = c.post("/api/login", json={"username": "admin", "password": "Safe-pass-2026-test"})
        assert r.status_code == 200, r.text
        m._LOGIN_FAILS.clear()
        c.post("/api/logout")
        r = c.post("/api/login", json={"username": "admin", "password": "admin123"})
        assert r.status_code == 401, r.text

    print("AUTH OK")


if __name__ == "__main__":
    main()
