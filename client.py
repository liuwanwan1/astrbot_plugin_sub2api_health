"""HTTP client for Sub2API channel-monitor APIs.

Sub2API (https://github.com/Wei-Shaw/sub2api) exposes channel health through
authenticated panel APIs. Public settings and /health do not require login.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse, urlunparse

import httpx

USER_AGENT = (
    "astrbot_plugin_sub2api_health/0.4 "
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


def strip_bearer(raw: str) -> str:
    """Remove a leading `Bearer ` prefix from a pasted token."""

    value = (raw or "").strip()
    if value.lower().startswith("bearer "):
        return value[7:].strip()
    return value


def looks_like_gateway_key(raw: str) -> bool:
    """Return True if the value looks like an OpenAI-style API key (sk-...)."""

    value = strip_bearer(raw).lower()
    return value.startswith("sk-") or value.startswith("sk_")


def looks_like_jwt(raw: str) -> bool:
    """Return True if the value looks like a panel JWT."""

    value = strip_bearer(raw)
    return value.startswith("eyJ") and value.count(".") >= 2


def looks_like_key(raw: str) -> bool:
    """Return True if the token is likely a JWT, API key, or other secret."""

    value = strip_bearer(raw)
    if not value or "://" in value:
        return False
    if looks_like_jwt(value) or looks_like_gateway_key(value):
        return True
    return len(value) >= 24 and " " not in value


def parse_s2a_args(raw: str) -> tuple[str, str]:
    """Split `/s2a` remainder into `(target, key)`.

    Examples:
        `` -> ("", "")
        `https://www.deponia.me` -> (url, "")
        `https://www.deponia.me eyJ...` -> (url, jwt)
        `https://www.deponia.me Bearer eyJ...` -> (url, jwt)
        `deponia` -> ("deponia", "")
        `deponia eyJ...` -> ("deponia", jwt)
    """

    text = (raw or "").strip()
    if not text:
        return "", ""
    parts = text.split()
    if looks_like_url(parts[0]):
        creds = parts[1:]
        if creds and creds[0].lower() == "bearer":
            creds = creds[1:]
        return parts[0], strip_bearer(" ".join(creds).strip())
    if len(parts) >= 2 and looks_like_key(parts[-1]):
        return " ".join(parts[:-1]), strip_bearer(parts[-1])
    return text, ""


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


def format_ms(value: Any) -> str:
    """Match Sub2API WebUI: >=1000ms shown as seconds."""

    if value is None:
        return "-"
    try:
        ms = float(value)
    except (TypeError, ValueError):
        return "-"
    if ms >= 1000:
        return f"{ms / 1000:.1f}s"
    return f"{int(round(ms))}ms"


def format_pct(ratio: Any) -> str:
    """Format a 0–1 ratio like the /monitor page (83.1%)."""

    if ratio is None:
        return "-"
    try:
        value = float(ratio) * 100
    except (TypeError, ValueError):
        return "-"
    digits = 2 if abs(value) < 1 else 1
    return f"{value:.{digits}f}%"


def success_rate_from_error(error_rate: Any) -> str:
    """WebUI success % is `1 - error_rate` (privacy-safe, no request counts)."""

    if error_rate is None:
        return "-"
    try:
        return format_pct(1.0 - float(error_rate))
    except (TypeError, ValueError):
        return "-"


def health_label(health: dict[str, Any] | None) -> str:
    """Map V2 score to /monitor legend: 健康 / 需关注 / 异常 / 无流量."""

    health = health or {}
    score = health.get("score")
    overall = str(health.get("overall") or "").lower()
    if score is None:
        mapping = {
            "healthy": "健康",
            "warning": "需关注",
            "critical": "异常",
            "unknown": "无流量",
        }
        return mapping.get(overall, "无流量")
    try:
        n = float(score)
    except (TypeError, ValueError):
        return "无流量"
    if n >= 80:
        return f"健康({int(n)})"
    if n >= 50:
        return f"需关注({int(n)})"
    return f"异常({int(n)})"


def metrics_line(metrics: dict[str, Any] | None) -> str:
    """成功率 / 首Token / 缓存率 — same columns as /monitor."""

    metrics = metrics or {}
    ttft = metrics.get("ttft") if isinstance(metrics.get("ttft"), dict) else {}
    return (
        f"成功率 {success_rate_from_error(metrics.get('error_rate'))} · "
        f"首Token {format_ms(ttft.get('p50_ms'))} · "
        f"缓存 {format_pct(metrics.get('cache_rate'))}"
    )


def sparkline_from_buckets(buckets: Any) -> list[str]:
    """Map V2 matrix buckets to ok/warn/bad/none for the dashboard sparkline."""

    if not isinstance(buckets, list):
        return []
    states: list[str] = []
    for bucket in buckets[-30:]:
        if not isinstance(bucket, dict):
            continue
        health = bucket.get("health") if isinstance(bucket.get("health"), dict) else {}
        score = health.get("score")
        overall = str(health.get("overall") or "").lower()
        if score is None:
            if overall == "healthy":
                states.append("ok")
            elif overall == "warning":
                states.append("warn")
            elif overall in {"critical", "failed", "error"}:
                states.append("bad")
            else:
                states.append("none")
            continue
        try:
            n = float(score)
        except (TypeError, ValueError):
            states.append("none")
            continue
        if n >= 80:
            states.append("ok")
        elif n >= 50:
            states.append("warn")
        else:
            states.append("bad")
    return states


def row_from_v2_item(item: dict[str, Any], *, model_view: bool = False) -> ChannelRow:
    """Turn a V2 matrix/model item into a chat row."""

    if model_view:
        title = " | ".join(
            part
            for part in (str(item.get("platform") or ""), str(item.get("model") or ""))
            if part
        )
    else:
        title = " / ".join(
            part
            for part in (
                str(item.get("platform") or ""),
                str(item.get("group_name") or ""),
                str(item.get("model") or ""),
            )
            if part
        )
    health = item.get("health") if isinstance(item.get("health"), dict) else {}
    metrics = item.get("metrics") if isinstance(item.get("metrics"), dict) else {}
    ttft = metrics.get("ttft") if isinstance(metrics.get("ttft"), dict) else {}
    availability = None
    error_rate = metrics.get("error_rate")
    if error_rate is not None:
        try:
            availability = max(0.0, min(1.0, 1.0 - float(error_rate)))
        except (TypeError, ValueError):
            availability = None
    latency = None
    if ttft.get("p50_ms") is not None:
        try:
            latency = float(ttft["p50_ms"])
        except (TypeError, ValueError):
            latency = None
    return ChannelRow(
        title=title or "渠道",
        status=health_label(health),
        extra=metrics_line(metrics),
        group=str(item.get("group_name") or item.get("platform") or "其他"),
        model=str(item.get("model") or title or ""),
        latency_ms=latency,
        availability=availability,
        sparkline=sparkline_from_buckets(item.get("buckets")),
    )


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
    group: str = ""
    model: str = ""
    latency_ms: float | None = None
    availability: float | None = None
    sparkline: list[str] = field(default_factory=list)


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
    time_range: str = ""
    checked_at: str = ""
    success_rate: float | None = None
    latency_ms: float | None = None
    channels: list[ChannelRow] = field(default_factory=list)
    models: list[ChannelRow] = field(default_factory=list)
    dashboard_rows: list[ChannelRow] = field(default_factory=list)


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
        token = strip_bearer(site.access_token)
        if token:
            return token
        if site.email.strip() and site.password:
            return await self.login(site.base_url, site.email.strip(), site.password)
        return ""

    async def query_site(self, site: SiteConfig, v2_range: str = "90m") -> SiteReport:
        """Query one Sub2API site: health, public flags, then channel status if logged in."""

        report = SiteReport(
            site_name=site.display_name(),
            base_url=site.base_url,
            online=False,
            time_range=v2_range,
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
            if looks_like_gateway_key(site.access_token):
                report.error += (
                    "。渠道状态接口不接受 API Key（sk- 开头），"
                    "请改用面板 JWT（浏览器 F12 → Application → Local Storage → auth_token）"
                )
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
            latency_ms = None
            availability = None
            if latency is not None:
                extra_parts.append(f"延迟 {latency}ms")
                try:
                    latency_ms = float(latency)
                except (TypeError, ValueError):
                    latency_ms = None
            if avail is not None:
                try:
                    availability = float(avail)
                except (TypeError, ValueError):
                    availability = None
                if availability is not None:
                    extra_parts.append(f"7日可用 {availability * 100:.1f}%")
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
                    group=str(item.get("group_name") or item.get("name") or "其他"),
                    model=str(item.get("primary_model") or item.get("name") or title),
                    latency_ms=latency_ms,
                    availability=availability,
                )
            )
        report.dashboard_rows = list(report.channels)
        if not items:
            report.overall = "监控已开启，但当前没有 V1 探活项（站点可能是 V2 模式）"
        elif failed:
            report.overall = f"降级（{failed}/{len(items)} 个异常）"
        else:
            report.overall = "全部正常"

    async def _fill_v2(
        self, report: SiteReport, base_url: str, token: str, time_range: str
    ) -> None:
        snapshot, matrix, models, detail = await asyncio.gather(
            self.v2_snapshot(base_url, token, time_range),
            self.v2_matrix(base_url, token, time_range, group_by="platform_group"),
            self.v2_models(base_url, token, time_range),
            self.v2_matrix(
                base_url, token, time_range, group_by="platform_group_model"
            ),
        )
        health = snapshot.get("health") if isinstance(snapshot, dict) else {}
        metrics = snapshot.get("metrics") if isinstance(snapshot, dict) else {}
        coverage = snapshot.get("coverage") if isinstance(snapshot, dict) else {}
        if not isinstance(health, dict):
            health = {}
        if not isinstance(metrics, dict):
            metrics = {}
        if not isinstance(coverage, dict):
            coverage = {}
        kpis = metrics_line(metrics)
        report.overall = f"{health_label(health)} · {kpis}"
        report.checked_at = str(
            coverage.get("computed_at") or coverage.get("data_through") or ""
        )
        error_rate = metrics.get("error_rate")
        if error_rate is not None:
            try:
                report.success_rate = max(0.0, min(1.0, 1.0 - float(error_rate)))
            except (TypeError, ValueError):
                report.success_rate = None
        ttft = metrics.get("ttft") if isinstance(metrics.get("ttft"), dict) else {}
        if ttft.get("p50_ms") is not None:
            try:
                report.latency_ms = float(ttft["p50_ms"])
            except (TypeError, ValueError):
                report.latency_ms = None

        matrix_items = matrix.get("items") if isinstance(matrix, dict) else []
        if not isinstance(matrix_items, list):
            matrix_items = []
        for item in matrix_items:
            if isinstance(item, dict):
                report.channels.append(row_from_v2_item(item, model_view=False))

        model_items = models.get("items") if isinstance(models, dict) else []
        if not isinstance(model_items, list):
            model_items = []
        for item in model_items:
            if isinstance(item, dict):
                report.models.append(row_from_v2_item(item, model_view=True))

        detail_items = detail.get("items") if isinstance(detail, dict) else []
        if not isinstance(detail_items, list):
            detail_items = []
        for item in detail_items:
            if isinstance(item, dict):
                report.dashboard_rows.append(row_from_v2_item(item, model_view=False))
        if not report.dashboard_rows:
            report.dashboard_rows = list(report.channels or report.models)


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
        token = str(
            item.get("key")
            or item.get("site_key")
            or item.get("access_token")
            or item.get("token")
            or ""
        )
        sites.append(
            SiteConfig(
                name=name,
                base_url=url,
                email=str(item.get("email") or ""),
                password=str(item.get("password") or ""),
                access_token=strip_bearer(token),
            )
        )
    return sites


def collect_sites(config: Any) -> list[SiteConfig]:
    """Build the site list from plugin config (top-level URL/Key + sites)."""

    getter = getattr(config, "get", None)
    if not callable(getter):
        return []
    sites = parse_sites(getter("sites"))
    url_raw = str(getter("site_url") or getter("url") or "").strip()
    key = strip_bearer(str(getter("site_key") or getter("key") or "").strip())
    if not url_raw:
        if not key:
            return sites
        return [
            SiteConfig(
                name=site.name,
                base_url=site.base_url,
                email=site.email,
                password=site.password,
                access_token=site.access_token or key,
            )
            for site in sites
        ]
    url = normalize_base_url(url_raw)
    primary = SiteConfig(
        name=urlparse(url).netloc,
        base_url=url,
        access_token=key,
    )
    rest: list[SiteConfig] = []
    for site in sites:
        if site.base_url.rstrip("/") == url:
            if not primary.access_token:
                primary.access_token = site.access_token
            if not primary.email:
                primary.email = site.email
                primary.password = site.password
            if site.name:
                primary.name = site.name
            continue
        rest.append(site)
    return [primary, *rest]


def resolve_query(
    sites: list[SiteConfig], target: str, key: str = ""
) -> list[SiteConfig]:
    """Pick sites for one `/s2a` invocation. Inline key overrides saved credentials."""

    key = strip_bearer(key)
    text = (target or "").strip()
    if not text:
        if key and len(sites) == 1:
            site = sites[0]
            return [
                SiteConfig(
                    name=site.name,
                    base_url=site.base_url,
                    email=site.email,
                    password=site.password,
                    access_token=key,
                )
            ]
        return list(sites)
    if looks_like_url(text):
        url = normalize_base_url(text)
        for site in sites:
            if site.base_url.rstrip("/") == url:
                return [
                    SiteConfig(
                        name=site.name,
                        base_url=url,
                        email="" if key else site.email,
                        password="" if key else site.password,
                        access_token=key or site.access_token,
                    )
                ]
        return [
            SiteConfig(
                name=urlparse(url).netloc,
                base_url=url,
                access_token=key,
            )
        ]
    lowered = text.lower()
    matched = [site for site in sites if site.name.lower() == lowered]
    if not key:
        return matched
    return [
        SiteConfig(
            name=site.name,
            base_url=site.base_url,
            email=site.email,
            password=site.password,
            access_token=key,
        )
        for site in matched
    ]


def _append_rows(
    lines: list[str], heading: str, rows: list[ChannelRow], limit: int = 25
) -> None:
    if not rows:
        return
    lines.append(f"## {heading}")
    lines.append("")
    for row in rows[:limit]:
        title = row.title.replace("`", "'")
        status = row.status.replace("`", "'")
        lines.append(f"- `{title}` **{status}**")
        if row.extra:
            lines.append(f"  {row.extra}")
    if len(rows) > limit:
        lines.append("")
        lines.append(f"... 还有 {len(rows) - limit} 条未显示")
    lines.append("")


def format_report(report: SiteReport) -> str:
    """Render a SiteReport as Markdown for chat (QQ native md / plain md text)."""

    monitor_url = f"{report.base_url}/monitor"
    lines = [f"# {report.site_name}", ""]
    if report.site_subtitle:
        lines.append(f"> {report.site_subtitle}")
        lines.append("")
    lines.append(f"[打开渠道状态页]({monitor_url})")
    lines.append("")
    online = "在线" if report.online else "离线"
    if report.monitor_enabled is None:
        monitor = "未知"
    elif report.monitor_enabled:
        mode = report.monitor_mode or "?"
        window = report.time_range or "90m"
        monitor = f"开启 ({mode} · {window})"
    else:
        monitor = "关闭"
    lines.append(f"- **站点**：{online}")
    lines.append(f"- **渠道监控**：{monitor}")
    if report.overall:
        lines.append(f"- **整体**：{report.overall}")
    lines.append("")
    _append_rows(lines, "渠道", report.channels)
    _append_rows(lines, "模型", report.models)
    if report.auth_needed and not report.channels and not report.models:
        lines.append("这就是网页 `/monitor` 上的渠道状态，需要普通用户登录后才能读取。")
        lines.append("")
        lines.append(
            "请在插件配置填写 **站点 URL** 和 **Key**（浏览器 Local Storage 的 `auth_token`，"
            "不是 `sk-` API Key），或发送：`/s2a https://站点地址 Key`"
        )
        lines.append("")
    if report.error:
        lines.append(f"**说明**：{report.error}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
