"""提示词文件的扫描、读取和模式分节解析。"""

import os
import re
import webbrowser
from pathlib import Path

from config import APP_DIR

PROMPTS_DIR = APP_DIR / "prompts"
DEFAULT_PROMPT_FILE = "GPT"
README_FILENAME = "readme.md"
MODE_NAMES = ("回复模式", "翻译模式")

_MODE_HEADING_RE = re.compile(
    r"^#\s+(回复模式|翻译模式)\s*$",
    re.MULTILINE
)


class PromptFileError(Exception):
    """提示词文件无法使用。"""


def ensure_prompts_dir():
    PROMPTS_DIR.mkdir(parents=True, exist_ok=True)


def scan_prompt_files():
    """扫描 prompts 目录下的 .md 文件，返回 {显示名: 路径}。

    readme.md 只放使用说明，不参与提示词下拉框。
    """
    try:
        ensure_prompts_dir()
        paths = sorted(
            (
                path for path in PROMPTS_DIR.glob("*.md")
                if path.is_file() and path.name.lower() != README_FILENAME
            ),
            key=lambda path: path.name.lower()
        )
    except OSError:
        paths = []

    return {path.stem: path for path in paths}


def choose_saved_prompt(saved, prompt_files):
    """从已保存的提示词名中得到本次应选中的名字。"""
    saved = str(saved or "")

    if saved in prompt_files:
        return saved

    if DEFAULT_PROMPT_FILE in prompt_files:
        return DEFAULT_PROMPT_FILE

    return next(iter(prompt_files), "")


def _read_text(path):
    try:
        return path.read_text(encoding="utf-8-sig")
    except OSError as e:
        raise PromptFileError(f"读取提示词文件失败：{e}") from e


def _parse_sections(text, name):
    """解析按模式分节的提示词文件；普通整篇文件返回 None。"""
    matches = list(_MODE_HEADING_RE.finditer(text))

    if not matches:
        return None

    preamble = text[:matches[0].start()].strip()
    if preamble:
        raise PromptFileError(
            f"提示词文件「{name}」在模式小节前还有正文，无法识别。"
            "分节文件请直接以 # 回复模式、# 翻译模式 开头。"
        )

    sections = {}
    for index, match in enumerate(matches):
        mode = match.group(1)

        if mode in sections:
            raise PromptFileError(
                f"提示词文件「{name}」里的「{mode}」小节出现了不止一次。"
            )

        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        content = text[match.end():end].strip()

        if not content:
            raise PromptFileError(
                f"提示词文件「{name}」的「{mode}」小节是空的，请填写内容后再试。"
            )

        sections[mode] = content

    missing = [mode for mode in MODE_NAMES if mode not in sections]
    if missing:
        raise PromptFileError(
            f"提示词文件「{name}」缺少「{missing[0]}」小节。"
            "分节文件需要同时包含 # 回复模式 和 # 翻译模式 两节。"
        )

    return sections


def prompt_supports_modes(label, prompt_files):
    """选中的提示词文件是否按回复/翻译模式分节。"""
    path = prompt_files.get(label)

    if path is None or not path.is_file():
        return False

    try:
        text = _read_text(path).strip()
        if not text:
            return False

        return _parse_sections(text, path.name) is not None
    except PromptFileError:
        return False


def load_selected_prompt(label, prompt_files, mode):
    """只读取当前选中的提示词文件。

    返回 (system_prompt, 是否整篇自定义提示词)。
    分节文件按当前模式读取对应小节；普通 md 文件整篇生效。
    """
    path = prompt_files.get(label)

    if path is None or not path.is_file():
        raise PromptFileError(
            f"提示词文件「{label}.md」不存在，请刷新提示词列表。"
        )

    text = _read_text(path).strip()
    if not text:
        raise PromptFileError(
            f"提示词文件「{path.name}」是空的，请填写内容后再试。"
        )

    sections = _parse_sections(text, path.name)
    if sections is None:
        return text, True

    if mode not in sections:
        raise PromptFileError(
            f"提示词文件「{path.name}」没有「{mode}」小节，请补充或切换模式。"
        )

    return sections[mode], False


def open_prompts_folder():
    ensure_prompts_dir()

    if os.name == "nt":
        os.startfile(PROMPTS_DIR)
    else:
        webbrowser.open(PROMPTS_DIR.as_uri())
