# astrbot_plugin_sub2api_health

AstrBot 插件：填写 [Sub2API](https://github.com/Wei-Shaw/sub2api) 站点 **URL + Key**，生成实时渠道状态图。

灵感与接口来源：[Wei-Shaw/sub2api](https://github.com/Wei-Shaw/sub2api) 的用户渠道监控页（`/monitor`）及其 REST API。本插件不包含 Sub2API 源码。

## 怎么用

在 AstrBot WebUI → 插件 → Sub2API 渠道状态，填两项：

| 字段 | 填什么 |
|------|--------|
| **站点 URL** | 网站根地址，例如 `https://www.deponia.me`（不要带 `/monitor`） |
| **Key** | 面板 JWT。浏览器打开站点并登录后：F12 → Application → Local Storage → `auth_token` |

然后聊天发送：

```
/s2a
/s2a https://www.deponia.me
/s2a https://www.deponia.me <Key>
```

别名：`/sub2api`、`/渠道状态`。

未在配置里保存时，也可以一次性把 URL 和 Key 跟在命令后面。Key 建议写在插件配置里，不要发到群聊。

> **Key 不是 API Key。** `sk-` 开头的密钥只能调模型网关，不能读 `/monitor`。渠道状态要用面板 JWT（`auth_token`）。

## 会请求哪些接口

1. `/health`、`/api/v1/settings/public`（公开，确认站点在线、监控开关、V1/V2）
2. 带 Key 之后拉渠道状态页同一套数据：
   - V2：`/api/v1/channel-monitor-v2/snapshot`、`matrix`、`models`
   - V1：`/api/v1/channel-monitors`

默认回复 **深色实时监测图**（分组、可用率、延迟、最近 30 次色块）。`reply_style` 可改为 `markdown` 或 `both`。

## 开发

按 [AstrBot 插件开发指南](https://docs.astrbot.app/dev/star/plugin-new.html)，把本仓库放到 `AstrBot/data/plugins/` 后启动 AstrBot。

```bash
ln -s /path/to/astrbot_plugin_sub2api_health ~/astrbot/data/plugins/astrbot_plugin_sub2api_health
cd ~/astrbot && uv run main.py
```

测试：

```bash
python -m unittest tests/test_client.py tests/test_dashboard.py
```

网络请求使用 `httpx`（异步），监测图使用 `pillow`。
