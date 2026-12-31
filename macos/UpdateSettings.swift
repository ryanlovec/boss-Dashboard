import SwiftUI

struct UpdateSettings: View {
    let client: DashboardClient
    let info: JSON
    let refresh: () async -> Void
    @State private var sending = false
    @State private var failure = ""

    private var stage: String { info["stage"].string }
    private var supported: Bool { info["supported"].bool && stage != "unsupported" }
    private var busy: Bool {
        sending || !["off", "idle", "current", "available", "error"].contains(stage)
    }
    private var status: String {
        if !failure.isEmpty { return failure }
        if !info["message"].string.isEmpty { return info["message"].string }
        if !supported { return "请使用打包的 macOS 应用进行升级。" }
        switch stage {
        case "off": return "自动升级已关闭，仍可手动检查和安装。"
        case "checking": return "正在检查更新…"
        case "current": return "已是最新版本"
        case "available": return "发现新版本"
        case "planning": return "Codex 正在准备升级…"
        case "downloading": return "正在下载更新…"
        case "verifying": return "正在校验更新…"
        case "preparing": return "正在准备安装…"
        case "waiting": return "等待录制和复盘结束后重启"
        case "installing": return "正在安装更新…"
        case "error": return "更新失败，请重新检查。"
        default: return "等待检查更新"
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Label("应用更新", systemImage: "arrow.triangle.2.circlepath").font(.headline)
            HStack {
                Text("Codex 自动升级")
                Spacer()
                Toggle("Codex 自动升级", isOn: Binding(
                    get: { info["enabled"].bool },
                    set: { send($0 ? "enable" : "disable") }
                )).labelsHidden().toggleStyle(.switch).disabled(!supported || busy)
            }
            if supported {
                Text("开启后每 30 分钟检查一次 GitHub。仅在发现新版本且校验通过后调用一次 Codex，消耗少量额度。录制或复盘期间会推迟重启。")
                    .font(.callout).foregroundColor(.bossMuted).lineSpacing(2)
            }
            Divider()
            VStack(alignment: .leading, spacing: 5) {
                if !info["current"].string.isEmpty { Text("当前版本　\(info["current"].string)") }
                if !info["latest"].string.isEmpty && info["latest"].string != info["current"].string {
                    Text("最新版本　\(info["latest"].string)").foregroundColor(.bossAccent)
                }
                if !info["checked"].string.isEmpty {
                    Text("上次检查　\(ReviewFormat.date(info["checked"].string))")
                }
            }.monospacedDigit().font(.callout).foregroundColor(.bossMuted)
            Text(status).foregroundColor(stage == "error" || !failure.isEmpty ? .red : .bossInk)
                .textSelection(.enabled)
            if stage == "downloading" {
                HStack {
                    ProgressView(value: info["progress"].double, total: 100).accessibilityLabel("下载更新")
                    Text("\(info["progress"].int)%").monospacedDigit().font(.callout)
                }
            }
            if supported {
                HStack {
                    Button("立即检查") { send("check") }
                    if stage == "available" {
                        Button("安装更新") { send("install") }.buttonStyle(.borderedProminent)
                    }
                    if sending { ProgressView().controlSize(.small) }
                }.disabled(busy)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .fixedSize(horizontal: false, vertical: true)
        .bossCard()
        .onChange(of: stage) { _ in failure = "" }
    }

    private func send(_ action: String) {
        guard supported, !busy else { return }
        sending = true
        failure = ""
        Task { @MainActor in
            defer { sending = false }
            do {
                try await client.post("/api/update", ["action": action])
                await refresh()
            } catch { failure = error.localizedDescription }
        }
    }
}
