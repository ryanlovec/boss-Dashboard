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
        }
        print("Swift DashboardClient decoded archive", args[3])
    }
}
