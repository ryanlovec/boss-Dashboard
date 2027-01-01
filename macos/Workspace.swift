import SwiftUI

enum DashboardBrand {
    static let name = Bundle.main.object(forInfoDictionaryKey: "CFBundleDisplayName") as? String ?? "新天众梦AI主播蒸馏平台"
    static let shortName = "新天众梦 AI"
}

extension Color {
    static let bossAccent = Color(red: 1.00, green: 0.30, blue: 0.48)
    static let bossControl = Color(red: 0.08, green: 0.55, blue: 0.62)
    static let bossInk = Color(red: 0.95, green: 0.96, blue: 0.98)
    static let bossMuted = Color(red: 0.61, green: 0.66, blue: 0.73)
    static let bossCanvas = Color(red: 0.045, green: 0.06, blue: 0.085)
    static let bossRail = Color(red: 0.065, green: 0.085, blue: 0.12)
    static let bossPanel = Color(red: 0.095, green: 0.12, blue: 0.16)
    static let bossSurface = bossPanel
    static let bossSurfaceRaised = Color(red: 0.13, green: 0.16, blue: 0.21)
    static let bossLine = Color(red: 0.18, green: 0.23, blue: 0.30)
    static let bossDivider = bossLine
    static let bossGood = Color(red: 0.25, green: 0.78, blue: 0.55)
    static let bossWarning = Color(red: 0.92, green: 0.65, blue: 0.20)
    static let bossLive = Color(red: 1.00, green: 0.30, blue: 0.45)
}

extension View {
    func bossCard(padding: CGFloat = 18) -> some View {
        self.padding(padding)
            .background(Color.bossPanel, in: RoundedRectangle(cornerRadius: 13, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: 13, style: .continuous).stroke(Color.bossLine, lineWidth: 0.8))
    }
}

struct BrandMark: View {
    var body: some View {
        Canvas { context, size in
            let r = min(size.width, size.height) / 2
            func polygon(_ values: [CGFloat]) -> Path {
                var path = Path()
                for (i, value) in values.enumerated() {
                    let angle = CGFloat(i) * .pi / 3
                    let p = CGPoint(x: r + sin(angle) * r * value, y: r - cos(angle) * r * value)
                    if i == 0 { path.move(to: p) } else { path.addLine(to: p) }
                }
                path.closeSubpath()
                return path
            }
            let frame = polygon(Array(repeating: 0.92, count: 6))
            let score = polygon([0.62, 0.90, 0.43, 0.60, 0.72, 0.40])
            let style = StrokeStyle(lineWidth: r * 0.11, lineJoin: .round)
            context.stroke(frame, with: .color(.bossAccent), style: style)
            context.fill(score, with: .color(.bossAccent.opacity(0.24)))
            context.stroke(score, with: .color(.bossAccent), style: style)
            context.fill(Path(ellipseIn: CGRect(x: r * 1.60, y: r * 0.37, width: r * 0.36, height: r * 0.36)),
                         with: .color(.bossLive))
        }.accessibilityHidden(true)
    }
}

enum DashboardPage: String, CaseIterable {
    case home = "直播总览", anchors = "主播管理", sessions = "场次档案", phone = "手机控制"
    case review = "复盘工作台", training = "话术训练", team = "团队对比", library = "话术库", settings = "系统设置"

    var symbol: String {
        switch self {
        case .home: return "rectangle.grid.2x2"
        case .anchors: return "person.2"
        case .sessions: return "film.stack"
        case .phone: return "iphone"
        case .review: return "hexagon"
        case .training: return "graduationcap"
        case .team: return "chart.bar.xaxis"
        case .library: return "text.bubble"
        case .settings: return "gearshape"
        }
    }
}

enum DashboardSheet: Identifiable {
    case anchor(JSON?), video, criteria
    case trainingVideo(Bool, (Int) -> Void)
    var id: String {
        switch self {
        case .anchor(let host): return "host\(host?["id"].string ?? "")"
        case .video: return "video"
        case .trainingVideo: return "trainingVideo"
        case .criteria: return "criteria"
        }
    }
}

@MainActor
final class Workspace: ObservableObject {
    @Published var page: DashboardPage = .home
    @Published var sheet: DashboardSheet?
    @Published var selectedID: Int?
    @Published var jumpTime: Double?
    @Published var trainingSource: Int?
    @Published var filter = ""
    @Published var message: String?
    @Published private(set) var snapshot = JSON()
    @Published private(set) var connectionError: String?
    private var requestNumber = 0
    var anchors: [JSON] { snapshot["anchors"].array }
    var sessions: [JSON] { snapshot["sessions"].array }
    var settings: JSON { snapshot["settings"] }
    var health: JSON { snapshot["health"] }
    var monitoring: Bool { snapshot["monitoring"].bool }

    func observe(_ client: DashboardClient) async {
        while !Task.isCancelled {
            await reload(client)
            do { try await Task.sleep(nanoseconds: 4_000_000_000) } catch { break }
        }
    }

    func reload(_ client: DashboardClient) async {
        requestNumber += 1
        let number = requestNumber
        do {
            let result = try await client.get("/api/state")
            guard !Task.isCancelled, requestNumber == number else { return }
            snapshot = result
            connectionError = nil
        } catch {
            if !Task.isCancelled && requestNumber == number {
                connectionError = "无法刷新本机数据。\(error.localizedDescription)"
            }
        }
    }

    func update(_ client: DashboardClient, _ path: String, _ body: [String: Any]) {
        Task {
            do {
                try await client.post(path, body)
                await reload(client)
            } catch { message = error.localizedDescription }
        }
    }

    func openReview(_ id: Int, _ time: Double? = nil) {
        selectedID = id
        jumpTime = time
        page = .review
    }

    func status(of host: JSON) -> String {
        if sessions.contains(where: { $0["anchor_id"].int == host["id"].int && $0["status"].string == "recording" }) {
            return "recording"
        }
        if host["room_url"].string.isEmpty { return "local" }
        return monitoring && host["auto_monitor"].bool ? host["monitor_status"].string : "paused"
    }
}

@MainActor
struct DashboardShell: View {
    @ObservedObject var model: Workspace
    let client: DashboardClient
    @State private var sidebar = true
    @State private var pausePrompt = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Namespace private var navigationFocus

    var body: some View {
        HStack(spacing: 0) {
            if sidebar { navigation; Divider() }
            VStack(spacing: 0) {
                controls
                Divider()
                if let error = model.connectionError {
                    HStack {
                        Label(error, systemImage: "exclamationmark.triangle")
                        Spacer()
                        Button("刷新") { Task { await model.reload(client) } }
                    }.padding(12).background(Color.orange.opacity(0.1))
                }
                if model.snapshot.isNull {
                    ProgressView("读取直播档案…").frame(maxWidth: .infinity, maxHeight: .infinity)
                } else {
                    workspace.frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
                }
            }
        }
        .sheet(item: $model.sheet) { sheet in
            switch sheet {
            case .anchor(let host):
                AnchorEditor(client: client, model: model, host: host)
            case .video:
                RecordingImport(client: client, model: model)
            case let .trainingVideo(comparing, done):
                RecordingImport(client: client, model: model, title: comparing ? "导入新人录屏" : "导入标杆录屏",
                                onImported: done)
            case .criteria:
                CriteriaEditor(client: client, settings: model.settings, refresh: reload)
            }
        }
        .alert("操作未完成", isPresented: Binding(get: { model.message != nil }, set: { if !$0 { model.message = nil } })) {
            Button("好") { model.message = nil }
        } message: { Text(model.message ?? "") }
        .confirmationDialog("暂停将结束当前录制，已录制的部分会进入归档。", isPresented: $pausePrompt, titleVisibility: .visible) {
            Button("暂停监控", role: .destructive) { model.update(client, "/api/monitor", ["enabled": false]) }
            Button("取消", role: .cancel) {}
        }
    }

    private func reload() async { await model.reload(client) }
    private func editCriteria() { model.sheet = .criteria }
    private var navigation: some View {
        VStack(alignment: .leading, spacing: 5) {
            HStack(spacing: 10) {
                BrandMark().frame(width: 33, height: 33)
                Text(DashboardBrand.shortName).font(.system(size: 18, weight: .bold))
                    .lineLimit(1).minimumScaleFactor(0.8)
                    .accessibilityLabel(Text(DashboardBrand.name)).help(DashboardBrand.name)
            }.padding(.leading, 9).padding(.vertical, 18)
            navGroup([.home, .anchors, .sessions])
            Divider().padding(.horizontal, 10).padding(.vertical, 11)
            navGroup([.review, .training, .team, .library])
            Spacer()
            navItem(.phone)
            navItem(.settings)
            Divider().padding(.vertical, 10)
            let space = model.health["free_gb"]
            if !space.isNull {
                Label("\(space.string) GB 可用", systemImage: "internaldrive")
                    .monospacedDigit().foregroundColor(.bossMuted).padding(.leading, 12)
            }
        }
        .padding(.horizontal, 12).padding(.bottom, 16).frame(width: 188)
        .background(Color.bossRail)
    }

    private func navGroup(_ items: [DashboardPage]) -> some View {
        VStack(alignment: .leading, spacing: 5) {
            ForEach(items, id: \.self) { item in navItem(item) }
        }
    }
    private func navItem(_ item: DashboardPage) -> some View {
        let active = model.page == item
        return Button {
            model.filter = ""
            withAnimation(reduceMotion ? nil : .easeOut(duration: 0.20)) { model.page = item }
        } label: {
            HStack(spacing: 11) {
                Image(systemName: item.symbol).font(.system(size: 16)).frame(width: 20)
                Text(item.rawValue).font(.system(size: 14, weight: active ? .semibold : .regular))
                Spacer()
            }.frame(height: 42).padding(.horizontal, 12).contentShape(Rectangle())
        }
        .buttonStyle(.plain).foregroundColor(active ? .bossAccent : .bossMuted)
        .background {
            if active {
                RoundedRectangle(cornerRadius: 9).fill(Color.bossAccent.opacity(0.10))
                    .overlay(alignment: .leading) {
                        Capsule().fill(Color.bossAccent).frame(width: 3, height: 18)
                    }
                    .matchedGeometryEffect(id: "page", in: navigationFocus)
            }
        }
        .accessibilityAddTraits(active ? .isSelected : [])
    }

    private var controls: some View {
        HStack(spacing: 14) {
            Button { sidebar.toggle() } label: { Image(systemName: "sidebar.left") }
                .buttonStyle(.plain).help("展开或收起侧栏")
            Text(model.page.rawValue).font(.system(size: 20, weight: .semibold))
            Spacer()
            if !model.snapshot.isNull {
                let onboarding = model.page == .home && model.anchors.isEmpty && model.sessions.isEmpty
                Button {
                    if model.monitoring { pausePrompt = true }
                    else { model.update(client, "/api/monitor", ["enabled": true]) }
                } label: {
                    HStack(spacing: 8) {
                        if model.monitoring { MonitorSignal(compact: true, tint: .bossAccent).frame(width: 20, height: 20) }
                        else { Image(systemName: "play.circle") }
                        Text(model.monitoring ? "监控中" : "启用监控")
                    }.foregroundColor(model.monitoring ? .bossAccent : .bossMuted)
                }.buttonStyle(.plain).help(model.monitoring ? "暂停全部监控" : "开启监控")
                if !onboarding && [.home, .anchors, .sessions, .review].contains(model.page) {
                    Button { model.sheet = .video } label: { Label("导入录像", systemImage: "square.and.arrow.down") }
                }
                if !onboarding && [.home, .anchors].contains(model.page) {
                    Button { model.sheet = .anchor(nil) } label: { Label("添加主播", systemImage: "plus") }
                        .buttonStyle(.borderedProminent)
                }
                Button { Task { await reload() } } label: { Image(systemName: "arrow.clockwise") }
                    .buttonStyle(.plain).keyboardShortcut("r").help("刷新数据")
            }
        }.controlSize(.large).padding(.horizontal, 22).frame(height: 64).background(Color.bossRail)
    }

    @ViewBuilder private var workspace: some View {
        switch model.page {
        case .home, .anchors, .sessions:
            MonitorWorkspace(model: model, client: client).id(model.page)
        case .review:
            ReviewWorkspace(client: client, sessions: model.sessions, anchors: model.anchors,
                            selectedID: $model.selectedID, jumpTime: $model.jumpTime, settings: model.settings,
                            health: model.health, refresh: reload, editCriteria: editCriteria,
                            importVideo: { model.sheet = .video }, train: { id in
                                model.trainingSource = id
                                model.page = .training
                            })
        case .training:
            TrainingWorkspace(client: client, model: model)
        case .team, .library:
            TeamWorkspace(client: client, sessions: model.sessions, anchors: model.anchors, health: model.health,
                          library: model.page == .library, openReview: model.openReview,
                          editCriteria: editCriteria, criteria: model.settings["dimensions"].array).id(model.page)
        case .phone: PhoneWorkspace(client: client, anchors: model.anchors)
        case .settings:
            SettingsWorkspace(client: client, settings: model.settings, health: model.health, anchors: model.anchors,
                              update: model.snapshot["update"], refresh: reload, editCriteria: editCriteria)
        }
    }
}
