"""Read trivia-bot settings from scripts/config.ini (the one config file)."""
from configparser import ConfigParser
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().parent / "config.ini"


def load() -> ConfigParser:
    cfg = ConfigParser(inline_comment_prefixes=None)
    with CONFIG_PATH.open(encoding="utf-8") as f:
        cfg.read_file(f)
    return cfg


def int_list(cfg: ConfigParser, section: str, key: str) -> list[int]:
    return [int(v) for v in cfg.get(section, key).split(",") if v.strip()]
