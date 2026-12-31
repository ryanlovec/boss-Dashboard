# 在 Apple Silicon Mac 上启动老板看台

首次启动需要联网安装 Python 依赖。应用包只含运行代码、静态界面、许可和启动器，未捆绑 Python、FFmpeg、Node.js、转写模型或用户数据。启动和打包脚本尚未在 Mac 实机运行。

## 从源码启动

在原生 arm64 终端进入仓库根目录。请先备好原生 Python 3.10+、`ffmpeg`、`ffprobe` 和 `node`。使用 [Homebrew](https://brew.sh/) 时可运行以下命令。

```zsh
brew install python@3.12 ffmpeg node
zsh scripts/start-mac.command
```

首次安装按回车继续。脚本在项目的 `.venv` 中执行 `python -m pip install -e '.[desktop,stream,transcription]'`，成功后启动 `boss-dashboard desktop`。再次运行同一脚本会复用环境。首次使用 [MLX Whisper](https://pypi.org/project/mlx-whisper/) 时，未缓存的模型需要下载。

已安装依赖后也可以从终端指定数据目录，或启动浏览器版。

```zsh
.venv/bin/boss-dashboard --data "$HOME/老板看台" desktop
.venv/bin/boss-dashboard --data "$HOME/老板看台" serve
```

两种入口选一种即可。不要将登录凭据、密钥或本地档案放进程序目录。手机与互动接入见 [INTEGRATIONS.md](INTEGRATIONS.md)。

## 生成本机应用和 DMG

打包需要 Apple 命令行工具。若尚未安装，运行 `xcode-select --install` 并按系统提示完成。随后在仓库根目录执行以下命令。

```zsh
zsh scripts/build-mac.zsh
```

脚本在 `dist/mac-构建编号/` 生成 `安装/老板看台.app` 和 `老板看台.dmg`。打开 DMG，把应用拖到「应用程序」，推出磁盘映像，再从本地打开应用。

首次运行会打开终端请求安装确认。程序会从应用资源复制代码到 `~/Library/Application Support/Boss Dashboard/runtime/构建编号/`，在此创建独立的 `.venv`。后续从访达打开同一构建时直接启动。更新构建会使用新的运行目录，原有直播档案仍留在数据目录。若终端正在承载程序，请先正常退出应用再关闭终端。

应用仅作本机临时签名，未用 Developer ID 签名或经过 Apple 公证。跨设备分发前请按 [Apple 的分发说明](https://developer.apple.com/documentation/xcode/packaging-mac-software-for-distribution) 完成签名与公证。遇到系统阻止时先核对来源，可按上面的源码方式启动。
