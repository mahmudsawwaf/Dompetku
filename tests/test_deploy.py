import asyncio
import json
import socket
import unittest

import httpx

from dompetku.bot import START_TEXT, build_application
from dompetku.config import Config
from dompetku.deploy import AlreadyDeployedError, refuse_if_deployed, webhook_settings
from tests.test_bot import OWNER_ID, TOKEN, FakeDatabase, FakeExtractor, FakeRequest


class DeployRequest(FakeRequest):
    webhook_url = ""

    async def do_request(self, url, method, request_data=None, **kwargs):
        if url.endswith("/getWebhookInfo"):
            info = {
                "url": self.webhook_url,
                "has_custom_certificate": False,
                "pending_update_count": 0,
            }
            return 200, json.dumps({"ok": True, "result": info}).encode()
        if url.endswith("/setWebhook"):
            self.webhook = request_data.parameters
            return 200, b'{"ok": true, "result": true}'
        return await super().do_request(url, method, request_data, **kwargs)


class DeployTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.request = DeployRequest()
        config = Config(TOKEN, OWNER_ID, "", "", "")
        self.app = build_application(
            config, FakeDatabase(), FakeExtractor(), self.request
        )
        await self.app.initialize()
        self.addAsyncCleanup(self.app.shutdown)

    def test_di_laptop_tidak_memakai_webhook(self):
        self.assertIsNone(webhook_settings({}, TOKEN))

    async def test_laptop_menolak_jika_bot_aktif_di_server(self):
        await refuse_if_deployed(self.app)
        self.request.webhook_url = "https://contoh.onrender.com/telegram"
        with self.assertRaises(AlreadyDeployedError):
            await refuse_if_deployed(self.app)

    async def test_webhook_hanya_menerima_pesan_dari_telegram(self):
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        env = {"RENDER_EXTERNAL_URL": "https://contoh.onrender.com", "PORT": str(port)}
        settings = webhook_settings(env, TOKEN)
        secret = settings["secret_token"]
        self.assertNotIn(TOKEN, str(settings))

        await self.app.start()
        await self.app.updater.start_webhook(**{**settings, "listen": "127.0.0.1"})
        try:
            self.assertEqual(
                self.request.webhook["url"], "https://contoh.onrender.com/telegram"
            )
            message = {
                **FakeRequest.message(1),
                "text": "/start",
                "from": {"id": OWNER_ID, "is_bot": False, "first_name": "Tes"},
                "entities": [{"type": "bot_command", "offset": 0, "length": 6}],
            }
            update = {"update_id": 1, "message": message}
            header = "X-Telegram-Bot-Api-Secret-Token"
            async with httpx.AsyncClient(trust_env=False) as client:
                url = f"http://127.0.0.1:{port}/telegram"
                for headers in ({}, {header: "salah"}):
                    response = await client.post(url, json=update, headers=headers)
                    self.assertEqual(response.status_code, 403)
                response = await client.post(url, json=update, headers={header: secret})
                self.assertEqual(response.status_code, 200)
            async with asyncio.timeout(5):
                while not self.request.sent:
                    await asyncio.sleep(0.01)
            self.assertEqual(self.request.sent, [START_TEXT])
        finally:
            await self.app.updater.stop()
            await self.app.stop()


if __name__ == "__main__":
    unittest.main()
