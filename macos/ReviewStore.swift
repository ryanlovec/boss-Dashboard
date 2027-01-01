import AppKit
import AVKit
import Combine
import UniformTypeIdentifiers

// 播放进度只刷新时间轴，避免整份报告随视频时钟重绘。
@MainActor
final class ReviewPlayback: ObservableObject {
    @Published private(set) var player: AVPlayer?
    @Published private(set) var time = 0.0
    @Published private(set) var duration = 1.0
    @Published private(set) var failed = false
    private var observer: Any?
    private var status: AnyCancellable?
    private var videoURL: URL?
    private var seekingTo: Double?
    private var ready = false
    private var playAfterSeek = false

    func prepare(url: URL?, duration fallback: Double, replace: Bool) {
        guard videoURL != url || replace || failed else {
            if !ready { duration = fallback }
            return
        }
        stop()
        duration = fallback
        guard let url else { return }
        videoURL = url
        let item = AVPlayerItem(url: url)
        let video = AVPlayer(playerItem: item)
        player = video
        status = item.publisher(for: \.status).receive(on: DispatchQueue.main).sink { [weak self, weak item] state in
            guard let self, let item, self.player?.currentItem === item else { return }
            self.failed = state == .failed
            self.ready = state == .readyToPlay
            guard self.ready else { return }
            let seconds = item.duration.seconds
            if seconds.isFinite, seconds > 0 { self.duration = seconds }
            self.seek(self.time, play: self.playAfterSeek)
        }
        observer = video.addPeriodicTimeObserver(forInterval: CMTime(value: 1, timescale: 4),
                                                  queue: .main) { [weak self, weak video] stamp in
            Task { @MainActor in
                guard let self, let video, self.player === video, self.ready,
                      self.seekingTo == nil, stamp.seconds.isFinite else { return }
                self.time = max(0, min(self.duration, stamp.seconds))
            }
        }
    }

    func seek(_ seconds: Double) { seek(seconds, play: false) }

    func seek(_ seconds: Double, play: Bool) {
        playAfterSeek = play
        let target = max(0, min(duration, seconds))
        time = target
        player?.pause()
        guard let player, ready else { return }
        seekingTo = target
        player.seek(to: CMTime(seconds: target, preferredTimescale: 600),
                    toleranceBefore: .zero, toleranceAfter: .zero) { [weak self, weak player] finished in
            DispatchQueue.main.async {
                guard let self, self.player === player, self.seekingTo == target else { return }
                self.seekingTo = nil
                let resume = finished && self.playAfterSeek
                self.playAfterSeek = false
                if resume { player?.play() }
            }
        }
    }

    func stop() {
        player?.pause()
        if let observer { player?.removeTimeObserver(observer) }
        observer = nil
        status = nil
        ready = false
        playAfterSeek = false
        seekingTo = nil
        player = nil
        videoURL = nil
        failed = false
    }
}

enum ReviewDialog: Identifiable {
    case note(Double)
    case clip(Double, Double)
    case supplement(URL, transcript: Bool)
    case retry

    var id: String {
        switch self {
        case .note: return "note"
        case .clip: return "clip"
        case .supplement: return "supplement"
        case .retry: return "retry"
        }
    }
}

@MainActor
final class ReviewStore: ObservableObject {
    let client: DashboardClient
    let id: Int
    let playback = ReviewPlayback()
    let transfer = UploadProgress()
    @Published private(set) var archive: ReviewArchive?
    @Published private(set) var generation = 0
    @Published private(set) var analysis: [JSON]?
    @Published private(set) var loadError = ""
    @Published private(set) var analysisError = ""
    @Published private(set) var working = false
    @Published var dialog: ReviewDialog?
    @Published var actionError = ""
    @Published var revision = 0
    @Published var tab = "六维复盘"
    @Published var selectedAxis: Int?
    @Published var query = ""
    @Published var span = 30
    @Published var metric = ""

    private var path: String { "/api/sessions/\(id)" }
    private let refresh: () async -> Void

    init(client: DashboardClient, id: Int, refresh: @escaping () async -> Void) {
        self.client = client
        self.id = id
        self.refresh = refresh
    }

    func load() async {
        loadError = ""
        do {
            let next = try await ReviewArchive.read(client: client, id: id)
            try Task.checkCancellation()
            let preparing = ["recording", "processing", "queued"]
            let replaced = preparing.contains(archive?.session["status"].string ?? "")
                && !preparing.contains(next.session["status"].string)
            let videoURL = next.session["has_video"].bool ? client.url(path + "/video") : nil
            playback.prepare(url: videoURL, duration: next.duration, replace: replaced)
            if !next.series.contains(where: { $0.id == metric }) { metric = next.series.first?.id ?? "" }
            if replaced { selectedAxis = nil }
            archive = next
            analysis = nil
            analysisError = ""
            generation += 1
        } catch {
            if !Task.isCancelled { loadError = error.localizedDescription }
        }
    }

    func readAnalysis() async {
        guard let archive, !archive.segments.isEmpty, analysis == nil else { return }
        analysisError = ""
        do {
            let data = try await client.get(path + "/analysis")
            try Task.checkCancellation()
            analysis = data.array
        } catch {
            if !Task.isCancelled { analysisError = error.localizedDescription }
        }
    }

    func showEvidence(_ seconds: Double) {
        query = ""
        playback.seek(seconds)
        tab = "录像与话术"
    }

    func syncCommerce() async {
        guard !working else { return }
        working = true
        actionError = ""
        defer { working = false }
        do {
            try await client.post(path + "/sync", [:])
            await refresh()
        } catch {
            actionError = error.localizedDescription
        }
    }

    func chooseSupplement(transcript: Bool) async {
        let picker = NSOpenPanel()
        let formats = transcript ? ["srt", "json"] : ["csv", "xlsx", "jsonl"]
        picker.allowedContentTypes = formats.compactMap { UTType(filenameExtension: $0) }
        picker.title = transcript ? "导入带时间戳的文字稿" : "导入经营数据"
        picker.prompt = "选择"
        picker.allowsMultipleSelection = false
        guard await picker.begin() == .OK, let source = picker.url else { return }
        dialog = .supplement(source, transcript: transcript)
    }

    func submit(_ request: ReviewDialog, text: String, offset: Double, start: Double, end: Double) async {
        guard !working else { return }
        if case .supplement = request { transfer.reset() }
        working = true
        actionError = ""
        defer { working = false }
        do {
            switch request {
            case .retry:
                _ = try await client.post(path + "/retry", [:])
            case let .note(time):
                _ = try await client.post(path + "/notes", ["time": time, "text": text])
            case let .supplement(file, transcript):
                let fields = file.pathExtension.lowercased() == "jsonl" ? ["offset": String(offset)] : [:]
                let endpoint = transcript ? "/transcript" : "/metrics"
                _ = try await client.upload(path + endpoint, file: file, fields: fields, progress: transfer)
            case .clip:
                let endpoint = path + "/clip?start=\(start)&end=\(end)"
                guard try await save(endpoint, name: "录像片段-场次\(id)-\(Int(start))秒.mp4") != nil else { return }
                dialog = nil
                return
            }
            dialog = nil
            await refresh()
            revision += 1
        } catch {
            actionError = error.localizedDescription
        }
    }

    func export(_ format: String) async {
        guard !working else { return }
        working = true
        actionError = ""
        defer { working = false }
        let label = ["srt", "txt"].contains(format) ? "文字稿" : "复盘报告"
        // 服务端的 pdf 路由返回可打印网页，不能把内容直接保存成 .pdf。
        let suffix = format == "pdf" ? "html" : format
        do {
            let destination = try await save(path + "/export/" + format, name: "\(label)-场次\(id).\(suffix)")
            if format == "pdf", let destination, !NSWorkspace.shared.open(destination) {
                actionError = "已保存网页，请用浏览器打开并通过打印菜单存为 PDF。"
            }
        } catch {
            actionError = error.localizedDescription
        }
    }

    private func save(_ endpoint: String, name: String) async throws -> URL? {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = name
        panel.canCreateDirectories = true
        if let type = UTType(filenameExtension: (name as NSString).pathExtension) {
            panel.allowedContentTypes = [type]
        }
        guard await panel.begin() == .OK, let destination = panel.url else { return nil }
        try await client.download(endpoint, to: destination)
        return destination
    }
}
