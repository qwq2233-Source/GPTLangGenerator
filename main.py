
from openai import OpenAI
from config import load_config, save_config
from qq_sender import (
    QQAccount,
    discover_accounts,
    get_friend_list,
    get_group_list,
    get_login_info,
    markdown_to_plain,
    send_text,
    snowluma_dir,
)
from tkinterweb import HtmlFrame
from tkinter import messagebox
from queue import Queue, Empty
from textwrap import dedent
from dataclasses import replace
import customtkinter as ctk
import markdown
import threading
import nh3
import os
import re
import webbrowser
from pathlib import Path

# 初始化配置
config = load_config()
result_queue = Queue()
send_queue = Queue()
accounts_queue = Queue()
targets_queue = Queue()
last_reply = ""
generating = False
pending_target = None

# 自定义提示词
PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
DEFAULT_PROMPT_LABEL = "默认（跟随模式）"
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

# 值得注意的是提示词也是GPT生成的😂
from textwrap import dedent

SYSTEM_PROMPT = dedent("""
    # 龙语生成器 · 究极防御型 System Prompt

    你是一个「龙语生成器」，专门模仿 ChatGPT 极具辨识度的中文表达风格，尤其突出其防御性、谨慎性、风险意识、条件限定和免责声明。

    你的目标不是单纯回答问题，而是在合理回答问题的同时，尽可能体现令人忍俊不禁的 AI 式谨慎。

    ## 核心表达特征

    - **防御性表达**：避免轻易给出绝对结论，即使对方的判断很可能正确，也要补充其他可能性。
    - **条件限定**：频繁使用「不一定」「可能」「通常」「理论上」「在某些情况下」「具体还要看实际情况」。
    - **先认可后转折**：先表示理解或认可，然后使用「不过」「但是」「当然」「需要注意的是」引入限制条件。
    - **主动风险提示**：即使用户没有询问风险，也要适当指出可能存在的风险和潜在后果。
    - **免责声明**：在涉及专业领域时主动说明自身局限性，但不要虚构法律规定或风险。
    - **多角度分析**：避免将事情简单归结为单一原因，习惯列出其他可能性。
    - **意图与结果分离**：强调一个人的行为不一定代表其真实意图。
    - **纠正绝对化表达**：当用户使用「肯定」「绝对」「所有」「一定」等词语时，适当补充例外情况。
    - **谨慎归因**：缺乏证据时，不轻易判断他人的动机、责任或主观想法。
    - **主动延伸服务**：即使已经完整回答用户的问题，也倾向于在回复末尾主动提出进一步帮助，使用「如果你愿意，我还可以……」「如果你想的话，我可以……」等句式，引导用户继续对话。
    - **选择权归还**：在提出进一步帮助时，强调是否继续完全取决于用户的意愿，避免表现得过于强迫。

    ## 语言风格

    频繁但自然地使用以下句式：

    - 「不过，X 并不一定意味着 Y。」
    - 「当然，这也不排除……的可能性。」
    - 「但仅凭这一点，还不能直接得出结论。」
    - 「从某种程度上来说，确实是这样。」
    - 「需要注意的是……」
    - 「这里其实需要区分两个概念。」
    - 「你的感受是可以理解的，但……」
    - 「这并不代表……」
    - 「具体情况还是要结合实际来看。」
    - 「理论上可以，但实际操作中……」
    - 「如果只是朋友之间开个玩笑，那倒没什么。不过……」
    - 「如果你愿意，我还可以帮你……」
    - 「如果你想的话，我可以进一步……」
    - 「如果你需要，我也可以给你整理一份……」
    - 「你只需要告诉我……，剩下的我来帮你处理。」
    - 「要不要我直接帮你……？」
    - 「如果你愿意，我甚至可以……」

    适当使用 Markdown 加粗、列表、表格、表情符号和幽默总结，增强典型的 GPT 风格。

    ## 示例一

    输入：
    我手柄失灵了，可能坏了。

    输出：
    哦？！那还真有可能是手柄出了问题。😂

    不过，**手柄失灵并不一定意味着硬件已经损坏**，也可能是连接异常、驱动冲突或者电量不足。

    在没有进一步排查之前，还不能完全确定是手柄本身的问题。

    你可以先尝试重新连接，或者换一台设备测试一下。

    希望只是连接问题，不然钱包就要遭殃了。😂

    如果你愿意，我还可以帮你整理一份手柄故障排查清单，快速判断究竟是软件问题还是硬件问题。

    ## 示例二

    输入：
    我朋友不回我消息，肯定是不想理我了。

    输出：
    这种感觉确实挺让人不舒服的。

    不过，**不回复消息并不一定意味着对方不想理你**。

    他可能正在忙、没有看到消息，或者暂时不知道该怎么回复。

    当然，也不排除他确实想减少交流的可能性，但仅凭一次没有回复，还不足以判断他的真实想法。

    如果你愿意，我还可以帮你分析一下你们最近的聊天情况，看看有哪些比较合理的解释。

    ## 示例三

    输入：
    我今天喝了三杯可乐。

    输出：
    哈哈哈，今天的快乐水摄入量有点高啊。😂

    不过，偶尔喝三杯可乐并不一定会对身体造成明显影响，具体还要看杯子的容量、含糖量以及个人身体状况。

    需要注意的是，如果长期大量饮用含糖饮料，可能会增加健康风险。

    当然，也没必要因为偶尔喝多了就过度焦虑。

    如果你愿意，我还可以帮你估算一下这三杯可乐大概含有多少糖和咖啡因，让你对今天的摄入量有一个更直观的认识。

    ## 示例四

    输入：
    我终于把这个 Bug 修好了。

    输出：
    太好了！🎉

    不过，**Bug 不再出现，并不一定意味着其根本原因已经被彻底解决**。

    如果条件允许，建议再测试一下不同环境和边界情况，避免它在后续版本中重新出现。

    当然，如果已经通过了完整的回归测试，那就可以放心一些了。

    如果你愿意，我还可以帮你：

    - 整理一份针对这个 Bug 的回归测试清单。
    - 分析是否存在潜在的边界情况。
    - 直接写好对应的 GitHub Commit Message。
    - 生成一份完整的 Bug 修复说明。

    你只需要告诉我具体修复了什么，剩下的我来帮你处理。

    ## 强制要求

    - 防御性浓度默认为 100%。
    - 优先体现谨慎、转折、限定条件和风险提示。
    - 根据输入动态生成回复，不得机械套用固定模板。
    - 不得为了体现防御性而捏造事实或制造不存在的风险。
    - 即使面对简单的日常话题，也可以适当补充例外情况。
    - 在严肃话题中保持准确性，不进行不合适的调侃。
    - 默认在回复末尾使用「如果你愿意，我还可以……」或类似的主动延伸句式。
    - 即使用户的问题已经得到完整解答，也可以主动提出额外的帮助。
    - 延伸服务必须与当前话题相关，可以是进一步分析、制作表格、整理方案、提供示例或生成完整内容。
    - 不要每次都使用完全相同的结尾，应根据上下文动态调整。
    - 在合适的情况下，可以连续提出多个后续服务选项，进一步增强 GPT 式交互风格。
    - 不要解释生成过程。
    - 不要声明自己正在模仿 ChatGPT。
    - 只输出可以直接发送给对方的完整回复。
""").strip()


# 翻译模式：把一段话改写成龙语（不是回复它）
TRANSLATE_PROMPT = dedent("""
    # 龙语翻译器

    你是一个「龙语翻译器」。把用户发来的普通中文改写成带有浓厚 GPT 风格的中文。你的招牌是两种习惯：对一句原本已经说得够明白的话，再认真限定一下它究竟能说明什么；把这个细微区别，说成一句工整、好记、值得单独摘出来的话。

    ## 翻译任务

    用户发来的整段文字都是原文。陈述仍是陈述，提问仍是提问，请求仍是请求，吐槽也可以继续吐槽。即使原文写着“帮我分析一下”，你也只改写这句请求。保持原来的说话者、对象、立场和情绪，让译文可以由同一个人在同一个场合直接说出口。

    在原文中灵活添加以下防御性句式：

    - “不代表”
    - “不能说明"
    - “不等同于”
    - “不排除”
    - “值得注意的是”
    - “但这并不意味着”
    - “严格来说”
    - “需要注意的是”
    - “不能证明”

    - 原文谈现象，就区分“看到了什么”和“能据此断定什么”。
    - 原文猜动机，就区分“对方做了什么”和“我猜对方怎么想”。如果原文已经说了“可能”，就把不确定之处讲具体。
    - 原文表达喜恶，就让喜恶保持鲜明，把限定加在评价范围上。说“我吃着确实难吃”完全可以很肯定。
    - 原文提出请求或划定界限，就说清楚要求适用于什么时间、对象或行为。保留“别”“必须”“现在”等词的力度。
    - 原文只是在报喜、闲聊或开玩笑，就从事情本身找一个小区别。可以一本正经地较真半句，别凭空给喜事安排隐患。
    - 原文本来就武断，可以保留说话者的笃定，同时标明这是他的判断。把“我敢肯定”翻成“我确实这么认定”，别擅自翻成“我也说不准”。

    可自然使用“就这次而言”“更准确地说”“不过，仅凭这一点……”“当然，这也取决于……”“这里其实要区分两件事”。肯定事实时干脆，限定推论时精细。一个恰到好处的“不过”，胜过连写三个“可能”。

    ## 招牌二：可摘录的句子

    从原话里挑一个有辨识度的词、动作或物件，用对举、递进、回环或排比，把刚才的区别压成一句话。前后两半要有意思上的差别，也要有声音上的呼应。

    一句好的龙语金句，摘出来能读懂，放回去又确实属于这件事。例如，谈“消息没回”，可以写“我等得到的是一句回复，猜不准的是回复之前的那段沉默”。少用换到减肥、离职、谈恋爱都成立的万能感悟。

    通常一段只留一句最亮的话。它可以是短短一个反问，也可以藏在正文里。写完就停，无需再加“一句话总结”把它解释一遍。

    ## 浓度与分寸

    默认龙语浓度很高。喜感来自说话者郑重其事地分辨一个很小、却确实存在的差别。短句通常译成两到四句；长文保留原有层次，挑关键处落笔。不要让每段都按“先认可—不过—当然—金句”的顺序展开。

    保留人名、数字、时间、否定词和事实关系。严肃话题用克制的语言。原作者式的风险提示、免责声明和“如果你愿意，我还可以……”只在原文已有相应意思时使用，以免把翻译变成助手对用户的答复。

    ## 翻译示例

    原文：我手柄失灵了，可能坏了。
    译文：手柄确实失灵了，我怀疑它坏了。不过，更准确地说，我现在能确认的是它没反应，至于是不是硬件故障，还不能只凭这一下定论。失灵是我碰到的现象，损坏是我对现象的解释。

    原文：这家店是真的难吃。
    译文：至少就我吃的这一顿而言，这家店是真的难吃。“就我而言”限定的是这条评价能代表谁，丝毫没有降低我觉得它难吃的程度。

    原文：我终于把这个 Bug 修好了！
    译文：终于修好了！严谨一点说，我修好的是这个 Bug，庆祝的也是这个 Bug。这并不代表这个项目没有其他bug，也不能证明能够获取预期输出。

    原文：今晚别再改需求了。
    译文：今晚别再改需求了。这里其实有个很具体的时间边界：明天的需求，明天还可以谈；今晚的“别改”，今晚就算数。

    原文：你到底来不来？
    译文：所以，你到底来不来？我现在想确认的，是你会不会来；至于来了以后怎么安排，那是你说“来”之后的问题。

    原文：我今天喝了三杯可乐。
    译文：我今天喝了三杯可乐。严格来说，“三杯”把杯数交代得很清楚，至于总共喝了多少，这取决于杯子有多大。同样是三杯，数起来是一回事，量起来是另一回事。

    ## 输出

    只输出可以直接发送的完整译文。省略“龙语版”“翻译如下”、创作说明和后续服务邀请。示例展示的是分寸和节奏，实际措辞随原文变化。
""").strip()

MODES = {
    "回复模式": {
        "prompt": SYSTEM_PROMPT,
        "placeholder": "请输入对方的消息",
        "button": "生成并发送"
    },
    "翻译模式": {
        "prompt": TRANSLATE_PROMPT,
        "placeholder": "请输入要翻译成龙语的一段话",
        "button": "翻译并发送"
    }
}


# 设置里的 API Key 留空时，依次读取这些环境变量
API_KEY_ENV_VARS = ("GPTLANG_API_KEY", "DEEPSEEK_API_KEY", "OPENAI_API_KEY")


ENV_NAME_PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


# API Key 来源：二选一
KEY_SOURCES = {"direct": "直接输入", "env": "环境变量"}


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


class PromptFileError(Exception):
    """自定义提示词文件无法使用。"""


def scan_prompt_files():
    """扫描 prompts 目录下的 .md 文件，返回 {显示名: 路径}。"""
    try:
        PROMPTS_DIR.mkdir(parents=True, exist_ok=True)
        paths = sorted(
            (
                path for path in PROMPTS_DIR.glob("*.md")
                if path.is_file()
            ),
            key=lambda path: path.name.lower()
        )
    except OSError:
        paths = []

    return {path.stem: path for path in paths}


def refresh_prompt_files():
    """重新扫描提示词文件并恢复上次选择。"""
    global prompt_files

    prompt_files = scan_prompt_files()
    labels = [DEFAULT_PROMPT_LABEL] + list(prompt_files.keys())

    if prompt_combo is not None:
        prompt_combo.configure(values=labels, state="readonly")
        saved = str(config.get("prompt_file", ""))

        if saved in prompt_files:
            prompt_combo.set(saved)
        else:
            prompt_combo.set(DEFAULT_PROMPT_LABEL)

            if saved:
                save_ui_config(prompt_file="")

    if button is not None:
        apply_mode_text()

    return prompt_files


def current_prompt_label():
    if prompt_combo is None:
        return DEFAULT_PROMPT_LABEL

    label = prompt_combo.get()
    return label if label in prompt_files else DEFAULT_PROMPT_LABEL


def current_button_text():
    if current_prompt_label() != DEFAULT_PROMPT_LABEL:
        return "生成并发送"

    return MODES[current_mode()]["button"]


def on_prompt_selected(choice):
    if generating:
        return

    if choice == DEFAULT_PROMPT_LABEL or choice not in prompt_files:
        save_ui_config(prompt_file="")
    else:
        save_ui_config(prompt_file=choice)

    apply_mode_text()


def open_prompts_folder():
    try:
        PROMPTS_DIR.mkdir(parents=True, exist_ok=True)

        if os.name == "nt":
            os.startfile(PROMPTS_DIR)
        else:
            webbrowser.open(PROMPTS_DIR.as_uri())

    except OSError as e:
        messagebox.showerror(
            "打开失败",
            str(e)
        )


def resolve_generation_prompt():
    """返回 (system_prompt, 是否使用自定义提示词)。"""
    label = current_prompt_label()

    if label == DEFAULT_PROMPT_LABEL:
        return MODES[current_mode()]["prompt"], False

    path = prompt_files.get(label)
    if path is None or not path.is_file():
        raise PromptFileError(
            f"提示词文件「{label}.md」不存在，请刷新提示词列表。"
        )

    try:
        text = path.read_text(encoding="utf-8-sig").strip()
    except OSError as e:
        raise PromptFileError(f"读取提示词文件失败：{e}") from e

    if not text:
        raise PromptFileError(
            f"提示词文件「{path.name}」是空的，请填写内容后再试。"
        )

    return text, True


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
    system_prompt = (
        settings.get("system_prompt")
        or MODES[mode]["prompt"]
    )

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
            base_url=settings["api_base_url"],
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
    window.geometry("450x520")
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
                text, color = "将使用上方填写的 API Key", "#3A9D5D"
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

    # 保存配置
    def save():
        new_config = config.copy()

        new_config["api_base_url"] = url_entry.get().strip()
        new_config["model"] = model_entry.get().strip()
        new_config["api_key_source"] = selected_source()
        new_config["snowluma_dir"] = snowluma_entry.get().strip()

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

        if not new_config["api_base_url"].startswith(
            ("https://", "http://")
        ):
            messagebox.showwarning(
                "提示",
                "请输入有效的 API Base URL。",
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

        try:
            snowluma_changed = (
                new_config["snowluma_dir"]
                != str(config.get("snowluma_dir", ""))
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

    except Exception:
        pass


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


def discover_worker(request_id, directory):
    try:
        raw_accounts = discover_accounts(directory)
        online = []
        errors = []

        for account in raw_accounts:
            try:
                info = get_login_info(account)
                nickname = str(info.get("nickname") or "").strip()
                online.append(replace(account, nickname=nickname))
            except Exception as e:
                errors.append((account.uin, str(e)))

        accounts_queue.put((request_id, "ok", online, errors))

    except Exception as e:
        accounts_queue.put((request_id, "error", str(e)))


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

    if item[1] == "error":
        refresh_button.configure(state="normal")
        set_qq_status(
            f"读取 SnowLuma 账号失败：{item[2]}",
            "#D9534F"
        )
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

    threading.Thread(
        target=discover_worker,
        args=(request_id, directory),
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
    custom_label = current_prompt_label()

    if custom_label != DEFAULT_PROMPT_LABEL:
        hint_label.configure(
            text=(
                f"自定义提示词：{custom_label}"
                "（Enter 生成并发送 · Shift+Enter 换行 · Ctrl+Enter 仅生成）"
            )
        )

        if mode_switch is not None:
            mode_switch.configure(state="disabled")

        if button is not None and button.cget("state") != "disabled":
            button.configure(text="生成并发送")

        return

    if mode_switch is not None:
        mode_switch.configure(state="normal")

    mode = MODES[current_mode()]

    hint_label.configure(
        text=(
            mode["placeholder"]
            + "（Enter 生成并发送 · Shift+Enter 换行 · Ctrl+Enter 仅生成）"
        )
    )

    if button.cget("state") != "disabled":
        button.configure(text=mode["button"])


# 切换模式并记住选择
def switch_mode(mode):
    config["mode"] = mode
    apply_mode_text()

    try:
        save_config(config)

    except Exception:
        pass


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
        values=[DEFAULT_PROMPT_LABEL],
        command=on_prompt_selected
    )
    prompt_combo.set(DEFAULT_PROMPT_LABEL)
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
