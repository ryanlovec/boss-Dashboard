import AppKit
import SwiftUI

private let sessionStates = [
    ("recording","录制中"), ("queued","归档排队"), ("processing","处理中"),
    ("pending_review","待复盘"), ("reviewing","复盘中"), ("completed","已归档"),
    ("error","异常"), ("interrupted","已中断")
]

private struct MonitorRow: Identifiable {
    let data: JSON
    var id: Int { data["id"].int }
    init(_ row: JSON) { data = row }
}

private struct SignalLabel: View {
    let code: String
    private var label: String {
        if let state = sessionStates.first(where: { $0.0 == code }) { return state.1 }
        return ["live":"直播中", "local":"仅本地", "offline":"未开播", "paused":"已暂停"][code] ?? "待检测"
    }
    private var ink: Color {
        switch code {
        case "recording", "error": return Color(red: 0.77, green: 0.16, blue: 0.23)
        case "live", "completed": return .bossAccent
        case "processing", "reviewing": return .indigo
        case "pending_review", "queued": return Color(red: 0.62, green: 0.34, blue: 0.03)
        default: return .bossMuted
        }
    }
    var body: some View {
        HStack(spacing: 6) {
            Circle().fill(ink).frame(width: 6, height: 6)
            Text(label).font(.callout.weight(.medium))
        }.foregroundColor(ink).fixedSize()
    }
}

private struct LivePreview: View {
    let client: DashboardClient
    let host: MonitorRow
    let status: String
    let edit: () -> Void
    let stop: () -> Void
    @State private var preview: NSImage?
    var body: some View {
        VStack(spacing: 10) {
            ZStack {
                Color.bossCanvas
                if let preview {
                    Image(nsImage: preview).resizable().scaledToFit()
                } else {
                    Label(status == "recording" ? "正在获取画面" : "未开启录制", systemImage: "video")
                        .foregroundColor(.bossMuted)
                }
            }
            .frame(height: 188)
            .frame(maxWidth: .infinity)
            .clipShape(RoundedRectangle(cornerRadius: 9))
            HStack {
                Text(host.data["name"].string).fontWeight(.semibold).lineLimit(1)
                Spacer()
                SignalLabel(code: status)
                Button(action: edit) { Image(systemName: "slider.horizontal.3") }.help("编辑主播")
            }
            HStack {
                let online = host.data["online"]
                Text(online.isNull ? "暂无在线人数" : "\(online.int) 人在线").foregroundColor(.bossMuted)
                Spacer()
                if status == "recording" {
                    Button("停止录制", action: stop).controlSize(.small)
                }
            }
        }
        .bossCard(padding: 11)
        .task(id: status) {
            preview = nil
            guard status == "recording" else { return }
            while !Task.isCancelled {
                let path = "/api/anchors/\(host.id)/preview"
                do {
                    let bytes = try await client.data(path)
                    if !Task.isCancelled { preview = NSImage(data: bytes) }
                } catch { if !Task.isCancelled { preview = nil } }
                do { try await Task.sleep(nanoseconds: 8_000_000_000) } catch { break }
            }
        }
    }
}

@MainActor
struct MonitorWorkspace: View {
    @ObservedObject var model: Workspace
    let client: DashboardClient
    @State private var search = ""
    @State private var stopping: MonitorRow?
    @State private var previewDimension = 0
    private var hosts: [MonitorRow] { model.anchors.map(MonitorRow.init) }
    private var live: [MonitorRow] { hosts.filter { ["recording", "live"].contains(model.status(of: $0.data)) } }
    private var names: [Int: String] { Dictionary(uniqueKeysWithValues: hosts.map { ($0.id, $0.data["name"].string) }) }
    private var sessionRows: [MonitorRow] {
        let lookup = names
        return model.sessions.filter { row in
            let name = lookup[row["anchor_id"].int] ?? ""
            return (model.filter.isEmpty || row["status"].string == model.filter)
                && (search.isEmpty || name.localizedCaseInsensitiveContains(search) || date(row).contains(search))
        }.map(MonitorRow.init)
    }
    private var visibleHosts: [MonitorRow] {
        hosts.filter { host in
            search.isEmpty || ["name","team","room_url"].contains { host.data[$0].string.localizedCaseInsensitiveContains(search) }
        }
    }
    private static let sourceDate: ISO8601DateFormatter = {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return f
    }()
    private func date(_ row: JSON) -> String {
        let raw = row["started_at"].string
        guard let d = Self.sourceDate.date(from: raw) else { return raw }
        return d.formatted(.dateTime.year().month(.twoDigits).day().hour().minute())
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 22) {
                switch model.page {
                case .anchors: hostList
                case .sessions: archive
                default: overview
                }
            }
            .padding(24).frame(maxWidth: .infinity, alignment: .leading)
        }
        .confirmationDialog("停止本场录制并关闭这位主播的自动录制？已录制的部分将进入归档。",
            isPresented: Binding(get: { stopping != nil }, set: { if !$0 { stopping = nil } }),
            titleVisibility: .visible, presenting: stopping) { row in
                Button("停止录制", role: .destructive) { model.update(client, "/api/anchors/\(row.id)/stop", [:]) }
                Button("取消", role: .cancel) {}
            }
    }

    @ViewBuilder private var overview: some View {
        if hosts.isEmpty && model.sessions.isEmpty {
            HStack(spacing: 12) {
                VStack(alignment: .leading, spacing: 16) {
                    Label("直播监控与复盘", systemImage: "waveform").foregroundColor(.bossAccent)
                    Text("接入第一个直播间").font(.system(size: 28, weight: .bold))
                    Text("开播后自动录制，下播后转写并复盘。\n也可以从一段本地录像开始。")
                        .foregroundColor(.bossMuted).lineSpacing(5)
                    HStack {
                        Button("添加主播") { model.sheet = .anchor(nil) }.buttonStyle(.borderedProminent)
                        Button("导入录像") { model.sheet = .video }
                    }.controlSize(.large)
                }.padding(.leading, 12)
                Spacer()
                VStack(spacing: 9) {
                    TeamRadarChart(axes: model.settings["dimensions"].array, baseline: [], selected: $previewDimension)
                        .frame(width: 350, height: 245)
                    Button("设置六维评估标准") { model.sheet = .criteria }.buttonStyle(.link)
                }
            }.frame(maxWidth: .infinity).bossCard(padding: 24)
        } else {
            HStack(spacing: 0) {
                summary("全部主播", hosts.count, .anchors)
                Divider()
                summary("直播中", live.count, .anchors)
                Divider()
                summary("录制中", model.sessions.filter { $0["status"].string == "recording" }.count, .sessions, "recording")
                Divider()
                summary("待复盘", model.sessions.filter { $0["status"].string == "pending_review" }.count, .sessions, "pending_review")
            }.bossCard(padding: 12)
            if let issue = hosts.first(where: { !$0.data["error"].string.isEmpty }) {
                Button { model.page = .anchors } label: {
                    Label(issue.data["name"].string + " · " + issue.data["error"].string, systemImage: "exclamationmark.triangle")
                        .foregroundColor(.red)
                }.buttonStyle(.plain)
            }
            section("实时看台", "管理主播", .anchors)
            if live.isEmpty {
                HStack(spacing: 15) {
                    Image(systemName: "dot.radiowaves.left.and.right").font(.title2).foregroundColor(.bossAccent)
                    let enabled = hosts.filter { $0.data["auto_monitor"].bool }.count
                    Text(!model.monitoring ? "监控已暂停" : enabled > 0 ? "正在等待 \(enabled) 位主播开播" : "还没有启用监控的直播间")
                    Spacer()
                    Button("管理主播") { model.page = .anchors }
                }.bossCard()
            } else {
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 225, maximum: 390), spacing: 14)], alignment: .leading, spacing: 14) {
                    ForEach(live) { row in
                        LivePreview(client: client, host: row, status: model.status(of: row.data),
                                    edit: { model.sheet = .anchor(row.data) }, stop: { stopping = row })
                    }
                }
            }
            section("最近场次", "查看全部", .sessions)
            sessionList(Array(model.sessions.prefix(6)).map(MonitorRow.init))
        }
        section("本机环境", "系统设置", .settings)
        HStack(spacing: 22) {
            check("FFmpeg", model.health["ffmpeg"].bool && model.health["ffprobe"].bool)
            check("直播采集", model.health["streamget"].bool)
            check("MLX 转写", model.health["mlx_whisper"].bool)
            check("Codex", model.health["codex_login"].bool)
            Spacer()
            Text(model.settings["deepseek_enabled"].bool ? "DeepSeek 预筛已开启" : "本机选取证据")
                .foregroundColor(.bossMuted)
        }.bossCard()
    }

    private func check(_ name: String, _ ok: Bool) -> some View {
        Label(name, systemImage: ok ? "checkmark.circle.fill" : "exclamationmark.circle")
            .foregroundColor(ok ? .bossAccent : .bossMuted)
            .help(ok ? "已就绪" : "请在系统设置检查 \(name)")
    }
    private func section(_ title: String, _ action: String, _ page: DashboardPage) -> some View {
        HStack {
            Text(title).font(.title3.weight(.semibold))
            Spacer()
            Button(action) { model.filter = ""; model.page = page }.buttonStyle(.link)
        }
    }
    private func summary(_ name: String, _ count: Int, _ page: DashboardPage, _ key: String = "") -> some View {
        Button {
            model.filter = key
            model.page = page
        } label: {
            HStack(spacing: 12) {
                Text(name).foregroundColor(.bossMuted)
                Text(String(count)).font(.system(size: 24, weight: .semibold, design: .rounded)).monospacedDigit()
            }.frame(maxWidth: .infinity).padding(.vertical, 6).contentShape(Rectangle())
        }.buttonStyle(.plain)
    }

    @ViewBuilder private var archive: some View {
        HStack {
            TextField("搜索主播或日期", text: $search).frame(maxWidth: 300)
            Picker("状态", selection: $model.filter) {
                Text("全部状态").tag("")
                ForEach(sessionStates, id: \.0) { item in Text(item.1).tag(item.0) }
            }.frame(width: 175)
            Spacer()
            Text("共 \(sessionRows.count) 场").foregroundColor(.bossMuted)
        }.controlSize(.large)
        sessionList(sessionRows)
    }

    private func sessionList(_ rows: [MonitorRow]) -> some View {
        let lookup = names
        return LazyVStack(alignment: .leading, spacing: 0) {
            if rows.isEmpty {
                Text("暂无符合条件的场次").frame(maxWidth: .infinity).padding(24).foregroundColor(.bossMuted)
            }
            ForEach(rows) { row in
                let data = row.data
                Button { model.openReview(row.id) } label: {
                    HStack(spacing: 14) {
                        Text(lookup[data["anchor_id"].int] ?? "未关联主播").fontWeight(.medium)
                            .lineLimit(1).frame(maxWidth: .infinity, alignment: .leading)
                        Text(date(data)).foregroundColor(.bossMuted).frame(width: 164, alignment: .leading)
                        let duration = data["summary"]["duration"]
                        Text(duration.isNull ? "—" : ReviewFormat.clock(duration.double))
                            .monospacedDigit().frame(width: 80)
                        HStack(spacing: 12) {
                            flag(data, "has_video", "video", "录像")
                            flag(data, "has_transcript", "text.alignleft", "文字稿")
                            flag(data, "has_report", "hexagon", "复盘报告")
                        }.frame(width: 102)
                        SignalLabel(code: data["status"].string).frame(width: 82, alignment: .leading)
                        Image(systemName: "chevron.right").foregroundColor(.bossMuted)
                    }.frame(height: 49).contentShape(Rectangle())
                }.buttonStyle(.plain)
                if row.id != rows.last?.id { Divider() }
            }
        }.padding(.horizontal, 16).bossCard(padding: 4)
    }
    private func flag(_ data: JSON, _ key: String, _ icon: String, _ name: String) -> some View {
        Image(systemName: icon).foregroundColor(data[key].bool ? .bossAccent : .bossLine)
            .help(data[key].bool ? "已有\(name)" : "暂无\(name)")
    }

    @ViewBuilder private var hostList: some View {
        HStack {
            TextField("搜索主播、团队或房间号", text: $search).frame(maxWidth: 320).controlSize(.large)
            Spacer()
            Text("共 \(visibleHosts.count) 位主播").foregroundColor(.bossMuted)
        }
        LazyVStack(alignment: .leading, spacing: 0) {
            if visibleHosts.isEmpty {
                Text("暂无匹配的主播").frame(maxWidth: .infinity).padding(32).foregroundColor(.bossMuted)
            }
            ForEach(visibleHosts) { host in
                hostRow(host)
                if host.id != visibleHosts.last?.id { Divider() }
            }
        }.padding(.horizontal, 16).bossCard(padding: 4)
    }
    private func hostRow(_ host: MonitorRow) -> some View {
        let row = host.data
        let local = row["room_url"].string.isEmpty
        let code = model.status(of: row)
        let room = row["room_url"].string.split(separator: "/").last.map(String.init) ?? "仅本地"
        return VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 16) {
                VStack(alignment: .leading, spacing: 4) {
                    Text(row["name"].string).font(.headline)
                    Text([row["team"].string, room].filter { !$0.isEmpty }.joined(separator: " · "))
                        .font(.callout).foregroundColor(.bossMuted)
                }.lineLimit(1).frame(maxWidth: .infinity, alignment: .leading)
                SignalLabel(code: code).frame(width: 78, alignment: .leading)
                Text(row["online"].isNull ? "—" : "\(row["online"].int) 在线").frame(width: 78)
                option(host, "auto_monitor", "监控").disabled(local)
                option(host, "auto_record", "录制").disabled(local)
                option(host, "auto_transcribe", "转写")
                Button("编辑") { model.sheet = .anchor(row) }
            }
            if !row["error"].string.isEmpty { Text(row["error"].string).foregroundColor(.red) }
        }.padding(.vertical, 14)
    }
    private func option(_ host: MonitorRow, _ key: String, _ title: String) -> some View {
        Toggle(title, isOn: Binding(get: { host.data[key].bool }, set: { enabled in
            if !enabled && key == "auto_record" && model.status(of: host.data) == "recording" { stopping = host }
            else { model.update(client, "/api/anchors/\(host.id)", [key: enabled]) }
        })).toggleStyle(.switch).controlSize(.small)
    }
}
