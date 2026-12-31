import SwiftUI

@MainActor
final class UploadProgress: ObservableObject {
    struct Reading {
        var sent: Int64 = 0
        var total: Int64 = 0
        var speed: Int64 = 0
        var accepted = false

        var validating: Bool { total > 0 && sent >= total }
        var fraction: Double {
            if accepted { return 1 }
            return total > 0 ? min(1, Double(sent) / Double(total)) : 0
        }
        var title: String {
            if accepted { return "已加入处理队列" }
            if validating { return "传输完成，正在校验并归档" }
            return sent == 0 && total == 0 ? "准备导入" : "正在传入本机档案"
        }
        var amount: String {
            let bytes = ByteCountFormatter.string(fromByteCount: sent, countStyle: .file)
            if total == 0 { return sent == 0 ? "正在读取文件信息" : bytes }
            return bytes + " / " + ByteCountFormatter.string(fromByteCount: total, countStyle: .file)
        }
    }

    @Published private(set) var reading = Reading()
    private var revision = 0
    private var started: TimeInterval = 0
    private var lastUpdate: TimeInterval = 0

    func reset() {
        revision += 1
        reading = Reading()
    }

    func begin(fileSize: Int64) -> @MainActor @Sendable (Int64, Int64) -> Void {
        revision += 1
        let id = revision
        started = ProcessInfo.processInfo.systemUptime
        lastUpdate = 0
        reading = Reading(total: fileSize)
        return { [weak self] sent, expected in
            guard let self, self.revision == id, sent >= self.reading.sent else { return }
            let now = ProcessInfo.processInfo.systemUptime
            let total = expected > 0 ? expected : fileSize
            // 大文件只更新进度组件，保留首个和最后一个字节回调。
            guard now - self.lastUpdate >= 0.075 || (total > 0 && sent >= total) else { return }
            self.lastUpdate = now
            let elapsed = now - self.started
            let rate = elapsed >= 0.4 ? Int64(Double(sent) / elapsed) : 0
            self.reading = Reading(sent: sent, total: total, speed: rate)
        }
    }

    func accept() {
        revision += 1
        reading = Reading(sent: max(reading.sent, reading.total), total: reading.total, accepted: true)
    }
}

@MainActor
struct UploadMeter: View {
    @ObservedObject var progress: UploadProgress
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    private let blue = Color(red: 0.08, green: 0.42, blue: 0.81)

    var body: some View {
        let value = progress.reading
        let percentage = value.total > 0 || value.accepted ? "\(Int(value.fraction * 100))%" : "—"
        VStack(spacing: 9) {
            HStack(spacing: 8) {
                Image(systemName: value.accepted ? "checkmark.circle.fill" : value.validating ? "doc.text.magnifyingglass" : "arrow.up.forward.circle.fill")
                    .foregroundColor(.bossAccent)
                Text(value.title).font(.headline)
                Spacer()
                Text(percentage).font(.system(size: 22, weight: .bold, design: .rounded))
                    .monospacedDigit().foregroundColor(value.validating ? .bossAccent : blue)
            }
            track(value)
            HStack {
                Text(value.amount)
                Spacer()
                if value.speed > 0 && !value.validating {
                    Text("平均 " + ByteCountFormatter.string(fromByteCount: value.speed, countStyle: .file) + "/s")
                }
            }
            .font(.caption).monospacedDigit().foregroundColor(.bossMuted)
        }
        .bossCard(padding: 14)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(value.title)
        .accessibilityValue("\(percentage)，\(value.amount)")
    }

    private func track(_ value: UploadProgress.Reading) -> some View {
        GeometryReader { geometry in
            let width = geometry.size.width
            let ratio = CGFloat(value.fraction)
            let edge = width * ratio
            let endColor = value.validating ? Color.bossAccent : blue
            ZStack(alignment: .leading) {
                Capsule().fill(Color.bossLine.opacity(0.66))
                Capsule().fill(LinearGradient(colors: [.bossAccent, Color(red: 0.04, green: 0.75, blue: 0.69), endColor],
                                               startPoint: .leading, endPoint: .trailing))
                    .scaleEffect(x: ratio, y: 1, anchor: .leading)
                if !reduceMotion && !value.accepted {
                    // 流光只在已传部分移动。等待服务确认期间继续扫过完整轨道。
                    TimelineView(.animation(minimumInterval: 1.0 / 30)) { clock in
                        let phase = clock.date.timeIntervalSinceReferenceDate.truncatingRemainder(dividingBy: 1.6) / 1.6
                        let streak = width * 0.28
                        LinearGradient(colors: [.clear, .white.opacity(0.72), .clear],
                                       startPoint: .leading, endPoint: .trailing)
                            .frame(width: streak)
                            .offset(x: (width + streak) * CGFloat(phase) - streak)
                            .frame(width: width, alignment: .leading)
                    }
                    .mask(Capsule().scaleEffect(x: ratio, y: 1, anchor: .leading))
                }
                if ratio > 0 && !value.accepted {
                    Circle().fill(Color.bossPanel).frame(width: 10, height: 10)
                        .overlay(Circle().stroke(endColor, lineWidth: 2))
                        .shadow(color: endColor.opacity(0.42), radius: 3)
                        .offset(x: min(max(0, edge - 5), width - 10))
                }
            }
            .frame(height: 8)
            .animation(reduceMotion ? nil : .easeOut(duration: 0.16), value: ratio)
        }.frame(height: 8)
    }
}
