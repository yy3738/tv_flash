import ipaddress
import os
from pathlib import Path
from urllib.parse import urlsplit

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("TVFLASH_DATA", str(BASE_DIR / "data")))
DB_PATH = DATA_DIR / "tvflash.db"

ENV = (os.getenv("TVFLASH_ENV") or "production").lower()
IS_PRODUCTION = ENV != "development"
DEFAULT_ADMIN_PASSWORD = "admin123"
DEFAULT_SECRET = "dev-secret-change-me-please-1234567890"
SECRET_KEY = os.getenv("TVFLASH_SECRET", "" if IS_PRODUCTION else DEFAULT_SECRET)
ADMIN_USERNAME = os.getenv("TVFLASH_ADMIN", "admin")
ADMIN_PASSWORD = os.getenv("TVFLASH_PASSWORD", "" if IS_PRODUCTION else DEFAULT_ADMIN_PASSWORD)


def as_bool(value: str | None, default: bool) -> bool:
    return default if value is None else value.lower() in ("1", "true", "yes", "on")


def split_env(name: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in os.getenv(name, "").split(",") if part.strip())


SESSION_HTTPS_ONLY = as_bool(os.getenv("TVFLASH_COOKIE_SECURE"), IS_PRODUCTION)
SESSION_MAX_AGE = 12 * 60 * 60
TRUSTED_PROXY_IPS = split_env("TVFLASH_TRUSTED_PROXIES")
ALLOWED_ORIGINS = tuple(
    origin.rstrip("/") for origin in split_env("TVFLASH_ALLOWED_ORIGINS")
) or (
    () if IS_PRODUCTION else (
        "http://testserver",
        "https://testserver:16666",
        "http://127.0.0.1:8080",
        "http://localhost:8080",
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    )
)
# 过渡版：电视全部支持 Bearer 后删除此兼容分支。
ALLOW_LEGACY_TV_QUERY_TOKEN = True

WEB_DIST = Path(os.getenv("TVFLASH_WEB", str(BASE_DIR / "web_dist")))


def parse_proxy_networks(values: tuple[str, ...]) -> tuple:
    networks = []
    for value in values:
        try:
            networks.append(ipaddress.ip_network(value, strict=False))
        except ValueError:
            continue
    return tuple(networks)


def validate_production_config() -> None:
    if not IS_PRODUCTION:
        return
    if (
        len(SECRET_KEY.encode()) < 32
        or SECRET_KEY in (DEFAULT_SECRET, "change-me-to-a-long-random-string")
        or any(marker in SECRET_KEY.lower() for marker in ("change-me", "replace-with", "<"))
    ):
        raise RuntimeError("生产环境必须配置至少 32 字节的随机 TVFLASH_SECRET")
    from .auth import validate_password

    error = validate_password(ADMIN_PASSWORD, ADMIN_USERNAME)
    if error or any(marker in ADMIN_PASSWORD.lower() for marker in ("change-me", "replace-with", "<")):
        raise RuntimeError("生产环境初始化密码不合格：" + (error or "不能使用示例占位值"))
    if not SESSION_HTTPS_ONLY:
        raise RuntimeError("生产环境 TVFLASH_COOKIE_SECURE 必须为 true")
    if not ALLOWED_ORIGINS or any(not origin.startswith("https://") for origin in ALLOWED_ORIGINS):
        raise RuntimeError("生产环境必须配置 HTTPS TVFLASH_ALLOWED_ORIGINS")
    for origin in ALLOWED_ORIGINS:
        parsed = urlsplit(origin)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.path not in ("", "/")
            or parsed.query
            or parsed.fragment
            or parsed.username
        ):
            raise RuntimeError("TVFLASH_ALLOWED_ORIGINS 必须是 https://域名[:端口]，不含路径")
    if not TRUSTED_PROXY_IPS:
        raise RuntimeError("生产环境必须明确配置 TVFLASH_TRUSTED_PROXIES")
    if len(parse_proxy_networks(TRUSTED_PROXY_IPS)) != len(TRUSTED_PROXY_IPS):
        raise RuntimeError("TVFLASH_TRUSTED_PROXIES 必须是 IP 或网段，不能使用占位值")
