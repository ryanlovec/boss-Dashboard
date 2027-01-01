#!/bin/zsh
emulate -L zsh
setopt ERR_EXIT NO_UNSET PIPE_FAIL
cd "${0:A:h:h}"

if [[ "$(/usr/bin/uname -s)" != Darwin || "$(/usr/bin/uname -m)" != arm64 ]]; then
    print -u2 "请在 Apple Silicon Mac 上生成应用和磁盘映像。"
    exit 1
fi
if ! /usr/bin/xcrun --find swiftc >/dev/null 2>&1; then
    print -u2 "需要 Apple 命令行工具，请运行 xcode-select --install 并完成安装。"
    exit 1
fi

version=$(/usr/bin/awk -F'"' '/^version *=/ {print $2; exit}' pyproject.toml)
build=$(/bin/date '+%Y%m%d-%H%M%S')-$$
number="${GITHUB_RUN_NUMBER:-0}.${GITHUB_RUN_ATTEMPT:-0}"
[[ "$number" == <->.<-> ]] || exit 1
out="$PWD/dist/mac-$build"
image="$out/安装"
# 已发布的更新器只接受这个包名。品牌显示名只写入 Info.plist、界面和卷标。
app="$image/老板看台.app"
local_mode=0
if [[ "${1:-}" == --local ]]; then
    local_mode=1
    app="$PWD/dist/老板看台.app"
fi
contents="$app/Contents"
resources="$contents/Resources"
binary="$contents/MacOS/BossDashboard"
vision="$contents/MacOS/BodyVision"
if (( local_mode )) && [[ -x "$binary" && -x "$vision" && -f "$resources/Ready" && -f "$resources/bootstrap/uv.whl" ]]; then
    changed=0
    for source in macos/*.swift scripts/build-mac.zsh scripts/icon.swift scripts/body-vision.swift scripts/runtime-tools.zsh pyproject.toml; do
        if [[ "$source" -nt "$resources/Ready" ]]; then changed=1; break; fi
    done
    if (( ! changed )); then exit 0; fi
fi
/bin/mkdir -p "$contents/MacOS" "$resources/bootstrap"
# 保留发行 wheel 及其中的两份许可证。目标 Mac 首次启动无需系统 Python 或开发工具。
if [[ ! -f "$resources/bootstrap/uv.whl" ]]; then
    python3 -m pip download --disable-pip-version-check --only-binary=:all: --no-deps \
        --platform macosx_11_0_arm64 --dest "$resources/bootstrap" 'uv==0.10.12'
    /bin/mv "$resources/bootstrap/uv-0.10.12-py3-none-macosx_11_0_arm64.whl" "$resources/bootstrap/uv.whl"
fi
if (( ! local_mode )); then
    /bin/mkdir -p "$resources/scripts"
    /bin/cp pyproject.toml LICENSE "$resources/"
    /bin/cp scripts/start-mac.command scripts/runtime-tools.zsh "$resources/scripts/"
    /usr/bin/ditto .agents/skills/boss-live-review "$resources/.agents/skills/boss-live-review"
    print -r -- "$build" > "$resources/BUILD_ID"
    for item in boss_dashboard/**/*.py(.N) boss_dashboard/pi_processor.mjs boss_dashboard/web/**/*.(html|js|css|svg|woff|woff2)(.N); do
        /bin/mkdir -p "$resources/${item:h}"
        /bin/cp "$item" "$resources/$item"
    done
fi

cat > "$contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
    <key>CFBundleIdentifier</key><string>local.boss-dashboard.desktop</string>
    <key>CFBundleName</key><string>新天众梦AI主播蒸馏平台</string>
    <key>CFBundleDisplayName</key><string>新天众梦AI主播蒸馏平台</string>
    <key>CFBundleExecutable</key><string>BossDashboard</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleShortVersionString</key><string>$version</string>
    <key>CFBundleVersion</key><string>$version</string>
    <key>BossUpdateBuild</key><string>$number</string>
    <key>CFBundleIconFile</key><string>BossDashboard.icns</string>
    <key>LSMinimumSystemVersion</key><string>13.0</string>
    <key>CFBundleDevelopmentRegion</key><string>zh_CN</string>
    <key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
    <key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST

print "正在编译 Apple Silicon 原生界面…"
iconset="$PWD/dist/BossDashboard-$build.iconset"
/usr/bin/xcrun swift scripts/icon.swift "$iconset"
/usr/bin/iconutil -c icns "$iconset" -o "$resources/BossDashboard.icns"
/usr/bin/xcrun swiftc -parse-as-library -swift-version 5 -target arm64-apple-macos13.0 \
    -module-name BossDashboard -O -whole-module-optimization macos/*.swift -o "$binary"
/usr/bin/xcrun swiftc -swift-version 5 -target arm64-apple-macos13.0 \
    -module-name BodyVision -O scripts/body-vision.swift -o "$vision"
/usr/bin/codesign --force --sign - "$vision"
/usr/bin/touch "$resources/Ready"
/usr/bin/codesign --force --sign - "$app"
if (( local_mode )); then exit 0; fi
python3 - "$app" "$out/BossDashboard-AppleSilicon.zip" <<'PY'
from pathlib import Path
import sys, zipfile
app = Path(sys.argv[1])
with zipfile.ZipFile(sys.argv[2], "w", zipfile.ZIP_DEFLATED) as archive:
    for path in app.rglob("*"):
        if path.is_file():
            archive.write(path, path.relative_to(app.parent))
PY
/bin/ln -s /Applications "$image/Applications"
# 目标 Mac 使用自己的 Codex CLI 和 ChatGPT 登录，磁盘映像仅附配置说明。
/bin/cp MAC.md "$image/启动与复盘.md"
/usr/bin/hdiutil create -srcfolder "$image" -volname "新天众梦AI主播蒸馏平台" -format UDZO "$out/老板看台.dmg"
print -r -- "应用已生成于 $app"
print -r -- "磁盘映像已生成于 $out/老板看台.dmg"
