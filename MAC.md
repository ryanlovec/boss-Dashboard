# 在 Apple Silicon Mac 上启动老板看台

下播自动复盘使用**这台 Mac 当前用户的 Codex CLI 和 ChatGPT 登录**。已有登录可直接复用，换机无需拷贝凭据。录制、转写和本地统计可以独立运行。启动、打包和自动复盘尚未在 Mac 实机验证。

## 准备这台 Mac

源码和应用都需要原生 Python 3.10+、`ffmpeg`、`ffprobe` 和 `node`。如已安装可跳过。使用 [Homebrew](https://brew.sh/) 时，在原生 arm64 终端执行以下命令。

```zsh
brew install python@3.12 ffmpeg node
```

要使用自动复盘，先运行 `codex login status`。如果已显示通过 ChatGPT 登录，可直接启动看台。其余情况按需操作。

- 找不到 `codex` 时，可按 [OpenAI 安装说明](https://github.com/openai/codex#installing-and-running-codex-cli) 运行 `brew install --cask codex`。启动器不会自动安装 Codex。
- 尚未通过 ChatGPT 登录时，运行 `codex login`，在浏览器里完成 [ChatGPT 登录](https://developers.openai.com/codex/auth/)，再用 `codex login status` 确认。只在网页上登录 ChatGPT 无法确认 CLI 的登录方式。无需填写 API 密钥。

新配置默认启用 Codex 复盘和关键帧。下播后，看台先本地转写并生成统计，再通过 [`codex exec`](https://developers.openai.com/codex/noninteractive/) 联网分析选取的转写、统计证据和关键帧，将结果写回本场复盘。用量受 ChatGPT 套餐及工作区限制。请只处理已获授权的素材。可以在系统设置中关闭关键帧发送，或关闭 Codex 复盘以保留本地处理。

## 从源码启动

已有仓库时，进入仓库根目录，先退出旧版看台，再更新并启动。

```zsh
git pull --ff-only origin main
zsh scripts/start-mac.command
```

首次安装按回车继续。脚本在项目的 `.venv` 中联网执行 `python -m pip install -e '.[desktop,stream,transcription]'`，成功后启动 `boss-dashboard desktop`。再次运行同一脚本会复用环境。首次使用 [MLX Whisper](https://pypi.org/project/mlx-whisper/) 时，未缓存的模型需要下载。

已安装依赖后也可以从终端指定数据目录，或启动浏览器版。

```zsh
.venv/bin/boss-dashboard --data "$HOME/老板看台" desktop
.venv/bin/boss-dashboard --data "$HOME/老板看台" serve
```

同一数据目录一次只启动一个实例。不要将登录凭据或本地档案放进程序目录。手机与互动接入见源码仓库中的 `INTEGRATIONS.md`。

## 让 Codex 对话直接读写档案

看台自动复盘不要求安装 MCP。若还想直接向 Codex 询问本机场次、读取关键帧或提交分析，在运行过启动脚本的源码目录另开终端执行以下命令。自定义数据目录时请同步调整 `--data`。

```zsh
codex mcp add boss_dashboard -- "$PWD/.venv/bin/boss-dashboard" --data "$HOME/老板看台" mcp
```

注册后在新的 Codex 会话使用 `boss_dashboard`。可先请它查看待复盘场次。关闭自动复盘后，新的本地档案仍会进入待复盘列表，便于对话手动接管。下播后自动处理需要保持看台窗口或后台服务运行。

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

脚本在 `dist/mac-构建编号/` 生成 `安装/老板看台.app` 和 `老板看台.dmg`。DMG 附带《启动与复盘》说明。应用包只含运行代码、静态界面、许可和启动器，不包含 Codex、登录凭据、转写模型或用户数据。打开 DMG，把应用拖到「应用程序」，推出磁盘映像，再从本地打开应用。源码更新后需重新打包才能更新已安装的应用。

首次运行会打开终端请求安装确认。程序会从应用资源复制代码到 `~/Library/Application Support/Boss Dashboard/runtime/构建编号/`，在此创建独立的 `.venv`。后续从访达打开同一构建时直接启动。更新构建会使用新的运行目录，原有直播档案仍留在数据目录。若终端正在承载程序，请先正常退出应用再关闭终端。

应用仅作本机临时签名，未用 Developer ID 签名或经过 Apple 公证。跨设备分发前请按 [Apple 的分发说明](https://developer.apple.com/documentation/xcode/packaging-mac-software-for-distribution) 完成签名与公证。遇到系统阻止时先核对来源，可按上面的源码方式启动。
