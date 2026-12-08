"""Testes do cliente da TikTok Content Posting API (modo rascunho / inbox). Sem rede: HTTP simulado."""

from __future__ import annotations

import hashlib
import json
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from tiktok_client import (
    MAX_SINGLE_UPLOAD,
    TikTokError,
    TikTokUploader,
    build_authorize_url,
    chunk_plan,
    pkce_pair,
)

MB = 1024 * 1024


class FakeHttp:
    """Registra as chamadas e devolve respostas programadas, em ordem."""

    def __init__(self, responses: list[tuple[int, dict | bytes]]) -> None:
        self.responses = list(responses)
        self.calls: list[dict] = []

    def __call__(self, method, url, headers=None, data=None):
        self.calls.append({"method": method, "url": url, "headers": headers or {}, "data": data})
        status, body = self.responses.pop(0)
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        return status, {}, raw


class TestPkceAndAuthorizeUrl(unittest.TestCase):
    def test_challenge_is_hex_sha256_of_verifier(self) -> None:
        verifier, challenge = pkce_pair()
        self.assertTrue(43 <= len(verifier) <= 128)
        self.assertEqual(challenge, hashlib.sha256(verifier.encode()).hexdigest())

    def test_authorize_url_params(self) -> None:
        url = build_authorize_url("ck123", "http://localhost:3455/callback/", "st", "chal", ["video.upload"])
        q = parse_qs(urlparse(url).query)
        self.assertTrue(url.startswith("https://www.tiktok.com/v2/auth/authorize/?"))
        self.assertEqual(q["client_key"], ["ck123"])
        self.assertEqual(q["response_type"], ["code"])
        self.assertEqual(q["scope"], ["video.upload"])
        self.assertEqual(q["redirect_uri"], ["http://localhost:3455/callback/"])
        self.assertEqual(q["code_challenge_method"], ["S256"])


class TestChunkPlan(unittest.TestCase):
    def test_small_file_single_chunk(self) -> None:
        size, ranges = chunk_plan(555_399)
        self.assertEqual(size, 555_399)
        self.assertEqual(ranges, [(0, 555_398)])

    def test_between_5_and_10_mb_single_chunk(self) -> None:
        size, ranges = chunk_plan(7 * MB)
        self.assertEqual(ranges, [(0, 7 * MB - 1)])

    def test_large_file_merges_trailing_bytes_into_last_chunk(self) -> None:
        # Acima de 64 MB: pedaços de 10.000.000; os 123 bytes finais entram no último pedaço
        size, ranges = chunk_plan(130_000_123, preferred_chunk=10_000_000)
        self.assertEqual(size, 10_000_000)
        self.assertEqual(len(ranges), 13)
        self.assertEqual(ranges[-1], (120_000_000, 130_000_122))
        self.assertEqual(sum(e - s + 1 for s, e in ranges), 130_000_123)

    def test_max_single_upload_constant(self) -> None:
        self.assertEqual(MAX_SINGLE_UPLOAD, 64 * MB)


class TestUploader(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.video = self.base / "v.mp4"
        self.video.write_bytes(b"x" * 1000)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _save_token(self, expires_in: int = 7200) -> None:
        (self.base / "tiktok_token.json").write_text(
            json.dumps({
                "access_token": "act.old",
                "refresh_token": "rft.old",
                "open_id": "u1",
                "scope": "video.upload",
                "expires_at": time.time() + expires_in,
                "refresh_expires_at": time.time() + 86400 * 100,
            }),
            encoding="utf-8",
        )

    def test_upload_draft_init_and_put(self) -> None:
        self._save_token()
        http = FakeHttp([
            (200, {"data": {"publish_id": "v_inbox_file~1", "upload_url": "https://up.example/video/?id=1"},
                   "error": {"code": "ok"}}),
            (201, b""),
        ])
        up = TikTokUploader(self.base, "ck", "cs", http=http)
        self.assertEqual(up.upload_draft(self.video), "v_inbox_file~1")

        init = http.calls[0]
        self.assertEqual(init["method"], "POST")
        self.assertEqual(init["url"], "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/")
        self.assertEqual(init["headers"]["Authorization"], "Bearer act.old")
        body = json.loads(init["data"])
        self.assertEqual(body["source_info"], {"source": "FILE_UPLOAD", "video_size": 1000,
                                               "chunk_size": 1000, "total_chunk_count": 1})
        put = http.calls[1]
        self.assertEqual(put["method"], "PUT")
        self.assertEqual(put["url"], "https://up.example/video/?id=1")
        self.assertEqual(put["headers"]["Content-Range"], "bytes 0-999/1000")
        self.assertEqual(put["headers"]["Content-Type"], "video/mp4")
        self.assertEqual(len(put["data"]), 1000)

    def test_expired_token_is_refreshed_and_rotated(self) -> None:
        self._save_token(expires_in=10)  # vence em 10s: renova antes
        http = FakeHttp([
            (200, {"access_token": "act.new", "refresh_token": "rft.new", "expires_in": 7200,
                   "refresh_expires_in": 15552000, "open_id": "u1", "scope": "video.upload"}),
            (200, {"data": {"status": "SEND_TO_USER_INBOX"}, "error": {"code": "ok"}}),
        ])
        up = TikTokUploader(self.base, "ck", "cs", http=http)
        self.assertEqual(up.fetch_status("p1")["status"], "SEND_TO_USER_INBOX")
        refresh = parse_qs(http.calls[0]["data"].decode())
        self.assertEqual(refresh["grant_type"], ["refresh_token"])
        self.assertEqual(refresh["refresh_token"], ["rft.old"])
        saved = json.loads((self.base / "tiktok_token.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["refresh_token"], "rft.new")
        self.assertEqual(http.calls[1]["headers"]["Authorization"], "Bearer act.new")

    def test_api_error_raises_with_code(self) -> None:
        self._save_token()
        http = FakeHttp([(403, {"data": {}, "error": {"code": "spam_risk_too_many_pending_share",
                                                       "message": "cap"}})])
        up = TikTokUploader(self.base, "ck", "cs", http=http)
        with self.assertRaises(TikTokError) as ctx:
            up.upload_draft(self.video)
        self.assertEqual(ctx.exception.code, "spam_risk_too_many_pending_share")

    def test_requires_credentials_and_token(self) -> None:
        up = TikTokUploader(self.base, "", "")
        self.assertFalse(up.is_configured())
        self.assertFalse(up.has_token())


if __name__ == "__main__":
    unittest.main()
