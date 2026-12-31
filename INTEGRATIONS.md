# 外部项目接入记录

## StreamCap / StreamGet

已在 `boss_dashboard/streamcap_adapter.py` 封装抖音房间检查和直接流地址获取。调用链来自 StreamGet 的公开文档和实现，使用 `DouyinLiveStream`、`fetch_web_stream_data`、`fetch_stream_url` 以及返回对象的 `record_url` / `flv_url` / `m3u8_url`。`recorder.py` 只接收最终流地址，因此不录制桌面画面。

StreamCap 本身是 Apache-2.0，当前版本声明 Python 3.10+，依赖 `streamget` 和 FFmpeg。项目没有复制 StreamCap 的 UI 或内部文件，避免把 Flet 应用和老板看台的业务状态耦合在一起。

## Dycast Desktop

[Dycast Desktop v1.4.1](https://github.com/qinant/dycast-desktop/releases/tag/v1.4.1) 采用 [MIT 许可](https://github.com/qinant/dycast-desktop/blob/v1.4.1/LICENSE)，版权归 qinant 所有。老板看台通过 [WebSocket 转发协议](https://github.com/qinant/dycast-desktop/blob/v1.4.1/README.md#websocket-转发协议) 和 JSONL 文件读取数据。

1. 在老板看台开启互动接收，记下监听端口。在 Dycast 中连接直播间，勾选需要转发或录制的类型。
2. 将 Dycast 的 WS 地址设为 `ws://127.0.0.1:端口/dycast/数字房间号`。房间号取自直播间网址。也可省略路径，由首条房间信息的 `roomNum` 绑定，缺少时回退到 `roomId`。切换直播间须重新连接。房间冲突时，接收器拒收整批并断开该连接。
3. 历史数据可导入 Dycast 的 UTF-8 JSONL，导入时选择所属房间。原始文件每行一条消息，时间戳通常为毫秒。实时转发没有时间戳时采用接收时刻。

在线人数只取 `room.audienceCount`。弹幕与表情、进场和关注按消息计次。点赞使用当次文案中的数量，礼物取 `gift.count` 并跳过重复结束标记。累计点赞和粉丝总数不作为增量。未收到的指标留空。按 [上游转发逻辑](https://github.com/qinant/dycast-desktop/blob/v1.4.1/src/views/IndexView.vue)，部分房间统计可能只在 Dycast 内显示。

请只向可信本机服务转发。[上游原生中继](https://github.com/qinant/dycast-desktop/blob/v1.4.1/src-tauri/src/ws_relay.rs) 的握手可能附带 Cookie。接收器仅监听 `127.0.0.1`，不记录请求头，保留本地弹幕正文。未测试真实 Dycast 转发或历史文件导入。

## iPhone-use

[iPhone Use v2.0.3](https://github.com/YueChen-C/iPhone-use/releases/tag/v2.0.3) 采用 [MIT 许可](https://github.com/YueChen-C/iPhone-use/blob/v2.0.3/LICENSE)，版权归 YueChen 所有。根据[上游手册](https://github.com/YueChen-C/iPhone-use/blob/v2.0.3/docs/user-guide.md#http-api)启动 Mac 上的 iPhoneUse.app，连接并授权手机，确认投屏与输入方式。USB 触控为实验功能，需满足对应系统、开发者模式与开发者镜像条件。未连接手机时，直播流录制可独立运行。

默认地址为 `http://127.0.0.1:7390`，通过 `BOSS_DASHBOARD_IPHONE_URL` 可更改本机端口。[上游 HTTP 服务](https://github.com/YueChen-C/iPhone-use/blob/v2.0.3/Sources/iPhoneUse/API/HTTPServer.swift) 没有令牌认证。适配器只访问回环地址，禁止重定向，请勿将端口暴露到网络。

| 操作 | 请求和单位 |
| --- | --- |
| 枚举与画面 | `GET /devices` 枚举投屏设备，`GET /screenshot?device=完整设备ID` 取得原尺寸 JPEG。投屏已连接不能保证触控就绪。 |
| 点击 | `tap` 接收原图像素 `x, y`。 |
| 滑动 | `swipe` 接收 `x1, y1, x2, y2, duration_ms`，默认 300 毫秒。适配器转换为两点数组和秒数。 |
| 输入、回主屏 | `type` 接收 `text`，实际输入取决于手机键盘和输入法。`home` 无额外参数。 |

操作均明确指定完整设备 ID，收到上游确认后仍应检查手机画面。超时不会自动重发。仅用于已获授权的设备，未测试真机控制。

