"""Tests for the Sub2API channel-status client."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from client import (  # noqa: E402
    AuthRequiredError,
    SiteConfig,
    Sub2APIClient,
    Sub2APIError,
    collect_sites,
    format_report,
    looks_like_url,
    normalize_base_url,
    parse_s2a_args,
    parse_sites,
    resolve_query,
    unwrap_envelope,
)

DEPONIA = "https://www.deponia.me"


class NormalizeUrlTests(unittest.TestCase):
    def test_strips_monitor_path(self):
        self.assertEqual(normalize_base_url("https://www.deponia.me/monitor"), DEPONIA)

    def test_adds_https(self):
        self.assertEqual(normalize_base_url("www.deponia.me"), DEPONIA)

    def test_rejects_empty(self):
        with self.assertRaises(Sub2APIError):
            normalize_base_url("   ")

    def test_looks_like_url(self):
        self.assertTrue(looks_like_url("https://www.deponia.me"))
        self.assertTrue(looks_like_url("www.deponia.me"))
        self.assertFalse(looks_like_url("deponia"))


class ParseSitesTests(unittest.TestCase):
    def test_template_list(self):
        sites = parse_sites(
            [
                {
                    "__template_key": "site",
                    "name": "deponia",
                    "base_url": "https://www.deponia.me",
                    "email": "a@b.c",
                }
            ]
        )
        self.assertEqual(len(sites), 1)
        self.assertEqual(sites[0].name, "deponia")
        self.assertEqual(sites[0].base_url, DEPONIA)
        self.assertEqual(sites[0].email, "a@b.c")

    def test_key_alias(self):
        sites = parse_sites(
            [
                {
                    "name": "x",
                    "base_url": "https://www.deponia.me",
                    "key": "eyJabc.def.ghi",
                }
            ]
        )
        self.assertEqual(sites[0].access_token, "eyJabc.def.ghi")

    def test_plain_url_list(self):
        sites = parse_sites(["https://www.deponia.me/monitor"])
        self.assertEqual(sites[0].base_url, DEPONIA)


class CollectAndResolveTests(unittest.TestCase):
    def test_parse_s2a_args(self):
        self.assertEqual(parse_s2a_args(""), ("", ""))
        self.assertEqual(parse_s2a_args("deponia"), ("deponia", ""))
        self.assertEqual(
            parse_s2a_args("https://www.deponia.me"),
            ("https://www.deponia.me", ""),
        )
        self.assertEqual(
            parse_s2a_args("https://www.deponia.me eyJhbG.xxx.yyy"),
            ("https://www.deponia.me", "eyJhbG.xxx.yyy"),
        )
        self.assertEqual(
            parse_s2a_args("https://www.deponia.me Bearer eyJhbG.xxx.yyy"),
            ("https://www.deponia.me", "eyJhbG.xxx.yyy"),
        )
        self.assertEqual(
            parse_s2a_args("deponia eyJhbG.xxx.yyy"),
            ("deponia", "eyJhbG.xxx.yyy"),
        )

    def test_collect_top_level_url_and_key(self):
        sites = collect_sites(
            {
                "site_url": "https://www.deponia.me/monitor",
                "site_key": "Bearer eyJhbG.xxx.yyy",
            }
        )
        self.assertEqual(len(sites), 1)
        self.assertEqual(sites[0].base_url, DEPONIA)
        self.assertEqual(sites[0].access_token, "eyJhbG.xxx.yyy")

    def test_inline_key_overrides_saved_site(self):
        saved = [
            SiteConfig(
                name="deponia",
                base_url=DEPONIA,
                access_token="old-token",
            )
        ]
        picked = resolve_query(saved, DEPONIA, "eyJnew.a.b")
        self.assertEqual(len(picked), 1)
        self.assertEqual(picked[0].access_token, "eyJnew.a.b")

    def test_adhoc_url_and_key(self):
        picked = resolve_query([], "https://www.deponia.me", "demo-token")
        self.assertEqual(picked[0].base_url, DEPONIA)
        self.assertEqual(picked[0].access_token, "demo-token")


class EnvelopeTests(unittest.TestCase):
    def test_success(self):
        data = unwrap_envelope({"code": 0, "message": "success", "data": {"x": 1}}, 200)
        self.assertEqual(data, {"x": 1})

    def test_unauthorized(self):
        with self.assertRaises(AuthRequiredError):
            unwrap_envelope(
                {"code": "UNAUTHORIZED", "message": "Authorization header is required"},
                401,
            )


class FormatHelperTests(unittest.TestCase):
    def test_monitor_page_numbers(self):
        from client import format_ms, health_label, success_rate_from_error

        self.assertEqual(success_rate_from_error(0.169), "83.1%")
        self.assertEqual(format_ms(5000), "5.0s")
        self.assertEqual(format_ms(320), "320ms")
        self.assertEqual(health_label({"score": 37.9}), "异常(37)")
        self.assertEqual(health_label({"score": 88}), "健康(88)")
        self.assertEqual(health_label({"overall": "unknown"}), "无流量")

    def test_sparkline_from_buckets(self):
        from client import sparkline_from_buckets

        self.assertEqual(sparkline_from_buckets(None), [])
        self.assertEqual(
            sparkline_from_buckets(
                [
                    {"health": {"score": 90}},
                    {"health": {"score": 61}},
                    {"health": {"score": 20}},
                    {"health": {"overall": "unknown"}},
                ]
            ),
            ["ok", "warn", "bad", "none"],
        )
        long = [{"health": {"score": 90}}] * 40
        self.assertEqual(len(sparkline_from_buckets(long)), 30)


class FormatReportTests(unittest.TestCase):
    def test_auth_needed_message(self):
        from client import SiteReport

        text = format_report(
            SiteReport(
                site_name="deponia.me",
                base_url=DEPONIA,
                online=True,
                monitor_enabled=True,
                monitor_mode="v2",
                auth_needed=True,
            )
        )
        self.assertIn("# deponia.me", text)
        self.assertIn("[打开渠道状态页](https://www.deponia.me/monitor)", text)
        self.assertIn("**渠道监控**：开启 (v2 · 90m)", text)
        self.assertIn("/s2a https://站点地址 Key", text)
        self.assertTrue(text.endswith("\n"))


class LiveDeponiaTests(unittest.IsolatedAsyncioTestCase):
    """Hit the real https://www.deponia.me public APIs."""

    async def test_health_and_public_settings(self):
        client = Sub2APIClient(timeout_seconds=25)
        health = await client.health(DEPONIA)
        self.assertEqual(health.get("status"), "ok")
        settings = await client.public_settings(DEPONIA)
        self.assertEqual(settings.get("site_name"), "deponia.me")
        self.assertTrue(settings.get("channel_monitor_enabled"))
        self.assertEqual(settings.get("channel_monitor_mode"), "v2")
        self.assertIn(
            str(settings.get("api_base_url") or ""), ("", DEPONIA, DEPONIA + "/")
        )

    async def test_channel_monitors_require_auth(self):
        client = Sub2APIClient(timeout_seconds=25)
        with self.assertRaises(AuthRequiredError):
            await client.list_v1_monitors(DEPONIA, token="")

    async def test_query_site_without_credentials(self):
        client = Sub2APIClient(timeout_seconds=25)
        report = await client.query_site(SiteConfig(name="deponia", base_url=DEPONIA))
        self.assertTrue(report.online)
        self.assertTrue(report.monitor_enabled)
        self.assertEqual(report.monitor_mode, "v2")
        self.assertTrue(report.auth_needed)
        self.assertFalse(report.channels)
        text = format_report(report)
        self.assertIn("[打开渠道状态页](https://www.deponia.me/monitor)", text)
        self.assertIn("普通用户登录", text)


class QuerySiteMockTests(unittest.IsolatedAsyncioTestCase):
    async def test_v2_matrix_rows(self):
        site = SiteConfig(
            name="demo", base_url="https://example.test", access_token="tok"
        )
        client = Sub2APIClient()
        client.health = AsyncMock(return_value={"status": "ok"})
        client.public_settings = AsyncMock(
            return_value={
                "site_name": "demo",
                "channel_monitor_enabled": True,
                "channel_monitor_mode": "v2",
            }
        )
        client.v2_snapshot = AsyncMock(
            return_value={
                "health": {"overall": "healthy", "score": 90},
                "metrics": {
                    "error_rate": 0.169,
                    "cache_rate": 0.93,
                    "ttft": {"p50_ms": 5000, "avg_ms": 6000, "p90_ms": 15000},
                },
            }
        )

        async def fake_matrix(_base, _token, _range, group_by="platform_group"):
            channel = {
                "platform": "openai",
                "group_name": "PLUS PRO 混池, plus居多",
                "health": {"overall": "healthy", "score": 92},
                "metrics": {
                    "error_rate": 0.0,
                    "cache_rate": 0.945,
                    "ttft": {"p50_ms": 5000},
                },
            }
            if group_by == "platform_group_model":
                return {
                    "items": [
                        {
                            **channel,
                            "model": "gpt-5.6-sol",
                            "buckets": [
                                {"health": {"score": 90}},
                                {"health": {"score": 40}},
                            ],
                        }
                    ]
                }
            return {"items": [channel]}

        client.v2_matrix = AsyncMock(side_effect=fake_matrix)
        client.v2_models = AsyncMock(
            return_value={
                "items": [
                    {
                        "platform": "openai",
                        "model": "gpt-5.6-sol",
                        "health": {"overall": "warning", "score": 61},
                        "metrics": {
                            "error_rate": 0.203,
                            "cache_rate": 0.934,
                            "ttft": {"p50_ms": 8000},
                        },
                    }
                ]
            }
        )
        report = await client.query_site(site, v2_range="90m")
        self.assertEqual(len(report.channels), 1)
        self.assertEqual(report.channels[0].title, "openai / PLUS PRO 混池, plus居多")
        text = format_report(report)
        self.assertIn("# demo", text)
        self.assertIn("## 渠道", text)
        self.assertIn("## 模型", text)
        self.assertIn("成功率 83.1%", text)
        self.assertIn("首Token 5.0s", text)
        self.assertIn("缓存 93.0%", text)
        self.assertIn("健康(92)", text)
        self.assertIn("`openai | gpt-5.6-sol`", text)
        self.assertIn("需关注(61)", text)
        self.assertTrue(text.endswith("\n"))
        self.assertEqual(len(report.dashboard_rows), 1)
        self.assertEqual(report.dashboard_rows[0].model, "gpt-5.6-sol")
        self.assertEqual(report.dashboard_rows[0].sparkline, ["ok", "bad"])
        self.assertAlmostEqual(report.success_rate, 0.831)
        self.assertEqual(report.latency_ms, 5000.0)

    async def test_sk_key_rejected_with_hint(self):
        site = SiteConfig(
            name="demo",
            base_url="https://example.test",
            access_token="sk-not-a-jwt",
        )
        client = Sub2APIClient()
        client.health = AsyncMock(return_value={"status": "ok"})
        client.public_settings = AsyncMock(
            return_value={
                "site_name": "demo",
                "channel_monitor_enabled": True,
                "channel_monitor_mode": "v2",
            }
        )
        client.v2_snapshot = AsyncMock(side_effect=AuthRequiredError("Invalid token"))
        client.v2_matrix = AsyncMock(side_effect=AuthRequiredError("Invalid token"))
        client.v2_models = AsyncMock(side_effect=AuthRequiredError("Invalid token"))
        report = await client.query_site(site)
        self.assertTrue(report.auth_needed)
        self.assertIn("不接受 API Key", report.error)


if __name__ == "__main__":
    unittest.main()
