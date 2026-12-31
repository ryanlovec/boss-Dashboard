import SwiftUI

/// 装饰性广播图标，不表示音量或在线人数。只让图标随时间刷新。
struct MonitorSignal: View {
    var active = true
    var compact = false
    var tint = Color.bossLive
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.controlActiveState) private var controlState

    var body: some View {
        Group {
            if active && !reduceMotion && controlState != .inactive {
                TimelineView(.animation(minimumInterval: 1.0 / 20)) { tick in
                    drawing(time: CGFloat(tick.date.timeIntervalSinceReferenceDate))
                }
            } else {
                drawing(time: 0)
            }
        }
        .accessibilityHidden(true).allowsHitTesting(false)
    }

    private func drawing(time: CGFloat) -> some View {
        Canvas(rendersAsynchronously: true) { context, size in
            let radius = min(size.width, size.height) * 0.5
            guard radius > 0 else { return }
            context.translateBy(x: size.width / 2, y: size.height / 2)
            if !compact {
                halo(&context, radius: radius, time: time)
            }
            let step = radius * (compact ? 0.34 : 0.067)
            var bars = Path()
            for index in -2...2 {
                let i = CGFloat(index)
                let beat = 0.65 + 0.35 * cos(time * 4 - i * 1.3)
                let length = step * (0.6 + (2 - abs(i)) * beat)
                bars.move(to: CGPoint(x: step * i, y: -length))
                bars.addLine(to: CGPoint(x: step * i, y: length))
            }
            context.stroke(bars, with: .color(compact ? tint : .bossAccent),
                           style: StrokeStyle(lineWidth: step * 0.57, lineCap: .round))
        }
    }

    private func halo(_ context: inout GraphicsContext, radius: CGFloat, time: CGFloat) {
        let mint = Color.bossAccent
        let blue = Color(red: 0.26, green: 0.58, blue: 1)
        let glow = Gradient(colors: [mint.opacity(0.16), mint.opacity(0.04), blue.opacity(0.14), .clear])
        let bounds = CGRect(x: -radius, y: -radius, width: 2 * radius, height: 2 * radius)
        context.fill(Path(ellipseIn: bounds),
                     with: .radialGradient(glow, center: .zero, startRadius: 0, endRadius: radius))

        // 两组交错的闭合曲线，像信号从中心向外扩散。
        let pigment = Gradient(colors: [blue, mint, .white, mint, blue])
        let shade = GraphicsContext.Shading.linearGradient(pigment,
            startPoint: CGPoint(x: -radius, y: radius * 0.5),
            endPoint: CGPoint(x: radius, y: -radius * 0.5))
        for band in 0..<17 {
            let depth = CGFloat(band) / 16
            var wave = Path()
            for sample in 0..<96 {
                let angle = CGFloat(sample) * .pi / 48
                let swell = sin(3 * angle + time * 0.9 - depth * 3) * 0.12
                let ripple = cos(5 * angle - time * 0.65 + depth * 2) * 0.065
                let distance = radius * (0.45 + depth * 0.24 + swell + ripple)
                let point = CGPoint(x: cos(angle) * distance, y: sin(angle) * distance)
                if sample == 0 { wave.move(to: point) } else { wave.addLine(to: point) }
            }
            wave.closeSubpath()
            var line = context
            line.opacity = band == 0 || band == 16 ? 0.77 : 0.28
            line.stroke(wave, with: shade, lineWidth: 1)
        }

        let orbit = radius * 0.91
        let track = CGRect(x: -orbit, y: -orbit, width: orbit * 2, height: orbit * 2)
        context.stroke(Path(ellipseIn: track), with: .color(mint.opacity(0.29)),
                       style: StrokeStyle(lineWidth: 1.5, dash: [1, 5]))
        for i in 0..<3 {
            let angle = time * 0.36 + CGFloat(i) * .pi * 2 / 3
            var segment = Path()
            segment.addArc(center: .zero, radius: orbit, startAngle: .radians(Double(angle - 0.43)),
                           endAngle: .radians(Double(angle)), clockwise: false)
            context.stroke(segment, with: shade, lineWidth: 1.5)
            let x = orbit * cos(angle)
            let y = orbit * sin(angle)
            let dot = CGRect(x: x - 3, y: y - 3, width: 6, height: 6)
            context.fill(Path(ellipseIn: dot.insetBy(dx: -4, dy: -4)), with: .color(mint.opacity(0.16)))
            context.fill(Path(ellipseIn: dot), with: .color(mint))
        }
    }
}
