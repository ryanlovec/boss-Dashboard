import SwiftUI

struct RadarHighlights {
    let scores: [Double?]
    let strongest: Int?
    let weakest: Int?

    init(_ axes: [JSON]) {
        let values = axes.map { $0["score"].reviewNumber }
        scores = values
        let ranked = values.compactMap { $0 }
        if let high = ranked.max(), let low = ranked.min(), high > low {
            strongest = values.firstIndex(of: high)
            weakest = values.firstIndex(of: low)
        } else {
            strongest = nil
            weakest = nil
        }
    }

    func color(_ index: Int) -> Color {
        if let weakest, scores[weakest] == scores[index] { return .bossWarning }
        if let strongest, scores[strongest] == scores[index] { return .bossGood }
        return .bossAccent
    }
}

/// 团队均分和单场复盘共用同一组坐标。缺失分数时断开连线，不补零。
struct TeamRadarChart: View {
    let axes: [JSON]
    let baseline: [JSON]
    @Binding var selected: Int
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var revealed = false

    var body: some View {
        GeometryReader { geometry in
            if axes.count == 6 {
                let plot = RadarPlot(size: geometry.size)
                let highlights = RadarHighlights(axes)
                ZStack {
                    grid(plot)
                    if baseline.count == 6 {
                        series(RadarHighlights(baseline), plot: plot, historical: true)
                    }
                    series(highlights, plot: plot, historical: false)
                        .scaleEffect(revealed || reduceMotion ? 1 : 0.15)
                        .opacity(revealed || reduceMotion ? 1 : 0)
                        .animation(reduceMotion ? nil : .easeOut(duration: 0.52), value: revealed)
                    ForEach(0..<6, id: \.self) { index in
                        let wedge = plot.sector(index)
                        let tint = highlights.color(index)
                        wedge.fill(tint.opacity(selected == index ? 0.12 : 0))
                            .contentShape(wedge)
                            .onTapGesture { selected = index }
                        label(index, plot: plot, tint: tint, score: highlights.scores[index])
                    }
                }
                .frame(width: geometry.size.width, height: geometry.size.height)
                .animation(reduceMotion ? nil : .easeInOut(duration: 0.23), value: selected)
                .onAppear { revealed = true }
            } else {
                Text("暂无六维指标").foregroundColor(.bossMuted)
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityLabel("六维能力图")
    }

    private func grid(_ plot: RadarPlot) -> some View {
        ZStack {
            plot.hexagon(1).fill(
                RadialGradient(colors: [.bossAccent.opacity(0.15), .bossAccent.opacity(0.025)],
                               center: .center, startRadius: 0, endRadius: plot.radius)
            )
            ForEach(1...5, id: \.self) { level in
                plot.hexagon(CGFloat(level) / 5)
                    .stroke(Color.bossAccent.opacity(level == 5 ? 0.44 : 0.19), lineWidth: 1)
            }
            Path { path in
                for index in 0..<6 {
                    path.move(to: plot.center)
                    path.addLine(to: plot.point(index))
                }
            }
            .stroke(Color.bossAccent.opacity(0.22), lineWidth: 0.8)
            plot.hexagon(1.065)
                .stroke(Color.bossAccent.opacity(0.45), style: StrokeStyle(lineWidth: 1, dash: [2, 4]))
            Path { path in
                for index in 0..<6 {
                    let vertex = plot.point(index, 1.065)
                    for neighbor in [index - 1, index + 1] {
                        let end = plot.point(neighbor, 1.065)
                        path.move(to: vertex)
                        path.addLine(to: CGPoint(x: vertex.x + 0.14 * (end.x - vertex.x),
                                                 y: vertex.y + 0.14 * (end.y - vertex.y)))
                    }
                }
            }
            .stroke(Color.bossAccent.opacity(0.72), style: StrokeStyle(lineWidth: 2, lineCap: .round))
        }
        .accessibilityHidden(true)
    }

    private func series(_ values: RadarHighlights, plot: RadarPlot, historical: Bool) -> some View {
        let points: [CGPoint?] = values.scores.enumerated().map { index, score in
            score.map { plot.point(index, CGFloat(min(100, max(0, $0))) / 100) }
        }
        let complete = points.allSatisfy { $0 != nil }
        let shape = Path { path in
            if complete {
                path.addLines(points.compactMap { $0 })
                path.closeSubpath()
            } else {
                for index in 0..<6 {
                    guard let point = points[index] else { continue }
                    if let next = points[(index + 1) % 6] {
                        path.move(to: point)
                        path.addLine(to: next)
                    } else if points[(index + 5) % 6] == nil {
                        path.move(to: plot.center)
                        path.addLine(to: point)
                    }
                }
            }
        }
        let ink = historical ? Color.bossMuted : .bossAccent
        return ZStack {
            if complete && !historical {
                shape.fill(LinearGradient(colors: [.bossAccent.opacity(0.46), .cyan.opacity(0.12)],
                                          startPoint: .topLeading, endPoint: .bottomTrailing))
            }
            shape.stroke(ink, style: StrokeStyle(lineWidth: historical ? 1.5 : 2.5,
                                                  lineJoin: .round, dash: historical ? [4, 4] : []))
                .shadow(color: historical ? .clear : ink.opacity(0.50), radius: 5)
            if !historical, points.indices.contains(selected), let point = points[selected] {
                let tint = values.color(selected)
                Circle().fill(tint.opacity(0.18))
                    .overlay(Circle().stroke(tint.opacity(0.9), lineWidth: 1.5))
                    .frame(width: 22, height: 22)
                    .position(point)
            }
            ForEach(0..<6, id: \.self) { index in
                if let point = points[index] {
                    let size: CGFloat = historical ? 5 : (index == selected ? 12 : 8)
                    Circle().fill(historical ? Color.bossPanel : values.color(index))
                        .overlay(Circle().stroke(historical ? ink : Color.bossPanel, lineWidth: 1.5))
                        .frame(width: size, height: size)
                        .position(point)
                }
            }
        }
        .accessibilityHidden(true)
    }

    private func label(_ index: Int, plot: RadarPlot, tint: Color, score: Double?) -> some View {
        let dimension = axes[index]
        let name = dimension["name"].string
        let value = score.map(ReviewFormat.number) ?? "待评"
        let active = selected == index
        let atTopOrBottom = index % 3 == 0
        let width = atTopOrBottom ? min(180, plot.size.width * 0.55) : plot.sideWidth
        let vertex = plot.point(index, 1.065)
        let x = atTopOrBottom ? vertex.x : vertex.x + (index < 3 ? 1 : -1) * (width / 2 + 4)
        let y = atTopOrBottom ? vertex.y + (index == 0 ? -22 : 22) : vertex.y
        return Button {
            selected = index
        } label: {
            VStack(spacing: 1) {
                Text(name).font(.system(size: 13, weight: active ? .bold : .medium))
                    .lineLimit(1).minimumScaleFactor(0.83).truncationMode(.tail)
                if score != nil {
                    Text(value).font(.system(size: 16, weight: .bold, design: .rounded))
                        .monospacedDigit().foregroundColor(tint)
                }
            }
            .foregroundColor(active ? tint : .bossInk)
            .frame(width: width, height: 40)
            .background(active ? tint.opacity(0.13) : .clear,
                        in: RoundedRectangle(cornerRadius: 8))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .help([name + " · " + value, dimension["description"].string].filter { !$0.isEmpty }.joined(separator: "\n"))
        .accessibilityLabel("\(name) \(value)")
        .accessibilityAddTraits(active ? .isSelected : [])
        .position(x: x, y: y)
    }
}

private struct RadarPlot {
    let size: CGSize
    var center: CGPoint { CGPoint(x: size.width / 2, y: size.height / 2) }
    var sideWidth: CGFloat { min(108, size.width * 0.215) }
    var radius: CGFloat {
        max(1, min((center.x - sideWidth - 5) / 0.925, (center.y - 42) / 1.065))
    }

    func point(_ index: Int, _ fraction: CGFloat = 1) -> CGPoint {
        let angle = CGFloat(index) * .pi / 3
        return CGPoint(x: center.x + sin(angle) * radius * fraction,
                       y: center.y - cos(angle) * radius * fraction)
    }

    func hexagon(_ fraction: CGFloat) -> Path {
        Path { path in
            path.addLines((0..<6).map { point($0, fraction) })
            path.closeSubpath()
        }
    }

    func sector(_ index: Int) -> Path {
        let vertex = point(index, 1.065)
        func middle(_ neighbor: Int) -> CGPoint {
            let next = point(neighbor, 1.065)
            return CGPoint(x: (vertex.x + next.x) / 2, y: (vertex.y + next.y) / 2)
        }
        return Path { path in
            path.addLines([center, middle(index - 1), vertex, middle(index + 1)])
            path.closeSubpath()
        }
    }
}
