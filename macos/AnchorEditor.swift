import AppKit
import SwiftUI
import UniformTypeIdentifiers

private struct AnchorDraft {
    var name: String
    var team: String
    var room: String
    var phone: String
    var monitor: Bool
    var record: Bool
    var transcribe: Bool

    init(_ host: JSON? = nil) {
        name = host?["name"].string ?? ""
        team = host?["team"].string ?? ""
        room = host?["room_url"].string ?? ""
        phone = host?["phone_id"].string ?? ""
        monitor = host?["auto_monitor"].bool ?? true
        record = host?["auto_record"].bool ?? true
        transcribe = host?["auto_transcribe"].bool ?? true
    }

    var local: Bool { room.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
    var valid: Bool {
        (1...64).contains(name.trimmingCharacters(in: .whitespacesAndNewlines).unicodeScalars.count)
            && team.unicodeScalars.count <= 80 && phone.unicodeScalars.count <= 160
    }
    var fields: [String: Any] {
        ["name": name, "team": team, "room_url": room, "phone_id": phone,
         "auto_monitor": !local && monitor, "auto_record": !local && record,
         "auto_transcribe": transcribe]
    }
}

@MainActor
private func createAnchor(_ draft: AnchorDraft, client: DashboardClient, model: Workspace,
                          before: Binding<Set<Int>?>) async throws -> Int {
    // 创建请求可能已落库但响应丢失。再次提交前先核对新出现的同名主播。
    if let known = before.wrappedValue {
        let state = try await client.get("/api/state")
        let name = draft.name.trimmingCharacters(in: .whitespacesAndNewlines)
        if state["anchors"].array.contains(where: { !known.contains($0.rawID) && $0["name"].string == name }) {
            await model.reload(client)
            throw DashboardFailure("列表中已有刚添加的同名主播，请使用已有主播。")
        }
    }
    before.wrappedValue = Set(model.anchors.map(\.rawID))
    let result = try await client.post("/api/anchors", draft.fields)
    let id = result["id"].int
    guard id > 0 else { throw DashboardFailure("未收到主播编号，请刷新后核对主播列表。") }
    return id
}

private struct IntakeNotice: View {
    let settings: JSON

    private var notice: String {
        guard settings["codex_enabled"].bool else {
            return "自动复盘已关闭。处理完成后，可在复盘工作台手动分析。"
        }
        let screening = settings["deepseek_enabled"].bool
            ? "DeepSeek 会先筛选文字稿和片段编号，另计 API 费用。" : ""
        let images = settings["images_enabled"].bool ? "及关键帧" : ""
        return screening + "自动复盘会将话术、时间码、统计数据、音频特征、六维标准\(images)发送给 Codex，使用当前账号额度。" + ReviewFormat.commerceNotice
    }

    var body: some View {
        Text(notice).font(.callout).foregroundColor(.bossMuted).lineSpacing(3)
            .fixedSize(horizontal: false, vertical: true)
    }
}

@MainActor
struct AnchorEditor: View {
    let client: DashboardClient
    @ObservedObject var model: Workspace
    let host: JSON?
    @State private var draft: AnchorDraft
    @State private var busy = false
    @State private var removing = false
    @State private var failure = ""
    @State private var knownIDs: Set<Int>?

    init(client: DashboardClient, model: Workspace, host: JSON?) {
        self.client = client
        self.model = model
        self.host = host
        _draft = State(initialValue: AnchorDraft(host))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 15) {
            Text(host == nil ? "添加主播" : "编辑主播").font(.title3.bold())
            VStack(alignment: .leading, spacing: 12) {
                field("主播名称", "1 至 64 字", $draft.name)
                field("抖音直播间地址", "https://live.douyin.com/数字房间号", $draft.room)
                Text("仅导入本地录像时留空。").font(.caption).foregroundColor(.bossMuted)
                HStack(spacing: 16) {
                    field("团队", "选填，最多 80 字", $draft.team)
                    field("绑定手机 ID", "选填，最多 160 字", $draft.phone)
                }
                Divider()
                Toggle("监控开播", isOn: draft.local ? .constant(false) : $draft.monitor)
                    .disabled(draft.local)
                Toggle("开播自动录制", isOn: draft.local ? .constant(false) : $draft.record)
                    .disabled(draft.local)
                Toggle("本地自动转写", isOn: $draft.transcribe)
            }.toggleStyle(.switch).bossCard(padding: 15)
            IntakeNotice(settings: model.settings)
            if !failure.isEmpty {
                Text(failure).foregroundColor(.red).lineLimit(3).help(failure).textSelection(.enabled)
            }
            HStack {
                if host != nil {
                    Button("删除主播", role: .destructive) { removing = true }
                        .confirmationDialog("确认删除「\(host?["name"].string ?? "")」？",
                                            isPresented: $removing, titleVisibility: .visible) {
                            Button("删除主播", role: .destructive) { submit(delete: true) }
                            Button("取消", role: .cancel) {}
                        } message: { Text("已有场次档案的主播无法删除，可关闭自动监控。") }
                }
                Spacer()
                if busy { ProgressView().controlSize(.small) }
                Button("取消") { model.sheet = nil }.keyboardShortcut(.cancelAction)
                Button(host == nil ? "添加主播" : "保存更改") { submit(delete: false) }
                    .buttonStyle(.borderedProminent).keyboardShortcut(.defaultAction).disabled(!draft.valid)
            }
        }
        .padding(22).frame(width: 468).background(Color.bossCanvas).tint(.bossControl)
        .disabled(busy).interactiveDismissDisabled(busy)
    }

    private func field(_ title: String, _ hint: String, _ value: Binding<String>) -> some View {
        VStack(alignment: .leading, spacing: 5) {
            Text(title)
            TextField(hint, text: value).textFieldStyle(.roundedBorder).accessibilityLabel(Text(title))
        }
    }

    private func submit(delete: Bool) {
        guard !busy else { return }
        busy = true
        failure = ""
        Task {
            defer { busy = false }
            do {
                if let host = host {
                    let endpoint = "/api/anchors/\(host.rawID)"
                    try await client.post(delete ? endpoint + "/delete" : endpoint, delete ? [:] : draft.fields)
                } else {
                    _ = try await createAnchor(draft, client: client, model: model, before: $knownIDs)
                }
                await model.reload(client)
                model.sheet = nil
            } catch {
                failure = error.localizedDescription
            }
        }
    }
}

@MainActor
struct RecordingImport: View {
    let client: DashboardClient
    @ObservedObject var model: Workspace
    @State private var anchorID: Int
    @State private var draft = AnchorDraft()
    @State private var file: URL?
    @State private var busy = false
    @State private var failure = ""
    @State private var createdID: Int?
    @StateObject private var transfer = UploadProgress()
    @State private var knownIDs: Set<Int>?

    let title: String
    let onImported: ((Int) -> Void)?

    init(client: DashboardClient, model: Workspace, title: String = "导入本地录像",
         onImported: ((Int) -> Void)? = nil) {
        self.client = client
        self.model = model
        self.title = title
        self.onImported = onImported
        _anchorID = State(initialValue: onImported == nil ? (model.anchors.first?["id"].int ?? 0) : 0)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Text(title).font(.title3.bold())
            VStack(alignment: .leading, spacing: 14) {
                Picker("关联主播", selection: $anchorID) {
                    ForEach(model.anchors, id: \.rawID) { host in
                        Text(host["name"].string).tag(host["id"].int)
                    }
                    if let id = createdID, !model.anchors.contains(where: { $0["id"].int == id }) {
                        Text(draft.name).tag(id)
                    }
                    Text("新建本地主播").tag(0)
                }
                if anchorID == 0 {
                    TextField("主播名称，1 至 64 字", text: $draft.name).textFieldStyle(.roundedBorder)
                    Toggle("本地自动转写", isOn: $draft.transcribe).toggleStyle(.switch)
                }
                Divider()
                HStack {
                    Label(file?.lastPathComponent ?? "未选择录像", systemImage: "film")
                        .lineLimit(1).truncationMode(.middle)
                    Spacer()
                    Button(file == nil ? "选择录像…" : "重新选择…") { Task { await chooseFile() } }
                }
                Text("MP4、MOV、M4V、MKV、FLV、TS、WebM").font(.caption).foregroundColor(.bossMuted)
            }.bossCard(padding: 15)
            if busy {
                UploadMeter(progress: transfer)
            } else {
                IntakeNotice(settings: model.settings)
            }
            if !failure.isEmpty { Text(failure).foregroundColor(.red).textSelection(.enabled) }
            HStack {
                Spacer()
                Button("取消") { model.sheet = nil }.keyboardShortcut(.cancelAction)
                Button("导入录像") { Task { await upload() } }
                    .buttonStyle(.borderedProminent).keyboardShortcut(.defaultAction)
                    .disabled(file == nil || (anchorID == 0 && !draft.valid))
            }
        }
        .padding(22).frame(width: 468).background(Color.bossCanvas).tint(.bossControl)
        .disabled(busy).interactiveDismissDisabled(busy)
    }

    private func chooseFile() async {
        let picker = NSOpenPanel()
        let formats = ["mp4", "mov", "m4v", "mkv", "flv", "ts", "webm"]
        picker.allowedContentTypes = formats.compactMap { UTType(filenameExtension: $0) }
        picker.title = "选择本地录像"
        picker.prompt = "选择录像"
        picker.canChooseDirectories = false
        picker.allowsMultipleSelection = false
        guard await picker.begin() == .OK, let source = picker.url else { return }
        guard formats.contains(source.pathExtension.lowercased()) else {
            failure = "请选择支持的录像格式。"
            return
        }
        file = source
        failure = ""
    }

    private func upload() async {
        guard let source = file, !busy else { return }
        transfer.reset()
        busy = true
        failure = ""
        defer { busy = false }
        do {
            if anchorID == 0 {
                let id = try await createAnchor(draft, client: client, model: model, before: $knownIDs)
                // 上传可能中断，先记住创建结果，重试时只上传文件。
                createdID = id
                anchorID = id
                await model.reload(client)
            }
            let result = try await client.upload("/api/import", file: source,
                                                 fields: ["anchor_id": String(anchorID)], progress: transfer)
            let id = result["session_id"].int
            guard id > 0 else { throw DashboardFailure("未收到场次编号，请先检查场次档案。") }
            await model.reload(client)
            model.sheet = nil
            if let onImported { onImported(id) } else { model.openReview(id) }
        } catch {
            failure = error.localizedDescription
        }
    }
}

private extension JSON {
    var rawID: Int { self["id"].int }
}
