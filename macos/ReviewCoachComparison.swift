import SwiftUI

extension JSON {
    func coachValue(_ unit: String = "", change: Bool = false) -> String {
        guard let value = reviewNumber else { return "—" }
        if change { return ReviewFormat.difference(value) + (unit == "%" ? " 个百分点" : unit) }
        return ReviewFormat.number(value) + unit
    }
}

struct CoachStat: View {
    let name: String
    let value: String

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(name).foregroundColor(.bossMuted)
            Text(value).font(.system(size: 17, weight: .semibold, design: .rounded))
                .monospacedDigit().textSelection(.enabled)
        }.frame(maxWidth: .infinity, alignment: .leading)
    }
}

struct CoachComparison: View {
    let line: CoachLine
    let span: Int
    let seek: (Double) -> Void
    private var row: JSON { line.row }
    private var start: Double? { row["time"].reviewNumber }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("#\(line.id)").foregroundColor(.bossMuted).monospacedDigit()
                Text(line.label).font(.headline).foregroundColor(.bossAccent)
                Spacer()
                if let start {
                    Button { seek(start) } label: { Label(line.stamp, systemImage: "play.fill").monospacedDigit() }
                        .buttonStyle(.borderedProminent).help("回看原话")
                        .accessibilityLabel("回看原话 \(line.stamp)")
                    if let end = row["end"].reviewNumber {
                        Text("– \(ReviewFormat.clock(end))").monospacedDigit().foregroundColor(.bossMuted)
                    }
                }
            }
            Text("“\(line.quote)”").font(.title2.weight(.semibold)).lineSpacing(5).textSelection(.enabled)
            if !row["rewrite"].string.isEmpty {
                Label(row["rewrite"].string, systemImage: "text.bubble.fill")
                    .font(.title3.weight(.medium)).foregroundColor(.bossAccent).lineSpacing(4).textSelection(.enabled)
                    .padding(12).frame(maxWidth: .infinity, alignment: .leading)
                    .background(Color.bossAccent.opacity(0.09), in: RoundedRectangle(cornerRadius: 9))
                    .help("建议改写").accessibilityLabel("建议改写 \(row["rewrite"].string)")
            }
            Divider()
            let actions = row["actions"].array.map(\.string)
            if !actions.isEmpty {
                Label(actions.joined(separator: " · "), systemImage: "figure.stand")
            }
            let audio = row["audio"]
            if ["chars_per_minute", "pause_before", "rms_dbfs"].contains(where: { audio[$0].reviewNumber != nil }) {
                HStack {
                    CoachStat(name: "估算语速", value: audio["chars_per_minute"].coachValue(" 字/分"))
                    CoachStat(name: "前句间隔", value: audio["pause_before"].coachValue(" 秒"))
                    CoachStat(name: "混音声级", value: audio["rms_dbfs"].coachValue(" dBFS"))
                }
            }
        }.bossCard()
        VStack(alignment: .leading, spacing: 12) {
            let during = row["during"].array
            if !during.isEmpty {
                HStack {
                    Text("话术同期").font(.headline)
                    if let shared = row["shared"].reviewNumber, shared > 1 {
                        Text("\(ReviewFormat.number(shared)) 句共用本时段数据").foregroundColor(.bossWarning)
                    }
                }
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 100))], alignment: .leading, spacing: 10) {
                    ForEach(during.indices, id: \.self) { i in
                        let item = during[i]
                        CoachStat(name: item["name"].string, value: item["value"].coachValue(item["unit"].string))
                    }
                }
                Divider()
            }
            Text("前后各 \(span) 秒").font(.headline)
            let metrics = row["metrics"].array
            if metrics.isEmpty {
                Text("请切换时间窗口或导入分时数据").foregroundColor(.bossMuted)
            } else {
                comparison(metrics)
            }
            if !row["caution"].string.isEmpty {
                Label(row["caution"].string, systemImage: "info.circle").foregroundColor(.bossWarning)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Text("同期变化仅表示关联，不能归为单句贡献。").foregroundColor(.bossMuted)
        }.bossCard()
    }

    private func comparison(_ metrics: [JSON]) -> some View {
        Grid(alignment: .trailing, horizontalSpacing: 9, verticalSpacing: 9) {
            GridRow {
                Text("指标").gridColumnAlignment(.leading)
                Color.clear.frame(height: 1).gridCellUnsizedAxes(.horizontal)
                Text("说话前").help("点击数值回到前段首个采样点")
                Text("说话后").foregroundColor(.bossAccent).help("点击数值回到后段最后一个采样点")
                Text("变化")
            }.foregroundColor(.bossMuted)
            ForEach(metrics.indices, id: \.self) { i in
                let metric = metrics[i]
                let unit = metric["unit"].string
                GridRow {
                    Text(metric["name"].string)
                    CoachPairBars(before: metric["before"].reviewNumber, after: metric["after"].reviewNumber)
                        .frame(minWidth: 45, maxWidth: .infinity).frame(height: 20)
                    sample(metric["before"], unit: unit, time: metric["first"]).foregroundColor(.bossMuted)
                    sample(metric["after"], unit: unit, time: metric["last"]).foregroundColor(.bossAccent)
                    Text(metric["delta"].coachValue(unit, change: true)).fontWeight(.medium)
                }
            }
        }
        .monospacedDigit().lineLimit(1).minimumScaleFactor(0.72)
    }

    @ViewBuilder private func sample(_ value: JSON, unit: String, time: JSON) -> some View {
        if let stamp = time.reviewNumber, value.reviewNumber != nil {
            Button(value.coachValue(unit)) { seek(stamp) }
                .buttonStyle(.plain).help("回看 \(ReviewFormat.clock(stamp))")
        } else {
            Text(value.coachValue(unit))
        }
    }
}

private struct CoachPairBars: View {
    let before: Double?
    let after: Double?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var visible = false

    var body: some View {
        Canvas { context, size in
            guard let before, let after else { return }
            let low = min(0, before, after)
            let high = max(0, before, after)
            guard high > low else { return }
            let scale = size.width / CGFloat(high - low)
            let origin = -CGFloat(low) * scale
            for (index, value) in [before, after].enumerated() {
                let width = CGFloat(value) * scale
                let rect = CGRect(x: origin + min(0, width), y: CGFloat(index) * 11, width: abs(width), height: 8)
                context.fill(Path(roundedRect: rect, cornerRadius: 4), with: .color(index == 0 ? .bossMuted : .bossAccent))
            }
        }
        .mask(Rectangle().scaleEffect(x: visible || reduceMotion ? 1 : 0, y: 1, anchor: .leading))
        .animation(reduceMotion ? nil : .easeOut(duration: 0.35), value: visible)
        .onAppear { visible = true }
        .accessibilityHidden(true)
    }
}

struct CoachMotion: View {
    let motion: JSON

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Label("全场动作", systemImage: "figure.walk").font(.headline)
                Spacer()
                if let count = motion["sample_count"].reviewNumber {
                    Text("采样 \(ReviewFormat.number(count)) 次").foregroundColor(.bossMuted)
                }
            }
            let summary = motion["summary"].array
            ForEach(summary.indices, id: \.self) { i in
                let action = summary[i]
                HStack {
                    Text(action["name"].string)
                    Spacer()
                    Text(action["count"].coachValue(" 次"))
                    Text(action["seconds"].coachValue(" 秒")).foregroundColor(.bossMuted)
                }.monospacedDigit()
            }
            let note = [motion["source"].string, motion["message"].string].filter { !$0.isEmpty }
            Text(note.isEmpty ? "暂无动作采样信息。" : note.joined(separator: " · "))
                .font(.callout).foregroundColor(.bossMuted).fixedSize(horizontal: false, vertical: true)
        }.bossCard()
    }
}
