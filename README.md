# Studio Release Bot

An automated, zero-dependency release distribution pipeline that monitors YouTube channels via public Atom/RSS feeds and delivers new uploads in real time to **Discord**, **Telegram**, and a self-updating **Static Release Portal** (`docs/index.html`).

Designed for **zero operational cost**, **fault tolerance**, and **drop-in deployment** across GitHub Actions, Docker, and VPS environments using only the Python 3.12 standard library.

---

## Architecture

```mermaid
flowchart LR
    YT["YouTube Atom Feeds<br/>(No API Key / No Quota)"] --> Parse["Feed Parser &<br/>Shorts Filter"]
    Config["channels.json + .env"] --> Parse
    State[("state.json<br/>seen + per-dest delivered")] <--> Engine["Core Dispatcher<br/>(One-shot or --interval)"]
    Parse --> Engine
    Engine -->|"Rich Embed + 429 Backoff"| Discord["Discord Webhooks"]
    Engine -->|"HTML-Escaped Message"| Telegram["Telegram Bot API"]
    Engine -->|"Static Site Generator"| Pages["docs/index.html<br/>(GitHub Pages)"]
```

---

## Engineering Highlights

| Capability | Implementation |
| :--- | :--- |
| **Zero-Dependency Core** | Built strictly on Python's standard library (`urllib`, `xml.etree.ElementTree`, `json`, `threading`, `signal`, `unittest`) — zero `pip` supply-chain risk and instant cold starts. |
| **Partial-Failure Recovery** | Tracks per-destination delivery in `state.json` (`delivered[video_id]`). If Discord succeeds and Telegram fails, the next run retries **only** Telegram — eliminating duplicate posts. |
| **Back-Catalogue Protection** | Automatically seeds `state.json` silently on the first run (with an explicit `--backfill N` opt-in) so new deployments never flood community channels. |
| **Rate-Limit & Fault Isolation** | Honours HTTP `429 retry_after` headers from Discord/Telegram, applies exponential backoff on transient `URLError`s, and isolates feed errors per channel. |
| **Multi-Tenant Channel Routing** | Supports per-channel `discord_webhook_env` and `telegram_chat_id` overrides, plus global/per-channel YouTube Shorts filtering (`include_shorts`). |
| **Graceful Daemon Lifecycle** | Supports both serverless cron (GitHub Actions) and continuous `--interval` polling with clean `SIGINT`/`SIGTERM` shutdown via `threading.Event`. |
| **Security & Output Hygiene** | Escapes all dynamic content (`html.escape`) in generated HTML and Telegram payloads, uses `youtube-nocookie.com` embeds, and isolates credentials via `.env` / GitHub Secrets. |

---

## Quick Start

### 1. Resolve a YouTube Channel ID
```bash
python bot.py --resolve https://www.youtube.com/@yourchannel
```

### 2. Configure Channels & Credentials
Add the resolved `UC...` ID to `channels.json` and create your `.env` from the template:
```bash
cp .env.example .env
```
Set `DISCORD_WEBHOOK_URL` and/or `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID` in `.env`.

### 3. Verify & Run
```bash
# Preview what would be posted without sending messages or modifying state
python bot.py --dry-run

# First run: seed state and optionally announce the latest N videos
python bot.py --backfill 1

# Subsequent one-shot runs (cron / GitHub Actions)
python bot.py

# Continuous polling mode (local / VPS)
python -u bot.py --interval 15
```

---

## Configuration (`channels.json`)

```json
{
  "site_title": "Studio Releases",
  "include_shorts": false,
  "channels": [
    {
      "name": "My Studio Channel",
      "channel_id": "UCxxxxxxxxxxxxxxxxxxxxxx",
      "include_shorts": false,
      "discord_webhook_env": "DISCORD_WEBHOOK_URL",
      "telegram_chat_id": ""
    }
  ]
}
```

- `include_shorts` *(optional, default `false`)*: Filters out `/shorts/` URLs globally or per channel.
- `discord_webhook_env` *(optional, default `DISCORD_WEBHOOK_URL`)*: Name of the environment variable holding the Discord webhook for that channel.
- `telegram_chat_id` *(optional)*: Overrides the global `TELEGRAM_CHAT_ID` for that channel.
- Set `"discord": false` or `"telegram": false` on any channel entry to disable that destination.

---

## Deployment Options

### Option 1: GitHub Actions + GitHub Pages (Free Serverless)
1. Push this repository to GitHub.
2. Add `DISCORD_WEBHOOK_URL` (and optionally `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`) under **Settings → Secrets and variables → Actions**.
3. Enable **Settings → Pages** from branch `main`, folder `/docs`.
4. [`.github/workflows/bot.yml`](.github/workflows/bot.yml) runs every 15 minutes (`*/15 * * * *`), posts new releases, and commits updated `state.json` and `docs/index.html`.

### Option 2: Docker
```bash
cp .env.example .env
docker compose up -d --build
```
The container runs `python:3.12-slim` with unbuffered logs and mounts `channels.json`, `state.json`, and `docs/` for persistent state across restarts.

---

## Testing

The test suite (`tests/test_bot.py`) uses `unittest` with mocked HTTP and destination adapters to verify:
- Atom XML parsing & YouTube Shorts detection
- First-run silent seeding & duplicate prevention
- Partial-failure retry without duplicate posts
- `--backfill N` and `--dry-run` isolation
- Per-channel Shorts filtering & destination routing

Run all tests:
```bash
python -m unittest discover -s tests -v
```
