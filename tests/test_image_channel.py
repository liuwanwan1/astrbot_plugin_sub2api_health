"""Tests for the dedicated image-generation channel."""

from __future__ import annotations

import base64
import json
import sys
import unittest
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from client import ChannelRow, SiteReport, Sub2APIError  # noqa: E402
from image_channel import (  # noqa: E402
    ImageChannel,
    build_image_prompt,
    generate_status_image,
    image_generations_endpoint,
    parse_image_channel,
)

TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _report() -> SiteReport:
    return SiteReport(
        site_name="deponia.me",
        base_url="https://www.deponia.me",
        online=True,
        monitor_enabled=True,
        monitor_mode="v2",
        overall="需关注(53)",
        time_range="90m",
        success_rate=0.53,
        latency_ms=2582,
        dashboard_rows=[
            ChannelRow(
                title="openai / Plus 特惠分组 / gpt-5.6-sol",
                status="异常(12)",
                group="Plus 特惠分组",
                model="gpt-5.6-sol",
                latency_ms=8200,
                availability=0.0,
            )
        ],
    )


class EndpointTests(unittest.TestCase):
    def test_origin(self):
        self.assertEqual(
            image_generations_endpoint("https://www.deponia.me"),
            "https://www.deponia.me/v1/images/generations",
        )

    def test_v1_root(self):
        self.assertEqual(
            image_generations_endpoint("https://www.deponia.me/v1"),
            "https://www.deponia.me/v1/images/generations",
        )

    def test_full_path(self):
        self.assertEqual(
            image_generations_endpoint("https://www.deponia.me/v1/images/generations"),
            "https://www.deponia.me/v1/images/generations",
        )

    def test_custom_prefix(self):
        self.assertEqual(
            image_generations_endpoint("https://gw.example.com/openai"),
            "https://gw.example.com/openai/v1/images/generations",
        )

    def test_adds_https(self):
        self.assertEqual(
            image_generations_endpoint("api.example.com"),
            "https://api.example.com/v1/images/generations",
        )

    def test_rejects_empty(self):
        with self.assertRaises(Sub2APIError):
            image_generations_endpoint("  ")


class ParseImageChannelTests(unittest.TestCase):
    def test_incomplete_is_none(self):
        self.assertIsNone(parse_image_channel({"image_url": "https://x.example"}))
        self.assertIsNone(
            parse_image_channel(
                {
                    "site_url": "https://www.deponia.me",
                    "site_key": "eyJhbG.xxx.yyy",
                }
            )
        )
        self.assertIsNone(parse_image_channel({}))

    def test_nested_slot(self):
        channel = parse_image_channel(
            {
                "site_url": "https://www.deponia.me",
                "site_key": "eyJmonitor.jwt.here",
                "image_channel": {
                    "url": "https://www.deponia.me",
                    "key": "Bearer sk-image-test",
                    "model": "status-dashboard",
                    "size": "1792x1024",
                    "timeout_seconds": 60,
                    "fallback_local": False,
                },
            }
        )
        self.assertIsNotNone(channel)
        assert channel is not None
        self.assertEqual(channel.base_url, "https://www.deponia.me")
        self.assertEqual(channel.api_key, "sk-image-test")
        self.assertEqual(channel.model, "status-dashboard")
        self.assertEqual(channel.size, "1792x1024")
        self.assertEqual(channel.timeout_seconds, 60.0)
        self.assertFalse(channel.fallback_local)
        self.assertNotEqual(channel.api_key, "eyJmonitor.jwt.here")

    def test_flat_keys(self):
        channel = parse_image_channel(
            {
                "image_url": "https://gw.example.com/v1",
                "image_key": "sk-flat",
                "image_model": "dall-e-3",
            }
        )
        self.assertIsNotNone(channel)
        assert channel is not None
        self.assertEqual(channel.api_key, "sk-flat")
        self.assertEqual(channel.model, "dall-e-3")
        self.assertTrue(channel.fallback_local)
        self.assertEqual(
            channel.generations_url(),
            "https://gw.example.com/v1/images/generations",
        )

    def test_string_false_fallback(self):
        channel = parse_image_channel(
            {
                "image_url": "https://x.example",
                "image_key": "sk-x",
                "image_model": "img",
                "image_fallback_local": "false",
            }
        )
        assert channel is not None
        self.assertFalse(channel.fallback_local)


class PromptTests(unittest.TestCase):
    def test_includes_live_numbers(self):
        prompt = build_image_prompt(_report())
        self.assertIn("deponia.me", prompt)
        self.assertIn("Plus 特惠分组", prompt)
        self.assertIn("gpt-5.6-sol", prompt)
        self.assertIn("53.0%", prompt)
        self.assertIn("8.2s", prompt)


class GenerateImageTests(unittest.IsolatedAsyncioTestCase):
    def _channel(self, **kwargs) -> ImageChannel:
        values = {
            "base_url": "https://www.deponia.me",
            "api_key": "sk-image-test",
            "model": "status-dashboard",
            "size": "1024x1024",
        }
        values.update(kwargs)
        return ImageChannel(**values)

    async def test_b64_json(self):
        posted: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            posted["url"] = str(request.url)
            posted["auth"] = request.headers.get("Authorization")
            posted["body"] = json.loads(request.content)
            return httpx.Response(
                200,
                json={
                    "data": [{"b64_json": base64.b64encode(TINY_PNG).decode("ascii")}]
                },
            )

        channel = self._channel()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            path = await generate_status_image(channel, _report(), client=client)
        self.assertEqual(posted["url"], "https://www.deponia.me/v1/images/generations")
        self.assertEqual(posted["auth"], "Bearer sk-image-test")
        self.assertEqual(posted["body"]["model"], "status-dashboard")
        self.assertEqual(posted["body"]["size"], "1024x1024")
        self.assertEqual(posted["body"]["response_format"], "b64_json")
        self.assertIn("deponia.me", posted["body"]["prompt"])
        self.assertIn("gpt-5.6-sol", posted["body"]["prompt"])
        data = Path(path).read_bytes()
        self.assertEqual(data, TINY_PNG)

    async def test_url_download(self):
        def handler(request: httpx.Request) -> httpx.Response:
            if request.method == "POST":
                return httpx.Response(
                    200,
                    json={"data": [{"url": "https://cdn.example.com/status.png"}]},
                )
            if str(request.url) == "https://cdn.example.com/status.png":
                return httpx.Response(
                    200,
                    content=TINY_PNG,
                    headers={"Content-Type": "image/png"},
                )
            return httpx.Response(404)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            path = await generate_status_image(
                self._channel(), _report(), client=client
            )
        self.assertEqual(Path(path).read_bytes(), TINY_PNG)

    async def test_sub2api_envelope(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "message": "success",
                    "data": [{"b64_json": base64.b64encode(TINY_PNG).decode("ascii")}],
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            path = await generate_status_image(
                self._channel(), _report(), client=client
            )
        self.assertEqual(Path(path).read_bytes(), TINY_PNG)

    async def test_http_error_message(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                401,
                json={"error": {"message": "Incorrect API key provided"}},
            )

        with self.assertRaises(Sub2APIError) as ctx:
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(handler)
            ) as client:
                await generate_status_image(self._channel(), _report(), client=client)
        self.assertIn("Incorrect API key", str(ctx.exception))
        self.assertEqual(ctx.exception.status_code, 401)

    async def test_does_not_send_monitor_jwt(self):
        auths: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            auths.append(request.headers.get("Authorization") or "")
            return httpx.Response(
                200,
                json={
                    "data": [{"b64_json": base64.b64encode(TINY_PNG).decode("ascii")}]
                },
            )

        channel = parse_image_channel(
            {
                "site_key": "eyJmonitor.jwt.here",
                "image_channel": {
                    "url": "https://www.deponia.me",
                    "key": "sk-image-test",
                    "model": "status-dashboard",
                },
            }
        )
        assert channel is not None
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await generate_status_image(channel, _report(), client=client)
        self.assertEqual(auths, ["Bearer sk-image-test"])


if __name__ == "__main__":
    unittest.main()
