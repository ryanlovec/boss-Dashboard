import SwiftUI

private struct ReviewSkillSummary: View {
    let report: JSON

    var body: some View {
        let skill = report["skill"]
        let axes = report["radar"].array
        let rated = axes.compactMap { $0["score"].reviewNumber }.count
        let profile = [skill["name"].string, skill["profile"].string].filter { !$0.isEmpty }.joined(separator: " · ")
        Group {
            if axes.count == 6, rated == 6, skill["rated"].int == 6,
               let score = skill["score"].reviewNumber, (0...100).contains(score) {
                HStack(alignment: .firstTextBaseline, spacing: 5) {
                    Text("总分").foregroundColor(.bossMuted)
                    Text(ReviewFormat.number(score))
                        .font(.system(size: 26, weight: .bold, design: .rounded)).foregroundColor(.bossAccent)
                }
            } else if rated > 0 || !skill.isNull {
                Text("已评 \(rated) / 6").foregroundColor(.bossMuted)
            }
        }
        .monospacedDigit().fixedSize()
        .help(profile + (rated < 6 ? "  六项评齐后显示总分" : ""))
    }
}

@MainActor
struct ReviewOverview: View {
    @ObservedObject var store: ReviewStore
    let archive: ReviewArchive
    let settings: JSON
    let phase: String
    let busy: Bool
    let showRetry: Bool
    let editCriteria: () -> Void
    let openSession: (Int) -> Void

    private var axes: [JSON] {
        let measured = archive.report["radar"].array
        return measured.count == 6 ? measured : settings["dimensions"].array
    }
    private var previous: [JSON] { archive.previous["radar"].array }
    private var changed: Bool {
        let current = settings["dimensions"].array
        return current.count == 6 && zip(axes, current).contains { pair in
            pair.0["name"].string != pair.1["name"].string ||
            pair.0["description"].string != pair.1["description"].string
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            VStack(alignment: .leading, spacing: 12) {
                HStack(spacing: 12) {
                    Text("六维表现").font(.title2.bold())
                    ReviewSkillSummary(report: archive.report)
                    Spacer()
                    Button(action: editCriteria) { Image(systemName: "slider.horizontal.3") }
                        .help("编辑六维标准").accessibilityLabel("编辑六维标准")
                    if showRetry {
                        Button(phase == "pending_review" ? "启动 Codex 复盘" : "重新复盘") {
                            store.dialog = .retry
                        }.buttonStyle(.borderedProminent).disabled(store.working)
                    }
                }
                if axes.count == 6 {
                    radarPanel
                } else {
                    Text("请先设置六维标准").foregroundColor(.bossMuted)
                }
                if changed {
                    Label("历史标准 · 重新复盘将采用当前标准", systemImage: "exclamationmark.triangle")
                        .foregroundColor(.bossWarning)
                }
            }.bossCard()
            if !archive.report["overview"].string.isEmpty {
                HStack(spacing: 16) {
                    Image(systemName: "quote.opening").font(.title).foregroundColor(.bossAccent)
                    Text(archive.report["overview"].string).font(.title3.weight(.medium)).lineSpacing(4)
                        .lineLimit(2).textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading)
                    Button("完整报告") { store.tab = "复盘报告" }.fixedSize()
                }.bossCard()
            }
            ReviewSummary(summary: archive.session["summary"])
            if !archive.report["commerce"].isNull {
                Button { store.tab = "经营分析" } label: {
                    Label("经营分析", systemImage: "chart.bar.xaxis")
                }.buttonStyle(.link)
            }
        }
    }

    private var radarPanel: some View {
        let highlights = RadarHighlights(axes)
        let selected = store.selectedAxis.flatMap { axes.indices.contains($0) ? $0 : nil }
            ?? highlights.weakest ?? highlights.scores.firstIndex { $0 != nil } ?? 0
        return HStack(spacing: 20) {
            VStack(spacing: 8) {
                TeamRadarChart(axes: axes, baseline: previous,
                               selected: Binding(get: { selected }, set: { store.selectedAxis = $0 }))
                    .frame(height: 332)
                if previous.count == 6 {
                    Button { openSession(archive.previous["session_id"].int) } label: {
                        HStack {
                            Path { path in
                                path.move(to: .zero)
                                path.addLine(to: CGPoint(x: 28, y: 0))
                            }.stroke(Color.bossMuted, style: StrokeStyle(lineWidth: 1.5, dash: [4, 4]))
                                .frame(width: 28, height: 1)
                            Text("上场  \(ReviewFormat.date(archive.previous["started_at"].string))")
                            Image(systemName: "arrow.up.right")
                        }
                    }.buttonStyle(.plain).foregroundColor(.bossMuted).help("查看同标准上场报告")
                }
            }.frame(minWidth: 320, maxWidth: 530)
            Divider()
            VStack(alignment: .leading, spacing: 16) {
                if let low = highlights.weakest, let high = highlights.strongest {
                    HStack(spacing: 10) {
                        shortcut(low, "待提升", "scope", .bossWarning, selected: selected)
                        shortcut(high, "最强项", "star.fill", .bossGood, selected: selected)
                    }
                }
                axisDetail(axes[selected], index: selected, color: highlights.color(selected))
            }
            .frame(minWidth: 260, maxWidth: .infinity, alignment: .leading)
        }
    }

    private func shortcut(_ index: Int, _ title: String, _ icon: String, _ color: Color, selected: Int) -> some View {
        let active = selected == index
        let name = axes[index]["name"].string
        return Button { store.selectedAxis = index } label: {
            VStack(alignment: .leading, spacing: 6) {
                Label(title, systemImage: icon).font(.body.weight(.medium)).foregroundColor(color)
                Text(name).font(.headline).lineLimit(1).minimumScaleFactor(0.84)
            }
            .padding(11).frame(maxWidth: .infinity, alignment: .leading)
            .background(active ? color.opacity(0.12) : Color.bossSurfaceRaised, in: RoundedRectangle(cornerRadius: 10))
            .overlay(RoundedRectangle(cornerRadius: 10).strokeBorder(color.opacity(active ? 0.60 : 0)))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain).help(name).accessibilityAddTraits(active ? .isSelected : [])
    }

    private func evaluation(_ axis: JSON) -> String {
        if axis["score"].isNull {
            if phase == "reviewing" { return "Codex 正在评分" }
            if busy { return "正在准备本场材料" }
            if phase == "pending_review" {
                if archive.session["manual_review"].bool { return "已提交，等待 Codex 复盘" }
                return settings["codex_enabled"].bool ? "等待 Codex 复盘" : "自动复盘已关闭，可手动启动"
            }
        }
        let reason = axis["reason"].reviewText
        return reason.isEmpty && axis["score"].isNull ? "材料不足，暂不评分" : reason
    }

    private func axisDetail(_ axis: JSON, index: Int, color: Color) -> some View {
        let score = axis["score"].reviewNumber
        let suggestion = axis["suggestion"].reviewText
        let reason = evaluation(axis)
        let description = axis["description"].string
        return VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 14) {
                if let score { ReviewScoreRing(score: score, color: color) }
                VStack(alignment: .leading, spacing: 5) {
                    Text(axis["name"].string).font(.title2.bold()).lineLimit(2)
                    if let score, previous.indices.contains(index), let old = previous[index]["score"].reviewNumber {
                        HStack {
                            Text("上场 \(ReviewFormat.number(old))").foregroundColor(.bossMuted)
                            Text(ReviewFormat.difference(score - old))
                                .foregroundColor(score < old ? .bossWarning : .bossAccent)
                        }.monospacedDigit()
                    }
                }
            }
            if !suggestion.isEmpty {
                Label(suggestion, systemImage: "lightbulb.fill").font(.title3.weight(.medium))
                    .foregroundColor(color).lineSpacing(4).fixedSize(horizontal: false, vertical: true)
                    .textSelection(.enabled)
            } else if !reason.isEmpty {
                Text(reason).lineSpacing(4).textSelection(.enabled)
            }
            if !description.isEmpty || (!suggestion.isEmpty && !reason.isEmpty) {
                DisclosureGroup("评分依据") {
                    VStack(alignment: .leading, spacing: 8) {
                        if !suggestion.isEmpty && !reason.isEmpty { Text(reason) }
                        if !description.isEmpty { Text(description).foregroundColor(.bossMuted) }
                    }.lineSpacing(3).textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading)
                }.id(index)
            }
            if let time = axis["time"].reviewNumber {
                Button { store.showEvidence(time) } label: {
                    Label("回看证据  \(ReviewFormat.clock(time))", systemImage: "play.fill").monospacedDigit()
                }.buttonStyle(.borderedProminent)
            }
        }
    }
}

private struct ReviewScoreRing: View {
    let score: Double
    let color: Color
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var revealed = false

    var body: some View {
        ZStack {
            Circle().stroke(Color.bossDivider, lineWidth: 6)
            Circle().trim(from: 0, to: revealed || reduceMotion ? CGFloat(min(100, max(0, score))) / 100 : 0)
                .stroke(color, style: StrokeStyle(lineWidth: 6, lineCap: .round))
                .rotationEffect(.degrees(-90))
                .shadow(color: color.opacity(0.45), radius: 4)
                .animation(reduceMotion ? nil : .easeOut(duration: 0.46), value: revealed)
                .animation(reduceMotion ? nil : .easeInOut(duration: 0.32), value: score)
            Text(ReviewFormat.number(score)).font(.system(size: 34, weight: .bold, design: .rounded))
                .monospacedDigit().lineLimit(1).minimumScaleFactor(0.57).padding(9)
                .accessibilityLabel("\(ReviewFormat.number(score)) 分，满分 100 分")
        }
        .frame(width: 88, height: 88).padding(3)
        .onAppear { revealed = true }
    }
}

private struct ReviewSummary: View {
    let summary: JSON

    var body: some View {
        let fields = ReviewMetric.all.filter { summary[$0.id].reviewNumber != nil }
        if !fields.isEmpty {
            VStack(alignment: .leading, spacing: 12) {
                ReviewMetricGrid(fields: Array(fields.prefix(5)), row: summary)
                if fields.count > 5 {
                    DisclosureGroup("更多指标") {
                        ReviewMetricGrid(fields: Array(fields.dropFirst(5)), row: summary).padding(.top, 10)
                    }
                }
            }.bossCard()
        }
    }
}

struct ReviewMetricGrid: View {
    let fields: [ReviewMetric]
    let row: JSON

    var body: some View {
        LazyVGrid(columns: [GridItem(.adaptive(minimum: 114), spacing: 14, alignment: .leading)],
                  alignment: .leading, spacing: 16) {
            ForEach(fields) { metric in
                VStack(alignment: .leading, spacing: 5) {
                    Text(metric.label).font(.body).foregroundColor(.bossMuted)
                    Text(metric.display(in: row))
                        .font(.system(size: 21, weight: .semibold, design: .rounded))
                        .monospacedDigit().lineLimit(1).minimumScaleFactor(0.7)
                }
            }
        }
    }
}

struct ReviewReport: View {
    let archive: ReviewArchive
    let busy: Bool
    let seek: (Double) -> Void
    private var report: JSON { archive.report }

    var body: some View {
        LazyVStack(alignment: .leading, spacing: 14) {
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    Text("复盘报告").font(.title3.bold())
                    Spacer()
                    Text(report["source"].string).foregroundColor(.bossMuted)
                }
                if !report["skill"].isNull { ReviewSkillSummary(report: report) }
                if report["overview"].string.isEmpty {
                    Text(busy ? "正在生成报告" : "请导入文字稿或经营数据后重新复盘")
                } else {
                    Text(report["overview"].string).font(.title3.weight(.medium)).lineSpacing(5)
                }
                if !report["coverage"].reviewText.isEmpty {
                    Label(report["coverage"].reviewText, systemImage: "info.circle").foregroundColor(.bossMuted)
                }
            }.bossCard()
            let actions = report["actions"].array
            if !actions.isEmpty {
                VStack(alignment: .leading, spacing: 10) {
                    Label("下场行动", systemImage: "scope").font(.headline).foregroundColor(.bossAccent)
                    ForEach(actions.indices, id: \.self) { index in
                        HStack(alignment: .firstTextBaseline) {
                            Text(String(format: "%02d", index + 1))
                                .font(.system(.body, design: .monospaced)).foregroundColor(.bossAccent)
                            Text(actions[index].reviewText).lineSpacing(3).fontWeight(index == 0 ? .semibold : .regular)
                        }
                    }
                }.frame(maxWidth: .infinity, alignment: .leading).bossCard()
            }
            findings(report["findings"].array)
            let local = report["statistics"]["findings"].array
            if !local.isEmpty {
                DisclosureGroup("本地统计 · \(local.count) 条关联") {
                    LazyVStack(alignment: .leading, spacing: 12) { findings(local) }.padding(.top, 10)
                }
            }
        }.textSelection(.enabled)
    }

    private func findings(_ rows: [JSON]) -> some View {
        ForEach(rows.indices, id: \.self) { index in
            let item = rows[index]
            VStack(alignment: .leading, spacing: 10) {
                HStack {
                    let improve = item["kind"].string == "改进"
                    Label(ReviewFormat.findingTitle(item), systemImage: improve ? "scope" : "text.bubble")
                        .font(.headline).foregroundColor(improve ? .bossWarning : .bossAccent)
                    Spacer()
                    if let time = item["time"].reviewNumber {
                        Button { seek(time) } label: {
                            Label(ReviewFormat.clock(time), systemImage: "play.fill").monospacedDigit()
                        }.buttonStyle(.link)
                    }
                }
                if !item["quote"].string.isEmpty {
                    Text("“\(item["quote"].string)”").font(.title3.weight(.medium)).foregroundColor(.bossInk)
                        .padding(.leading, 10).overlay(alignment: .leading) {
                            Rectangle().fill(Color.bossAccent.opacity(0.45)).frame(width: 2)
                        }
                }
                Text(item["observation"].reviewText).lineSpacing(4)
                if !item["suggestion"].reviewText.isEmpty {
                    Label(item["suggestion"].reviewText, systemImage: "lightbulb").foregroundColor(.bossAccent)
                }
                if !item["evidence"].reviewText.isEmpty {
                    DisclosureGroup("证据") {
                        Text(item["evidence"].reviewText).foregroundColor(.bossMuted)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
            }.bossCard()
        }
    }
}
