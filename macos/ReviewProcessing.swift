import SwiftUI

/// 阶段与计数只取自场次快照。动画时钟仅驱动装饰图层。
struct ReviewProcessing: View {
    let info: JSON
    let queued: Bool
    let compact: Bool

    private static let symbols = ["film", "waveform", "photo.stack", "figure.walk",
                                  "text.alignleft", "line.3.horizontal.decrease", "hexagon"]
    private var running: Bool { info["active"].bool && !queued && info["stage"].string != "paused" }
    private var accent: Color {
        running ? Color(red: 0.30, green: 0.99, blue: 0.85) : Color(red: 1, green: 0.81, blue: 0.48)
    }
    private var state: String {
        if queued { return "排队中" }
        if info["stage"].string == "paused" { return "已暂停" }
        return running ? "分析中" : "等待中"
    }
    private var symbol: String {
        if !running { return queued ? "hourglass" : "pause.fill" }
        let i = info["index"].int - 1
        return Self.symbols.indices.contains(i) ? Self.symbols[i] : "viewfinder"
    }
    private var progress: (count: String, fraction: Double)? {
        guard let done = info["done"].reviewNumber, let total = info["total"].reviewNumber,
              total > 0, (0...total).contains(done) else { return nil }
        return ("\(ReviewFormat.number(done)) / \(ReviewFormat.number(total))", done / total)
    }

    var body: some View {
        let steps = info["steps"].array.map(\.string)
        let index = info["index"].int
        let diameter: CGFloat = compact ? 48 : 76
        let signalWidth: CGFloat = compact ? 104 : 166
        let meter = progress
        VStack(spacing: 7) {
            HStack(spacing: 14) {
                Image(systemName: symbol)
                    .font(.system(size: compact ? 14 : 22, weight: .medium))
                    .foregroundColor(accent).frame(width: diameter, height: diameter)
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: compact ? 3 : 6) {
                    HStack(alignment: .firstTextBaseline, spacing: 10) {
                        Text(info["label"].string).font(.system(size: compact ? 14 : 18, weight: .semibold))
                            .lineLimit(1)
                        Text(state).font(.caption.bold()).foregroundColor(accent).fixedSize()
                        Spacer(minLength: 0)
                        if let meter {
                            Text("已完成").font(.caption).foregroundColor(.white.opacity(0.80)).fixedSize()
                            Text(meter.count).font(.system(size: compact ? 14 : 19, weight: .semibold, design: .rounded))
                                .monospacedDigit().foregroundColor(accent).fixedSize()
                        }
                    }
                    let detail = info["detail"].string
                    if !detail.isEmpty {
                        Text(detail).font(.callout).foregroundColor(.white.opacity(0.80))
                            .lineLimit(compact ? 1 : 2).help(detail)
                    }
                    if let meter, !compact {
                        Capsule().fill(.white.opacity(0.15))
                            .overlay(Capsule().fill(accent).scaleEffect(x: CGFloat(meter.fraction), y: 1, anchor: .leading))
                            .frame(height: 3).accessibilityHidden(true)
                    }
                }
                Color.clear.frame(width: signalWidth, height: diameter)
            }
            .background(ProcessingSignal(running: running, accent: accent, diameter: diameter, width: signalWidth))
            if !compact && !steps.isEmpty {
                stages(steps, index: index)
            }
        }
        .foregroundColor(.white)
        .padding(.horizontal, 14).padding(.vertical, compact ? 6 : 10)
        .background(LinearGradient(colors: [Color(red: 0.035, green: 0.12, blue: 0.19),
                                            Color(red: 0.05, green: 0.22, blue: 0.26)],
                                   startPoint: .leading, endPoint: .trailing),
                    in: RoundedRectangle(cornerRadius: 13, style: .continuous))
    }

    private func stages(_ steps: [String], index: Int) -> some View {
        HStack(spacing: 0) {
            ForEach(steps.indices, id: \.self) { i in
                let current = i + 1 == index
                VStack(spacing: 4) {
                    HStack(spacing: 0) {
                        Rectangle().fill(.white.opacity(i == 0 ? 0 : 0.20)).frame(height: 1)
                        Circle().fill(current ? accent : .white.opacity(0.55)).frame(width: 6, height: 6)
                            .overlay(Circle().stroke(accent.opacity(current ? 0.55 : 0), lineWidth: 1).padding(-3))
                        Rectangle().fill(.white.opacity(i == steps.count - 1 ? 0 : 0.20)).frame(height: 1)
                    }.frame(height: 12)
                    Text(steps[i]).font(.caption.weight(current ? .bold : .regular))
                        .lineLimit(1).minimumScaleFactor(0.80)
                        .foregroundColor(current ? accent : .white.opacity(0.76))
                }
                .frame(maxWidth: .infinity).accessibilityAddTraits(current ? .isSelected : [])
            }
        }
    }
}

private struct ProcessingSignal: View {
    let running: Bool
    let accent: Color
    let diameter: CGFloat
    let width: CGFloat
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        Group {
            if running && !reduceMotion {
                TimelineView(.animation(minimumInterval: 1.0 / 24)) { tick in
                    signal(time: CGFloat(tick.date.timeIntervalSinceReferenceDate))
                }
            } else {
                signal(time: 0)
            }
        }.allowsHitTesting(false).accessibilityHidden(true)
    }

    private func signal(time: CGFloat) -> some View {
        Canvas(rendersAsynchronously: true) { context, size in
            let radius = diameter * 0.45
            let center = CGPoint(x: diameter / 2, y: size.height / 2)
            let ring = hexagon(center: center, radius: radius, angle: time * 0.25)
            let core = hexagon(center: center, radius: radius * 0.78, angle: 0)
            context.fill(core, with: .color(accent.opacity(0.08)))
            context.stroke(core, with: .color(accent.opacity(0.66)), lineWidth: 1)
            context.stroke(ring, with: .color(accent.opacity(0.68)),
                           style: StrokeStyle(lineWidth: 1.5, lineCap: .round, dash: [radius * 0.62, radius * 0.38]))
            if running {
                var lens = context
                lens.clip(to: core)
                let y = center.y + radius * 0.79 * sin(time * 2.2)
                let band = CGRect(x: 0, y: y - radius * 0.5, width: diameter, height: radius * 0.5)
                lens.fill(Path(band), with: .linearGradient(Gradient(colors: [.clear, accent.opacity(0.28)]),
                                                             startPoint: CGPoint(x: 0, y: band.minY),
                                                             endPoint: CGPoint(x: 0, y: y)))
                lens.fill(Path(CGRect(x: 0, y: y, width: diameter, height: 1)), with: .color(accent.opacity(0.80)))
            }
            context.translateBy(x: size.width - width, y: center.y)
            waves(context: &context, radius: radius, time: time)
        }
    }

    private func hexagon(center: CGPoint, radius: CGFloat, angle: CGFloat) -> Path {
        var path = Path()
        for i in 0..<6 {
            let a = angle + CGFloat(i) * .pi / 3
            let point = CGPoint(x: center.x + radius * sin(a), y: center.y - radius * cos(a))
            if i == 0 { path.move(to: point) } else { path.addLine(to: point) }
        }
        path.closeSubpath()
        return path
    }

    private func waves(context: inout GraphicsContext, radius: CGFloat, time: CGFloat) {
        var grid = Path()
        for i in 0...16 {
            let x = width * CGFloat(i) / 16
            let y = radius * (i % 4 == 0 ? 0.86 : 0.48)
            grid.move(to: CGPoint(x: x, y: -y))
            grid.addLine(to: CGPoint(x: x, y: y))
        }
        context.stroke(grid, with: .color(accent.opacity(0.14)), lineWidth: 0.8)
        for layer in 0..<3 {
            var wave = Path()
            let k = CGFloat(layer)
            let speed = time * (2.7 + 0.45 * k)
            for point in 0...80 {
                let u = CGFloat(point) / 80
                let envelope = sin(.pi * u) * radius * (running ? 0.56 : 0.17)
                let crest = sin(u * .pi * (5 + k) + speed + k)
                let ripple = sin(u * .pi * 12 - speed) * 0.30
                let p = CGPoint(x: u * width, y: envelope * (crest + ripple))
                if point == 0 { wave.move(to: p) } else { wave.addLine(to: p) }
            }
            context.stroke(wave, with: .color(accent.opacity([0.95, 0.50, 0.30][layer])),
                           lineWidth: layer == 0 ? 1.7 : 1)
        }
    }
}
