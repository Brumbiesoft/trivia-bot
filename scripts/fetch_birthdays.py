#!/usr/bin/env python3
"""Print LIVING people born on a date, ranked by fame, for Section 2 of the Tuesday brief.

Source: the Births list on Wikipedia's date page (e.g. "December_8"), the most
complete list there is. Entries marked "(died ...)" are dropped, and so is anyone
whose page is not in Wikipedia's living-people category. The rest are ranked by
recent page views (a fair proxy for "would a host ask about them"). Milestone
birthdays are listed first, and Australians are flagged.

Each line ends with a {wiki:Title} tag. Copy it onto the end of the matching
Section 2 line in the brief: post_brief.py turns tagged lines into photo cards.

Usage:
    fetch_birthdays.py [YYYY-MM-DD]   # default: today in config.ini's time zone
"""
import re
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import config
import wiki

REF = re.compile(r"<ref[^>/]*/>|<ref[^>]*>.*?</ref>", re.S)
TEMPLATE = re.compile(r"\{\{[^{}]*\}\}")
LINK = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]")
YEAR = re.compile(r"^\*+\s*(?:\[\[)?(\d{3,4})(?:\]\])?\s*(?:&ndash;|–|-)?\s*(.*)$")
DIED = re.compile(r"\((?:died|d\.)\s", re.I)


def plain(text: str) -> str:
    text = TEMPLATE.sub("", REF.sub("", text))
    text = LINK.sub(lambda m: m.group(2) or m.group(1), text)
    return re.sub(r"\s+", " ", text.replace("&ndash;", "–").replace("'''", "").replace("''", "")).strip(" ,")


def births(wikitext: str) -> list[dict]:
    """Parse the Births section into [{year, title, name, blurb, died}]."""
    start = wikitext.index("==Births==")
    end = wikitext.index("==Deaths==", start)
    out, year = [], None
    for line in wikitext[start:end].splitlines():
        if not line.startswith("*"):
            continue
        m = YEAR.match(line)
        if m:
            year, rest = int(m.group(1)), m.group(2)
        else:
            rest = line.lstrip("* ")
        if year is None or not rest:
            continue
        link = LINK.search(REF.sub("", rest))
        if not link:
            continue
        title = link.group(1).strip()
        after = plain(REF.sub("", rest)[link.end():])
        out.append({"year": year, "title": title, "name": plain(link.group(0)),
                    "blurb": after, "died": bool(DIED.search(REF.sub("", rest)))})
    return out


def main() -> None:
    cfg = config.load()
    day = (datetime.strptime(sys.argv[1], "%Y-%m-%d").date()
           if len(sys.argv) > 1 else datetime.now(ZoneInfo(cfg.get("general", "timezone"))).date())
    milestones = set(config.int_list(cfg, "birthdays", "milestone_ages"))
    cake = cfg.get("birthdays", "milestone_marker")
    aus = cfg.get("birthdays", "australian_marker")

    page = f"{day:%B}_{day.day}"
    entries = births(wiki.page_wikitext(cfg, page))
    alive = [e for e in entries if not e["died"]]
    info = wiki.page_info(cfg, [e["title"] for e in alive])

    people, dropped = [], 0
    for e in alive:
        i = info.get(e["title"])
        if not i or i["missing"] or not i["living"]:
            dropped += 1
            continue
        age = day.year - e["year"]
        note = ""
        m = re.search(r"born (\d{4})", i["description"] or "")
        if m and int(m.group(1)) != e["year"]:
            note = f" [year check: summary says {m.group(1)}]"
        people.append({**e, "age": age, "views": i["views"], "photo": bool(i["photo"]),
                       "wiki": i["title"].replace(" ", "_"), "note": note,
                       "aus": aus in (e["blurb"] + " " + (i["description"] or ""))})
    people.sort(key=lambda p: p["views"], reverse=True)

    def show(p: dict) -> str:
        mark = (cake + " ") if p["age"] in milestones else ""
        flag = " [AU]" if p["aus"] else ""
        photo = "" if p["photo"] else " [no photo]"
        return (f"{mark}{p['name']} — {p['age']} (born {p['year']}), {p['blurb']}{flag}"
                f"  [views {p['views']:,}]{photo}{p['note']} {{wiki:{p['wiki']}}}")

    print(f"Living people born {day:%d %B} (Wikipedia {page}): {len(people)} found; "
          f"{len(entries) - len(alive)} marked died and {dropped} not confirmed living were dropped.\n")
    ms = [p for p in people if p["age"] in milestones]
    print(f"== Milestone birthdays ({len(ms)}) ==")
    for p in ms:
        print(show(p))
    au = [p for p in people if p["aus"]]
    print(f"\n== Australians ({len(au)}) ==")
    for p in au:
        print(show(p))
    top = cfg.getint("birthdays", "max_candidates")
    print(f"\n== Everyone, by page views (top {min(top, len(people))}) ==")
    for p in people[:top]:
        print(show(p))


if __name__ == "__main__":
    main()
