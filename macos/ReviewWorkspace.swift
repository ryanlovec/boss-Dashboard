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
    let train: (Int) -> Void
    @State private var placeholderAxis = 0
    @State fileprivate var nextCoachSession: Int?

    init(client: DashboardClient, sessions: [JSON], anchors: [JSON], selectedID: Binding<Int?>,
         jumpTime: Binding<Double?>, settings: JSON, health: JSON, refresh: @escaping () async -> Void,
         editCriteria: @escaping () -> Void, importVideo: @escaping () -> Void, train: @escaping (Int) -> Void) {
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
        self.train = train
    }

    var body: some View {
        Group {
            if let row = sessions.first(where: { $0["id"].int == selectedID }) ?? sessions.first {
                ReviewSessionPage(context: self, session: row).id(row["id"].int)
            } else {
                VStack(spacing: 16) {
                    TeamRadarChart(axes: settings["dimensions"].array, baseline: [], selected: $placeholderAxis)
                        .frame(width: 490, height: 328)
                    Text("导入首场直播，开启复盘").font(.title2.bold())
                    HStack {
                        Button(action: editCriteria) { Label("六维标准", systemImage: "slider.horizontal.3") }
                        Button(action: importVideo) { Label("导入录像", systemImage: "film") }
                            .buttonStyle(.borderedProminent)
                    }.controlSize(.large)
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
    @StateObject private var coach = ReviewCoachModel()

    init(context: ReviewWorkspace, session: JSON) {
        self.context = context
        self.session = session
        _store = StateObject(wrappedValue: ReviewStore(client: context.client, id: session["id"].int,
                                                       refresh: context.refresh))
    }

    private var phase: String { session["status"].string }
    private var busy: Bool { ["queued", "processing", "recording", "reviewing"].contains(phase) }
    // 归档失败时可能连场次详情都无法解码。重试只需要列表里的场次 ID。
    private var showRecovery: Bool {
        !busy && (phase == "error" || phase == "interrupted" || !store.loadError.isEmpty)
    }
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
            if ["queued", "processing", "pending_review", "reviewing"].contains(phase),
               !session["processing"].isNull {
                ReviewProcessing(info: session["processing"], queued: phase == "queued",
                                 compact: store.tab != "六维复盘" ||
                                    (phase == "pending_review" && !context.settings["codex_enabled"].bool))
            }
            notices
            if store.tab == "逐句复盘", store.archive != nil {
                ReviewCoach(model: coach, client: store.client, sessionID: store.id,
                            generation: store.generation, seek: store.showEvidence, open: openExample)
            } else if let archive = store.archive {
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
                                           phase: phase, busy: busy, showRetry: !busy && !showRecovery,
                                           editCriteria: context.editCriteria,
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
        .onAppear {
            if context.selectedID == nil { context.selectedID = store.id }
            if context.nextCoachSession == store.id {
                store.tab = "逐句复盘"
                context.nextCoachSession = nil
            }
        }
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
        guard context.selectedID == store.id, let time = context.jumpTime, store.archive != nil else { return }
        store.showEvidence(time)
        context.jumpTime = nil
    }

    private func openExample(_ id: Int, _ time: Double?) {
        guard context.sessions.contains(where: { $0["id"].int == id }) else {
            store.actionError = "当前档案中找不到场次 #\(id)，请刷新场次。"
            return
        }
        if id == store.id {
            if let time { store.showEvidence(time) } else { store.tab = "六维复盘" }
        } else {
            context.selectedID = id
            context.jumpTime = time
        }
    }

    private func select(_ id: Int) {
        guard id != store.id else { return }
        context.nextCoachSession = store.tab == "逐句复盘" ? id : nil
        context.jumpTime = nil
        context.selectedID = id
    }

    private func title(_ row: JSON) -> String {
        let anchor = context.anchors.first { $0["id"].int == row["anchor_id"].int }
        return "\(anchor?["name"].string ?? "主播")  ·  \(ReviewFormat.date(row["started_at"].string))  ·  #\(row["id"].int)"
    }

    private var controls: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: 10) {
                sessionPicker
                Spacer(minLength: 0)
                tabs.frame(width: 422)
                Spacer(minLength: 0)
                fileActions
            }
            VStack(spacing: 9) {
                HStack(spacing: 10) {
                    sessionPicker
                    Spacer(minLength: 0)
                    fileActions
                }
                tabs
            }
        }
    }

    private var tabs: some View {
        Picker("复盘视图", selection: $store.tab) {
            ForEach(["六维复盘", "逐句复盘", "录像与话术", "经营分析", "复盘报告"], id: \.self) { Text($0).tag($0) }
        }
        .pickerStyle(.segmented).labelsHidden()
    }

    private var sessionPicker: some View {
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
            if phase == "recording" {
                Label(statusLabel, systemImage: "record.circle.fill").foregroundColor(.bossLive)
                    .font(.headline).fixedSize()
            } else {
                Text(statusLabel).font(.headline)
                    .foregroundColor(["error", "interrupted"].contains(phase) ? .bossWarning : .bossAccent)
                    .fixedSize()
            }
        }
    }

    private var fileActions: some View {
        HStack(spacing: 10) {
            if store.working {
                ProgressView().controlSize(.small)
            } else {
                Button {
                    Task { await context.refresh(); store.revision += 1 }
                } label: {
                    Image(systemName: "arrow.clockwise")
                }.buttonStyle(.plain).help("刷新场次").accessibilityLabel("刷新场次")
            }
            if session["has_transcript"].bool {
                Button { context.train(store.id) } label: { Label("用本场作标杆", systemImage: "graduationcap") }
                    .fixedSize().disabled(store.working)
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
        if !message.isEmpty || !store.loadError.isEmpty || showRecovery {
            HStack(spacing: 12) {
                VStack(alignment: .leading, spacing: 6) {
                    if !message.isEmpty {
                        Label(message, systemImage: "exclamationmark.triangle").foregroundColor(.bossWarning)
                    }
                    if !store.loadError.isEmpty {
                        Text(store.loadError).foregroundColor(.bossLive)
                    }
                }.textSelection(.enabled)
                Spacer(minLength: 0)
                if !store.loadError.isEmpty {
                    Button("重新读取") { store.revision += 1 }.fixedSize().disabled(store.working)
                }
                if showRecovery {
                    Button { store.dialog = .retry } label: {
                        Label("重新处理", systemImage: "arrow.clockwise")
                    }
                    .buttonStyle(.borderedProminent).fixedSize().disabled(store.working)
                    .help("复用本场已保存的素材，无需重新上传")
                }
            }
        }
        if !store.actionError.isEmpty && store.dialog == nil {
            HStack {
                Text(store.actionError).foregroundColor(.bossLive)
                Button("关闭") { store.actionError = "" }
            }
        }
        if !busy && !context.health["codex_login"].bool && store.tab == "六维复盘" {
            Label(context.health["codex"].bool ? "六维复盘需用 ChatGPT 账号登录 Codex CLI"
                  : "六维复盘需安装并登录 Codex CLI", systemImage: "person.crop.circle.badge.exclamationmark")
                .foregroundColor(.bossWarning)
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
