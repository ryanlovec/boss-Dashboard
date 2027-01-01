import SwiftUI
import AVKit

struct TrainingClip: Identifiable {
    let id: Int
    let sample: JSON

    @MainActor
    func play(on playback: ReviewPlayback, client: DashboardClient) {
        let start = sample["time"].double, end = sample["end"].double
        playback.prepare(url: client.url("/api/sessions/\(id)/video"), duration: end, replace: true)
        if end > start {
            playback.player?.currentItem?.forwardPlaybackEndTime = CMTime(seconds: end, preferredTimescale: 600)
        }
        playback.seek(start, play: true)
    }
}

@MainActor
struct TrainingWorkspace: View {
    @ObservedObject var model: Workspace
    @StateObject private var store: TrainingStore
    @State private var removeModel = false
    @State private var replay: TrainingClip?

    init(client: DashboardClient, model: Workspace) {
        self.model = model
        _store = StateObject(wrappedValue: TrainingStore(client: client))
    }

    private var current: JSON? { model.sessions.first { $0.trainingID == store.sid } }
    private var ready: Bool {
        guard store.work["pending"].bool, let row = current else { return false }
        return !["recording", "processing", "queued"].contains(row["status"].string)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            controls
            if !store.error.isEmpty {
                HStack {
                    Text(store.error).foregroundColor(.bossLive).textSelection(.enabled)
                    Spacer()
                    Button("刷新模型") { Task { await store.open() } }
                }
            } else if !store.notice.isEmpty {
                Label(store.notice, systemImage: "checkmark.circle").foregroundColor(.bossAccent)
            }
            if store.loading || store.writing {
                ProgressView(store.writing ? "正在保存训练…" : "正在对齐原话与声画…")
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if store.lines.isEmpty {
                empty
            } else if store.comparing && !store.correcting {
                TrainingReport(store: store, replay: play)
            } else {
                if !store.comparing && store.mid != 0 { chain }
                HStack(alignment: .top, spacing: 12) {
                    TrainingTranscript(store: store, session: current ?? JSON())
                        .id(store.sid)
                    ScrollView {
                        if store.correcting {
                            TrainingCorrection(store: store, replay: play)
                        } else {
                            TrainingEditor(store: store)
                        }
                    }.frame(minWidth: 335, idealWidth: 420, maxWidth: 520)
                }
            }
        }
        .padding(18).frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .tint(.bossControl)
        .task {
            if store.work.isNull {
                let latest = model.sessions.first { $0["has_transcript"].bool }?.trainingID ?? 0
                let source = model.trainingSource
                model.trainingSource = nil
                await store.open(session: source ?? latest, fromReview: source != nil)
            }
        }
        .task(id: ready) { if ready { await store.refresh() } }
        .sheet(item: $replay) { clip in
            TrainingReplay(clip: clip, client: store.client)
        }
        .confirmationDialog("删除模型及其已学说法？所有原始录像都会保留。", isPresented: $removeModel,
                            titleVisibility: .visible) {
            Button("删除模型", role: .destructive) { Task { await store.remove(whole: true) } }
            Button("取消", role: .cancel) {}
        }
    }

    private func play(_ id: Int, _ sample: JSON) {
        if model.sessions.first(where: { $0.trainingID == id })?["has_video"].bool == true {
            replay = TrainingClip(id: id, sample: sample)
        } else { store.error = "该场原始录像不可用，仍可查看对应原话。" }
    }

    private func upload() {
        let comparing = store.comparing, mid = store.mid
        model.sheet = .trainingVideo(comparing) { id in
            Task { await store.open(modelID: mid, session: id, compare: comparing) }
        }
    }

    private func label(_ session: JSON) -> String {
        let host = model.anchors.first { $0.trainingID == session["anchor_id"].int }
        let date = ReviewFormat.date(session["started_at"].string)
        return "\(host?["name"].string ?? "本地主播") · \(date) · #\(session.trainingID)"
    }

    private var controls: some View {
        VStack(spacing: 12) {
            HStack(spacing: 12) {
                Picker("训练模式", selection: Binding(get: { store.comparing }, set: { value in
                    Task { await store.open(modelID: store.mid, compare: value) }
                })) {
                    Text("标杆标注").tag(false)
                    Text("新人对标").tag(true)
                }.pickerStyle(.segmented).labelsHidden().frame(width: 228).disabled(store.mid == 0)
                if store.mid == 0 {
                    Text("先保存一个标杆节点").foregroundColor(.bossMuted)
                } else {
                    Label("\(store.nodes.count) 个节点", systemImage: "point.3.connected.trianglepath.dotted")
                        .foregroundColor(.bossAccent)
                }
                Spacer()
                Button { Task { await store.open(modelID: 0) } } label: {
                    Label("新建模型", systemImage: "plus")
                }
                if store.mid != 0 {
                    Button(role: .destructive) { removeModel = true } label: { Image(systemName: "trash") }
                        .help("删除话术模型").accessibilityLabel("删除话术模型")
                }
                Button { Task { await store.refresh() } } label: { Image(systemName: "arrow.clockwise") }
                    .help("刷新训练数据").accessibilityLabel("刷新训练数据")
            }
            HStack(spacing: 12) {
                Picker("模型", selection: Binding(get: { store.mid }, set: { id in
                    Task { await store.open(modelID: id, compare: store.comparing) }
                })) {
                    Text("新模型").tag(0)
                    ForEach(store.catalog["models"].array, id: \.trainingID) { row in
                        Text("\(row["name"].string) · #\(row.trainingID)").tag(row.trainingID)
                    }
                }.frame(minWidth: 155, maxWidth: 290)
                Picker(store.comparing ? "新人" : "标杆", selection: Binding(get: { store.sid }, set: { id in
                    Task { await store.open(modelID: store.mid, session: id, compare: store.comparing) }
                })) {
                    Text("选择已有场次").tag(0)
                    ForEach(model.sessions, id: \.trainingID) { row in
                        if !store.comparing || row.trainingID != store.model["source_id"].int {
                            Text(label(row)).tag(row.trainingID)
                        }
                    }
                }.frame(minWidth: 185, maxWidth: .infinity).disabled(store.mid != 0 && !store.comparing)
                if store.mid == 0 || store.comparing {
                    Button(action: upload) {
                        Label(store.comparing ? "导入新人录屏" : "导入标杆录屏", systemImage: "square.and.arrow.down")
                    }.buttonStyle(.borderedProminent)
                } else {
                    Button("场次复盘") { model.openReview(store.sid) }
                }
            }
        }.lineLimit(1).controlSize(.large).disabled(store.loading || store.writing)
    }

    private var chain: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                ForEach(Array(store.nodes.enumerated()), id: \.element.trainingID) { offset, node in
                    let active = node.trainingID == store.editing
                    Button { store.edit(node) } label: {
                        HStack {
                            TrainingNumber(index: offset + 1, warning: node["stale"].bool)
                            Text(node.trainingPurpose).fontWeight(.medium).lineLimit(1)
                            Text(node["stale"].bool ? "需重选" : "\(node["examples"].int) 例")
                                .foregroundColor(.bossMuted)
                        }.padding(.vertical, 6).padding(.horizontal, 12)
                            .background(active ? Color.bossAccent.opacity(0.13) : Color.bossPanel,
                                        in: RoundedRectangle(cornerRadius: 9))
                            .overlay(RoundedRectangle(cornerRadius: 9).stroke(active ? Color.bossAccent : Color.bossLine))
                    }.buttonStyle(.plain).help(node["goal"].string)
                    Image(systemName: "chevron.right").foregroundColor(.bossMuted).font(.caption)
                }
                Button { store.edit() } label: { Label("新节点", systemImage: "plus") }
            }.padding(2)
        }.frame(height: 51)
    }

    private var empty: some View {
        VStack(spacing: 16) {
            BrandMark().frame(width: 88, height: 88)
            if store.work["pending"].bool {
                let progress = current?["processing"] ?? JSON()
                Text(progress["label"].string.isEmpty ? "等待录像归档" : progress["label"].string).font(.title3.bold())
                ProgressView().controlSize(.small)
                Text(progress["detail"].string).foregroundColor(.bossMuted)
            } else if let row = current {
                Text("未找到可用字幕").font(.title3.bold())
                if !row["error"].string.isEmpty { Text(row["error"].string).foregroundColor(.bossWarning) }
                HStack {
                    if row["status"].string != "reviewing" {
                        TrainingSupplement(client: store.client, id: store.sid, settings: model.settings) {
                            await model.reload(store.client)
                            await store.refresh()
                        }.id(store.sid)
                    }
                    Button("打开场次复盘") { model.openReview(store.sid) }
                }
            } else {
                Text(store.comparing ? "选择新主播的录屏" : "用一场爆款直播，教会看台你的话术").font(.title2.bold())
                Text(store.comparing ? "自动对照标杆，逐个节点查看差异。" : "选原话，标目的，再用新人录屏对标。")
                    .foregroundColor(.bossMuted)
                Button(action: upload) { Label("选择本地录像", systemImage: "film") }.controlSize(.large)
            }
        }.frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

struct TrainingNumber: View {
    let index: Int
    let warning: Bool
    var body: some View {
        let color: Color = warning ? .bossWarning : .bossAccent
        ZStack {
            Image(systemName: "hexagon.fill").font(.system(size: 31)).foregroundColor(color.opacity(0.17))
            Text(String(format: "%02d", index)).font(.system(size: 12, weight: .bold)).monospacedDigit()
                .foregroundColor(color)
        }.frame(width: 34, height: 32)
    }
}

@MainActor
private struct TrainingSupplement: View {
    @StateObject private var store: ReviewStore
    let settings: JSON
    init(client: DashboardClient, id: Int, settings: JSON, refresh: @escaping () async -> Void) {
        _store = StateObject(wrappedValue: ReviewStore(client: client, id: id, refresh: refresh))
        self.settings = settings
    }
    var body: some View {
        Button("导入文字稿") { Task { await store.chooseSupplement(transcript: true) } }
            .buttonStyle(.borderedProminent)
            .sheet(item: $store.dialog) { dialog in
                ReviewActionSheet(store: store, dialog: dialog, settings: settings)
            }
    }
}

@MainActor
private struct TrainingReplay: View {
    let clip: TrainingClip
    let client: DashboardClient
    @StateObject private var playback = ReviewPlayback()
    @Environment(\.dismiss) private var dismiss
    var body: some View {
        VStack(spacing: 14) {
            HStack {
                Text("回看 · \(ReviewFormat.clock(clip.sample["time"].double))").font(.headline)
                Spacer()
                Button("完成") { dismiss() }.keyboardShortcut(.cancelAction)
            }
            if playback.failed { Text("无法播放该片段，请检查原始录像。").foregroundColor(.bossWarning) }
            VideoPlayer(player: playback.player).frame(width: 640, height: 360)
            Text(clip.sample["quote"].string).lineLimit(4).textSelection(.enabled)
        }.padding(18).background(Color.bossCanvas)
            .onAppear { clip.play(on: playback, client: client) }
            .onDisappear { playback.stop() }
    }
}
