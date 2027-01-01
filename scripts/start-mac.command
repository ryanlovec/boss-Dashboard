#!/bin/zsh
# 源码与 .app 共用启动入口。应用资源只读，运行时依赖归当前用户所有。
emulate -L zsh
setopt ERR_EXIT NO_UNSET PIPE_FAIL
umask 077
export PATH="/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin:$PATH"
unset PYTHONPATH PYTHONHOME
entry=${0:A}
resources=${entry:h:h}
if [[ "${1:-}" != --service ]]; then
    cd "$resources"
    /bin/zsh scripts/build-mac.zsh --local
    exec "$resources/dist/新天众梦AI主播蒸馏平台.app/Contents/MacOS/BossDashboard" "$@"
fi

# 原生窗口以私有管道读取启动消息；其他日志仅发往标准错误。
data_dir=$2
project="$resources"
if [[ -f "$resources/BUILD_ID" ]]; then
    build=$(<"$resources/BUILD_ID")
    [[ "$build" == [0-9]* && "$build" != *[^0-9-]* ]] || exit 1
    project="$HOME/Library/Application Support/Boss Dashboard/runtime/$build"
fi
venv="$project/.venv"
runner="$venv/bin/boss-dashboard"
marker="$venv/.boss-installed"


runtime_dir="$HOME/Library/Application Support/Boss Dashboard/tools"
log=/dev/stderr
setup_note() { print -r -- "BOSS_SETUP $1"; }
fail() { print -r -- "BOSS_ERROR $1"; exit 1; }
source "$resources/scripts/runtime-tools.zsh"
setup_note '正在检查本机环境…'
/bin/mkdir -p "$runtime_dir" "$project" || fail '无法创建看台运行目录，请检查用户目录权限。'
cd "$project"

# 每版应用独立保存 Python 包，跨版本复用解释器、媒体工具和下载缓存。
if [[ ! -x "$venv/bin/python" ]] || ! "$venv/bin/python" -I -c \
        'import platform, sys; sys.exit(platform.machine() != "arm64" or not (3, 10) <= sys.version_info[:2] <= (3, 13))' 2>/dev/null; then
    ensure_python
    setup_note '正在创建看台专用的 Python 环境…'
    "$python" -m venv "$venv" >&2 || fail '创建 Python 环境失败，请检查可用空间，重试安装。'
    /bin/rm -f "$marker"
fi
if [[ ! -x "$runner" || ! -f "$marker" || "$resources/pyproject.toml" -nt "$marker" ||
        "$resources/boss_dashboard/pi_processor.mjs" -nt "$marker" ]] ||
   ! "$venv/bin/python" -I -c 'from importlib.util import find_spec
import sys
sys.exit(not all(find_spec(name) for name in ("boss_dashboard", "streamget", "mlx_whisper", "playwright", "keyring", "sigstore", "aiohttp", "PIL", "mcp", "openpyxl", "docx", "filelock", "jsonschema")))' 2>/dev/null; then
    if [[ "$project" != "$resources" ]]; then
        /usr/bin/ditto "$resources/boss_dashboard" "$project/boss_dashboard"
        /usr/bin/ditto "$resources/.agents/skills/boss-live-review" "$project/.agents/skills/boss-live-review"
        /bin/cp "$resources/pyproject.toml" "$resources/LICENSE" "$project/"
    fi
    setup_note '正在安装录制、转写和复盘组件，首次下载需要一些时间…'
    "$venv/bin/python" -m pip install --disable-pip-version-check --no-input -e '.[stream,transcription]' >&2 ||
        fail '依赖安装未完成，请检查网络、Python 版本和剩余空间，再重试。'
    /usr/bin/touch "$marker"
fi
ensure_media_tools

# 浏览器会话始终使用绑定时的引擎，已有 Chrome 时不为新账号重复下载浏览器。
need_browser=0
if [[ ! -x "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" ]]; then
    need_browser=1
else
    for engine in "$data_dir"/.browser-profiles/*/.engine(.N); do
        if [[ "$(<"$engine")" == chromium ]]; then need_browser=1; break; fi
    done
fi
if (( need_browser )) && ! "$venv/bin/python" -I -c 'from pathlib import Path
from playwright.sync_api import sync_playwright
with sync_playwright() as engine:
    raise SystemExit(not Path(engine.chromium.executable_path).is_file())'; then
    setup_note '正在安装抖音和千川报表使用的浏览器…'
    "$venv/bin/python" -m playwright install --no-shell chromium >&2 ||
        print -u2 '浏览器下载未完成，报表同步暂不可用。联网后重新启动看台可重试。'
fi

install_npm() {
    local dest="$1" package="$2"
    /bin/mkdir -p "$dest" &&
        npm install --prefix "$dest" --no-save --package-lock=false --no-audit --no-fund \
            --include=optional --ignore-scripts --fetch-retries=1 --fetch-timeout=45000 "$package" >&2
}

pi_dir="$venv/pi-processor"
if [[ ! -f "$pi_dir/node_modules/@earendil-works/pi-ai/package.json" ]]; then
    setup_note '正在准备 Pi SDK 文字预筛组件…'
    install_npm "$pi_dir" '@earendil-works/pi-ai@1.12.0' ||
        print -u2 'Pi SDK 安装失败。启用文字预筛时可直连 DeepSeek。'
fi
if [[ -f "$pi_dir/node_modules/@earendil-works/pi-ai/package.json" ]]; then
    /bin/cp -f "$project/boss_dashboard/pi_processor.mjs" "$pi_dir/"
fi

# 访达不加载终端的 PATH。仅为复盘定位 CLI，不运行登录命令或改动其他工具的搜索路径。
codex_bin=${BOSS_DASHBOARD_CODEX_BIN:-}
if [[ -z "$codex_bin" ]]; then
    for directory in "${path[@]}" "$HOME/.local/bin" "$HOME/.npm-global/bin" "$HOME/.volta/bin" \
            /Applications/{ChatGPT,Codex}.app/Contents/Resources{/codex-cli/bin,/codex-cli/CodexCLI.app/Contents/MacOS,} \
            "$HOME"/Applications/{ChatGPT,Codex}.app/Contents/Resources{/codex-cli/bin,/codex-cli/CodexCLI.app/Contents/MacOS,}; do
        if [[ "$directory" == /* && -f "$directory/codex" && -x "$directory/codex" ]]; then
            codex_bin="$directory/codex"
            export BOSS_DASHBOARD_CODEX_BIN="$codex_bin"
            break
        fi
    done
fi
if [[ -z "$codex_bin" ]]; then
    cli_dir="$runtime_dir/codex-0.180.0"
    cli="$cli_dir/node_modules/@openai/codex-darwin-arm64/vendor/aarch64-apple-darwin/bin/codex"
    if [[ ! -x "$cli" ]]; then
        setup_note '正在安装看台专用的 Codex CLI…'
        install_npm "$cli_dir" '@openai/codex@0.180.0' ||
            print -u2 'Codex 下载失败。联网后重新启动看台可重试，本地统计仍可用。'
    fi
    if [[ -x "$cli" ]]; then
        export BOSS_DASHBOARD_CODEX_BIN="$cli"
    fi
fi

setup_note '环境已就绪，正在启动本机服务…'
if [[ "${3:-}" == prepare ]]; then
    "$venv/bin/python" -I -c 'import boss_dashboard.runtime, sigstore, playwright.async_api'
    exit 0
fi
exec "$runner" --data "$data_dir" desktop-service
