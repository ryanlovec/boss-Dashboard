import SwiftUI

private struct TeamMember: Identifiable {
    let data: JSON
    var id: Int { data["id"].int }
    var name: String { data["name"].string }
    var group: String { data["team"].string }
}

private struct TeamQuote: Identifiable {
    let id: Int
    let name: String
    let data: JSON
    var text: String { data["quote"].string }
    var category: String { data["category"].string }
}

private struct TeamReport {
    let days: Int
    let weekly: JSON
    let members: [TeamMember]
    let quotes: [TeamQuote]
    let groups: [String]
    let categories: [String]

    init(client: DashboardClient, days: Int) async throws {
        let response = try await client.get("/api/team?days=\(days)")
        let people = response["anchors"].array.map { TeamMember(data: $0) }
        let names = Dictionary(uniqueKeysWithValues: people.map { ($0.id, $0.name) })
        let findings = response["findings"].array.enumerated().compactMap { index, item -> TeamQuote? in
            guard !item["quote"].string.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return nil }
            return TeamQuote(id: index, name: names[item["anchor_id"].int] ?? "未关联主播", data: item)
        }
        self.days = days
        weekly = response["weekly"]
        members = people
        quotes = findings
        groups = Set(people.map(\.group)).subtracting([""]).sorted()
        categories = Set(findings.map(\.category)).subtracting([""]).sorted()
    }

    func ranking(group: String, by metric: String, descending: Bool) -> [TeamMember] {
        members.filter { group.isEmpty || $0.group == group }.sorted {
            let lhs = $0.data[metric].reviewNumber
            let rhs = $1.data[metric].reviewNumber
            if let lhs, let rhs, lhs != rhs { return descending ? lhs > rhs : lhs < rhs }
            if lhs == rhs { return $0.id < $1.id }
            return lhs != nil
        }
    }
}

private let teamMetrics = [ReviewMetric(id: "sessions", label: "场次")] + ReviewMetric.all.filter {
    ["duration", "peak_online", "avg_online", "entered", "comments", "follows", "clicks", "orders", "gmv"].contains($0.id)
}

struct TeamWorkspace: View {
    let client: DashboardClient
    let sessions: [JSON]
    let anchors: [JSON]
    let health: JSON
    let library: Bool
    let openReview: (Int, Double?) -> Void
    let editCriteria: () -> Void
    var criteria: [JSON] = []

    @State private var days = 7
    @State private var report: TeamReport? = nil
    @State private var failure = ""
    @State private var refresh = 0
    @State private var group = ""
    @State private var metric = "sessions"
    @State private var descending = true
    @State private var selected: Int? = nil
    @State private var search = ""
    @State private var category = ""

    // 只对影响汇总的变化重新取数，忽略实时在线人数等轮询字段。
    private var reportInput: [String] {
        let records = sessions.map { "\($0["id"].int)/\($0["status"].string)/\($0["report_updated"].int)" }
        let people = anchors.flatMap { [String($0["id"].int), $0["name"].string, $0["team"].string] }
        let dimensions = criteria.flatMap { [$0["name"].string, $0["description"].string] }
        return [String(days), String(refresh)] + records + people + dimensions
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            controls
            if !failure.isEmpty {
                HStack {
                    Label(failure, systemImage: "exclamationmark.triangle").foregroundColor(.orange)
                    Spacer()
                    Button("重试") { refresh += 1 }
                }
                .bossCard()
            }
            if let report, report.days == days {
                if library {
                    quotes(report)
                } else {
                    comparison(report)
                }
            } else if failure.isEmpty {
                ProgressView("正在读取复盘记录…").frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .padding(22)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .task(id: reportInput) {
            failure = ""
            do {
                let data = try await TeamReport(client: client, days: days)
                try Task.checkCancellation()
                if !data.groups.contains(group) { group = "" }
                if !data.categories.contains(category) { category = "" }
                report = data
            } catch {
                if !Task.isCancelled { failure = error.localizedDescription }
            }
        }
    }

    private var controls: some View {
        HStack(spacing: 10) {
            if library {
                HStack(spacing: 7) {
                    Image(systemName: "magnifyingglass").foregroundColor(.bossMuted)
                    TextField("搜索话术或主播", text: $search).textFieldStyle(.plain)
                    if !search.isEmpty {
                        Button { search = "" } label: { Image(systemName: "xmark.circle.fill") }
                            .buttonStyle(.plain).foregroundColor(.bossMuted).help("清除搜索")
                    }
                }
                .padding(.horizontal, 10).frame(maxWidth: 350, minHeight: 30)
                .background(Color.bossPanel, in: RoundedRectangle(cornerRadius: 8))
                .overlay(RoundedRectangle(cornerRadius: 8).stroke(Color.bossLine))
                Picker("类别", selection: $category) {
                    Text("全部类别").tag("")
                    ForEach(report?.categories ?? [], id: \.self) { Text($0).tag($0) }
                }.labelsHidden().frame(width: 110)
            } else {
                Picker("团队", selection: $group) {
                    Text("全部团队").tag("")
                    ForEach(report?.groups ?? [], id: \.self) { Text($0).tag($0) }
                }.labelsHidden().frame(width: 134)
                Picker("排序指标", selection: $metric) {
                    ForEach(teamMetrics) { Text("按" + $0.label).tag($0.id) }
                }.labelsHidden().frame(width: 120)
                Button { descending.toggle() } label: {
                    Image(systemName: descending ? "arrow.down" : "arrow.up")
                }.help(descending ? "降序排列，点击切换到升序" : "升序排列，点击切换到降序")
            }
            Spacer(minLength: 4)
            Picker("统计周期", selection: $days) {
                ForEach([7, 30, 90, 365], id: \.self) { Text("近 \($0) 天").tag($0) }
            }.pickerStyle(.segmented).labelsHidden().frame(width: 292)
            Button { refresh += 1 } label: { Image(systemName: "arrow.clockwise") }.help("刷新统计")
        }
    }

    private func comparison(_ data: TeamReport) -> some View {
        let rows = data.ranking(group: group, by: metric, descending: descending)
        let active = rows.first { $0.id == selected } ?? rows.first
        return ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                if !data.weekly.isNull { TeamWeeklyReport(weekly: data.weekly) }
                if let active {
                    TeamRanking(rows: rows, active: active.id, metric: $metric, descending: $descending) {
                        selected = $0
                    }
                    TeamScores(member: active, editCriteria: editCriteria).id(active.id)
                } else {
                    placeholder("person.2", "暂无可比较的主播", "请先在主播管理中添加主播。")
                }
                TeamQuestionView(client: client, health: health,
                                 hasReport: sessions.prefix(50).contains { $0["has_report"].bool })
            }.padding(.bottom, 4)
        }
    }

    @ViewBuilder
    private func quotes(_ data: TeamReport) -> some View {
        let query = search.trimmingCharacters(in: .whitespacesAndNewlines)
        let matches = data.quotes.filter {
            (category.isEmpty || category == $0.category) &&
                (query.isEmpty || $0.name.localizedCaseInsensitiveContains(query) ||
                    $0.text.localizedCaseInsensitiveContains(query))
        }
        if matches.isEmpty {
            if data.quotes.isEmpty {
                placeholder("text.quote", "所选时间内暂无原话", "切换统计周期，或前往复盘工作台分析带有文字稿的场次。")
            } else {
                placeholder("magnifyingglass", "没有匹配的话术", "请更换关键词或选择其他类别。")
                Button("清除筛选") { search = ""; category = "" }
                    .frame(maxWidth: .infinity)
            }
        } else {
            Text("共 \(matches.count) 条话术").font(.callout).foregroundColor(.bossMuted)
            ScrollView {
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 346), spacing: 14, alignment: .top)],
                          alignment: .leading, spacing: 14) {
                    ForEach(matches) { item in
                        TeamQuoteCard(item: item, openReview: openReview)
                    }
                }.padding(.bottom, 4)
            }.id([String(days), category, query])
        }
    }

    private func placeholder(_ icon: String, _ title: String, _ detail: String) -> some View {
        VStack(spacing: 9) {
            Image(systemName: icon).font(.system(size: 26)).foregroundColor(.bossAccent)
            Text(title).font(.headline)
            Text(detail).foregroundColor(.bossMuted)
            if library, let session = sessions.first {
                Button("前往复盘") { openReview(session["id"].int, nil) }
            }
        }.frame(maxWidth: .infinity, minHeight: 170).bossCard()
    }
}

private struct TeamWeeklyReport: View {
    let weekly: JSON
    private let columns = [
        ReviewMetric(id: "sessions", label: "场次"),
        ReviewMetric(id: "matched_sessions", label: "投流配对场次"),
        ReviewMetric(id: "matched_spend", label: "配对消耗"),
        ReviewMetric(id: "matched_ad_gmv", label: "配对投流支付额"),
        ReviewMetric(id: "ad_roi", label: "投流 ROI"),
        ReviewMetric(id: "orders", label: "全场订单"),
        ReviewMetric(id: "gmv", label: "全场支付额")
    ]

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("千川周报").font(.headline)
                Text("全部团队 · 滚动 7 天，不受上方筛选影响").font(.callout).foregroundColor(.bossMuted)
            }
            ViewThatFits(in: .horizontal) {
                table.fixedSize()
                ScrollView(.horizontal) { table }
            }
            Text("投流 ROI = 配对投流支付额 ÷ 配对消耗。仅统计同时有这两项数据的采样点。")
                .font(.caption).foregroundColor(.bossMuted)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .bossCard()
    }

    private var table: some View {
        Grid(alignment: .trailing, horizontalSpacing: 18, verticalSpacing: 9) {
            GridRow {
                Text("周期").gridColumnAlignment(.leading)
                ForEach(columns) { column in Text(column.label) }
            }.foregroundColor(.bossMuted)
            ForEach(["current", "previous"], id: \.self) { period in
                GridRow {
                    Text(period == "current" ? "近 7 天" : "前 7 天")
                    ForEach(columns) { column in
                        Text(column.display(in: weekly[period]))
                            .foregroundColor(column.id == "ad_roi" ? .bossAccent : .bossInk)
                    }
                }
            }
        }.font(.callout).monospacedDigit().textSelection(.enabled)
    }
}

private struct TeamQuoteCard: View {
    let item: TeamQuote
    let openReview: (Int, Double?) -> Void

    var body: some View {
        let data = item.data
        let time = data["time"].reviewNumber
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Image(systemName: "quote.opening").foregroundColor(.bossAccent)
                Text(item.name).fontWeight(.semibold).lineLimit(1).help(item.name)
                Spacer()
                Text(ReviewFormat.findingTitle(data)).font(.callout).foregroundColor(.bossMuted)
            }
            Text("“\(item.text)”").font(.system(size: 16, weight: .medium)).lineSpacing(4)
            if !data["observation"].string.isEmpty { Text(data["observation"].string).lineSpacing(3) }
            if !data["evidence"].reviewText.isEmpty {
                Text(data["evidence"].reviewText).font(.callout).foregroundColor(.bossMuted)
            }
            if !data["suggestion"].string.isEmpty {
                Label(data["suggestion"].string, systemImage: "lightbulb")
                    .foregroundColor(.bossAccent).lineSpacing(3)
            }
            Divider()
            HStack {
                Text("场次 #\(data["session_id"].int)").foregroundColor(.bossMuted)
                Spacer()
                Button {
                    openReview(data["session_id"].int, time)
                } label: {
                    Label((time.map(ReviewFormat.clock) ?? "") + "  回到原片", systemImage: "play.circle.fill")
                        .monospacedDigit()
                }.buttonStyle(.borderless).tint(.bossAccent)
            }
        }
        .textSelection(.enabled)
        .frame(maxWidth: .infinity, alignment: .leading)
        .bossCard()
    }
}

private struct TeamRanking: View {
    let rows: [TeamMember]
    let active: Int
    @Binding var metric: String
    @Binding var descending: Bool
    let pick: (Int) -> Void

    var body: some View {
        // 横向滚动只移动指标，窗口较小时仍能看到每行对应的主播。
        HStack(alignment: .top, spacing: 0) {
            VStack(spacing: 0) {
                Text("主播 · \(rows.count)").foregroundColor(.bossMuted)
                    .padding(.leading, 14).frame(maxWidth: .infinity, minHeight: 36, alignment: .leading)
                ForEach(rows) { row in
                    Button { pick(row.id) } label: {
                        HStack(spacing: 9) {
                            Text(String(row.name.prefix(1)))
                                .font(.system(size: 11, weight: .semibold))
                                .frame(width: 25, height: 25)
                                .foregroundColor(row.id == active ? .bossCanvas : .bossAccent)
                                .background(row.id == active ? Color.bossAccent : .bossAccent.opacity(0.09),
                                            in: Circle())
                            Text(row.name).lineLimit(1).fontWeight(.medium)
                        }
                        .padding(.horizontal, 13)
                        .frame(maxWidth: .infinity, minHeight: 41, maxHeight: 41, alignment: .leading)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .help([row.name, row.group].filter { !$0.isEmpty }.joined(separator: " · "))
                    .accessibilityAddTraits(row.id == active ? .isSelected : [])
                    .background(rowFill(row))
                }
            }
            .frame(width: 151)
            Divider()
            GeometryReader { bounds in
                let minimum = teamMetrics.reduce(CGFloat.zero) { $0 + width($1) }
                let extra = max(0, bounds.size.width - minimum) / CGFloat(teamMetrics.count)
                ScrollView(.horizontal) {
                    values(extra: extra)
                }
            }
            .frame(height: CGFloat(rows.count) * 41 + 36)
        }
        .font(.callout)
        .fixedSize(horizontal: false, vertical: true)
        .clipShape(RoundedRectangle(cornerRadius: 12))
        .bossCard(padding: 0)
    }

    private func values(extra: CGFloat) -> some View {
        VStack(spacing: 0) {
            HStack(spacing: 0) {
                ForEach(teamMetrics) { column in
                    Button {
                        if metric == column.id { descending.toggle() }
                        else { metric = column.id; descending = true }
                    } label: {
                        HStack(spacing: 2) {
                            Text(column.label)
                            if metric == column.id {
                                Image(systemName: descending ? "arrow.down" : "arrow.up").font(.caption)
                            }
                        }
                        .padding(.trailing, 11)
                        .frame(width: width(column) + extra, height: 36, alignment: .trailing)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .foregroundColor(metric == column.id ? .bossAccent : .bossMuted)
                }
            }
            ForEach(rows) { row in
                Button { pick(row.id) } label: {
                    HStack(spacing: 0) {
                        ForEach(teamMetrics) { column in
                            let value = row.data[column.id].reviewNumber
                            let formatted = value.map { column.display($0) } ?? "—"
                            Text(formatted)
                                .monospacedDigit().lineLimit(1).minimumScaleFactor(0.8).help(formatted)
                                .foregroundColor(value == nil ? .bossMuted :
                                                    (metric == column.id ? .bossAccent : .bossInk))
                                .padding(.trailing, 11)
                                .frame(width: width(column) + extra, height: 41, alignment: .trailing)
                        }
                    }
                    .background(rowFill(row)).contentShape(Rectangle())
                }
                .buttonStyle(.plain)
            }
        }
    }

    private func rowFill(_ row: TeamMember) -> some View {
        (row.id == active ? Color.bossAccent.opacity(0.075) : .clear)
            .overlay(alignment: .top) { Color.bossLine.frame(height: 0.5) }
    }

    private func width(_ column: ReviewMetric) -> CGFloat {
        switch column.id {
        case "gmv": return 116
        case "duration": return 96
        case "sessions": return 58
        default: return 83
        }
    }
}

private struct TeamScores: View {
    let member: TeamMember
    let editCriteria: () -> Void
    @State private var selected = 0

    var body: some View {
        let axes = member.data["radar"].array
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("\(member.name) · 六维均分").font(.headline).lineLimit(1)
                Text("只汇总评分标准相同的场次").font(.callout).foregroundColor(.bossMuted)
                Spacer()
                Button(action: editCriteria) { Label("自定义指标", systemImage: "slider.horizontal.3") }
            }
            if axes.count == 6 {
                HStack(spacing: 20) {
                    TeamRadarChart(axes: axes, baseline: [], selected: $selected)
                        .frame(minWidth: 320, maxWidth: 530).frame(height: 270)
                    Divider()
                    detail(axes)
                        .frame(minWidth: 225, maxWidth: .infinity, alignment: .leading)
                }
            } else {
                Text("暂无六维指标").foregroundColor(.bossMuted)
            }
        }
        .bossCard()
    }

    private func detail(_ axes: [JSON]) -> some View {
        let ratings = axes.compactMap { $0["score"].reviewNumber }
        let dimension = axes[selected]
        let score = dimension["score"].reviewNumber
        let canCompare = ratings.min() != ratings.max()
        let weak = score != nil && canCompare && score == ratings.min()
        let strong = score != nil && canCompare && score == ratings.max()
        return VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("\(ratings.count) / 6 项已评").foregroundColor(.bossMuted)
                Spacer()
                Button { selected = (selected + 5) % 6 } label: { Image(systemName: "chevron.left") }
                    .help("上一项")
                Button { selected = (selected + 1) % 6 } label: { Image(systemName: "chevron.right") }
                    .help("下一项")
            }
            HStack {
                Text(dimension["name"].string).font(.title3.bold())
                if strong || weak {
                    Text(weak ? "提升重点" : "相对优势").font(.callout)
                        .foregroundColor(weak ? .orange : .bossAccent)
                }
            }
            Text(dimension["description"].string).foregroundColor(.bossMuted).lineSpacing(3)
                .fixedSize(horizontal: false, vertical: true)
            if let score {
                HStack(alignment: .firstTextBaseline, spacing: 4) {
                    Text(ReviewFormat.number(score)).font(.system(size: 30, weight: .semibold, design: .rounded))
                        .foregroundColor(.bossAccent)
                    Text("/ 100").foregroundColor(.bossMuted)
                }
                ProgressView(value: score, total: 100).progressViewStyle(.linear).tint(.bossAccent)
                Text(dimension["reason"].reviewText).font(.callout)
            } else {
                Text("待评").font(.title3)
                Text("所选时间内还没有符合当前标准的有效评分。").foregroundColor(.bossMuted)
            }
        }
    }
}

/// 问答独立于页面和统计筛选，同一进程切换页面时保留草稿、请求和回答。
private final class TeamQuestion: ObservableObject {
    static let shared = TeamQuestion()
    @Published var draft = ""
    @Published private(set) var waiting = false
    @Published private(set) var answer = ""
    @Published private(set) var question = ""
    @Published private(set) var failure = ""
    var trimmed: String { draft.trimmingCharacters(in: .whitespacesAndNewlines) }
    var exceedsLimit: Bool { trimmed.unicodeScalars.count > 2000 }
    var canSend: Bool { !waiting && !trimmed.isEmpty && !exceedsLimit }

    func ask(_ client: DashboardClient) {
        guard canSend else { return }
        question = trimmed
        waiting = true
        answer = ""
        failure = ""
        Task { @MainActor in
            defer { waiting = false }
            do {
                let result = try await client.post("/api/ask", ["question": question])
                answer = result["answer"].string
            } catch {
                failure = error.localizedDescription
            }
        }
    }
}

private struct TeamQuestionView: View {
    let client: DashboardClient
    let health: JSON
    let hasReport: Bool
    @ObservedObject private var model = TeamQuestion.shared

    private var unavailable: String? {
        if !health["codex"].bool { return "请先安装 Codex CLI，可在系统设置中查看连接状态。" }
        if !health["codex_login"].bool { return "请用 ChatGPT 账号登录 Codex CLI。" }
        if !hasReport { return "最近 50 场还没有可供问答的报告，请前往复盘工作台生成报告。" }
        return nil
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Label("问 Codex", systemImage: "sparkles").font(.headline)
            if let unavailable {
                Text(unavailable).foregroundColor(.bossMuted)
            } else {
                Text("使用当前账号的 Codex 额度。将发送你的问题、主播名称和最近 50 场中最新的至多 6 份报告摘录，可能包含统计、原话和评分。上方筛选不影响问答范围。")
                    .font(.callout).foregroundColor(.bossMuted).fixedSize(horizontal: false, vertical: true)
                HStack {
                    TextField("最近哪些开场话术值得复用？", text: $model.draft)
                        .textFieldStyle(.roundedBorder).disabled(model.waiting)
                        .onSubmit { model.ask(client) }
                    Button("发送") { model.ask(client) }
                        .buttonStyle(.borderedProminent).tint(.bossControl).disabled(!model.canSend)
                }.controlSize(.large)
                if model.exceedsLimit { Text("问题长度不能超过 2000 字。").foregroundColor(.orange) }
            }
            if model.waiting {
                HStack {
                    ProgressView().controlSize(.small)
                    Text("正在查阅近期报告，可稍后回到团队对比查看回答。").foregroundColor(.bossMuted)
                }
            } else if !model.failure.isEmpty {
                Text(model.failure).foregroundColor(.red).textSelection(.enabled)
            } else if !model.answer.isEmpty {
                Divider()
                Text(model.question).fontWeight(.medium).textSelection(.enabled)
                Text(model.answer).lineSpacing(4).fixedSize(horizontal: false, vertical: true).textSelection(.enabled)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .bossCard()
    }
}
