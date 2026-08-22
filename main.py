"""AstrBot plugin: query Sub2API channel health by site URL."""

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

try:
    from .client import (
        SiteConfig,
        Sub2APIClient,
        Sub2APIError,
        format_report,
        looks_like_url,
        normalize_base_url,
        parse_sites,
    )
except ImportError:  # pragma: no cover - loaded as a loose module
    from client import (
        SiteConfig,
        Sub2APIClient,
        Sub2APIError,
        format_report,
        looks_like_url,
        normalize_base_url,
        parse_sites,
    )


@register(
    "astrbot_plugin_sub2api_health",
    "liuwanwan",
    "按站点 URL 查询 Sub2API 可用渠道与健康状态",
    "0.1.1",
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

    def _sites(self) -> list[SiteConfig]:
        return parse_sites(self.config.get("sites"))

    def _match_sites(self, target: str) -> list[SiteConfig]:
        sites = self._sites()
        text = (target or "").strip()
        if not text:
            return sites
        if looks_like_url(text):
            url = normalize_base_url(text)
            for site in sites:
                if site.base_url.rstrip("/") == url:
                    return [site]
            return [SiteConfig(name=url.split("://", 1)[-1], base_url=url)]
        lowered = text.lower()
        matched = [site for site in sites if site.name.lower() == lowered]
        return matched

    def _reply(self, event: AstrMessageEvent, text: str):
        """Send Markdown text and never convert it to a t2i image."""

        body = (text or "").rstrip() + "\n"
        return event.plain_result(body).use_t2i(False).use_markdown(True)

    @filter.command("s2a", alias={"sub2api", "渠道状态"})
    async def s2a(self, event: AstrMessageEvent, target: str = ""):
        """查询网页 /monitor 上的渠道状态。可跟站点名或 URL，例如 /s2a https://www.deponia.me"""

        try:
            selected = self._match_sites(target)
        except Sub2APIError as exc:
            yield self._reply(event, str(exc))
            return

        if not selected:
            yield self._reply(
                event,
                "还没有可查询的站点。\n\n"
                "1. 在插件配置中添加 Sub2API 站点地址，例如 `https://www.deponia.me`\n"
                "2. 或直接发送：`/s2a https://www.deponia.me`\n\n"
                "渠道明细需要该站点的登录邮箱/密码（或 JWT）。",
            )
            return

        client = Sub2APIClient(timeout_seconds=self._timeout())
        v2_range = self._v2_range()
        chunks: list[str] = []
        for site in selected:
            logger.info(
                "Querying Sub2API site %s (%s)", site.display_name(), site.base_url
            )
            report = await client.query_site(site, v2_range=v2_range)
            chunks.append(format_report(report))
        yield self._reply(event, "\n\n".join(chunks))

    async def terminate(self):
        """Called when the plugin is disabled or unloaded."""
        return
