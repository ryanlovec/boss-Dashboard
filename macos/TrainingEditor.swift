import SwiftUI
import AVKit

@MainActor
struct TrainingTranscript: View {
    @ObservedObject var store: TrainingStore
    let session: JSON
    @StateObject private var playback = ReviewPlayback()
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var labels: [Int: String] {
        var labels = [Int: String]()
        if !store.comparing {
            for node in store.nodes where !node["stale"].bool {
                for line in node["sample"]["lines"].array { labels[line.trainingID] = node.trainingPurpose }
            }
        }
        return labels
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            if session["has_video"].bool {
                VideoPlayer(player: playback.player)
                    .frame(minHeight: 110, idealHeight: 200, maxHeight: 245)
                    .clipShape(RoundedRectangle(cornerRadius: 9))
                if playback.failed { Text("原始录像无法播放。").foregroundColor(.bossWarning) }
            }
            HStack(spacing: 9) {
                Text("原话").font(.headline)
                TextField("搜索 \(store.lines.count) 句话", text: $store.query).textFieldStyle(.roundedBorder)
                Button("连选") { store.fillRange() }.disabled(store.selection.count < 2)
                    .help("一起选中首尾两句之间的原话")
                Button("清空") { store.select([]) }.disabled(store.selection.isEmpty)
            }
            ScrollViewReader { proxy in
                let marked = labels
                ScrollView {
                    LazyVStack(spacing: 3) {
                        ForEach(store.visibleLines) { line in
                            row(line, marked[line.id]).id(line.id)
                        }
                        if store.visibleLines.isEmpty { Text("未找到对应原话").foregroundColor(.bossMuted) }
                    }
                }.frame(minHeight: 110, maxHeight: .infinity)
                    .onChange(of: store.editing) { _ in reveal(proxy) }
                    .onAppear { reveal(proxy) }
            }
        }
        .bossCard(padding: 14)
        .onAppear {
            if session["has_video"].bool {
                let duration = session["summary"]["duration"].reviewNumber ?? store.lines.last?.row["end"].double ?? 1
                playback.prepare(url: store.client.url("/api/sessions/\(store.sid)/video"), duration: duration, replace: true)
                if let first = firstTarget { playback.seek(first.row["time"].double) }
            }
        }.onDisappear { playback.stop() }
    }

    private var firstTarget: CoachLine? {
        store.selected.first ?? store.lines.first { $0.id == store.resumeAt }
    }

    private func reveal(_ proxy: ScrollViewProxy) {
        if let first = firstTarget {
            proxy.scrollTo(first.id, anchor: .center)
            playback.seek(first.row["time"].double)
        }
    }

    private func row(_ line: CoachLine, _ purpose: String?) -> some View {
        let marked = store.selection.contains(line.id)
        return HStack(alignment: .firstTextBaseline, spacing: 8) {
            Button {
                playback.seek(line.row["time"].double, play: true)
            } label: {
                Label(line.stamp, systemImage: "play.fill").font(.system(size: 11, weight: .medium))
                    .monospacedDigit().foregroundColor(.bossAccent)
            }.buttonStyle(.plain).disabled(!session["has_video"].bool).help("回看对应原话")
            Toggle(isOn: Binding(get: { marked }, set: { checked in
                store.toggle(line.id)
                if checked && playback.player?.rate == 0 { playback.seek(line.row["time"].double) }
            })) {
                Text(line.quote).multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, alignment: .leading).contentShape(Rectangle())
            }.toggleStyle(.checkbox)
            if let purpose {
                Text(purpose).font(.caption).foregroundColor(.bossAccent).lineLimit(1).frame(maxWidth: 69)
            }
        }.padding(.horizontal, 9).padding(.vertical, 10)
            .background(marked ? Color.bossAccent.opacity(0.13) : Color.clear, in: RoundedRectangle(cornerRadius: 8))
            .animation(reduceMotion ? nil : .easeOut(duration: 0.16), value: marked)
    }
}

@MainActor
struct TrainingEditor: View {
    @ObservedObject var store: TrainingStore
    @State private var removeNode = false

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text(store.editing == 0 ? "标注节点" : "编辑节点").font(.title3.bold())
                Spacer()
                if store.editing != 0 && store.nodes.count > 1 {
                    Button(role: .destructive) { removeNode = true } label: { Image(systemName: "trash") }
                        .help("删除节点").accessibilityLabel("删除节点")
                }
                Button { Task { await store.save() } } label: {
                    Label(store.editing == 0 ? "保存并训练" : "更新节点", systemImage: "graduationcap")
                }.buttonStyle(.borderedProminent).disabled(!store.canSave)
            }
            Text(store.selectionLabel).monospacedDigit().foregroundColor(.bossAccent)
            field("模型名称", "给这套话术取名", $store.draft.name)
            options
            if store.draft.custom { field("自定义目的", "填写话术目的", $store.draft.purpose) }
            field("具体目标", "希望观众做什么", Binding(get: { store.draft.goal }, set: {
                store.draft.edited = true
                store.draft.goal = $0
            }))
            if store.previewing {
                ProgressView("正在对齐原话与声画…").controlSize(.small)
            } else if !store.preview.isNull {
                TrainingEvidence(sample: store.preview, metric: store.draft.metric)
            } else {
                Text("勾选原话，查看同期结果").foregroundColor(.bossMuted)
            }
            field("观察结果", "人工补充，例如评论集中询问尺码", $store.draft.observation)
            HStack(alignment: .top, spacing: 10) {
                field("动作要领", "举到镜头前", $store.draft.gesture)
                field("情绪表达", "放慢语速，强调重点", $store.draft.expression)
            }
        }
        .textFieldStyle(.roundedBorder).controlSize(.large).bossCard(padding: 15)
        .confirmationDialog("删除这个节点和已确认的说法？", isPresented: $removeNode, titleVisibility: .visible) {
            Button("删除节点", role: .destructive) { Task { await store.remove(whole: false) } }
            Button("取消", role: .cancel) {}
        }
    }

    private func field(_ name: String, _ hint: String, _ binding: Binding<String>) -> some View {
        VStack(alignment: .leading, spacing: 5) {
            Text(name).foregroundColor(.bossMuted)
            TextField(hint, text: binding, axis: .vertical)
                .lineLimit(1...3).accessibilityLabel(name)
        }
    }

    private var options: some View {
        HStack(spacing: 12) {
            VStack(alignment: .leading, spacing: 5) {
                Text("目的").foregroundColor(.bossMuted)
                Picker("话术目的", selection: Binding(get: { store.draft.custom ? "" : store.draft.purpose },
                                                     set: { store.choosePurpose($0) })) {
                    ForEach(store.presets, id: \.trainingPurpose) { preset in
                        Text(preset.trainingPurpose).tag(preset.trainingPurpose)
                    }
                    Text("自定义").tag("")
                }.labelsHidden().frame(maxWidth: .infinity)
            }
            VStack(alignment: .leading, spacing: 5) {
                Text("关注指标").foregroundColor(.bossMuted)
                Picker("关注指标", selection: Binding(get: { store.draft.metric }, set: {
                    store.draft.edited = true
                    store.draft.metric = $0
                })) {
                    ForEach(store.catalog["metrics"].array, id: \.trainingMetric) { metric in
                        Text(metric["name"].string).tag(metric.trainingMetric)
                    }
                }.labelsHidden().frame(maxWidth: .infinity)
            }
        }
    }
}

struct TrainingEvidence: View {
    let sample: JSON
    var metric: String? = nil
    var body: some View {
        let result = metric.map { sample["results"][$0] } ?? sample["result"]
        VStack(alignment: .leading, spacing: 7) {
            Text(result.isNull ? "待验证 · 暂无对应经营数据" : result["text"].string)
                .fontWeight(.medium).foregroundColor(.bossAccent)
            Label(sample["movement"].string, systemImage: "figure.stand")
            Label(sample["voice"].string, systemImage: "waveform")
            if !sample["caution"].string.isEmpty {
                Text(sample["caution"].string).foregroundColor(.bossMuted).font(.caption)
            }
        }.fixedSize(horizontal: false, vertical: true).frame(maxWidth: .infinity, alignment: .leading)
            .padding(12).background(Color.bossRail, in: RoundedRectangle(cornerRadius: 9))
    }
}
