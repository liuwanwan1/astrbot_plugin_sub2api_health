"""HTTP client for Sub2API channel-monitor APIs.

Sub2API (https://github.com/Wei-Shaw/sub2api) exposes channel health through
authenticated panel APIs. Public settings and /health do not require login.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse, urlunparse

import httpx

USER_AGENT = (
    "astrbot_plugin_sub2api_health/0.1 "
    "(+https://github.com/liuwanwan1/astrbot_plugin_sub2api_health)"
)

HEALTH_PATH = "/health"
PUBLIC_SETTINGS_PATH = "/api/v1/settings/public"
LOGIN_PATH = "/api/v1/auth/login"
V1_MONITORS_PATH = "/api/v1/channel-monitors"
V2_SNAPSHOT_PATH = "/api/v1/channel-monitor-v2/snapshot"
V2_MATRIX_PATH = "/api/v1/channel-monitor-v2/matrix"
V2_MODELS_PATH = "/api/v1/channel-monitor-v2/models"


class Sub2APIError(Exception):
    """Raised when a Sub2API HTTP call fails."""

    def __init__(self, message: str, status_code: int | None = None, code: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


class AuthRequiredError(Sub2APIError):
    """Raised when channel APIs require a user JWT."""


def normalize_base_url(raw: str) -> str:
    """Normalize a user-supplied site URL to an origin (scheme + host).

    Examples:
        https://www.deponia.me/monitor -> https://www.deponia.me
        www.deponia.me -> https://www.deponia.me
    """

    text = (raw or "").strip()
    if not text:
        raise Sub2APIError("站点地址不能为空")
    if "://" not in text:
        text = "https://" + text
    parsed = urlparse(text)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise Sub2APIError(f"无效的站点地址: {raw}")
    return urlunparse((parsed.scheme, parsed.netloc, "", "", "", "")).rstrip("/")


def looks_like_url(text: str) -> bool:
    """Return True if text looks like a site URL rather than a configured name."""

    value = (text or "").strip().lower()
    if not value:
        return False
    if value.startswith("http://") or value.startswith("https://"):
        return True
    if "." in value and " " not in value and "/" not in value.split(".", 1)[0]:
        return True
    return False


def unwrap_envelope(payload: Any, status_code: int) -> Any:
    """Unwrap Sub2API `{code, message, data}` envelopes."""

    if status_code in (401, 403):
        message = "需要登录才能查询渠道状态"
        if isinstance(payload, dict):
            message = str(payload.get("message") or message)
        raise AuthRequiredError(
            message,
            status_code=status_code,
            code=(payload or {}).get("code") if isinstance(payload, dict) else None,
        )
    if not isinstance(payload, dict):
        return payload
    if "code" not in payload:
        return payload
    code = payload.get("code")
    if code not in (0, "0", "success"):
        raise Sub2APIError(
            str(payload.get("message") or f"Sub2API 返回错误 code={code}"),
            status_code=status_code,
            code=code,
        )
    if "data" in payload:
        return payload.get("data")
    return payload


@dataclass
class SiteConfig:
    """One Sub2API deployment to query."""

    name: str
    base_url: str
    email: str = ""
    password: str = ""
    access_token: str = ""

    def display_name(self) -> str:
        return self.name or urlparse(self.base_url).netloc or self.base_url


@dataclass
class ChannelRow:
    """A single channel/group/model health row for chat output."""

    title: str
    status: str
    extra: str = ""


@dataclass
class SiteReport:
    """Formatted query result for one site."""

    site_name: str
    base_url: str
    online: bool
    monitor_enabled: bool | None = None
    monitor_mode: str | None = None
    site_subtitle: str = ""
    overall: str = ""
    auth_needed: bool = False
    error: str = ""
    channels: list[ChannelRow] = field(default_factory=list)


class Sub2APIClient:
    """Async client for Sub2API health and channel-monitor endpoints."""

    def __init__(self, timeout_seconds: float = 20.0):
        self._timeout = timeout_seconds

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=self._timeout,
            follow_redirects=True,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/json, text/plain, */*",
            },
        )

    async def _request(
        self,
        method: str,
        url: str,
        *,
        token: str | None = None,
        json: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        unwrap: bool = True,
    ) -> Any:
        headers: dict[str, str] = {}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        async with self._client() as client:
            response = await client.request(
                method,
                url,
                headers=headers,
                json=json,
                params=params,
            )
        payload: Any
        try:
            payload = response.json()
        except ValueError:
            payload = {"message": response.text[:300]}
        if unwrap:
            return unwrap_envelope(payload, response.status_code)
        response.raise_for_status()
        return payload

    async def health(self, base_url: str) -> dict[str, Any]:
        """GET /health — public liveness probe."""

        url = f"{base_url}{HEALTH_PATH}"
        async with self._client() as client:
            response = await client.get(url)
        try:
            payload = response.json()
        except ValueError as exc:
            raise Sub2APIError(
                f"健康检查返回非 JSON ({response.status_code})",
                status_code=response.status_code,
            ) from exc
        if response.status_code >= 400:
            raise Sub2APIError(
                f"健康检查失败 HTTP {response.status_code}",
                status_code=response.status_code,
            )
        return payload if isinstance(payload, dict) else {"raw": payload}

    async def public_settings(self, base_url: str) -> dict[str, Any]:
        """GET /api/v1/settings/public — unauthenticated feature flags."""

        data = await self._request("GET", f"{base_url}{PUBLIC_SETTINGS_PATH}")
        return data if isinstance(data, dict) else {}

    async def login(self, base_url: str, email: str, password: str) -> str:
        """POST /api/v1/auth/login and return access_token."""

        data = await self._request(
            "POST",
            f"{base_url}{LOGIN_PATH}",
            json={"email": email, "password": password},
        )
        if not isinstance(data, dict) or not data.get("access_token"):
            raise Sub2APIError("登录成功但未返回 access_token")
        return str(data["access_token"])

    async def list_v1_monitors(self, base_url: str, token: str) -> list[dict[str, Any]]:
        """GET /api/v1/channel-monitors (V1 active probes)."""

        data = await self._request("GET", f"{base_url}{V1_MONITORS_PATH}", token=token)
        if isinstance(data, dict):
            items = data.get("items") or []
            return items if isinstance(items, list) else []
        return []

    async def v2_snapshot(
        self, base_url: str, token: str, time_range: str
    ) -> dict[str, Any]:
        data = await self._request(
            "GET",
            f"{base_url}{V2_SNAPSHOT_PATH}",
            token=token,
            params={"range": time_range},
        )
        return data if isinstance(data, dict) else {}

    async def v2_matrix(
        self,
        base_url: str,
        token: str,
        time_range: str,
        group_by: str = "platform_group",
    ) -> dict[str, Any]:
        data = await self._request(
            "GET",
            f"{base_url}{V2_MATRIX_PATH}",
            token=token,
            params={"range": time_range, "group_by": group_by},
        )
        return data if isinstance(data, dict) else {}

    async def v2_models(
        self, base_url: str, token: str, time_range: str
    ) -> dict[str, Any]:
        data = await self._request(
            "GET",
            f"{base_url}{V2_MODELS_PATH}",
            token=token,
            params={"range": time_range},
        )
        return data if isinstance(data, dict) else {}

    async def resolve_token(self, site: SiteConfig) -> str:
        if site.access_token.strip():
            return site.access_token.strip()
        if site.email.strip() and site.password:
            return await self.login(site.base_url, site.email.strip(), site.password)
        return ""

    async def query_site(self, site: SiteConfig, v2_range: str = "90m") -> SiteReport:
        """Query one Sub2API site: health, public flags, then channel status if logged in."""

        report = SiteReport(
            site_name=site.display_name(), base_url=site.base_url, online=False
        )
        try:
            health = await self.health(site.base_url)
        except Exception as exc:  # noqa: BLE001 — surface any transport failure
            report.error = f"无法连接站点: {exc}"
            return report
        report.online = str(health.get("status", "")).lower() in (
            "ok",
            "healthy",
            "up",
        ) or bool(health)

        try:
            settings = await self.public_settings(site.base_url)
        except Exception as exc:  # noqa: BLE001
            report.error = f"站点在线，但读取公开配置失败: {exc}"
            return report

        report.site_name = str(settings.get("site_name") or report.site_name)
        report.site_subtitle = str(settings.get("site_subtitle") or "")
        report.monitor_enabled = bool(settings.get("channel_monitor_enabled"))
        report.monitor_mode = str(settings.get("channel_monitor_mode") or "v1")

        token = ""
        try:
            token = await self.resolve_token(site)
        except Sub2APIError as exc:
            report.error = f"登录失败: {exc}"
            report.auth_needed = True
            return report

        if not token:
            report.auth_needed = True
            return report

        try:
            if report.monitor_mode == "v2":
                await self._fill_v2(report, site.base_url, token, v2_range)
            else:
                await self._fill_v1(report, site.base_url, token)
        except AuthRequiredError as exc:
            report.auth_needed = True
            report.error = str(exc)
        except Sub2APIError as exc:
            report.error = str(exc)
        return report

    async def _fill_v1(self, report: SiteReport, base_url: str, token: str) -> None:
        items = await self.list_v1_monitors(base_url, token)
        failed = 0
        for item in items:
            status = str(item.get("primary_status") or "unknown")
            if status in ("failed", "error", "degraded"):
                failed += 1
            latency = item.get("primary_latency_ms")
            avail = item.get("availability_7d")
            extra_parts = []
            if latency is not None:
                extra_parts.append(f"延迟 {latency}ms")
            if avail is not None:
                extra_parts.append(f"7日可用 {float(avail) * 100:.1f}%")
            title = " / ".join(
                part
                for part in (
                    str(item.get("name") or ""),
                    str(item.get("group_name") or ""),
                    str(item.get("primary_model") or ""),
                )
                if part
            )
            report.channels.append(
                ChannelRow(
                    title=title or "未命名渠道",
                    status=status,
                    extra=" · ".join(extra_parts),
                )
            )
        if not items:
            report.overall = "监控已开启，但当前没有 V1 探活项（站点可能是 V2 模式）"
        elif failed:
            report.overall = f"降级（{failed}/{len(items)} 个异常）"
        else:
            report.overall = "全部正常"

    async def _fill_v2(
        self, report: SiteReport, base_url: str, token: str, time_range: str
    ) -> None:
        snapshot = await self.v2_snapshot(base_url, token, time_range)
        health = snapshot.get("health") if isinstance(snapshot, dict) else {}
        metrics = snapshot.get("metrics") if isinstance(snapshot, dict) else {}
        if isinstance(health, dict):
            overall = str(health.get("overall") or "unknown")
            score = health.get("score")
            report.overall = overall if score is None else f"{overall}（评分 {score}）"
        if isinstance(metrics, dict) and metrics:
            err = metrics.get("error_rate")
            extra = []
            if err is not None:
                extra.append(f"错误率 {float(err) * 100:.2f}%")
            req = metrics.get("request_count")
            if req is not None:
                extra.append(f"请求 {req}")
            ttft = metrics.get("ttft") if isinstance(metrics.get("ttft"), dict) else {}
            if ttft.get("p50_ms") is not None:
                extra.append(f"TTFT p50 {ttft['p50_ms']}ms")
            if extra:
                report.overall = (report.overall + " · " + " · ".join(extra)).strip(
                    " ·"
                )

        matrix = await self.v2_matrix(
            base_url, token, time_range, group_by="platform_group"
        )
        items = matrix.get("items") if isinstance(matrix, dict) else []
        if not items:
            models = await self.v2_models(base_url, token, time_range)
            items = models.get("items") if isinstance(models, dict) else []
        if not isinstance(items, list):
            items = []
        for item in items:
            if not isinstance(item, dict):
                continue
            title = " / ".join(
                part
                for part in (
                    str(item.get("platform") or ""),
                    str(item.get("group_name") or ""),
                    str(item.get("model") or ""),
                )
                if part
            )
            row_health = (
                item.get("health") if isinstance(item.get("health"), dict) else {}
            )
            row_metrics = (
                item.get("metrics") if isinstance(item.get("metrics"), dict) else {}
            )
            status = str(row_health.get("overall") or "unknown")
            extras = []
            if row_health.get("score") is not None:
                extras.append(f"评分 {row_health['score']}")
            if row_metrics.get("error_rate") is not None:
                extras.append(f"错误率 {float(row_metrics['error_rate']) * 100:.2f}%")
            if row_metrics.get("request_count") is not None:
                extras.append(f"请求 {row_metrics['request_count']}")
            report.channels.append(
                ChannelRow(
                    title=title or "渠道", status=status, extra=" · ".join(extras)
                )
            )


def parse_sites(raw_sites: Any) -> list[SiteConfig]:
    """Parse plugin config `sites` (template_list or list of URLs/dicts)."""

    sites: list[SiteConfig] = []
    if not raw_sites:
        return sites
    if isinstance(raw_sites, str):
        raw_sites = [raw_sites]
    if not isinstance(raw_sites, list):
        return sites
    for index, item in enumerate(raw_sites, start=1):
        if isinstance(item, str):
            url = normalize_base_url(item)
            sites.append(SiteConfig(name=urlparse(url).netloc, base_url=url))
            continue
        if not isinstance(item, dict):
            continue
        url_raw = str(item.get("base_url") or item.get("url") or "").strip()
        if not url_raw:
            continue
        url = normalize_base_url(url_raw)
        name = str(item.get("name") or urlparse(url).netloc or f"site-{index}")
        sites.append(
            SiteConfig(
                name=name,
                base_url=url,
                email=str(item.get("email") or ""),
                password=str(item.get("password") or ""),
                access_token=str(item.get("access_token") or ""),
            )
        )
    return sites


def format_report(report: SiteReport) -> str:
    """Render a SiteReport as chat text."""

    lines = [f"【{report.site_name}】{report.base_url}"]
    if report.site_subtitle:
        lines.append(report.site_subtitle)
    online = "在线" if report.online else "离线"
    if report.monitor_enabled is None:
        monitor = "未知"
    elif report.monitor_enabled:
        mode = report.monitor_mode or "?"
        monitor = f"开启 ({mode})"
    else:
        monitor = "关闭"
    lines.append(f"站点: {online} | 渠道监控: {monitor}")
    if report.overall:
        lines.append(f"整体: {report.overall}")
    if report.channels:
        lines.append("渠道:")
        for row in report.channels[:40]:
            extra = f"  {row.extra}" if row.extra else ""
            lines.append(f"- {row.title}  [{row.status}]{extra}")
        if len(report.channels) > 40:
            lines.append(f"... 还有 {len(report.channels) - 40} 条未显示")
    if report.auth_needed and not report.channels:
        lines.append(
            "渠道明细需要登录。请在插件配置中填写该站点的邮箱/密码，或 JWT access_token。"
        )
    if report.error:
        lines.append(f"说明: {report.error}")
    return "\n".join(lines)
