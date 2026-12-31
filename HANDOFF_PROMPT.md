# 老板看台项目交接 Prompt

> 当前已切换为 Codex 自动复盘。登录和可选 MCP 接入见 [MAC.md](MAC.md)。以下是初始核心版本的交接记录。0.4 原生 Mac 桌面与可选 DeepSeek 预筛入口见 [README.md](README.md)，Mac 拉取后运行 `zsh scripts/start-mac.command`。已实现的模块和仍需实机确认的范围见 [STATUS.md](STATUS.md) 与 [MAC.md](MAC.md)。

你现在接手一个名为「老板看台 Boss Dashboard」的长期项目。请先阅读仓库根目录的 `README.md`、`STATUS.md` 和 `INTEGRATIONS.md`，再开始修改代码。

## 项目目标

在 Apple Silicon Mac 上开发直播团队管理系统。第一阶段必须优先打通真实闭环：

抖音直播间地址 → 开播检测 → 直接获取直播流 → 自动录制 → 下播停止 → MP4 归档 → 本地中文转写 → TXT / JSON / SRT 输出。

录制优先直接获取直播视频流，不录制桌面，不要求打开直播网页，也不要求连接 iPhone。

## 当前代码

- `boss_dashboard/streamcap_adapter.py` 已封装 StreamGet 的 `DouyinLiveStream` 调用。
- `boss_dashboard/recorder.py` 使用 FFmpeg 直接录制 FLV/M3U8 流，保留原始 TS，并生成 MP4。
- `boss_dashboard/transcriber.py` 使用 FFmpeg 提取 WAV，调用 MLX Whisper，生成原始 JSON、TXT 和 SRT。
- `boss_dashboard/db.py` 使用 SQLite 保存主播、直播场次、录制路径、转写路径和错误状态。
- `boss_dashboard/service.py` 提供多主播轮询、开播触发、下播停止和转写编排。
- `boss_dashboard/cli.py` 提供 `add-anchor`、`list-anchors`、`probe`、`run` 和 `sessions` 命令。

## 运行方式

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[stream,transcription]'

boss-dashboard --data "$HOME/老板看台" add-anchor "主播A" "https://live.douyin.com/房间号"
boss-dashboard --data "$HOME/老板看台" probe "https://live.douyin.com/房间号"
boss-dashboard --data "$HOME/老板看台" run
```

需要登录态时使用环境变量 `BOSS_DASHBOARD_DOUYIN_COOKIE`，不要把 sessionid 写进代码、日志或仓库。

## 必须遵守

1. 不要虚构接口、在线人数、弹幕、礼物或测试结果。
2. 先做真实 Mac 测试，再宣布功能完成。
3. 录制优先级高于转写，转写失败不能影响录像保存。
4. 原始 TS 和原始文字稿不得自动删除或擅自改写。
5. 单个主播、录制任务或手机异常不能导致整个服务崩溃。
6. 任何未验证能力都要明确标注为「未测试」。
7. 修改前先确认外部项目当前版本和许可证，保留第三方版权信息。

## 下一步开发顺序

1. 在 Apple Silicon Mac 上安装 Python 3.10+、FFmpeg、StreamGet 和 MLX Whisper。
2. 用一个真实授权抖音直播间执行 `probe`，记录开播检测结果和流地址类型。
3. 进行一次真实直播录制，记录录制时长、文件大小、CPU、内存、磁盘写入和下播停止误差。
4. 验证中文转写速度、长直播稳定性、时间戳准确度和专业词汇表现。
5. 补充断点续传、重试、任务队列和断流归并。
6. 接入 Dycast Desktop 的 WebSocket 结构化消息和 JSONL 录制。
7. 接入 iPhone-use 的独立 HTTP/MCP 适配器，手机模块不得成为录制前置条件。
8. 核心链路稳定后，再开始 Tauri 2 + React/TypeScript 桌面界面。

## 验收要求

每次阶段验收都要区分：

- 真实设备测试
- 模拟测试
- 尚未测试

没有真实直播、FFmpeg、MLX Whisper 或 iPhone 真机数据时，不得宣称对应功能已经完成。
