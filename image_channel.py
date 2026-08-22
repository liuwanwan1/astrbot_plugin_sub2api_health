"""Dedicated image-generation channel: call the operator's model via URL + API key."""

from __future__ import annotations

import base64
import tempfile
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx

try:
    from .client import (
        USER_AGENT,
        ChannelRow,
        SiteReport,
        Sub2APIError,
        format_ms,
        unwrap_envelope,
    )
except ImportError:  # pragma: no cover
    from client import (
        USER_AGENT,
        ChannelRow,
        SiteReport,
        Sub2APIError,
        format_ms,
        unwrap_envelope,
    )

IMAGES_PATH = "/v1/images/generations"


@dataclass
class ImageChannel:
    """OpenAI-compatible image API bound to a dedicated 生图 grouping/key."""

    base_url: str
    api_key: str
    model: str
    size: str = ""
    timeout_seconds: float = 90.0
    fallback_local: bool = True

    def generations_url(self) -> str:
        return image_generations_endpoint(self.base_url)


def image_generations_endpoint(raw: str) -> str:
    """Build `/v1/images/generations` from a pasted API root or origin."""

    text = (raw or "").strip()
    if not text:
        raise Sub2APIError("生图渠道 URL 不能为空")
    if "://" not in text:
        text = "https://" + text
    parsed = urlparse(text)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise Sub2APIError(f"无效的生图渠道 URL: {raw}")
    origin = f"{parsed.scheme}://{parsed.netloc}"
    path = (parsed.path or "").rstrip("/")
    if path.endswith("/images/generations"):
        return origin + path
    if path.endswith("/v1"):
        return origin + path + "/images/generations"
    if path in {"", "/"}:
        return origin + IMAGES_PATH
    return origin + path + IMAGES_PATH


def _as_mapping(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    getter = getattr(value, "get", None)
    if not callable(getter):
        return {}
    keys = (
        "url",
        "key",
        "model",
        "size",
        "timeout_seconds",
        "fallback_local",
        "image_url",
        "image_key",
        "image_model",
        "image_size",
        "image_timeout_seconds",
        "image_fallback_local",
        "image_channel",
    )
    out: dict[str, Any] = {}
    for key in keys:
        item = getter(key)
        if item is not None:
            out[key] = item
    return out


def _first_str(*values: Any) -> str:
    for value in values:
        text = str(value or "").strip()
        if text:
            return text
    return ""


def parse_image_channel(config: Any) -> ImageChannel | None:
    """Read the dedicated 生图渠道. Incomplete config is ignored (use local Pillow)."""

    root = _as_mapping(config)
    nested = _as_mapping(root.get("image_channel"))
    url = _first_str(nested.get("url"), nested.get("image_url"), root.get("image_url"))
    key = _first_str(nested.get("key"), nested.get("image_key"), root.get("image_key"))
    if key.lower().startswith("bearer "):
        key = key[7:].strip()
    model = _first_str(
        nested.get("model"), nested.get("image_model"), root.get("image_model")
    )
    if not url or not key or not model:
        return None
    size = _first_str(
        nested.get("size"), nested.get("image_size"), root.get("image_size")
    )
    timeout_raw = nested.get("timeout_seconds")
    if timeout_raw is None:
        timeout_raw = nested.get("image_timeout_seconds")
    if timeout_raw is None:
        timeout_raw = root.get("image_timeout_seconds")
    try:
        timeout = float(timeout_raw if timeout_raw is not None else 90)
    except (TypeError, ValueError):
        timeout = 90.0
    fallback = nested.get("fallback_local")
    if fallback is None:
        fallback = nested.get("image_fallback_local")
    if fallback is None:
        fallback = root.get("image_fallback_local")
    if fallback is None:
        fallback_local = True
    elif isinstance(fallback, str):
        fallback_local = fallback.strip().lower() not in {"0", "false", "no", "off"}
    else:
        fallback_local = bool(fallback)
    return ImageChannel(
        base_url=url,
        api_key=key,
        model=model,
        size=size,
        timeout_seconds=max(10.0, timeout),
        fallback_local=fallback_local,
    )


def _row_line(row: ChannelRow) -> str:
    lat = format_ms(row.latency_ms)
    if row.availability is None:
        avail = "-"
    else:
        avail = f"{row.availability * 100:.1f}%"
    name = row.model or row.title
    group = row.group or "其他"
    return f"- [{group}] {name}: 延迟 {lat}, 可用率 {avail}, 状态 {row.status}"


def build_image_prompt(report: SiteReport) -> str:
    """Turn live /monitor data into a TokensFree-style dashboard drawing prompt."""

    rows = list(report.dashboard_rows or report.channels or report.models)
    avail = (
        f"{report.success_rate * 100:.1f}%" if report.success_rate is not None else "-"
    )
    lat = format_ms(report.latency_ms)
    lines = [
        "Generate a high-fidelity UI screenshot of a dark monitoring dashboard.",
        "Style: TokensFree 中转站状态监测 — deep navy background, teal accents,",
        "rounded KPI cards, grouped tables, 30-block green/yellow/red sparklines,",
        "status pills 可用/异常. Chinese labels. Not a photo, not 3D.",
        f"Title: {report.site_name} 中转站状态监测",
        f"URL: {report.base_url}",
        f"Overall: {report.overall or '-'}",
        f"KPI 中转站=1, 模型总数={len(rows)}, 平均可用率={avail}, 平均响应={lat}",
        "Rows:",
    ]
    for row in rows[:40]:
        lines.append(_row_line(row))
    if len(rows) > 40:
        lines.append(f"... and {len(rows) - 40} more rows")
    lines.append("Use the exact numbers above. Landscape 16:9 dashboard.")
    return "\n".join(lines)


def _decode_b64_image(raw: str) -> bytes:
    text = (raw or "").strip()
    if "," in text and text.lower().startswith("data:"):
        text = text.split(",", 1)[1]
    return base64.b64decode(text)


def _write_image(data: bytes, suffix: str = ".png") -> str:
    handle = tempfile.NamedTemporaryFile(
        prefix="s2a-model-", suffix=suffix, delete=False
    )
    handle.write(data)
    handle.close()
    return handle.name


def _extract_openai_error(payload: Any, status_code: int) -> str:
    if isinstance(payload, dict):
        err = payload.get("error")
        if isinstance(err, dict) and err.get("message"):
            return str(err["message"])
        if isinstance(err, str) and err.strip():
            return err
        if payload.get("message"):
            return str(payload["message"])
    return f"生图接口 HTTP {status_code}"


def _normalize_generations_payload(payload: Any, status_code: int) -> dict[str, Any]:
    if isinstance(payload, dict) and "data" not in payload and "code" in payload:
        payload = unwrap_envelope(payload, status_code)
    if isinstance(payload, list):
        return {"data": payload}
    if isinstance(payload, dict):
        return payload
    raise Sub2APIError("生图接口返回无法识别的 JSON")


async def generate_status_image(
    channel: ImageChannel,
    report: SiteReport,
    *,
    client: httpx.AsyncClient | None = None,
) -> str:
    """Call `/v1/images/generations` and return a local image path."""

    prompt = build_image_prompt(report)
    body: dict[str, Any] = {
        "model": channel.model,
        "prompt": prompt,
        "n": 1,
        "response_format": "b64_json",
    }
    if channel.size:
        body["size"] = channel.size
    headers = {
        "Authorization": f"Bearer {channel.api_key}",
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }
    url = channel.generations_url()
    own_client = client is None
    http = client or httpx.AsyncClient(
        timeout=channel.timeout_seconds, follow_redirects=True
    )
    try:
        try:
            response = await http.post(url, headers=headers, json=body)
        except httpx.TimeoutException as exc:
            raise Sub2APIError("生图接口超时") from exc
        except httpx.RequestError as exc:
            raise Sub2APIError(f"生图接口请求失败: {exc}") from exc
        try:
            payload = response.json()
        except ValueError as exc:
            raise Sub2APIError(
                f"生图接口返回非 JSON ({response.status_code})",
                status_code=response.status_code,
            ) from exc
        if response.status_code >= 400:
            raise Sub2APIError(
                _extract_openai_error(payload, response.status_code),
                status_code=response.status_code,
            )
        payload = _normalize_generations_payload(payload, response.status_code)
        items = payload.get("data")
        if not isinstance(items, list) or not items:
            raise Sub2APIError("生图接口没有返回图片")
        first = items[0] if isinstance(items[0], dict) else {}
        if first.get("b64_json"):
            return _write_image(_decode_b64_image(str(first["b64_json"])))
        image_url = str(first.get("url") or "").strip()
        if not image_url:
            raise Sub2APIError("生图接口没有返回 b64_json 或 url")
        parsed = urlparse(image_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise Sub2APIError("生图接口返回了无效的图片 URL")
        try:
            downloaded = await http.get(image_url)
        except httpx.TimeoutException as exc:
            raise Sub2APIError("下载生图结果超时") from exc
        except httpx.RequestError as exc:
            raise Sub2APIError(f"无法下载生图结果: {exc}") from exc
        if downloaded.status_code >= 400 or not downloaded.content:
            raise Sub2APIError("无法下载生图模型返回的图片 URL")
        suffix = ".png"
        ctype = (downloaded.headers.get("content-type") or "").lower()
        if "jpeg" in ctype or "jpg" in ctype:
            suffix = ".jpg"
        elif "webp" in ctype:
            suffix = ".webp"
        return _write_image(downloaded.content, suffix)
    finally:
        if own_client:
            await http.aclose()
