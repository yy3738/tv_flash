"""安全边界测试，默认使用临时 SQLite 和 development 配置。

运行：PYTHONPATH=server python -m unittest server.test_security -v
"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

os.environ["TVFLASH_ENV"] = "development"
os.environ["TVFLASH_DATA"] = tempfile.mkdtemp(prefix="tvflash_security_")

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import app.main as m
from app.auth import ensure_admin
from app.db import db

PASSWORD = "Safe-pass-2026-test"
ORIGIN = "http://testserver"


class SecurityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(m.app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)

    def setUp(self):
        m._LOGIN_FAILS.clear()
        m.hub.tv.clear()
        m.hub.subs.clear()
        m.hub.web.clear()
        with db() as conn:
            for table in ("biz_device", "biz_session", "sys_account"):
                conn.execute(f"DELETE FROM {table}")
        ensure_admin()

    def login(self, password="admin123"):
        return self.client.post(
            "/api/login", json={"username": "admin", "password": password}
        )

    def activate(self):
        response = self.login()
        self.assertEqual(response.status_code, 200, response.text)
        response = self.client.post(
            "/api/password",
            json={"old_password": "admin123", "new_password": PASSWORD},
        )
        self.assertEqual(response.status_code, 200, response.text)

    def create_device(self):
        response = self.client.post("/api/devices", json={"name": "客厅电视"})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def web_socket(self):
        return self.client.websocket_connect("/ws/web", headers={"Origin": ORIGIN})

    def test_force_password_change_and_session_version(self):
        response = self.login()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["must_change_password"])
        response = self.client.get("/api/devices")
        self.assertEqual(response.status_code, 403, response.text)
        other_client = TestClient(m.app)
        response = other_client.post(
            "/api/login", json={"username": "admin", "password": "admin123"}
        )
        self.assertEqual(response.status_code, 200, response.text)
        weak_passwords = ["123", "adminadminadmin", "passwordpassword", "密" * 25]
        for password in weak_passwords:
            response = self.client.post(
                "/api/password",
                json={"old_password": "admin123", "new_password": password},
            )
            self.assertEqual(response.status_code, 400, password)
        self.activate()
        self.assertEqual(other_client.get("/api/devices").status_code, 401)
        self.login(PASSWORD)
        self.assertEqual(self.login(PASSWORD).json()["must_change_password"], False)
        self.assertEqual(self.login("admin123").status_code, 401)
        other_client.close()

    def test_production_cookie_and_login_rate_limit(self):
        secure_client = TestClient(m.app, base_url="https://testserver:16666")
        response = secure_client.post(
            "/api/login", json={"username": "admin", "password": "admin123"}
        )
        cookie = response.headers["set-cookie"].lower()
        self.assertIn("secure", cookie)
        self.assertIn("httponly", cookie)
        self.assertIn("samesite=lax", cookie)
        secure_client.close()
        for _ in range(5):
            response = self.client.post(
                "/api/login",
                json={"username": "admin", "password": "wrong"},
                headers={"X-Forwarded-For": "2001:db8::10"},
            )
            self.assertEqual(response.status_code, 401, response.text)
        response = self.client.post(
            "/api/login",
            json={"username": "admin", "password": "wrong"},
            headers={"X-Forwarded-For": "2001:db8::10"},
        )
        self.assertEqual(response.status_code, 429, response.text)

    def test_bearer_precedes_query_and_reset_revokes_old_token(self):
        self.activate()
        device = self.create_device()
        with self.client.websocket_connect(
            "/ws/tv",
            headers={"Authorization": "Bearer " + device["token"]},
        ):
            response = self.client.post("/api/devices/" + device["deviceId"] + "/token")
            self.assertEqual(response.status_code, 200, response.text)
            new_token = response.json()["token"]
            self.assertNotEqual(device["token"], new_token)
        self.assertEqual(device["deviceId"] not in m.hub.tv, True)
        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect(
                "/ws/tv",
                headers={"Authorization": "Bearer " + device["token"]},
            ):
                pass
        with self.client.websocket_connect(
            "/ws/tv",
            headers={"Authorization": "Bearer " + new_token},
        ):
            pass
        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect(
                "/ws/tv?token=" + new_token,
                headers={"Authorization": "Bearer bad-token"},
            ):
                pass
        with self.client.websocket_connect("/ws/tv?token=" + new_token):
            pass

    def test_web_origin_and_device_ownership(self):
        self.activate()
        device = self.create_device()
        with self.client.websocket_connect("/ws/web") as ws:
            with self.assertRaises(WebSocketDisconnect) as missing:
                ws.receive_json()
        self.assertEqual(missing.exception.code, 4403)
        with db() as conn:
            foreign_device = "f" * 32
            conn.execute(
                "INSERT INTO biz_device "
                "(id, account_id, name, token_hash, deleted) VALUES (?, ?, ?, ?, 1)",
                (foreign_device, "another-account", "他人电视", "foreign-token"),
            )
        for path, method in (
            ("/api/devices/" + foreign_device + "/kick", "post"),
            ("/api/devices/" + foreign_device + "/token", "post"),
            ("/api/devices/" + foreign_device, "delete"),
        ):
            response = getattr(self.client, method)(path)
            self.assertEqual(response.status_code, 404, response.text)
        with self.web_socket() as ws:
            ws.send_json({"type": "open_session", "deviceId": foreign_device})
            response = ws.receive_json()
            self.assertEqual(response["type"], "error")
            self.assertEqual(self.client.get("/api/devices").json()["devices"][0]["id"], device["deviceId"])

    def test_message_boundaries_do_not_reach_tv(self):
        self.activate()
        device = self.create_device()
        invalid_messages = [
            '{"type":"tap","deviceId":"' + device["deviceId"] + '","x":NaN,"y":0.5}',
            '{"type":"swipe","deviceId":"' + device["deviceId"] + '","x1":0,"y1":0,"x2":2,"y2":1}',
            '{"type":"tap","deviceId":"' + device["deviceId"] + '","x":0.5,"y":0.5,"durationMs":9000}',
            '{"type":"system_key","deviceId":"' + device["deviceId"] + '","key":"power"}',
            '{"type":[],"deviceId":"' + device["deviceId"] + '"}',
            '{"type":"system_key","deviceId":"' + device["deviceId"] + '","key":{}}',
            '{"type":"text","deviceId":"' + device["deviceId"] + '","value":"' + "x" * 513 + '"}',
            "x" * (16 * 1024 + 1),
        ]
        for message in invalid_messages:
            with self.subTest(message=message[:80]):
                from app.validation import decode_json_message, validate_control_message

                with self.assertRaises(ValueError):
                    validate_control_message(decode_json_message(message))
        self.assertNotIn(device["deviceId"], m.hub.subs)
    def test_password_policy_and_frame_limits(self):
        from app.auth import validate_password
        from app.validation import command_rate_limit_exceeded, validate_snapshot

        self.assertIsNone(validate_password(PASSWORD, "admin"))
        self.assertIsNone(validate_password("a" * 72, "admin"))
        self.assertIsNotNone(validate_password("a" * 73, "admin"))
        self.assertIsNotNone(validate_password("密" * 25, "admin"))
        self.assertIsNotNone(validate_password("short", "admin"))
        validate_snapshot(b"\x01\x02\x00")
        with self.assertRaises(ValueError):
            validate_snapshot(b"not-a-snapshot")
        with self.assertRaises(ValueError):
            validate_snapshot(b"\x01\x02" + b"x" * (4 * 1024 * 1024))
        timestamps = []
        for index in range(30):
            self.assertFalse(command_rate_limit_exceeded(timestamps, 1.0 + index * 0.001))
        self.assertTrue(command_rate_limit_exceeded(timestamps, 1.031))

    def test_forwarded_header_cannot_override_uvicorn_client_ip(self):
        request = type("Request", (), {})()
        request.client = type("Client", (), {"host": "2001:db8::20"})()
        request.headers = {"x-forwarded-for": "2001:db8::1234"}
        self.assertEqual(m._client_ip(request), "2001:db8::20")
        self.assertEqual(
            m._rate_limit_key("2001:db8::1234"),
            m._rate_limit_key("2001:db8::9876"),
        )

    def test_production_config_rejects_missing_security_settings(self):
        server_dir = Path(__file__).resolve().parent
        base_env = {
            **os.environ,
            "PYTHONPATH": str(server_dir),
            "TVFLASH_ENV": "production",
            "TVFLASH_SECRET": "x" * 40,
            "TVFLASH_PASSWORD": PASSWORD,
            "TVFLASH_ALLOWED_ORIGINS": "https://tv.example.com:16666",
            "TVFLASH_TRUSTED_PROXIES": "172.18.0.0/16,fd00::/64",
            "TVFLASH_COOKIE_SECURE": "true",
        }
        command = [
            sys.executable,
            "-I",
            "-c",
            f"import sys; sys.path.insert(0, {str(server_dir)!r}); "
            "import app.main; app.main.validate_production_config()",
        ]
        result = subprocess.run(command, env=base_env, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
        invalid_values = [
            ("TVFLASH_SECRET", ""),
            ("TVFLASH_SECRET", "short"),
            ("TVFLASH_PASSWORD", "admin123"),
            ("TVFLASH_ALLOWED_ORIGINS", "http://tv.example.com:16666"),
            ("TVFLASH_TRUSTED_PROXIES", ""),
            ("TVFLASH_COOKIE_SECURE", "false"),
        ]
        for name, value in invalid_values:
            with self.subTest(name=name, value=value):
                result = subprocess.run(
                    command,
                    env={**base_env, name: value},
                    capture_output=True,
                    timeout=15,
                )
                self.assertNotEqual(result.returncode, 0)
        for name in ("TVFLASH_ENV", "TVFLASH_SECRET"):
            with self.subTest(missing=name):
                env = {**base_env, "TVFLASH_ENV": "", "TVFLASH_SECRET": ""}
                result = subprocess.run(command, env=env, capture_output=True, timeout=15)
                self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
