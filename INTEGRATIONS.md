# 外部项目接入记录

## StreamCap / StreamGet

已在 `boss_dashboard/streamcap_adapter.py` 封装抖音房间检查和直接流地址获取。调用链来自 StreamGet 的公开文档和实现，使用 `DouyinLiveStream`、`fetch_web_stream_data`、`fetch_stream_url` 以及返回对象的 `record_url` / `flv_url` / `m3u8_url`。`recorder.py` 只接收最终流地址，因此不录制桌面画面。

StreamCap 本身是 Apache-2.0，当前版本声明 Python 3.10+，依赖 `streamget` 和 FFmpeg。项目没有复制 StreamCap 的 UI 或内部文件，避免把 Flet 应用和老板看台的业务状态耦合在一起。

## Dycast Desktop

Dycast Desktop README 明确提供结构化 WebSocket 转发和 JSONL 录制，消息覆盖聊天、Emoji、礼物、点赞、关注、进场、粉丝团、榜单和房间状态。后续适配器应只接收其结构化消息，把消息中的平台时间戳转换成直播场次的统一时间轴，并写入 `弹幕记录.jsonl`。

README 的 License 段明确标注 MIT。接入或分发时仍需保留版权和许可声明。当前代码没有复制 Dycast Desktop 源码。

## iPhone-use

iPhone-use README 和文档确认它按 Swift 模块拆分为 Devices、Capture、Input、API 和 MCP，支持 USB 投屏、多设备窗口、鼠标键盘输入以及本地 HTTP API / MCP。它采用 MIT License，但 USB 触控依赖 macOS、iOS 版本、开发者模式和匹配的设备镜像，必须在真实授权 iPhone 上单独验收。

第一阶段不让 iPhone 成为录制前置条件。后续应通过已安装的 iPhoneUse.app HTTP 服务或 MCP 进程接入，控制模块异常不能影响直播监控、录制和转写。

