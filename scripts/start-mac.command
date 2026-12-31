#!/bin/zsh
# 源码与 .app 共用启动入口。应用资源只读，运行时依赖归当前用户所有。
emulate -L zsh
setopt ERR_EXIT NO_UNSET PIPE_FAIL
umask 077
export PATH="/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin:$PATH"
unset PYTHONPATH PYTHONHOME
entry=${0:A}
resources=${entry:h:h}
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

# Finder 没有交互式终端。只在安装依赖或需要人工处理时打开 Terminal。
if [[ "$resources" != "$project" && ! -t 0 ]] &&
   (( needs_install || ${#missing} )); then
    exec /usr/bin/open -a Terminal "$entry"
fi
if [[ "$(/usr/bin/uname -s)" != Darwin || "$(/usr/bin/uname -m)" != arm64 ]]; then
    print -u2 "请在 Apple Silicon Mac 的原生终端启动，关闭 Rosetta 模式。"
    exit 1
fi
if (( ${#missing} )); then
    print -u2 "未找到 ${missing[*]} 命令。"
    print -u2 "如已安装 Homebrew，可运行 brew install ffmpeg node 后再启动。"
    exit 1
fi

if (( needs_install )); then
    print "将在 $venv 安装本项目、桌面界面、直播探测和本地转写依赖。"
    if [[ -t 0 ]]; then
        read -r "reply?首次安装或更新需要联网，回车继续，输入 n 退出。 "
        [[ "$reply" == [nN]* ]] && exit 0
    fi
    if [[ "$project" != "$resources" ]]; then
        /bin/mkdir -p "$project"
        /usr/bin/ditto "$resources/boss_dashboard" "$project/boss_dashboard"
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
            print -u2 "请先安装原生 Python 3.10 或更高版本，例如 brew install python@3.12。"
            exit 1
        fi
        "$python_bin" -m venv "$venv"
    fi
    "$venv/bin/python" -m pip install -e '.[desktop,stream,transcription]'
    /usr/bin/touch "$marker"
fi

cd "$project"
exec "$runner" desktop
