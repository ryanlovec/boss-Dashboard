import SwiftUI

struct CoachRankings: View {
    let archive: CoachArchive
    let showLine: (Int) -> Void

    var body: some View {
        let lists = archive.data["rankings"].array
        VStack(alignment: .leading, spacing: 12) {
            if lists.isEmpty { Text("暂无可对照的分时数据。").foregroundColor(.bossMuted) }
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 320), spacing: 12, alignment: .top)], spacing: 12) {
                ForEach(lists.indices, id: \.self) { index in
                    ranking(lists[index])
                }
            }
        }.frame(maxWidth: .infinity, alignment: .leading)
    }

    private func ranking(_ group: JSON) -> some View {
        let items = group["items"].array
        return VStack(alignment: .leading, spacing: 10) {
            HStack {
                Label(group["name"].string + "榜", systemImage: "chart.bar.fill").font(.headline)
                    .help("按指标前后变化排序，同一时段只列一次")
                Spacer()
                Text(group["metric"].string).font(.callout).foregroundColor(.bossMuted)
            }
            if items.isEmpty {
                Text("未找到窗口完整且指标改善的原话。").foregroundColor(.bossMuted)
            }
            ForEach(items.indices, id: \.self) { i in
                let item = items[i]
                if let index = archive.index[item["id"].int] {
                    let line = archive.lines[index]
                    Divider()
                    Button { showLine(line.id) } label: {
                        VStack(alignment: .leading, spacing: 5) {
                            HStack {
                                Text("\(i + 1)").font(.headline)
                                    .foregroundColor(i == 0 ? .bossWarning : .bossInk)
                                Text(line.stamp).foregroundColor(.bossMuted)
                                Spacer()
                                Text(item["delta"].coachValue(item["unit"].string, change: true))
                                    .foregroundColor(.bossAccent).fontWeight(.semibold)
                                Image(systemName: "chevron.right").foregroundColor(.bossMuted)
                            }.monospacedDigit()
                            Text(line.quote).lineLimit(2).multilineTextAlignment(.leading)
                        }.contentShape(Rectangle())
                    }.buttonStyle(.plain).help("查看第 \(line.id) 句")
                }
            }
        }.bossCard()
    }
}

struct CoachGrowth: View {
    let data: JSON
    let open: (Int, Double?) -> Void

    var body: some View {
        let axes = data["growth"].array
        let recurring = data["recurring"].array
        let examples = data["benchmarks"].array
        LazyVStack(alignment: .leading, spacing: 14) {
            VStack(alignment: .leading, spacing: 12) {
                Label("成长趋势", systemImage: "chart.xyaxis.line").font(.headline)
                    .help("仅比较同名、同标准的有效评分。按时间升序排列，分差为最近一次减最早一次。")
                if axes.isEmpty { Text("请先完成六维复盘").foregroundColor(.bossMuted) }
                ForEach(axes.indices, id: \.self) { i in
                    Divider()
                    trend(axes[i])
                }
            }.frame(maxWidth: .infinity, alignment: .leading).bossCard()
            VStack(alignment: .leading, spacing: 10) {
                Label("反复出现的问题", systemImage: "arrow.triangle.2.circlepath").font(.headline)
                if recurring.isEmpty {
                    Text("暂无反复低分项").foregroundColor(.bossMuted)
                }
                ForEach(recurring.indices, id: \.self) { i in
                    let issue = recurring[i]
                    HStack(alignment: .firstTextBaseline) {
                        Text(issue["name"].string).fontWeight(.semibold)
                        Text(issue["text"].string).foregroundColor(.bossMuted)
                    }
                }
            }.frame(maxWidth: .infinity, alignment: .leading).bossCard()
            VStack(alignment: .leading, spacing: 12) {
                Label("团队榜样 · 同口径对照", systemImage: "person.2").font(.headline)
                if examples.isEmpty {
                    Text("暂无同标准、可回看的高分案例").foregroundColor(.bossMuted)
                }
                ForEach(examples.indices, id: \.self) { i in
                    Divider()
                    example(examples[i])
                }
            }.frame(maxWidth: .infinity, alignment: .leading).bossCard()
        }
    }

    private func trend(_ axis: JSON) -> some View {
        let points = axis["points"].array
        return HStack(spacing: 14) {
            Text(axis["name"].string).fontWeight(.semibold).frame(width: 110, alignment: .leading)
            if let first = points.first, let last = points.last {
                Text(first["score"].coachValue(" 分")).foregroundColor(.bossMuted)
                CoachTrend(points: points).frame(height: 46)
                Text(last["score"].coachValue(" 分")).fontWeight(.semibold)
                Text(axis["delta"].coachValue(" 分", change: true))
                    .foregroundColor((axis["delta"].reviewNumber ?? 0) < 0 ? .bossWarning : .bossAccent)
                    .frame(width: 80, alignment: .trailing)
                Menu("查看 \(points.count) 场") {
                    ForEach(points.indices, id: \.self) { i in
                        let point = points[i]
                        let sid = point["sid"].int
                        Button("\(point["date"].string)  ·  #\(sid)  ·  \(point["score"].coachValue(" 分"))") {
                            open(sid, nil)
                        }.disabled(sid <= 0)
                    }
                }.frame(width: 115)
            } else {
                Text("暂无同口径评分").foregroundColor(.bossMuted)
            }
        }.monospacedDigit()
    }

    private func example(_ item: JSON) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text(item["name"].string).fontWeight(.semibold)
                Text("本场 \(item["mine"].coachValue(" 分"))").foregroundColor(.bossMuted)
                Image(systemName: "arrow.right").foregroundColor(.bossMuted)
                Text("\(item["anchor"].string)  \(item["score"].coachValue(" 分"))").foregroundColor(.bossAccent)
                Spacer()
                if let time = item["time"].reviewNumber, item["sid"].int > 0 {
                    Button("回看 #\(item["sid"].int) · \(ReviewFormat.clock(time))") {
                        open(item["sid"].int, time)
                    }.fixedSize().buttonStyle(.link)
                }
            }
            Text("“\(item["quote"].string)”").textSelection(.enabled).lineSpacing(3)
            Text(item["practice"].string).foregroundColor(.bossMuted).textSelection(.enabled)
        }
    }
}

private struct CoachTrend: View {
    let points: [JSON]

    var body: some View {
        Canvas { context, size in
            var path = Path()
            var connected = false
            for (index, point) in points.enumerated() {
                guard let score = point["score"].reviewNumber else { connected = false; continue }
                let position = points.count == 1 ? 0.5 : CGFloat(index) / CGFloat(points.count - 1)
                let x = 3 + position * (size.width - 6)
                let y = 3 + (1 - CGFloat(score) / 100) * (size.height - 6)
                let p = CGPoint(x: x, y: y)
                if connected { path.addLine(to: p) } else { path.move(to: p) }
                context.fill(Path(ellipseIn: CGRect(x: x - 2, y: y - 2, width: 4, height: 4)), with: .color(.bossAccent))
                connected = true
            }
            context.stroke(path, with: .color(.bossAccent), lineWidth: 1.6)
        }
        .background(Color.bossCanvas, in: RoundedRectangle(cornerRadius: 5))
        .accessibilityHidden(true)
    }
}

struct CoachTraining: View {
    let items: [JSON]
    let seek: (Double) -> Void

    var body: some View {
        LazyVStack(alignment: .leading, spacing: 12) {
            if items.isEmpty {
                Text("暂无训练建议").foregroundColor(.bossMuted)
            }
            ForEach(items.indices, id: \.self) { i in
                let item = items[i]
                VStack(alignment: .leading, spacing: 10) {
                    HStack {
                        Text("\(i + 1)   \(item["title"].string)").font(.headline)
                        Spacer()
                        if let time = item["time"].reviewNumber {
                            Button("回看 \(ReviewFormat.clock(time))") { seek(time) }.buttonStyle(.link)
                        }
                    }
                    instruction("改写", item["rewrite"])
                    instruction("怎么练", item["exercise"])
                    instruction("下场核对", item["goal"])
                    if !item["reason"].string.isEmpty || !item["quote"].string.isEmpty {
                        DisclosureGroup("原话与原因") {
                            VStack(alignment: .leading, spacing: 8) {
                                instruction("原话", item["quote"])
                                instruction("原因", item["reason"])
                            }.frame(maxWidth: .infinity, alignment: .leading)
                        }
                    }
                }.bossCard()
            }
        }
    }

    @ViewBuilder private func instruction(_ label: String, _ text: JSON) -> some View {
        if !text.string.isEmpty {
            HStack(alignment: .firstTextBaseline) {
                Text(label).font(.headline).foregroundColor(.bossAccent).frame(width: 65, alignment: .leading)
                Text(text.string).lineSpacing(3).textSelection(.enabled)
            }
        }
    }
}

struct CoachUsage: View {
    let cache: JSON

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Label("DeepSeek 文字预筛", systemImage: "text.magnifyingglass").font(.headline)
            if cache["engine"].string.isEmpty {
                Text("本场无预筛记录").foregroundColor(.bossMuted).help("在系统设置中查看预筛开关和密钥状态")
            } else {
                HStack {
                    CoachStat(name: "本场处理方式", value: cache["engine"].string)
                    CoachStat(name: "覆盖原话", value: cache["covered"].coachValue(" 字"))
                    CoachStat(name: "服务端请求", value: cache["requests"].coachValue(" 次"))
                    CoachStat(name: "本地缓存复用", value: cache["local_batches"].coachValue(" 批"))
                }
                Divider()
                Text("服务端输入缓存").font(.headline)
                HStack {
                    CoachStat(name: "命中", value: cache["hit_tokens"].coachValue(" tokens"))
                    CoachStat(name: "未命中", value: cache["miss_tokens"].coachValue(" tokens"))
                    CoachStat(name: "命中率", value: cache["hit_rate"].coachValue("%"))
                }
                if let rate = cache["hit_rate"].reviewNumber {
                    ProgressView(value: rate, total: 100).progressViewStyle(.linear).tint(.bossAccent)
                        .accessibilityLabel("服务端输入缓存命中率")
                }
                Label("费用以 DeepSeek 账单为准", systemImage: "info.circle").foregroundColor(.bossMuted)
                    .help("优先使用 Pi SDK。本地复用无需请求，服务端命中按返回的输入用量统计，缺失显示「—」。")
            }
        }.frame(maxWidth: .infinity, alignment: .leading).bossCard()
    }
}
