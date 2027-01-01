import SwiftUI
import AppKit
import ImageIO

private struct PhoneDevice: Identifiable {
    let data: JSON
    var id: String { data["id"].string }
    var name: String { data["name"].string }
    var connected: Bool { data["connected"].bool }

    var touch: Bool { data["touch_ready"].bool }
    var message: String { data["message"].string }
    var screenState: String {
        switch data["screen_state"].string {
        case "ready": return "已采集"
        case "paused": return "画面暂停"
        case "locked": return "请确认解锁"
        case "error": return "采集异常"
        default: return "等待画面"
        }
    }

    private var endpoint: String {
        get throws {
            let allowed = CharacterSet.alphanumerics.union(CharacterSet(charactersIn: "-_"))
            guard !id.isEmpty, let segment = id.addingPercentEncoding(withAllowedCharacters: allowed) else {
                throw DashboardFailure("未取得完整的设备 ID，请刷新设备。")
            }
            return "/api/phones/" + segment
        }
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
    @State private var status = JSON()
    @State private var selected: String?
    @State private var refresh = 0
    @State private var hidden = false
    @State private var sending = false
    @State private var showingCodexLink = false
    @State private var confirmRestart = false
    @State private var starting = false
    @State private var failure = ""
    @State private var launchError = ""

    private var devices: [PhoneDevice] { status["devices"].array.map { PhoneDevice(data: $0) } }
    private var usb: Int? { status["usb_count"].isNull ? nil : status["usb_count"].int }
    private var current: PhoneDevice? { devices.first { $0.id == selected } }

    var body: some View {
        VStack(spacing: 15) {
            HStack(spacing: 12) {
                Label("手机投屏", systemImage: "iphone").font(.headline)
                if let usb {
                    Text("USB 已发现 \(usb) 台").foregroundColor(.bossMuted).monospacedDigit()
                }
                Spacer()
                Button { showingCodexLink = true } label: { Label("连接 Codex", systemImage: "link") }
                Button { launchError = ""; refresh += 1 } label: { Label("刷新", systemImage: "arrow.clockwise") }
                Menu {
                    Button("检查相机权限") { PhoneService.openCameraSettings() }
                    Button("打开 iPhone Use 设备设置") { launch(show: true) }
                    Divider()
                    Button("重启投屏…") { confirmRestart = true }
                } label: { Label("投屏设置", systemImage: "slider.horizontal.3") }
                .fixedSize()
            }.disabled(sending || starting)
            if !launchError.isEmpty {
                Label(launchError, systemImage: "exclamationmark.triangle")
                    .foregroundColor(.red).textSelection(.enabled)
            }
            content
        }
        .padding(22)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
        .sheet(isPresented: $showingCodexLink) {
            PhoneCodexLink(client: client)
        }
        .alert("重启 iPhone Use 投屏？", isPresented: $confirmRestart) {
            Button("取消", role: .cancel) {}
            Button("重启投屏") { launch(restart: true) }
        } message: {
            Text("所有手机画面与正在使用的手机工具将暂时中断。请先结束正在进行的手机操作。重启后画面会回到看台内。")
        }
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didHideNotification)) { _ in hidden = true }
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didUnhideNotification)) { _ in hidden = false }
        .onReceive(NotificationCenter.default.publisher(for: NSWindow.didMiniaturizeNotification)) { _ in hidden = true }
        .onReceive(NotificationCenter.default.publisher(for: NSWindow.didDeminiaturizeNotification)) { _ in hidden = false }
        .onReceive(NotificationCenter.default.publisher(for: NSWindow.didChangeOcclusionStateNotification)) { event in
            if let window = event.object as? NSWindow, window.title == DashboardBrand.name {
                hidden = !window.occlusionState.contains(.visible)
            }
        }
        .task(id: hidden || starting ? -1 : refresh) {
            guard !hidden, !starting else { return }
            await monitor()
        }
    }

    @ViewBuilder
    private var content: some View {
        if starting || (status.isNull && failure.isEmpty) {
            ProgressView(starting ? "正在启动投屏…" : "正在检查本机投屏服务…")
                .frame(maxWidth: .infinity, maxHeight: .infinity)
        } else if !failure.isEmpty {
            empty("连接本机投屏服务", failure, offline: true)
        } else if devices.isEmpty {
            empty((usb ?? 0) > 0 ? "已识别 USB，等待手机画面" : "等待 iPhone 接入", status["message"].string)
        } else {
            HStack(alignment: .top, spacing: 16) {
                ScrollView {
                    LazyVStack(spacing: 4) {
                        ForEach(devices) { device in deviceRow(device) }
                    }.padding(6)
                }
                .frame(width: 225)
                .bossCard(padding: 0)
                if let current {
                    if current.connected {
                        PhonePanel(client: client, device: current, hidden: hidden, sending: $sending)
                            .id(current.id)
                    } else {
                        empty(current.screenState, current.message)
                    }
                } else {
                    empty("请选择手机", selected == nil ? "有多台设备，请从左侧选择要查看的手机。" : "原手机已断开，等待它重新接入，或从左侧选择其他设备。", canRestart: false)
                }
            }
        }
    }

    private func empty(_ title: String, _ detail: String, offline: Bool = false, canRestart: Bool = true) -> some View {
        VStack(spacing: 14) {
            Image(systemName: "iphone.radiowaves.left.and.right").font(.system(size: 34)).foregroundColor(.bossAccent)
            Text(title).font(.title3.weight(.semibold))
            Text(detail).foregroundColor(.bossMuted).multilineTextAlignment(.center)
                .frame(maxWidth: 445).textSelection(.enabled).lineLimit(5)
            if offline {
                Button("启动投屏") { launch() }.buttonStyle(.borderedProminent)
                if let url = URL(string: "https://github.com/YueChen-C/iPhone-use/releases") {
                    Link("下载 iPhone Use ↗", destination: url)
                }
            } else if canRestart {
                HStack {
                    Button("检查相机权限") { PhoneService.openCameraSettings() }
                    Button("重启投屏…") { confirmRestart = true }.disabled(sending)
                }
                Label("自动检测中，画面恢复后会在这里显示", systemImage: "arrow.triangle.2.circlepath")
                    .font(.callout).foregroundColor(.bossMuted)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .bossCard()
    }

    @MainActor
    private func launch(restart: Bool = false, show: Bool = false) {
        guard !starting && !sending else { return }
        starting = true
        launchError = ""
        Task {
            defer { refresh += 1; starting = false }
            do {
                if restart { try await PhoneService.prepareRestart() }
                try await client.post("/api/iphone-link", ["action": show ? "open" : "start"])
                if !show {
                    status = JSON()
                    failure = ""
                    try await Task.sleep(nanoseconds: 1_000_000_000)
                }
            } catch {
                launchError = error.localizedDescription
            }
        }
    }

    @MainActor
    private func monitor() async {
        while !Task.isCancelled {
            do {
                let result = try await client.get("/api/phones")
                try Task.checkCancellation()
                status = result
                if selected == nil && devices.count == 1 { selected = devices.first?.id }
                failure = ""
            } catch {
                guard !Task.isCancelled else { return }
                status = JSON()
                failure = error.localizedDescription
            }
            let delay: UInt64 = current?.connected == true ? 4 : 2
            try? await Task.sleep(nanoseconds: delay * 1_000_000_000)
        }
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
                    Text(device.screenState).font(.caption)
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
    let hidden: Bool
    @Binding var sending: Bool
    @State private var image: CGImage? = nil
    @State private var refresh = 0
    @State private var screenError = ""
    @State private var commandError = ""
    @State private var draft = ""
    @State private var didType = false
    @GestureState private var dragStart: Date? = nil

    var body: some View {
        VStack(spacing: 12) {
            HStack {
                Text(device.name).font(.headline).lineLimit(1)
                Spacer()
                Label(image == nil ? "等待画面" : "投屏中", systemImage: "rectangle.on.rectangle")
                    .foregroundColor(image == nil ? .bossMuted : .bossAccent)
                Text(device.data["backend"].string + (device.touch ? "触控就绪" : "触控未就绪"))
                    .foregroundColor(device.touch ? .bossAccent : .bossMuted)
                Button { send(["action": "home"]) } label: { Label("主屏幕", systemImage: "house") }
                    .disabled(sending || image == nil || !device.data["home_ready"].bool)
            }
            ZStack {
                RoundedRectangle(cornerRadius: 12).fill(Color.bossCanvas)
                if !screenError.isEmpty {
                    VStack(spacing: 12) {
                        Text(screenError).multilineTextAlignment(.center).foregroundColor(.bossMuted)
                        Text("正在重试，若独立窗口已有画面，请核对所选设备。").font(.callout)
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
            } else if !device.message.isEmpty {
                Text(device.message).foregroundColor(.bossMuted)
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
                    .buttonStyle(.borderedProminent).tint(.bossControl)
                    .disabled(sending || draft.isEmpty)
            }
            .disabled(image == nil || !device.data["keyboard_ready"].bool)
            .controlSize(.large)
        }
        .bossCard()
        .task(id: hidden ? -1 : refresh) {
            guard !hidden else { image = nil; return }
            screenError = ""
            while !Task.isCancelled {
                do {
                    let frame = try await device.screen(client)
                    try Task.checkCancellation()
                    screenError = ""
                    if dragStart == nil { image = frame }
                    try await Task.sleep(nanoseconds: 1_400_000_000)
                } catch {
                    guard !Task.isCancelled else { return }
                    image = nil
                    screenError = error.localizedDescription
                    try? await Task.sleep(nanoseconds: 2_000_000_000)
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
                .allowsHitTesting(!sending && device.touch)
                .accessibilityLabel("iPhone 当前屏幕")
                .position(x: proxy.size.width / 2, y: proxy.size.height / 2)
        }
    }

    private func sendText() {
        guard !draft.isEmpty else { return }
        send(["action": "type", "text": draft])
    }

    private func send(_ command: [String: Any]) {
        guard !sending, image != nil else { return }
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
