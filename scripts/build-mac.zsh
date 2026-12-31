#!/bin/zsh
emulate -L zsh
setopt ERR_EXIT NO_UNSET PIPE_FAIL
cd "${0:A:h:h}"

if [[ "$(/usr/bin/uname -s)" != Darwin || "$(/usr/bin/uname -m)" != arm64 ]]; then
    print -u2 "请在 Apple Silicon Mac 上生成应用和磁盘映像。"
    exit 1
fi
if ! /usr/bin/xcrun --find clang >/dev/null 2>&1; then
    print -u2 "需要 Apple 命令行工具，请运行 xcode-select --install 并完成安装。"
    exit 1
fi

version=$(/usr/bin/awk -F'"' '/^version *=/ {print $2; exit}' pyproject.toml)
build=$(/bin/date '+%Y%m%d-%H%M%S')-$$
out="$PWD/dist/mac-$build"
image="$out/安装"
app="$image/老板看台.app"
contents="$app/Contents"
resources="$contents/Resources"
/bin/mkdir -p "$contents/MacOS" "$resources/scripts"

# 只选择运行所需代码与界面文件，不复制工作区、虚拟环境、配置、凭据或用户数据。
/bin/cp pyproject.toml LICENSE "$resources/"
/bin/cp scripts/start-mac.command "$resources/scripts/"
/bin/chmod 755 "$resources/scripts/start-mac.command"
print -r -- "$build" > "$resources/BUILD_ID"
for item in boss_dashboard/**/*.py(.N) boss_dashboard/web/**/*.(html|js|css|svg|woff|woff2)(.N); do
    /bin/mkdir -p "$resources/${item:h}"
    /bin/cp "$item" "$resources/$item"
done

cat > "$contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
    <key>CFBundleIdentifier</key><string>local.boss-dashboard.desktop</string>
    <key>CFBundleName</key><string>老板看台</string>
    <key>CFBundleDisplayName</key><string>老板看台</string>
    <key>CFBundleExecutable</key><string>BossDashboard</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleShortVersionString</key><string>$version</string>
    <key>CFBundleVersion</key><string>$version</string>
    <key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST

# 生成原生入口，资源路径随 .app 位置解析，可从访达拖放到任意本地目录。
/usr/bin/xcrun clang -arch arm64 -Os -x c - -o "$contents/MacOS/BossDashboard" <<'C'
#include <libgen.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <unistd.h>

int main(void) {
    char binary[PATH_MAX], script[PATH_MAX];
    uint32_t size = sizeof binary;
    if (_NSGetExecutablePath(binary, &size) != 0) return 1;
    int length = snprintf(script, sizeof script, "%s/../Resources/scripts/start-mac.command",
                          dirname(binary));
    if (length < 0 || length >= sizeof script) return 1;
    execl("/bin/zsh", "zsh", script, (char *)NULL);
    return 1;
}
C
/usr/bin/codesign --force --sign - "$app"
/bin/ln -s /Applications "$image/Applications"
# 目标 Mac 使用自己的 Codex CLI 和 ChatGPT 登录，磁盘映像仅附配置说明。
/bin/cp MAC.md "$image/启动与复盘.md"
/usr/bin/hdiutil create -srcfolder "$image" -volname "老板看台" -format UDZO "$out/老板看台.dmg"
print -r -- "应用已生成于 $app"
print -r -- "磁盘映像已生成于 $out/老板看台.dmg"
