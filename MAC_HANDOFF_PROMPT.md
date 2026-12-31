# 老板看台 · 使用端安装

## 发给使用者 Mac 上的 Codex

```text
请帮我在这台 Apple Silicon Mac 安装并打开「老板看台」。开发与修复由开发端完成，我只需要使用应用。

仓库 https://github.com/ryanlovec/boss-Dashboard
如果已经收到开发端提供的「老板看台.dmg」，请使用该文件。否则可从下面的已验证构建下载 BossDashboard-AppleSilicon，解压后使用里面的 DMG。
https://github.com/ryanlovec/boss-Dashboard/actions/runs/52970939344/artifacts/18331573837

将应用放入「应用程序」。构建产物过期时，可按仓库 MAC.md 查找新的成功构建或用最新 main 从源码启动，不覆盖本机已有改动或档案。

按照 MAC.md 检查 Python、FFmpeg、ffprobe、Node 和 Codex CLI，只补缺少的依赖。保留原来的 ~/老板看台 数据目录。首次打开后协助安装依赖，确认原生浅色窗口显示正常。请告诉我怎么添加主播或导入录像。

如需登录 ChatGPT、安装授权、访问钥匙串或处理系统安全提示，请交给我本人操作。不要获取密码、密钥或 Cookie，不要关闭系统安全功能。DeepSeek 默认关闭。不要自动添加直播间或导入个人文件，不执行开发测试、不修改源码、不提交代码。遇到问题请记录出错步骤和去除敏感信息的报错，发给开发端处理。
```

---

以下内容仅供开发端复验，使用者无需执行。

## 开发端 Mac 安装、实测与修复

你正在一台 Apple Silicon Mac 上接手「老板看台」。请直接从 https://github.com/ryanlovec/boss-Dashboard 获取最新 main，安装依赖、编译并打开原生桌面端，实际操作验证。遇到问题直接定位、修改源码、重新构建并回归，直到可用或遇到确实需要本人处理的权限、账号或外部设备问题。用中文沟通，完成后留下可启动的应用。

## 获取最新代码

- 先确认系统为原生 arm64、macOS 13 或更新版本。检查 Git、Apple 命令行工具、Swift 和磁盘空间。读项目约定及最新 README.md、MAC.md、STATUS.md、INTEGRATIONS.md。早期交接记录里的“未测试”是历史情况，本次明确要求在 Mac 实测。
- 已有本项目时核对远端和工作区。干净的 main 可用 `git pull --ff-only origin main` 更新。有未提交改动、分支分歧或旧版正在录制时，保留现场，另开工作树或新目录从 origin/main 开始。没有仓库时执行 `git clone --branch main https://github.com/ryanlovec/boss-Dashboard.git`。
- 如需修复，在最新 main 基础上建本地修复分支，保留用户修改。不要强制重置、覆盖现有文件或更改 GitHub 权限。只提交本次源码和必要的回归用例到本地分支。未明确获得推送授权时，不向远端发布。

## 安装并启动

1. 检查 `xcode-select -p`、`xcrun swiftc --version`、`python3.12 --version`、`ffmpeg -version`、`ffprobe -version`、`node --version` 和 `codex --version`，缺什么补什么。Apple 工具可用 `xcode-select --install`。Homebrew 可安装 `python@3.12 ffmpeg node` 和 `brew install --cask codex`。复用现有环境，不覆盖已有 Codex 登录。
2. 在仓库根目录用独立数据目录实测，避免影响正式直播档案。保存并复用下列 QA 路径。启动脚本会占用当前终端，另开终端执行后续命令。新终端中把 QA 设为下方命令输出的实际路径。

```zsh
QA="$(mktemp -d "$HOME/BossDashboard-QA.XXXXXX")"
echo "$QA"
zsh scripts/start-mac.command --data "$QA"
```

3. 首次在原生窗口点「安装并启动」。检查生成的 `dist/老板看台.app`、项目 `.venv`、本机服务以及 Dock 图标。验证打开的是 SwiftUI 原生浅色界面，浏览器备用版单独验收。编译或依赖失败时查看完整错误并修复，重新执行启动脚本。确认安装成功后执行 `.venv/bin/python -m pip install -e '.[dev]'` 和 `.venv/bin/python -m pytest -q`。
4. 如系统要求管理员密码、浏览器登录、钥匙串或辅助功能授权，请让机主亲自完成。不要索取、显示或提交任何密钥、Cookie 和登录文件。需要等待时先完成其他可执行项。

## 验收与修复

- **先做本地验证。** 在测试目录先关闭自动复盘和 DeepSeek。优先使用获准的短录像，否则用系统语音和 FFmpeg 生成一段含中文语音与画面变化的本地测试视频，配套准备带时间戳的 SRT 和分时 CSV。把合成数据与真实直播结果分开记录。
- **重点检查上传进度。** 分别导入录像、字幕和经营数据。用足够大的有效录像观察浅色界面的青绿蓝流光、移动端点、百分比、已传与总容量、Mac 端平均速度。确认小文件可直接完成，进度来自真实字节，100% 后等待校验，服务确认后才入队。测试非空损坏文件、失败重试、重复提交、减少动态效果和窄窗口。检查不会重复添加主播或场次。用另一独立目录启动 `.venv/bin/boss-dashboard --data "$QA/web" serve`，补验浏览器版的三个入口。
- **走通完整归档。** 添加本地主播，检查视频播放、音频提取、MLX Whisper 真转写、FFmpeg 自动抽帧和去重、关键帧跳转、文字稿、批注、话术前后指标、团队对比与报告导出。模型首次下载需要联网。手工导入 SRT 的成功不能代替真实转写通过。
- **检查最终复盘。** 用 `codex login status` 确认通过 ChatGPT 登录。朋友使用 Plus，控制用量。仅选一场可分享的短样本，在测试目录开启自动复盘和少量关键帧，关闭分段复盘。确认 Codex 自动接手、按证据分析、写回报告、六维图刷新，原话和时间能跳回真实录像。验证自定义六维和恢复默认，缺成交或留存依据时应待评。其他重复用例尽量用本地模拟。验证退出、重启和待处理批次恢复，不让失败任务反复消耗额度。
- **可选 DeepSeek。** 默认关闭。未经机主明确同意实际计费，使用模拟响应验证成功、超时、无效编号和余额不足回退。经同意后由本人在「系统设置 → DeepSeek Flash」填入密钥，开启文字预筛再生成一次材料。核对只发送转写文字和编号，每次最多 3 批。最终给 Codex 一批，最多 35 条话术与 6 张关键帧。检查报告覆盖说明，密钥不进入日志、档案或 Git。
- **工具与实播。** 用 `.venv/bin/boss-dashboard --data "$QA" codex status` 及 `.venv/bin/boss-dashboard --data "$QA" codex list --all` 检查本机场次。按 MAC.md 检查 MCP 的读取、批次校验和回写，使用测试目录，不覆盖正式注册。仅在本人提供授权直播间时实测开播、录制、下播归档与自动复盘。iPhone 只对获授权设备测试。没有素材、设备或权限时明确列为未测。
- **桌面收尾。** 确认关窗后监控保持，Dock 可重新打开，⌘Q 后服务安全退出。运行 `zsh scripts/build-mac.zsh` 检查应用及 DMG 打包。源码版保留在仓库 dist 目录。不要将未授权的真实资料交给联网服务。

## 完成标准

修复后重跑受影响的用例，并完整走通一次主流程。每个问题说明现象、原因、修改和复验结果。区分真机通过、模拟通过、未通过和未测。不要只给操作建议，也不要以脚本返回成功代替界面与报告验收。最后告诉我应用和测试档案的实际路径、启动命令、本地修复分支、剩余阻塞，以及下一步是否需要机主操作。
