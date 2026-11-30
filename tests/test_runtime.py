"""Verify the HTTP listener and bot lifecycle share one real running process."""
import asyncio
import os
import unittest
from unittest.mock import patch

import aiohttp
from aiohttp import web

from rakmarket.app import create_app
from rakmarket.config import Config
from rakmarket.release import RELEASE

DSN = os.environ.get("TEST_DATABASE_URL")


@unittest.skipUnless(DSN, "set TEST_DATABASE_URL to a dedicated test database")
class RuntimeTest(unittest.IsolatedAsyncioTestCase):
    async def test_http_listener_and_bot_start_together(self):
        bot_started = asyncio.Event()
        payments_started = asyncio.Event()

        async def fake_bot(bot):
            bot_started.set()
            await asyncio.Event().wait()

        async def fake_payments(app):
            payments_started.set()
            await asyncio.Event().wait()

        cfg = Config("123:test-token", "test-token", DSN,
                     "https://rakmarket.bothost.tech", 3000, True, frozenset({99}), False)

        with patch("rakmarket.app.Bot.run", new=fake_bot), patch("rakmarket.app.poll_deposits", new=fake_payments):
            app = create_app(cfg)
            runner = web.AppRunner(app)
            await runner.setup()
            try:
                # Real TCP listener, not a mocked request; use an ephemeral port in tests.
                site = web.TCPSite(runner, "0.0.0.0", 0)
                await site.start()
                port = site._server.sockets[0].getsockname()[1]
                await asyncio.wait_for(bot_started.wait(), timeout=2)
                await asyncio.wait_for(payments_started.wait(), timeout=2)
                async with aiohttp.ClientSession() as client:
                    base = f"http://127.0.0.1:{port}"
                    for path in ("/health", "/api/health"):
                        async with client.get(base + path) as resp:
                            self.assertEqual(resp.status, 200)
                            self.assertEqual((await resp.json())["release"], RELEASE)
                    async with client.get(base + "/") as resp:
                        self.assertEqual(resp.status, 200)
                        self.assertIn(RELEASE, await resp.text())
                    for path in ("/assets/style.css","/assets/app.js","/assets/icons.svg",
                                 "/assets/backgrounds/market.webp"):
                        async with client.get(base+path) as resp:
                            self.assertEqual(resp.status,200,path)
                            self.assertTrue(await resp.read(),path)
            finally:
                await runner.cleanup()
