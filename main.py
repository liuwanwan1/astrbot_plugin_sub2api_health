"""AstrBot plugin: query Sub2API channel health by site URL."""

import asyncio

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register
from astrbot.core.star.filter.command import GreedyStr

try:
    from .client import (
        Sub2APIClient,
        Sub2APIError,
        collect_sites,
        format_report,
        parse_s2a_args,
        resolve_query,
    )
    from .dashboard import render_dashboard
    from .image_channel import generate_status_image, parse_image_channel
except ImportError:  # pragma: no cover - loaded as a loose module
    from client import (
        Sub2APIClient,
        Sub2APIError,
        collect_sites,
        format_report,
        parse_s2a_args,
        resolve_query,
    )
    from dashboard import render_dashboard
    from image_channel import generate_status_image, parse_image_channel


@register(
    "astrbot_plugin_sub2api_health",
    "liuwanwan",
    "按监测数据 + 独立生图渠道调用模型生成渠道状态图",
    "0.5.0",
    "https://github.com/liuwanwan1/astrbot_plugin_sub2api_health",
)
class Sub2APIHealthPlugin(Star):
    """Query Sub2API channel-monitor APIs from chat."""

    def __init__(self, context: Context, config: AstrBotConfig | None = None):
        super().__init__(context)
        self.config = config or {}

    def _timeout(self) -> float:
        try:
            return float(self.config.get("timeout_seconds") or 20)
        except (TypeError, ValueError):
            return 20.0

    def _v2_range(self) -> str:
        value = str(self.config.get("v2_range") or "90m")
        return value if value in {"90m", "24h", "7d", "30d"} else "90m"

    def _sites(self):
        return collect_sites(self.config)

    def _reply_style(self) -> str:
        value = str(self.config.get("reply_style") or "image")
        return value if value in {"image", "markdown", "both"} else "image"

    def _reply(self, event: AstrMessageEvent, text: str):
        """Send Markdown text and never convert it to a t2i image."""

        body = (text or "").rstrip() + "\n"
        return event.plain_result(body).use_t2i(False).use_markdown(True)

    async def _reply_dashboard(self, event: AstrMessageEvent, report):
        channel = parse_image_channel(self.config)
        path = None
        if channel:
            logger.info(
                "Generating status image via dedicated image channel model=%s url=%s",
                channel.model,
                channel.generations_url(),
            )
            try:
                path = await generate_status_image(channel, report)
            except Exception as exc:
                logger.exception("Dedicated image channel failed")
                if not channel.fallback_local:
                    raise Sub2APIError(f"生图渠道调用失败: {exc}") from exc
                logger.info("Falling back to local dashboard renderer")
        if not path:
            path = await asyncio.to_thread(render_dashboard, report)
        return event.image_result(path).use_t2i(False)

    @filter.command("s2a", alias={"sub2api", "渠道状态"})
    async def s2a(self, event: AstrMessageEvent, args: GreedyStr):
        """查实时渠道状态图。监测用面板 JWT；生图用独立 URL + sk- Key + 模型。"""

        try:
            target, key = parse_s2a_args(str(args or ""))
            selected = resolve_query(self._sites(), target, key)
        except Sub2APIError as exc:
            yield self._reply(event, str(exc))
            return

        if not selected:
            yield self._reply(
                event,
                "还没有可查询的站点。\n\n"
                "1. 在插件配置填写监测站点的 **URL** 和面板 **JWT**（拉实时数据）\n"
                "2. 再单独填写 **生图渠道** 的 API URL、sk- Key、模型名（调用你的生图模型）\n"
                "3. 或直接发送：`/s2a https://www.deponia.me 面板JWT`\n\n"
                "监测 Key 是 Local Storage 的 `auth_token`；生图 Key 才是 `sk-` API Key。"
                "不要把 sk- 发到群聊。",
            )
            return

        client = Sub2APIClient(timeout_seconds=self._timeout())
        v2_range = self._v2_range()
        style = self._reply_style()
        for site in selected:
            logger.info(
                "Querying Sub2API site %s (%s) auth=%s",
                site.display_name(),
                site.base_url,
                "key" if site.access_token else "login" if site.email else "none",
            )
            report = await client.query_site(site, v2_range=v2_range)
            text = format_report(report)
            sent_image = False
            if style in {"image", "both"}:
                try:
                    yield await self._reply_dashboard(event, report)
                    sent_image = True
                except Exception as exc:
                    logger.exception("Failed to render channel-status dashboard")
                    text = f"生图失败: {exc}\n\n{text}"
            if style in {"markdown", "both"} or not sent_image or report.auth_needed:
                yield self._reply(event, text)

    async def terminate(self):
        """Called when the plugin is disabled or unloaded."""
        return
