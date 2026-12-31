import Foundation

/// 服务中的缺失数值和零不同，指标展示前使用 isNull 判断。
struct JSON {
    let raw: Any
    init(_ raw: Any = NSNull()) { self.raw = raw }
    subscript(_ key: String) -> JSON { JSON((raw as? [String: Any])?[key] ?? NSNull()) }
    var isNull: Bool { raw is NSNull }
    var string: String { (raw as? String) ?? (raw as? NSNumber)?.stringValue ?? "" }
    var double: Double { (raw as? NSNumber)?.doubleValue ?? Double(string) ?? 0 }
    var int: Int { (raw as? NSNumber)?.intValue ?? Int(string) ?? 0 }
    var bool: Bool { (raw as? NSNumber)?.boolValue ?? false }
    var array: [JSON] { (raw as? [Any] ?? []).map { JSON($0) } }
}

struct DashboardFailure: LocalizedError {
    let message: String
    init(_ message: String) { self.message = message }
    var errorDescription: String? { message }
}

/// 每次上传只观察自己的 URLSessionTask，连接复用不影响其他文件的进度。
private final class UploadObserver: NSObject, URLSessionTaskDelegate {
    let observe: @MainActor @Sendable (Int64, Int64) -> Void

    init(observe: @escaping @MainActor @Sendable (Int64, Int64) -> Void) {
        self.observe = observe
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didSendBodyData bytesSent: Int64,
                    totalBytesSent sent: Int64, totalBytesExpectedToSend total: Int64) {
        DispatchQueue.main.async { [observe] in observe(sent, total) }
    }
}

/// 仅连接本次启动的回环地址。界面层只使用本客户端访问看台。
struct DashboardClient {
    let base: URL

    private static let network: URLSession = {
        let config = URLSessionConfiguration.ephemeral
        config.urlCache = nil
        config.httpCookieStorage = nil
        config.timeoutIntervalForRequest = 960
        config.timeoutIntervalForResource = 86400
        return URLSession(configuration: config)
    }()

    func url(_ path: String) -> URL {
        guard path.hasPrefix("/api/"), let target = URL(string: path, relativeTo: base)?.absoluteURL,
              target.scheme == base.scheme, target.host == base.host, target.port == base.port else {
            return base.appendingPathComponent("invalid")
        }
        return target
    }

    private func request(_ path: String, type: String? = nil) -> URLRequest {
        var r = URLRequest(url: url(path))
        r.timeoutInterval = path == "/api/ask" || path.contains("/clip?") || type == "application/octet-stream"
            ? 960 : 45
        if let type = type {
            r.httpMethod = "POST"
            r.setValue(type, forHTTPHeaderField: "Content-Type")
            r.setValue("1", forHTTPHeaderField: "X-Boss")
        }
        return r
    }

    private func checked(_ data: Data, _ response: URLResponse) throws -> Data {
        if let http = response as? HTTPURLResponse, (200..<300).contains(http.statusCode) {
            return data
        }
        if let body = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
           let message = body["error"] as? String { throw DashboardFailure(message) }
        throw DashboardFailure("无法读取本机资料，请刷新看台后重试。")
    }

    private func decoded(_ data: Data) throws -> JSON {
        guard let object = try? JSONSerialization.jsonObject(with: data) else {
            throw DashboardFailure("本机服务返回的数据格式不正确，请检查版本。")
        }
        return JSON(object)
    }

    func data(_ path: String) async throws -> Data {
        let (body, response) = try await Self.network.data(for: request(path))
        return try checked(body, response)
    }

    func get(_ path: String) async throws -> JSON {
        let body = try await data(path)
        return try decoded(body)
    }

    @discardableResult func post(_ path: String, _ body: [String: Any]) async throws -> JSON {
        var req = request(path, type: "application/json")
        req.httpBody = try JSONSerialization.data(withJSONObject: body)
        let (bytes, response) = try await Self.network.data(for: req)
        return try decoded(checked(bytes, response))
    }

    @discardableResult func upload(_ path: String, file: URL, fields: [String: String],
                                   progress: UploadProgress) async throws -> JSON {
        var params = URLComponents()
        params.queryItems = fields.map { URLQueryItem(name: $0.key, value: $0.value) }
            + [URLQueryItem(name: "suffix", value: "." + file.pathExtension.lowercased())]
        let req = request(path + "?" + (params.percentEncodedQuery ?? ""), type: "application/octet-stream")
        let size = try file.resourceValues(forKeys: [.fileSizeKey]).fileSize ?? 0
        let observer = await progress.begin(fileSize: Int64(size))
        let (bytes, response) = try await Self.network.upload(for: req, fromFile: file,
                                                              delegate: UploadObserver(observe: observer))
        let result = try decoded(checked(bytes, response))
        await progress.accept()
        return result
    }

    func download(_ path: String, to destination: URL) async throws {
        let (temp, response) = try await Self.network.download(for: request(path))
        guard let http = response as? HTTPURLResponse, (200..<300).contains(http.statusCode) else {
            _ = try checked(Data(contentsOf: temp), response)
            throw DashboardFailure("导出失败")
        }
        let fm = FileManager.default
        if fm.fileExists(atPath: destination.path) {
            _ = try fm.replaceItemAt(destination, withItemAt: temp)
        } else {
            try fm.moveItem(at: temp, to: destination)
        }
    }
}
