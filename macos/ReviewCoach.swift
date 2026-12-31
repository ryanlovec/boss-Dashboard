import SwiftUI

struct CoachLine: Identifiable {
    let id: Int
    let row: JSON
    let quote: String
    let stamp: String
    let label: String

    init(_ row: JSON) {
        self.row = row
        id = row["id"].int
        quote = row["quote"].string
        stamp = row["time"].reviewNumber.map(ReviewFormat.clock) ?? "—"
        label = row["label"].string
    }
}

struct CoachArchive {
    let data: JSON
    let lines: [CoachLine]
    let index: [Int: Int]
    let generation: Int

    static func read(client: DashboardClient, id: Int, generation: Int, span: Int) async throws -> CoachArchive {
        let data = try await client.get("/api/sessions/\(id)/coaching?span=\(span)")
        try Task.checkCancellation()
        guard data["span"].int == span, data["rows"].raw is [Any] else {
            throw DashboardFailure("逐句复盘数据格式不匹配，请检查本机服务版本。")
        }
        var lines = [CoachLine]()
        var index = [Int: Int]()
        for row in data["rows"].array {
            let line = CoachLine(row)
            guard line.id > 0, index[line.id] == nil else { continue }
            index[line.id] = lines.count
            lines.append(line)
        }
        return CoachArchive(data: data, lines: lines, index: index, generation: generation)
    }
}

@MainActor
final class ReviewCoachModel: ObservableObject {
    enum Section: String, CaseIterable {
        case quotes = "原话对照", rankings = "话术四榜", growth = "成长与榜样", training = "下场训练", cache = "预筛用量"
    }

    @Published var section = Section.quotes
    @Published var span = 60
    @Published var query = ""
    @Published var selection: Int?
    @Published private(set) var archive: CoachArchive?
    @Published private(set) var error = ""

    func showLine(_ id: Int) {
        query = ""
        selection = id
        section = .quotes
    }

    func load(client: DashboardClient, id: Int, generation: Int) async {
        if let archive, archive.generation == generation, archive.data["span"].int == span { return }
        error = ""
        if let archive, archive.generation != generation { selection = nil }
        archive = nil
        do {
            let next = try await CoachArchive.read(client: client, id: id, generation: generation, span: span)
            try Task.checkCancellation()
            archive = next
        } catch {
            if !Task.isCancelled { self.error = error.localizedDescription }
        }
    }
}

@MainActor
struct ReviewCoach: View {
    @ObservedObject var model: ReviewCoachModel
    let client: DashboardClient
    let sessionID: Int
    let generation: Int
    let seek: (Double) -> Void
    let open: (Int, Double?) -> Void
    @State private var retry = 0

    var body: some View {
        VStack(spacing: 12) {
            HStack {
                Picker("逐句复盘视图", selection: $model.section) {
                    ForEach(ReviewCoachModel.Section.allCases, id: \.self) { Text($0.rawValue).tag($0) }
                }.pickerStyle(.segmented).labelsHidden().frame(maxWidth: 470)
                Spacer()
                if model.section == .quotes || model.section == .rankings {
                    Text("前后各").foregroundColor(.bossMuted)
                    Picker("对比窗口", selection: $model.span) {
                        ForEach([30, 60, 120], id: \.self) { Text("\($0) 秒").tag($0) }
                    }.pickerStyle(.segmented).labelsHidden().frame(width: 180)
                }
            }
            if let archive = model.archive, archive.generation == generation, archive.data["span"].int == model.span {
                if model.section == .quotes {
                    quotes(archive)
                } else {
                    ScrollView {
                        switch model.section {
                        case .rankings:
                            CoachRankings(archive: archive, showLine: model.showLine)
                        case .growth:
                            CoachGrowth(data: archive.data, open: open)
                        case .training:
                            CoachTraining(items: archive.data["training"].array, seek: seek)
                        case .cache:
                            CoachUsage(cache: archive.data["cache"])
                        case .quotes: EmptyView()
                        }
                    }.id(model.section)
                }
            } else if !model.error.isEmpty {
                VStack(spacing: 12) {
                    Label(model.error, systemImage: "exclamationmark.triangle").foregroundColor(.orange)
                    Button("重新读取") { retry += 1 }
                }.frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                ProgressView("正在读取逐句复盘…").frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .task(id: [generation, model.span, retry]) {
            await model.load(client: client, id: sessionID, generation: generation)
        }
    }

    private func quotes(_ archive: CoachArchive) -> some View {
        let term = model.query.trimmingCharacters(in: .whitespacesAndNewlines)
        let matches = term.isEmpty ? archive.lines : archive.lines.filter {
            $0.quote.localizedCaseInsensitiveContains(term) || $0.label.localizedCaseInsensitiveContains(term)
                || $0.stamp.contains(term) || "#\($0.id)" == term
        }
        let active = model.selection.flatMap { id in matches.first { $0.id == id } } ?? matches.first
        return HStack(alignment: .top, spacing: 14) {
            VStack(alignment: .leading, spacing: 10) {
                HStack {
                    TextField("搜索原话、时间或分类", text: $model.query).textFieldStyle(.roundedBorder)
                    if !model.query.isEmpty {
                        Button { model.query = "" } label: { Image(systemName: "xmark.circle.fill") }
                            .buttonStyle(.plain).accessibilityLabel("清空搜索")
                    }
                    Text("\(matches.count) 句").font(.caption).foregroundColor(.bossMuted).fixedSize()
                }
                ScrollViewReader { proxy in
                    ScrollView {
                        LazyVStack(alignment: .leading, spacing: 4) {
                            ForEach(matches) { line in
                                quoteButton(line, active: active?.id == line.id)
                            }
                        }
                    }
                    .onAppear { if let active { proxy.scrollTo(active.id, anchor: .center) } }
                    .onChange(of: model.query) { _ in
                        if let active { proxy.scrollTo(active.id, anchor: .center) }
                    }
                }
            }
            .frame(minWidth: 215, idealWidth: 265, maxWidth: 355)
            .bossCard(padding: 12)
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    if let active {
                        CoachComparison(line: active, span: model.span, seek: seek)
                    } else {
                        Text(archive.lines.isEmpty ? "暂无原话。请从上方导入带时间戳的文字稿，或等待转写完成。" : "没有匹配的原话，请换个关键词。")
                            .foregroundColor(.bossMuted).frame(maxWidth: .infinity, alignment: .leading).bossCard()
                    }
                    CoachMotion(motion: archive.data["motion"])
                }
            }
            .frame(minWidth: 452, maxWidth: .infinity)
            .id(active?.id)
        }
    }

    private func quoteButton(_ line: CoachLine, active: Bool) -> some View {
        Button { model.selection = line.id } label: {
            VStack(alignment: .leading, spacing: 5) {
                HStack {
                    Text(line.stamp).monospacedDigit()
                    Text(line.label).lineLimit(1)
                    Spacer()
                    Text("#\(line.id)")
                }.font(.caption.weight(.medium)).foregroundColor(active ? .bossAccent : .bossMuted)
                Text(line.quote).lineLimit(2).multilineTextAlignment(.leading)
            }
            .padding(9).frame(maxWidth: .infinity, alignment: .leading)
            .background(active ? Color.bossAccent.opacity(0.10) : .clear, in: RoundedRectangle(cornerRadius: 7))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain).accessibilityAddTraits(active ? .isSelected : []).id(line.id)
    }
}
