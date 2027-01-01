import {api} from './api.js'
import {esc, icon, date, lookup, clock, options} from './ui.js'

const name = (s,r) => `${lookup(s,r.anchor_id)} · ${date(r.started_at)} · #${r.id}`
const stateNames = {matched:'已覆盖', partial:'内容不全', missing:'缺少内容', check:'待确认'}
export const filters = [['total','全部节点'],['covered','已覆盖'],['missing','内容缺失'],['order','节点错序'],
  ['movement','肢体动作'],['expression','情绪表达'],['check','待确认']]

const cue = (time, end) => clock(time).replace(/^00:/,'')+' – '+clock(end).replace(/^00:/,'')
const play = (id,time,end) => `<button type="button" class="tr-time" data-replay="${id}" data-at="${time}" data-end="${end}">
  ${icon('play',13)} ${cue(time,end)}</button>`

export function bar(s, catalog, model, sid, compare) {
  const sessions = s.sessions.filter(r=>!compare || r.id!==model?.source_id)
  const title = compare?'新人':'标杆'
  return `<div class="tr-title"><h1>话术训练</h1>
    <div class="tr-switch"><button data-lab="teach" aria-pressed="${!compare}">标杆标注</button>
    <button data-lab="compare" aria-pressed="${compare}" ${model?'':'disabled title="先保存一个标杆节点"'}>新人对标</button></div>
    <div class="tr-end"></div>
    <button class="btn" data-lab="new">${icon('plus',16)} 新建模型</button>
    ${model?'<button class="btn text danger-text" data-lab="delete-model">删除模型</button>':''}</div>
    <div class="tr-source">
      <label>${icon('training',19)}<select aria-label="话术模型" data-picker="model">
      ${options([[0,'新模型'],...catalog.models.map(m=>[m.id,m.name+' · #'+m.id])],model?.id||0)}</select></label>
      <label><b>${title}</b><select aria-label="${title}录屏" data-picker="session" ${model&&!compare?'disabled':''}>
        ${options([[0,'选择已有场次'],...sessions.map(r=>[r.id,name(s,r)])],sid)}</select></label>
      ${!model||compare?`<button class="btn primary" data-lab="upload">${icon('upload',17)} 导入${title}录屏</button>`:
        `<a class="btn" href="#review/${sid}">${icon('review')} 场次复盘</a>`}
    </div>`
}

export function blank(session, compare, pending) {
  const title = pending ? session?.processing?.label || '等待归档' : session?'未找到可用字幕': compare?'选择新主播的录屏':'用一场爆款直播，教会看台你的话术'
  const detail = pending ? session?.processing?.detail || '完成后自动打开' : session?
    (session.error || '可以补充带时间的字幕，或到本场复盘重新转写。') : compare?'选择上方场次或导入录像，自动逐个节点比对。':'选原话，标目的，再用新人录屏对标。'
  return `<section class="tr-blank ${pending?'pending':''}">
    <div class="tr-graphic" aria-hidden="true"><i></i><i></i><i></i>${icon(compare?'team':'training',54)}</div>
    <h2>${esc(title)}</h2><p>${esc(detail)}</p>
    ${session&&!pending&&session.status!=='reviewing'?'<button class="btn primary" data-lab="transcript">导入文字稿</button>':''}
    ${session?`<a class="btn" href="#review/${session.id}">打开场次复盘 ${icon('arrow')}</a>`:
       `<button class="btn" data-lab="upload">${icon('video')} 选择本地录像</button>`}
    </section>`
}

export function ribbon(model, active) {
  if (!model) return ''
  return `<div class="tr-chain" aria-label="标杆节点">
    ${model.nodes.map((node,i)=>`<button data-edit="${node.id}" aria-pressed="${active===node.id}" title="${esc(node.goal)}">
      <i>${String(i+1).padStart(2,'0')}</i><b>${esc(node.purpose)}</b>
      <span>${node.stale?'需重选':node.examples+' 例'}</span></button>`).join('')}
    <button data-lab="reset">${icon('plus',14)} 新节点</button></div>`
}

export function transcript(session, total) {
  return `<section class="tr-pane tr-script">
    ${session?.has_video?`<video aria-label="训练录像" controls preload="metadata" playsinline src="${api.video(session.id)}"></video>`:''}
    <div class="tr-tools"><h2>原话</h2><input data-filter type="search" aria-label="搜索原话" placeholder="搜索 ${total} 句话">
      <button class="btn text" data-lab="range">连选</button>
      <button class="btn text" data-lab="clear">清空</button></div>
    <div class="tr-lines"></div><div class="tr-pager"></div></section>`
}

export function lineViews(rows, selected, marked) {
  return rows.map(row=>`<div class="tr-line" data-row="${row.id}">
    <button class="tr-time" data-seek="${row.time}" title="回看 ${clock(row.time)}">${icon('play',12)} ${clock(row.time).replace(/^00:/,'')}</button>
    <label><input type="checkbox" data-line="${row.id}" ${selected.has(row.id)?'checked':''}>
      <span>${esc(row.quote)}</span><em>${esc(marked.get(row.id)||row.label)}</em></label></div>`).join('') || '<p>未找到对应原话</p>'
}

export function editor(catalog, model, node, draftName) {
  return `<form class="tr-pane tr-editor">
    <div class="tr-tools"><h2>${node?'编辑节点':'标注节点'}</h2><span data-count></span><div class="tr-end"></div>
      ${node&&model.nodes.length>1?'<button type="button" class="btn text danger-text" data-lab="delete-node">删除节点</button>':''}
      <button class="btn primary small" type="submit" disabled>${icon('training')} ${node?'更新节点':'保存并训练'}</button></div>
    <div class="tr-fields">
      <label>模型名称<input name="name" required maxlength="64" value="${esc(model?.name||draftName)}" placeholder="例如 防水面料演示"></label>
      <div class="tr-pair"><label>目的<select data-picker="purpose" aria-label="话术目的">${options(
        [...catalog.presets.map(p=>[p.purpose,p.purpose]),['','自定义']],node?.purpose||catalog.presets[0].purpose)}</select></label>
      <label>关注指标<select name="metric">${options(catalog.metrics.map(m=>[m.key,m.name]),node?.metric||catalog.presets[0].metric)}</select></label></div>
      <input name="purpose" maxlength="36" aria-label="自定义目的" placeholder="填写自定义目的" hidden>
      <label>具体目标<input name="goal" maxlength="180" required value="${esc(node?.goal)}" placeholder="希望观众做什么"></label>
      <div class="tr-result" aria-live="polite"></div>
      <label>观察结果<input name="observation" maxlength="300" value="${esc(node?.observation)}" placeholder="人工补充，例如评论集中询问尺码"></label>
      <div class="tr-pair"><label>动作要领<input name="gesture" maxlength="180" value="${esc(node?.gesture)}" placeholder="举到镜头前"></label>
        <label>情绪表达<input name="expression" maxlength="180" value="${esc(node?.expression)}" placeholder="放慢语速，强调重点"></label></div>
    </div>
  </form>`
}

export function evidence(sample, metric=null) {
  if (!sample) return '<p>勾选原话，查看同期结果</p>'
  const result = metric ? sample.results[metric] : sample.result
  return `<b>${esc(result?.text||'待验证 · 暂无对应的经营数据')}</b>
    <p>${icon('video',15)} ${esc(sample.movement)}</p><p>${icon('pulse',15)} ${esc(sample.voice)}</p>
    ${sample.caution?`<small>${esc(sample.caution)}</small>`:''}`
}

function clip(title, id, sample) {
  return `<div class="tr-clip"><div class="tr-tools"><h3>${title}</h3>${sample?play(id,sample.time,sample.end):''}</div>
    ${sample?`<blockquote>${esc(sample.quote)}</blockquote><div class="tr-result">${evidence(sample)}</div>`:
      '<p class="tr-miss">暂无对应原话</p>'}</div>`
}

export function comparison(model, report, sid, selected, filter) {
  const {items, counts, evaluated} = report
  const unknown = evaluated[filter]===0
  const empty = unknown ? (filter==='movement'?'需要两场对应片段都有清晰的单人画面':'需要两场对应片段都有可对比的声音或节奏数据') : '暂无对应结果'
  const active=items.findIndex(r=>r.node_id===selected)
  const show = r=>filter==='total'||(filter==='covered'?r.status==='matched':r.kinds.includes(filter))
  return `<div class="tr-stats">
    ${filters.map(([k, title])=>`<button data-kind="${k}" aria-pressed="${filter===k}">
      <strong>${evaluated[k]===0?'—':counts[k]}</strong><span>${title}</span></button>`).join('')}</div>
    <div class="tr-board"><div class="tr-stack" aria-label="对标节点">
      ${items.map((r,i)=>!show(r)?'':`<button data-focus="${r.node_id}" aria-pressed="${active===i}" class="${r.issues.length?'warn':''}">
        <i>${String(i+1).padStart(2,'0')}</i><span><b>${esc(model.nodes[i].purpose)}</b>
        <small>${esc([r.kinds.includes('order')?'错序':'',r.kinds.includes('movement')?'动作':'',r.kinds.includes('expression')?'表达':''].filter(Boolean).join(' · ')||r.basis)}</small></span>
        <em>${stateNames[r.status]}</em></button>`).join('')}
      ${items.some(show)?'':'<p>'+(unknown?'证据不足':'当前分类没有节点')+'</p>'}</div>
      ${active<0?'<div class="tr-pane tr-none">'+empty+'</div>':
        detail(model, model.nodes[active],items[active],sid)}
    </div>`
}

function detail(model,node,item,sid) {
  return `<section class="tr-pane tr-detail">
    <div class="tr-tools"><h2>${esc(node.purpose)}</h2><span>${esc(item.basis)}</span><div class="tr-end"></div>
      ${item.corrected?'<button class="btn text" data-lab="undo">撤回纠正</button>':''}
      <button class="btn small" data-lab="fix">${icon('edit',14)} 纠正匹配</button></div>
    <p>${esc(node.goal)} · ${esc(node.metric_name)}</p>
    ${node.stale?'<p class="tr-miss">标杆原话已变，当前使用保存时的样例。请回标注页重新选句。</p>':''}
    <div class="tr-pair">${clip('标杆',model.source_id,node.sample)}${clip('新人',sid,item.match)}</div>
    ${node.observation?`<p>标杆观察 · ${esc(node.observation)}</p>`:''}
    ${item.issues.map(issue=>`<div class="tr-issue"><b>${esc(issue.title)}</b> ${esc(issue.evidence)}
       <p>${icon('arrow',15)} ${esc(issue.advice)}</p></div>`).join('')}
    <div class="tr-rehearse"><h3>跟练原话</h3><blockquote>${esc(item.practice)}</blockquote>
      ${node.gesture?`<p>动作 · ${esc(node.gesture)}</p>`:''}
      ${node.expression?`<p>表达 · ${esc(node.expression)}</p>`:''}</div>
  </section>`
}

export function correction(model, node) {
  return `<div class="tr-pane tr-correction"><h2>纠正匹配 · ${esc(node.purpose)}</h2>
    ${clip('标杆',model.source_id,node.sample)}<p>勾选新人对应的原话，确认后用于下一场匹配。</p>
    <div data-count></div>
    <div class="actions"><button class="btn primary" data-lab="learn">确认并学习</button>
    <button class="btn" data-lab="missing">确认本场遗漏</button><button class="btn text" data-lab="cancel">取消</button></div></div>`
}
