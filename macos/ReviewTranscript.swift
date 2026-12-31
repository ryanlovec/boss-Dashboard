import SwiftUI

struct ReviewLineFocus: ViewModifier {
    let active: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    func body(content: Content) -> some View {
        content
            .padding(.horizontal, 12).padding(.vertical, 10)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Color.bossAccent.opacity(active ? 0.11 : 0), in: RoundedRectangle(cornerRadius: 8))
            .overlay(alignment: .leading) {
                Capsule().fill(Color.bossAccent).frame(width: 3).padding(.vertical, 6)
                    .scaleEffect(y: active ? 1 : 0)
            }
            .animation(reduceMotion ? nil : .easeOut(duration: 0.19), value: active)
            .contentShape(Rectangle())
    }
}

struct ReviewTranscript: View {
    @ObservedObject var clock: ReviewPlayback
    let segments: [JSON]
    let matches: [Int]
    let searching: Bool
    @State private var hovering = false

    var body: some View {
        let active = segments.reviewIndex(at: clock.time) { $0["start"].double } ?? 0
        ScrollViewReader { proxy in
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 3) {
                    if matches.isEmpty {
                        Text("没有找到匹配的原话。").foregroundColor(.bossMuted).padding(.vertical, 10)
                    }
                    ForEach(matches, id: \.self) { index in
                        let segment = segments[index]
                        Button { clock.seek(segment["start"].double) } label: {
                            HStack(alignment: .firstTextBaseline, spacing: 9) {
                                Text(ReviewFormat.clock(segment["start"].double))
                                    .font(.system(.body, design: .monospaced))
                                    .foregroundColor(active == index ? .bossAccent : .bossMuted)
                                    .fixedSize()
                                Text(segment["text"].string)
                                    .fontWeight(active == index ? .semibold : .regular)
                                    .foregroundColor(active == index ? .bossInk : .bossMuted)
                                    .lineSpacing(3).multilineTextAlignment(.leading)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                            .modifier(ReviewLineFocus(active: active == index))
                        }
                        .buttonStyle(.plain)
                        .accessibilityAddTraits(active == index ? .isSelected : [])
                        .id(index)
                    }
                }
            }
            .frame(height: 355)
            .onHover { hovering = $0 }
            .onAppear { if !searching { proxy.scrollTo(active, anchor: .center) } }
            .onChange(of: active) { index in
                if !searching && !hovering { proxy.scrollTo(index, anchor: .center) }
            }
            .onChange(of: searching) { filtering in
                if !filtering { proxy.scrollTo(active, anchor: .center) }
            }
        }
    }
}

struct ReviewComparison: View {
    @ObservedObject var clock: ReviewPlayback
    let segments: [JSON]
    let analysis: [JSON]
    let span: Int

    private struct Pair: Identifiable {
        let metric: ReviewMetric
        let before: Double
        let after: Double
        var id: String { metric.id }
    }

    private func pairs(index: Int) -> [Pair] {
        guard analysis.indices.contains(index) else { return [] }
        let window = analysis[index]["windows"][String(span)]
        return ReviewMetric.all.compactMap { metric -> Pair? in
            let values = window[metric.id].array
            guard values.count == 2, let before = values[0].reviewNumber, let after = values[1].reviewNumber
            else { return nil }
            return Pair(metric: metric, before: before, after: after)
        }
    }

    private func audioSummary(_ audio: JSON) -> String {
        var features = [String]()
        if let rate = audio["chars_per_minute"].reviewNumber {
            features.append("语速 \(ReviewFormat.number(rate)) 字或词/分")
        }
        if let pause = audio["pause_before"].reviewNumber {
            features.append("前停顿 \(ReviewFormat.number(pause)) 秒")
        }
        if let level = audio["rms_dbfs"].reviewNumber {
            features.append("声级 \(ReviewFormat.number(level)) dBFS")
        }
        return features.joined(separator: "  ·  ")
    }

    var body: some View {
        let index = segments.reviewIndex(at: clock.time) { $0["start"].double } ?? 0
        if segments.indices.contains(index) {
            let segment = segments[index]
            let rows = pairs(index: index)
            let audio = audioSummary(segment["audio"])
            Text("“\(segment["text"].string)”")
                .font(.title3.weight(.medium)).lineSpacing(4).textSelection(.enabled)
            if !audio.isEmpty {
                Label(audio, systemImage: "waveform").foregroundColor(.bossMuted).monospacedDigit()
            }
            if rows.isEmpty {
                Text("缺少配对数据，试试其他时间窗口").foregroundColor(.bossMuted)
            } else {
                Grid(alignment: .trailing, horizontalSpacing: 10, verticalSpacing: 9) {
                    GridRow {
                        Text("指标").gridColumnAlignment(.leading)
                        Text("说话前")
                        Text("说话后").foregroundColor(.bossAccent)
                        Text("变化")
                    }.foregroundColor(.bossMuted)
                    ForEach(rows) { row in
                        GridRow {
                            Text(row.metric.label)
                            Button(row.metric.display(row.before)) {
                                clock.seek(segment["start"].double - Double(span))
                            }.foregroundColor(.bossMuted).help("回到前一时段起点")
                            Button(row.metric.display(row.after)) {
                                clock.seek(segment["end"].double)
                            }.foregroundColor(.bossAccent).help("回到后一时段起点")
                            Text(row.metric.display(row.after - row.before, change: true))
                                .fontWeight(.medium)
                        }
                    }
                }
                .monospacedDigit().buttonStyle(.plain)
                .lineLimit(1).minimumScaleFactor(0.72)
                Label("时段可能重叠，同期变化仅表示关联", systemImage: "info.circle")
                    .foregroundColor(.bossMuted)
            }
        }
    }
}
