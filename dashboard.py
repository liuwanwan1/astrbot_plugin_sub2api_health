"""Dark status-dashboard image, similar to TokensFree relay monitors."""

from __future__ import annotations

import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

from PIL import Image, ImageDraw, ImageFont

if TYPE_CHECKING:
    from client import ChannelRow, SiteReport

BG = (8, 12, 22)
CARD = (16, 24, 40)
CARD_ALT = (20, 30, 50)
HEADER = (12, 18, 32)
BORDER = (36, 52, 78)
TEAL = (46, 230, 197)
TEAL_DIM = (16, 42, 58)
TEXT = (232, 238, 248)
MUTED = (138, 160, 184)
GREEN = (34, 197, 94)
YELLOW = (234, 179, 8)
RED = (239, 68, 68)
SLATE = (51, 65, 85)
WHITE = (255, 255, 255)
GREEN_BG = (12, 42, 28)
YELLOW_BG = (48, 40, 12)
RED_BG = (48, 16, 22)
MUTED_BG = (24, 32, 44)

SPARK_COLORS = {
    "ok": GREEN,
    "warn": YELLOW,
    "bad": RED,
    "none": SLATE,
}

WIDTH = 1240
PAD = 24
SPARK_COUNT = 30
MAX_ROWS = 80
FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
]


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in FONT_CANDIDATES:
        if not os.path.isfile(path):
            continue
        try:
            return ImageFont.truetype(path, size, index=0)
        except OSError:
            continue
    return ImageFont.load_default()


def _text_width(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont) -> int:
    box = draw.textbbox((0, 0), text, font=font)
    return int(box[2] - box[0])


def _truncate(
    draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_w: int
) -> str:
    if _text_width(draw, text, font) <= max_w:
        return text
    ellipsis = "…"
    keep = text
    while keep and _text_width(draw, keep + ellipsis, font) > max_w:
        keep = keep[:-1]
    return keep + ellipsis


def _round_rect(draw: ImageDraw.ImageDraw, xy, fill, radius: int = 14, outline=None):
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=1)


def _spark_state(status: str) -> str:
    text = (status or "").lower()
    if status.startswith("健康") or text in {"healthy", "ok", "success", "available"}:
        return "ok"
    if status.startswith("需关注") or text in {"warning", "degraded", "slow"}:
        return "warn"
    if status.startswith("异常") or text in {"critical", "failed", "error", "abnormal"}:
        return "bad"
    return "none"


def _latest_spark(row: ChannelRow) -> str:
    for state in reversed(row.sparkline or []):
        if state != "none":
            return state
    return _spark_state(row.status)


def _status_label(row: ChannelRow) -> tuple[str, tuple[int, int, int]]:
    state = _latest_spark(row)
    if state == "ok":
        return "可用", GREEN
    if state == "warn":
        return "需关注", YELLOW
    if state == "none":
        return "无流量", MUTED
    return "异常", RED


def _metric_color(kind: str, value: float | None) -> tuple[int, int, int]:
    if value is None:
        return MUTED
    if kind == "avail":
        pct = value * 100
        if pct >= 80:
            return GREEN
        if pct >= 50:
            return YELLOW
        return RED
    if value < 3000:
        return GREEN
    if value < 8000:
        return YELLOW
    return RED


def _group_rows(rows: list[ChannelRow]) -> list[tuple[str, list[ChannelRow]]]:
    order: list[str] = []
    grouped: dict[str, list[ChannelRow]] = {}
    for row in rows:
        name = row.group or "其他"
        if name not in grouped:
            order.append(name)
            grouped[name] = []
        grouped[name].append(row)
    return [(name, grouped[name]) for name in order]


def _avg(values: list[float]) -> float | None:
    if not values:
        return None
    return sum(values) / len(values)


def _format_latency(ms: float | None) -> str:
    if ms is None:
        return "—"
    if ms >= 1000:
        return f"{ms / 1000:.1f}s"
    return f"{int(ms)}ms"


def render_dashboard(report: SiteReport, output_path: str | None = None) -> str:
    """Render a dark monitoring dashboard PNG and return the file path."""

    rows = list(report.dashboard_rows or report.channels or report.models)
    truncated = max(0, len(rows) - MAX_ROWS)
    rows = rows[:MAX_ROWS]
    groups = _group_rows(rows) if rows else []

    header_h = 86
    kpi_h = 88
    group_header_h = 42
    table_header_h = 28
    row_h = 44
    gap = 14
    footer_h = 40
    body = 80 if not groups else 0
    for _, items in groups:
        body += group_header_h + table_header_h + row_h * max(len(items), 1) + gap
    height = PAD + header_h + 12 + kpi_h + 16 + body + footer_h + PAD

    image = Image.new("RGB", (WIDTH, height), BG)
    draw = ImageDraw.Draw(image)
    font_title = _font(28)
    font_sub = _font(14)
    font_kpi = _font(24)
    font_kpi_label = _font(13)
    font_group = _font(17)
    font_row = _font(15)
    font_small = _font(12)
    font_badge = _font(12)

    draw.rectangle((0, 0, WIDTH, header_h), fill=HEADER)
    draw.rectangle((0, header_h - 3, WIDTH, header_h), fill=TEAL)

    title = f"{report.site_name} 中转站状态监测"
    draw.text((PAD, 16), title, font=font_title, fill=WHITE)
    draw.text((PAD, 52), report.base_url, font=font_sub, fill=TEAL)

    checked = report.checked_at or datetime.now(timezone.utc).strftime(
        "%Y-%m-%d %H:%M:%S"
    )
    if checked.endswith("Z"):
        checked = checked.replace("T", " ").replace("Z", "")
    stamp_w = _text_width(draw, checked, font_sub)
    draw.text((WIDTH - PAD - stamp_w, 52), checked, font=font_sub, fill=MUTED)
    overall = (report.overall or "").split(" · ", 1)[0].strip()
    if overall:
        ow = _text_width(draw, overall, font_title)
        color = (
            GREEN
            if overall.startswith("健康")
            else YELLOW
            if overall.startswith("需关注")
            else RED
            if overall.startswith("异常")
            else TEAL
        )
        draw.text((WIDTH - PAD - ow, 14), overall, font=font_title, fill=color)

    y = header_h + 14
    window_n = SPARK_COUNT
    for row in rows:
        if row.sparkline:
            window_n = max(window_n, min(SPARK_COUNT, len(row.sparkline)))
            break
    avail_values = [r.availability for r in rows if r.availability is not None]
    lat_values = [r.latency_ms for r in rows if r.latency_ms is not None]
    avg_avail = (
        report.success_rate if report.success_rate is not None else _avg(avail_values)
    )
    avg_lat = report.latency_ms if report.latency_ms is not None else _avg(lat_values)
    kpis = [
        ("中转站", "1"),
        ("模型总数", str(len(rows))),
        ("最近检测窗口", f"{window_n} 次"),
        (
            "平均可用率",
            f"{avg_avail * 100:.1f}%" if avg_avail is not None else "—",
        ),
        (
            "平均响应",
            f"{int(avg_lat)}ms" if avg_lat is not None else "—",
        ),
    ]
    card_gap = 12
    card_w = (WIDTH - PAD * 2 - card_gap * 4) // 5
    for i, (label, value) in enumerate(kpis):
        x = PAD + i * (card_w + card_gap)
        _round_rect(
            draw, (x, y, x + card_w, y + kpi_h - 8), CARD, radius=14, outline=BORDER
        )
        lw = _text_width(draw, label, font_kpi_label)
        draw.text(
            (x + (card_w - lw) / 2, y + 12), label, font=font_kpi_label, fill=MUTED
        )
        vw = _text_width(draw, value, font_kpi)
        fill = TEAL if i >= 3 else WHITE
        draw.text((x + (card_w - vw) / 2, y + 38), value, font=font_kpi, fill=fill)
    y += kpi_h + 10

    cols = {
        "idx": PAD + 14,
        "name": PAD + 54,
        "latency": 430,
        "avail": 560,
        "spark": 690,
        "status": WIDTH - PAD - 108,
    }
    spark_w, spark_h, spark_gap = 8, 14, 2

    if not groups:
        _round_rect(
            draw, (PAD, y, WIDTH - PAD, y + 78), CARD, radius=16, outline=BORDER
        )
        if report.auth_needed:
            msg = "渠道明细需要登录。请在插件配置填写该站邮箱/密码或 JWT。"
        else:
            msg = report.error or "暂无渠道数据。"
        draw.text((PAD + 24, y + 28), msg, font=font_row, fill=MUTED)
        y += 90
    else:
        for group_name, items in groups:
            group_avail = _avg(
                [r.availability for r in items if r.availability is not None]
            )
            avail_txt = f"{group_avail * 100:.1f}%" if group_avail is not None else "—"
            block_h = group_header_h + table_header_h + row_h * len(items)
            _round_rect(
                draw,
                (PAD, y, WIDTH - PAD, y + block_h),
                CARD,
                radius=16,
                outline=BORDER,
            )
            draw.text((PAD + 16, y + 10), group_name, font=font_group, fill=WHITE)
            meta = f"{len(items)} 个模型"
            draw.text(
                (
                    PAD + 16 + _text_width(draw, group_name, font_group) + 14,
                    y + 14,
                ),
                meta,
                font=font_small,
                fill=MUTED,
            )
            rate_color = _metric_color("avail", group_avail)
            rw = _text_width(draw, avail_txt, font_group)
            draw.text(
                (WIDTH - PAD - 16 - rw, y + 10),
                avail_txt,
                font=font_group,
                fill=rate_color,
            )
            hy = y + group_header_h
            draw.line((PAD + 8, hy, WIDTH - PAD - 8, hy), fill=BORDER, width=1)
            headers = [
                (cols["idx"], "#"),
                (cols["name"], "模型"),
                (cols["latency"], "响应延迟"),
                (cols["avail"], "可用率"),
                (cols["spark"], "最近 30 次记录"),
                (cols["status"], "最新状态"),
            ]
            for hx, label in headers:
                draw.text((hx, hy + 6), label, font=font_small, fill=MUTED)
            for i, row in enumerate(items):
                ry = hy + table_header_h + i * row_h
                if i % 2 == 1:
                    draw.rectangle(
                        (PAD + 8, ry, WIDTH - PAD - 8, ry + row_h), fill=CARD_ALT
                    )
                idx_box = (cols["idx"], ry + 11, cols["idx"] + 28, ry + 33)
                _round_rect(draw, idx_box, TEAL_DIM, radius=5, outline=TEAL)
                idx_s = f"{i + 1:02d}"
                iw = _text_width(draw, idx_s, font_badge)
                draw.text(
                    (cols["idx"] + (28 - iw) / 2, ry + 14),
                    idx_s,
                    font=font_badge,
                    fill=TEAL,
                )
                name = row.model or row.title
                name = _truncate(
                    draw, name, font_row, cols["latency"] - cols["name"] - 12
                )
                draw.text((cols["name"], ry + 12), name, font=font_row, fill=TEXT)

                lat = _format_latency(row.latency_ms)
                draw.text(
                    (cols["latency"], ry + 12),
                    lat,
                    font=font_row,
                    fill=_metric_color("lat", row.latency_ms),
                )
                avail = (
                    f"{row.availability * 100:.1f}%"
                    if row.availability is not None
                    else "—"
                )
                draw.text(
                    (cols["avail"], ry + 12),
                    avail,
                    font=font_row,
                    fill=_metric_color("avail", row.availability),
                )

                spark = list(row.sparkline or [])
                if not spark:
                    spark = [_spark_state(row.status)]
                spark = (["none"] * (SPARK_COUNT - len(spark)) + spark)[-SPARK_COUNT:]
                sx = cols["spark"]
                sy = ry + 15
                for j, state in enumerate(spark):
                    color = SPARK_COLORS.get(state, SLATE)
                    bx = sx + j * (spark_w + spark_gap)
                    draw.rounded_rectangle(
                        (bx, sy, bx + spark_w, sy + spark_h), radius=2, fill=color
                    )

                label, color = _status_label(row)
                pill_bg = (
                    GREEN_BG
                    if label == "可用"
                    else YELLOW_BG
                    if label == "需关注"
                    else MUTED_BG
                    if label == "无流量"
                    else RED_BG
                )
                pw = _text_width(draw, label, font_badge) + 32
                px = cols["status"]
                _round_rect(draw, (px, ry + 10, px + pw, ry + 34), pill_bg, radius=12)
                draw.ellipse((px + 8, ry + 16, px + 16, ry + 24), fill=color)
                draw.text((px + 20, ry + 14), label, font=font_badge, fill=color)
            y += block_h + gap

    footer = (
        "数据来自 Sub2API /monitor  ·  绿=可用  ·  黄=需关注  ·  红=异常  ·  灰=无流量"
    )
    if truncated:
        footer += f"  ·  仅显示前 {MAX_ROWS} 条，另有 {truncated} 条未画出"
    draw.text((PAD, height - PAD - 18), footer, font=font_small, fill=MUTED)

    if output_path is None:
        handle = tempfile.NamedTemporaryFile(
            prefix="s2a-dashboard-", suffix=".png", delete=False
        )
        output_path = handle.name
        handle.close()
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    image.save(output_path, format="PNG", optimize=True)
    return output_path
