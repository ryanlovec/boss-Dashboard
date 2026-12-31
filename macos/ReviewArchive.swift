import Foundation

extension JSON {
    // 未采集和实际观察到 0 在评分、留存率和语音特征中含义不同。
    var reviewNumber: Double? {
        guard let number = raw as? NSNumber, number.doubleValue.isFinite else { return nil }
        return number.doubleValue
    }

    var reviewText: String {
        if isNull { return "" }
        if let text = raw as? String { return text }
        if raw is [Any] { return array.map(\.reviewText).joined(separator: " · ") }
        if let object = raw as? [String: Any] {
            return object.keys.sorted().map { "\($0) \(self[$0].reviewText)" }.joined(separator: "  ")
        }
        return String(describing: raw)
    }
}

enum ReviewFormat {
    static let commerceNotice = "有经营数据时还会发送本场漏斗、投流统计及最多 3 款商品的名称和汇总数据。"

    static func findingTitle(_ finding: JSON) -> String {
        let kind = finding["kind"].string
        let category = finding["category"].string
        let label = kind == "改进" ? "改进建议" : kind
        return [label, category].filter { !$0.isEmpty }.joined(separator: " · ")
    }

    static func clock(_ value: Double) -> String {
        guard value.isFinite, value >= 0 else { return "—" }
        let t = Int(value)
        return String(format: "%02d:%02d:%02d", t / 3600, t / 60 % 60, t % 60)
    }

    static func number(_ value: Double) -> String {
        value.formatted(.number.precision(.fractionLength(0...2)))
    }

    static func difference(_ delta: Double) -> String {
        (delta > 0 ? "+" : "") + number(delta)
    }
}

struct ReviewMetric: Identifiable {
    let id: String
    let label: String

    static let all: [ReviewMetric] = [
        ("duration", "时长"), ("peak_online", "最高在线"), ("avg_online", "平均在线"),
        ("online", "在线人数"), ("entered", "进场人数"), ("left", "离场人数"),
        ("retention", "留存率"), ("comments", "弹幕数"), ("likes", "点赞数"),
        ("follows", "新增关注"), ("gifts", "礼物数"), ("clicks", "商品点击"),
        ("orders", "支付订单"), ("gmv", "支付金额"), ("views", "商品曝光"),
        ("cart", "加购人数"), ("paid", "支付人数"), ("impressions", "直播曝光"),
        ("spend", "投流消耗"), ("ad_gmv", "投流支付额")
    ].map { ReviewMetric(id: $0.0, label: $0.1) }

    func display(in row: JSON) -> String {
        guard let value = row[id].reviewNumber else { return "—" }
        return display(value, change: id == "net_entered")
    }

    func display(_ value: Double, change: Bool = false) -> String {
        if id == "duration" { return ReviewFormat.clock(value) }
        let sign = change && value > 0 ? "+" : ""
        if id == "retention" || id == "click_rate" {
            return sign + ReviewFormat.number(value * 100) + (change ? " 个百分点" : "%")
        }
        let currency = ["gmv", "spend", "ad_gmv", "matched_spend", "matched_ad_gmv"].contains(id)
        return sign + (currency ? "¥" : "") + ReviewFormat.number(value)
    }
}

struct ReviewSample {
    let time: Double
    let value: Double
}

struct ReviewSeries: Identifiable {
    let metric: ReviewMetric
    let samples: [ReviewSample]
    let plot: [ReviewSample]
    let low: Double
    let high: Double
    var id: String { metric.id }

    init?(metric: ReviewMetric, samples: [ReviewSample], duration: Double) {
        guard let first = samples.first else { return nil }
        self.metric = metric
        self.samples = samples
        var minimum = first.value
        var maximum = first.value
        var points = [ReviewSample]()
        // 每一列保留极值，长场次也能看到短暂的峰谷。定位时仍按原始采样查找。
        var column = -1
        var bottom = first
        var top = first
        func appendExtremes() {
            points.append(bottom.time < top.time ? bottom : top)
            if bottom.time != top.time { points.append(bottom.time < top.time ? top : bottom) }
        }
        for sample in samples {
            let next = Int(sample.time / duration * 1000)
            if next != column {
                if column >= 0 { appendExtremes() }
                bottom = sample
                top = sample
                column = next
            }
            if sample.value < bottom.value { bottom = sample }
            if sample.value > top.value { top = sample }
            minimum = min(minimum, sample.value)
            maximum = max(maximum, sample.value)
        }
        appendExtremes()
        low = minimum
        high = maximum
        plot = points
    }
}

extension Array {
    func reviewIndex(at time: Double, timestamp: (Element) -> Double) -> Int? {
        var lower = 0
        var upper = count
        while lower < upper {
            let middle = (lower + upper) / 2
            if timestamp(self[middle]) <= time { lower = middle + 1 }
            else { upper = middle }
        }
        return lower == 0 ? nil : lower - 1
    }
}

struct ReviewFrame: Identifiable {
    let time: Double
    let url: URL
    var id: URL { url }
}

struct ReviewArchive {
    let session: JSON
    let report: JSON
    let previous: JSON
    let notes: [JSON]
    let segments: [JSON]
    let frames: [ReviewFrame]
    let duration: Double
    let series: [ReviewSeries]

    static func read(client: DashboardClient, id: Int) async throws -> ReviewArchive {
        let path = "/api/sessions/\(id)"
        let data = try await client.get(path)
        try Task.checkCancellation()
        let session = data["session"]
        let rows = data["metrics"].array
        let segments = data["segments"].array
        let frames = data["frames"].array.compactMap { item -> ReviewFrame? in
            let link = item["url"].string
            guard link.hasPrefix(path + "/frames/"), let seconds = item["time"].reviewNumber else { return nil }
            return ReviewFrame(time: seconds, url: client.url(link))
        }
        let duration = max(1, session["summary"]["duration"].double, rows.last?["time"].double ?? 0,
                           frames.last?.time ?? 0, segments.last?["end"].double ?? 0)
        let series = try ReviewMetric.all.compactMap { metric -> ReviewSeries? in
            try Task.checkCancellation()
            let samples = rows.compactMap { row -> ReviewSample? in
                guard let value = row[metric.id].reviewNumber, let time = row["time"].reviewNumber else { return nil }
                return ReviewSample(time: time, value: value)
            }
            return ReviewSeries(metric: metric, samples: samples, duration: duration)
        }
        return ReviewArchive(session: session, report: data["report"], previous: data["previous"],
                             notes: data["notes"].array, segments: segments, frames: frames,
                             duration: duration, series: series)
    }
}
