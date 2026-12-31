import AVKit
import SwiftUI

@MainActor
struct ReviewEvidence: View {
    @ObservedObject var store: ReviewStore
    let archive: ReviewArchive
    let busy: Bool

    var body: some View {
        HStack(alignment: .top, spacing: 14) {
            VStack(alignment: .leading, spacing: 14) {
                ReviewVideo(clock: store.playback, frames: archive.frames, dialog: $store.dialog)
                Divider()
                if !archive.series.isEmpty {
                    HStack {
                        Text("数据曲线").font(.headline)
                        Spacer()
                        Picker("指标", selection: $store.metric) {
                            ForEach(archive.series) { item in Text(item.metric.label).tag(item.id) }
                        }.labelsHidden().fixedSize()
                    }
                    if let series = archive.series.first(where: { $0.id == store.metric }) {
                        ReviewCurve(clock: store.playback, series: series)
                    }
                } else {
                    if !busy {
                        Button { Task { await store.chooseSupplement(transcript: false) } } label: {
                            Label("导入分时经营数据", systemImage: "chart.xyaxis.line")
                        }.help("导入后可点击曲线定位录像")
                    } else {
                        Label("暂无数据曲线", systemImage: "chart.xyaxis.line").foregroundColor(.bossMuted)
                    }
                }
                if !archive.notes.isEmpty {
                    Divider()
                    Text("时间批注 · \(archive.notes.count)").font(.headline)
                    ForEach(archive.notes.indices, id: \.self) { index in
                        let note = archive.notes[index]
                        HStack(alignment: .firstTextBaseline, spacing: 10) {
                            Button(ReviewFormat.clock(note["time"].double)) { store.playback.seek(note["time"].double) }
                                .buttonStyle(.link).monospacedDigit()
                            Text(note["text"].string).textSelection(.enabled)
                        }
                    }
                }
            }.frame(minWidth: 300, maxWidth: .infinity, alignment: .leading).bossCard(padding: 15)
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    Text("逐句话术").font(.headline)
                    Spacer()
                    Text("\(archive.segments.count) 段").foregroundColor(.bossMuted)
                }
                if archive.segments.isEmpty {
                    if busy {
                        Text("正在处理本场材料").foregroundColor(.bossMuted)
                    } else {
                        Button { Task { await store.chooseSupplement(transcript: true) } } label: {
                            Label("导入文字稿", systemImage: "text.badge.plus")
                        }.help("支持 SRT 或带时间戳的 JSON")
                    }
                } else {
                    HStack {
                        TextField("搜索本场原话", text: $store.query).textFieldStyle(.roundedBorder)
                        if !store.query.isEmpty {
                            Button { store.query = "" } label: { Image(systemName: "xmark.circle.fill") }
                                .buttonStyle(.plain).accessibilityLabel("清除搜索")
                        }
                    }
                    let query = store.query.trimmingCharacters(in: .whitespacesAndNewlines)
                    let matches = archive.segments.indices.filter {
                        query.isEmpty || archive.segments[$0]["text"].string.localizedCaseInsensitiveContains(query)
                    }
                    ReviewTranscript(clock: store.playback, segments: archive.segments,
                                     matches: matches, searching: !query.isEmpty)
                    Divider()
                    HStack {
                        Text("话术前后对比").font(.headline)
                        Spacer()
                        Picker("对比窗口", selection: $store.span) {
                            ForEach([5, 15, 30, 60, 120, 300], id: \.self) { span in
                                Text("前后各 \(span) 秒").tag(span)
                            }
                        }.labelsHidden().fixedSize()
                    }
                    if !store.analysisError.isEmpty {
                        Text(store.analysisError).foregroundColor(.bossLive)
                        Button("重新读取") { Task { await store.readAnalysis() } }
                    } else if let analysis = store.analysis {
                        ReviewComparison(clock: store.playback, segments: archive.segments,
                                         analysis: analysis, span: store.span)
                    } else {
                        ProgressView("正在读取话术关联…").controlSize(.small)
                    }
                }
            }.frame(minWidth: 300, maxWidth: .infinity, alignment: .leading).bossCard(padding: 15)
        }
    }
}

@MainActor
private struct ReviewVideo: View {
    @ObservedObject var clock: ReviewPlayback
    let frames: [ReviewFrame]
    @Binding var dialog: ReviewDialog?

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("录像回放").font(.headline)
                Spacer()
                Button {
                    clock.player?.pause()
                    dialog = .note(clock.time)
                } label: {
                    Label("批注", systemImage: "bookmark")
                }
                if clock.player != nil {
                    Button {
                        clock.player?.pause()
                        dialog = .clip(clock.time, clock.duration)
                    } label: {
                        Label("剪辑", systemImage: "scissors")
                    }
                }
            }
            Group {
                if let player = clock.player, !clock.failed {
                    VideoPlayer(player: player)
                } else {
                    VStack(spacing: 10) {
                        Image(systemName: "video.slash").font(.title)
                        Text(clock.failed ? "录像无法播放，请检查文件或编码格式。" : "本场暂无可回放的录像。")
                    }.foregroundColor(.bossMuted).frame(maxWidth: .infinity, maxHeight: .infinity)
                        .background(Color.bossCanvas)
                }
            }.frame(height: 336).background(Color.black).clipShape(RoundedRectangle(cornerRadius: 9))
            HStack(spacing: 8) {
                Button { clock.seek(clock.time - 5) } label: { Image(systemName: "gobackward.5") }
                    .keyboardShortcut(.leftArrow, modifiers: .option).help("后退 5 秒")
                Text(ReviewFormat.clock(clock.time)).fontWeight(.bold).foregroundColor(.bossAccent)
                Slider(value: Binding(get: { clock.time }, set: { clock.seek($0) }), in: 0...clock.duration)
                    .tint(.bossAccent).accessibilityLabel("录像时间轴")
                Text(ReviewFormat.clock(clock.duration)).foregroundColor(.bossMuted)
                Button { clock.seek(clock.time + 5) } label: { Image(systemName: "goforward.5") }
                    .keyboardShortcut(.rightArrow, modifiers: .option).help("前进 5 秒")
            }.buttonStyle(.plain).monospacedDigit()
            if !frames.isEmpty { keyframes }
        }
    }

    private var keyframes: some View {
        let active = frames.reviewIndex(at: clock.time) { $0.time }
        return ScrollViewReader { proxy in
            ScrollView(.horizontal, showsIndicators: false) {
                LazyHStack(spacing: 8) {
                    ForEach(frames.indices, id: \.self) { index in
                        let frame = frames[index]
                        Button {
                            clock.seek(frame.time)
                        } label: {
                            ZStack(alignment: .bottom) {
                                AsyncImage(url: frame.url) { result in
                                    if let image = result.image { image.resizable().scaledToFit() }
                                    else if result.error != nil { Image(systemName: "photo") }
                                    else { ProgressView().controlSize(.small) }
                                }
                                .frame(width: 84, height: 76)
                                .background(Color.bossCanvas, in: RoundedRectangle(cornerRadius: 5))
                                .overlay(RoundedRectangle(cornerRadius: 5).strokeBorder(
                                    active == index ? Color.bossAccent : Color.bossLine,
                                    lineWidth: active == index ? 2 : 1))
                                if active == index {
                                    Text(ReviewFormat.clock(frame.time)).monospacedDigit().foregroundColor(.bossAccent)
                                        .padding(.horizontal, 6).padding(.vertical, 3)
                                        .background(.black.opacity(0.82), in: Capsule()).padding(.bottom, 4)
                                }
                            }
                        }.buttonStyle(.plain).help(ReviewFormat.clock(frame.time))
                            .accessibilityLabel("回看关键帧 \(ReviewFormat.clock(frame.time))")
                            .accessibilityAddTraits(active == index ? .isSelected : []).id(index)
                    }
                }
            }
            .frame(height: 84)
            .onAppear { if let active { proxy.scrollTo(active, anchor: .center) } }
            .onChange(of: active) { value in
                if let value { proxy.scrollTo(value, anchor: .center) }
            }
        }
    }
}

@MainActor
private struct ReviewCurve: View {
    @ObservedObject var clock: ReviewPlayback
    let series: ReviewSeries
    @State private var hoveredTime: Double?

    var body: some View {
        let cursor = hoveredTime ?? clock.time
        let duration = clock.duration
        VStack(spacing: 7) {
            HStack {
                Text("最高 \(series.metric.display(series.high))")
                Spacer()
                if let i = series.samples.reviewIndex(at: cursor, timestamp: { $0.time }) {
                    let sample = series.samples[i]
                    Text("\(ReviewFormat.clock(sample.time))   \(series.metric.display(sample.value))")
                        .foregroundColor(.bossAccent)
                }
            }
            GeometryReader { geometry in
                let width = max(1, geometry.size.width)
                let height = geometry.size.height
                Canvas { context, size in
                    for i in 0...2 {
                        let y = size.height * CGFloat(i) / 2
                        var guide = Path()
                        guide.move(to: CGPoint(x: 0, y: y))
                        guide.addLine(to: CGPoint(x: size.width, y: y))
                        context.stroke(guide, with: .color(.bossLine), style: StrokeStyle(lineWidth: 1, dash: [3, 4]))
                    }
                    let range = series.high - series.low
                    let points = series.plot.map { item -> CGPoint in
                        let fraction = range > 0 ? (series.high - item.value) / range : 0.5
                        return CGPoint(x: size.width * CGFloat(item.time / duration),
                                       y: 4 + (size.height - 8) * CGFloat(fraction))
                    }
                    var curve = Path()
                    curve.addLines(points)
                    if let first = points.first, let last = points.last, last.x > first.x {
                        var area = curve
                        area.addLine(to: CGPoint(x: last.x, y: size.height))
                        area.addLine(to: CGPoint(x: first.x, y: size.height))
                        area.closeSubpath()
                        context.fill(area, with: .linearGradient(
                            Gradient(colors: [.bossAccent.opacity(0.34), .bossAccent.opacity(0.02)]),
                            startPoint: .zero, endPoint: CGPoint(x: 0, y: size.height)))
                    }
                    context.stroke(curve, with: .color(.bossAccent),
                                   style: StrokeStyle(lineWidth: 2.2, lineJoin: .round))
                    if points.count < 80 {
                        for point in points {
                            let dot = CGRect(x: point.x - 2, y: point.y - 2, width: 4, height: 4)
                            context.fill(Path(ellipseIn: dot), with: .color(.bossAccent))
                        }
                    }
                }
                Rectangle().fill(Color.bossInk.opacity(0.7)).frame(width: 1, height: height)
                    .offset(x: width * CGFloat(cursor / duration))
                Color.clear.contentShape(Rectangle())
                    .onContinuousHover { phase in
                        switch phase {
                        case .active(let location):
                            hoveredTime = clock.duration * Double(max(0, min(1, location.x / width)))
                        case .ended: hoveredTime = nil
                        }
                    }
                    .gesture(DragGesture(minimumDistance: 0).onEnded { value in
                        clock.seek(clock.duration * Double(value.location.x / width))
                    })
            }.frame(height: 106).clipped()
            HStack {
                Text("最低 \(series.metric.display(series.low))")
                Spacer()
                Text("00:00:00 – \(ReviewFormat.clock(clock.duration))")
            }
        }
        .monospacedDigit().foregroundColor(.bossMuted)
        .accessibilityElement(children: .combine)
        .accessibilityLabel("\(series.metric.label)曲线")
        .accessibilityAdjustableAction { direction in
            clock.seek(clock.time + (direction == .increment ? 5 : -5))
        }
    }
}
