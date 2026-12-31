import SwiftUI

private struct ReviewSkillSummary: View {
    let report: JSON

    var body: some View {
        let skill = report["skill"]
        let axes = report["radar"].array
        let rated = axes.compactMap { $0["score"].reviewNumber }.count
        HStack(spacing: 12) {
            if !skill["name"].string.isEmpty {
                Text(["Skill", skill["name"].string, skill["profile"].string].filter { !$0.isEmpty }.joined(separator: " · "))
            }
            Text("评分覆盖 \(rated) / 6 项").monospacedDigit()
            if axes.count == 6, rated == 6, skill["rated"].int == 6,
               let score = skill["score"].reviewNumber, (0...100).contains(score) {
                Text("总分 \(ReviewFormat.number(score)) / 100")
                    .font(.headline).monospacedDigit().foregroundColor(.bossAccent)
            } else if !skill.isNull && rated < 6 {
                Text("六项评齐后显示总分")
            }
        }.font(.callout).foregroundColor(.bossMuted)
    }
}

@MainActor
struct ReviewOverview: View {
    @ObservedObject var store: ReviewStore
    let archive: ReviewArchive
    let settings: JSON
    let phase: String
    let busy: Bool
    let editCriteria: () -> Void
    let openSession: (Int) -> Void

    private var axes: [JSON] {
        let measured = archive.report["radar"].array
        return measured.count == 6 ? measured : settings["dimensions"].array
    }
    private var previous: [JSON] { archive.previous["radar"].array }
    private var scores: [Double] { axes.compactMap { $0["score"].reviewNumber } }
    private var selected: Int {
        if let selection = store.selectedAxis, axes.indices.contains(selection) { return selection }
        guard let lowest = scores.min() else { return 0 }
        return axes.firstIndex { $0["score"].reviewNumber == lowest } ?? 0
    }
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
                    Text("主播能力").font(.title3.bold())
                    Spacer()
                    Button("编辑六维标准", action: editCriteria)
                    if !busy {
                        Button(phase == "pending_review" ? "启动 Codex 复盘" : "重新复盘") {
                            store.dialog = .retry
                        }.buttonStyle(.borderedProminent).disabled(store.working)
                    }
                }
                ReviewSkillSummary(report: archive.report)
                if axes.count == 6 {
                    HStack(spacing: 20) {
                        VStack(spacing: 8) {
                            TeamRadarChart(axes: axes, baseline: previous,
                                           selected: Binding(get: { selected }, set: { store.selectedAxis = $0 }))
                                .frame(height: 270)
                            if previous.count == 6 {
                                Button {
                                    openSession(archive.previous["session_id"].int)
                                } label: {
                                    Label("虚线为同标准上场 · \(ReviewFormat.date(archive.previous["started_at"].string))",
                                          systemImage: "arrow.up.right")
                                }.buttonStyle(.link).font(.caption)
                            }
                        }.frame(minWidth: 320, maxWidth: 500)
                        Divider()
                        axisDetail(axes[selected])
                            .frame(minWidth: 260, maxWidth: .infinity, alignment: .leading)
                    }
                } else {
                    Text("尚无六维标准，请先设置六项指标。").foregroundColor(.bossMuted)
                }
            }.bossCard()
            ReviewSummary(summary: archive.session["summary"])
            if !archive.report["commerce"].isNull {
                Button("查看本场漏斗、商品、投流及分钟话术") { store.tab = "经营分析" }
                    .buttonStyle(.link)
            }
            if !archive.report["overview"].string.isEmpty {
                VStack(alignment: .leading, spacing: 10) {
                    HStack {
                        Text("本场概览").font(.headline)
                        Spacer()
                        Button("查看复盘报告") { store.tab = "复盘报告" }.buttonStyle(.link)
                    }
                    Text(archive.report["overview"].string).lineSpacing(4).textSelection(.enabled)
                }.bossCard()
            }
        }
    }

    private func evaluation(_ axis: JSON) -> String {
        if axis["score"].isNull {
            if phase == "reviewing" { return "Codex 正在根据本场材料评估这项能力。" }
            if busy { return "本场材料正在准备中，处理完成后可补充文字稿或经营数据。" }
            if phase == "pending_review" {
                if archive.session["manual_review"].bool { return "已提交复盘，等待 Codex 处理。" }
                return settings["codex_enabled"].bool ? "已生成本地统计，正在等待 Codex 复盘。"
                    : "自动复盘已关闭，可先核对本场材料，再手动启动复盘。"
            }
        }
        let reason = axis["reason"].reviewText
        return reason.isEmpty ? "当前材料不足，暂不评分。" : reason
    }

    private func axisDetail(_ axis: JSON) -> some View {
        let score = axis["score"].reviewNumber
        let distinct = scores.min() != scores.max()
        let focus = distinct && score == scores.min()
        let advantage = distinct && score == scores.max()
        return VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 9) {
                Text("0\(selected + 1) / 06").font(.system(.caption, design: .monospaced))
                    .foregroundColor(.bossAccent)
                Text(axis["name"].string).font(.title2.bold())
                if focus || advantage {
                    Text(focus ? "提升重点" : "相对优势")
                        .font(.caption.bold()).foregroundColor(focus ? .orange : .bossAccent)
                        .fixedSize()
                }
            }
            Text(axis["description"].string).font(.callout).foregroundColor(.bossMuted)
                .lineSpacing(3).fixedSize(horizontal: false, vertical: true)
            if let score {
                HStack(alignment: .firstTextBaseline, spacing: 6) {
                    Text(ReviewFormat.number(score)).font(.system(size: 32, weight: .bold, design: .rounded))
                    Text("/ 100").font(.callout).foregroundColor(.bossMuted)
                    if previous.indices.contains(selected), let old = previous[selected]["score"].reviewNumber {
                        Text("上场 \(ReviewFormat.number(old))  ·  变化 \(ReviewFormat.difference(score - old)) 分")
                            .font(.callout).foregroundColor(.bossMuted)
                    }
                }.monospacedDigit()
                ProgressView(value: min(100, max(0, score)), total: 100).tint(.bossAccent)
            } else {
                Text("待评").font(.title2.bold()).foregroundColor(.bossMuted)
            }
            Text(evaluation(axis)).lineSpacing(4).fixedSize(horizontal: false, vertical: true).textSelection(.enabled)
            if !axis["suggestion"].reviewText.isEmpty {
                Label(axis["suggestion"].reviewText, systemImage: "lightbulb")
                    .foregroundColor(.bossAccent).lineSpacing(3).fixedSize(horizontal: false, vertical: true)
                    .textSelection(.enabled)
            }
            if let time = axis["time"].reviewNumber {
                Button { store.showEvidence(time) } label: {
                    Label("回看证据  \(ReviewFormat.clock(time))", systemImage: "play.fill").monospacedDigit()
                }.buttonStyle(.borderedProminent)
            }
            if changed {
                Text("这份报告使用历史标准，重新复盘后将采用当前标准。")
                    .font(.caption).foregroundColor(.bossMuted)
            }
        }
    }
}

private struct ReviewSummary: View {
    let summary: JSON

    var body: some View {
        let fields = ReviewMetric.all.filter { summary[$0.id].reviewNumber != nil }
        if !fields.isEmpty {
            ReviewMetricGrid(fields: fields, row: summary).bossCard()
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
                    Text(metric.label).font(.caption).foregroundColor(.bossMuted)
                    Text(metric.display(in: row))
                        .font(.system(size: 18, weight: .semibold, design: .rounded))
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
                    Text(busy ? "报告会在处理完成后自动更新。" : "暂无报告，请导入文字稿或经营数据后重新复盘。")
                } else {
                    Text(report["overview"].string).lineSpacing(4)
                }
                if !report["coverage"].reviewText.isEmpty {
                    Text(report["coverage"].reviewText).font(.callout).foregroundColor(.bossMuted)
                }
            }.bossCard()
            let actions = report["actions"].array
            if !actions.isEmpty {
                VStack(alignment: .leading, spacing: 10) {
                    Text("下场行动").font(.headline)
                    ForEach(actions.indices, id: \.self) { index in
                        HStack(alignment: .firstTextBaseline) {
                            Text(String(format: "%02d", index + 1))
                                .font(.system(.callout, design: .monospaced)).foregroundColor(.bossAccent)
                            Text(actions[index].reviewText).lineSpacing(3)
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
                    Text(ReviewFormat.findingTitle(item)).font(.headline)
                    Spacer()
                    if let time = item["time"].reviewNumber {
                        Button { seek(time) } label: {
                            Label(ReviewFormat.clock(time), systemImage: "play.fill").monospacedDigit()
                        }.buttonStyle(.link)
                    }
                }
                if !item["quote"].string.isEmpty {
                    Text("“\(item["quote"].string)”").foregroundColor(.bossInk)
                        .padding(.leading, 10).overlay(alignment: .leading) {
                            Rectangle().fill(Color.bossAccent.opacity(0.45)).frame(width: 2)
                        }
                }
                Text(item["observation"].reviewText).lineSpacing(4)
                if !item["evidence"].reviewText.isEmpty {
                    Text(item["evidence"].reviewText).font(.callout).foregroundColor(.bossMuted)
                }
                if !item["suggestion"].reviewText.isEmpty {
                    Label(item["suggestion"].reviewText, systemImage: "lightbulb").foregroundColor(.bossAccent)
                }
            }.bossCard()
        }
    }
}
