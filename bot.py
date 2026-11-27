#!/usr/bin/env python3
"""Studio release bot.

Watches YouTube channels through their public RSS feeds (no API key), posts new uploads to
Discord and/or Telegram, and rebuilds a static release page in docs/ (GitHub Pages ready).
Python standard library only.
"""
import argparse
import html
import json
import os
import re
import signal
import sys
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).parent
FEED = "https://www.youtube.com/feeds/videos.xml?channel_id={}"
UA = "Mozilla/5.0 (studio-release-bot)"
NS = {
    "a": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "m": "http://search.yahoo.com/mrss/",
}


def load_env(env_path=None):
    """Load key=value pairs from .env into os.environ without overwriting existing vars."""
    p = Path(env_path) if env_path else (ROOT / ".env")
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in ('"', "'"):
            v = v[1:-1]
        os.environ.setdefault(k.strip(), v)


def http(url, data=None, retries=3):
    """Perform an HTTP GET or JSON POST with retry and 429 rate-limit handling."""
    headers = {"User-Agent": UA}
    body = None
    if data is not None:
        body = json.dumps(data).encode("utf-8")
        headers["Content-Type"] = "application/json"
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, data=body, headers=headers)
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < retries - 1:
                try:
                    j = json.loads(e.read())
                    wait = float(j.get("retry_after") or j.get("parameters", {}).get("retry_after") or 2)
                except Exception:
                    wait = 2.0
                time.sleep(min(wait, 30.0))
                continue
            raise
        except urllib.error.URLError:
            if attempt == retries - 1:
                raise
            time.sleep(2 ** attempt)


fetch = http  # separate name so tests can swap it


def parse_feed(xml_bytes):
    """Parse a YouTube Atom XML feed into a list of video dicts."""
    root = ET.fromstring(xml_bytes)
    author = root.findtext("a:author/a:name", "", NS)
    videos = []
    for e in root.findall("a:entry", NS):
        vid = e.findtext("yt:videoId", "", NS)
        link = e.find("a:link", NS)
        thumb = e.find("m:group/m:thumbnail", NS)
        url = link.get("href") if link is not None else f"https://www.youtube.com/watch?v={vid}"
        videos.append({
            "id": vid,
            "author": author,
            "title": e.findtext("a:title", "", NS),
            "url": url,
            "published": e.findtext("a:published", "", NS),
            "thumb": thumb.get("url") if thumb is not None else f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
            "desc": (e.findtext("m:group/m:description", "", NS) or "").strip(),
            "is_short": "/shorts/" in url,
        })
    return videos


def short(s, n):
    """Collapse whitespace and truncate string s to at most n characters."""
    s = " ".join(s.split())
    return s if len(s) <= n else s[: n - 1] + "…"


def post_discord(v, webhook_url=None):
    """Send a rich embed notification to a Discord webhook."""
    url = webhook_url or os.environ["DISCORD_WEBHOOK_URL"]
    embed = {
        "title": short(v["title"], 256),
        "url": v["url"],
        "description": short(v["desc"], 300),
        "color": 0xFF5A3C,
        "image": {"url": v["thumb"]},
        "author": {"name": v["author"]},
        "timestamp": v["published"],
    }
    http(url, {"content": f"🎬 New release from **{v['author']}**", "embeds": [embed]})


def post_telegram(v, bot_token=None, chat_id=None):
    """Send an HTML-formatted notification to a Telegram chat or channel."""
    token = bot_token or os.environ["TELEGRAM_BOT_TOKEN"]
    target = chat_id or os.environ["TELEGRAM_CHAT_ID"]
    e = html.escape
    text = f'🎬 <b>{e(v["author"])}</b>\n<a href="{e(v["url"], quote=True)}">{e(v["title"])}</a>'
    http(
        f"https://api.telegram.org/bot{token}/sendMessage",
        {"chat_id": target, "text": text, "parse_mode": "HTML"},
    )


def destinations(ch=None):
    """Return a list of (dest_key, send_fn) pairs configured for a channel."""
    ch = ch or {}
    dests = []
    if ch.get("discord") is not False:
        env_name = ch.get("discord_webhook_env") or "DISCORD_WEBHOOK_URL"
        webhook = os.getenv(env_name)
        if webhook:
            dests.append((f"discord:{env_name}", lambda v, u=webhook: post_discord(v, u)))
    if ch.get("telegram") is not False:
        token = os.getenv("TELEGRAM_BOT_TOKEN")
        chat_id = ch.get("telegram_chat_id") or os.getenv("TELEGRAM_CHAT_ID")
        if token and chat_id:
            dests.append((f"telegram:{chat_id}", lambda v, t=token, c=chat_id: post_telegram(v, t, c)))
    return dests


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>@TITLE@</title>
<style>:root{color-scheme:dark}body{margin:0;background:#0e0e12;color:#ececf1;font:16px/1.5 system-ui,sans-serif}
main{max-width:960px;margin:0 auto;padding:32px 16px 64px}h1{margin:0 0 20px}
.hero iframe{width:100%;aspect-ratio:16/9;border:0;border-radius:12px;background:#000}
.hero h2{margin:12px 0 0}.hero p,.card span{color:#9a9aab;margin:2px 0}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:16px;margin-top:28px}
.card{display:block;background:#17171e;border:1px solid #2a2a36;border-radius:12px;padding:10px;color:inherit;text-decoration:none}
.card img{width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:8px}.card b{display:block;margin-top:8px}
footer{margin-top:40px;color:#9a9aab;font-size:13px}</style></head><body><main>
<h1>@TITLE@</h1>@HERO@<div class="grid">@CARDS@</div>
<footer>Updated automatically by studio-release-bot · @STAMP@</footer></main></body></html>"""


def build_site(videos, title):
    """Generate static docs/index.html with the latest video embedded and a grid of recent ones."""
    e = html.escape
    hero = ""
    if videos:
        f = videos[0]
        hero = (
            f'<div class="hero"><iframe src="https://www.youtube-nocookie.com/embed/{e(f["id"])}" '
            f'title="{e(f["title"])}" allowfullscreen loading="lazy"></iframe>'
            f'<h2>{e(f["title"])}</h2><p>{e(f["author"])} · {e(f["published"][:10])}</p></div>'
        )
    cards = "".join(
        f'<a class="card" href="{e(v["url"])}"><img src="{e(v["thumb"])}" alt="" loading="lazy">'
        f'<b>{e(v["title"])}</b><span>{e(v["author"])} · {e(v["published"][:10])}</span></a>'
        for v in videos[1:]
    )
    out = (
        PAGE.replace("@TITLE@", e(title))
        .replace("@HERO@", hero)
        .replace("@CARDS@", cards)
        .replace("@STAMP@", time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()))
    )
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "index.html").write_text(out, encoding="utf-8")


def run(dry=False, backfill=0, config_path=None, state_path=None):
    """Fetch feeds, post unseen videos to configured destinations, and update state/site."""
    cfg_file = Path(config_path) if config_path else (ROOT / "channels.json")
    cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
    sp = Path(state_path) if state_path else (ROOT / "state.json")
    raw_state = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else {}
    first = (not sp.exists()) or (
        not raw_state.get("seen") and not raw_state.get("videos") and not raw_state.get("delivered")
    )
    seen = dict.fromkeys(raw_state.get("seen", []))
    delivered = {k: list(v) for k, v in raw_state.get("delivered", {}).items()}
    known = {v["id"]: v for v in raw_state.get("videos", [])}

    global_shorts = bool(cfg.get("include_shorts", False))
    fresh = []
    for ch in cfg.get("channels", []):
        cid = (ch.get("channel_id") or "").strip()
        if not cid or cid == "PASTE_UC_CHANNEL_ID_HERE":
            print(f"! skipping unconfigured channel: {ch.get('name', 'unnamed')}", file=sys.stderr)
            continue
        try:
            vids = parse_feed(fetch(FEED.format(cid)))
        except Exception as ex:  # one bad channel must not stop the others
            print(f"! {ch.get('name', cid)}: {ex}", file=sys.stderr)
            continue

        include_shorts = bool(ch.get("include_shorts", global_shorts))
        ch_dests = destinations(ch)
        for v in vids:
            if not include_shorts and v.get("is_short"):
                continue
            if ch.get("name"):
                v["author"] = ch["name"]
            known[v["id"]] = v
            if v["id"] not in seen:
                fresh.append((v, ch_dests))

    fresh.sort(key=lambda item: item[0]["published"])
    to_post = fresh
    if first:  # first run: don't spam the channel with the whole back catalogue
        to_post = fresh[-backfill:] if backfill > 0 else []
        to_post_ids = {item[0]["id"] for item in to_post}
        for v, _ in fresh:
            if v["id"] not in to_post_ids:
                seen[v["id"]] = None

    posted = 0
    for v, dests in to_post:
        if dry:
            dest_names = ", ".join(name for name, _ in dests) or "none"
            print(f"[dry-run] would post ({dest_names}): {v['title']} {v['url']}")
            continue
        if not dests:
            print("! no destination configured (set DISCORD_WEBHOOK_URL or Telegram vars)", file=sys.stderr)
            continue

        vid_delivered = delivered.setdefault(v["id"], [])
        all_ok = True
        for dest_key, send in dests:
            if dest_key in vid_delivered:
                continue
            try:
                send(v)
                vid_delivered.append(dest_key)
            except Exception as ex:
                all_ok = False
                print(f"! post failed for {v['id']} ({dest_key}): {ex}", file=sys.stderr)

        if all_ok:
            seen[v["id"]] = None
            delivered.pop(v["id"], None)
            posted += 1
        time.sleep(1)

    if dry:
        return posted

    videos = sorted(known.values(), key=lambda v: v["published"], reverse=True)[:24]
    payload = {
        "seen": list(seen)[-1000:],
        "delivered": delivered,
        "videos": videos,
    }
    sp.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    build_site(videos, cfg.get("site_title", "Releases"))
    print(f"done: {len(fresh)} new, {posted} posted, {len(videos)} on page")
    return posted


def resolve(url):
    """Extract the UC... YouTube channel ID from a channel or @handle URL."""
    page = http(url).decode("utf-8", "ignore")
    m = re.search(r'"(?:externalId|channelId)":"(UC[\w-]{22})"', page) or re.search(r"channel_id=(UC[\w-]{22})", page)
    print(m.group(1) if m else "Could not find a channel id; open the channel > About > Share > Copy channel ID")


def watch(interval_minutes, **run_kwargs):
    """Run continuously every interval_minutes until SIGINT/SIGTERM."""
    stop = threading.Event()

    def handle_signal(signum, _frame):
        print(f"received signal {signum}, shutting down...", file=sys.stderr)
        stop.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, handle_signal)

    print(f"watching every {interval_minutes} minute(s)...")
    while not stop.is_set():
        try:
            run(**run_kwargs)
        except Exception as ex:
            print(f"! run error: {ex}", file=sys.stderr)
        stop.wait(interval_minutes * 60)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="print what would be posted; send nothing, save nothing")
    ap.add_argument("--backfill", type=int, default=0, metavar="N", help="on the very first run, also post the N newest videos")
    ap.add_argument("--resolve", metavar="URL", help="find the channel id for a youtube.com/@handle URL")
    ap.add_argument("--interval", type=float, default=0, metavar="MINUTES", help="poll continuously every N minutes")
    ap.add_argument("--config", metavar="PATH", help="path to channels.json")
    ap.add_argument("--state", metavar="PATH", help="path to state.json")
    a = ap.parse_args()
    load_env()
    if a.resolve:
        resolve(a.resolve)
    elif a.interval > 0:
        watch(a.interval, dry=a.dry_run, backfill=a.backfill, config_path=a.config, state_path=a.state)
    else:
        run(dry=a.dry_run, backfill=a.backfill, config_path=a.config, state_path=a.state)
