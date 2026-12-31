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
    var animated = false
    private var label: String {
        if let state = sessionStates.first(where: { $0.0 == code }) { return state.1 }
        return ["live":"直播中", "local":"仅本地", "offline":"未开播", "paused":"已暂停"][code] ?? "待检测"
    }
    private var ink: Color {
        switch code {
        case "recording", "live": return .bossLive
        case "completed": return .bossGood
        case "processing", "reviewing": return .bossAccent
        case "pending_review", "queued", "error", "interrupted": return .bossWarning
        default: return .bossMuted
        }
    }
    var body: some View {
        HStack(spacing: 6) {
            if animated {
                MonitorSignal(compact: true).frame(width: 20, height: 20)
            } else {
                Circle().fill(ink).frame(width: 6, height: 6)
            }
            Text(label).font(animated ? .headline : .body)
        }.foregroundColor(ink).fixedSize()
    }
}

private struct LivePreview: View {
    let client: DashboardClient
    let host: MonitorRow
    let status: String
    let edit: () -> Void
    let stop: () -> Void
    let focus: (() -> Void)?
    @State private var preview: NSImage?

    private var online: String {
        let count = host.data["online"]
        return count.isNull ? "—" : count.int.formatted()
    }

    private var picture: some View {
        Rectangle().fill(Color.bossCanvas).overlay {
            if let preview {
                Image(nsImage: preview).resizable().scaledToFill()
                    .blur(radius: 24).opacity(0.27)
                Image(nsImage: preview).resizable().scaledToFit()
                    .accessibilityLabel("\(host.data["name"].string) 录制预览")
            } else {
                VStack(spacing: 8) {
                    if focus == nil {
                        MonitorSignal()
                    } else {
                        Image(systemName: "video").font(.largeTitle).foregroundColor(.bossMuted)
                    }
                    Text(status == "recording" ? "等待画面" : "未开启录制")
                        .foregroundColor(.bossMuted)
                }.padding(20)
            }
        }.clipped()
    }

    private var actions: some View {
        HStack(spacing: 12) {
            if status == "recording" {
                Button(action: stop) {
                    Label("停止录制", systemImage: "stop.fill").foregroundColor(.bossLive)
                }
            }
            Button(action: edit) {
                Image(systemName: "slider.horizontal.3").accessibilityLabel("编辑主播")
            }.help("编辑主播")
        }
    }

    var body: some View {
        Group {
            if let focus {
                VStack(spacing: 0) {
                    Button(action: focus) {
                        picture.frame(height: 176)
                            .overlay(alignment: .topTrailing) {
                                Image(systemName: "viewfinder")
                                    .padding(7).background(.black.opacity(0.6), in: Circle()).padding(9)
                            }
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain).help("设为主画面")
                    .accessibilityLabel("将\(host.data["name"].string)设为主画面")
                    VStack(spacing: 10) {
                        HStack {
                            Text(host.data["name"].string).font(.headline).lineLimit(1)
                            Spacer()
                            SignalLabel(code: status)
                        }
                        HStack {
                            Label(online, systemImage: "person.2.fill").monospacedDigit()
                                .foregroundColor(.bossAccent).help("在线人数")
                            Spacer()
                            actions
                        }
                    }.padding(13)
                }
            } else {
                HStack(spacing: 0) {
                    picture
                    VStack(alignment: .leading, spacing: 10) {
                        SignalLabel(code: status, animated: preview != nil)
                        Text(host.data["name"].string).font(.system(size: 28, weight: .bold))
                            .lineLimit(1).minimumScaleFactor(0.75)
                        Spacer()
                        HStack(alignment: .firstTextBaseline, spacing: 10) {
                            Text(online).font(.system(size: 53, weight: .bold, design: .rounded))
                                .foregroundColor(.bossAccent).monospacedDigit()
                                .lineLimit(1).minimumScaleFactor(0.55)
                            Text("在线").font(.headline).foregroundColor(.bossMuted).fixedSize()
                        }
                        Spacer()
                        actions.controlSize(.large)
                    }.padding(30).frame(minWidth: 300, maxWidth: 410, alignment: .leading)
                }
                .frame(height: 310)
            }
        }
        .clipShape(RoundedRectangle(cornerRadius: 13, style: .continuous))
        .bossCard(padding: 0)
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
    @State private var focusedHost: Int?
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
        GeometryReader { viewport in
            ScrollViewReader { scroll in
                ScrollView {
                    VStack(alignment: .leading, spacing: 18) {
                        switch model.page {
                        case .anchors: hostList
                        case .sessions: archive
                        default: overview(height: viewport.size.height)
                        }
                    }
                    .padding(24).frame(maxWidth: .infinity, alignment: .leading)
                }
                .onChange(of: focusedHost) { id in
                    if let id { scroll.scrollTo(id, anchor: .top) }
                }
            }
        }
        .confirmationDialog("停止本场录制并关闭这位主播的自动录制？已录制的部分将进入归档。",
            isPresented: Binding(get: { stopping != nil }, set: { if !$0 { stopping = nil } }),
            titleVisibility: .visible, presenting: stopping) { row in
                Button("停止录制", role: .destructive) { model.update(client, "/api/anchors/\(row.id)/stop", [:]) }
                Button("取消", role: .cancel) {}
            }
    }

    @ViewBuilder private func overview(height: CGFloat) -> some View {
        let firstUse = hosts.isEmpty && model.sessions.isEmpty
        let active = live
        let focused = active.first { $0.id == focusedHost }
            ?? active.first { model.status(of: $0.data) == "recording" }
            ?? active.first
        if let main = focused {
            preview(main).id(main.id)
        } else {
            standby(firstUse: firstUse)
                .frame(height: firstUse ? min(640, max(320, height - 142)) : 234)
                .background(LinearGradient(colors: [.bossSurface, .bossCanvas],
                                           startPoint: .topLeading, endPoint: .bottomTrailing))
                .clipShape(RoundedRectangle(cornerRadius: 13, style: .continuous))
                .bossCard(padding: 0)
        }
        if !firstUse {
            if let issue = hosts.first(where: { !$0.data["error"].string.isEmpty }) {
                Button { model.page = .anchors } label: {
                    Label(issue.data["name"].string + " · " + issue.data["error"].string, systemImage: "exclamationmark.triangle.fill")
                        .foregroundColor(.bossWarning)
                }.buttonStyle(.plain)
            }
            HStack(spacing: 0) {
                summary("全部主播", hosts.count, .anchors)
                Divider()
                summary("直播中", active.count, .anchors, color: .bossLive)
                Divider()
                summary("录制中", model.sessions.filter { $0["status"].string == "recording" }.count,
                        .sessions, "recording", color: .bossLive)
                Divider()
                summary("待复盘", model.sessions.filter { $0["status"].string == "pending_review" }.count,
                        .sessions, "pending_review", color: .bossWarning)
            }.bossCard(padding: 10)
            if let main = focused, active.count > 1 {
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 285, maximum: 425), spacing: 14)],
                          alignment: .leading, spacing: 14) {
                    ForEach(active.filter { $0.id != main.id }) { row in
                        preview(row, focus: { focusedHost = row.id })
                    }
                }
            }
            if !model.sessions.isEmpty {
                section("最近场次", "查看全部", .sessions)
                sessionList(Array(model.sessions.prefix(6)).map(MonitorRow.init))
            }
        }
        environmentBar
    }

    private func preview(_ row: MonitorRow, focus: (() -> Void)? = nil) -> some View {
        LivePreview(client: client, host: row, status: model.status(of: row.data),
                    edit: { model.sheet = .anchor(row.data) }, stop: { stopping = row }, focus: focus)
    }

    private func standby(firstUse: Bool) -> some View {
        let enabled = hosts.filter { $0.data["auto_monitor"].bool && !$0.data["room_url"].string.isEmpty }.count
        let waiting = enabled > 0 ? "等待 \(enabled) 位主播开播" : "暂无监控直播间"
        let title = model.monitoring ? waiting : "监控已暂停"
        return HStack(spacing: 20) {
            VStack(alignment: .leading, spacing: 26) {
                if firstUse {
                    VStack(alignment: .leading, spacing: 3) {
                        Text("接入第一个")
                        Text("直播间").foregroundColor(.bossAccent)
                    }
                    .font(.system(size: 48, weight: .bold))
                    .lineLimit(1).minimumScaleFactor(0.72)
                    .accessibilityElement(children: .combine)
                } else {
                    Text(title).font(.system(size: 28, weight: .bold)).lineLimit(1).minimumScaleFactor(0.8)
                }
                HStack(spacing: 12) {
                    if firstUse {
                        Button { model.sheet = .anchor(nil) } label: {
                            Label("添加主播", systemImage: "plus")
                        }.buttonStyle(.borderedProminent)
                        Button { model.sheet = .video } label: {
                            Label("导入录像", systemImage: "square.and.arrow.down")
                        }
                    } else {
                        Button("管理主播") { model.page = .anchors }
                    }
                }.controlSize(.large)
            }
            .padding(.leading, 24).frame(maxWidth: .infinity, alignment: .leading)
            MonitorSignal(active: firstUse || (model.monitoring && enabled > 0))
        }.padding(22)
    }

    private var environmentBar: some View {
        HStack(spacing: 16) {
            Button { model.page = .settings } label: {
                HStack(spacing: 18) {
                    Text("本机环境").font(.headline)
                    check("FFmpeg", "film", model.health["ffmpeg"].bool && model.health["ffprobe"].bool)
                    check("直播采集", "dot.radiowaves.left.and.right", model.health["streamget"].bool)
                    check("MLX 转写", "waveform", model.health["mlx_whisper"].bool)
                    check("Codex", "terminal", model.health["codex_login"].bool)
                    let deepseek = model.settings["deepseek_enabled"].bool
                    Image(systemName: deepseek ? "cloud" : "desktopcomputer")
                        .foregroundColor(.bossMuted).help(deepseek ? "DeepSeek 预筛已开启" : "本机选取证据")
                    Image(systemName: "chevron.right").foregroundColor(.bossMuted)
                }.contentShape(Rectangle())
            }.buttonStyle(.plain).help("系统设置")
            Spacer()
            Button { model.sheet = .criteria } label: {
                Label("评估标准", systemImage: "hexagon")
            }.buttonStyle(.plain).foregroundColor(.bossAccent)
        }.bossCard(padding: 16)
    }

    @ViewBuilder private func check(_ name: String, _ icon: String, _ ok: Bool) -> some View {
        if ok {
            Image(systemName: icon).foregroundColor(.bossGood)
                .help("\(name) 已就绪").accessibilityLabel("\(name) 已就绪")
        } else {
            Label(name, systemImage: "exclamationmark.triangle.fill").foregroundColor(.bossWarning)
                .help("请在系统设置检查 \(name)")
        }
    }
    private func section(_ title: String, _ action: String, _ page: DashboardPage) -> some View {
        HStack {
            Text(title).font(.title3.weight(.semibold))
            Spacer()
            Button(action) { model.filter = ""; model.page = page }.buttonStyle(.link)
        }
    }
    private func summary(_ name: String, _ count: Int, _ page: DashboardPage, _ key: String = "",
                         color: Color = .bossInk) -> some View {
        Button {
            model.filter = key
            model.page = page
        } label: {
            HStack(spacing: 12) {
                Text(name).foregroundColor(.bossMuted)
                Text(String(count)).font(.system(size: 24, weight: .semibold, design: .rounded)).monospacedDigit()
                    .foregroundColor(count > 0 ? color : .bossMuted)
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
            if !row["error"].string.isEmpty { Text(row["error"].string).foregroundColor(.bossWarning) }
        }.padding(.vertical, 14)
    }
    private func option(_ host: MonitorRow, _ key: String, _ title: String) -> some View {
        Toggle(title, isOn: Binding(get: { host.data[key].bool }, set: { enabled in
            if !enabled && key == "auto_record" && model.status(of: host.data) == "recording" { stopping = host }
            else { model.update(client, "/api/anchors/\(host.id)", [key: enabled]) }
        })).toggleStyle(.switch).controlSize(.small)
    }
}
