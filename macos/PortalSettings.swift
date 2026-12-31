import SwiftUI

struct PortalSettings: View {
    let client: DashboardClient
    let anchors: [JSON]
    let refresh: () async -> Void
    @State private var selectedID: Int?

    private var selected: JSON? {
        anchors.first { $0["id"].int == selectedID }
            ?? anchors.first { host in
                host["portals"].array.contains { ["opening", "binding"].contains($0["state"].string) }
            } ?? anchors.first
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Label("后台取数", systemImage: "arrow.down.doc").font(.headline)
                Spacer()
                if let host = selected {
                    Picker("主播", selection: Binding(get: { host["id"].int }, set: { selectedID = $0 })) {
                        ForEach(anchors.indices, id: \.self) { index in
                            let item = anchors[index]
                            Text("\(item["name"].string) · #\(item["id"].int)").tag(item["id"].int)
                        }
                    }.frame(maxWidth: 240)
                }
            }
            if let host = selected {
                Text("绑定后，下播时自动获取本场经营表。登录信息只保存在本机专用的 Chrome 浏览器中，停用后仍保留。")
                    .font(.callout).foregroundColor(.bossMuted).fixedSize(horizontal: false, vertical: true)
                let portals = host["portals"].array
                ForEach(portals.indices, id: \.self) { index in
                    let portal = portals[index]
                    Divider()
                    PortalRow(client: client, anchorID: host["id"].int, portal: portal, refresh: refresh)
                        .id("\(host["id"].int)/\(portal["source"].string)")
                }
            } else {
                Text("请先在「主播管理」添加主播，再绑定对应的后台。").foregroundColor(.bossMuted)
            }
        }.bossCard()
        .onAppear { selectedID = selected?["id"].int }
    }
}

private struct PortalRow: View {
    let client: DashboardClient
    let anchorID: Int
    let portal: JSON
    let refresh: () async -> Void
    @State private var draft: String?
    @State private var sending = false
    @State private var failure = ""

    private var enabled: Bool { portal["enabled"].bool }
    private var state: String { portal["state"].string }
    private var match: String { draft ?? portal["match"].string }
    private var status: String {
        switch state {
        case "off": return "未启用"
        case "opening": return "正在打开 Chrome"
        case "binding": return "等待绑定"
        case "ready": return "已就绪"
        case "syncing": return "同步中"
        case "login_required": return "需重新登录"
        case "error": return "异常"
        default: return "状态未知"
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text(portal["label"].string).fontWeight(.medium)
                Text(status).foregroundColor(["error", "login_required"].contains(state) ? .red : .bossMuted)
                Spacer()
                if sending || state == "opening" || state == "syncing" {
                    ProgressView().controlSize(.small)
                }
                Text(enabled ? "自动获取已开启" : "自动获取已关闭")
                    .font(.callout).foregroundColor(enabled ? .bossAccent : .bossMuted)
            }
            if state == "binding" {
                Text("在 Chrome 中登录，打开该主播的历史直播列表或可导出分时明细的页面。保持页面打开，返回这里绑定。")
                    .font(.callout).fixedSize(horizontal: false, vertical: true)
                if portal["source"].string == "douyin" {
                    Text("抖音也可在同一窗口进入罗盘直播明细 · https://compass.jinritemai.com/")
                        .font(.callout).foregroundColor(.bossMuted).textSelection(.enabled)
                        .fixedSize(horizontal: false, vertical: true)
                }
                TextField("匹配文字（可选，多账号时填列表中的账号名）",
                          text: Binding(get: { match }, set: { draft = $0 }))
                    .textFieldStyle(.roundedBorder).accessibilityLabel("列表行匹配文字")
            } else if enabled && !portal["match"].string.isEmpty {
                Text("匹配文字 · \(portal["match"].string)").font(.callout).foregroundColor(.bossMuted)
            }
            let message = portal["message"].string
            if !message.isEmpty && message != failure {
                Text(message).font(.callout).foregroundColor(.bossMuted).textSelection(.enabled)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if !failure.isEmpty {
                Text(failure).foregroundColor(.red).textSelection(.enabled)
                    .fixedSize(horizontal: false, vertical: true)
            }
            HStack {
                if !portal["updated"].string.isEmpty {
                    Text(ReviewFormat.date(portal["updated"].string)).font(.caption).foregroundColor(.bossMuted)
                }
                Spacer()
                if state == "binding" || state == "opening" {
                    Button("取消") { submit("cancel") }.help("关闭登录窗口")
                    if state == "binding" {
                        Button("绑定当前页") { submit("bind") }.buttonStyle(.borderedProminent)
                    }
                } else if state != "syncing" {
                    if enabled { Button("停用自动获取") { submit("disable") } }
                    Button(enabled ? "重新绑定" : "登录") { submit("open") }.help("打开本机专用 Chrome 窗口")
                }
            }
        }
        .disabled(sending)
        .onChange(of: state) { value in
            if value != "binding" {
                draft = nil
                failure = ""
            }
        }
    }

    private func submit(_ action: String) {
        guard !sending else { return }
        sending = true
        failure = ""
        var fields = ["action": action]
        if action == "bind" { fields["match"] = match.trimmingCharacters(in: .whitespacesAndNewlines) }
        Task { @MainActor in
            defer { sending = false }
            do {
                try await client.post("/api/anchors/\(anchorID)/portals/\(portal["source"].string)", fields)
            } catch {
                failure = error.localizedDescription
            }
            await refresh()
        }
    }
}
