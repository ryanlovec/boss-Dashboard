import {api} from './api.js'
import {$, action, date, esc, number, options, sessionBusy} from './ui.js'

const states = {
  off:['未启用',''], opening:['正在打开','processing'], binding:['待绑定','processing'],
  ready:['已绑定','ready'], syncing:['同步中','reviewing'], login_required:['需重新登录','error'],
  error:['异常','error'], queued:['排队中','queued'], retry:['等待重试','processing'],
  success:['同步完成','ready'], disabled:['已停用','']
}

function sourceStatus(item) {
  const [label, style] = states[item.state] || ['状态未知','']
  const detail = item.state==='success' ? number(item.rows)+' 行' :
    typeof item.enabled==='boolean' ? '自动获取'+(item.enabled?'已开启':'已关闭') : ''
  return `<div class="actions"><b>${esc(item.label)}</b><span class="status ${style}">${label}</span>
    ${detail ? `<small>${detail}</small>` : ''}
    ${item.updated ? `<small>更新于 ${date(item.updated)}</small>` : ''}</div>
    ${item.message ? `<small>${esc(item.message)}</small>` : ''}`
}

function platform(p) {
  const binding=p.state==='binding'
  const open=binding || p.state==='opening'
  return `<fieldset data-source="${esc(p.source)}" aria-label="${esc(p.label)}">
    <div aria-live="polite">${sourceStatus(p)}</div>
    ${binding ? `<label>匹配文字（选填）
        <input type="text" value="${esc(p.match)}" maxlength="64" autocomplete="off" placeholder="多账号时，填写报表行里的账号名">
      </label>` : p.match ? `<small>匹配文字　${esc(p.match)}</small>` : ''}
    <div class="actions">
      ${binding ? action('portal','绑定当前页','check','small primary','bind') : ''}
      ${open ? action('portal','取消并关闭窗口',null,'small','cancel') :
        p.state==='syncing' ? '' : action('portal',p.enabled?'重新绑定':'登录','arrow','small','open')}
      ${p.enabled && !open ? action('portal','停用自动获取',null,'small text','disable') : ''}
    </div>
  </fieldset>`
}

export function portalSettings(ctx, selected) {
  const panel=$('#portals',ctx.view)
  panel.innerHTML=`<div class="section"><h2>后台取数</h2>
    <label class="actions">主播<select id="portal-anchor" aria-label="选择取数主播"></select></label></div>
    <div id="portal-guide"><p>绑定后，下播时自动获取本场经营数据。请在专用 Chrome 窗口登录，打开该主播的历史直播列表或带日期和时间的分时报表，取消固定日期和场次筛选，再回到这里绑定当前页。</p>
    <small>抖音直播明细也可在专用窗口打开电商罗盘（compass.jinritemai.com）查看。登录信息仅保存在本机专用浏览器中，停用后仍保留。请勿填写密码或 Cookie。</small></div>
    <div id="portal-sources"></div>`
  const picker=$('#portal-anchor',panel)
  const sources=$('#portal-sources',panel)
  let previous, choices
  function refresh(next) {
    ctx.state=next
    const a=next.anchors.find(row=>row.id==selected) || next.anchors[0]
    const menu=options(next.anchors.map(row=>[row.id,row.name]),a?.id)
    if (choices!==menu) {
      picker.innerHTML=menu
      choices=menu
    }
    picker.parentElement.hidden=!a
    $('#portal-guide',panel).hidden=!a
    if (!a) {
      sources.innerHTML=`<div class="actions"><small>添加主播后，可分别绑定抖音后台和巨量千川。</small>${action('edit','添加主播','plus','small')}</div>`
    } else if (previous?.id!==a.id) {
      selected=a.id
      sources.innerHTML=(a.portals || []).map(platform).join('')
    } else {
      // 轮询只更新变化的平台。绑定过程中保留输入框、选区和焦点。
      for (const [i,p] of (a.portals || []).entries()) {
        const old=previous.portals[i]
        if (JSON.stringify(p)===JSON.stringify(old)) continue
        const field=sources.children[i]
        if (p.state==='binding' && old.state==='binding') {
          $('[aria-live]',field).innerHTML=sourceStatus(p)
        } else field.outerHTML=platform(p)
      }
    }
    previous=a
  }
  picker.onchange=()=>{
    selected=picker.value
    history.replaceState(null,'','#settings/'+encodeURIComponent(selected))
    refresh(ctx.state)
  }
  sources.onkeydown=event=>{
    if(event.key==='Enter' && !event.isComposing && event.target.matches('input')) {
      event.preventDefault()
      $('[data-value=bind]',event.target.closest('fieldset')).click()
    }
  }
  sources.onclick=async event=>{
    const button=event.target.closest('[data-do=portal]')
    if (!button) return
    const field=button.closest('fieldset')
    if (field.disabled) return
    const command=button.dataset.value
    const match=command==='bind' ? $('input',field).value.trim() : undefined
    field.disabled=true
    try {
      await api.portal(selected,field.dataset.source,command,match)
    } catch(error) { ctx.failure(error) }
    try { await ctx.reload(false) }
    catch(error) { ctx.failure(error) }
    finally { field.disabled=false }
  }
  ctx.update=refresh
  refresh(ctx.state)
}

export function syncSummary(items=[]) {
  if (!items.length) return ''
  const has=state=>items.some(item=>item.state===state)
  if (has('login_required')) return '<small class="row-error">后台需登录</small>'
  if (has('error')) return '<small class="row-error">取数异常</small>'
  if (has('syncing') || has('queued')) return '<small>取数中</small>'
  if (has('retry')) return '<small>取数待重试</small>'
  return has('success') ? '<small>已取数</small>' : ''
}

export function syncPanel(s,session,items=[]) {
  const anchor=s.anchors.find(a=>a.id===session.anchor_id)
  const enabled=anchor?.portals?.some(p=>p.enabled)
  const running=items.some(item=>['queued','syncing'].includes(item.state))
  const canSync=enabled && session.recorded && !sessionBusy(session.status) && !running
  let hint=''
  if (session.status==='recording' && enabled) hint='下播后将自动获取本场经营数据。'
  else if (!session.recorded && session.status!=='recording') hint='本场缺少实际录制时间，可在场次处理完成后手动导入经营数据。'
  else if (!enabled) hint='请先为该主播绑定后台并开启自动获取。'
  else if (!items.length) hint=sessionBusy(session.status)?'场次处理完成后可同步。':'本场尚未同步经营数据。'
  return `<section class="surface pad commerce">
    <div class="section"><h2>后台取数</h2><div class="actions">
      ${anchor ? `<a href="#settings/${encodeURIComponent(anchor.id)}">取数设置</a>` : ''}
      ${canSync ? action('sync','重新同步','refresh','small') : ''}
    </div></div>
    ${items.map(item=>`<div class="sync-source">${sourceStatus(item)}</div>`).join('')}
    ${hint ? `<p class="subtle">${hint}</p>` : ''}
  </section>`
}
