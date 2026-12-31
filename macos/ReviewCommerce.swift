import SwiftUI

struct ReviewCommerce: View {
    let data: JSON
    let session: JSON
    let portals: [JSON]
    let busy: Bool
    let resync: () -> Void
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
            syncPanel
            if data.isNull {
                Label("请导入分时经营数据或重新复盘", systemImage: "chart.xyaxis.line")
                    .foregroundColor(.bossMuted).frame(maxWidth: .infinity, alignment: .leading).bossCard()
            } else {
                VStack(alignment: .leading, spacing: 12) {
                    Label("本场漏斗", systemImage: "line.3.horizontal.decrease").font(.headline)
                        .help("仅进场、离场均有数据时计入净增，点击率按配对的商品点击与曝光计算。")
                    ReviewMetricGrid(fields: Self.funnelFields, row: funnel)
                }.bossCard()
                VStack(alignment: .leading, spacing: 12) {
                    let points = funnel["matched_points"].reviewNumber.map(ReviewFormat.number) ?? "—"
                    HStack {
                        Label("千川投流", systemImage: "chart.bar").font(.headline)
                        Spacer()
                        Text("配对采样 \(points) 个").foregroundColor(.bossMuted)
                    }.help("投流 ROI = 配对投流支付额 ÷ 配对消耗。消耗为零或数据不足时留空。")
                    ReviewMetricGrid(fields: Self.adFields, row: funnel)
                }.bossCard()
                if !products.isEmpty {
                    productTable(products)
                } else {
                    Text("暂无商品明细").foregroundColor(.bossMuted).help("导入带商品名称的明细可查看商品表现")
                }
                if !minutes.isEmpty {
                    minuteTable(minutes)
                } else {
                    Text("暂无分时数据").foregroundColor(.bossMuted).help("导入分时数据可按分钟对照原话")
                }
            }
        }
    }

    private var syncPanel: some View {
        let results = session["sync"].array
        let recorded = session["recorded"].bool
        let active = portals.filter { $0["enabled"].bool }
        let running = results.contains { ["queued", "syncing"].contains($0["state"].string) }
        return VStack(alignment: .leading, spacing: 10) {
            HStack {
                Label("后台取数", systemImage: "arrow.down.doc").font(.headline)
                Spacer()
                if running { ProgressView().controlSize(.small) }
                Button("重新同步", action: resync)
                    .disabled(!recorded || active.isEmpty || busy || running)
            }
            if session["status"].string == "recording" && !active.isEmpty {
                Text("下播后自动获取经营表").foregroundColor(.bossMuted)
            } else if !recorded && session["status"].string != "recording" {
                Text("缺少实录时间，请手动导入经营表").foregroundColor(.bossWarning)
            } else if active.isEmpty {
                Text("请在「系统设置 → 后台取数」绑定平台")
                    .foregroundColor(.bossMuted)
            } else if results.isEmpty {
                Text("本场暂无同步记录。已开启 · \(active.map { $0["label"].string }.joined(separator: "、"))")
                    .foregroundColor(.bossMuted)
            }
            ForEach(results.indices, id: \.self) { index in
                Divider()
                CommerceSyncRow(result: results[index])
            }
        }.bossCard()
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
            HStack {
                Text("每分钟进出与原话").font(.headline)
                Spacer()
                Label("同期变化仅表示关联", systemImage: "info.circle").foregroundColor(.bossMuted)
            }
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
                                .help("回看该分钟起点")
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

private struct CommerceSyncRow: View {
    let result: JSON

    private var status: (title: String, tint: Color) {
        switch result["state"].string {
        case "queued": return ("排队中", .bossMuted)
        case "syncing": return ("同步中", .bossAccent)
        case "retry": return ("等待重试", .bossMuted)
        case "success": return ("同步成功 · \(result["rows"].int) 行", .bossGood)
        case "error": return ("同步失败", .bossLive)
        case "login_required": return ("需重新登录", .bossWarning)
        case "disabled": return ("已停用", .bossMuted)
        default: return ("状态未知", .bossMuted)
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 5) {
            HStack {
                Text(result["label"].string).fontWeight(.medium)
                Text(status.title).foregroundColor(status.tint)
                Spacer()
                Text(ReviewFormat.date(result["updated"].string)).foregroundColor(.bossMuted)
            }
            if !result["message"].string.isEmpty {
                Text(result["message"].string).font(.callout).foregroundColor(.bossMuted)
                    .textSelection(.enabled).fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}
