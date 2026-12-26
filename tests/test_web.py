import io
import json
import unittest

from dompetku.bot import START_TEXT, build_application
from dompetku.config import Config
from dompetku.deploy import (
    AlreadyDeployedError,
    install_webhook,
    refuse_if_deployed,
    webhook_secret,
)
from dompetku.web import Services, create_app
from tests.test_bot import OWNER_ID, TOKEN, FakeDatabase, FakeExtractor, FakeRequest

CONFIG = Config(TOKEN, OWNER_ID, "", "", "")


class WebDatabase(FakeDatabase):
    def __init__(self):
        super().__init__()
        self.claimed = set()

    def claim_update(self, key):
        new = key not in self.claimed
        self.claimed.add(key)
        return new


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


class WebTest(unittest.TestCase):
    def setUp(self):
        self.request = FakeRequest()
        services = Services(CONFIG, WebDatabase(), FakeExtractor(), self.request)
        self.app = create_app(lambda: services)

    def call(self, secret=webhook_secret(TOKEN), body=None, **environ):
        if body is None:
            message = {
                **FakeRequest.message(1),
                "text": "/start",
                "from": {"id": OWNER_ID, "is_bot": False, "first_name": "Tes"},
                "entities": [{"type": "bot_command", "offset": 0, "length": 6}],
            }
            body = json.dumps({"update_id": 1, "message": message}).encode()
        result = []
        self.app(
            {
                "REQUEST_METHOD": "POST",
                "PATH_INFO": "/telegram",
                "HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN": secret,
                "CONTENT_LENGTH": str(len(body)),
                "wsgi.input": io.BytesIO(body),
                **environ,
            },
            lambda status, headers: result.append(int(status[:3])),
        )
        return result[0]

    def test_pesan_diproses_sekali_walau_dikirim_ulang(self):
        self.assertEqual([self.call(), self.call()], [200, 200])
        self.assertEqual(self.request.sent, [START_TEXT])

    def test_pesan_palsu_ditolak(self):
        for secret in ("", "salah", "é", TOKEN):
            self.assertEqual(self.call(secret=secret), 403)
        self.assertEqual(self.request.sent, [])

    def test_alamat_lain_dan_isi_salah(self):
        self.assertEqual(self.call(REQUEST_METHOD="GET"), 404)
        self.assertEqual(self.call(PATH_INFO="/"), 404)
        self.assertEqual(self.call(body=b""), 400)
        self.assertEqual(self.call(CONTENT_LENGTH="99999999"), 400)
        with self.assertLogs("dompetku.web", "ERROR"):
            self.assertEqual(self.call(body=b"bukan json"), 500)

    def test_gangguan_tidak_membocorkan_detail(self):
        def broken():
            raise RuntimeError("sandi-palsu")

        self.app = create_app(broken)
        with self.assertLogs("dompetku.web", "ERROR") as logs:
            self.assertEqual(self.call(), 500)
        self.assertNotIn("sandi-palsu", "".join(logs.output))


class DeployTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.request = DeployRequest()
        self.app = build_application(
            CONFIG, FakeDatabase(), FakeExtractor(), self.request
        )

    async def test_pasang_webhook(self):
        url = await install_webhook(self.app, CONFIG, "https://contoh.vercel.app/")
        self.assertEqual(url, "https://contoh.vercel.app/telegram")
        self.assertEqual(self.request.webhook["url"], url)
        self.assertEqual(self.request.webhook["secret_token"], webhook_secret(TOKEN))
        with self.assertRaises(ValueError):
            await install_webhook(self.app, CONFIG, "http://contoh.vercel.app")

    async def test_laptop_menolak_jika_bot_aktif_di_server(self):
        async with self.app.bot:
            await refuse_if_deployed(self.app)
            self.request.webhook_url = "https://contoh.vercel.app/telegram"
            with self.assertRaises(AlreadyDeployedError):
                await refuse_if_deployed(self.app)


if __name__ == "__main__":
    unittest.main()
