import SwiftUI

struct ReviewCommerce: View {
    let data: JSON
    let seek: (Double) -> Void

    private static let funnelFields = [
        ReviewMetric(id: "entered", label: "进场人数"),
        ReviewMetric(id: "left", label: "离场人数"),
        ReviewMetric(id: "net_entered", label: "净增人数"),
        ReviewMetric(id: "views", label: "商品曝光"),
        ReviewMetric(id: "clicks", label: "商品点击"),
        ReviewMetric(id: "click_rate", label: "商品点击率"),
        ReviewMetric(id: "cart", label: "加购人数"),
        ReviewMetric(id: "orders", label: "支付订单"),
        ReviewMetric(id: "gmv", label: "支付金额")
    ]
    private static let adFields = [
        ReviewMetric(id: "spend", label: "投流消耗"),
        ReviewMetric(id: "ad_gmv", label: "投流支付额"),
        ReviewMetric(id: "matched_spend", label: "配对消耗"),
        ReviewMetric(id: "matched_ad_gmv", label: "配对投流支付额"),
        ReviewMetric(id: "ad_roi", label: "投流 ROI")
    ]
    private static let productFields = [
        ReviewMetric(id: "views", label: "曝光"),
        ReviewMetric(id: "clicks", label: "点击"),
        ReviewMetric(id: "click_rate", label: "点击率"),
        ReviewMetric(id: "orders", label: "支付订单"),
        ReviewMetric(id: "gmv", label: "支付金额")
    ]
    private static let minuteFields = [
        ReviewMetric(id: "entered", label: "进场"),
        ReviewMetric(id: "left", label: "离场"),
        ReviewMetric(id: "net_entered", label: "净增"),
        ReviewMetric(id: "online", label: "末次在线"),
        ReviewMetric(id: "orders", label: "支付订单"),
        ReviewMetric(id: "gmv", label: "支付金额")
    ]

    var body: some View {
        let funnel = data["funnel"]
        let products = data["products"].array
        let minutes = data["minutes"].array
        LazyVStack(alignment: .leading, spacing: 14) {
            if data.isNull {
                Text("暂无经营分析。请从上方导入带时间戳的经营数据，或重新复盘已有场次。")
                    .foregroundColor(.bossMuted).frame(maxWidth: .infinity, alignment: .leading).bossCard()
            } else {
                VStack(alignment: .leading, spacing: 12) {
                    Text("本场漏斗").font(.headline)
                    ReviewMetricGrid(fields: Self.funnelFields, row: funnel)
                    Text("净增只统计进场和离场数据齐全的时间点。点击率按配对的商品点击和曝光计算。")
                        .font(.caption).foregroundColor(.bossMuted)
                }.bossCard()
                VStack(alignment: .leading, spacing: 12) {
                    Text("千川投流").font(.headline)
                    ReviewMetricGrid(fields: Self.adFields, row: funnel)
                    let points = funnel["matched_points"].reviewNumber.map(ReviewFormat.number) ?? "—"
                    Text("配对采样点 \(points) 个。投流 ROI = 配对投流支付额 ÷ 配对消耗，消耗为零或数据不足时留空。")
                        .font(.caption).foregroundColor(.bossMuted)
                }.bossCard()
                if !products.isEmpty {
                    productTable(products)
                } else {
                    Text("导入带商品名称的明细后，可按商品对比曝光、点击和支付。")
                        .font(.callout).foregroundColor(.bossMuted)
                }
                if !minutes.isEmpty {
                    minuteTable(minutes)
                } else {
                    Text("导入分时数据后，可按分钟对照进出人数和主播原话。")
                        .font(.callout).foregroundColor(.bossMuted)
                }
            }
        }
    }

    private func productTable(_ rows: [JSON]) -> some View {
        LazyVStack(alignment: .leading, spacing: 12) {
            Text("商品表现 · \(rows.count) 款").font(.headline)
            HStack(spacing: 10) {
                Text("商品").frame(maxWidth: .infinity, alignment: .leading)
                cells(Self.productFields)
            }.foregroundColor(.bossMuted)
            ForEach(rows.indices, id: \.self) { index in
                let row = rows[index]
                HStack(spacing: 10) {
                    Text(row["product"].string).frame(maxWidth: .infinity, alignment: .leading)
                    cells(Self.productFields, row: row)
                }
            }
        }.font(.callout).textSelection(.enabled).bossCard()
    }

    private func minuteTable(_ rows: [JSON]) -> some View {
        LazyVStack(alignment: .leading, spacing: 12) {
            Text("每分钟进出与原话").font(.headline)
            Text("点时间回到该分钟起点，点原话回到发言时刻。同期变化仅表示关联。")
                .font(.caption).foregroundColor(.bossMuted)
            HStack(spacing: 10) {
                Text("时间").frame(width: 72, alignment: .leading)
                cells(Self.minuteFields)
                Text("主播原话")
            }.foregroundColor(.bossMuted)
            ForEach(rows.indices, id: \.self) { index in
                let row = rows[index]
                HStack(alignment: .firstTextBaseline, spacing: 10) {
                    Group {
                        if let time = row["time"].reviewNumber {
                            Button(ReviewFormat.clock(time)) { seek(time) }.monospacedDigit()
                        } else { Text("—") }
                    }.frame(width: 72, alignment: .leading)
                    cells(Self.minuteFields, row: row)
                    let quote = row["quote"].string
                    if !quote.isEmpty, let time = row["quote_time"].reviewNumber {
                        Button { seek(time) } label: {
                            Text(quote).multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
                        }.help("回看原话 \(ReviewFormat.clock(time))")
                    } else {
                        Text(quote.isEmpty ? "—" : quote).foregroundColor(.bossMuted)
                    }
                }
            }
        }.font(.callout).buttonStyle(.link).bossCard()
    }

    private func cells(_ columns: [ReviewMetric], row: JSON? = nil) -> some View {
        ForEach(columns) { column in
            let text = row.map { column.display(in: $0) } ?? column.label
            Text(text).monospacedDigit().lineLimit(1).minimumScaleFactor(0.7)
                .frame(width: column.id == "gmv" ? 96 : 62, alignment: .trailing)
                .help(text)
        }
    }
}
