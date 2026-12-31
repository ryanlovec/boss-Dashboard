import SwiftUI

struct PhoneCodexLink: View {
    let client: DashboardClient
    @Environment(\.dismiss) private var dismiss
    @State private var info = JSON()
    @State private var busy = false
    @State private var failure = ""

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack {
                Label("连接 Codex", systemImage: "link").font(.title3.bold())
                Spacer()
                if busy { ProgressView().controlSize(.small) }
                Button("刷新状态") { Task { await request() } }.disabled(busy)
            }
            if !info.isNull {
                VStack(alignment: .leading, spacing: 12) {
                    HStack {
                        Text("iPhone Use")
                        Spacer()
                        if info["installed"].bool {
                            Button("打开 iPhone Use") { Task { await request("open") } }
                        } else if let url = URL(string: "https://github.com/YueChen-C/iPhone-use/releases") {
                            Link("下载 iPhone Use ↗", destination: url)
                        }
                    }
                    Divider()
                    HStack {
                        Text("Codex CLI")
                        Spacer()
                        Text(info["codex"].bool ? "已安装" : "未检测到")
                            .foregroundColor(info["codex"].bool ? .bossAccent : .bossMuted)
                    }
                    HStack {
                        Text("iphone-use MCP")
                        Spacer()
                        Text(info["registered"].bool ? "已注册" : "未注册")
                            .foregroundColor(info["registered"].bool ? .bossAccent : .bossMuted)
                    }
                }.bossCard(padding: 14).disabled(busy)
            }
            if !failure.isEmpty {
                Label(failure, systemImage: "exclamationmark.triangle").foregroundColor(.red).textSelection(.enabled)
            } else if !info["message"].string.isEmpty {
                Text(info["message"].string).textSelection(.enabled)
            }
            VStack(alignment: .leading, spacing: 6) {
                Text("连接后，当前 Mac 用户的 Codex 将全局注册 iPhone Use 官方 MCP。请新开 Codex 会话使用。")
                Text("Codex 可查看和操作 iPhone Use 中的设备。截图会发给模型，使用前请断开无关设备，解锁和信任由本人完成。")
                Text("断开只会移除 iphone-use 这一项配置。要结束当前连接，请关闭原 Codex 会话或退出 iPhone Use。")
            }.font(.callout).foregroundColor(.bossMuted).lineSpacing(2)
            Divider()
            HStack {
                Spacer()
                Button("关闭") { dismiss() }.keyboardShortcut(.cancelAction)
                if info["registered"].bool {
                    Button("断开连接") { Task { await request("disconnect") } }
                        .disabled(busy || !info["can_disconnect"].bool)
                } else {
                    Button("连接 Codex") { Task { await request("connect") } }
                        .buttonStyle(.borderedProminent).disabled(busy || !info["can_connect"].bool)
                }
            }
        }
        .padding(22).frame(width: 490).fixedSize(horizontal: false, vertical: true)
        .task { await request() }
    }

    @MainActor
    private func request(_ action: String? = nil) async {
        guard !busy else { return }
        busy = true
        failure = ""
        defer { busy = false }
        do {
            if let action {
                info = try await client.post("/api/iphone-link", ["action": action])
            } else {
                info = try await client.get("/api/iphone-link")
            }
        } catch {
            if !Task.isCancelled { failure = error.localizedDescription }
        }
    }
}
