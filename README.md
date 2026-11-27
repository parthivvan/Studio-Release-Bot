# Studio Release Bot

Posts new uploads from your YouTube channel(s) to **Discord** (rich embeds) and/or **Telegram** (HTML messages), and maintains a static **release page** (`docs/index.html`) with the latest video embedded and a grid of recent uploads.

- **Zero dependencies**: Python 3.12 standard library only (no YouTube API key required — uses public YouTube Atom RSS feeds).
- **Shorts filtering**: Skips YouTube Shorts (`/shorts/`) by default; configurable globally or per channel.
- **Per-channel routing**: Route different YouTube channels to different Discord webhooks or Telegram chats.
- **Duplicate-safe**: Tracks per-destination delivery in `state.json` so partial failures retry only the failed destination.
- **Run anywhere**: GitHub Actions (free cron + GitHub Pages), local/VPS `--interval` polling, or Docker.

## Quick start

```bash
# 1. Find your YouTube channel UC... ID from a @handle URL
python bot.py --resolve https://www.youtube.com/@yourchannel

# 2. Add the channel ID to channels.json, then copy .env.example to .env and add your secrets
cp .env.example .env

# 3. Preview what would be posted without sending or saving state
python bot.py --dry-run

# 4. First run (seeds state silently; use --backfill 1 to also announce the newest video)
python bot.py --backfill 1

# 5. Normal one-shot run
python bot.py

# 6. Run unit tests
python -m unittest discover -s tests -v
```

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

- `include_shorts` (optional, default `false`): Set `true` to announce YouTube Shorts.
- `discord_webhook_env` (optional, default `DISCORD_WEBHOOK_URL`): Environment variable name containing the Discord webhook URL for this channel.
- `telegram_chat_id` (optional): Overrides `TELEGRAM_CHAT_ID` for this channel.
- Set `"discord": false` or `"telegram": false` on a channel entry to disable that destination for it.

## Deployment

### 1. GitHub Actions + GitHub Pages (Free)
1. Push this repository to GitHub.
2. Go to **Settings > Secrets and variables > Actions** and add `DISCORD_WEBHOOK_URL` (and `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` if used).
3. Go to **Settings > Pages**, set **Deploy from a branch** (`main`, folder `/docs`).
4. Go to **Actions > release-bot > Run workflow**. Afterwards, `.github/workflows/bot.yml` checks every 15 minutes and updates `state.json` and `docs/index.html`.

### 2. Local / VPS Continuous Runner
Run in polling mode (checks every 15 minutes and handles `SIGINT`/`SIGTERM` cleanly):
```bash
python -u bot.py --interval 15
```

### 3. Docker
```bash
cp .env.example .env   # fill in your Discord/Telegram credentials
docker compose up -d --build
```
