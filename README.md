# astrbot_plugin_sub2api_health

AstrBot 插件：查询 [Sub2API](https://github.com/Wei-Shaw/sub2api) 实时渠道状态，并用**独立生图渠道**调用你的模型生成状态图。

灵感与接口来源：[Wei-Shaw/sub2api](https://github.com/Wei-Shaw/sub2api) 的用户渠道监控页（`/monitor`）及其 REST API。本插件不包含 Sub2API 源码。

## 怎么用

在 AstrBot WebUI → 插件 → Sub2API 渠道状态，填两套互不混用的凭据：

### 1. 监测站点（拉实时数据）

| 字段 | 填什么 |
|------|--------|
| **【监测站点】URL** | 网站根地址，例如 `https://www.deponia.me`（不要带 `/monitor`） |
| **【监测站点】Key** | 面板 JWT。浏览器打开站点并登录后：F12 → Application → Local Storage → `auth_token` |

### 2. 生图渠道（专门用来画状态图）

单独空出一组配置，调用你绑定了生图能力的分组 / 模型：

| 字段 | 填什么 |
|------|--------|
| **生图 API URL** | OpenAI 兼容根地址，例如 `https://www.deponia.me`（插件请求 `POST /v1/images/generations`）。可以和监测站点同一个站，也可以是别的网关。 |
| **生图 API Key** | `sk-` 开头的 API Key，绑定到**允许生图**的分组 |
| **生图模型名** | 该渠道里的模型 ID，例如 `dall-e-3` / `gpt-image-1` / 你在 Sub2API 配置的生图模型 |

三项都填才会走模型生图。缺任何一项时，插件用内置 Pillow 深色监测图。模型失败且「回退本地图」开启时同样走 Pillow。

> **两套 Key 不要混。** 监测必须用面板 JWT（`auth_token`）；`sk-` 只能打模型网关，读不了 `/monitor`。生图 Key 也不要发到群聊。

然后聊天发送：

```
/s2a
/s2a https://www.deponia.me
/s2a https://www.deponia.me <面板JWT>
```

别名：`/sub2api`、`/渠道状态`。命令后面跟的是**监测** URL / JWT，不会拿来当生图 Key。

生成模型画出的图是示意风，数字来自实时监测数据，但像素不会和 TokensFree 页面逐点一致。需要更接近原版排版时，关掉生图渠道或让它回退到本地 Pillow 图。

## 会请求哪些接口

监测（面板 JWT）：

1. `/health`、`/api/v1/settings/public`（公开）
2. V2：`/api/v1/channel-monitor-v2/snapshot`、`matrix`、`models`
3. V1：`/api/v1/channel-monitors`

生图（`sk-` API Key，可选）：

- `POST /v1/images/generations`（`response_format=b64_json`，也接受返回图片 URL）

默认回复 **渠道状态图**。`reply_style` 可改为 `markdown` 或 `both`。

## 开发

按 [AstrBot 插件开发指南](https://docs.astrbot.app/dev/star/plugin-new.html)，把本仓库放到 `AstrBot/data/plugins/` 后启动 AstrBot。

```bash
ln -s /path/to/astrbot_plugin_sub2api_health ~/astrbot/data/plugins/astrbot_plugin_sub2api_health
cd ~/astrbot && uv run main.py
```

测试：

```bash
python -m unittest tests/test_client.py tests/test_dashboard.py tests/test_image_channel.py
```

网络请求使用 `httpx`（异步），本地监测图使用 `pillow`。
