import Foundation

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
        store.draft.name = "离线标杆"
        store.draft.observation = "验收标注"
        await store.save()
        precondition(store.mid > 0 && store.nodes.count == 1, store.error)
        store.edit(store.nodes[0])
        store.toggle(2)
        await store.waitForPreview()
        store.choosePurpose("开场引流")
        await store.save()
        precondition(store.nodes[0]["sample"]["quote"].string == "开场。", store.error)
        store.toggle(2)
        await store.waitForPreview()
        store.choosePurpose("商品演示")
        await store.save()
        precondition(store.nodes.count == 2, store.error)
        await store.open(modelID: store.mid, session: id+1, compare: true)
        precondition(store.work["report"]["counts"]["order"].int == 2, store.error)
        store.selectFilter("order")
        precondition(store.matches.count == 2 && store.item["match"]["time"].int == 3)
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
}
