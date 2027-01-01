# 0.9.0 交付状态

[下载 Apple Silicon 安装包](https://github.com/ryanlovec/boss-Dashboard/releases/latest/download/BossDashboard-AppleSilicon.dmg) · [构建 17.1](https://github.com/ryanlovec/boss-Dashboard/releases/tag/desktop-17.1) · [Mac 构建与回归测试](https://github.com/ryanlovec/boss-Dashboard/actions/runs/53107548545) · [训练操作与验收口径](TRAINING.md)

- 话术训练已接入 Mac 和网页。在标杆录屏勾选原话，标注目的、目标和观察结果。新人录屏可逐节点比较话术、动作和表达，人工纠正的说法可跨场复用。Codex 可通过 MCP 或 CLI 先取摘要，再按需读一个节点。
- Apple Silicon 构建机通过 222 项测试，含 Apple Vision。安装包完成依赖安装、AppKit 启动和退出。SwiftUI 加载标注与对标视图，AVPlayer 在两份 H.264 录像中分别回放第 1 至 2 秒和第 3 至 4 秒并自动停止。Swift 客户端在安装环境中读写两场测试数据，验证多选、保存、编辑、错序、纠正、撤回和删除。公开 DMG 与构建产物逐字节一致，更新端发现新版、下载、验签和解包均通过。
- Windows 通过 221 项，1 项 Apple Vision 测试仅在 Mac 运行。以 0.8.2 建表脚本创建临时旧库，升级后关闭再打开，仍可读取主播、设置、场次、备注、原始字幕和新模型。
- Chromium 实际上传两场 12 秒 FFmpeg 合成短片并补 SRT，验证回到训练页、自动定位、标注、双场回放、纠正、重开和撤回。另用 5,400 句合成稿验证跨页连选、搜索和自定义目的。浏览器取消旧视频请求时，Windows Python 3.12 偶发连接重置日志，流程未中断。
- 上传 240 秒合成录像和字幕，标注后再补经营表。人工观察保留，同一分钟的 8 单只计一次，留存率从 50% 到 65% 显示增加 15 个百分点。界面同时提示投流变化。
- 未用团队真实直播、商家账号或付费服务测试，没有在个人 Mac 手动点验，也未执行真实 MLX 语音识别。动作与表达差异使用合成样本校验。标注学习不改动大模型权重。同义改写、重复讲品、多人画面和混音需要人工核对，经营数据只表示同期变化。

## 0.8.2 交付状态

[下载 Apple Silicon 安装包](https://github.com/ryanlovec/boss-Dashboard/releases/latest/download/BossDashboard-AppleSilicon.dmg) · [构建 15.1](https://github.com/ryanlovec/boss-Dashboard/releases/tag/desktop-15.1) · [Mac 构建与回归测试](https://github.com/ryanlovec/boss-Dashboard/actions/runs/53009943378)

- Mac 与网页界面默认深色，直播页突出画面与在线人数。六维图突出提升重点和优势，详细评分依据按需展开。兼容减少动态效果。
- 修复转写含 NaN 或无穷值时归档失败、Mac 无法打开场次的问题。保留旧稿、分段和录像。升级首次启动自动重排符合该错误且有录像路径的场次一次。无法加载详情时也可手动「重新处理」。
- Apple Silicon 上 212 项测试通过。实测打包应用环境配置、原生启动、重启确认、正常退出。用合成短片和带有 NaN 的旧稿，验证原生 Swift 客户端读取异常档案、自动恢复后读取待复盘档案，以及包内 FFmpeg、Apple Vision、六维、逐句和导出。公开 DMG 与构建产物一致，更新客户端下载、验签和解包成功。
- Windows 上 211 项通过，1 项 Apple Vision 测试仅在 Mac 运行。Chromium 验证导入、窄屏、减少动态效果、六维强弱项切换、逐句定位、回放和导出。未使用用户的原始录像、实时商家后台、真实 MLX 推理或付费模型。本次没有在个人 Mac 上人工检查原生界面和授权弹窗。

## 0.8.0 交付状态

[下载 Apple Silicon 安装包](https://github.com/ryanlovec/boss-Dashboard/releases/latest/download/BossDashboard-AppleSilicon.dmg) · [构建 13.1](https://github.com/ryanlovec/boss-Dashboard/releases/tag/desktop-13.1) · [首次启动与自动更新](MAC.md) · [逐句复盘](README.md#逐句话术与动作复盘)

- [Apple Silicon 构建与发布](https://github.com/ryanlovec/boss-Dashboard/actions/runs/53003089826)使用 Swift 6.3.3，207 项测试通过。仅保留系统搜索路径时，实测安装原生 Python 3.12.13、Node.js 22.22.3、npm、FFmpeg 和 ffprobe，成功编码和读取 H.264，并验证再次检查可复用工具。
- 从更新包解出应用，验证首次启动自动安装看台依赖、Pi SDK 和 Codex CLI，使用空账号确认待登录状态。验证独立更新环境、原生窗口启动、版本回执和正常退出。公开 DMG 与构建产物逐字节一致。更新客户端已发现 0.8.0 构建 13.1，成功下载、验签和解包。
- Windows 端 206 项通过，1 项 Apple Vision 测试仅在 Mac 上运行。浏览器验收覆盖导入、逐句搜索、录像回看、三种对照窗口、五个标签和导出。模拟任务状态验证扫描、波形、等待停转和减少动态效果。
- 用三分钟合成录像实际抽帧，以模拟动作和模型回复验证经营指标、话术榜单、下场训练及报告回写。重复分析相同字幕时，第二次预筛请求为零。未实测真实主播姿态准确率、个人 Mac 首次授权、MLX 模型、真实商家登录、实播、付费 DeepSeek 或真实账号的 Codex 复盘。服务端 KV 命中率以实际返回为准。

## 0.7.1 交付状态

[下载 Apple Silicon 安装包](https://github.com/ryanlovec/boss-Dashboard/releases/latest/download/BossDashboard-AppleSilicon.dmg) · [构建 10.1](https://github.com/ryanlovec/boss-Dashboard/releases/tag/desktop-10.1) · [投屏排查](INTEGRATIONS.md#已发现-usb-但没有画面)

手机页可在后台启动已安装的 iPhone Use，区分 USB、采集和触控状态。等待画面或短暂取图失败时自动恢复预览。可检查摄像头权限，并在确认后重启投屏。安装与配对仍需要机主授权。

- [Apple Silicon 构建](https://github.com/ryanlovec/boss-Dashboard/actions/runs/52995525947)通过 174 项测试，已验证打包应用首次启动、重启后的版本确认与正常退出。公开 DMG 与构建产物一致，更新客户端下载、验签和解包 10.1 成功。
- 本地 Chromium 和模拟手机服务联调覆盖 USB 已连接但无画面、取图失败、设备 ID 不匹配、恢复显示和单次点击。未连接真实 iPhone，机主设备的摄像头授权、投屏及输入仍需现场确认。

## 0.7.0 交付状态

[下载 Apple Silicon 安装包](https://github.com/ryanlovec/boss-Dashboard/releases/latest/download/BossDashboard-AppleSilicon.dmg) · [构建 7.1](https://github.com/ryanlovec/boss-Dashboard/releases/tag/desktop-7.1) · [手机连接说明](INTEGRATIONS.md#让本机-codex-操作-iphone)

「手机控制 → 连接 Codex」可在 Mac 当前用户的 Codex 注册或移除 iPhone Use 官方 MCP。安装包支持检查 GitHub 正式版并在空闲时升级，0.6 用户需要先安装一次新版。

- [Mac 构建和发布](https://github.com/ryanlovec/boss-Dashboard/actions/runs/52983758541)通过。Swift 6.3.3 在 Apple Silicon 上编译，165 项测试通过。检查了 DMG、隔离安装依赖、从更新包启动原生应用、本机服务就绪确认和正常退出。
- 开发端用独立临时配置、模拟应用目录和真实 Codex CLI 经由本机 HTTP 接口完成注册、重复连接、断开和自定义端口检查。未接入 iPhone 真机，投屏与输入需由机主配对后确认。
- 已从正式地址下载 DMG，与构建产物逐字节一致。更新客户端成功发现、下载、验证签名和解包 7.1。尚未用两版正式安装包实测跨版本自动升级和回退。应用使用临时签名，未经 Apple 公证。

## 0.6 交付状态

0.6 支持在专用浏览器中按主播绑定抖音或电商罗盘、巨量千川报表。下播后自动获取，按实际录制分段对齐原话和画面。数据延迟时重试，登录失效后重新绑定补采，重复获取相同内容不重做复盘。[安装说明](MAC.md) · [绑定和口径](README.md#登录一次下播后自动取数)

[Apple Silicon 构建与验证](https://github.com/ryanlovec/boss-Dashboard/actions/runs/52979159626) 已通过。在 macOS 26.7.3 arm64 上使用 Swift 6.3.3 编译，完成临时签名和 DMG 校验。安装 Chromium 后 93 项自动化测试全部通过。用空白数据目录启动打包后的 AppKit 应用与本地服务，确认服务就绪。

[下载 0.6 安装包](https://github.com/ryanlovec/boss-Dashboard/actions/runs/52979159626/artifacts/18336610683)，GitHub 保留至 2027 年 1 月 14 日。

## 0.6 开发端验证

- Windows 和 Python 3.12 运行 93 项测试通过。在本机 Chromium 上用合成网页模拟持久登录状态、详情跳转、CSV 下载、可见表格、连续分钟曲线、登录失效和多场歧义。测试没有使用真实账号。
- 独立联调使用本地 8 秒合成录像、两句字幕、两个模拟后台。由后台任务恢复一场录制，读取两个平台各 2 行，FFmpeg 归档和抽帧，生成 3 张关键帧及带流量、停留、转化、投流和动作证据的待复盘材料。全场支付 200 元，投流支付 45 元、消耗 15 元，投流支付 ROI 3。没有导入经营表，本次联调没有调用真实模型。
- 用分段数据检查断流空白、多来源优先级、迟到报表重试、重新绑定、同步去重与登录信息隔离。浏览器验收脚本复验了录像、导入、分钟定位、六维、导出和周报。检查了 Python wheel 内包含取数模块和专属 Skill。
- **仍需真实账号验证**。未在真实主播后台、罗盘或千川上验证登录期限、页面结构、下载权限、数据口径与时间精度。未实测个人 Mac 上的授权弹窗、真实直播、MLX 模型、iPhone 或付费 DeepSeek。应用采用临时签名，未获 Apple 公证。

## 0.5 交付记录

0.5 在 Mac 原生端和浏览器端接入 [老板看台复盘 Skill](.agents/skills/boss-live-review/SKILL.md)。本地汇总经营数据、商品明细和滚动两周投流支付 ROI。Codex 根据原话、关键帧与分时指标解读高光及改进片段。支持通用六维、电商六维和自定义标准，六项都有证据才计算总分。默认关闭 DeepSeek，未新增必需的付费服务。

[Apple Silicon 构建记录](https://github.com/ryanlovec/boss-Dashboard/actions/runs/52973823309) 已通过。GitHub 的 macOS 26.7.3 arm64 运行器使用 Swift 6.3.3 编译应用，完成临时签名校验、DMG 校验、依赖安装和 45 项自动化测试。用空白数据目录验证安装确认、应用内首次安装、原生 AppKit 进程拉起本地服务，并检查了电商六维预设和依赖状态。

[下载 0.5 安装包](https://github.com/ryanlovec/boss-Dashboard/actions/runs/52973823309/artifacts/18334871276)，GitHub 保留至 2027 年 1 月 14 日。安装说明见 [MAC.md](MAC.md)。

### 0.5 开发端验证

- Windows、Python 3.12 和 FFmpeg 运行 45 项自动化测试，覆盖 CSV、XLSX、同一时间点的全场与商品去重、跨商品错配、零消耗、零支付、周报边界、评分、导出及 6 个 MCP 工具。Skill 格式检查通过，独立安装的 Python wheel 能读取同一份规则。
- Chromium 149 用真实本地服务导入合成录像、SRT 和 CSV，核对净进场 6 人、点击率 12.5%、投流支付 ROI 4、自定义指标、时间跳转和滚动周报。浏览器中的模型报告采用模拟输入，分别检查五项有分时隐藏总分、六项齐全显示 80 分及高光和改进跳转。
- 本机使用 ChatGPT 登录的 Codex CLI 处理 6 秒合成录像、2 条字幕和 4 张抽帧。单批自动复盘写回 5 条发现，缺少进场、留存和支付证据的项目保持待评。模型输出会随批次和素材变化。
- 未接入真实抖音直播、抖店、千川、个人钥匙串、实机 iPhone 或付费 DeepSeek。未验证真实 MLX 模型推理、业务结论准确率和 Plus 额度节省比例。未在个人 Mac 上逐项点击原生界面。安装包使用本地临时签名，未经 Apple 公证。

## 开发者复验入口

- 在独立 Python 环境安装 `.[dev,stream]` 及 FFmpeg、ffprobe、Node。用 `python -m playwright install --no-shell chromium` 安装浏览器后运行 `python -m pytest -q -rs`，检查是否有浏览器用例跳过。
- `python scripts/verify-web.py` 需要 Playwright 和 Chromium，服务使用项目的 `.venv`。只导入临时合成素材，关闭直播监控及模型调用。
- `python scripts/verify-codex.py --live-codex` 需要本机 Codex 的 ChatGPT 登录。该命令会把自生成的短样本提交给 Codex 并使用账号额度，不会访问个人档案或调用 DeepSeek。
- Apple Silicon 构建在 [GitHub Actions](https://github.com/ryanlovec/boss-Dashboard/actions/workflows/macos.yml) 中运行，使用临时数据目录。只有编译、签名检查、磁盘映像校验、测试和原生进程启动检查通过后才上传 DMG。

## 0.4 交付记录

0.4 增加 SwiftUI 和 AppKit 原生桌面界面，AVKit 播放、浅色浏览器界面和可选 DeepSeek 文字预筛。原生应用由 Mac 从源码编译。

[Apple Silicon 构建记录](https://github.com/ryanlovec/boss-Dashboard/actions/runs/52970939344) 已通过。运行器为 macOS 26.7.3 arm64、Swift 6.3.3。原生应用编译、临时签名校验、DMG 校验、依赖安装及 35 项自动化测试均通过。使用空白数据目录，检查了安装确认前的行为、安装后的服务、原生 AppKit 启动和子服务的状态接口。安装及读取依赖不代表已执行 MLX 推理。

[本次安装包](https://github.com/ryanlovec/boss-Dashboard/actions/runs/52970939344/artifacts/18331573837) 保留至 2027 年 1 月 14 日。安装说明见 [MAC.md](MAC.md)。应用未经 Developer ID 分发签名及 Apple 公证。未在个人 Mac 上操作原生界面或验证关窗录制、系统授权与不同 macOS 版本的表现。

### 0.4 开发端实测记录

- Windows、Python 3.12 和 FFmpeg 跑完 35 项自动化用例。覆盖本地音视频录制、分段处理、SQLite 队列、重启续接、失效批次拒绝、引用校验和 MCP 五项工具的协议读写。中文 JSON 在非 UTF-8 的父进程中也经过回归。
- Chromium 149 通过本地服务实测 12 秒合成录像。损坏文件被拒绝后原窗口可重试，成功后只有一个场次。上传进度按字节变化，限速由浏览器模拟。检查过减少动态效果、窄窗口布局、播放、导入 SRT 和 CSV、关键帧、话术定位、7 个导出入口和视频剪辑。PDF 入口提供可打印网页。
- 真实 Codex CLI 使用 ChatGPT 登录，处理 6 秒合成样本。自动从归档队列读取 2 条字幕与 4 张抽帧，写回 4 项发现和六维报告。缺少进场、留存和支付数据的维度保持待评。模型的具体发现每次可能不同。
- 直播间探测、语音识别和 DeepSeek 采用模拟输入，未调用收费的 DeepSeek 接口。未接入真实抖音直播、抖店数据、iPhone 或个人钥匙串。未验证长时间连续运行、实际 MLX 模型转写、真实业务分析准确度和额度节省比例。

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
