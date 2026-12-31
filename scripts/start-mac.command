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
    exec "$resources/dist/老板看台.app/Contents/MacOS/BossDashboard" "$@"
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

missing=()
for tool in ffmpeg ffprobe node; do
    command -v "$tool" >/dev/null || missing+=("$tool")
done
needs_install=0
if [[ ! -x "$runner" || ! -x "$venv/bin/python" || ! -f "$marker" ||
      "$resources/pyproject.toml" -nt "$marker" ]]; then
    needs_install=1
fi

if (( ${#missing} )); then
    print -r -- "BOSS_ERROR 未找到 ${missing[*]}。请先运行 brew install ffmpeg node，再点重新启动。"
    exit 1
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
    print -u2 "未找到 Codex CLI，仍可录制、转写和生成本地统计。"
    print -u2 "如需自动复盘，请运行 brew install --cask codex，再运行 codex login 用 ChatGPT 登录并重启看台。"
elif [[ "$codex_bin" != /* || ! -f "$codex_bin" || ! -x "$codex_bin" ]]; then
    print -u2 "请将 BOSS_DASHBOARD_CODEX_BIN 设为 Codex CLI 的可执行文件绝对路径，或取消设置后重启。录制与本地统计可继续。"
fi

if (( needs_install )); then
    [[ "${3:-}" == install || "${3:-}" == prepare ]] || exit 78
    if [[ "$project" != "$resources" ]]; then
        /bin/mkdir -p "$project"
        /usr/bin/ditto "$resources/boss_dashboard" "$project/boss_dashboard"
        /usr/bin/ditto "$resources/.agents/skills/boss-live-review" "$project/.agents/skills/boss-live-review"
        /bin/cp "$resources/pyproject.toml" "$resources/LICENSE" "$project/"
    fi
    cd "$project"
    if [[ ! -x "$venv/bin/python" ]]; then
        python_bin=""
        for candidate in python3.12 python3.11 python3.13 python3; do
            if command -v "$candidate" >/dev/null &&
               "$candidate" -c 'import platform, sys; sys.exit(platform.machine() != "arm64" or sys.version_info < (3, 10))' 2>/dev/null; then
                python_bin="$candidate"
                break
            fi
        done
        if [[ -z "$python_bin" ]]; then
            print -r -- "BOSS_ERROR 请先安装原生 Python 3.10 或更高版本，例如 brew install python@3.12。"
            exit 1
        fi
        "$python_bin" -m venv "$venv"
    fi
    if ! "$venv/bin/python" -m pip install --no-input -e '.[stream,transcription]' >&2; then
        print -r -- "BOSS_ERROR 依赖安装未完成，请检查网络、Python 版本和剩余空间，再重试。"
        exit 1
    fi
    /usr/bin/touch "$marker"
fi

cd "$project"
if [[ "${3:-}" == prepare ]]; then
    "$venv/bin/python" -I -c 'import boss_dashboard.runtime, sigstore, playwright.async_api'
    exit 0
fi
exec "$runner" --data "$data_dir" desktop-service
