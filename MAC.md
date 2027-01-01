# 在 Apple Silicon Mac 上启动新天众梦AI主播蒸馏平台

原「老板看台」从 0.9.1 起显示新名称。已安装正式版的用户保持「Codex 自动升级」开启即可，无需重新安装或迁移数据。为兼容旧版更新器，请保留磁盘文件名 `老板看台.app`。升级后窗口标题显示全称，侧栏显示「新天众梦 AI」。

默认打开 SwiftUI + AppKit 原生深色窗口，使用 AVKit 播放录像。要求 Apple Silicon 和 macOS 13 以上（含 13）。从源码运行前需安装 Apple 命令行工具。若没有，请先运行 `xcode-select --install` 并等待安装完成。

下播自动复盘使用**这台 Mac 当前用户的 Codex CLI 和 ChatGPT 登录**。已有登录可直接复用，换机无需拷贝凭据。录制、转写和本地统计可以独立运行。各模块的开发端验证和未测范围见 [交付状态](STATUS.md)。

## 直接使用开发端构建的安装包

下载 [最新正式版 DMG](https://github.com/ryanlovec/boss-Dashboard/releases/latest/download/BossDashboard-AppleSilicon.dmg)。退出旧版后，将「老板看台」拖到「应用程序」或当前用户可写的 `~/Applications` 文件夹，保留原名「老板看台.app」。推出磁盘映像，从安装位置打开应用，保持联网并等待自动配置完成。安装包采用本机临时签名，尚未获得 Apple 公证。请核对来源并保留系统安全保护。

## 自动升级

- 0.6 和更早的版本需要先安装一次 0.7 或以上的正式版。保留原来的数据目录。已安装的打包版在「系统设置 → 应用更新」默认开启「Codex 自动升级」，开关即时生效。源码开发模式不会修改仓库或本地改动。
- 启动约 15 秒后及运行时每隔 30 分钟查找 GitHub 正式版。关窗口后看台仍在运行，按 ⌘Q 完全退出后下次启动再查。未发现新版时不会调用 Codex。版本号相同的修复也能按构建号更新。
- 发现新版后，看台验证更新包的 Sigstore 发布签名、应用标识和版本。Codex 通过当前 ChatGPT 登录核对数字版本，使用少量账号额度。安装器在独立目录准备依赖，录制、导入、取数或复盘未完成时延后切换，空闲后自动重启。未授权安装目录写入时使用可写的用户应用目录，不需要把管理员密码交给 Codex。
- 若 Codex 暂不可用，可以点「立即检查」再点「安装更新」。手动更新走同样的验签流程，无需调用模型。升级不会主动删除录制、账号浏览器资料或原有转写。若新版未能在 90 秒内启动本机服务，更新助手尝试换回原版并暂停自动重试这个构建。旧版应用位于安装位置旁的隐藏目录 `.boss-update-*`，旧的独立运行环境也保留。回退应用不等同于恢复数据库。
- 从源码目录单独注册的 Codex MCP 不随桌面 App 迁移，更新其注册路径的方式见本文下方。应用自带的下播复盘无需 MCP 配置。

## 准备这台 Mac

0.8 正式版在启动窗口里显示环境检查和下载步骤，无需预装 Homebrew 或编译器。安装包内含 Apple Vision 助手以及带许可证的 [uv](https://pypi.org/project/uv/0.10.12/) 安装工具。看台会复用兼容的本机程序，缺失时按需准备以下组件。

- Python 3.11 至 3.13 可直接用于创建环境，缺少时自动下载原生 Python 3.12。独立 Python 包目录按应用构建隔离。
- 检查 FFmpeg、ffprobe、Node.js 和 npm，缺少时安装 Apple Silicon 版 [ffmpeg-static](https://github.com/eugeneware/ffmpeg-static/releases/tag/b6.1.1) 和 [Node.js](https://nodejs.org/dist/v22.22.3/)。程序目录在 `~/Library/Application Support/Boss Dashboard/tools`，不修改终端配置。
- 已有 Google Chrome 时新账号优先复用。需要时由 Playwright 安装完整 Chromium。浏览器资料与日常浏览器分开。首次转写按需下载 MLX Whisper 模型。
- 预筛组件使用 Pi SDK。只有本人配置 DeepSeek 并启用预筛后才会发送字幕。找不到现有 Codex 时，启动器尝试从 npm 安装看台专用的 [Codex CLI](https://github.com/openai/codex)。安装不消耗模型额度。
- 看到「待登录」时，复制「系统设置 → 本机环境」里的完整命令到终端，按提示完成 [ChatGPT 登录](https://developers.openai.com/codex/auth/)。不需要在终端配置 PATH 或填写 OpenAI API 密钥。已有登录可直接复用。

首次安装需访问 GitHub、PyPI、npm 等下载站点。若网络中断，请联网后点「重新启动」。可选组件失败时仍可录制和查看本地统计，下次启动将重试。

新配置默认启用 Codex 复盘和关键帧。下播后，看台先本地转写并生成统计，再通过 [`codex exec`](https://developers.openai.com/codex/noninteractive/) 联网分析选取的转写、统计证据和关键帧，将结果写回本场复盘。用量受 ChatGPT 套餐及工作区限制。请只处理已获授权的素材。可以在系统设置中关闭关键帧发送，或关闭 Codex 复盘以保留本地处理。

## 从源码启动

已有仓库时，进入仓库根目录，按 ⌘Q 退出旧版看台，再更新并启动。

```zsh
git pull --ff-only origin main
zsh scripts/start-mac.command
```

首次启动会编译 `dist/老板看台.app`。编译时需要可用的 Python 3 和 pip 来下载 uv 安装工具。程序会自动在项目的 `.venv` 中联网安装 `.[stream,transcription]`。首次使用 [MLX Whisper](https://pypi.org/project/mlx-whisper/) 时，未缓存的模型需要下载。源码版依赖仓库目录，更新后请再次运行启动脚本。要把应用移到“应用程序”，请使用下方打包方式。

关闭窗口后继续监控和录制。点 Dock 图标或按 ⌘1 重新打开。按 ⌘N 添加主播、⌘O 导入录像、⌘, 打开设置，按 ⌘Q 结束录制并退出。应用启动时只连接本次创建的本机回环服务。

### 绑定抖音和巨量千川

启动器会自动检查 Google Chrome 或 Playwright Chromium。旧账号会继续使用原来绑定的浏览器，如已卸载原浏览器请恢复安装后再打开绑定页。

1. 在「系统设置 → 后台取数」选择主播与平台，点「登录」。系统会新开一个专用浏览器窗口。请在该窗口手动登录，按平台提示完成验证。
2. 抖音可打开主播后台的历史直播列表，或在同一窗口进入电商罗盘的直播明细。千川须选对广告账户和直播间报表。优先使用能看到开播时间与「详情」的列表，或可按完整日期、时间读取分时报告的页面。不要固定到上一场直播。
3. 保持报表标签页在前台，回看台点「绑定当前页」。如果有多个账号，请填写报表里的账号名。重复操作绑定另一个平台。每位主播的配置独立。关闭窗口而未绑定时，下播不会启用这次新设置。
4. 下一次自动录制结束后，进入「复盘工作台 → 经营分析」查看行数、报错或手动重新同步。点击「重新绑定」处理登录失效。停用自动获取后仍保留本机浏览器资料，可在专用窗口内退出账号。

真实平台的页面、权限和报表粒度会因账号而异。首次使用请按 [操作说明](README.md#登录一次下播后自动取数) 和原后台核对一场。请勿把浏览器资料、登录二维码、授权链接或完整原始报表发给其他人。

### 训练话术与新人对标

在侧栏点「话术训练」。先导入标杆录屏，勾选几句原话，核对目的和目标后点「保存并训练」。多个节点按时间自动排序。切到「新人对标」再导入另一场，点各项数字筛选问题。时间按钮可以回看原片。「纠正匹配」里的「确认并学习」会把新说法留在这台 Mac 的本机模型里。完整操作见[话术训练](TRAINING.md)。

### 切换主播评估标准

当前安装包已经内置「老板看台复盘」Skill。下播后的自动分析和手动重新分析使用同一份规则。打开「系统设置 → 自定义六维指标 → 套用电商六维 → 保存指标」，可用钩子力、节奏感、话术转化力、信任构建、逼单力和场控力复盘。默认仍为通用六维，也可切回已保存的自定义标准。旧场需要重新分析才会按新标准生成报告。

在复盘工作台导入带相对时间的经营表，可在「经营分析」查看漏斗、商品明细、进出和原话。团队页的千川周报按投流支付与消耗配对汇总，见 [导入样例和口径](README.md#数据导入)。

### 可选的省额度模式

在“系统设置 → DeepSeek Flash”粘贴本机使用者自己的 API 密钥，打开“文字预筛”并保存。密钥写入 macOS 钥匙串。默认关闭。[DeepSeek 单独计费](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)，仅接收字幕与编号，Codex 负责最终图文分析。抽帧由本机 FFmpeg 完成。材料上限与重试规则见 [README.md](README.md)。

### 启动方式

已安装依赖后也可以从终端指定数据目录，或启动浏览器版。

```zsh
.venv/bin/boss-dashboard --data "$HOME/老板看台" desktop
.venv/bin/boss-dashboard --data "$HOME/老板看台" serve
```

同一数据目录一次只启动一个实例。不要将登录凭据或本地档案放进程序目录。互动接入见源码仓库中的 `INTEGRATIONS.md`。

## 让 Codex 控制 iPhone

在 macOS 14 或更高版本上安装 [iPhone Use](https://github.com/YueChen-C/iPhone-use/releases)，从看台「手机控制 → 启动投屏」启动后台服务。用数据线接入已解锁的 iPhone，在访达和 iPhone 上确认信任。允许 Mac 连接配件，并允许 iPhone Use 使用摄像头采集 USB 画面。若已看到单独窗口，结束手机操作后可在「投屏设置 → 重启投屏」切换到后台模式。

- 蓝牙控制需要开启辅助触控，在「设置 → 辅助功能 → 触控 → 辅助触控 → 设备 → 蓝牙设备」完成配对。
- USB 触控是实验功能，要求 iOS 17 或以上版本、兼容的 Apple Silicon 主机、开发者模式及匹配的开发者镜像。请按 [iPhone Use 指南](https://github.com/YueChen-C/iPhone-use/blob/v2.0.3/docs/user-guide.md) 检查兼容性。

若 USB 已发现设备但没有画面，请点「检查相机权限」，完成授权后重启投屏。已有画面但无法操作时，点「投屏设置 → 打开 iPhone Use 设备设置」核对输入方式和配对。确认可投屏和操作后，在看台点「手机控制 → 连接 Codex」，按提示注册官方 MCP。

新开本机 Codex 会话，先说「用 iphone-use 列出设备，只有一台时看一下屏幕，先别点击」。工具可访问 iPhone Use 中的设备，截图会作为模型输入。断开无关设备，只在授权范围内使用。操作结束后，在看台可移除注册。要结束已有连接，请退出 iPhone Use。见[手机连接说明](https://github.com/ryanlovec/boss-Dashboard/blob/main/INTEGRATIONS.md#让本机-codex-操作-iphone)。

## 让 Codex 对话直接读写档案

看台自动复盘不要求注册 MCP。若还想直接向 Codex 询问本机场次、读取关键帧或提交分析，请先在应用中完成首次安装。源码用户进入项目根目录。使用 DMG 且应用位于「应用程序」时，先在终端进入对应的运行目录。

```zsh
build="$(cat /Applications/老板看台.app/Contents/Resources/BUILD_ID)"
cd "$HOME/Library/Application Support/Boss Dashboard/runtime/$build"
```

可直接在这个目录新开 Codex 会话，调用项目 Skill，通过本地命令读写看台。若要使用 MCP 的图片附件和结构化工具，可在同一目录执行以下命令。自定义数据目录时请同步调整 `--data`。DMG 更新会创建新的运行目录，已注册的用户可先用 `codex mcp get boss_dashboard` 查看原路径，确认指向旧版后再更新注册。

```zsh
codex mcp add boss_dashboard -- "$PWD/.venv/bin/boss-dashboard" --data "$HOME/老板看台" mcp
```

在此目录的新 Codex 会话输入「`$boss-live-review 查看上一次复盘，给我高光和改进片段的时间，再比较团队最近两周的千川支付 ROI。`」即可试用。关闭自动复盘后，新的本地档案仍会进入待复盘列表，便于对话手动接管。下播后自动处理需要保持看台应用或后台服务运行。

## 终端已登录，访达启动却找不到 Codex

访达和交互式终端的搜索路径可能不同。源码启动脚本与应用共用一套查找逻辑，会检查 Homebrew、当前 `PATH`、`~/.local/bin`、`~/.npm-global/bin`、`~/.volta/bin`，以及系统和个人「应用程序」中 ChatGPT 或 Codex 应用附带的 CLI。

若安装在其他位置，在能正常运行 `codex login status` 的 zsh 终端执行 `whence -p codex`。确认返回的是可信的可执行文件绝对路径后，可在仓库根目录指定该路径并启动源码版。

```zsh
BOSS_DASHBOARD_CODEX_BIN="$(whence -p codex)" zsh scripts/start-mac.command
```

若已安装应用，改用下面的命令。

```zsh
BOSS_DASHBOARD_CODEX_BIN="$(whence -p codex)" "/Applications/老板看台.app/Contents/MacOS/BossDashboard"
```

以上路径只对本次启动生效。安装或修正路径后重启看台，可在原场次重新分析。

## 生成本机应用和 DMG

打包需要 Apple 命令行工具。若尚未安装，运行 `xcode-select --install` 并按系统提示完成。随后在仓库根目录执行以下命令。

```zsh
zsh scripts/build-mac.zsh
```

脚本在 `dist/mac-构建编号/` 生成 `安装/老板看台.app` 和 `老板看台.dmg`。DMG 附带《启动与复盘》说明。应用包只含运行代码、复盘 Skill、静态界面、许可和启动器，不包含 Codex、登录凭据、转写模型或用户数据。打开 DMG，把应用拖到「应用程序」，推出磁盘映像，再从本地打开应用。源码更新后需重新打包才能更新已安装的应用。

首次运行会在原生窗口请求安装确认。程序会从应用资源复制代码到 `~/Library/Application Support/Boss Dashboard/runtime/构建编号/`，在此创建独立的 `.venv`。后续从访达打开同一构建时直接启动。更新构建会使用新的运行目录，原有直播档案仍留在数据目录。

应用仅作本机临时签名，未用 Developer ID 签名或经过 Apple 公证。跨设备分发前请按 [Apple 的分发说明](https://developer.apple.com/documentation/xcode/packaging-mac-software-for-distribution) 完成签名与公证。遇到系统阻止时先核对来源，可按上面的源码方式启动。
