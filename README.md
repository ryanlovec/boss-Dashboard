# 老板看台 Boss Dashboard

第一阶段核心后端，目标是先打通真实抖音直播流的无人值守录制和本地中文转写。

## 已完成的真实接口研究

| 项目 | 许可证 | 已确认可复用能力 | 当前接入方式 |
|---|---|---|---|
| [StreamCap](https://github.com/ihmily/StreamCap) | Apache-2.0 | FFmpeg 录制、批量监控、循环检测、自动转码 | 复用其上游 `streamget` 的公开 Python API，并保留独立录制服务 |
| [Dycast Desktop](https://github.com/qinant/dycast-desktop) | MIT | WebSocket 结构化消息、JSONL 录制、弹幕和房间状态 | 下一阶段接收其 WebSocket/JSONL，不复制前端代码 |
| [iPhone-use](https://github.com/YueChen-C/iPhone-use) | MIT | USB 投屏、多设备、输入、HTTP API、MCP | 第六阶段通过独立 HTTP/MCP 适配器接入 |

StreamGet 的已确认调用链是 `DouyinLiveStream.fetch_web_stream_data(room_url, process_data=True)`，再调用 `fetch_stream_url(data, "OD")`，从返回对象读取 `record_url`、`flv_url` 或 `m3u8_url`。录制端直接使用流地址，不打开直播网页，也不依赖 iPhone。

## 第一阶段运行

需要 macOS、Python 3.10+、FFmpeg 和可用的 `streamget`。Apple Silicon 上建议使用原生 arm64 Python 环境。

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[stream,transcription]'
```

添加主播并启动无人监控。

```bash
boss-dashboard --data "$HOME/老板看台" add-anchor "主播A" "https://live.douyin.com/房间号"
boss-dashboard --data "$HOME/老板看台" list-anchors
boss-dashboard --data "$HOME/老板看台" probe "https://live.douyin.com/房间号"
boss-dashboard --data "$HOME/老板看台" run
```

如果房间需要登录态，先通过环境变量临时注入 `sessionid`，不要把凭证写入仓库或命令历史。

```bash
export BOSS_DASHBOARD_DOUYIN_COOKIE='sessionid=你的值'
```

每场直播会保存到 `~/老板看台/直播档案/主播A/YYYY-MM-DD/HH点MM分直播/`。原始 TS、MP4、WAV、原始 JSON、TXT 和 SRT 都保留，数据库记录任务状态和错误，不自动删除原始文件。

## 当前测试边界

- 已实现并可做离线单元测试：主播和场次 SQLite 归档、SRT 时间轴格式化、错误状态记录。
- 需要真实 Mac 环境测试：抖音开播检测、直播流可用性、FFmpeg 录制、下播检测、MLX Whisper 转写速度和长时稳定性。
- 尚未宣称完成：Dycast 实时互动接入、统一桌面 UI、iPhone 真机控制、断流归并的真实平台验证。
- 当前没有虚构在线人数、弹幕、礼物或录制成功数据。未获取的数据应保持为空。

