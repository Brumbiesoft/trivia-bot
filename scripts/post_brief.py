#!/usr/bin/env python3
"""Post a Claude-generated trivia brief to Discord.

Usage:
    post_brief.py daily  [brief_file] [--dry-run]   # -> #daily-trivia
    post_brief.py weekly [brief_file] [--dry-run]   # -> #trivia-report

Reads the brief from brief_file if given, otherwise from stdin. Claude Code does
the web research and writes the brief (following scripts/prompts/*.txt); this
script just prepends the dated header, chunks the text under Discord's message
limit, and posts it via the channel webhook in .env.

Photo cards: a line ending in a {wiki:Title} tag (Section 2 birthdays) is posted
as a Discord card with that person's Wikipedia photo, in its place in the brief.
Consecutive tagged lines share messages. If Discord rejects a card message, its
lines are posted as plain text instead, so no name is lost. --dry-run prints the
messages as JSON and posts nothing.
"""
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import requests

import config
import wiki

CFG = config.load()
TZ = ZoneInfo(CFG.get("general", "timezone"))
DISCORD_MAX_CHARS = CFG.getint("discord", "max_chars")
WIKI_TAG = re.compile(r"\s*\{wiki:([^}]+)\}\s*$")
CARD_LINE = re.compile(r"^(?:[-*•]\s+)?(?P<pre>.*?)\*\*(?P<name>[^*]+)\*\*\s*(?:[—–-]\s*)?(?P<rest>.*)$")

TARGETS = {
    "daily": ("DISCORD_WEBHOOK_DAILY", CFG.get("discord", "label_daily")),
    "weekly": ("DISCORD_WEBHOOK_WEEKLY", CFG.get("discord", "label_weekly")),
}


def load_env(path: Path) -> None:
    """Populate os.environ from .env, without overriding already-set vars."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def split_for_discord(text: str, limit: int = DISCORD_MAX_CHARS) -> list[str]:
    chunks = []
    while text:
        if len(text) <= limit:
            chunks.append(text)
            break
        split = text.rfind("\n", 0, limit)
        if split <= 0:
            split = limit
        chunks.append(text[:split])
        text = text[split:].lstrip()
    return chunks


def segments(text: str) -> list[tuple[str, list[str]]]:
    """Split the brief into ("text", lines) and ("cards", tagged lines) runs, in order."""
    out: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        kind = "cards" if WIKI_TAG.search(line) else "text"
        if kind == "cards" and not line.strip():
            kind = "text"
        if out and out[-1][0] == kind:
            out[-1][1].append(line)
        else:
            out.append((kind, [line]))
    return out


def card(line: str, info: dict | None) -> dict:
    title = WIKI_TAG.search(line).group(1).strip()
    bare = WIKI_TAG.sub("", line).strip()
    m = CARD_LINE.match(bare)
    name = (m.group("pre") + m.group("name")).strip() if m else bare
    embed = {
        "title": name[:256],
        "description": (m.group("rest").strip() if m else "")[:4096],
        "color": CFG.getint("discord", "card_colour"),
    }
    if info and not info.get("missing"):
        # Percent-encode the title: Discord can reject a card whose url holds accented letters.
        embed["url"] = CFG.get("wikipedia", "page_url") + quote(info["title"].replace(" ", "_"))
    if info and info.get("photo"):
        embed[CFG.get("discord", "photo_style")] = {"url": info["photo"]}
    return embed


def build_messages(text: str) -> list[dict]:
    """Return the messages to post, in order: {"payload": ..., "fallback": [...]}."""
    segs = segments(text)
    titles = [WIKI_TAG.search(l).group(1).strip() for kind, ls in segs if kind == "cards" for l in ls]
    try:
        info = wiki.page_info(CFG, titles, views=False) if titles else {}
    except requests.RequestException as e:
        print(f"photo lookup failed ({e}); cards will have no photos")
        info = {}
    per_msg = CFG.getint("discord", "max_embeds_per_message")
    msgs: list[dict] = []
    for kind, lines in segs:
        if kind == "text":
            for chunk in split_for_discord("\n".join(lines).strip()):
                if chunk:
                    msgs.append({"payload": {"content": chunk}, "fallback": None})
            continue
        for i in range(0, len(lines), per_msg):
            batch = lines[i:i + per_msg]
            embeds = [card(l, info.get(WIKI_TAG.search(l).group(1).strip())) for l in batch]
            fallback = split_for_discord("\n".join(WIKI_TAG.sub("", l) for l in batch))
            msgs.append({"payload": {"embeds": embeds}, "fallback": fallback})
    return msgs


def main() -> None:
    args = [a for a in sys.argv[1:] if a != "--dry-run"]
    dry_run = len(args) != len(sys.argv) - 1
    if not args or args[0] not in TARGETS:
        sys.exit("usage: post_brief.py {daily|weekly} [brief_file] [--dry-run]")
    env_key, label = TARGETS[args[0]]

    load_env(Path(__file__).resolve().parent.parent / ".env")
    webhook = os.environ.get(env_key)
    if not webhook and not dry_run:
        sys.exit(f"{env_key} not set (check .env)")

    brief = (Path(args[1]).read_text() if len(args) > 1 else sys.stdin.read()).strip()
    if not brief:
        sys.exit("no brief content provided (file or stdin was empty)")

    now = datetime.now(TZ)
    header = f"**{label} — {now:%a %d %b}**\n\n"
    msgs = build_messages(header + brief)
    if dry_run:
        print(json.dumps([m["payload"] for m in msgs], indent=2, ensure_ascii=False))
        print(f"Dry run: {len(msgs)} messages, nothing posted.")
        return

    timeout = CFG.getint("discord", "timeout_seconds")
    for i, m in enumerate(msgs, 1):
        r = requests.post(webhook, json=m["payload"], timeout=timeout)
        if r.ok or not m["fallback"]:
            r.raise_for_status()
            print(f"chunk {i}/{len(msgs)} -> HTTP {r.status_code}")
            continue
        print(f"chunk {i}/{len(msgs)} -> cards rejected (HTTP {r.status_code}); posting as text")
        for text in m["fallback"]:
            r = requests.post(webhook, json={"content": text}, timeout=timeout)
            r.raise_for_status()
            print(f"chunk {i}/{len(msgs)} text -> HTTP {r.status_code}")
    print("Posted.")


if __name__ == "__main__":
    main()
