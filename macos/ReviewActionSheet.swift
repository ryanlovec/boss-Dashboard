import SwiftUI

@MainActor
struct ReviewActionSheet: View {
    @ObservedObject var store: ReviewStore
    let dialog: ReviewDialog
    let settings: JSON
    @State private var note = ""
    @State private var offset = "0"
    @State private var start = ""
    @State private var end = ""

    private var text: String { note.trimmingCharacters(in: .whitespacesAndNewlines) }

    private var title: String {
        switch dialog {
        case let .note(time): return "添加批注  ·  \(ReviewFormat.clock(time))"
        case .clip: return "导出录像片段"
        case let .supplement(_, transcript): return transcript ? "导入文字稿" : "导入经营数据"
        case .retry: return "重新处理并用 Codex 复盘"
        }
    }

    private var confirm: String {
        switch dialog {
        case .note: return "保存批注"
        case .clip: return "导出 MP4…"
        case .supplement: return "导入并处理"
        case .retry: return "重新处理"
        }
    }

    private var valid: Bool {
        switch dialog {
        case .note:
            return (1...2000).contains(text.unicodeScalars.count)
        case let .clip(_, duration):
            guard let a = Double(start), let b = Double(end) else { return false }
            return a >= 0 && b > a && b <= duration && b - a <= 600
        case .supplement:
            guard let value = Double(offset) else { return false }
            return (-604800...604800).contains(value)
        case .retry:
            return true
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Text(title).font(.title3.bold()).monospacedDigit()
            fields.disabled(store.working)
            if store.working, case .supplement = dialog {
                UploadMeter(progress: store.transfer)
            }
            if !store.actionError.isEmpty {
                Text(store.actionError).foregroundColor(.bossLive).textSelection(.enabled)
            }
            HStack {
                if store.working, !isSupplement {
                    ProgressView().controlSize(.small)
                    Text("处理中…").foregroundColor(.bossMuted)
                }
                Spacer()
                Button("取消") { store.dialog = nil }
                    .keyboardShortcut(.cancelAction).disabled(store.working)
                Button(confirm) {
                    Task {
                        await store.submit(dialog, text: text, offset: Double(offset) ?? 0,
                                           start: Double(start) ?? 0, end: Double(end) ?? 0)
                    }
                }
                .buttonStyle(.borderedProminent)
                .keyboardShortcut(.defaultAction)
                .disabled(!valid || store.working)
            }
        }
        .padding(24).frame(width: 462)
        .interactiveDismissDisabled(store.working)
        .onAppear {
            store.actionError = ""
            if case let .clip(time, duration) = dialog {
                start = String(max(0, floor(time) - 10))
                end = String(min(floor(duration * 1000) / 1000, ceil(time) + 20))
            }
        }
    }

    @ViewBuilder private var fields: some View {
        switch dialog {
        case .note:
            TextEditor(text: $note).font(.body).frame(height: 114).padding(6)
                .scrollContentBackground(.hidden).background(Color.bossSurfaceRaised, in: RoundedRectangle(cornerRadius: 7))
                .overlay(RoundedRectangle(cornerRadius: 7).stroke(Color.bossLine))
                .accessibilityLabel("复盘批注")
            Text("\(text.unicodeScalars.count) / 2000 字")
                .monospacedDigit().foregroundColor(text.unicodeScalars.count > 2000 ? .bossLive : .bossMuted)
        case let .clip(_, duration):
            HStack(spacing: 18) {
                VStack(alignment: .leading) {
                    Text("开始秒数")
                    TextField("开始秒数", text: $start)
                }
                VStack(alignment: .leading) {
                    Text("结束秒数")
                    TextField("结束秒数", text: $end)
                }
            }.textFieldStyle(.roundedBorder)
            if valid, let a = Double(start), let b = Double(end) {
                Text("\(ReviewFormat.clock(a)) – \(ReviewFormat.clock(b))  ·  \(ReviewFormat.number(b - a)) 秒")
                    .monospacedDigit().foregroundColor(.bossAccent)
            }
            Text("录像全长 \(ReviewFormat.number(duration)) 秒 · 片段最长 600 秒")
                .foregroundColor(valid ? .bossMuted : .bossWarning)
        case let .supplement(file, transcript):
            Label(file.lastPathComponent, systemImage: "doc").lineLimit(2).truncationMode(.middle)
            if transcript {
                Text("将使用这份文字稿重新对齐时间轴。SRT 需带时间码，JSON 每段需含 start、end 和 text。")
            } else if file.pathExtension.lowercased() == "jsonl" {
                Text("将替换本场互动记录。填写第一条 Dycast 事件对应的录像秒数，提前发生的事件用负值。")
                TextField("首条互动偏移秒数", text: $offset).textFieldStyle(.roundedBorder)
                if !valid { Text("偏移量应在 ±604800 秒内。").foregroundColor(.bossWarning) }
            } else {
                Text("需含相对录像开始的时间和至少一项指标。同名指标以表格为准。")
                DisclosureGroup("商品与投流字段") {
                    Text("按商品分析请加“商品名称”列。计算投流 ROI 请在同一行填写“千川消耗”和“千川支付金额”的分时增量。")
                }
            }
            if settings["codex_enabled"].bool { sharingNotice }
            else { Text("自动复盘已关闭，导入后将在本机重新处理。").foregroundColor(.bossMuted) }
        case .retry:
            Text("直接使用本场已保存的素材，无需重新上传。按当前六维标准复盘，保留历史报告。")
            sharingNotice
        }
    }

    private var isSupplement: Bool {
        if case .supplement = dialog { return true }
        return false
    }

    private var sharingNotice: some View {
        let frames = settings["images_enabled"].bool ? "和抽取的关键帧" : ""
        let screening = settings["deepseek_enabled"].bool ? "DeepSeek 会先接收转写文字和片段编号，单独计费。" : ""
        return Label(screening + "联网复盘会使用 Codex 额度，并发送话术、时间码、统计数据、音频特征、六维标准\(frames)。"
                     + ReviewFormat.commerceNotice + "请确认已获素材使用授权。", systemImage: "exclamationmark.shield")
            .foregroundColor(.bossWarning).lineSpacing(3).fixedSize(horizontal: false, vertical: true)
    }
}
