# astrbot_plugin_sub2api_health

AstrBot 插件：按站点 URL 查询 [Sub2API](https://github.com/Wei-Shaw/sub2api) 的可用渠道和渠道状态。

灵感与接口来源：[Wei-Shaw/sub2api](https://github.com/Wei-Shaw/sub2api) 的用户渠道监控页（`/monitor`）及其 REST API。本插件不包含 Sub2API 源码。

## 能做什么

在 AstrBot 插件配置里填入 Sub2API 网站地址，例如 `https://www.deponia.me`，然后在聊天中发送：

```
/s2a
/s2a https://www.deponia.me
/s2a deponia
```

别名：`/sub2api`、`/渠道状态`。

插件会读取网页 `/monitor` 上同一套数据：

1. 访问站点 `/health` 与公开配置 `/api/v1/settings/public`，确认这是 Sub2API、渠道监控是否开启、当前是 V1 还是 V2。
2. 若配置了该站点的登录邮箱/密码（或 JWT），再拉取 **渠道状态页** 的表格：
   - **V2 渠道维度**（deponia.me 当前模式）：`GET /api/v1/channel-monitor-v2/matrix?group_by=platform_group`
   - **V2 模型**：`GET /api/v1/channel-monitor-v2/models`
   - 顶部汇总：`GET /api/v1/channel-monitor-v2/snapshot`
   - **V1** 探活列表：`GET /api/v1/channel-monitors`

输出为 **深色监测图**（类似 TokensFree 状态页：分组、可用率、延迟、最近记录色块），也可在插件配置 `reply_style` 里改成 `markdown` 或 `both`。

- `image`（默认）：发 PNG 监测图
- `markdown`：发 Markdown 文本（关闭 AstrBot 长文本转图片）
- `both`：先图后文

QQ 官方机器人若已开通原生 Markdown 权限会渲染文本；NapCat / 协议端对 Markdown 显示为原文。监测图在各端都是普通图片。

> 重要：Sub2API **没有公开的免登录渠道状态接口**。只填网址可以确认站点在线、监控开关和模式；要看到具体渠道（如 Claude/OpenAI 分组是否 healthy）必须用该站账号登录。

## 配置

在 AstrBot WebUI → 插件 → Sub2API 渠道状态：

| 字段 | 说明 |
|------|------|
| 显示名称 | 用于 `/s2a 名称` 指定站点 |
| 站点地址 | 根 URL，例如 `https://www.deponia.me`（不要填 `/monitor`） |
| 登录邮箱 / 密码 | 用于 `POST /api/v1/auth/login` |
| JWT（可选） | 已有 `access_token` 时可直接填，优先于账号密码 |
| V2 监控时间窗口 | `90m` / `24h` / `7d` / `30d` |
| 回复样式 | `image`（默认，深色监测图）/ `markdown` / `both` |

## 开发

按 [AstrBot 插件开发指南](https://docs.astrbot.app/dev/star/plugin-new.html)，把本仓库放到 `AstrBot/data/plugins/` 后启动 AstrBot。

```bash
# 在已有 AstrBot 主机中加载
ln -s /path/to/astrbot_plugin_sub2api_health ~/astrbot/data/plugins/astrbot_plugin_sub2api_health
cd ~/astrbot && uv run main.py
```

测试：

```bash
python -m unittest tests/test_client.py tests/test_dashboard.py
```

网络请求使用 `httpx`（异步），不使用 `requests`。监测图使用 `pillow` 绘制，依赖已写入 `requirements.txt`。
