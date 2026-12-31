import SwiftUI

private struct SettingsDraft {
    var poll: String
    var interval: String
    var port: String
    var automatic: Bool
    var images: Bool
    var full: Bool
    var prefilter: Bool
    var key = ""

    init(_ settings: JSON) {
        poll = settings["poll_seconds"].string
        interval = settings["frame_interval"].string
        port = settings["dycast_port"].string
        automatic = settings["codex_enabled"].bool
        images = settings["images_enabled"].bool
        full = settings["full_review"].bool
        prefilter = settings["deepseek_enabled"].bool
    }

    func payload(hasKey: Bool) throws -> [String: Any] {
        guard let seconds = Int(poll), (5...600).contains(seconds) else {
            throw DashboardFailure("开播检测间隔应为 5 至 600 秒的整数。")
        }
        guard let frames = Int(interval), (1...120).contains(frames) else {
            throw DashboardFailure("关键帧间隔应为 1 至 120 秒的整数。")
        }
        guard let number = Int(port), number == 0 || (1024...65535).contains(number) else {
            throw DashboardFailure("Dycast 端口应为 1024 至 65535，填 0 关闭。")
        }
        let secret = key.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !prefilter || hasKey || !secret.isEmpty else {
            throw DashboardFailure("请先填写 DeepSeek API 密钥，或关闭文字预筛。")
        }
        var data: [String: Any] = [
            "poll_seconds": seconds, "frame_interval": frames, "dycast_port": number,
            "codex_enabled": automatic, "images_enabled": images, "full_review": full,
            "deepseek_enabled": prefilter
        ]
        if !secret.isEmpty { data["deepseek_key"] = secret }
        return data
    }
}

struct SettingsWorkspace: View {
    let client: DashboardClient
    let settings: JSON
    let health: JSON
    let anchors: [JSON]
    let update: JSON
    let refresh: () async -> Void
    let editCriteria: () -> Void
    @State private var draft: SettingsDraft
    @State private var saving = false
    @State private var deleting = false
    @State private var message = ""
    @State private var failed = false

    init(client: DashboardClient, settings: JSON, health: JSON, anchors: [JSON], update: JSON,
         refresh: @escaping () async -> Void, editCriteria: @escaping () -> Void) {
        self.client = client
        self.settings = settings
        self.health = health
        self.anchors = anchors
        self.update = update
        self.refresh = refresh
        self.editCriteria = editCriteria
        _draft = State(initialValue: SettingsDraft(settings))
    }

    private var hasKey: Bool { settings["deepseek_key_set"].bool }

    var body: some View {
        VStack(spacing: 0) {
            ScrollView {
                HStack(alignment: .top, spacing: 16) {
                    VStack(spacing: 16) {
                        capture
                        PortalSettings(client: client, anchors: anchors, refresh: refresh)
                        review
                        deepSeek
                    }.frame(maxWidth: .infinity)
                    VStack(spacing: 16) {
                        UpdateSettings(client: client, info: update, refresh: refresh)
                        LocalEnvironment(health: health)
                    }.frame(minWidth: 230, idealWidth: 250, maxWidth: 300)
                }.padding(22)
            }
            Divider()
            HStack(spacing: 14) {
                if !message.isEmpty {
                    Label(message, systemImage: failed ? "exclamationmark.triangle" : "checkmark.circle")
                        .foregroundColor(failed ? .red : .bossAccent).textSelection(.enabled)
                }
                Spacer()
                if saving { ProgressView().controlSize(.small) }
                Button("保存设置") { save() }.buttonStyle(.borderedProminent)
                    .controlSize(.large).keyboardShortcut("s", modifiers: .command)
            }.padding(.horizontal, 22).padding(.vertical, 12).background(Color.bossPanel)
        }
        .disabled(saving)
        .confirmationDialog("从钥匙串删除 DeepSeek 密钥并关闭文字预筛？",
                            isPresented: $deleting, titleVisibility: .visible) {
            Button("删除密钥", role: .destructive) { save(removeKey: true) }
            Button("取消", role: .cancel) {}
        }
    }

    private var capture: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Label("监控与采集", systemImage: "video").font(.headline)
                Spacer()
                Button("自定义六维指标", action: editCriteria)
            }
            numeric("开播检测间隔", hint: "5 至 600 秒", value: $draft.poll)
            numeric("关键帧间隔", hint: "1 至 120 秒", value: $draft.interval)
            numeric("Dycast 端口", hint: "填 0 关闭", value: $draft.port)
        }.bossCard()
    }

    private func numeric(_ title: String, hint: String, value: Binding<String>) -> some View {
        HStack {
            Text(title)
            Spacer()
            Text(hint).font(.callout).foregroundColor(.bossMuted)
            TextField(title, text: value).textFieldStyle(.roundedBorder)
                .multilineTextAlignment(.trailing).monospacedDigit().frame(width: 84)
        }
    }

    private var review: some View {
        VStack(alignment: .leading, spacing: 12) {
            Label("Codex 复盘", systemImage: "sparkles").font(.headline)
            note("使用本机 ChatGPT 账号的 Codex 额度。发送话术、时间码、统计数据、音频特征和六维标准，不发送整段录像。"
                 + ReviewFormat.commerceNotice + "请只处理已获授权的材料。")
            option("自动复盘", "下播、导入录像或补充材料后自动生成报告。开启时也会处理待复盘场次。关闭后仍可手动复盘和提问。", $draft.automatic)
            Divider()
            option("允许向 Codex 发送关键帧", "供镜头表现分析使用。关闭后，抽取的画面只保留在本机。", $draft.images)
            Divider()
            option("分段复盘", draft.prefilter ? "文字预筛优先，预筛期间暂停分段复盘。" :
                    "按时段分析再汇总，适合长场次，需要更多时间和 Codex 额度。", $draft.full)
                .disabled(draft.prefilter)
        }.bossCard()
    }

    private var deepSeek: some View {
        VStack(alignment: .leading, spacing: 11) {
            Label("DeepSeek Flash", systemImage: "line.3.horizontal.decrease.circle").font(.headline)
            option("文字预筛", "优先使用 Pi SDK。DeepSeek 仅处理主播原话，用于筛选、分类和改写。重复批次优先读取本地缓存，服务端按实际缓存命中情况计费。需自备密钥，费用另计。最终复盘由 Codex 完成。", $draft.prefilter)
            if !draft.automatic {
                note("自动复盘已关闭。系统不会自动预筛，手动重新分析时可使用预筛。")
            }
            Divider()
            HStack {
                Text("API 密钥")
                Spacer()
                Text(hasKey ? "已保存到 macOS 钥匙串" : "未保存")
                    .font(.callout).foregroundColor(hasKey ? .bossAccent : .bossMuted)
            }
            HStack {
                SecureField(hasKey ? "留空保留已保存的密钥" : "填写密钥，保存到 macOS 钥匙串", text: $draft.key)
                    .textFieldStyle(.roundedBorder).accessibilityLabel("DeepSeek API 密钥")
                if hasKey {
                    Button("删除密钥", role: .destructive) { deleting = true }
                }
            }
        }.bossCard()
    }

    private func option(_ title: String, _ detail: String, _ value: Binding<Bool>) -> some View {
        HStack(alignment: .top, spacing: 16) {
            VStack(alignment: .leading, spacing: 4) {
                Text(title).fontWeight(.medium)
                note(detail)
            }
            Spacer(minLength: 0)
            Toggle(title, isOn: value).labelsHidden().toggleStyle(.switch)
        }
    }

    private func note(_ text: String) -> some View {
        Text(text).font(.callout).foregroundColor(.bossMuted).lineSpacing(2)
            .fixedSize(horizontal: false, vertical: true)
    }

    private func save(removeKey: Bool = false) {
        guard !saving else { return }
        saving = true
        message = ""
        Task { @MainActor in
            defer { saving = false }
            do {
                let fields: [String: Any]
                if removeKey {
                    fields = ["deepseek_delete": true, "deepseek_enabled": false]
                } else {
                    fields = try draft.payload(hasKey: hasKey)
                }
                try await client.post("/api/settings", fields)
                draft.key = ""
                if removeKey { draft.prefilter = false }
                await refresh()
                failed = false
                message = removeKey ? "已删除密钥并关闭文字预筛。" : "设置已保存。"
            } catch {
                failed = true
                message = error.localizedDescription
            }
        }
    }
}

private struct LocalEnvironment: View {
    let health: JSON

    var body: some View {
        let installed = health["codex"].bool
        let ready = installed && health["codex_login"].bool
        VStack(alignment: .leading, spacing: 14) {
            Label("本机环境", systemImage: "desktopcomputer").font(.headline)
            status("FFmpeg", "录像与封装", health["ffmpeg"].bool)
            status("StreamGet", "直播源检测", health["streamget"].bool)
            status("MLX Whisper", "本地转写", health["mlx_whisper"].bool)
            status("Pi SDK", "可选文字预筛", health["pi_sdk"].bool, health["pi_sdk"].bool ? "已安装" : "可用直连")
            status("Dycast", "互动数据", health["dycast"].bool, health["dycast"].bool ? "监听中" : "未监听")
            if !health["dycast_error"].string.isEmpty {
                Text(health["dycast_error"].string).foregroundColor(.red)
            }
            status("Codex CLI", "复盘与问答", ready, ready ? "已登录" : installed ? "待登录" : "未检测到")
            Divider()
            if !health["codex_message"].string.isEmpty {
                Text(health["codex_message"].string).foregroundColor(.bossMuted)
            }
            if !ready {
                if installed { Text("在这台 Mac 的终端运行以下命令，按提示用 ChatGPT 账号登录。") }
                Text(installed ? health["login_command"].string : "联网重新启动看台可自动安装 Codex。")
                    .font(.system(size: 12, design: .monospaced))
                Text("未登录时仍可录制、转写和查看本地报告。").foregroundColor(.bossMuted)
            }
        }
        .textSelection(.enabled)
        .fixedSize(horizontal: false, vertical: true)
        .bossCard()
    }

    private func status(_ title: String, _ detail: String, _ ready: Bool, _ text: String? = nil) -> some View {
        HStack {
            VStack(alignment: .leading, spacing: 2) {
                Text(title).fontWeight(.medium)
                Text(detail).font(.callout).foregroundColor(.bossMuted)
            }
            Spacer()
            Text(text ?? (ready ? "已就绪" : "未就绪"))
                .font(.callout).foregroundColor(ready ? .bossAccent : .bossMuted)
        }
    }
}

private struct CriterionDraft: Equatable {
    var name: String
    var detail: String

    static func read(_ dimensions: JSON) -> [CriterionDraft] {
        dimensions.array.map { CriterionDraft(name: $0["name"].string, detail: $0["description"].string) }
    }

    func fields() throws -> [String: String] {
        let title = name.trimmingCharacters(in: .whitespacesAndNewlines)
        let text = detail.trimmingCharacters(in: .whitespacesAndNewlines)
        guard (1...16).contains(title.unicodeScalars.count), (1...500).contains(text.unicodeScalars.count) else {
            throw DashboardFailure("名称限 1 至 16 字，评分标准限 1 至 500 字。")
        }
        return ["name": title, "description": text]
    }
}

struct CriteriaEditor: View {
    let client: DashboardClient
    let refresh: () async -> Void
    private let commerce: [CriterionDraft]
    private let defaults: [CriterionDraft]
    @Environment(\.dismiss) private var dismiss
    @State private var rows: [CriterionDraft]
    @State private var custom: [CriterionDraft]
    @State private var saving = false
    @State private var failure = ""

    init(client: DashboardClient, settings: JSON, refresh: @escaping () async -> Void) {
        self.client = client
        self.refresh = refresh
        commerce = CriterionDraft.read(settings["commerce_dimensions"])
        defaults = CriterionDraft.read(settings["default_dimensions"])
        _rows = State(initialValue: CriterionDraft.read(settings["dimensions"]))
        _custom = State(initialValue: CriterionDraft.read(settings["custom_dimensions"]))
    }

    private var isCustom: Bool { rows != defaults && rows != commerce }

    private func preview(_ preset: [CriterionDraft]) {
        if isCustom { custom = rows }
        rows = preset
        failure = ""
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("自定义六维指标").font(.title2.bold())
            Text("可直接修改六项标准。保存后对所有主播生效，已有报告重新复盘后才会采用新标准。")
                .foregroundColor(.bossMuted)
            HStack(spacing: 10) {
                Button("套用电商六维") { preview(commerce) }
                    .disabled(commerce.count != 6 || rows == commerce)
                Button("恢复默认指标") { preview(defaults) }
                    .disabled(defaults.count != 6 || rows == defaults)
                if custom.count == 6 {
                    Button("切回自定义") { preview(custom) }.disabled(isCustom)
                }
                Spacer()
                Text(isCustom ? "自定义六维" : (rows == commerce ? "电商六维" : "通用六维"))
                    .foregroundColor(.bossAccent)
            }
            ScrollView {
                VStack(spacing: 14) {
                    ForEach(rows.indices, id: \.self) { index in
                        HStack(alignment: .top, spacing: 12) {
                            Text("0\(index + 1)").monospacedDigit().foregroundColor(.bossAccent).padding(.top, 4)
                            TextField("指标名称", text: $rows[index].name).frame(width: 138)
                            TextField("评分标准", text: $rows[index].detail, axis: .vertical)
                                .lineLimit(2...8)
                        }
                        .textFieldStyle(.roundedBorder)
                    }
                }.padding(4)
            }
            if !failure.isEmpty { Text(failure).foregroundColor(.red) }
            HStack {
                Spacer()
                if saving { ProgressView().controlSize(.small) }
                Button("取消") { dismiss() }.keyboardShortcut(.cancelAction)
                Button("保存指标") { save() }.keyboardShortcut(.defaultAction)
            }
        }
        .padding(24).frame(width: 680, height: 540)
        .disabled(saving).interactiveDismissDisabled(saving)
    }

    private func save() {
        guard !saving else { return }
        saving = true
        failure = ""
        Task { @MainActor in
            defer { saving = false }
            do {
                let dimensions = try rows.map { try $0.fields() }
                guard dimensions.count == 6, Set(dimensions.compactMap { $0["name"] }).count == 6 else {
                    throw DashboardFailure("请填写六个不同的指标名称。")
                }
                try await client.post("/api/settings", ["dimensions": dimensions])
                await refresh()
                dismiss()
            } catch {
                failure = error.localizedDescription
            }
        }
    }
}
