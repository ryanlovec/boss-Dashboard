import SwiftUI

private struct TrainingCategory: Identifiable {
    let id: String
    let name: String
    init(_ id: String, _ name: String) { self.id = id; self.name = name }

    static let all = [TrainingCategory("total", "全部节点"), TrainingCategory("covered", "已覆盖"),
                      TrainingCategory("missing", "内容缺失"), TrainingCategory("order", "节点错序"),
                      TrainingCategory("movement", "肢体动作"), TrainingCategory("expression", "情绪表达"),
                      TrainingCategory("check", "待确认")]
}

@MainActor
struct TrainingReport: View {
    @ObservedObject var store: TrainingStore
    let replay: (Int, JSON) -> Void
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        VStack(spacing: 12) {
            HStack(spacing: 8) {
                ForEach(TrainingCategory.all) { category in counter(category) }
            }
            HStack(alignment: .top, spacing: 12) {
                ScrollView {
                    LazyVStack(spacing: 6) {
                        ForEach(store.matches, id: \.trainingNode) { item in
                            if let index = store.nodes.firstIndex(where: { $0.trainingID == item.trainingNode }) {
                                entry(item, index)
                            }
                        }
                    }.padding(2)
                }.frame(minWidth: 176, idealWidth: 210, maxWidth: 248)
                if store.focused == 0 {
                    Text(emptyDescription).foregroundColor(.bossMuted)
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                } else {
                    ScrollView {
                        detail(store.node, store.item)
                    }.id(store.focused).frame(maxWidth: .infinity)
                        .transition(.opacity)
                }
            }
        }.animation(reduceMotion ? nil : .easeOut(duration: 0.17), value: store.focused)
    }

    private var emptyDescription: String {
        if store.work["report"]["evaluated"][store.filter].reviewNumber == 0 {
            return store.filter == "movement" ? "需要两场对应片段都有清晰的单人画面" : "需要两场对应片段都有可对比的声音或节奏数据"
        }
        return "当前分类没有节点"
    }

    private func counter(_ category: TrainingCategory) -> some View {
        let active = store.filter == category.id
        let count = store.work["report"]["counts"][category.id].int
        let unknown = store.work["report"]["evaluated"][category.id].reviewNumber == 0
        let color: Color = category.id == "total" ? .bossInk : (category.id == "covered" ? .bossAccent : .bossWarning)
        return Button { store.selectFilter(category.id) } label: {
            VStack(spacing: 4) {
                Text(unknown ? "—" : "\(count)").font(.system(size: 22, weight: .bold)).monospacedDigit()
                    .foregroundColor(count > 0 ? color : .bossMuted)
                Text(category.name).lineLimit(1).foregroundColor(active ? .bossInk : .bossMuted)
            }.padding(.vertical, 9).frame(maxWidth: .infinity)
                .background(active ? Color.bossAccent.opacity(0.12) : Color.bossPanel, in: RoundedRectangle(cornerRadius: 10))
                .overlay(RoundedRectangle(cornerRadius: 10).stroke(active ? Color.bossAccent : Color.bossLine))
        }.buttonStyle(.plain).accessibilityAddTraits(active ? .isSelected : [])
    }

    private func entry(_ item: JSON, _ index: Int) -> some View {
        let active = store.focused == item.trainingNode
        let names = ["matched": "已覆盖", "missing": "缺少内容", "partial": "内容不全", "check": "待确认"]
        let kinds = Set(item["kinds"].array.map(\.string))
        let flags = TrainingCategory.all.filter { kinds.contains($0.id) }.map(\.name)
        let note = flags.isEmpty ? item["basis"].string : flags.joined(separator: " · ")
        return Button { store.focused = item.trainingNode } label: {
            HStack(spacing: 6) {
                TrainingNumber(index: index+1, warning: !flags.isEmpty)
                VStack(alignment: .leading, spacing: 5) {
                    Text(store.nodes[index].trainingPurpose).fontWeight(.semibold).lineLimit(1)
                    Text(note).foregroundColor(.bossMuted).font(.caption).lineLimit(2)
                }
                Spacer(minLength: 1)
                Text(names[item["status"].string] ?? "待核").font(.caption).lineLimit(1)
                    .foregroundColor(flags.isEmpty ? .bossAccent : .bossWarning)
            }
            .padding(9).contentShape(Rectangle())
            .background(active ? Color.bossAccent.opacity(0.12) : Color.bossPanel, in: RoundedRectangle(cornerRadius: 9))
            .overlay(RoundedRectangle(cornerRadius: 9).stroke(active ? Color.bossAccent : Color.bossLine))
        }.buttonStyle(.plain).accessibilityAddTraits(active ? .isSelected : [])
    }

    private func detail(_ node: JSON, _ item: JSON) -> some View {
        VStack(alignment: .leading, spacing: 13) {
            HStack {
                Text(node.trainingPurpose).font(.title3.bold()).lineLimit(2)
                Spacer()
                if item["corrected"].bool {
                    Button("撤回纠正") { Task { await store.correct("clear") } }
                }
                Button { store.edit(node, correct: true) } label: { Label("纠正匹配", systemImage: "pencil") }
            }
            Text("\(node["goal"].string) · \(node["metric_name"].string) · \(item["basis"].string)")
                .foregroundColor(.bossMuted)
            if node["stale"].bool {
                Text("标杆原话已变，当前使用保存时的样例。请回标注页重新选句。").foregroundColor(.bossWarning)
            }
            HStack(alignment: .top, spacing: 10) {
                TrainingQuote(title: "标杆", id: store.model["source_id"].int, sample: node["sample"], replay: replay)
                TrainingQuote(title: "新人", id: store.sid, sample: item["match"], replay: replay)
            }
            if !node["observation"].string.isEmpty { Text("标杆观察 · \(node["observation"].string)") }
            ForEach(Array(item["issues"].array.enumerated()), id: \.offset) { _, issue in
                VStack(alignment: .leading, spacing: 6) {
                    Text(issue["title"].string).font(.headline).foregroundColor(.bossWarning)
                    Text(issue["evidence"].string).foregroundColor(.bossMuted)
                    Label(issue["advice"].string, systemImage: "arrow.right")
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(12).background(Color.bossWarning.opacity(0.08), in: RoundedRectangle(cornerRadius: 9))
            }
            VStack(alignment: .leading, spacing: 7) {
                Text("跟练原话").foregroundColor(.bossAccent).font(.headline)
                Text(item["practice"].string).textSelection(.enabled)
                if !node["gesture"].string.isEmpty { Text("动作 · \(node["gesture"].string)") }
                if !node["expression"].string.isEmpty { Text("表达 · \(node["expression"].string)") }
            }.frame(maxWidth: .infinity, alignment: .leading)
                .padding(12).background(Color.bossAccent.opacity(0.08), in: RoundedRectangle(cornerRadius: 9))
        }.fixedSize(horizontal: false, vertical: true).bossCard(padding: 15)
    }
}

private struct TrainingQuote: View {
    let title: String
    let id: Int
    let sample: JSON
    let replay: (Int, JSON) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text(title).fontWeight(.semibold)
                Spacer()
                if !sample.isNull {
                    Button { replay(id, sample) } label: {
                        Label(ReviewFormat.clock(sample["time"].double), systemImage: "play.fill")
                            .monospacedDigit().foregroundColor(.bossAccent)
                    }.buttonStyle(.plain).help("回看\(title)的这段原话")
                }
            }
            if sample.isNull {
                Text("暂无对应原话").foregroundColor(.bossWarning)
            } else {
                Text(sample["quote"].string).font(.system(size: 15)).textSelection(.enabled)
                TrainingEvidence(sample: sample)
            }
        }.frame(maxWidth: .infinity, alignment: .leading)
            .padding(11).background(Color.bossSurfaceRaised, in: RoundedRectangle(cornerRadius: 10))
    }
}

@MainActor
struct TrainingCorrection: View {
    @ObservedObject var store: TrainingStore
    let replay: (Int, JSON) -> Void
    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("纠正匹配 · \(store.node.trainingPurpose)").font(.title3.bold())
            TrainingQuote(title: "标杆", id: store.model["source_id"].int, sample: store.node["sample"], replay: replay)
            Text("勾选新人对应的原话，确认后用于下一场匹配。")
            Text(store.selectionLabel).monospacedDigit().foregroundColor(.bossAccent)
            Button { Task { await store.correct("learn") } } label: {
                Label("确认并学习", systemImage: "graduationcap").frame(maxWidth: .infinity)
            }.buttonStyle(.borderedProminent).disabled(store.selection.isEmpty)
            HStack {
                Button("确认本场遗漏") { Task { await store.correct("missing") } }
                Spacer()
                Button("取消") { store.edit() }
            }
        }.controlSize(.large).bossCard(padding: 16)
    }
}
