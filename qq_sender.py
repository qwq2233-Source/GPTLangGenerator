"""通过 SnowLuma 的 OneBot HTTP 接口选择账号并发送消息。

只依赖 Python 标准库。账号与 HTTP 节点从 SnowLuma 的配置目录读取：
    <snowluma_dir>/config/onebot_<uin>.json
支持当前的 networks.httpServers 结构，也兼容旧版 networks.http。
"""

from __future__ import annotations

import html
import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

DEFAULT_SNOWLUMA_DIR = Path(r"C:\SnowLuma")
DEFAULT_TIMEOUT = 15
MAX_TEXT_CHUNK = 1200

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class OneBotError(Exception):
    """与 SnowLuma OneBot 接口通信失败。"""


@dataclass(frozen=True)
class QQAccount:
    uin: str
    base_url: str
    token: str = ""
    nickname: str = ""

    @property
    def label(self) -> str:
        if self.nickname:
            return f"{self.nickname}（{self.uin}）"
        return self.uin


def snowluma_dir(configured=None) -> Path:
    """返回 SnowLuma 所在目录，优先使用设置，其次环境变量，最后默认路径。"""
    for value in (
        configured,
        os.environ.get("SNOWLUMA_DIR"),
        os.environ.get("SNOWLUMA_HOME"),
    ):
        if value and Path(value).is_dir():
            return Path(value)

    if DEFAULT_SNOWLUMA_DIR.is_dir():
        return DEFAULT_SNOWLUMA_DIR

    return Path(configured or DEFAULT_SNOWLUMA_DIR)


def _base_url(host, port, path="/") -> str:
    host = (host or "127.0.0.1").strip()
    if host in ("0.0.0.0", "::", "[::]"):
        host = "127.0.0.1"
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    path = path or "/"
    if not path.startswith("/"):
        path = "/" + path
    return f"http://{host}:{int(port)}{path}"


def _endpoint_from_config(data):
    """从一个 onebot_<uin>.json 中取出首个启用的 HTTP 节点，返回 (base_url, token)。"""
    networks = data.get("networks") or {}

    servers = networks.get("httpServers")
    if isinstance(servers, list):
        for server in servers:
            if not isinstance(server, dict) or server.get("enabled") is False:
                continue
            port = server.get("port")
            if port:
                return (
                    _base_url(server.get("host"), port, server.get("path", "/")),
                    str(server.get("accessToken") or ""),
                )

    # 旧版格式：networks.http
    legacy = networks.get("http")
    if isinstance(legacy, dict) and legacy.get("enabled", True) is not False:
        port = legacy.get("port")
        if port:
            return (
                _base_url(legacy.get("host"), port, legacy.get("path", "/")),
                str(legacy.get("accessToken") or ""),
            )

    return None


def discover_accounts(directory=None) -> list[QQAccount]:
    """扫描 SnowLuma 配置，返回配置了 HTTP 接口的 QQ 账号（尚未探测是否在线）。"""
    root = snowluma_dir(directory) / "config"
    accounts = []

    for path in sorted(root.glob("onebot_*.json")):
        match = re.fullmatch(r"onebot_(\d+)\.json", path.name)
        if not match:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        endpoint = _endpoint_from_config(data)
        if endpoint is None:
            continue
        accounts.append(QQAccount(uin=match.group(1), base_url=endpoint[0], token=endpoint[1]))

    return accounts


def call_action(account: QQAccount, action: str, params=None, timeout=DEFAULT_TIMEOUT):
    """调用一个 OneBot HTTP 动作并返回 data 字段。"""
    payload = json.dumps(
        {"action": action, "params": params or {}},
        ensure_ascii=False,
    ).encode("utf-8")

    headers = {"Content-Type": "application/json"}
    if account.token:
        headers["Authorization"] = f"Bearer {account.token}"

    request = urllib.request.Request(
        account.base_url,
        data=payload,
        headers=headers,
        method="POST",
    )

    try:
        with _OPENER.open(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            pass
        raise OneBotError(
            f"SnowLuma 接口返回 HTTP {e.code}" + (f"：{detail}" if detail else "")
        ) from e
    except urllib.error.URLError as e:
        reason = getattr(e, "reason", e)
        raise OneBotError(
            f"无法连接 SnowLuma OneBot 接口（{account.base_url}）：{reason}。"
            "请确认 SnowLuma 正在运行、该 QQ 已登录，并且已启用 OneBot HTTP。"
        ) from e
    except TimeoutError as e:
        raise OneBotError(f"SnowLuma 接口超时（{account.base_url}）。") from e
    except OSError as e:
        raise OneBotError(f"请求 SnowLuma 接口失败：{e}") from e

    try:
        data = json.loads(raw.decode("utf-8", "replace"))
    except ValueError as e:
        raise OneBotError("SnowLuma 接口返回的不是有效 JSON。") from e

    if not isinstance(data, dict):
        raise OneBotError("SnowLuma 接口返回格式不正确。")

    status = data.get("status")
    retcode = data.get("retcode")
    if status == "failed" or (retcode not in (None, 0)):
        message = data.get("message") or data.get("wording") or data.get("msg")
        raise OneBotError(
            f"OneBot 动作 {action} 失败"
            + (f"：{message}" if message else f"（retcode={retcode}）")
        )

    return data.get("data")


def get_login_info(account: QQAccount) -> dict:
    data = call_action(account, "get_login_info")
    return data if isinstance(data, dict) else {}


def get_group_list(account: QQAccount) -> list[dict]:
    data = call_action(account, "get_group_list")
    return data if isinstance(data, list) else []


def get_friend_list(account: QQAccount) -> list[dict]:
    data = call_action(account, "get_friend_list")
    return data if isinstance(data, list) else []


def split_text(text: str, limit: int = MAX_TEXT_CHUNK) -> list[str]:
    """按行切分超长文本，单段不超过 limit 个字符。"""
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return []
    if len(text) <= limit:
        return [text]

    chunks = []
    current = ""
    for line in text.split("\n"):
        while len(line) > limit:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(line[:limit])
            line = line[limit:]
        extra = len(line) + (1 if current else 0)
        if current and len(current) + extra > limit:
            chunks.append(current)
            current = line
        else:
            current = f"{current}\n{line}" if current else line
    if current:
        chunks.append(current)
    return chunks


def send_text(
    account: QQAccount,
    target_type: str,
    target_id,
    text: str,
    limit: int = MAX_TEXT_CHUNK,
) -> list:
    """发送纯文本消息，返回每个消息段的 message_id 列表。"""
    if target_type not in ("group", "friend"):
        raise OneBotError(f"不支持的聊天类型：{target_type}")

    chunks = split_text(text, limit)
    if not chunks:
        raise OneBotError("要发送的内容为空。")

    action = "send_group_msg" if target_type == "group" else "send_private_msg"
    id_key = "group_id" if target_type == "group" else "user_id"
    try:
        numeric_id = int(target_id)
    except (TypeError, ValueError) as e:
        raise OneBotError(f"聊天号码无效：{target_id}") from e

    message_ids = []
    for index, chunk in enumerate(chunks):
        data = call_action(
            account,
            action,
            {
                id_key: numeric_id,
                "message": [{"type": "text", "data": {"text": chunk}}],
            },
            timeout=30,
        )
        if isinstance(data, dict):
            message_ids.append(data.get("message_id"))
        else:
            message_ids.append(None)
        if index < len(chunks) - 1:
            time.sleep(0.25)

    return message_ids


def markdown_to_plain(text: str) -> str:
    """把模型输出的 Markdown 转成适合 QQ 直接显示的纯文本。"""
    if not text:
        return ""

    # 围栏代码块：只保留代码内容
    text = re.sub(
        r"```[^\n]*\n?(.*?)```",
        lambda m: m.group(1).strip(),
        text,
        flags=re.S,
    )
    # 图片与链接
    text = re.sub(
        r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+[\"'][^\"']*[\"'])?\)",
        lambda m: (m.group(1) or "图片") + "：" + m.group(2),
        text,
    )

    def replace_link(match):
        label, url = match.group(1), match.group(2)
        if label.strip() == url.strip():
            return url
        return f"{label}（{url}）"

    text = re.sub(
        r"\[([^\]]+)\]\(([^)\s]+)(?:\s+[\"'][^\"']*[\"'])?\)",
        replace_link,
        text,
    )

    output_lines = []
    for line in text.split("\n"):
        if re.fullmatch(r"\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*", line):
            continue
        if re.fullmatch(r"\s*([-*_])(\s*\1){2,}\s*", line):
            output_lines.append("———")
            continue
        line = re.sub(r"^\s{0,3}#{1,6}\s+", "", line)
        line = re.sub(r"^\s{0,3}>\s?", "", line)
        if line.strip().startswith("|") and line.strip().endswith("|"):
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            line = " ｜ ".join(cells)
        output_lines.append(line)
    text = "\n".join(output_lines)

    # 行内格式标记
    text = re.sub(r"\*\*\*(.+?)\*\*\*", r"\1", text, flags=re.S)
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text, flags=re.S)
    text = re.sub(r"__(.+?)__", r"\1", text, flags=re.S)
    text = re.sub(r"~~(.+?)~~", r"\1", text, flags=re.S)
    text = re.sub(r"(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)", r"\1", text, flags=re.S)
    text = re.sub(r"(?<!_)__(?!\s)(.+?)(?<!\s)__(?!_)", r"\1", text, flags=re.S)
    text = re.sub(r"`([^`\n]+)`", r"\1", text)
    text = re.sub(r"<[^>\n]+>", "", text)
    text = html.unescape(text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()
