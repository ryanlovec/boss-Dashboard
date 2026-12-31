# 外部项目接入记录

## 抖音与巨量千川后台

0.6 使用 [Playwright 持久化浏览器](https://playwright.dev/python/docs/api/class-browsertype#browser-type-launch-persistent-context) 操作用户选定的报表。用户在专用 Chrome 窗口登录与绑定。自动任务使用同一配置以无头模式打开网页，扫码、安全验证和续登录仍由用户处理。未复制日常浏览器配置，不导出 Cookie，也不会用 Codex 读取整个后台。绑定时只保留官方域名、路径及部分账户与视图参数。

- 抖音使用 [主播后台](https://anchor.douyin.com/) 或 [抖音电商罗盘](https://compass.jinritemai.com/)。参考 [电商罗盘说明](https://school.jinritemai.com/doudian/web/articlev0/113166?from=compass) 和 [douyin-live-export](https://github.com/lanhaiyue-web/douyin-live-export) 的直播复盘场景。后者未确认开源许可，本项目独立实现取数与分段对齐。
- 千川使用 [巨量千川](https://qianchuan.jinritemai.com/)。调研了 [巨量千川 MCP](https://open.oceanengine.com/labels/12/docs/1839622960207943) 和 [千川直播大屏采集工具](https://github.com/xiaoyu312/qianchuan-live-board-tool)。看台当前只读已授权页面，不要求另外注册开发者应用或提供广告操作权限。没有集成第三方登录程序或模拟投放操作。
- 从带日期和时间的列表行进入唯一匹配的直播详情，或从直接分时报表读取本场时段。支持 CSV、XLSX 活动表、可见表格及提供连续分钟提示的趋势图。页面须能在新窗口中按绑定地址重新打开。异步下载中心、仅有图片的图表、汇总卡片及仅小时报表无法保证读取。文件上限 16 MiB，XLSX 解压后上限 64 MiB，单表最多 5 万行、256 列、100 万格。
- 只保存约定的指标和商品字段。下载文件在本机临时目录解析，正常结束后清理。按实际录制分段的墙钟时间和 FFprobe 时长换算录像位置。跳过未录到的时间点，不补齐未知数值。部分分时行业务上可能沿用后台的统计延迟，无法还原每秒订单。
- 每个平台的同步状态和重试时间持久化在 SQLite。同步中或等待重试时暂停本场的 Codex 交付，录制其他主播不受影响。重试耗尽或登录失效时允许根据已有资料复盘。成功补采到变化后重新入队，内容相同不重复生成报告。已保存的手工导入有优先权。
- 参考 [测试与限制](STATUS.md)。真实账户是否具备对应分时表权限、平台是否允许保留登录状态，需要在本人账号上核对。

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

### 让本机 Codex 操作 iPhone

1. 在 macOS 14 或更高版本上，将 [iPhoneUse.app](https://github.com/YueChen-C/iPhone-use/releases) 放到 `/Applications` 或 `~/Applications`。在看台「手机控制」中点「启动投屏」。看台以后台静默模式启动 iPhone Use，手机画面直接显示在看台内。已运行的独立窗口可以在「投屏设置 → 重启投屏」后切换到后台。
2. 用 USB 数据线连接并解锁 iPhone，由本人确认「信任此电脑」，在 Mac 允许连接配件和 iPhone Use 使用摄像头。常规蓝牙控制需要在 iPhone 的「设置 → 辅助功能 → 触控 → 辅助触控」中开启辅助触控，再从「设备 → 蓝牙设备」完成配对。在看台确认投屏和触控状态。需要切换输入方式时，可从「投屏设置 → 打开 iPhone Use 设备设置」进入独立窗口。
3. 在「手机控制 → 连接 Codex」弹窗内点「连接 Codex」。看台使用本机 Codex CLI 注册 [iPhone Use 官方 MCP](https://github.com/YueChen-C/iPhone-use/blob/v2.0.3/README.md)，回读配置确认结果。若存在不同的同名配置，看台会保留它。已注册只代表工具配置可用，手机在线和触控状态需单独确认。
4. 在这台 Mac 上新开 Codex 会话，例如「用 iphone-use 列出设备。如果只有一台，查看当前屏幕并告诉我能做什么，先别点击。多台时等我选。」后续直接说明要完成的任务。可截图、点击、长按、滑动、回到主屏和键盘输入。文字工具发送 ASCII 按键，中文需使用手机拼音输入法并核对候选词。

该 MCP 对当前用户的 Codex 全局生效，可访问 iPhone Use 连接的设备。调用截图时，画面会作为模型输入。请断开无关设备，仅在本人授权下操作。显示手机页期间，看台从本机获取当前设备的预览图，不保存截图或归档手机内容。自动复盘进程忽略用户 MCP 配置。点「断开连接」会移除匹配的配置。要立即停止访问，退出 iPhone Use 或拔掉数据线，结束已有会话。

需要直接注册时，在确认没有同名自定义配置后，可用以下命令代替看台里的连接按钮。

```sh
codex mcp add iphone-use -- /Applications/iPhoneUse.app/Contents/MacOS/iphone-use mcp
```

### 已发现 USB 但没有画面

1. **投屏还没有建立**。在「访达」侧栏选中 iPhone，按提示在 Mac 和 iPhone 上[确认信任](https://support.apple.com/zh-cn/109054)。检查 Mac 是否已[允许连接配件](https://support.apple.com/zh-cn/102282)。在看台点「检查相机权限」，确认 [iPhone Use 可以访问摄像头](https://support.apple.com/zh-cn/guide/mac-help/mchlf6d108da/mac)。USB 画面采集需要此项权限。若刚刚授权，结束当前手机操作，再点「重启投屏」。这会短暂中断所有手机连接。
2. **iPhone Use 已有画面，看台仍在等待**。在看台核对所选手机。多台设备同时接入时，明确选择目标。看台会重试读取画面，拒绝显示来自其他设备的截图。若持续失败，核对本机服务端口和下方的设备 ID。不要重复发送控制指令。
3. **有画面，触控却未就绪**。先核对设备输入方式。选择蓝牙时，检查辅助触控、配对和指针校准。USB 触控仍为实验功能。参见 [iPhone Use 故障排查](https://github.com/YueChen-C/iPhone-use/blob/v2.0.3/docs/user-guide.md#L737-L745)。

### 看台手动控制

默认地址为 `http://127.0.0.1:7390`，通过 `BOSS_DASHBOARD_IPHONE_URL` 可更改本机端口。[上游 HTTP 服务](https://github.com/YueChen-C/iPhone-use/blob/v2.0.3/Sources/iPhoneUse/API/HTTPServer.swift) 没有令牌认证。适配器只访问回环地址，禁止重定向，请勿将端口暴露到网络。

| 操作 | 请求和单位 |
| --- | --- |
| 枚举与画面 | `GET /status` 读取 USB 数量、采集和输入状态，旧版缺少接口时用 `GET /devices` 枚举设备，`GET /screenshot?device=完整设备ID` 取得原尺寸 JPEG。投屏已连接不能保证触控就绪。 |
| 点击 | `tap` 接收原图像素 `x, y`。 |
| 滑动 | `swipe` 接收 `x1, y1, x2, y2, duration_ms`，默认 300 毫秒。适配器转换为两点数组和秒数。 |
| 输入、回主屏 | `type` 接收 `text`，实际输入取决于手机键盘和输入法。`home` 无额外参数。 |

操作均明确指定完整设备 ID，收到上游确认后仍应检查手机画面。超时不会自动重发。仅用于已获授权的设备，未测试真机控制。
