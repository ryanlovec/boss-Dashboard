import SwiftUI
import AppKit
import ImageIO

private struct PhoneDevice: Identifiable {
    let data: JSON
    var id: String { data["id"].string }
    var name: String { data["name"].string }
    var connected: Bool { data["connected"].bool }

    private var endpoint: String {
        get throws {
            let allowed = CharacterSet.alphanumerics.union(CharacterSet(charactersIn: "-_"))
            guard !id.isEmpty, let segment = id.addingPercentEncoding(withAllowedCharacters: allowed) else {
                throw DashboardFailure("未取得完整的设备 ID，请刷新设备。")
            }
            return "/api/phones/" + segment
        }
    }

    static func list(_ client: DashboardClient) async throws -> [PhoneDevice] {
        let response = try await client.get("/api/phones")
        return response["devices"].array.map { PhoneDevice(data: $0) }
    }

    func screen(_ client: DashboardClient) async throws -> CGImage {
        let bytes = try await client.data(endpoint + "/screen")
        guard let source = CGImageSourceCreateWithData(bytes as CFData, nil),
              let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else {
            throw DashboardFailure("无法读取手机画面，请解锁手机并检查 USB 投屏。")
        }
        return image
    }

    func send(_ command: [String: Any], client: DashboardClient) async throws {
        let response = try await client.post(endpoint + "/control", command)
        guard response["ok"].bool, response["device"].string == id else {
            throw DashboardFailure("未收到所选设备的确认，请在手机上核对操作结果。")
        }
    }

    func gesture(_ value: DragGesture.Value, started: Date, size: CGSize, image: CGImage) -> [String: Any] {
        let width = data["width"].int > 0 ? data["width"].int : image.width
        let height = data["height"].int > 0 ? data["height"].int : image.height
        func pixel(_ position: CGFloat, _ length: CGFloat, _ pixels: Int) -> Int {
            max(0, min(pixels - 1, Int(floor(position / length * CGFloat(pixels)))))
        }
        let x1 = pixel(value.startLocation.x, size.width, width)
        let y1 = pixel(value.startLocation.y, size.height, height)
        let x2 = pixel(value.location.x, size.width, width)
        let y2 = pixel(value.location.y, size.height, height)
        if hypot(Double(x2 - x1), Double(y2 - y1)) < 12 {
            return ["action": "tap", "x": x2, "y": y2]
        }
        let milliseconds = Int((value.time.timeIntervalSince(started) * 1000).rounded())
        return ["action": "swipe", "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                "duration_ms": min(1500, max(150, milliseconds))]
    }
}

struct PhoneWorkspace: View {
    let client: DashboardClient
    let anchors: [JSON]
    @State private var devices: [PhoneDevice] = []
    @State private var selected: String? = nil
    @State private var refreshing = true
    @State private var refresh = 0
    @State private var failure = ""
    @State private var sending = false
    @State private var showingCodexLink = false

    var body: some View {
        VStack(spacing: 15) {
            HStack {
                Label("iPhone Use", systemImage: "cable.connector").font(.headline)
                if !refreshing && failure.isEmpty {
                    Text("\(devices.filter(\.connected).count) 台设备在线").foregroundColor(.bossMuted)
                }
                Spacer()
                Button { showingCodexLink = true } label: { Label("连接 Codex", systemImage: "link") }
                Button { refresh += 1 } label: { Label("刷新设备", systemImage: "arrow.clockwise") }
                    .disabled(refreshing || sending)
            }
            if refreshing {
                ProgressView("正在连接本机 iPhone Use…").frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if !failure.isEmpty {
                empty("无法获取设备", failure + "。请启动本机 iPhone Use 并检查 USB 连接。")
            } else if let current = devices.first(where: { $0.id == selected }) {
                HStack(alignment: .top, spacing: 16) {
                    ScrollView {
                        LazyVStack(spacing: 4) {
                            ForEach(devices) { device in
                                deviceRow(device)
                            }
                        }.padding(6)
                    }
                    .frame(width: 235)
                    .bossCard(padding: 0)
                    if current.connected {
                        // 切换目标时释放上一台设备的画面、手势和输入草稿。
                        PhonePanel(client: client, device: current, sending: $sending).id(current.id)
                    } else {
                        empty("设备离线", "请重新连接 \(current.name) 后刷新设备。")
                    }
                }
            } else {
                empty("尚未连接 iPhone", "请通过 USB 连接 iPhone，在 iPhone Use 中启用设备控制服务后刷新。")
            }
        }
        .padding(22)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
        .sheet(isPresented: $showingCodexLink) {
            PhoneCodexLink(client: client)
        }
        .task(id: refresh) {
            refreshing = true
            defer { if !Task.isCancelled { refreshing = false } }
            do {
                let list = try await PhoneDevice.list(client)
                try Task.checkCancellation()
                devices = list
                if !list.contains(where: { $0.id == selected }) {
                    selected = (list.first(where: { $0.connected }) ?? list.first)?.id
                }
                failure = ""
            } catch {
                if !Task.isCancelled { failure = error.localizedDescription }
            }
        }
    }

    private func empty(_ title: String, _ detail: String) -> some View {
        VStack(spacing: 10) {
            Image(systemName: "iphone").font(.system(size: 38)).foregroundColor(.bossAccent)
            Text(title).font(.headline)
            Text(detail).foregroundColor(.bossMuted).multilineTextAlignment(.center)
                .textSelection(.enabled).frame(maxWidth: 380)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .bossCard()
    }

    private func deviceRow(_ device: PhoneDevice) -> some View {
        let names = anchors.filter { $0["phone_id"].string == device.id }.map { $0["name"].string }
        let active = device.id == selected
        return Button { selected = device.id } label: {
            VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 6) {
                    Image(systemName: "iphone")
                    Text(device.name).fontWeight(.semibold).lineLimit(1).help(device.name)
                    Spacer(minLength: 3)
                    Circle().fill(device.connected ? Color.bossAccent : .bossMuted).frame(width: 6, height: 6)
                    Text(device.connected ? "在线" : "离线").font(.caption)
                        .foregroundColor(device.connected ? .bossAccent : .bossMuted)
                }
                Text(device.id).font(.system(size: 11, design: .monospaced)).foregroundColor(.bossMuted)
                    .lineLimit(1).truncationMode(.middle).help(device.id)
                if !names.isEmpty {
                    Text(names.joined(separator: "、")).font(.callout).foregroundColor(.bossAccent)
                }
            }
            .padding(12).frame(maxWidth: .infinity, alignment: .leading)
            .background(active ? Color.bossAccent.opacity(0.09) : .clear,
                        in: RoundedRectangle(cornerRadius: 9))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain).disabled(sending)
        .accessibilityAddTraits(active ? .isSelected : [])
    }
}

private struct PhonePanel: View {
    let client: DashboardClient
    let device: PhoneDevice
    @Binding var sending: Bool
    @State private var image: CGImage? = nil
    @State private var refresh = 0
    @State private var screenError = ""
    @State private var commandError = ""
    @State private var draft = ""
    @State private var didType = false
    @State private var hidden = false
    @GestureState private var dragStart: Date? = nil

    var body: some View {
        VStack(spacing: 12) {
            HStack {
                Text(device.name).font(.headline).lineLimit(1)
                Spacer()
                Button { send(["action": "home"]) } label: { Label("主屏幕", systemImage: "house") }
                    .disabled(sending)
            }
            ZStack {
                RoundedRectangle(cornerRadius: 12).fill(Color.bossCanvas)
                if !screenError.isEmpty {
                    VStack(spacing: 12) {
                        Text(screenError).multilineTextAlignment(.center).foregroundColor(.bossMuted)
                        Button("重新获取画面") { refresh += 1 }
                    }.padding()
                } else if let image {
                    screen(image).padding(10)
                } else {
                    ProgressView("正在读取屏幕…")
                }
            }
            if !commandError.isEmpty {
                Label(commandError, systemImage: "exclamationmark.triangle").foregroundColor(.red)
            } else {
                Text(sending ? "正在等待设备确认…" : (didType ? "文字已发送到设备" : "点击画面轻触手机，按住并拖动可滑动。"))
                    .foregroundColor(.bossMuted)
            }
            HStack {
                TextField("输入到手机当前文本框", text: $draft)
                    .textFieldStyle(.roundedBorder).disabled(sending)
                    .onChange(of: draft) { text in if !text.isEmpty { didType = false } }
                    .onSubmit { sendText() }
                Button("发送", action: sendText)
                    .buttonStyle(.borderedProminent).tint(.bossAccent)
                    .disabled(sending || draft.isEmpty)
            }
            .controlSize(.large)
        }
        .bossCard()
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didHideNotification)) { _ in hidden = true }
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didUnhideNotification)) { _ in hidden = false }
        .onReceive(NotificationCenter.default.publisher(for: NSWindow.didMiniaturizeNotification)) { _ in hidden = true }
        .onReceive(NotificationCenter.default.publisher(for: NSWindow.didDeminiaturizeNotification)) { _ in hidden = false }
        .task(id: hidden ? -1 : refresh) {
            guard !hidden else { return }
            screenError = ""
            while !Task.isCancelled {
                do {
                    let frame = try await device.screen(client)
                    try Task.checkCancellation()
                    if dragStart == nil { image = frame }
                    try await Task.sleep(nanoseconds: 1_400_000_000)
                } catch {
                    guard !Task.isCancelled else { return }
                    image = nil
                    screenError = error.localizedDescription
                    return
                }
            }
        }
    }

    private func screen(_ frame: CGImage) -> some View {
        GeometryReader { proxy in
            let factor = min(proxy.size.width / CGFloat(frame.width), proxy.size.height / CGFloat(frame.height))
            let size = CGSize(width: CGFloat(frame.width) * factor, height: CGFloat(frame.height) * factor)
            Image(decorative: frame, scale: 1)
                .resizable()
                .frame(width: size.width, height: size.height)
                .background(Color.black)
                .shadow(color: .black.opacity(0.13), radius: 7, y: 3)
                .contentShape(Rectangle())
                .gesture(DragGesture(minimumDistance: 0, coordinateSpace: .local)
                    .updating($dragStart) { value, start, _ in
                        if start == nil { start = value.time }
                    }
                    .onEnded { value in
                        guard size.width > 0, size.height > 0 else { return }
                        send(device.gesture(value, started: dragStart ?? value.time, size: size, image: frame))
                    })
                .allowsHitTesting(!sending)
                .accessibilityLabel("iPhone 当前屏幕")
                .position(x: proxy.size.width / 2, y: proxy.size.height / 2)
        }
    }

    private func sendText() {
        guard !draft.isEmpty else { return }
        send(["action": "type", "text": draft])
    }

    private func send(_ command: [String: Any]) {
        guard !sending else { return }
        sending = true
        commandError = ""
        didType = false
        // 只在设备明确确认后清除文本。超时和连接异常均不自动重放操作。
        Task { @MainActor in
            defer { sending = false }
            do {
                try await device.send(command, client: client)
                if command["text"] != nil {
                    draft = ""
                    didType = true
                }
                refresh += 1
            } catch {
                commandError = error.localizedDescription
            }
        }
    }
}
