import AppKit
import SwiftUI

/// 管理本次窗口启动的子进程。看台可在窗口关闭后继续录制，退出应用时才收尾。
@MainActor
final class LocalService: ObservableObject {
    @Published private(set) var client: DashboardClient?
    @Published private(set) var message = "正在启动本机服务…"
    @Published private(set) var installNeeded = false
    @Published private(set) var failed = false
    @Published private(set) var stopping = false
    private var child: Process?
    private var control: Pipe?
    private var failureReason: String?
    private(set) var root = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("老板看台")
    init() {
        let args = CommandLine.arguments
        if let i = args.firstIndex(of: "--data"), args.indices.contains(i + 1) {
            root = URL(fileURLWithPath: args[i + 1], isDirectory: true)
        }
    }

    func start(install: Bool = false) {
        guard child == nil, !stopping else { return }
        failed = false
        failureReason = nil
        installNeeded = false
        message = install ? "正在安装本机依赖，首次下载需要一些时间…" : "正在启动本机服务…"
        let bundle = Bundle.main
        // 开发版位于仓库 dist 下。独立分发版只从已签名的资源目录加载启动脚本。
        let codeRoot = bundle.url(forResource: "BUILD_ID", withExtension: nil) != nil
            ? bundle.resourceURL! : bundle.bundleURL.deletingLastPathComponent().deletingLastPathComponent()
        let script = codeRoot.appendingPathComponent("scripts/start-mac.command")
        guard FileManager.default.fileExists(atPath: script.path) else {
            failed = true
            message = "未找到启动脚本。源码版请留在仓库 dist 目录，如需移到「应用程序」，请使用打包版。"
            return
        }
        let p = Process(), input = Pipe(), output = Pipe()
        var env = ProcessInfo.processInfo.environment
        env.removeValue(forKey: "BOSS_DESKTOP_BUNDLE")
        env.removeValue(forKey: "BOSS_DESKTOP_PID")
        if bundle.url(forResource: "BUILD_ID", withExtension: nil) != nil {
            env["BOSS_DESKTOP_BUNDLE"] = bundle.bundleURL.path
            env["BOSS_DESKTOP_PID"] = String(ProcessInfo.processInfo.processIdentifier)
        }
        p.environment = env
        p.executableURL = URL(fileURLWithPath: "/bin/zsh")
        p.arguments = [script.path, "--service", root.path, install ? "install" : "start"]
        p.currentDirectoryURL = codeRoot
        p.standardInput = input
        p.standardOutput = output
        do {
            try p.run()
        } catch {
            failed = true
            message = "无法启动本机服务。\(error.localizedDescription)"
            return
        }
        child = p
        control = input
        let handle = output.fileHandleForReading
        DispatchQueue.global(qos: .utility).async { [weak self] in
            var pending = Data()
            while true {
                let data = handle.availableData
                if data.isEmpty { break }
                pending.append(data)
                while let end = pending.firstIndex(of: 10) {
                    let line = String(decoding: pending[..<end], as: UTF8.self)
                    pending.removeSubrange(...end)
                    DispatchQueue.main.async { [weak self] in self?.receive(line) }
                }
            }
            p.waitUntilExit()
            let status = p.terminationStatus
            DispatchQueue.main.async { [weak self] in self?.ended(status) }
        }
    }

    private func receive(_ line: String) {
        guard !stopping else { return }
        if line.hasPrefix("BOSS_READY "), let url = URL(string: String(line.dropFirst("BOSS_READY ".count))),
           url.scheme == "http", url.host == "127.0.0.1", url.port != nil {
            let connected = DashboardClient(base: url)
            client = connected
            confirmUpdate(connected)
        } else if line == "BOSS_UPDATE_RESTART" && client != nil {
            NSApp.terminate(nil)
        } else if line.hasPrefix("BOSS_ERROR ") {
            failureReason = String(line.dropFirst("BOSS_ERROR ".count))
        }
    }

    private func confirmUpdate(_ connected: DashboardClient) {
        let args = CommandLine.arguments
        guard let i = args.firstIndex(of: "--update-ready"), args.indices.contains(i + 1),
              let build = Bundle.main.infoDictionary?["BossUpdateBuild"] as? String else { return }
        let marker = URL(fileURLWithPath: args[i + 1]).standardizedFileURL
        guard marker.deletingLastPathComponent().resolvingSymlinksInPath().path == root.resolvingSymlinksInPath().path,
              marker.lastPathComponent.range(of: #"^\.update-ready-[a-f0-9]{32}$"#, options: .regularExpression) != nil
              else { return }
        Task {
            guard let status = try? await connected.get("/api/state"), status["update"]["supported"].bool,
                  status["update"]["current"].string.hasSuffix("构建 " + build), !stopping else { return }
            try? Data(build.utf8).write(to: marker, options: .atomic)
        }
    }

    private func ended(_ status: Int32) {
        child = nil
        control = nil
        client = nil
        if stopping {
            NSApp.terminate(nil)
            return
        }
        installNeeded = status == 78
        failed = !installNeeded
        message = installNeeded
            ? "首次使用或版本更新需要联网安装 Python、直播采集和转写依赖。依赖将保存在独立环境中。"
            : failureReason ?? "本机服务已停止。请检查 Python、FFmpeg、Node 与网络，或从终端启动查看具体错误。"
    }

    func stop() -> NSApplication.TerminateReply {
        guard let process = child, process.isRunning else { return .terminateNow }
        if !stopping {
            stopping = true
            message = "正在结束录制并保存进度…"
            try? control?.fileHandleForWriting.close()
        }
        // 从信号或升级回调发起退出时，避免 AppKit 的嵌套事件循环阻塞主队列。
        // 先让服务完成收尾，再由 ended 重新请求退出，此时 child 已为空。
        return .terminateCancel
    }
}

@MainActor
private struct LaunchView: View {
    @ObservedObject var service: LocalService
    @ObservedObject var model: Workspace
    var body: some View {
        Group {
            if let client = service.client, !service.stopping {
                DashboardShell(model: model, client: client)
                    .task { await model.observe(client) }
            } else {
                VStack(spacing: 18) {
                    BrandMark().frame(width: 72, height: 72)
                    Text("老板看台").font(.system(size: 26, weight: .semibold))
                    Text(service.message).frame(maxWidth: 420).foregroundColor(.bossMuted)
                        .multilineTextAlignment(.center).textSelection(.enabled)
                    if service.installNeeded {
                        Button("安装并启动") { service.start(install: true) }.buttonStyle(.borderedProminent)
                    } else if service.failed {
                        Button("重新启动") { service.start() }.buttonStyle(.borderedProminent)
                    } else { ProgressView().controlSize(.small) }
                }.frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .tint(.bossAccent).foregroundColor(.bossInk).background(Color.bossCanvas)
        .preferredColorScheme(.light).environment(\.locale, Locale(identifier: "zh_CN"))
    }
}

@main
@MainActor
final class BossApplication: NSObject, NSApplicationDelegate, NSWindowDelegate {
    private let service = LocalService()
    private let model = Workspace()
    private var window: NSWindow!
    private var termination: DispatchSourceSignal?

    static func main() {
        let app = NSApplication.shared
        let delegate = BossApplication()
        app.delegate = delegate
        app.setActivationPolicy(.regular)
        withExtendedLifetime(delegate) { app.run() }
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        signal(SIGTERM, SIG_IGN)
        let source = DispatchSource.makeSignalSource(signal: SIGTERM, queue: .main)
        source.setEventHandler { NSApp.terminate(nil) }
        termination = source
        source.resume()
        NSApp.appearance = NSAppearance(named: .aqua)
        NSApp.mainMenu = makeMenu()
        let controller = NSHostingController(rootView: LaunchView(service: service, model: model))
        controller.sizingOptions = []
        let win = NSWindow(contentViewController: controller)
        win.styleMask = [.titled, .closable, .miniaturizable, .resizable]
        win.title = "老板看台"
        win.backgroundColor = NSColor(Color.bossCanvas)
        win.isReleasedWhenClosed = false
        win.delegate = self
        win.contentMinSize = NSSize(width: 1010, height: 620)
        let available = NSScreen.main?.visibleFrame.size ?? NSSize(width: 1440, height: 900)
        win.setContentSize(NSSize(width: min(1460, available.width - 44), height: min(920, available.height - 82)))
        win.center()
        win.setFrameAutosaveName("BossDashboardWindow")
        window = win
        showWindow()
        service.start()
    }

    @objc private func showWindow() {
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }
    func windowShouldClose(_ sender: NSWindow) -> Bool {
        sender.orderOut(nil)
        return false
    }
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if !flag { showWindow() }
        return true
    }
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        service.stop()
    }

    @objc private func preferences() { showWindow(); model.page = .settings }
    @objc private func addHost() { showWindow(); model.sheet = .anchor(nil) }
    @objc private func importRecording() { showWindow(); model.sheet = .video }
    @objc private func revealFolder() { NSWorkspace.shared.open(service.root) }
    @objc private func pasteboardUndo(_ sender: Any?) { window.firstResponder?.undoManager?.undo() }
    @objc private func pasteboardRedo(_ sender: Any?) { window.firstResponder?.undoManager?.redo() }

    private func makeMenu() -> NSMenu {
        let bar = NSMenu()
        func menu(_ title: String) -> NSMenu {
            let m = NSMenu(title: title)
            let item = NSMenuItem()
            bar.addItem(item)
            item.submenu = m
            return m
        }
        let app = menu("老板看台")
        app.addItem(withTitle: "关于老板看台", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        app.addItem(withTitle: "设置…", action: #selector(preferences), keyEquivalent: ",")
        app.addItem(.separator())
        app.addItem(withTitle: "隐藏老板看台", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        app.addItem(withTitle: "退出老板看台", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let file = menu("文件")
        file.addItem(withTitle: "添加主播…", action: #selector(addHost), keyEquivalent: "n")
        file.addItem(withTitle: "导入录像…", action: #selector(importRecording), keyEquivalent: "o")
        file.addItem(withTitle: "打开档案目录", action: #selector(revealFolder), keyEquivalent: "")
        let edit = menu("编辑")
        edit.addItem(withTitle: "撤销", action: #selector(pasteboardUndo(_:)), keyEquivalent: "z")
        edit.addItem(withTitle: "重做", action: #selector(pasteboardRedo(_:)), keyEquivalent: "Z")
        edit.addItem(.separator())
        for (title, action, key) in [("剪切","cut:","x"),("复制","copy:","c"),("粘贴","paste:","v"),("全选","selectAll:","a")] {
            edit.addItem(withTitle: title, action: NSSelectorFromString(action), keyEquivalent: key)
        }
        let windows = menu("窗口")
        windows.addItem(withTitle: "显示看台", action: #selector(showWindow), keyEquivalent: "1")
        windows.addItem(withTitle: "最小化", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        windows.addItem(withTitle: "关闭窗口并保持监控", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        NSApp.windowsMenu = windows
        return bar
    }
}
