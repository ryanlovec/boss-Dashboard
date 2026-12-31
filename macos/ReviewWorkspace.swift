import SwiftUI
import AVKit

struct ReviewWorkspace: View {
    let client: DashboardClient
    let sessions: [JSON]
    let anchors: [JSON]
    @Binding var selectedID: Int?
    @Binding var jumpTime: Double?
    let settings: JSON
    let health: JSON
    let refresh: () async -> Void
    let editCriteria: () -> Void
    let importVideo: () -> Void
    @State private var placeholderAxis = 0

    init(client: DashboardClient, sessions: [JSON], anchors: [JSON], selectedID: Binding<Int?>,
         jumpTime: Binding<Double?>, settings: JSON, health: JSON, refresh: @escaping () async -> Void,
         editCriteria: @escaping () -> Void, importVideo: @escaping () -> Void) {
        self.client = client
        self.sessions = sessions
        self.anchors = anchors
        _selectedID = selectedID
        _jumpTime = jumpTime
        self.settings = settings
        self.health = health
        self.refresh = refresh
        self.editCriteria = editCriteria
        self.importVideo = importVideo
    }

    var body: some View {
        Group {
            if let row = sessions.first(where: { $0["id"].int == selectedID }) ?? sessions.first {
                ReviewSessionPage(context: self, session: row).id(row["id"].int)
            } else {
                VStack(spacing: 16) {
                    TeamRadarChart(axes: settings["dimensions"].array, baseline: [], selected: $placeholderAxis)
                        .frame(width: 380, height: 270)
                    if settings["dimensions"].array.indices.contains(placeholderAxis) {
                        Text(settings["dimensions"].array[placeholderAxis]["description"].string)
                            .foregroundColor(.bossMuted).frame(maxWidth: 460)
                    }
                    Text("还没有复盘场次").font(.title3.bold())
                    Text("录制或导入一场直播后，就能对照录像查看话术、经营数据和六维评估。")
                        .foregroundColor(.bossMuted)
                    HStack {
                        Button("编辑六维标准", action: editCriteria)
                        Button("导入录像", action: importVideo).buttonStyle(.borderedProminent)
                    }
                }.frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .padding(.horizontal, 22)
        .padding(.vertical, 16)
        .background(Color.bossCanvas)
    }
}

@MainActor
private struct ReviewSessionPage: View {
    let context: ReviewWorkspace
    let session: JSON
    @StateObject private var store: ReviewStore

    init(context: ReviewWorkspace, session: JSON) {
        self.context = context
        self.session = session
        _store = StateObject(wrappedValue: ReviewStore(client: context.client, id: session["id"].int,
                                                       refresh: context.refresh))
    }

    private var phase: String { session["status"].string }
    private var busy: Bool { ["queued", "processing", "recording", "reviewing"].contains(phase) }
    private var version: [String] {
        [phase, session["report_updated"].string, session["has_video"].string,
         session["has_transcript"].string, String(store.revision)]
    }

    private var statusLabel: String {
        switch phase {
        case "queued": return "排队中"
        case "processing": return "处理中"
        case "recording": return "录制中"
        case "reviewing":
            let total = session["review_total"].int
            return total > 1 ? "复盘 \(session["review_batch"].int)/\(total)" : "复盘中"
        case "pending_review": return session["manual_review"].bool ? "已提交" : "待复盘"
        case "completed": return "已归档"
        case "interrupted": return "已中断"
        case "error": return "异常"
        default: return "未知状态"
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            controls
            notices
            if let archive = store.archive {
                ScrollView {
                    Group {
                        switch store.tab {
                        case "录像与话术":
                            ReviewEvidence(store: store, archive: archive, busy: busy)
                                .task(id: store.generation) { await store.readAnalysis() }
                        case "经营分析":
                            let anchor = context.anchors.first { $0["id"].int == session["anchor_id"].int }
                            ReviewCommerce(data: archive.report["commerce"], session: session,
                                           portals: anchor?["portals"].array ?? [], busy: busy || store.working,
                                           resync: { Task { await store.syncCommerce() } }, seek: store.showEvidence)
                        case "复盘报告":
                            ReviewReport(archive: archive, busy: busy, seek: store.showEvidence)
                        default:
                            ReviewOverview(store: store, archive: archive, settings: context.settings,
                                           phase: phase, busy: busy, editCriteria: context.editCriteria,
                                           openSession: select)
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .topLeading)
                    .padding(.bottom, 18)
                }.id(store.tab)
            } else if store.loadError.isEmpty {
                ProgressView("正在读取本场档案…").frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                Spacer(minLength: 0)
            }
        }
        .onAppear { if context.selectedID == nil { context.selectedID = store.id } }
        .task(id: version) {
            await store.load()
            if !Task.isCancelled { consumeJump() }
        }
        .onChange(of: context.jumpTime) { _ in consumeJump() }
        .onChange(of: store.tab) { tab in
            if tab != "录像与话术" { store.playback.player?.pause() }
        }
        .onDisappear { store.playback.stop() }
        .sheet(item: $store.dialog, onDismiss: { store.actionError = "" }) { dialog in
            ReviewActionSheet(store: store, dialog: dialog, settings: context.settings)
        }
    }

    private func consumeJump() {
        guard let time = context.jumpTime, store.archive != nil else { return }
        store.showEvidence(time)
        context.jumpTime = nil
    }

    private func select(_ id: Int) {
        context.jumpTime = nil
        context.selectedID = id
    }

    private func title(_ row: JSON) -> String {
        let anchor = context.anchors.first { $0["id"].int == row["anchor_id"].int }
        return "\(anchor?["name"].string ?? "主播")  ·  \(ReviewFormat.date(row["started_at"].string))  ·  #\(row["id"].int)"
    }

    private var controls: some View {
        HStack(spacing: 10) {
            Menu {
                ForEach(context.sessions.indices, id: \.self) { i in
                    let row = context.sessions[i]
                    Button { select(row["id"].int) } label: {
                        if row["id"].int == store.id { Label(title(row), systemImage: "checkmark") }
                        else { Text(title(row)) }
                    }
                }
            } label: {
                Text(title(session)).lineLimit(1).truncationMode(.middle)
            }
            .frame(minWidth: 145, maxWidth: 290)
            .help(title(session))
            .disabled(store.working)
            Text(statusLabel).font(.caption.bold())
                .foregroundColor(phase == "error" ? .orange : .bossAccent)
                .fixedSize()
            Spacer(minLength: 0)
            Picker("复盘视图", selection: $store.tab) {
                ForEach(["六维复盘", "录像与话术", "经营分析", "复盘报告"], id: \.self) { Text($0).tag($0) }
            }
            .pickerStyle(.segmented).labelsHidden().frame(width: 334)
            Spacer(minLength: 0)
            if store.working {
                ProgressView().controlSize(.small)
            } else {
                Button {
                    Task { await context.refresh(); store.revision += 1 }
                } label: {
                    Image(systemName: "arrow.clockwise")
                }.buttonStyle(.plain).help("刷新场次").accessibilityLabel("刷新场次")
            }
            Menu("导入") {
                Button("文字稿（SRT、JSON）…") { Task { await store.chooseSupplement(transcript: true) } }
                Button("经营数据（CSV、XLSX、JSONL）…") { Task { await store.chooseSupplement(transcript: false) } }
            }.fixedSize().disabled(busy || store.working)
            Menu("导出") {
                if session["has_report"].bool {
                    exportButton("网页报告", "html")
                    exportButton("保存网页并打开打印为 PDF", "pdf")
                    exportButton("Word 文档", "docx")
                    exportButton("Markdown", "md")
                    exportButton("JSON 数据", "json")
                }
                if session["has_transcript"].bool {
                    exportButton("SRT 字幕", "srt")
                    exportButton("纯文字稿", "txt")
                }
                if session["has_video"].bool {
                    Button("录像片段…") {
                        store.playback.player?.pause()
                        store.dialog = .clip(store.playback.time, store.playback.duration)
                    }.disabled(store.archive == nil)
                }
            }.fixedSize().disabled(store.working || !["has_report", "has_transcript", "has_video"].contains {
                session[$0].bool
            })
        }
    }

    private func exportButton(_ label: String, _ format: String) -> some View {
        Button(label + "…") { Task { await store.export(format) } }
    }

    @ViewBuilder private var notices: some View {
        let warnings = store.archive?.report["warnings"].array.map(\.reviewText).joined(separator: "。") ?? ""
        let message = session["error"].string.isEmpty ? warnings : session["error"].string
        if !message.isEmpty { Label(message, systemImage: "exclamationmark.triangle").foregroundColor(.orange) }
        if !store.loadError.isEmpty {
            HStack {
                Text(store.loadError).foregroundColor(.red)
                Button("重新读取") { store.revision += 1 }
            }
        }
        if !store.actionError.isEmpty && store.dialog == nil {
            HStack {
                Text(store.actionError).foregroundColor(.red)
                Button("关闭") { store.actionError = "" }
            }
        }
        if !busy && !context.health["codex_login"].bool && store.tab == "六维复盘" {
            Text(context.health["codex"].bool ? "请使用 ChatGPT 账号登录 Codex CLI，即可进行六维复盘。"
                 : "请安装并登录 Codex CLI，即可进行六维复盘。")
                .font(.callout).foregroundColor(.bossMuted)
        }
    }
}

extension ReviewFormat {
    private static let precise: ISO8601DateFormatter = {
        let date = ISO8601DateFormatter()
        date.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return date
    }()
    private static let basic = ISO8601DateFormatter()

    static func date(_ value: String) -> String {
        guard let date = precise.date(from: value) ?? basic.date(from: value) else { return value }
        return date.formatted(.dateTime.month(.twoDigits).day(.twoDigits).hour().minute())
    }
}
