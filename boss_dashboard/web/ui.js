const icons = {
  home: 'M3 3h7v10H3ZM14 3h7v6h-7ZM3 17h7v4H3ZM14 13h7v8h-7Z',
  anchors: 'M3 20v-2a5 5 0 0 1 5-5h3a5 5 0 0 1 5 5v2M13 7a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0ZM17 4a3.5 3.5 0 0 1 0 6.5M18 14a5 5 0 0 1 3 4.5V20',
  sessions: 'M3 7V4h7l2 2h8a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1ZM3 10h18',
  review: 'M20.5 11a8.5 8.5 0 1 1-4-7M17 3h4v4M21 3l-5 5M10 8l5 4-5 4Z',
  phones: 'M8 2h8a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2ZM10 18.5h4',
  training: 'M2 7l10-4 10 4-10 4zM5 9v6c4 4 10 4 14 0V9M22 7v9',
  team: 'M3 3v18h18M7 16v-5M13 16V4M19 16V8',
  library: 'M3 4h7l2 2 2-2h7v15h-7l-2 2-2-2H3ZM12 6v15M6 9h3M15 9h3',
  settings: 'M3 6h8m4 0h6M3 12h3m4 0h11M3 18h11m4 0h3M15 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0ZM10 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0ZM18 18a2 2 0 1 1-4 0 2 2 0 1 1 4 0Z',
  plus: 'M12 4v16M4 12h16',
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  right: 'm9 5 7 7-7 7',
  search: 'M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0ZM16 16l5 5',
  close: 'M5 5l14 14M5 19 19 5',
  edit: 'M4 16 16.5 3.5a2.8 2.8 0 0 1 4 4L8 20l-5 1ZM14 6l4 4M13 21h8',
  play: 'M6 4l14 8-14 8Z',
  pause: 'M8 5v14M16 5v14',
  stop: 'M5 5h14v14H5Z',
  upload: 'M4 15v5h16v-5M12 16V3m-5 5 5-5 5 5',
  download: 'M4 15v5h16v-5M12 3v13m5-5-5 5-5-5',
  disk: 'M3 13l2-9h14l2 9v7H3ZM3 13h18M6 16.5h.1M10 16.5h.1',
  live: 'M5.6 5.6a9 9 0 0 0 0 12.8M18.4 5.6a9 9 0 0 1 0 12.8M8.5 8.5a5 5 0 0 0 0 7M15.5 8.5a5 5 0 0 1 0 7M13.5 12a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0Z',
  video: 'M3 5h12v14H3ZM15 10l6-4v12l-6-4Z',
  file: 'M5 3h10l4 4v14H5ZM14 3v5h5M9 12h6M9 16h5',
  pulse: 'M2 12h5l3-8 4 16 3-8h5',
  refresh: 'M3 10a9 9 0 0 1 15-4l3 3M21 4v5h-5M21 14a9 9 0 0 1-15 4l-3-3M3 20v-5h5',
  cut: 'M18 5 7 16M18 19 7 8M8 6a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM8 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z',
  star: 'M11 3c1 7 2 8 9 9-7 1-8 2-9 9-1-7-2-8-9-9 7-1 8-2 9-9ZM19 2v5M16.5 4.5h5',
  check: 'M4 12l5 5L20 6',
  panel: 'M3 4h18v16H3ZM9 4v16',
  tag: 'M5 3h14v18l-7-5-7 5Z',
  calendar: 'M3 5h18v16H3ZM3 10h18M8 3v4m8-4v4',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 6v6l4 2',
  terminal: 'M3 4h18v16H3ZM7 9l3 3-3 3M13 15h4',
  delete: 'M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7',
}
export const icon = (name, size = 18) => `<svg class="icon" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons[name]}"/></svg>`
export const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
})[c])
export const $ = (selector, root = document) => root.querySelector(selector)

function bytes(value) {
  const units = ['B','KB','MB','GB','TB']
  let i = 0
  while (value >= 1000 && i < units.length - 1) { value /= 1000; i++ }
  return value.toLocaleString('zh-CN', {maximumFractionDigits: i ? 2 : 0}) + ' ' + units[i]
}

export function uploadMeter(form, file) {
  const meter = document.createElement('div')
  meter.className = 'upload-meter'
  meter.innerHTML = `<div class="upload-summary">
      <span role="status"></span><small></small><b></b>
    </div>
    <div class="upload-track" role="progressbar" aria-label="文件上传进度" aria-valuemin="0" aria-valuemax="100">
      <i></i><span></span>
    </div>`
  $('.form-actions',form).prepend(meter)
  const status = $('[role=status]',meter)
  const track = $('.upload-track',meter)
  const counter = $('small',meter)
  const percent = $('b',meter)
  const steps = {
    preparing: ['upload','准备上传'],
    sending: ['upload','正在上传'],
    checking: ['refresh',form.elements.anchor_id ? '正在校验并归档录像' : '正在校验并保存数据'],
    accepted: ['check','已导入，正在刷新']
  }
  function update(loaded, total, phase) {
    if (phase !== meter.dataset.phase) {
      const [symbol, label] = steps[phase]
      meter.dataset.phase = phase
      status.innerHTML = icon(symbol,16) + label
    }
    const ratio = total ? Math.min(loaded / total, 1) : 0
    const value = Math.floor(ratio * 100)
    percent.textContent = value + '%'
    counter.textContent = bytes(loaded) + ' / ' + bytes(total)
    track.style.setProperty('--uploaded', ratio)
    track.setAttribute('aria-valuenow', value)
    track.setAttribute('aria-valuetext', value + '%，已上传 ' + counter.textContent)
  }
  update(0, file.size, 'preparing')
  return {update, remove: () => meter.remove()}
}

export const number = value => Number.isFinite(value) ? value.toLocaleString('zh-CN', {maximumFractionDigits: 2}) : '—'
export const date = value => value ? new Date(value).toLocaleString('zh-CN', {
  month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false
}) : '—'
export function clock(seconds) {
  if (!Number.isFinite(seconds)) return '—'
  const n = Math.max(0, Math.floor(seconds))
  return [Math.floor(n / 3600), Math.floor(n / 60) % 60, n % 60].map(v => String(v).padStart(2, '0')).join(':')
}
export const action = (id, text, glyph, variant = '', value = '') =>
  `<button type="button" class="btn ${variant}" data-do="${id}" data-value="${esc(value)}">${glyph ? icon(glyph, 17) : ''}${esc(text)}</button>`
export const tool = (id, text, glyph, value = '') =>
  `<button type="button" class="btn tool" data-do="${id}" data-value="${esc(value)}" aria-label="${esc(text)}" title="${esc(text)}">${icon(glyph)}</button>`
export const empty = (message, content = '', glyph = 'sessions') =>
  `<div class="empty">${icon(glyph, 29)}<p>${esc(message)}</p>${content}</div>`
export const toggle = (name, text, checked, disabled = false) =>
  `<span class="switch"><input type="checkbox" name="${name}" aria-label="${esc(text)}" ${checked ? 'checked' : ''} ${disabled ? 'disabled' : ''}><i></i></span>`
export const lookup = (s, id) => s.anchors.find(a => a.id == id)?.name || '未关联主播'
export const avatar = name => `<span class="avatar">${esc(Array.from(name || '?')[0])}</span>`
export const statuses = {
  live:'直播中',offline:'未开播',unknown:'待检测',paused:'已暂停',error:'异常',
  recording:'录制中',queued:'排队中',processing:'处理中',completed:'已归档',interrupted:'已中断',
  pending_review:'待复盘',reviewing:'复盘中',
  local:'仅本地',ready:'已就绪',missing:'未就绪'
}
export const status = code => `<span class="status ${esc(code)}">${esc(statuses[code] || '未知')}</span>`
export const sessionBusy = code => ['recording','queued','processing','reviewing'].includes(code)
export const codexReady = h => h.codex && h.codex_login
export const codexAccess = h => !h.codex ? '请先安装 Codex CLI' : '请用 ChatGPT 账号登录 Codex CLI'
export const sharedMaterials = c => '话术、时间码、统计数据、漏斗汇总、最多前三款商品的名称与汇总、音频特征和六维标准' + (c.images_enabled ? '，以及抽取的关键帧' : '')
  + (c.deepseek_enabled ? '。DeepSeek 也会接收转写文字和片段编号，单独计费' : '')
export const anchorStatus = (state, a) => !a.room_url ? 'local' :
  !a.auto_monitor || !state.monitoring ? 'paused' : a.monitor_status || 'unknown'
export const metrics = {
  duration:'时长', online:'在线人数', peak_online:'峰值在线', avg_online:'平均在线', entered:'进场', left:'离场', net_entered:'净增',
  comments:'评论', likes:'点赞', follows:'关注', gifts:'礼物', clicks:'点击', orders:'订单', gmv:'成交额', retention:'留存率', views:'商品曝光', cart:'加购', paid:'支付人数', impressions:'直播曝光',
  spend:'投流消耗', ad_gmv:'投流支付额'
}
export const stat = (key, value) => key === 'duration' ? clock(value) :
  ['retention','click_rate'].includes(key) && Number.isFinite(value) ? number(value*100)+'%' :
  (['gmv','spend','ad_gmv','matched_spend','matched_ad_gmv'].includes(key) && Number.isFinite(value) ? '¥' : '') + number(value)
export const options = (rows, selected) => rows.map(([value, text]) =>
  `<option value="${esc(value)}" ${value == selected ? 'selected' : ''}>${esc(text)}</option>`).join('')
export const asText = value => Array.isArray(value) ? value.join(' · ') :
  (typeof value === 'object' && value !== null ? JSON.stringify(value) : String(value ?? ''))
