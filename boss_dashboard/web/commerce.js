import {action, clock, esc, number, stat} from './ui.js'

function table(label, headings, rows) {
  return `<div class="list-wrap"><table aria-label="${label}">
    <thead><tr>${headings.map(h=>`<th scope="col">${h}</th>`).join('')}</tr></thead>
    <tbody>${rows.join('')}</tbody>
  </table></div>`
}

function figures(data, fields) {
  return `<div class="figures">${fields.map(([key,name])=>
    `<div><small>${name}</small><b>${stat(key,data[key])}</b></div>`).join('')}</div>`
}

function productsTable(products) {
  return table('商品明细',['商品','曝光','点击','点击率','加购','支付订单','成交额'], products.map(p=>`<tr>
    <td class="product-name">${esc(p.product)}</td><td>${number(p.views)}</td><td>${number(p.clicks)}</td>
    <td>${stat('click_rate',p.click_rate)}</td><td>${number(p.cart)}</td><td>${number(p.orders)}</td><td>${stat('gmv',p.gmv)}</td></tr>`))
}

function minutesTable(minutes) {
  return table('每分钟进出与原话',['分钟起点','进场','离场','净增','末次在线','支付订单','成交额','同分钟原话'], minutes.map(m=>{
    const quote=m.quote && Number.isFinite(m.quote_time) ?
      action('seek',m.quote,'play','text',m.quote_time) : esc(m.quote || '—')
    return `<tr>
      <td>${action('seek',clock(m.time),null,'text',m.time)}</td>
      <td>${number(m.entered)}</td><td>${number(m.left)}</td>
      <td class="${m.net_entered>0?'up':m.net_entered<0?'down':''}">${m.net_entered>0?'+':''}${number(m.net_entered)}</td>
      <td>${number(m.online)}</td><td>${number(m.orders)}</td><td>${stat('gmv',m.gmv)}</td>
      <td class="minute-quote">${quote}</td></tr>`
  }))
}

export function commerceReport(data) {
  if (!data) return ''
  const {funnel:f={},products=[],minutes=[]}=data
  const stages=[['views','商品曝光'],['clicks','商品点击'],['click_rate','点击率'],['cart','加购'],['orders','支付订单'],['gmv','成交额']]
  const ads=[['ad_roi','投流 ROI'],['matched_ad_gmv','配对支付额'],['matched_spend','配对消耗']]
  const funnel=stages.some(([k])=>Number.isFinite(f[k]))
  const paid=Number.isFinite(f.spend) || Number.isFinite(f.ad_gmv)
  if (!funnel && !paid && !products.length && !minutes.length) return ''
  return `<section class="surface pad commerce">
    ${funnel ? `<div class="section"><h2>本场商品漏斗</h2><small>点击率仅统计同时记录曝光和点击的样本。</small></div>${figures(f,stages)}` : ''}
    ${paid ? `<div class="section"><h2>千川投流</h2><small>共 ${number(f.matched_points)} 个配对采样点</small></div>
      ${figures(f,ads)}
      <small>ROI 仅使用同一采样点的投流支付额和消耗计算。缺少配对数据或消耗为零时留空。</small>` : ''}
    ${products.length ? `<div class="section"><h2>商品明细</h2><small>${number(products.length)} 款</small></div>${productsTable(products)}` : ''}
    ${minutes.length ? `<div class="section"><h2>每分钟进出与原话</h2><small>仅对同时记录进场和离场的样本计算净增。点击时间或原话回看。</small></div>
      ${minutesTable(minutes)}` : ''}
  </section>`
}

export function weeklyReport(weekly) {
  if (!weekly) return ''
  const periods=[['最近 7 天',weekly.current],['前 7 天',weekly.previous]]
  return `<section class="surface pad commerce">
    <div class="section"><h2>千川周报</h2><small>全部团队 · 滚动 7 天，不受上方筛选影响</small></div>
    ${table('千川周报',['周期','投流 ROI','配对支付额','配对消耗','配对场次 / 总场次','全部支付订单','总成交额'],
      periods.map(([label,r])=>`<tr><td>${label}</td><td class="focus-col">${number(r.ad_roi)}</td>
        <td>${stat('matched_ad_gmv',r.matched_ad_gmv)}</td><td>${stat('matched_spend',r.matched_spend)}</td>
        <td>${number(r.matched_sessions)} / ${number(r.sessions)}</td><td>${number(r.orders)}</td><td>${stat('gmv',r.gmv)}</td></tr>`))}
    <small>投流 ROI 按配对的投流支付额合计除以消耗合计计算。总成交额包含其他来源的成交。</small>
  </section>`
}
