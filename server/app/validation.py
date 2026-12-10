"""JSON 帧大小和控制消息校验，所有客户端数据均不可信。"""

import json
import math

MAX_JSON_BYTES = 16 * 1024
MAX_SNAPSHOT_BYTES = 4 * 1024 * 1024
MAX_TEXT_LENGTH = 512
ALLOWED_SYSTEM_KEYS = frozenset(("back", "home", "vol_up", "vol_down"))
ALLOWED_COMMANDS = frozenset(("snapshot_request", "tap", "swipe", "system_key", "text"))
FORWARD_KEYS = {
    "tap": ("x", "y", "durationMs"),
    "swipe": ("x1", "y1", "x2", "y2", "durationMs"),
    "system_key": ("key",),
    "text": ("value", "enter"),
    "snapshot_request": ("reqId",),
}


def decode_json_message(text: str) -> dict:
    if len(text.encode("utf-8")) > MAX_JSON_BYTES:
        raise ValueError("消息超过 16 KiB")
    try:
        value = json.loads(text)
    except (json.JSONDecodeError, UnicodeError, RecursionError) as exc:
        raise ValueError("JSON 格式错误") from exc
    if not isinstance(value, dict):
        raise ValueError("消息必须是 JSON 对象")
    return value


def validate_identifier(value: object) -> str:
    if not isinstance(value, str) or not 1 <= len(value) <= 64:
        raise ValueError("ID 格式错误")
    return value


def validate_coordinate(message: dict, key: str) -> float:
    value = message.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("坐标必须是数字")
    value = float(value)
    if not math.isfinite(value) or not 0.0 <= value <= 1.0:
        raise ValueError("坐标必须在 0～1 之间")
    return value


def validate_control_message(message: dict) -> tuple[str, str, dict]:
    message_type = message.get("type")
    device_id = validate_identifier(message.get("deviceId"))
    forwarded: dict = {}
    if not isinstance(message_type, str):
        raise ValueError("不支持的指令")
    if message_type in ("open_session", "close_session"):
        return message_type, device_id, forwarded
    if message_type not in ALLOWED_COMMANDS:
        raise ValueError("不支持的指令")
    if message_type in ("tap", "swipe"):
        keys = ("x", "y") if message_type == "tap" else ("x1", "y1", "x2", "y2")
        for key in keys:
            forwarded[key] = validate_coordinate(message, key)
        duration = message.get("durationMs", 80 if message_type == "tap" else 200)
        if isinstance(duration, bool) or not isinstance(duration, (int, float)):
            raise ValueError("手势时长格式错误")
        if not math.isfinite(float(duration)) or not 30 <= duration <= 2000:
            raise ValueError("手势时长超出范围")
        forwarded["durationMs"] = int(duration)
    elif message_type == "system_key":
        key = message.get("key")
        if not isinstance(key, str) or key not in ALLOWED_SYSTEM_KEYS:
            raise ValueError("不支持的系统按键")
        forwarded["key"] = key
    elif message_type == "text":
        value = message.get("value")
        enter = message.get("enter", False)
        if not isinstance(value, str) or len(value) > MAX_TEXT_LENGTH:
            raise ValueError("输入文本长度不合法")
        if not isinstance(enter, bool):
            raise ValueError("enter 必须是布尔值")
        forwarded.update(value=value, enter=enter)
    elif "reqId" in message:
        forwarded["reqId"] = validate_identifier(message["reqId"])
    return message_type, device_id, forwarded


def validate_snapshot(data: bytes) -> None:
    if len(data) > MAX_SNAPSHOT_BYTES:
        raise ValueError("快照超过 4 MiB")
    if len(data) < 3 or data[0] != 0x01 or data[1] not in (0x01, 0x02):
        raise ValueError("快照帧格式错误")


def command_rate_limit_exceeded(timestamps: list[float], now: float, limit: int = 30) -> bool:
    timestamps[:] = [timestamp for timestamp in timestamps if now - timestamp < 1.0]
    if len(timestamps) >= limit:
        return True
    timestamps.append(now)
    return False
