"""Small Wikipedia Action API helpers shared by fetch_birthdays.py and post_brief.py."""
from configparser import ConfigParser

import requests


def _session(cfg: ConfigParser) -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = cfg.get("wikipedia", "user_agent")
    return s


def page_wikitext(cfg: ConfigParser, title: str) -> str:
    """Return the raw wikitext of one page."""
    r = _session(cfg).get(
        cfg.get("wikipedia", "api_url"),
        params={"action": "parse", "page": title, "prop": "wikitext",
                "format": "json", "formatversion": 2},
        timeout=cfg.getint("wikipedia", "timeout_seconds"),
    )
    r.raise_for_status()
    return r.json()["parse"]["wikitext"]


def page_info(cfg: ConfigParser, titles: list[str], *, views: bool = True) -> dict[str, dict]:
    """Batch-look-up titles. Returns {requested title: info}.

    info keys: title (canonical), description, photo (URL or None), views (int),
    living (bool), missing (bool). Redirects and normalised titles map back to
    the title that was asked for.
    """
    s = _session(cfg)
    out: dict[str, dict] = {}
    size = cfg.getint("wikipedia", "batch_size")
    for i in range(0, len(titles), size):
        batch = titles[i:i + size]
        props = ["pageimages", "description", "categories"] + (["pageviews"] if views else [])
        params = {
            "action": "query", "titles": "|".join(batch), "prop": "|".join(props),
            "piprop": "thumbnail", "pithumbsize": cfg.getint("birthdays", "photo_width"),
            "pilimit": "max",
            "clcategories": cfg.get("wikipedia", "living_category"), "cllimit": "max",
            "redirects": 1, "format": "json", "formatversion": 2,
        }
        if views:
            params["pvipdays"] = cfg.getint("birthdays", "pageview_days")
        pages: dict[str, dict] = {}
        alias: dict[str, str] = {}
        cont: dict = {}
        while True:
            r = s.get(cfg.get("wikipedia", "api_url"), params={**params, **cont},
                      timeout=cfg.getint("wikipedia", "timeout_seconds"))
            r.raise_for_status()
            data = r.json()
            q = data.get("query", {})
            for key in ("normalized", "redirects"):
                for m in q.get(key, []):
                    alias[m["from"]] = m["to"]
            for p in q.get("pages", []):
                cur = pages.setdefault(p["title"], {"title": p["title"], "description": None,
                                                    "photo": None, "views": 0, "living": False,
                                                    "missing": bool(p.get("missing"))})
                cur["description"] = cur["description"] or p.get("description")
                cur["photo"] = cur["photo"] or (p.get("thumbnail") or {}).get("source")
                if p.get("categories"):
                    cur["living"] = True
                if p.get("pageviews"):
                    cur["views"] = sum(v or 0 for v in p["pageviews"].values())
            if "continue" not in data:
                break
            cont = data["continue"]
        for t in batch:
            canon = alias.get(t, t.replace("_", " "))
            seen = set()
            while canon in alias and canon not in seen:
                seen.add(canon)
                canon = alias[canon]
            if canon in pages:
                out[t] = pages[canon]
    return out
