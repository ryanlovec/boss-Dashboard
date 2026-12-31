# 0.4 交付状态

0.4 增加 SwiftUI 和 AppKit 原生桌面界面，AVKit 播放、浅色浏览器界面和可选 DeepSeek 文字预筛。原生应用由 Mac 从源码编译。

[Apple Silicon 构建记录](https://github.com/ryanlovec/boss-Dashboard/actions/runs/52970939344) 已通过。运行器为 macOS 26.7.3 arm64、Swift 6.3.3。原生应用编译、临时签名校验、DMG 校验、依赖安装及 35 项自动化测试均通过。使用空白数据目录，检查了安装确认前的行为、安装后的服务、原生 AppKit 启动和子服务的状态接口。安装及读取依赖不代表已执行 MLX 推理。

[本次安装包](https://github.com/ryanlovec/boss-Dashboard/actions/runs/52970939344/artifacts/18331573837) 保留至 2027 年 1 月 14 日。安装说明见 [MAC.md](MAC.md)。应用未经 Developer ID 分发签名及 Apple 公证。未在个人 Mac 上操作原生界面或验证关窗录制、系统授权与不同 macOS 版本的表现。

## 开发端实测记录

- Windows、Python 3.12 和 FFmpeg 跑完 35 项自动化用例。覆盖本地音视频录制、分段处理、SQLite 队列、重启续接、失效批次拒绝、引用校验和 MCP 五项工具的协议读写。中文 JSON 在非 UTF-8 的父进程中也经过回归。
- Chromium 149 通过本地服务实测 12 秒合成录像。损坏文件被拒绝后原窗口可重试，成功后只有一个场次。上传进度按字节变化，限速由浏览器模拟。检查过减少动态效果、窄窗口布局、播放、导入 SRT 和 CSV、关键帧、话术定位、7 个导出入口和视频剪辑。PDF 入口提供可打印网页。
- 真实 Codex CLI 使用 ChatGPT 登录，处理 6 秒合成样本。自动从归档队列读取 2 条字幕与 4 张抽帧，写回 4 项发现和六维报告。缺少进场、留存和支付数据的维度保持待评。模型的具体发现每次可能不同。
- 直播间探测、语音识别和 DeepSeek 采用模拟输入，未调用收费的 DeepSeek 接口。未接入真实抖音直播、抖店数据、iPhone 或个人钥匙串。未验证长时间连续运行、实际 MLX 模型转写、真实业务分析准确度和额度节省比例。

## 开发者复验入口

- 在独立 Python 环境安装 `.[dev,stream]` 后运行 `python -m pytest -q -rs`。请先安装 FFmpeg、ffprobe 和 Node。
- `python scripts/verify-web.py` 需要 Playwright 和 Chromium，服务使用项目的 `.venv`。只导入临时合成素材，关闭直播监控及模型调用。
- `python scripts/verify-codex.py --live-codex` 需要本机 Codex 的 ChatGPT 登录。该命令会把自生成的短样本提交给 Codex 并使用账号额度，不会访问个人档案或调用 DeepSeek。
- Apple Silicon 构建在 [GitHub Actions](https://github.com/ryanlovec/boss-Dashboard/actions/workflows/macos.yml) 中运行，使用临时数据目录。只有编译、签名检查、磁盘映像校验、测试和原生进程启动检查通过后才上传 DMG。

## 0.3 交付记录

0.3 改成通过本机 Codex CLI 的 ChatGPT 登录完成下播复盘和团队问答。新增独立的复盘队列、分批续接、MCP 工具、命令行提交、报告回写和界面进度。移除了旧版直连推理服务及密钥配置。

按要求，本版未启动应用、运行测试或构建安装包。目标 Mac 的登录识别、CLI 结构化图文结果、任务中断续接、MCP 工具注册、报告回写和前端刷新均待验证。以下历史范围仅供参考。

## 0.2 交付记录

本次为源代码交付。收到停止测试的指示后，未继续运行测试、构建或实播。

| 范围 | 实际状态 |
| --- | --- |
| 原始数据库、时间戳用例 | 修改前本地 2 项通过，之后未回归 |
| 房间探测 | 安装 StreamGet 4.0.10 并模拟 HTTP 响应，10 项通过，未访问真实主播 |
| FFmpeg | Windows 本机 FFmpeg 8.1 配合合成音画和本机 HTTP 服务，4 项通过，含中断和多段转封装 |
| 分段转写 | Windows 本机音频与模拟识别器，4 项通过，未执行 MLX 模型推理 |
| 监控调度、恢复、桌面界面、视频与图表联动、六维自定义 | 已写入源码，未运行验证 |
| 抽帧、音频分析、指标导入、GPT 复盘与报告导出 | 已写入源码，未运行验证，未发起付费请求 |
| Dycast 与 iPhone Use | 已按公开协议接入，未做真实设备或服务联调 |
| Apple Silicon 桌面、模型和 DMG | 已提供启动与打包脚本，未生成签名发布包，未在 Mac 实测 |

支付和真实留存分析依赖用户提供的分时经营数据。未实现抖店后台自动授权取数。没有相应证据时，系统不应用在线人数代替进场、停留或成交结论。
