import {api} from './api.js'
import {syncSummary} from './portals.js'
import {action, tool, toggle, icon, esc, date, clock, number, empty, lookup, avatar, status, statuses, anchorStatus, options, codexReady, codexAccess, sharedMaterials} from './ui.js'

const add = () => action('edit', '添加主播', 'plus', 'primary')
const upload = () => action('import', '导入录像', 'upload')
export const search = (placeholder, value = '') =>
  `<label class="filter">${icon('search',16)}<input type="search" id="filter" placeholder="${esc(placeholder)}" aria-label="${esc(placeholder)}" value="${esc(value)}"></label>`
export const section = (title, link, text = '查看全部') =>
  `<div class="section"><h2>${title}</h2>${link ? `<a href="#${link}">${text}${icon('right',14)}</a>` : ''}</div>`
export const heading = (title, actions = '', sub = '') =>
  `<div class="heading"><div><h1>${esc(title)}</h1>${sub ? `<p>${esc(sub)}</p>` : ''}</div><div class="actions">${actions}</div></div>`

function healthRows(h) {
  return [
    ['video','FFmpeg','录像与封装',h.ffmpeg],
    ['live','StreamGet','直播源检测',h.streamget],
    ['file','MLX Whisper','本地转写',h.mlx_whisper],
    ['terminal','Pi SDK','可选文字预筛',h.pi_sdk,h.pi_sdk ? '已安装' : '可用直连'],
    ['pulse','Dycast','互动数据',h.dycast,h.dycast ? '监听中' : '未监听'],
    ['terminal','Codex CLI','复盘与问答',codexReady(h),!h.codex ? '未检测到' : h.codex_login ? '已登录' : '待登录']
  ].map(([glyph, name, label, ok, text]) => `<div class="health-row">${icon(glyph, 19)}<b title="${label}">${name}</b>
    <span class="status ${ok ? 'ready' : ''}">${text || (ok ? '已就绪' : '未就绪')}</span></div>`).join('')
}

export function environment(h) {
  return `<h2>本机环境</h2>${h.dycast_error ? `<p class="notice">${esc(h.dycast_error)}</p>` : ''}
    <div class="surface health">${healthRows(h)}</div>
    <div class="codex-setup">
      <p>${esc(h.codex_message || (codexReady(h) ? '已登录 ChatGPT' : codexAccess(h)))}</p>
      ${codexReady(h) ? '' : `<small>${h.codex ? '在这台 Mac 的终端中执行以下命令，按提示用 ChatGPT 账号登录。' : ''}</small>
        <pre><code>${esc(h.codex ? h.login_command || 'codex login' : '联网重新启动 Mac 版可自动安装 Codex。')}</code></pre>
        <small>未登录时仍可录制、转写和查看本地报告。</small>`}
    </div>`
}

export function reviewNotice(c) {
  if (!c.codex_enabled) return '<p class="subtle">自动复盘已关闭。生成本地报告后，可在复盘工作台手动启动 Codex。</p>'
  return `<p class="subtle">已开启自动复盘。处理完成后会使用当前 ChatGPT 账号的 Codex 额度，发送${sharedMaterials(c)}，不发送整段录像。<a class="inline-link" href="#settings">复盘设置</a></p>`
}

export function sessionList(s, rows, compact = false) {
  if (!rows.length) return empty('暂无场次，录制或导入后将显示在这里', compact ? '' : upload())
  return `<div class="list-wrap"><div class="session-list ${compact ? 'compact' : ''}">
    <div class="session-row labels"><span>主播</span><span>开始时间</span><span>时长</span>${compact ? '' : '<span>录像</span><span>文字稿</span><span>复盘报告</span>'}<span>状态</span><span></span></div>
    ${rows.map(r => {
      const name = lookup(s,r.anchor_id)
      const duration = r.summary?.duration ?? (r.ended_at ? (Date.parse(r.ended_at)-Date.parse(r.started_at))/1000 : null)
      return `<a href="#review/${r.id}" class="session-row" data-search="${esc(name+' '+date(r.started_at))}" data-status="${esc(r.status)}">
        <span class="identity">${avatar(name)}<b>${esc(name)}</b></span><span>${date(r.started_at)}</span>
        <span class="numeric">${clock(duration)}</span>
        ${compact ? '' : [r.has_video,r.has_transcript,r.has_report].map(has => `<span class="flag">${has ? icon('check',16) : '—'}</span>`).join('')}
        <span>${status(r.status)}${compact?'':syncSummary(r.sync)}</span>${icon('right',16)}</a>`
    }).join('')}</div></div>`
}

function monitorTile(s,a) {
  const capture = s.sessions.find(r => r.anchor_id === a.id && r.status === 'recording')
  return `<article class="monitor">
    <div class="preview">
      <span>${icon('live',22)} ${capture?'预览暂不可用':'等待录制'}</span>
      ${capture ? `<img alt="" data-preview="${a.id}" src="${api.preview(a.id)}">` : ''}
      ${status(capture ? 'recording' : anchorStatus(s,a))}
      ${Number.isFinite(a.online) ? `<div class="online" aria-label="在线人数">${icon('anchors',14)}${number(a.online)}</div>` : ''}
    </div>
    <div class="identity">${avatar(a.name)}<div><b>${esc(a.name)}</b><small>${esc(a.error || a.team)}</small></div>
    ${capture ? tool('stop','停止录制','stop',a.id) : tool('edit','编辑主播','edit',a.id)}</div>
  </article>`
}

function environmentLine(s) {
  const h=s.health
  const missing = [
    !h.ffmpeg && 'FFmpeg', !h.ffprobe && 'ffprobe', !h.streamget && 'StreamGet',
    !h.mlx_whisper && 'MLX Whisper', s.settings.codex_enabled && !codexReady(h) && (h.codex ? 'Codex 待登录' : 'Codex CLI')
  ].filter(Boolean)
  const message = missing.length ? '待检查　' + missing.join(' · ') : '本机已就绪'
  return `<a class="system-line ${missing.length?'attention':''}" href="#settings">
    ${icon(missing.length ? 'pulse':'check',17)}<span>${message}</span>${icon('right',14)}</a>`
}

// 装饰性声波只表示信号状态，不作在线或经营曲线。
function signalArt() {
  const curves = Array.from({length: 18},(_,i)=>{
    const shift=i*4
    return `<path d="M-60 ${194+shift} C240 ${100+shift},255 ${360-shift*1.6},438 ${247-shift}
        S630 ${88+shift*3},792 ${150+shift} S1000 ${137-shift},1090 ${124+shift*1.4}"/>`
  }).join('')
  return `<svg class="signal-art" aria-hidden="true" viewBox="0 0 1000 360" preserveAspectRatio="none">
    <defs><linearGradient id="flow-ink"><stop stop-color="#388bfe"/><stop offset=".56" stop-color="#4af5d0"/><stop offset="1" stop-color="#469bff"/></linearGradient></defs>
    <g stroke="url(#flow-ink)" stroke-width=".85" fill="none">${curves}</g></svg>`
}

function latestSession(s) {
  const r=s.sessions.find(item=>item.processing?.active) || s.sessions.find(item=>item.has_report || item.has_video)
  if (!r) return ''
  const metrics = [['支付金额',r.summary?.gmv,'¥'],['支付订单',r.summary?.orders,''],['峰值在线',r.summary?.peak_online,'']]
    .filter(([,v])=>Number.isFinite(v))
  const name = esc(lookup(s,r.anchor_id))
  return `<a class="last-show" href="#review/${r.id}">
    <div class="identity">${avatar(lookup(s,r.anchor_id))}<div><b>${name}</b>
      ${r.processing ? `<span class="status ${esc(r.status)}">${esc(r.processing.label)}</span>` : status(r.status)}</div></div>
    <div class="session-impact">${metrics.map(([label,value,prefix])=>`<div>${label}<b>${prefix}${number(value)}</b></div>`).join('')}</div>
    <span class="btn primary">${r.processing ? '查看进度' : '查看复盘'}${icon('arrow',17)}</span></a>`
}

export function home(s) {
  const recording = new Set(s.sessions.filter(r=>r.status==='recording').map(r=>r.anchor_id))
  const live = s.anchors.filter(a => recording.has(a.id) || anchorStatus(s,a)==='live')
    .sort((a,b)=>Number(recording.has(b.id))-Number(recording.has(a.id)) || (b.online??-1)-(a.online??-1))
  const monitored = s.anchors.filter(a => a.auto_monitor && a.room_url)
  const errors = s.anchors.filter(a => a.error)
  if (!s.anchors.length && !s.sessions.length) {
    return `<div class="first-use">
      <section class="hero">
        ${signalArt()}
        <div class="wave" aria-hidden="true"><canvas id="wave"></canvas></div>
        <div class="hero-copy">
          <h1>接入第一个<em>直播间</em></h1>
          <div class="actions">${add()}${upload()}</div>
        </div>
      </section>
      <div class="first-footer">${environmentLine(s)}${action('customize','六维指标','settings','text')}</div>
    </div>`
  }
  const online = live.length && live.every(a=>Number.isFinite(a.online))
    ? live.reduce((sum,a)=>sum+a.online,0) : null
  const headline = live.length ? `<span>直播中</span><b>${live.length}</b>` :
    (!monitored.length ? '暂无监控' : s.monitoring ? '等待开播' : '监控已暂停')
  const metrics = live.length ?
    [['合计在线',online,'anchors'],['录制中',recording.size,'sessions/recording']] :
    [['全部主播',s.anchors.length,'anchors'],['累计场次',s.sessions.length,'sessions']]
  return `<div class="live-strip ${live.length?'on-air':''} ${s.monitoring?'watching':''}">
      ${signalArt()}<h1>${headline}</h1>
      <div class="live-counts">${metrics.map(([label,n,url])=>`<a href="#${url}">${label}<b>${number(n)}</b></a>`).join('')}</div>
      <div class="actions">${upload()}${add()}</div>
    </div>
    ${errors.length ? `<a class="notice" href="#anchors">${errors.length} 位主播异常 · ${esc(errors[0].name)}　${esc(errors[0].error)} ${icon('right',16)}</a>` : ''}
    ${live.length ? `${section('实时画面','anchors','管理主播')}<div class="wall">${live.map(a=>monitorTile(s,a)).join('')}</div>` : latestSession(s)}
    ${s.sessions.length ? `${section('最近场次','sessions')}<div class="surface recent">${sessionList(s,s.sessions.slice(0,5),true)}</div>` :
      `<div class="watch-list">${s.anchors.map(a=>`<a href="#anchors">${avatar(a.name)}<b>${esc(a.name)}</b>${status(anchorStatus(s,a))}</a>`).join('')}</div>`}
    <div class="first-footer">${environmentLine(s)}<a class="btn text" href="#anchors">主播管理${icon('right',16)}</a></div>`
}

export function anchors(s) {
  const rows = s.anchors.map(a => `<div class="anchor-row" data-id="${a.id}" data-search="${esc([a.name,a.team,a.room_url].join(' '))}">
    <div class="identity">${avatar(a.name)}<div><b>${esc(a.name)}</b><small>${esc(a.team || '未分组')}</small></div></div>
    <div>${status(anchorStatus(s,a))}<small>${esc(a.room_url?.split('/').pop() || '')}</small></div>
    <span>${number(a.online)}</span>
    ${toggle('auto_monitor',a.name+' 监控',a.auto_monitor, !a.room_url)}
    ${toggle('auto_record',a.name+' 自动录制',a.auto_record, !a.room_url)}
    ${toggle('auto_transcribe',a.name+' 自动转写',a.auto_transcribe)}
    <div class="actions">${s.sessions.some(r=>r.anchor_id===a.id && r.status==='recording') ? tool('stop','停止录制','stop',a.id) : ''}
    ${tool('edit','编辑主播','edit',a.id)}</div>
    ${a.error ? `<div class="row-error">${esc(a.error)}</div>` : ''}</div>`).join('')
  return heading('主播管理', upload()+add()) + (rows ? `
    <div class="toolbar">${search('搜索主播、团队或房间号')}<span class="subtle">共 ${s.anchors.length} 位主播</span></div>
    <section class="surface list-wrap"><div class="anchor-list">
    <div class="anchor-row labels"><span>主播 / 团队</span><span>直播间</span><span>在线</span><span>监控</span><span>自动录制</span><span>自动转写</span></div>
    ${rows}</div></section>` : empty('添加抖音直播间，或创建仅用于本地复盘的主播。', add(), 'anchors'))
}

export function sessions(s, recording) {
  return heading('场次档案',upload()) + `<div class="toolbar">${search('搜索主播或日期')}
    <select id="status-filter" aria-label="筛选场次状态">${options([
      ['','全部状态'],...['recording','queued','processing','pending_review','reviewing','completed','error','interrupted'].map(code=>[code,statuses[code]])
    ], recording ? 'recording' : '')}</select></div>
    <div class="surface" id="session-rows">${sessionList(s, s.sessions)}</div>`
}

export function settings(s) {
  const c=s.settings
  const field = (name, text, min, max, unit) => `<label class="setting"><span>${text}</span>
    <span><input type="number" name="${name}" required min="${min}" max="${max}" value="${esc(c[name])}"> ${unit}</span></label>`
  return heading('系统设置') + `<section id="portals" class="surface pad" aria-label="后台取数"></section>
  <div class="settings-grid"><form id="settings-form" class="surface pad">
    <div class="section"><h2>监控与采集</h2>${action('customize','自定义六维指标','settings','small')}</div>${field('poll_seconds','开播检测间隔',5,600,'秒')}
    ${field('frame_interval','关键帧间隔',1,120,'秒')}
    ${field('dycast_port','Dycast 端口（填 0 关闭）',0,65535,'')}
    <h2>Codex 复盘</h2>
    <p class="subtle">复盘使用本机已登录的 ChatGPT 账号及其 Codex 额度。发送${sharedMaterials(c)}，不发送整段录像。请只处理已获授权的材料。</p>
    <label class="setting"><span>自动复盘<small>下播、导入或补充材料后自动分析，包括待复盘场次。</small></span>${toggle('codex_enabled','自动复盘',c.codex_enabled)}</label>
    <label class="setting"><span>允许向 Codex 发送关键帧<small>关闭后，画面仅留在本机。</small></span>${toggle('images_enabled','允许向 Codex 发送关键帧',c.images_enabled)}</label>
    <label class="setting"><span>分段复盘<small>适合长场，消耗更多 Codex 额度。</small></span>${toggle('full_review','分段复盘',c.full_review)}</label>
    <h2>DeepSeek 省额度模式</h2>
    <p class="subtle">DeepSeek Flash 单独计费，仅接收字幕和编号。相同批次优先复用本地缓存。</p>
    <label class="setting"><span>启用文字预筛</span>${toggle('deepseek_enabled','启用 DeepSeek 预筛',c.deepseek_enabled)}</label>
    <label class="setting"><span>API Key<small>保存在 Mac 钥匙串</small></span><input type="password" autocomplete="new-password" name="deepseek_key" maxlength="512" placeholder="${c.deepseek_key_set ? '已保存，留空不更改' : '粘贴 DeepSeek 密钥'}"></label>
    ${c.deepseek_key_set?'<label class="inline-check"><input type="checkbox" name="deepseek_delete"> 保存时删除密钥并关闭预筛</label>':''}
    <div class="form-actions"><button class="btn primary" type="submit">保存设置</button></div>
  </form><div>
    <section id="app-update" class="surface pad" aria-label="应用更新"></section>
    <section id="environment" aria-live="polite">${environment(s.health)}</section>
  </div></div>`
}
