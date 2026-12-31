# 老板看台 Boss Dashboard

给直播团队负责人的本地看台。在一台 Apple Silicon Mac 上监控多个直播间，录制并转写下播录像，关联关键画面、话术和经营数据。在复盘页点选六边形的一项，查看评分理由、对应的录像时间和改进建议。

0.5 提供 Apple Silicon 原生桌面端，使用 SwiftUI、AppKit 和 AVKit，默认浅色。视频处理和数据归档继续由本机 Python 服务完成。Codex 通过本机 ChatGPT 登录执行最终复盘和老板问答。可选用单独计费的 DeepSeek 预筛文字稿，默认关闭。验证范围见 [STATUS.md](STATUS.md)。

## 在 Mac 上打开

日常使用可从 [GitHub Actions](https://github.com/ryanlovec/boss-Dashboard/actions/workflows/macos.yml) 获取已通过自动检查的 DMG。见 [安装说明](MAC.md) 和 [使用端交接提示词](MAC_HANDOFF_PROMPT.md)。

### 从源码运行

已拉取本仓库时，进入仓库目录执行以下命令。需要 macOS 13 或更新版本及 Apple 命令行工具。如未安装，先运行 `xcode-select --install` 并等待完成。

```zsh
git pull --ff-only origin main
brew install python@3.12 ffmpeg node
brew install --cask codex
codex login status
# 如未通过 ChatGPT 登录，先运行 codex login
zsh scripts/start-mac.command
```

如果已经安装这些依赖，跳过 brew 命令。首次运行会编译 `dist/老板看台.app`，在原生窗口点击“安装并启动”创建独立环境。可选的本机应用和 DMG 打包步骤见 [MAC.md](MAC.md)。

关闭窗口后继续监控，点击 Dock 图标可重新打开。按 ⌘Q 退出应用并结束本次录制。再次启动时恢复待处理任务。持续监控期间保持电脑运行和联网。也可以用下列命令选择浏览器界面或后台模式，同一数据目录一次运行一个实例。

```zsh
.venv/bin/boss-dashboard serve
# 在本机浏览器中访问 http://127.0.0.1:8765

.venv/bin/boss-dashboard --data "$HOME/老板看台" run
```

## 第一次使用

1. **导入已有录像**。总览点“导入录像”，可新建只用于本地录像的主播。自动提取音频、分段转写、抽帧和生成统计报告。首次使用 MLX Whisper 需要下载模型。已有带时间戳的 SRT 或 JSON 可以在复盘工作台导入，原始稿和导入文件单独保留。
2. **监控真实直播**。在主播管理填写 `https://live.douyin.com/数字房间号`，启用监控和自动录制。登录态按需通过环境变量 `BOSS_DASHBOARD_DOUYIN_COOKIE` 提供，不写入项目文件。监控走 StreamGet 和 FFmpeg 直连直播流。预览取自正在写入的 TS。断流会重新探测并在同场追加新片段。
3. **关联经营数据**。互动消息可由 Dycast 转发或导入历史 JSONL。支付、点击、曝光、留存等数据从有权限的业务后台导出并按下方字段整理。当前未直连抖店支付或投流系统。手机控制需要独立安装和授权 iPhone Use，详见 [外部接入](INTEGRATIONS.md)。
4. **自动交给 Codex**。启动看台后默认开启自动复盘。下播后先保存录像、文字稿、关键帧和本地统计，再将任务放入独立队列。确认本机 Codex CLI 使用 ChatGPT 登录后，看台按批调用 `codex exec`。每批返回的证据编号、六项分数与任务版本在本地校验。全部批次完成后自动更新报告、主播能力图、话术库和团队对比。未安装、未登录、网络异常或额度不足时会保留待复盘状态并稍后重试。
5. **回看证据**。点击评分维度、文字或图表跳转视频。可搜索话术、选择前后时间窗口、添加批注、导出片段和报告。HTML 可打印成 PDF，另支持 Word、Markdown、JSON、TXT 和 SRT。
6. **跨场次判断**。查看团队对比、话术库和老板助手。助手引用最近的已归档材料，受输入量限制，不能替代全部历史数据查询。

## 本机抽帧和可选的 DeepSeek 预筛

FFmpeg 在本机抽帧。默认间隔 10 秒，场景变化时补帧，关键事件前后 30 秒每秒取一帧，再用 Pillow 去除相似画面。抽帧和 MLX Whisper 转写都不消耗 Codex 额度。

在“系统设置 → DeepSeek Flash”填写自己的 API 密钥，开启“文字预筛”并保存。密钥由 macOS 钥匙串按本机数据目录保存，可以单独删除。仅保存密钥不会开启预筛。[DeepSeek API](https://api-docs.deepseek.com/zh-cn/) 单独[计费](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)，请仅处理有权分享的转写内容，包括文字里可能出现的个人信息。

- 开启后，在下一次自动生成材料或手动重新分析时生效，优先于“分段复盘”。关闭自动复盘时不会自动调用 DeepSeek。已生成的待复盘材料保持原样。
- 每次生成材料按时段向 DeepSeek Flash 提交至多 3 批字幕和编号。只采纳有效的候选编号。关键帧、经营指标和音视频文件不会发送给 DeepSeek。
- 本地补充指标波动附近的原话和上下文，交给 Codex 一批至多 35 条话术与 6 张获准共享的关键帧。最终评分、动作分析和复盘建议由 Codex 完成。精简模式可能遗漏细节，报告标注实际覆盖范围。
- 如果 DeepSeek 暂不可用，使用本地精简抽样。Codex 重试复用已保存的材料。手动重新分析、补充资料等重新生成材料的操作可能再次产生预筛费用。

## 老板看台复盘 Skill

[同一份 Skill](.agents/skills/boss-live-review/SKILL.md) 同时用于自动复盘、MCP 和终端命令。应用在本机读取其中的单场规则，四套方法共用一次已有的批次分析。无需另装上游脚本或为 Skill 配置密钥。[参考项目与许可](.agents/skills/boss-live-review/NOTICES.md) 随代码和安装包分发。

- **通用六维**默认评引流、留人、互动、转化、话术和镜头表现。没有进场、离场或留存、真实支付等相应数据时，相关项会显示待评。镜头表现需要允许共享关键帧。
- **电商六维**侧重主播的表达和动作。在「自定义六维指标」中点「套用电商六维」并保存，评钩子力、节奏感、话术转化力、信任构建、逼单力和场控力。开场考察前 180 秒，节奏需要相邻原话。表达得分高不能证明产生了订单。
- **自定义六维**可改每项名称与评判标准。切换预设后可以切回上一次保存的自定义设置。新任务读取当前标准，旧场可手动重新分析，原报告保留。

六项各按 0 至 100 分评估，只有六项都有依据才显示百分制均分。上一场对比限定同一主播与相同定义，团队对比只汇总有分数的同口径维度。关键发现分为高光、改进和观察，可回看对应的原话和画面。

在「经营分析」里按分钟核对进场、离场、净进场、最后一次在线采样与支付指标。原话摘录取这分钟开始的第一句，最多显示 80 字，可跳到原话位置。模型按话术时点核对前后指标，区分商品兴趣、支付和投流变化。同一时段可能有多句话、换品或投流，不能从同期变化认定单句话带来成交。

团队的「千川周报」按开播时间对比最近 7 天和此前 7 天，独立于团队筛选日期。每周投流支付 ROI 为有配对数据的支付金额合计除以对应消耗合计。查看配对场次和总场次，覆盖不同时应先核对缺失日期。只有导入数据才能计算投流指标，未接管千川后台登录。

快速模式每次选择至多 160 条话术样本与 12 张图。完整分段模式会按文字量拆成多批，每批最多 12 张图，已提交的批次在本地保留，重启后可从未完成的批次继续。六维图按有据片段等权汇总。报告说明覆盖范围，图片采样可能遗漏连续动作。

## 凭据与数据发送范围

本地看台通过 Codex 联网分析，使用现有 ChatGPT 套餐或工作区的 Codex 额度。新配置默认允许发送选取的关键帧，也会提交话术、时间、统计证据、音频特征、自定义维度、整场经营漏斗和最多三款商品的名称与汇总。分钟明细留在本机，单场分析只接收选中的片段。可以在设置中关闭图片。老板问答会交给 Codex 问题、近期报告摘录和团队两周汇总。请只处理已获授权的内容。Codex 自行管理登录凭据。看台不会读取或删除旧版的 OpenAI API 密钥，不会调用独立计费的 OpenAI API。

## 直接从 Codex 调用

自动复盘无需另行注册。需要在 Codex 对话里操作本机看台时，可在 Mac 运行过一次启动脚本后，另开终端进入同一仓库，注册本地 MCP 工具。

```zsh
codex mcp add boss_dashboard -- "$PWD/.venv/bin/boss-dashboard" --data "$HOME/老板看台" mcp
```

在仓库目录新开 Codex 会话，试试以下指令。

- `$boss-live-review 查看最近一场已完成的复盘。列出两句最值得保留的话术，给我时间和证据。`
- `$boss-live-review 按本场六维标准逐批复盘指定的待处理场次并写回。告诉我最该改的两处和替换话术。`
- `$boss-live-review 比较最近两周的千川投流，注明配对场次和支付 ROI，指出数据缺口。`

工具需使用与看台一致的本机数据目录。若想由对话接管新任务，可在看台关闭自动复盘，避免与后台同时分析。

| MCP 工具 | 用途 |
| --- | --- |
| `review_status` | 查看登录方式是否满足要求、队列计数和复盘开关 |
| `list_sessions` | 列出待处理场次，传入 `pending_only=false` 查看历史 |
| `review_materials` | 读取当前批次的样本、图片、六维标准、分析要求和输出结构 |
| `submit_review` | 原样传回场次、任务编号和批次，提交符合结构的 `result`。如有下一批，继续读取材料 |
| `read_report` | 读取已保存报告及场次状态 |
| `weekly_report` | 获取团队滚动两周汇总，可传入 `list_sessions` 返回的 `anchor_id` 限定主播 |

也可直接使用本地命令。下列示例中的 12 需替换为实际场次编号。

```zsh
.venv/bin/boss-dashboard codex status
.venv/bin/boss-dashboard codex list
.venv/bin/boss-dashboard codex materials 12
.venv/bin/boss-dashboard codex submit 12 < result.json
.venv/bin/boss-dashboard codex report 12
.venv/bin/boss-dashboard codex weekly
```

`result.json` 顶层包含原样返回的 `job_id`、`batch` 和按材料中 `schema` 填写的 `result`。请按本批 `ref` 引用证据，无依据维度的分数和引用都应为 null。手动重评会生成新任务编号，旧任务不能覆盖新结果。原 0.2 档案可以从工作台手动重新分析。

## 数据导入

CSV 使用 UTF-8 第一行列名，XLSX 读取活动表。时间为相对录像起点的秒数或 `HH:MM:SS`。只保留实际有数据的列，未获取的数据留空，确实为零才填写 0。

| 字段 | 含义 |
| --- | --- |
| time | 录像时间，必填 |
| online、retention | 当前在线人数与留存率采样值，留存率填 0 到 1 的小数或百分比 |
| entered、left、comments、likes、follows、gifts | 每个区间的进场、离场、评论、点赞、关注、礼物增量 |
| impressions、views、clicks、cart | 直播曝光、商品曝光、商品点击、加购增量 |
| orders、paid、gmv | 支付订单、支付人数、支付金额增量 |
| product | 商品名称，整场汇总行留空 |
| spend、ad_gmv | 投流消耗、归因于投流的支付金额增量，单位均为元 |

例如，下面同一时点的全场支付金额为 147 元，单品金额已包含在内。投流支付 ROI 为 40 ÷ 10 = 4。

```csv
time,online,entered,left,product,views,clicks,orders,gmv,spend,ad_gmv
0,56,24,18,,80,10,3,147,10,40
0,,,,桌面收纳盒,50,7,2,98,,
0,,,,折叠托盘,30,3,1,49,,
```

同一时间点按指标优先使用全场值。只有商品明细时，按商品合计商品增量，房间指标取最后一个有效值。点击率和投流支付 ROI 只取同口径、同时间点且分母为正的配对值。零支付与缺失支付分开处理。净进场只统计同时记录了进场和离场的时间点。

请使用等间隔分时数据，整场累计数不能当作增量。新导入表格替换本场上一份表格的统计输入，同一指标优先采用表格数据，避免与实时采集叠加。JSONL 第一条可识别互动对应的录像秒数默认是 0，可以输入偏移。相邻话术的时间窗会重叠，不代表每句独立产生了订单。语速来自字幕和时长，音量为整段混音声级。

数据默认保存在 `~/老板看台`。原始 TS、导入原件、MP4、语音分段、逐句时间轴、抽帧、带时间码的拼图、统计与历次复盘按主播和场次保存。可用全局参数 `--data` 指定其他磁盘。不要把包含录制、密钥或用户信息的数据目录推入 Git 仓库。

## 项目结构

- `service.py` 和 `db.py` 负责独立监控、任务恢复、SQLite 队列和状态。
- `streamcap_adapter.py`、`recorder.py`、`transcriber.py` 负责获取流、录制和本地转写。
- `codex_client.py` 负责确认登录与非交互运行。`codex_bridge.py` 和 `codex_tools.py` 连接本地批次协议及 MCP。
- `review_skill.py` 读取单场规则并汇总评分，`commerce.py` 处理商品、漏斗、分钟明细和周报。
- `review.py`、`analytics.py`、`vision.py`、`voice.py`、`ai.py` 负责复盘及证据。
- `dashboard.py` 提供看台业务接口，`server.py` 提供回环 HTTP 服务，`runtime.py` 管理本机服务生命周期。
- `macos/` 是原生桌面端，`boss_dashboard/web/` 是浏览器备用界面。
- `deepseek.py` 负责可选的文字预筛，`credentials.py` 负责钥匙串。
- `dycast.py`、`iphone.py` 和 `exports.py` 负责外部接入和导出。
