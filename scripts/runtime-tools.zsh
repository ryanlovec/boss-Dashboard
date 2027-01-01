#!/bin/zsh
# 由 start-mac.command 加载。只在看台用户目录中安装，启动消息以外的输出都进标准错误。
_runtime_python_ok() {
    local executable="$1"
    # 系统 Python 可能只是开发工具安装器的入口，不能通过执行它来探测。
    [[ -x "$executable" && "${executable:A}" != /usr/bin/python3 ]] &&
        "$executable" -I -c 'import ensurepip, platform, sys, venv
sys.exit(platform.machine() != "arm64" or not (3, 11) <= sys.version_info[:2] <= (3, 13))' >/dev/null 2>&1
}

ensure_python() {
    local name candidate wheel launcher
    typeset -g python
    for name in python3.12 python3.11 python3.13 python3; do
        candidate=$(command -v "$name") || continue
        if _runtime_python_ok "$candidate"; then
            python="$candidate"
            return 0
        fi
    done

    setup_note '正在准备看台专用的 Python 3.12…'
    wheel="$resources/bootstrap/uv.whl"
    if [[ ! -f "$resources/BUILD_ID" ]]; then
        wheel="$resources/dist/新天众梦AI主播蒸馏平台.app/Contents/Resources/bootstrap/uv.whl"
    fi
    launcher="$runtime_dir/uv-0.10.12"
    if [[ ! -x "$launcher" ]]; then
        if ! ( /usr/bin/unzip -p "$wheel" '*.data/scripts/uv' > "$launcher.$$.part" &&
               /bin/chmod 700 "$launcher.$$.part" &&
               /usr/bin/codesign --verify --strict "$launcher.$$.part" &&
               /bin/mv -f "$launcher.$$.part" "$launcher" ); then
            /bin/rm -f "$launcher.$$.part"
            fail '无法解包 Python 安装工具，请检查看台应用完整性和可用空间。'
        fi
    fi
    local -x UV_PYTHON_INSTALL_DIR="$runtime_dir/python" UV_CACHE_DIR="$runtime_dir/uv-cache"
    "$launcher" --no-config --no-progress python install --no-bin 3.12 >&2 &&
        python=$("$launcher" --no-config python find --no-project --managed-python 3.12) &&
        _runtime_python_ok "$python" ||
        fail '看台专用 Python 下载或启动失败，请确认能访问 GitHub 并检查可用空间后重试。'
}

_runtime_node_ok() {
    node -e 'const [major, minor] = process.versions.node.split(".").map(Number)
process.exit(process.arch === "arm64" && (major > 22 || (major === 22 && minor >= 19)) ? 0 : 1)' &&
        npm --version
}

_runtime_media_ok() {
    if [[ "$1" == ffmpeg ]]; then
        # 旧版工具能输出版本号，但无法运行关键帧抽取使用的 -fps_mode。
        "$2" -nostdin -loglevel error -f lavfi -i color=s=16x16 -frames:v 1 -fps_mode vfr -f null -
    else
        "$2" -version
    fi
}

_runtime_download() {
    /usr/bin/curl --disable --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
        --connect-timeout 20 --max-time 240 --retry 2 --output "$2" "$1"
}

_runtime_install() {
    local tool="$1" bin="$runtime_dir/bin" staging
    staging=$(/usr/bin/mktemp -d "$bin/.install.XXXXXXXX") || return 1
    {
        if [[ "$tool" == node ]]; then
            local dist="node-v22.22.3-darwin-arm64"
            _runtime_download "https://nodejs.org/dist/v22.22.3/$dist.tar.gz" "$staging/node.tar.gz" &&
                /usr/bin/tar -xzf "$staging/node.tar.gz" -C "$staging" &&
                /usr/bin/codesign --verify --strict "$staging/$dist/bin/node" &&
                PATH="$staging/$dist/bin:$PATH" _runtime_node_ok || return 1
            if [[ -d "$bin/$dist" ]]; then
                /bin/mv "$bin/$dist" "$staging/previous" || return 1
            fi
            /bin/mv "$staging/$dist" "$bin/$dist" || return 1
        else
            # ffmpeg-static 固定发行版的 Apple Silicon 静态程序，无需 Homebrew 动态库。
            local base="https://github.com/eugeneware/ffmpeg-static/releases/download/b6.1.1"
            _runtime_download "$base/$tool-darwin-arm64.gz" "$staging/$tool.gz" &&
                /usr/bin/gzip -dc "$staging/$tool.gz" > "$staging/$tool" &&
                /bin/chmod 700 "$staging/$tool" &&
                /usr/bin/codesign --verify --strict "$staging/$tool" &&
                _runtime_media_ok "$tool" "$staging/$tool" &&
                /bin/mv -f "$staging/$tool" "$bin/$tool" || return 1
        fi
    } always {
        /bin/rm -rf "$staging"
    }
}

ensure_media_tools() {
    local tool bin="$runtime_dir/bin"
    /bin/mkdir -p "$bin" || fail '无法创建看台专用工具目录，请检查可用空间。'
    export PATH="$bin:$bin/node-v22.22.3-darwin-arm64/bin:$PATH"
    if ! _runtime_node_ok >/dev/null 2>&1; then
        setup_note '正在安装看台专用的 Node.js 和 npm…'
        _runtime_install node >&2 || fail 'Node.js 安装失败，请确认能访问 nodejs.org 并检查可用空间后重试。'
        rehash
    fi
    for tool in ffmpeg ffprobe; do
        if ! _runtime_media_ok "$tool" "$tool" >/dev/null 2>&1; then
            setup_note "正在安装视频处理工具 $tool…"
            _runtime_install "$tool" >&2 || fail "$tool 安装失败，请确认能访问 GitHub 并检查可用空间后重试。"
            rehash
        fi
    done
}
