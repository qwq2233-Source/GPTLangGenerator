import json
import os
import sys
from pathlib import Path

# 打包成 exe 后，config.json 和 prompts 文件夹都放在 exe 旁边。
if getattr(sys, "frozen", False):
    APP_DIR = Path(sys.executable).resolve().parent
else:
    APP_DIR = Path(__file__).resolve().parent

CONFIG_DIR = APP_DIR
CONFIG_PATH = CONFIG_DIR / "config.json"

DEFAULT_CONFIG = {
    "api_base_url": "https://api.deepseek.com/v1",
    "api_key": "",
    "api_key_env": "",
    "api_key_source": "env",
    "model": "deepseek-chat",
    "temperature": 0.7,
    "max_tokens": 500,
    "mode": "翻译模式",
    "snowluma_dir": "",
    "snowluma_auto_start": True,
    "qq_account": "",
    "qq_target_type": "group",
    "qq_target_id": "",
    "qq_target_name": "",
    "prompt_file": "GPT"
}


def load_config():
    if not CONFIG_PATH.exists():
        return DEFAULT_CONFIG.copy()

    try:
        with CONFIG_PATH.open("r", encoding="utf-8") as f:
            data = json.load(f)

        if isinstance(data, dict):
            return {**DEFAULT_CONFIG, **data}

    except (OSError, ValueError):
        pass

    return DEFAULT_CONFIG.copy()


def save_config(config):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)

    with CONFIG_PATH.open("w", encoding="utf-8") as f:
        json.dump(
            config,
            f,
            indent=4,
            ensure_ascii=False
        )

    if os.name != "nt":
        try:
            os.chmod(CONFIG_PATH, 0o600)
        except OSError:
            pass
