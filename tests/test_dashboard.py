"""Tests for the dark status dashboard renderer."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from client import ChannelRow, SiteReport  # noqa: E402
from dashboard import WIDTH, render_dashboard  # noqa: E402

ARTIFACT = Path("/opt/cursor/artifacts/s2a_dashboard_demo.png")


def _spark(*chunks: tuple[str, int]) -> list[str]:
    out: list[str] = []
    for state, n in chunks:
        out.extend([state] * n)
    return out


class DashboardRenderTests(unittest.TestCase):
    def test_renders_tokensfree_style_png(self):
        report = SiteReport(
            site_name="deponia.me",
            base_url="https://www.deponia.me",
            online=True,
            monitor_enabled=True,
            monitor_mode="v2",
            overall="需关注(53)",
            time_range="90m",
            checked_at="2026-08-22 15:30:22",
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
                    sparkline=_spark(("ok", 1), ("bad", 29)),
                ),
                ChannelRow(
                    title="openai / Plus 特惠分组 / gpt-5.5",
                    status="异常(8)",
                    group="Plus 特惠分组",
                    model="gpt-5.5",
                    latency_ms=9100,
                    availability=0.0,
                    sparkline=_spark(("bad", 30)),
                ),
                ChannelRow(
                    title="openai / Plus 分组 / gpt-5.6-sol",
                    status="异常(31)",
                    group="Plus 分组",
                    model="gpt-5.6-sol",
                    latency_ms=5400,
                    availability=0.225,
                    sparkline=_spark(("ok", 7), ("warn", 3), ("bad", 20)),
                ),
                ChannelRow(
                    title="openai / Plus 分组 / gpt-5.4",
                    status="异常(28)",
                    group="Plus 分组",
                    model="gpt-5.4",
                    latency_ms=4800,
                    availability=0.20,
                    sparkline=_spark(("ok", 6), ("warn", 2), ("bad", 22)),
                ),
                ChannelRow(
                    title="openai / Plus 分组 / gpt-5.6",
                    status="异常(40)",
                    group="Plus 分组",
                    model="gpt-5.6",
                    latency_ms=6100,
                    availability=0.25,
                    sparkline=_spark(("ok", 8), ("bad", 22)),
                ),
                ChannelRow(
                    title="openai / Plus 分组 / gpt-5.5",
                    status="异常(22)",
                    group="Plus 分组",
                    model="gpt-5.5",
                    latency_ms=4300,
                    availability=0.22,
                    sparkline=_spark(("ok", 5), ("warn", 4), ("bad", 21)),
                ),
                ChannelRow(
                    title="openai / Pro 分组 / gpt-5.6-sol",
                    status="健康(96)",
                    group="Pro 分组",
                    model="gpt-5.6-sol",
                    latency_ms=2100,
                    availability=1.0,
                    sparkline=_spark(("ok", 30)),
                ),
                ChannelRow(
                    title="openai / Pro 分组 / gpt-5.4",
                    status="健康(94)",
                    group="Pro 分组",
                    model="gpt-5.4",
                    latency_ms=1900,
                    availability=1.0,
                    sparkline=_spark(("ok", 30)),
                ),
                ChannelRow(
                    title="openai / Pro 分组 / gpt-5.5",
                    status="健康(93)",
                    group="Pro 分组",
                    model="gpt-5.5",
                    latency_ms=2000,
                    availability=1.0,
                    sparkline=_spark(("ok", 14), ("warn", 1), ("ok", 15)),
                ),
                ChannelRow(
                    title="openai / Pro 分组 / gpt-5.6",
                    status="健康(95)",
                    group="Pro 分组",
                    model="gpt-5.6",
                    latency_ms=1800,
                    availability=1.0,
                    sparkline=_spark(("ok", 30)),
                ),
                ChannelRow(
                    title="xai / Grok 分组 / grok-4.5",
                    status="健康(91)",
                    group="Grok 分组",
                    model="grok-4.5",
                    latency_ms=1600,
                    availability=0.933,
                    sparkline=_spark(("bad", 1), ("warn", 1), ("ok", 28)),
                ),
            ],
        )
        path = render_dashboard(report, str(ARTIFACT))
        data = Path(path).read_bytes()
        self.assertGreater(len(data), 12000)
        self.assertTrue(data.startswith(b"\x89PNG"))
        with Image.open(path) as img:
            self.assertEqual(img.size[0], WIDTH)
            self.assertGreater(img.size[1], 700)
            self.assertEqual(img.format, "PNG")

    def test_empty_auth_needed_still_renders(self):
        report = SiteReport(
            site_name="deponia.me",
            base_url="https://www.deponia.me",
            online=True,
            monitor_enabled=True,
            monitor_mode="v2",
            auth_needed=True,
        )
        path = render_dashboard(report)
        data = Path(path).read_bytes()
        self.assertTrue(data.startswith(b"\x89PNG"))
        Path(path).unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
