
from openai import OpenAI
import snowluma_launcher
from prompt_manager import PromptFileError
import prompt_manager
from config import load_config, save_config
from qq_sender import (
    discover_accounts,
    get_friend_list,
    get_group_list,
    markdown_to_plain,
    send_text,
    snowluma_dir,
)
from tkinterweb import HtmlFrame
from tkinter import BooleanVar, messagebox
from queue import Queue, Empty
import customtkinter as ctk
import markdown
import threading
import nh3
import os
import re
import sys
import ipaddress
from urllib.parse import urlparse

# 初始化配置
config = load_config()
result_queue = Queue()
send_queue = Queue()
accounts_queue = Queue()
targets_queue = Queue()
last_reply = ""
generating = False
pending_target = None

# 提示词选择状态
prompt_files = {}
prompt_combo = None
mode_switch = None
button = None

# QQ 选择状态
accounts = []
account_by_label = {}
selected_account = None
selected_target = None
targets_by_type = {"group": [], "friend": []}
targets_loaded = False
accounts_request_id = 0
targets_request_id = 0

# 模式对应的界面文案；提示词正文从 prompts 文件夹中选中的 md 文件读取
MODES = {
    "回复模式": {
        "placeholder": "请输入对方的消息",
        "button": "生成并发送"
    },
    "翻译模式": {
        "placeholder": "请输入要翻译成龙语的一段话",
        "button": "翻译并发送"
    }
}


# 设置里的 API Key 留空时，依次读取这些环境变量
API_KEY_ENV_VARS = ("GPTLANG_API_KEY", "DEEPSEEK_API_KEY", "OPENAI_API_KEY")


ENV_NAME_PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


# API Key 来源：二选一
KEY_SOURCES = {"direct": "直接输入", "env": "环境变量"}


def is_loopback_host(hostname):
    if not hostname:
        return False

    host = hostname.strip().lower().strip("[]")
    if host == "localhost":
        return True

    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def validate_api_base_url(url):
    """校验 API Base URL，返回错误信息或 None。"""
    value = str(url or "").strip()

    try:
        parsed = urlparse(value)
    except ValueError:
        return "请输入有效的 API Base URL。"

    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return "请输入有效的 API Base URL（例如 https://api.deepseek.com/v1）。"

    if parsed.username or parsed.password:
        return "API Base URL 不能包含用户名或密码。"

    if parsed.scheme == "http" and not is_loopback_host(parsed.hostname):
        return (
            "API Base URL 必须使用 HTTPS；"
            "只有本机回环地址（127.0.0.1 / localhost / ::1）允许使用 HTTP。"
        )

    return None


def key_source(settings):
    """返回 "direct" 或 "env"。旧配置没有该字段时，按是否填写过 Key 推断。"""
    source = settings.get("api_key_source")

    if source in KEY_SOURCES:
        return source

    return "direct" if (settings.get("api_key") or "").strip() else "env"


def resolve_api_key(settings):
    """返回 (api_key, 来源)，来源为 "设置"、环境变量名或 None。

    直接输入与环境变量二选一，互不回退：
    - 直接输入：只使用设置里填写的 Key。
    - 环境变量：填写了变量名就只读该变量；没填则依次读取默认变量。
    """
    if key_source(settings) == "direct":
        key = (settings.get("api_key") or "").strip()
        return (key, "设置") if key else ("", None)

    custom = (settings.get("api_key_env") or "").strip()

    if custom:
        value = os.environ.get(custom, "").strip()
        return (value, custom) if value else ("", None)

    for name in API_KEY_ENV_VARS:
        value = os.environ.get(name, "").strip()

        if value:
            return value, name

    return "", None


def current_mode():
    mode = config.get("mode", "翻译模式")
    return mode if mode in MODES else "翻译模式"


def selected_prompt_supports_modes():
    label = current_prompt_label()
    return bool(label) and prompt_manager.prompt_supports_modes(label, prompt_files)


def refresh_prompt_files():
    """重新扫描提示词文件并恢复上次选择。"""
    global prompt_files

    prompt_files = prompt_manager.scan_prompt_files()
    labels = list(prompt_files.keys())
    saved = str(config.get("prompt_file", ""))
    choice = prompt_manager.choose_saved_prompt(saved, prompt_files)

    if prompt_combo is not None:
        prompt_combo.configure(values=labels, state="readonly")
        prompt_combo.set(choice)

    if choice != saved:
        save_ui_config(prompt_file=choice)

    if button is not None:
        apply_mode_text()

    return prompt_files


def current_prompt_label():
    if prompt_combo is None:
        return ""

    label = prompt_combo.get()
    return label if label in prompt_files else ""


def current_button_text():
    if not selected_prompt_supports_modes():
        return "生成并发送"

    return MODES[current_mode()]["button"]


def on_prompt_selected(choice):
    if generating:
        return

    if choice in prompt_files:
        save_ui_config(prompt_file=choice)

    apply_mode_text()


def open_prompts_folder():
    try:
        prompt_manager.open_prompts_folder()
    except OSError as e:
        messagebox.showerror(
            "打开失败",
            str(e)
        )


def resolve_generation_prompt():
    """读取当前选中的提示词文件，返回 (system_prompt, 是否整篇自定义提示词)。"""
    label = current_prompt_label()

    if not label:
        raise PromptFileError(
            "prompts 文件夹里没有可用的提示词文件"
            "（readme.md 不会被识别），"
            "请放入一个 .md 提示词文件后点「刷新」。"
        )

    return prompt_manager.load_selected_prompt(
        label,
        prompt_files,
        current_mode()
    )


# 生成龙语
def generate(send=True):
    global generating, pending_target

    # 回车和按钮都经过这里，生成过程中需要拦截，避免重复请求
    if generating:
        return

    user_input = entry.get("1.0", "end").strip()

    if not user_input:
        return

    try:
        system_prompt, custom_prompt = resolve_generation_prompt()
    except PromptFileError as e:
        messagebox.showwarning("提示", str(e))
        refresh_prompt_files()
        return

    target = None
    if send:
        if selected_account is None or selected_target is None:
            messagebox.showwarning(
                "提示",
                "请先在上方选择 QQ 账号和要发送的聊天；"
                "如果只想生成不发送，请按 Ctrl+Enter。"
            )
            return
        target = dict(selected_target)
        target["account"] = selected_account

    if not resolve_api_key(config)[0]:
        messagebox.showwarning(
            "提示",
            "请先在设置中填写 API Key。"
            if key_source(config) == "direct" else
            "未检测到环境变量 "
            + (config.get("api_key_env") or " / ".join(API_KEY_ENV_VARS))
            + "，请检查设置或重新打开终端后再运行。"
        )
        return

    generating = True
    pending_target = target

    set_qq_controls_enabled(False)

    button.configure(
        state="disabled",
        text="正在生成..."
    )

    copy_button.configure(state="disabled")

    settings = config.copy()
    settings["mode"] = current_mode()
    settings["system_prompt"] = system_prompt
    settings["custom_prompt"] = custom_prompt

    threading.Thread(
        target=request_api,
        args=(user_input, settings),
        daemon=True
    ).start()

    app.after(100, check_result)


def finish_generation():
    """生成与发送流程结束（无论成功失败），恢复界面状态。"""
    global generating, pending_target

    generating = False
    pending_target = None

    button.configure(
        state="normal",
        text=current_button_text()
    )

    copy_button.configure(
        state="normal" if last_reply else "disabled"
    )

    set_qq_controls_enabled(True)


# 后台 API 请求
def request_api(user_input, settings):
    mode = settings.get("mode", "回复模式")
    max_tokens = settings.get("max_tokens", 500)
    custom_prompt = bool(settings.get("custom_prompt"))
    system_prompt = settings.get("system_prompt") or ""

    if not system_prompt:
        result_queue.put((
            False,
            "未找到可用的提示词，请检查 prompts 文件夹中的提示词文件。"
        ))
        return

    base_url = str(settings.get("api_base_url") or "").strip()
    url_error = validate_api_base_url(base_url)
    if url_error:
        result_queue.put((False, url_error))
        return

    if custom_prompt:
        # 自定义提示词的输出长度可能和翻译模式一样长
        max_tokens = max(max_tokens, min(4000, len(user_input) * 6 + 300))

    # 龙语会把原文膨胀好几倍，翻译长文时放宽输出上限
    elif mode == "翻译模式":
        max_tokens = max(max_tokens, min(4000, len(user_input) * 6 + 300))

        # 用标记包住原文，避免模型把原文当成在跟它说话而去回复
        user_input = (
            "请把 <原文> 标签内的文字以原作者的口吻改写成龙语，"
            "不要回复或评论它：\n"
            f"<原文>\n{user_input}\n</原文>"
        )

    try:
        with OpenAI(
            api_key=resolve_api_key(settings)[0],
            base_url=base_url,
            timeout=60.0
        ) as client:

            response = client.chat.completions.create(
                model=settings["model"],
                messages=[
                    {
                        "role": "system",
                        "content": system_prompt
                    },
                    {
                        "role": "user",
                        "content": user_input
                    }
                ],
                temperature=settings.get("temperature", 0.7),
                max_tokens=max_tokens
            )

            reply = response.choices[0].message.content

            result_queue.put((
                True,
                reply or "模型未返回内容"
            ))

    except Exception as e:
        result_queue.put((False, str(e)))


# 主线程检查生成结果
def check_result():
    try:
        success, reply = result_queue.get_nowait()

    except Empty:
        app.after(100, check_result)
        return

    target = pending_target

    if success:
        try:
            render_markdown(reply)
        except Exception as e:
            messagebox.showerror(
                "渲染失败",
                str(e)
            )
            finish_generation()
            return

        if target is not None:
            button.configure(text="正在发送...")
            set_qq_status(
                f"正在发送到「{target['name']}」...",
                "#E6A23C"
            )
            threading.Thread(
                target=send_worker,
                args=(reply, target),
                daemon=True
            ).start()
            app.after(100, check_send_result)
            return
    else:
        messagebox.showerror(
            "生成失败",
            reply
        )

    finish_generation()


# 后台发送到 QQ
def send_worker(reply, target):
    try:
        plain = markdown_to_plain(reply)
        if not plain:
            raise ValueError("生成结果为空，未发送。")
        message_ids = send_text(
            target["account"],
            target["type"],
            target["id"],
            plain
        )
        send_queue.put((True, target, message_ids))
    except Exception as e:
        send_queue.put((False, target, str(e)))


# 主线程检查发送结果
def check_send_result():
    try:
        success, target, payload = send_queue.get_nowait()
    except Empty:
        app.after(100, check_send_result)
        return

    if success:
        count = len(payload)
        suffix = f"（分 {count} 条发送）" if count > 1 else ""
        set_qq_status(
            f"已发送到「{target['name']}」{suffix}",
            "#3A9D5D"
        )
    else:
        set_qq_status(
            f"发送失败：{payload}",
            "#D9534F"
        )
        messagebox.showerror(
            "发送失败",
            str(payload)
        )

    finish_generation()


# Markdown 渲染
def render_markdown(text):
    global last_reply

    html = markdown.markdown(
        text,
        extensions=[
            "tables",
            "fenced_code",
            "nl2br"
        ]
    )

    # 仅允许常用 Markdown 对应的 HTML 标签
    html = nh3.clean(
        html,
        tags={
            "p", "br", "strong", "b",
            "em", "i", "del", "s",
            "h1", "h2", "h3",
            "h4", "h5", "h6",
            "ul", "ol", "li",
            "blockquote", "hr",
            "pre", "code",
            "table", "thead", "tbody",
            "tr", "th", "td"
        },
        attributes={}
    )

    # 适配深浅色主题
    dark = ctk.get_appearance_mode() == "Dark"

    bg = "#242424" if dark else "#FFFFFF"
    fg = "#ECECEC" if dark else "#202020"
    code_bg = "#363636" if dark else "#F0F0F0"
    border = "#505050" if dark else "#CCCCCC"

    output.load_html(f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="UTF-8">
            <style>
                html, body {{
                    background-color: {bg};
                    color: {fg};
                    font-family: "Microsoft YaHei";
                    font-size: 14px;
                    line-height: 1.7;
                }}

                body {{
                    margin: 16px;
                }}

                p {{
                    margin-top: 8px;
                    margin-bottom: 12px;
                }}

                h1 {{
                    font-size: 24px;
                }}

                h2 {{
                    font-size: 20px;
                }}

                h3 {{
                    font-size: 17px;
                }}

                code {{
                    background-color: {code_bg};
                    font-family: Consolas;
                    padding: 3px;
                }}

                pre {{
                    background-color: {code_bg};
                    padding: 12px;
                    white-space: pre-wrap;
                }}

                blockquote {{
                    border-left: 3px solid {border};
                    margin-left: 0;
                    padding-left: 12px;
                }}

                table {{
                    border-collapse: collapse;
                    width: 100%;
                }}

                th, td {{
                    border: 1px solid {border};
                    padding: 8px;
                }}

                th {{
                    background-color: {code_bg};
                }}

                hr {{
                    border: 0;
                    border-top: 1px solid {border};
                }}
            </style>
        </head>

        <body>
            {html}
        </body>
        </html>
    """)

    last_reply = text


# 设置窗口
def open_settings():
    window = ctk.CTkToplevel(app)
    window.title("设置")
    window.geometry("450x580")
    window.resizable(False, False)

    window.transient(app)
    window.grab_set()

    # API Base URL
    ctk.CTkLabel(
        window,
        text="API Base URL"
    ).pack(pady=(15, 0))

    url_entry = ctk.CTkEntry(
        window,
        width=380
    )
    url_entry.insert(0, config["api_base_url"])
    url_entry.pack(pady=5)

    # API Key 来源选择器：直接输入 / 环境变量，二选一
    ctk.CTkLabel(
        window,
        text="API Key 来源"
    ).pack(pady=(10, 0))

    source_names = list(KEY_SOURCES.values())
    source_switch = ctk.CTkSegmentedButton(
        window,
        values=source_names
    )
    source_switch.set(KEY_SOURCES[key_source(config)])
    source_switch.pack(pady=5)

    # 两种来源各自的输入区，同一时间只显示一个
    input_area = ctk.CTkFrame(window, fg_color="transparent")
    input_area.pack()

    key_entry = ctk.CTkEntry(
        input_area,
        width=380,
        show="*",
        placeholder_text="请输入 API Key"
    )
    key_entry.insert(0, config["api_key"])

    env_entry = ctk.CTkEntry(
        input_area,
        width=380,
        placeholder_text="变量名，例如 MY_API_KEY；留空则读取 "
        + " / ".join(API_KEY_ENV_VARS)
    )
    env_entry.insert(0, config.get("api_key_env", ""))

    # 实时提示 API Key 的实际来源（只显示变量名，不显示密钥本身）
    status_label = ctk.CTkLabel(
        window,
        text="",
        font=("Microsoft YaHei", 12),
        wraplength=380
    )
    status_label.pack()

    def selected_source():
        name = source_switch.get()
        return "env" if name == KEY_SOURCES["env"] else "direct"

    def update_status(event=None):
        if selected_source() == "direct":
            if key_entry.get().strip():
                text, color = (
                    "将使用上方填写的 API Key（明文保存在 config.json）",
                    "#E6A23C"
                )
            else:
                text, color = "请填写 API Key", "#D9534F"

        else:
            env_name = env_entry.get().strip()

            if env_name and not ENV_NAME_PATTERN.fullmatch(env_name):
                text, color = "变量名只能包含字母、数字和下划线，且不能以数字开头", "#D9534F"

            else:
                _, source = resolve_api_key(
                    {"api_key_source": "env", "api_key_env": env_name}
                )

                if source:
                    text, color = f"将使用环境变量 {source}（已检测到）", "#3A9D5D"
                elif env_name:
                    text, color = f"未检测到环境变量 {env_name}", "#D9534F"
                else:
                    text, color = (
                        "未检测到 " + " / ".join(API_KEY_ENV_VARS),
                        "#D9534F"
                    )

        status_label.configure(text=text, text_color=color)

    def show_source(_=None):
        key_entry.pack_forget()
        env_entry.pack_forget()

        if selected_source() == "direct":
            key_entry.pack(pady=5)
        else:
            env_entry.pack(pady=5)

        update_status()

    source_switch.configure(command=show_source)
    key_entry.bind("<KeyRelease>", update_status)
    env_entry.bind("<KeyRelease>", update_status)
    show_source()

    # 模型名称
    ctk.CTkLabel(
        window,
        text="Model"
    ).pack(pady=(10, 0))

    model_entry = ctk.CTkEntry(
        window,
        width=380
    )
    model_entry.insert(0, config["model"])
    model_entry.pack(pady=5)

    # SnowLuma 目录
    ctk.CTkLabel(
        window,
        text="SnowLuma 目录（用于读取 QQ 账号和 OneBot HTTP 端口）"
    ).pack(pady=(10, 0))

    snowluma_entry = ctk.CTkEntry(
        window,
        width=380,
        placeholder_text="留空则自动查找，例如 C:\\SnowLuma"
    )
    snowluma_entry.insert(0, config.get("snowluma_dir", ""))
    snowluma_entry.pack(pady=5)

    snowluma_auto_start_var = BooleanVar(
        value=bool(config.get("snowluma_auto_start", True))
    )
    ctk.CTkCheckBox(
        window,
        text="SnowLuma 未运行时自动启动",
        variable=snowluma_auto_start_var,
    ).pack(pady=(4, 0))

    # 保存配置
    def save():
        new_config = config.copy()

        new_config["api_base_url"] = url_entry.get().strip()
        new_config["model"] = model_entry.get().strip()
        new_config["api_key_source"] = selected_source()
        new_config["snowluma_dir"] = snowluma_entry.get().strip()
        new_config["snowluma_auto_start"] = bool(snowluma_auto_start_var.get())

        if new_config["api_key_source"] == "direct":
            new_config["api_key"] = key_entry.get().strip()
        else:
            # 改用环境变量时清掉明文 Key，不再留在 config.json 里
            new_config["api_key"] = ""
            new_config["api_key_env"] = env_entry.get().strip()

        if new_config["api_key_source"] == "env" and new_config["api_key_env"] and not ENV_NAME_PATTERN.fullmatch(
            new_config["api_key_env"]
        ):
            messagebox.showwarning(
                "提示",
                "环境变量名只能包含字母、数字和下划线，且不能以数字开头。",
                parent=window
            )
            return

        if not resolve_api_key(new_config)[0] and not messagebox.askyesno(
            "提示",
            (
                "尚未填写 API Key。\n仍然保存吗？"
                if new_config["api_key_source"] == "direct" else
                "未检测到对应的环境变量。\n仍然保存吗？"
            ),
            parent=window
        ):
            return

        url_error = validate_api_base_url(new_config["api_base_url"])
        if url_error:
            messagebox.showwarning(
                "安全提示",
                url_error,
                parent=window
            )
            return

        if not new_config["model"]:
            messagebox.showwarning(
                "提示",
                "模型名称不能为空。",
                parent=window
            )
            return

        if new_config["api_key_source"] == "direct" and new_config["api_key"]:
            if new_config["api_key"] != config.get("api_key", ""):
                if not messagebox.askyesno(
                    "安全提示",
                    "API Key 将以明文保存在 config.json 中。\n"
                    "请不要把该文件分享或提交到公开仓库；"
                    "需要更安全的方式时，请改用环境变量。\n\n仍然保存吗？",
                    parent=window
                ):
                    return

        try:
            snowluma_changed = (
                new_config["snowluma_dir"]
                != str(config.get("snowluma_dir", ""))
                or new_config["snowluma_auto_start"]
                != bool(config.get("snowluma_auto_start", True))
            )
            save_config(new_config)
            config.update(new_config)
            window.destroy()

            if snowluma_changed:
                refresh_accounts()

        except Exception as e:
            messagebox.showerror(
                "保存失败",
                str(e),
                parent=window
            )

    ctk.CTkButton(
        window,
        text="保存设置",
        command=save
    ).pack(pady=20)


def save_ui_config(**values):
    config.update(values)

    try:
        save_config(config)
        return True

    except Exception as e:
        print(f"保存配置失败：{e}", file=sys.stderr)
        messagebox.showerror(
            "配置保存失败",
            "配置未能写入磁盘，本次修改只在当前运行中有效。\n"
            + str(e)
        )
        return False


def set_qq_status(text, color="gray"):
    qq_status_label.configure(text=text, text_color=color)


def current_target_type():
    return "friend" if target_type_switch.get() == "好友" else "group"


def set_qq_controls_enabled(enabled):
    if enabled:
        refresh_button.configure(state="normal")
        account_combo.configure(
            state="readonly" if accounts else "disabled"
        )
        target_type_switch.configure(
            state="normal" if targets_loaded else "disabled"
        )
        current_items = targets_by_type.get(current_target_type(), [])
        target_combo.configure(
            state="readonly" if current_items else "disabled"
        )
    else:
        refresh_button.configure(state="disabled")
        account_combo.configure(state="disabled")
        target_type_switch.configure(state="disabled")
        target_combo.configure(state="disabled")


def discover_worker(request_id, directory, auto_start):
    try:
        raw_accounts = discover_accounts(directory)
        online, errors, _ = snowluma_launcher.ensure_online(
            directory,
            raw_accounts,
            auto_start=auto_start,
            on_status=lambda text: accounts_queue.put(
                (request_id, "status", text)
            ),
        )

        accounts_queue.put((request_id, "ok", online, errors))

    except snowluma_launcher.SnowLumaStartError as e:
        accounts_queue.put((request_id, "error", str(e)))

    except Exception as e:
        accounts_queue.put(
            (request_id, "error", f"读取 SnowLuma 账号失败：{e}")
        )


def check_accounts_result(request_id):
    if request_id != accounts_request_id:
        return

    try:
        item = accounts_queue.get_nowait()

    except Empty:
        app.after(100, lambda: check_accounts_result(request_id))
        return

    if item[0] != request_id:
        app.after(50, lambda: check_accounts_result(request_id))
        return

    if item[1] == "status":
        set_qq_status(item[2])
        app.after(100, lambda: check_accounts_result(request_id))
        return

    if item[1] == "error":
        refresh_button.configure(state="normal")
        set_qq_status(item[2], "#D9534F")
        return

    _, _, online, errors = item
    apply_accounts(online, errors)


def refresh_accounts():
    global accounts, account_by_label, selected_account, selected_target
    global targets_by_type, targets_loaded
    global accounts_request_id, targets_request_id

    if generating:
        return

    accounts_request_id += 1
    request_id = accounts_request_id

    # 让仍在进行中的聊天列表请求作废
    targets_request_id += 1

    accounts = []
    account_by_label = {}
    selected_account = None
    selected_target = None
    targets_by_type = {"group": [], "friend": []}
    targets_loaded = False

    account_combo.configure(values=[], state="disabled")
    account_combo.set("")
    target_type_switch.configure(state="disabled")
    target_combo.configure(values=[], state="disabled")
    target_combo.set("")
    refresh_button.configure(state="disabled")
    set_qq_status("正在读取 SnowLuma 账号...")

    directory = snowluma_dir(config.get("snowluma_dir"))
    auto_start = bool(config.get("snowluma_auto_start", True))

    threading.Thread(
        target=discover_worker,
        args=(request_id, directory, auto_start),
        daemon=True
    ).start()

    app.after(100, lambda: check_accounts_result(request_id))


def apply_accounts(online, errors):
    global accounts, account_by_label, selected_account

    accounts = online
    account_by_label = {
        account.label: account for account in accounts
    }
    refresh_button.configure(state="normal")

    if not accounts:
        account_combo.configure(values=[], state="disabled")
        account_combo.set("")
        hint = (
            f"（{errors[0][1]}）" if errors else ""
        )
        set_qq_status(
            "没有可用的 QQ 账号：请确认 SnowLuma 正在运行、"
            "QQ 已登录，并且账号启用了 OneBot HTTP。" + hint,
            "#D9534F"
        )
        return

    labels = [account.label for account in accounts]
    account_combo.configure(values=labels, state="readonly")

    wanted = str(config.get("qq_account", ""))
    chosen = next(
        (account for account in accounts if account.uin == wanted),
        accounts[0]
    )
    account_combo.set(chosen.label)
    selected_account = chosen

    if str(config.get("qq_account", "")) != chosen.uin:
        save_ui_config(qq_account=chosen.uin)

    load_targets(chosen)


def on_account_selected(choice):
    global selected_account, selected_target

    if generating:
        return

    account = account_by_label.get(choice)
    if account is None:
        return

    selected_account = account
    selected_target = None
    save_ui_config(qq_account=account.uin)
    load_targets(account)


def targets_worker(request_id, account):
    try:
        groups = get_group_list(account)
        friends = get_friend_list(account)
        targets_queue.put(
            (request_id, "ok", account, groups, friends)
        )
    except Exception as e:
        targets_queue.put(
            (request_id, "error", account, str(e))
        )


def check_targets_result(request_id):
    if request_id != targets_request_id:
        return

    try:
        item = targets_queue.get_nowait()

    except Empty:
        app.after(100, lambda: check_targets_result(request_id))
        return

    if item[0] != request_id:
        app.after(50, lambda: check_targets_result(request_id))
        return

    if item[1] == "error":
        set_qq_status(
            f"读取群聊和好友失败：{item[3]}",
            "#D9534F"
        )
        if selected_account is not None:
            target_type_switch.configure(state="normal")
            target_combo.configure(state="disabled")
        return

    _, _, account, groups, friends = item
    apply_targets(account, groups, friends)


def load_targets(account):
    global selected_target, targets_loaded, targets_request_id

    targets_request_id += 1
    request_id = targets_request_id

    selected_target = None
    targets_loaded = False
    targets_by_type["group"] = []
    targets_by_type["friend"] = []

    target_type_switch.configure(state="disabled")
    target_combo.configure(values=[], state="disabled")
    target_combo.set("")
    set_qq_status(f"正在读取 {account.label} 的群聊和好友...")

    threading.Thread(
        target=targets_worker,
        args=(request_id, account),
        daemon=True
    ).start()

    app.after(100, lambda: check_targets_result(request_id))


def build_targets(groups, friends):
    group_items = []
    for group in groups:
        group_id = group.get("group_id")
        if group_id is None:
            continue
        name = str(
            group.get("group_remark")
            or group.get("group_name")
            or group_id
        ).strip()
        group_items.append({
            "type": "group",
            "id": str(group_id),
            "name": name,
            "label": f"{name}（{group_id}）"
        })

    friend_items = []
    for friend in friends:
        user_id = friend.get("user_id")
        if user_id is None:
            continue
        nickname = str(friend.get("nickname") or "").strip()
        remark = str(friend.get("remark") or "").strip()
        if remark and nickname and remark != nickname:
            name = f"{remark}（{nickname}）"
        else:
            name = remark or nickname or str(user_id)
        friend_items.append({
            "type": "friend",
            "id": str(user_id),
            "name": name,
            "label": f"{name}（{user_id}）"
        })

    group_items.sort(key=lambda item: item["label"])
    friend_items.sort(key=lambda item: item["label"])
    return {"group": group_items, "friend": friend_items}


def populate_target_list(account, restore=False):
    global selected_target

    target_type = current_target_type()
    items = targets_by_type.get(target_type, [])
    labels = [item["label"] for item in items]

    target_combo.configure(
        values=labels,
        state="readonly" if labels else "disabled"
    )

    picked = None
    if (
        restore
        and str(config.get("qq_account", "")) == account.uin
        and config.get("qq_target_type") == target_type
    ):
        saved_id = str(config.get("qq_target_id", ""))
        picked = next(
            (item for item in items if item["id"] == saved_id),
            None
        )

    if picked is not None:
        target_combo.set(picked["label"])
        selected_target = picked
    else:
        target_combo.set("")
        selected_target = None


def apply_targets(account, groups, friends):
    global targets_by_type, targets_loaded

    targets_by_type = build_targets(groups, friends)
    targets_loaded = True
    target_type_switch.configure(state="normal")
    populate_target_list(account, restore=True)

    set_qq_status(
        f"已连接 {account.label}："
        f"群聊 {len(targets_by_type['group'])} 个、"
        f"好友 {len(targets_by_type['friend'])} 个",
        "#3A9D5D"
    )


def switch_target_type(value):
    global selected_target

    if generating:
        return

    selected_target = None
    target_type = "friend" if value == "好友" else "group"
    save_ui_config(
        qq_target_type=target_type,
        qq_target_id="",
        qq_target_name=""
    )

    if selected_account is not None and targets_loaded:
        populate_target_list(selected_account, restore=False)


def on_target_selected(choice):
    global selected_target

    if generating:
        return

    target_type = current_target_type()
    item = next(
        (
            item for item in targets_by_type.get(target_type, [])
            if item["label"] == choice
        ),
        None
    )
    selected_target = item

    if item is not None:
        save_ui_config(
            qq_target_type=target_type,
            qq_target_id=item["id"],
            qq_target_name=item["name"]
        )


def on_enter(event):
    # Shift+Enter 保持换行
    if event.state & 0x0001:
        return None

    generate(send=True)
    return "break"


# 复制原始 Markdown
def copy_reply():
    if not last_reply:
        return

    app.clipboard_clear()
    app.clipboard_append(last_reply)

    copy_button.configure(text="已复制")

    app.after(
        1500,
        lambda: copy_button.configure(text="复制")
    )


# 根据当前模式更新提示文字和按钮文字
def apply_mode_text():
    label = current_prompt_label()
    shortcut = "（Enter 生成并发送 · Shift+Enter 换行 · Ctrl+Enter 仅生成）"

    if not label:
        hint_label.configure(
            text="prompts 文件夹里没有可用的提示词文件（readme.md 不会被识别）"
        )

        if mode_switch is not None:
            mode_switch.configure(state="disabled")

        if button is not None and button.cget("state") != "disabled":
            button.configure(text="生成并发送")

        return

    if not selected_prompt_supports_modes():
        hint_label.configure(text=f"自定义提示词：{label}{shortcut}")

        if mode_switch is not None:
            mode_switch.configure(state="disabled")

        if button is not None and button.cget("state") != "disabled":
            button.configure(text="生成并发送")

        return

    if mode_switch is not None:
        mode_switch.configure(state="normal")

    mode = MODES[current_mode()]

    hint_label.configure(
        text=mode["placeholder"] + shortcut
    )

    if button.cget("state") != "disabled":
        button.configure(text=mode["button"])


# 切换模式并记住选择
def switch_mode(mode):
    save_ui_config(mode=mode)
    apply_mode_text()


# 初始化 UI
def ui():
    global entry, output, button, copy_button, hint_label
    global account_combo, target_combo, target_type_switch
    global refresh_button, qq_status_label
    global prompt_combo, mode_switch

    # 标题
    label = ctk.CTkLabel(
        app,
        text="龙语生成器",
        font=("Microsoft YaHei", 24)
    )
    label.pack(pady=(20, 10))

    # 模式切换：回复对方 / 把一段话翻译成龙语
    mode_switch = ctk.CTkSegmentedButton(
        app,
        values=list(MODES),
        command=switch_mode
    )
    mode_switch.set(current_mode())
    mode_switch.pack(pady=5)

    # 自定义提示词选择
    prompt_row = ctk.CTkFrame(app, fg_color="transparent")
    prompt_row.pack(pady=5)

    ctk.CTkLabel(
        prompt_row,
        text="提示词"
    ).pack(side="left", padx=5)

    prompt_combo = ctk.CTkComboBox(
        prompt_row,
        width=280,
        state="readonly",
        values=[],
        command=on_prompt_selected
    )
    prompt_combo.set("")
    prompt_combo.pack(side="left", padx=5)

    ctk.CTkButton(
        prompt_row,
        text="刷新",
        width=60,
        command=refresh_prompt_files
    ).pack(side="left", padx=5)

    ctk.CTkButton(
        prompt_row,
        text="打开文件夹",
        width=100,
        command=open_prompts_folder
    ).pack(side="left", padx=5)

    # QQ 发送面板：选择发送账号和聊天对象
    qq_panel = ctk.CTkFrame(app, fg_color="transparent")
    qq_panel.pack(pady=5)

    account_row = ctk.CTkFrame(qq_panel, fg_color="transparent")
    account_row.pack(pady=2)

    ctk.CTkLabel(
        account_row,
        text="发送账号"
    ).pack(side="left", padx=5)

    account_combo = ctk.CTkComboBox(
        account_row,
        width=280,
        state="disabled",
        values=[],
        command=on_account_selected
    )
    account_combo.set("")
    account_combo.pack(side="left", padx=5)

    refresh_button = ctk.CTkButton(
        account_row,
        text="刷新",
        width=60,
        command=refresh_accounts
    )
    refresh_button.pack(side="left", padx=5)

    target_row = ctk.CTkFrame(qq_panel, fg_color="transparent")
    target_row.pack(pady=2)

    ctk.CTkLabel(
        target_row,
        text="发送到"
    ).pack(side="left", padx=5)

    target_type_switch = ctk.CTkSegmentedButton(
        target_row,
        values=["群聊", "好友"],
        command=switch_target_type,
        state="disabled"
    )
    target_type_switch.set(
        "好友" if config.get("qq_target_type") == "friend" else "群聊"
    )
    target_type_switch.pack(side="left", padx=5)

    target_combo = ctk.CTkComboBox(
        target_row,
        width=320,
        state="disabled",
        values=[],
        command=on_target_selected
    )
    target_combo.set("")
    target_combo.pack(side="left", padx=5)

    qq_status_label = ctk.CTkLabel(
        qq_panel,
        text="正在准备 QQ 选择...",
        text_color="gray",
        font=("Microsoft YaHei", 11)
    )
    qq_status_label.pack(pady=(2, 0))

    # 输入提示
    hint_label = ctk.CTkLabel(
        app,
        text="",
        text_color="gray"
    )
    hint_label.pack(pady=(5, 0))

    # 多行输入框（翻译模式常常是一整段话）
    entry = ctk.CTkTextbox(
        app,
        width=500,
        height=90,
        wrap="word"
    )
    entry.pack(pady=5)

    # Enter 生成并发送，Shift+Enter 换行，Ctrl+Enter 只生成不发送
    entry.bind("<Return>", on_enter)
    entry.bind("<KP_Enter>", on_enter)
    entry.bind(
        "<Control-Return>",
        lambda event: (generate(False), "break")[1]
    )

    # 生成按钮
    button = ctk.CTkButton(
        app,
        text="",
        command=generate
    )
    button.pack(pady=10)

    refresh_prompt_files()
    apply_mode_text()

    # Markdown 渲染区域
    output = HtmlFrame(app)

    # 复制按钮
    copy_button = ctk.CTkButton(
        app,
        text="复制",
        width=80,
        height=32,
        state="disabled",
        command=copy_reply
    )
    copy_button.pack(
        side="bottom",
        pady=(5, 15)
    )

    output.pack(
        padx=20,
        pady=10,
        fill="both",
        expand=True
    )

    # 设置按钮
    settings_button = ctk.CTkButton(
        app,
        text="设置",
        width=60,
        command=open_settings
    )
    settings_button.place(
        relx=1,
        x=-15,
        y=15,
        anchor="ne"
    )

    # 初始化 Markdown 区域
    render_markdown("")

    # 启动后自动读取 SnowLuma 账号
    app.after(300, refresh_accounts)


# 程序入口
if __name__ == "__main__":
    app = ctk.CTk()
    app.title("龙语生成器")
    app.geometry("700x760")
    app.minsize(600, 620)

    ui()
    app.mainloop()
