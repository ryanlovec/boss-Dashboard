import Foundation
import Combine

extension JSON {
    var trainingID: Int { self["id"].int }
    var trainingNode: Int { self["node_id"].int }
    var trainingPurpose: String { self["purpose"].string }
    var trainingMetric: String { self["key"].string }
}

struct TrainingDraft {
    var name = ""
    var purpose = ""
    var goal = ""
    var metric = ""
    var observation = ""
    var gesture = ""
    var expression = ""
    var custom = false
    var edited = false

    var ready: Bool {
        [name, purpose, goal, metric].allSatisfy { !$0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
    }

    mutating func use(_ value: JSON) {
        purpose = value.trainingPurpose
        metric = value["metric"].string
        goal = value["goal"].string
    }

    var fields: [String: Any] {
        ["name": name, "purpose": purpose, "metric": metric, "goal": goal,
         "observation": observation, "gesture": gesture, "expression": expression]
    }
}

/// 原生端只维护选区、筛选和草稿。标注核验、样例学习和比对均使用同一个本地服务。
@MainActor
final class TrainingStore: ObservableObject {
    let client: DashboardClient
    @Published private(set) var catalog = JSON()
    @Published private(set) var work = JSON()
    @Published private(set) var lines = [CoachLine]()
    @Published private(set) var comparing = false
    @Published private(set) var selection = Set<Int>()
    @Published private(set) var preview = JSON()
    @Published private(set) var editing = 0
    private(set) var resumeAt: Int?
    @Published private(set) var correcting = false
    @Published private(set) var loading = false
    @Published private(set) var writing = false
    @Published private(set) var previewing = false
    @Published private(set) var filter = "total"
    @Published var focused = 0
    @Published var draft = TrainingDraft()
    @Published var query = ""
    @Published var error = ""
    @Published var notice = ""
    private var pendingPreview: Task<Void, Never>?
    private var generation = 0

    init(client: DashboardClient) { self.client = client }

    var model: JSON { work["model"] }
    var mid: Int { model.trainingID }
    var sid: Int { work["session_id"].int }
    var nodes: [JSON] { model["nodes"].array }
    var presets: [JSON] { catalog["presets"].array }
    var items: [JSON] { work["report"]["items"].array }
    var item: JSON { items.first { $0.trainingNode == focused } ?? JSON() }
    var node: JSON { nodes.first { $0.trainingID == focused } ?? JSON() }
    var matches: [JSON] {
        items.filter { row in
            switch filter {
            case "total": return true
            case "covered": return row["status"].string == "matched"
            default: return row["kinds"].array.contains { $0.string == filter }
            }
        }
    }
    var visibleLines: [CoachLine] {
        query.isEmpty ? lines : lines.filter { $0.quote.localizedCaseInsensitiveContains(query) }
    }
    var selected: [CoachLine] { lines.filter { selection.contains($0.id) } }
    var selectionLabel: String {
        let rows = selected
        guard let first = rows.first, let last = rows.last else { return "未选原话" }
        return "已选 \(rows.count) 句 · \(first.stamp) – \(ReviewFormat.clock(last.row["end"].double))"
    }
    var canSave: Bool { draft.ready && !selection.isEmpty && !preview.isNull && !previewing && !writing }

    func open(modelID: Int? = nil, session: Int = 0, compare: Bool = false, focus: Int = 0,
              fromReview: Bool = false) async {
        generation += 1
        let version = generation
        pendingPreview?.cancel()
        loading = true
        error = ""
        notice = ""
        defer { if generation == version { loading = false } }
        do {
            let list = try await client.get("/api/training")
            let preferred = list["models"].array.first { !fromReview || $0["source_id"].int == session }
            let target = modelID ?? preferred?.trainingID ?? 0
            let next = try await client.post("/api/training/open", [
                "model_id": target, "session_id": session, "compare": compare && target != 0
            ])
            guard generation == version, !Task.isCancelled else { return }
            guard next["rows"].raw is [Any] else { throw DashboardFailure("话术训练数据格式不正确，请刷新。") }
            catalog = list
            work = next
            comparing = compare && target != 0
            lines = next["rows"].array.map(CoachLine.init)
            filter = "total"
            focused = items.first { $0.trainingNode == focus }?.trainingNode ?? items.first?.trainingNode ?? 0
            edit()
        } catch {
            if generation == version && !Task.isCancelled { self.error = error.localizedDescription }
        }
    }

    func refresh() async {
        await open(modelID: mid, session: sid, compare: comparing, focus: focused)
    }

    func selectFilter(_ key: String) {
        filter = key
        focused = matches.first?.trainingNode ?? 0
    }

    func edit(_ value: JSON = JSON(), correct: Bool = false) {
        editing = value.trainingID
        resumeAt = nil
        correcting = correct
        error = ""
        notice = ""
        query = ""
        draft = TrainingDraft()
        draft.name = mid == 0 ? "场次 \(sid) · 话术模型" : model["name"].string
        if editing > 0 {
            draft.use(value)
            draft.observation = value["observation"].string
            draft.expression = value["expression"].string
            draft.gesture = value["gesture"].string
            draft.edited = true
            draft.custom = !presets.contains { $0.trainingPurpose == draft.purpose }
        } else if let initial = presets.first {
            draft.use(initial)
        }
        let sample = correct ? item["match"] : value["sample"]
        let stale = value["stale"].bool && !correct
        select(stale ? [] : Set(sample["lines"].array.map(\.trainingID)))
        if stale { notice = "标杆字幕已更新，请重新勾选原话。" }
    }

    func choosePurpose(_ purpose: String) {
        draft.edited = true
        draft.custom = purpose.isEmpty
        if let preset = presets.first(where: { $0.trainingPurpose == purpose }) {
            draft.use(preset)
        } else { draft.purpose = "" }
    }

    func toggle(_ id: Int) {
        var next = selection
        if !next.insert(id).inserted { next.remove(id) }
        select(next)
    }

    func fillRange() {
        if let first = selection.min(), let last = selection.max() { select(Set(first...last)) }
    }

    func select(_ ids: Set<Int>) {
        pendingPreview?.cancel()
        selection = ids
        preview = JSON()
        previewing = false
        error = ""
        notice = ""
        guard !ids.isEmpty, !comparing else { return }
        previewing = true
        pendingPreview = Task { [weak self] in
            do {
                try await Task.sleep(nanoseconds: 120_000_000)
                guard let self else { return }
                let value = try await self.client.post("/api/training/preview", [
                    "session_id": self.sid, "lines": self.selected.map { $0.row.raw }
                ])
                guard !Task.isCancelled else { return }
                self.preview = value
                if !self.draft.edited { self.draft.use(value["suggestion"]) }
                self.previewing = false
            } catch {
                if !Task.isCancelled {
                    self?.error = error.localizedDescription
                    self?.previewing = false
                }
            }
        }
    }

    func waitForPreview() async { await pendingPreview?.value }

    func save() async {
        guard canSave else { return }
        var payload = draft.fields
        payload["node_id"] = editing
        payload["lines"] = selected.map { $0.row.raw }
        await write("save", fields: payload, message: "已保存，可继续标注或对标")
    }

    func correct(_ mode: String) async {
        let message = mode == "learn" ? "已学习新说法" : (mode == "missing" ? "已确认本场遗漏" : "已撤回纠正")
        await write("correct", fields: ["mode": mode, "node_id": focused,
                                       "lines": selected.map { $0.row.raw }], message: message)
    }

    func remove(whole: Bool) async {
        await write("remove", fields: ["whole": whole, "node_id": whole ? 0 : editing], message: "已删除，原始录像已保留")
    }

    private func write(_ action: String, fields: [String: Any], message: String) async {
        guard !loading, !writing else { return }
        writing = true
        error = ""
        defer { writing = false }
        let lastLine = selected.last?.id
        var data = fields
        data["model_id"] = mid
        data["revision"] = model["revision"].int
        data["session_id"] = sid
        do {
            let result = try await client.post("/api/training/\(action)", data)
            guard !Task.isCancelled else { return }
            await open(modelID: result["model_id"].int, session: sid, compare: action == "correct", focus: focused)
            if error.isEmpty {
                if action == "save", let lastLine { resumeAt = min(lines.count, lastLine + 1) }
                notice = message
            }
        } catch { self.error = error.localizedDescription }
    }
}
