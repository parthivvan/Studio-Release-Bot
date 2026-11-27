import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import bot


def make_entry(vid, idx, is_short=False):
    url = f"https://www.youtube.com/shorts/{vid}" if is_short else f"https://www.youtube.com/watch?v={vid}"
    return (
        f'<entry><yt:videoId>{vid}</yt:videoId>'
        f'<title>Video {vid} &amp; more</title>'
        f'<link rel="alternate" href="{url}"/>'
        f'<published>2026-11-{idx + 1:02d}T10:00:00+00:00</published>'
        f'<media:group><media:thumbnail url="https://i.ytimg.com/vi/{vid}/hq.jpg"/>'
        f'<media:description>desc {vid}</media:description></media:group></entry>'
    )


def feed(*items):
    entries = "".join(
        make_entry(item[0], n, is_short=item[1]) if isinstance(item, tuple) else make_entry(item, n)
        for n, item in enumerate(items)
    )
    return (
        f'<feed xmlns="http://www.w3.org/2005/Atom" '
        f'xmlns:yt="http://www.youtube.com/xml/schemas/2015" '
        f'xmlns:media="http://search.yahoo.com/mrss/">'
        f'<author><name>Test Studio</name></author>{entries}</feed>'
    ).encode("utf-8")


class BotTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.orig_root = bot.ROOT
        self.orig_fetch = bot.fetch
        self.orig_dests = bot.destinations
        bot.ROOT = self.tmp
        (self.tmp / "channels.json").write_text(
            json.dumps({"site_title": "T", "channels": [{"channel_id": "UCx"}]}),
            encoding="utf-8",
        )
        self.sent = []
        bot.destinations = lambda ch=None: [("mock", self.sent.append)]
        self.xml = feed("aaa", "bbb")
        bot.fetch = lambda url: self.xml

    def tearDown(self):
        bot.ROOT = self.orig_root
        bot.fetch = self.orig_fetch
        bot.destinations = self.orig_dests

    def test_parse_and_shorts_flag(self):
        v = bot.parse_feed(feed("aaa", ("sss", True)))
        self.assertEqual((v[0]["id"], v[0]["title"], v[0]["author"]), ("aaa", "Video aaa & more", "Test Studio"))
        self.assertFalse(v[0]["is_short"])
        self.assertTrue(v[1]["is_short"])

    def test_first_run_seeds_silently_then_posts_only_new(self):
        bot.run()
        self.assertEqual(self.sent, [])
        self.xml = feed("aaa", "bbb", "ccc")
        bot.run()
        self.assertEqual([v["id"] for v in self.sent], ["ccc"])
        bot.run()
        self.assertEqual(len(self.sent), 1)
        self.assertIn("ccc", (self.tmp / "docs" / "index.html").read_text(encoding="utf-8"))

    def test_partial_failure_retries_only_failed_destination(self):
        bot.run()
        self.xml = feed("aaa", "bbb", "ccc")
        discord_posts, tg_posts = [], []

        def tg_boom(v):
            raise RuntimeError("telegram down")

        bot.destinations = lambda ch=None: [("discord", discord_posts.append), ("telegram", tg_boom)]
        bot.run()
        self.assertEqual([v["id"] for v in discord_posts], ["ccc"])

        bot.destinations = lambda ch=None: [("discord", discord_posts.append), ("telegram", tg_posts.append)]
        bot.run()
        self.assertEqual([v["id"] for v in discord_posts], ["ccc"])  # no duplicate Discord post
        self.assertEqual([v["id"] for v in tg_posts], ["ccc"])

    def test_backfill(self):
        bot.run(backfill=1)
        self.assertEqual(len(self.sent), 1)

    def test_shorts_filtered_by_default_and_configurable(self):
        self.xml = feed("aaa")
        bot.run()
        self.xml = feed("aaa", ("sss", True), "bbb")
        bot.run()
        self.assertEqual([v["id"] for v in self.sent], ["bbb"])

        self.sent.clear()
        (self.tmp / "channels.json").write_text(
            json.dumps({"site_title": "T", "channels": [{"channel_id": "UCx", "include_shorts": True}]}),
            encoding="utf-8",
        )
        bot.run()
        self.assertEqual([v["id"] for v in self.sent], ["sss"])

    def test_dry_run_does_not_write_state_or_docs(self):
        bot.run(dry=True, backfill=1)
        self.assertFalse((self.tmp / "state.json").exists())
        self.assertFalse((self.tmp / "docs" / "index.html").exists())

    def test_per_channel_routing(self):
        bot.destinations = self.orig_dests
        os.environ["DISCORD_WEBHOOK_URL"] = "https://discord.example/default"
        os.environ["DISCORD_WEBHOOK_ALT"] = "https://discord.example/alt"
        os.environ["TELEGRAM_BOT_TOKEN"] = "tok"
        os.environ["TELEGRAM_CHAT_ID"] = "@default_tg"
        try:
            dests = dict(bot.destinations({"discord_webhook_env": "DISCORD_WEBHOOK_ALT", "telegram_chat_id": "@alt_tg"}))
            self.assertIn("discord:DISCORD_WEBHOOK_ALT", dests)
            self.assertIn("telegram:@alt_tg", dests)
        finally:
            for k in ("DISCORD_WEBHOOK_URL", "DISCORD_WEBHOOK_ALT", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
                os.environ.pop(k, None)


if __name__ == "__main__":
    unittest.main()
