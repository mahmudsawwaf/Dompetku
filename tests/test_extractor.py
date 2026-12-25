import json
import unittest

import httpx

from dompetku.extractor import MODELS, Draft, ExtractionError, Extractor


def reply(items, finish="STOP"):
    part = {"text": json.dumps(items)}
    return httpx.Response(
        200,
        json={"candidates": [{"finishReason": finish, "content": {"parts": [part]}}]},
    )


class ExtractorTest(unittest.IsolatedAsyncioTestCase):
    async def extract(self, *responses):
        self.requests, queue = [], list(responses)

        def handler(request):
            self.requests.append(request)
            response = queue.pop(0)
            if isinstance(response, Exception):
                raise response
            return response

        extractor = Extractor("kunci-palsu", httpx.MockTransport(handler))
        return await extractor.from_text("beli kopi 25 ribu, dapat sejuta")

    async def test_banyak_transaksi(self):
        drafts = await self.extract(
            reply(
                [
                    {"kind": "keluar", "amount": 25000, "description": "Kopi"},
                    {"kind": "masuk", "amount": 1000000, "description": "Transfer"},
                ]
            )
        )
        self.assertEqual(
            drafts, [Draft("keluar", 25000, "Kopi"), Draft("masuk", 1000000, "Transfer")]
        )
        self.assertNotIn("kunci-palsu", str(self.requests[0].url))

    async def test_koreksi_mengirim_daftar_lama(self):
        def handler(request):
            sent = json.loads(json.loads(request.content)["contents"][0]["parts"][0]["text"])
            self.assertEqual(sent["koreksi"], "jadi 30 ribu")
            self.assertEqual(sent["daftar"][0]["amount"], 25000)
            return reply([{"kind": "keluar", "amount": 30000, "description": "Kopi"}])

        extractor = Extractor("kunci-palsu", httpx.MockTransport(handler))
        self.assertEqual(
            await extractor.revise([Draft("keluar", 25000, "Kopi")], "jadi 30 ribu"),
            [Draft("keluar", 30000, "Kopi")],
        )

    async def test_suara_menjadi_teks(self):
        def handler(request):
            part = json.loads(request.content)["contents"][0]["parts"][0]["inlineData"]
            self.assertEqual(part, {"mimeType": "audio/ogg", "data": "c3VhcmE="})
            return reply({"transcript": " beli  kopi "})

        extractor = Extractor("kunci-palsu", httpx.MockTransport(handler))
        self.assertEqual(await extractor.transcribe(b"suara", "audio/ogg"), "beli kopi")

    async def test_nominal_tak_wajar_dianggap_belum_jelas(self):
        for amount in (None, 0, -5000, 25000.5, "25000", True, 10**15):
            item = {"kind": "keluar", "amount": amount, "description": "Kopi"}
            with self.subTest(amount=amount):
                self.assertEqual(
                    await self.extract(reply([item])), [Draft("keluar", None, "Kopi")]
                )

    async def test_pindah_ke_model_cadangan(self):
        for failure in (
            httpx.Response(503),
            httpx.Response(429),
            httpx.ReadTimeout("lambat"),
            reply([], finish="MAX_TOKENS"),
            reply([{"kind": "curi", "amount": 1000, "description": "x"}]),
            reply({"bukan": "daftar"}),
            httpx.Response(200, json={}),
        ):
            with self.assertLogs("dompetku.extractor", "WARNING"):
                self.assertEqual(await self.extract(failure, reply([])), [])
            self.assertEqual(len(self.requests), 2)

    async def test_semua_model_gagal(self):
        with self.assertLogs("dompetku.extractor", "WARNING") as logs:
            with self.assertRaises(ExtractionError):
                await self.extract(*[httpx.Response(503)] * len(MODELS))
        self.assertNotIn("kopi", " ".join(logs.output))


if __name__ == "__main__":
    unittest.main()
