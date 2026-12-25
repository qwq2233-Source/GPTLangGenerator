"""检测 SnowLuma 是否正在运行，并在未运行时自动启动它。

只依赖 Python 标准库和本项目的 qq_sender。
"""

from __future__ import annotations

import ipaddress
import json
import os
import shutil
import socket
import subprocess
import threading
import time
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlparse

import qq_sender

DEFAULT_WEBUI_PORT = 5099
DEFAULT_STARTUP_TIMEOUT = 25.0
LAUNCH_COOLDOWN = 15.0
WAIT_PROBE_TIMEOUT = 1.5
RUNNING_PROBE_TIMEOUT = 3.0
PORT_PROBE_TIMEOUT = 0.35


class SnowLumaStartError(Exception):
    """SnowLuma 无法自动启动。"""


_launch_lock = threading.Lock()
_last_launch_at = 0.0
_last_log_path = None


def _connect_host(host) -> str:
    value = str(host or "").strip().strip("[]").lower()
    if value in ("", "0.0.0.0", "::"):
        return "127.0.0.1"
    return value


def _is_local_host(host) -> bool:
    value = str(host or "").strip().strip("[]").lower()
    if value in ("", "localhost"):
        return True

    try:
        return ipaddress.ip_address(value).is_loopback
    except ValueError:
        return False


def is_port_open(host, port, timeout=PORT_PROBE_TIMEOUT) -> bool:
    try:
        port = int(port)
        if not (0 < port < 65536):
            return False
        with socket.create_connection((_connect_host(host), port), timeout=timeout):
            return True
    except (OSError, ValueError, TypeError):
        return False


def webui_address(directory) -> tuple[str, int]:
    """从 config/runtime.json 读取 WebUI 的地址与端口。"""
    host = "127.0.0.1"
    port = DEFAULT_WEBUI_PORT
    path = Path(directory) / "config" / "runtime.json"

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return host, port

    if not isinstance(data, dict):
        return host, port

    configured_host = data.get("webuiHost")
    if configured_host:
        host = _connect_host(configured_host)
    try:
        configured_port = int(data.get("webuiPort") or port)
        if 0 < configured_port < 65536:
            port = configured_port
    except (TypeError, ValueError):
        pass
    return host, port


def _endpoint_address(base_url):
    try:
        parsed = urlparse(str(base_url or ""))
    except ValueError:
        return None, None

    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None, None

    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError:
        return None, None
    return parsed.hostname, port


def is_snowluma_running(directory, accounts=()) -> bool:
    """WebUI 端口或任一 OneBot HTTP 端口已监听，就认为 SnowLuma 在运行。"""
    host, port = webui_address(directory)
    if is_port_open(host, port):
        return True

    for account in accounts:
        host, port = _endpoint_address(account.base_url)
        if host and port and is_port_open(host, port):
            return True
    return False


def _local_accounts(accounts):
    result = []
    for account in accounts:
        host, _ = _endpoint_address(account.base_url)
        if _is_local_host(host):
            result.append(account)
    return result


def find_node(directory):
    directory = Path(directory)
    for name in ("node.exe", "node"):
        candidate = directory / name
        if candidate.is_file():
            return str(candidate)
    return shutil.which("node")


def start_snowluma(directory) -> Path:
    """启动 SnowLuma 并返回本次控制台日志的路径。"""
    global _last_log_path

    directory = Path(directory)
    entry = directory / "index.mjs"
    if not entry.is_file():
        raise SnowLumaStartError(
            f"SnowLuma 目录中找不到 index.mjs：{directory}。请检查设置里的 SnowLuma 目录。"
        )

    node = find_node(directory)
    if not node:
        raise SnowLumaStartError(
            "找不到 Node.js：SnowLuma 目录下没有 node.exe，系统 PATH 中也没有 node。"
        )

    logs_dir = directory / "logs"
    try:
        logs_dir.mkdir(exist_ok=True)
    except OSError as e:
        raise SnowLumaStartError(f"无法创建 SnowLuma 日志目录：{e}") from e

    log_path = logs_dir / time.strftime("snowluma-console-%Y%m%d-%H%M%S.log")
    creationflags = 0
    if os.name == "nt":
        creationflags = (
            getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )

    try:
        with log_path.open("a", encoding="utf-8", errors="replace") as log:
            log.write(
                f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] "
                "由 GPTLangGenerator 自动启动 SnowLuma\\n"
            )
            log.flush()
            subprocess.Popen(
                [node, str(entry)],
                cwd=str(directory),
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                close_fds=True,
                creationflags=creationflags,
            )
    except OSError as e:
        raise SnowLumaStartError(f"启动 SnowLuma 失败：{e}") from e

    _last_log_path = log_path
    return log_path


def probe_accounts(accounts, timeout=qq_sender.DEFAULT_TIMEOUT):
    """逐个探测 OneBot 账号是否在线，返回 (在线账号, [(uin, 错误文案)])。"""
    online = []
    errors = []

    for account in accounts:
        try:
            info = qq_sender.get_login_info(account, timeout=timeout)
            nickname = str(info.get("nickname") or "").strip()
            online.append(replace(account, nickname=nickname))
        except Exception as e:
            errors.append((account.uin, str(e)))

    return online, errors


def ensure_online(
    directory,
    accounts,
    *,
    auto_start=True,
    on_status=None,
    timeout=DEFAULT_STARTUP_TIMEOUT,
):
    """探测账号；需要时自动启动 SnowLuma 并等待账号上线。

    返回 (在线账号列表, [(uin, 错误文案)], 启动日志路径或 None)。
    """
    global _last_launch_at

    report = on_status or (lambda text: None)

    if not accounts:
        return [], [
            (
                "snowluma",
                "未找到启用了 OneBot HTTP 的 QQ 账号配置，无法自动启动 SnowLuma。"
                "请检查 SnowLuma 的 config/onebot_<uin>.json。",
            )
        ], None

    directory = Path(directory)
    running = is_snowluma_running(directory, accounts)

    if running:
        online, errors = probe_accounts(accounts, timeout=RUNNING_PROBE_TIMEOUT)
        if online:
            return online, errors, None
        if auto_start:
            return online, [
                (
                    "snowluma",
                    "SnowLuma 已在运行，但 OneBot HTTP 接口仍不可用。"
                    "请确认 QQ 已登录，并且该账号已启用 OneBot HTTP。",
                )
            ] + errors, None
        return online, [("snowluma", "SnowLuma 已在运行，但当前没有在线的 QQ 账号。")] + errors, None

    if not auto_start:
        return [], [
            (
                "snowluma",
                "SnowLuma 未运行，且设置里关闭了「SnowLuma 未运行时自动启动」。",
            )
        ] + [
            (account.uin, f"无法连接 SnowLuma OneBot 接口（{account.base_url}）：未运行。")
            for account in accounts
        ], None

    if not _local_accounts(accounts):
        return [], [
            (
                "snowluma",
                "已配置的 OneBot 接口不是本机地址，无法通过本机 SnowLuma 目录自动启动。",
            )
        ] + [
            (account.uin, f"无法连接 SnowLuma OneBot 接口（{account.base_url}）：未运行。")
            for account in accounts
        ], None

    log_path = None
    with _launch_lock:
        # 另一轮刷新可能已经启动了 SnowLuma
        if not is_snowluma_running(directory, accounts):
            if time.monotonic() - _last_launch_at >= LAUNCH_COOLDOWN:
                report("SnowLuma 未运行，正在自动启动...")
                log_path = start_snowluma(directory)
                _last_launch_at = time.monotonic()
            else:
                log_path = _last_log_path

    online = []
    errors = []
    report("正在等待 SnowLuma 启动并登录 QQ...")
    deadline = time.monotonic() + max(0.0, float(timeout))

    while True:
        if time.monotonic() >= deadline:
            break
        time.sleep(0.6)
        online, errors = probe_accounts(accounts, timeout=WAIT_PROBE_TIMEOUT)
        if online:
            return online, errors, log_path

    hint = (
        f"SnowLuma 启动后 {int(timeout)} 秒内没有可用的 QQ 账号。"
        "请检查 QQ 是否登录，以及 SnowLuma 的 OneBot HTTP 配置"
    )
    if log_path:
        hint += f"；日志：{log_path}"
    else:
        hint += "。"

    return online, [("snowluma", hint)] + errors, log_path
