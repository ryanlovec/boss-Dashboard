import Foundation
import AVKit
import SwiftUI

/// 使用发布应用的网络客户端和复盘数据类型测试本机回环接口。
@main
struct VerifyArchive {
    static func main() async throws {
        let args = CommandLine.arguments
        guard args.count == 4, let base = URL(string: args[1]), base.host == "127.0.0.1",
              let id = Int(args[2]) else { throw DashboardFailure("验收地址或场次编号无效") }
        let client = DashboardClient(base: base)
        let archive = try await ReviewArchive.read(client: client, id: id)
        precondition(archive.session["status"].string == args[3])
        precondition(archive.segments.map { $0["text"].string } == ["开场。", "展示商品。"])
        precondition(archive.segments[0]["avg_logprob"].isNull)
        precondition(archive.segments[1]["avg_logprob"].reviewNumber == -0.25)
        if args[3] == "pending_review" {
            let coach = try await CoachArchive.read(client: client, id: id, generation: 1, span: 60)
            precondition(coach.lines.count == 2 && archive.report["radar"].array.count == 6)
            precondition(!archive.frames.isEmpty)
            let exported = try await client.get("/api/sessions/\(id)/export/json")
            precondition(exported["segments"].array.count == 2)
            try await training(client, id)
        }
        print("Swift DashboardClient decoded archive", args[3])
    }

    @MainActor
    static func training(_ client: DashboardClient, _ id: Int) async throws {
        let store = TrainingStore(client: client)
        await store.open(modelID: 0, session: id)
        precondition(store.lines.count == 2, store.error)
        store.toggle(1)
        store.toggle(2)
        await store.waitForPreview()
        precondition(store.canSave && store.preview["lines"].array.count == 2, store.error)
        _ = NSApplication.shared
        try layout(TrainingEditor(store: store), name: "标杆标注")
        store.draft.name = "离线标杆"
        store.draft.observation = "验收标注"
        await store.save()
        precondition(store.mid > 0 && store.nodes.count == 1, store.error)
        store.edit(store.nodes[0])
        store.toggle(2)
        await store.waitForPreview()
        store.choosePurpose("开场引流")
        await store.save()
        precondition(store.nodes[0]["sample"]["quote"].string == "开场。" && store.resumeAt == 2, store.error)
        store.toggle(2)
        await store.waitForPreview()
        store.choosePurpose("商品演示")
        await store.save()
        precondition(store.nodes.count == 2, store.error)
        await store.open(modelID: store.mid, session: id+1, compare: true)
        precondition(store.work["report"]["counts"]["order"].int == 2, store.error)
        store.selectFilter("order")
        precondition(store.matches.count == 2 && store.item["match"]["time"].int == 3)
        try layout(TrainingReport(store: store, replay: { _, _ in }), name: "新人对标")
        try await checkPlayback(client, clip: TrainingClip(id: id, sample: store.node["sample"]), duration: 6)
        try await checkPlayback(client, clip: TrainingClip(id: id+1, sample: store.item["match"]), duration: 7)
        store.edit(store.node, correct: true)
        precondition(store.selection == Set([2]))
        await store.correct("learn")
        precondition(store.node["examples"].int == 2 && store.item["corrected"].bool, store.error)
        await store.correct("missing")
        precondition(store.item["status"].string == "missing", store.error)
        await store.correct("clear")
        precondition(store.item["status"].string == "matched", store.error)
        await store.remove(whole: true)
        precondition(store.catalog["models"].array.isEmpty && store.error.isEmpty, store.error)
        print("Swift TrainingStore selected, saved, edited, compared, corrected and removed")
    }

    @MainActor
    static func layout<Content: View>(_ view: Content, name: String) throws {
        let host = NSHostingView(rootView: view)
        let size = host.fittingSize
        guard size.width.isFinite, size.height.isFinite, size.width > 0, size.height > 0 else {
            throw DashboardFailure("\(name) 无法计算布局。")
        }
        host.setFrameSize(size)
        host.layoutSubtreeIfNeeded()
        print("SwiftUI layout", name, size)
    }

    @MainActor
    static func checkPlayback(_ client: DashboardClient, clip: TrainingClip, duration: Double) async throws {
        let playback = ReviewPlayback()
        defer { playback.stop() }
        clip.play(on: playback, client: client)
        guard let player = playback.player else { throw DashboardFailure("播放器没有创建") }
        player.isMuted = true
        let start = clip.sample["time"].double, end = clip.sample["end"].double
        var advanced = false
        for _ in 0..<120 {
            try await Task.sleep(nanoseconds: 100_000_000)
            if playback.failed { break }
            let time = player.currentTime().seconds
            if player.rate > 0, time < start - 0.15 { throw DashboardFailure("回放起点早于所选原话") }
            if player.rate > 0, time > start + 0.04, time < end { advanced = true }
            if advanced, player.rate == 0, abs(time-end) < 0.15, abs(playback.duration-duration) < 0.15 {
                print("AVPlayer played training clip", clip.id, start, end, "stopped", time)
                return
            }
        }
        let message = player.currentItem?.error?.localizedDescription ?? "未按预期起停"
        throw DashboardFailure("场次 \(clip.id) 原生回放 \(start) 到 \(end) 秒失败，当前位置 \(player.currentTime().seconds) 秒，\(message)")
    }
}
