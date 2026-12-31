import AppKit
import Darwin

@MainActor
enum PhoneService {
    static func prepareRestart() async throws {
        // MCP 与主程序共用可执行文件，只对普通图形应用请求退出。
        let apps = NSRunningApplication.runningApplications(withBundleIdentifier: "ai.new-wave.iphone-use")
            .filter { !$0.isTerminated && $0.activationPolicy == .regular }
        guard let app = apps.first else { return }
        guard apps.count == 1 else {
            throw DashboardFailure("有多个 iPhone Use 正在运行，请手动退出后重试。")
        }
        let locations = ["/Applications/iPhoneUse.app", NSHomeDirectory() + "/Applications/iPhoneUse.app"]
        guard let path = app.bundleURL?.standardizedFileURL.path, locations.contains(path),
              app.executableURL?.standardizedFileURL.path == path + "/Contents/MacOS/iphone-use",
              belongsToCurrentUser(app.processIdentifier) else {
            throw DashboardFailure("无法确认 iPhone Use 的用户或安装位置，请手动退出并从「应用程序」打开。")
        }

        try Task.checkCancellation()
        guard app.terminate() || app.isTerminated else {
            throw DashboardFailure("无法请求 iPhone Use 退出，请手动退出后重试。")
        }
        let clock = ContinuousClock()
        let deadline = clock.now.advanced(by: .seconds(10))
        while !app.isTerminated {
            guard clock.now < deadline else {
                throw DashboardFailure("iPhone Use 仍在运行，请检查退出提示并手动退出后重试。")
            }
            try await Task.sleep(nanoseconds: 200_000_000)
        }
    }

    private static func belongsToCurrentUser(_ pid: pid_t) -> Bool {
        var query: [Int32] = [CTL_KERN, KERN_PROC, KERN_PROC_PID, pid]
        var info = kinfo_proc()
        var size = MemoryLayout<kinfo_proc>.size
        return pid > 0 && sysctl(&query, 4, &info, &size, nil, 0) == 0
            && size == MemoryLayout<kinfo_proc>.size && info.kp_eproc.e_ucred.cr_uid == geteuid()
    }

    static func openCameraSettings() {
        if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Camera") {
            NSWorkspace.shared.open(url)
        }
    }
}
