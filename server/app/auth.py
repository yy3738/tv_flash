import hashlib
import secrets
import time
import uuid

import bcrypt

from .config import ADMIN_PASSWORD, ADMIN_USERNAME, DEFAULT_ADMIN_PASSWORD
from .db import db


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()


MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_BYTES = 72
COMMON_WEAK_PASSWORDS = frozenset((
    "password", "password123", "passwordpassword", "admin123",
    "123456789012", "qwertyqwerty", "administrator", "letmeinletmein",
))


def validate_password(password: str, username: str = "") -> str | None:
    if len(password) < MIN_PASSWORD_LENGTH:
        return "新密码至少 12 个字符"
    if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        return "密码的 UTF-8 长度不能超过 72 字节"
    normalized = password.casefold()
    if (
        normalized in COMMON_WEAK_PASSWORDS
        or "admin123" in normalized
        or (username and username.casefold() in normalized)
    ):
        return "不能使用默认账号名或常见弱密码"
    return None


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode(), hashed.encode())
    except ValueError:
        return False


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def ensure_admin():
    with db() as conn:
        row = conn.execute(
            "SELECT id FROM sys_account WHERE deleted=1 LIMIT 1"
        ).fetchone()
        if row is not None:
            return
        now = int(time.time() * 1000)
        conn.execute(
            "INSERT INTO sys_account "
            "(id, username, password_hash, version, force_change, deleted, create_time, update_time) "
            "VALUES (?, ?, ?, 0, ?, 1, ?, ?)",
            (
                uuid.uuid4().hex,
                ADMIN_USERNAME,
                hash_password(ADMIN_PASSWORD),
                int(ADMIN_PASSWORD == DEFAULT_ADMIN_PASSWORD),
                now,
                now,
            ),
        )
