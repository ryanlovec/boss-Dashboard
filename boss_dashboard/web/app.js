import {api} from './api.js'
import {action, tool, toggle, icon, esc, date, empty, lookup, number, options, uploadMeter, $} from './ui.js'
import {home, anchors, sessions, sessionList, settings, search, environment, reviewNotice} from './views.js'
import {review} from './review.js'
import {training} from './training.js'
import {phones, team} from './panels.js'
import {drawWave, dimensionEditor} from './radar.js'
import {portalSettings} from './portals.js'
import {updateSettings} from './updates.js'

const appName = document.title
const menu = [
  ['home','直播总览'],['anchors','主播管理'],['sessions','场次档案'],['phones','手机控制'],
  ['review','复盘工作台'],['training','话术训练'],['team','团队对比'],['library','话术库']
]
const view = $('#view')
const sheet = $('#sheet')
const uploading = () => !!$('.upload-meter',sheet)
const warnOnExit = event => { event.preventDefault(); event.returnValue = true }
sheet.addEventListener('cancel',event=>{ if (uploading()) event.preventDefault() })
let state, controller, route, sessionID, context, notification, revision=0
const title = page => menu.find(item=>item[0]===page)?.[1] || '系统设置'
const navigate = hash => { if (location.hash === '#'+hash) render(); else location.hash = hash }

function toast(message, warning = false) {
  clearTimeout(notification)
  const node = $('#toast')
  node.textContent = message
  node.className = warning ? 'show warning' : 'show'
  notification = setTimeout(()=>node.className='',warning ? 7000 : 3200)
}

function failure(error) {
  const inline = sheet.open && $('#error',sheet)
  if (inline) inline.textContent = error.message
  else toast(error.message,true)
}

function menuLink([id,name]) {
  return `<a href="#${id}" ${route===id?'aria-current="page"':''} aria-label="${esc(name)}" title="${esc(name)}">${icon(id,19)}<span>${name}</span></a>`
}
function chrome() {
  $('#nav').innerHTML = menu.slice(0,3).map(menuLink).join('')+'<hr>'+menu.slice(4).map(menuLink).join('')
  const storage = Number.isFinite(state.health.free_gb) ? number(state.health.free_gb)+' GB 可用' : ''
  $('#rail-footer').innerHTML = menuLink(menu[3])+menuLink(['settings','系统设置'])+
    (storage ? `<div class="storage" title="${storage}">${icon('disk',17)}<div>${storage}</div></div>` : '')
  $('#top').innerHTML = `${tool('rail','展开或收起侧栏','panel')}
    ${route==='home' ? `<span class="crumb">${title(route)}</span>` : ''}
    <button class="quick" data-do="search">${icon('search',16)} 搜索 <kbd>${navigator.platform.startsWith('Mac') ? '⌘ K' : 'Ctrl K'}</kbd></button>
    <div class="monitor-toggle">
      <button data-do="monitor" aria-pressed="${!!state.monitoring}" title="${state.monitoring?'暂停全局监控':'启动全局监控'}">
        <span class="status ${state.monitoring?'live':''}">${state.monitoring?'监控中':'监控已暂停'}</span>
        ${state.monitoring ? '<span class="watch-bars" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></span>' : icon('play',15)}
      </button>
    </div>`
}

function render() {
  if (!state) return
  controller?.abort()
  controller = new AbortController()
  const signal = controller.signal
  const [page, id, second, mode] = location.hash.slice(1).split('/')
  route = [...menu.map(m=>m[0]),'settings'].includes(page) ? page : 'home'
  sessionID = Number(id) || state.sessions[0]?.id
  document.title = title(route)+' · '+appName
  chrome()
  context = {state, view, signal, toast, reload, pop, navigate, failure, importVideo}
  switch (route) {
    case 'anchors': view.innerHTML = anchors(state); break
    case 'sessions': view.innerHTML = sessions(state, id==='recording'); filter(); break
    case 'settings':
      view.innerHTML = settings(state)
      portalSettings(context, id)
      context.refreshUpdate = updateSettings(context)
      break
    case 'review': review(context,sessionID, Number(second)||0).catch(e=>pageError(e,signal)); break
    case 'training': training(context, id, second, mode).catch(e=>pageError(e,signal)); break
    case 'phones': phones(context).catch(e=>pageError(e,signal)); break
    case 'library':
    case 'team': team(context, route==='library', Number(id)||7).catch(e=>pageError(e,signal)); break
    default:
      view.innerHTML = home(state)
      if ($('#wave')) drawWave($('#wave'),signal,state.settings)
  }
}

function pageError(error,signal) {
  if (!signal?.aborted) view.innerHTML = empty(error.message,action('reload','重试','refresh'),'pulse')
}

async function reload(full = true) {
  const version = ++revision
  const updated = await api.state()
  if (version!==revision) return
  const previous = state
  const changed = JSON.stringify(previous)!==JSON.stringify(updated)
  if (changed) state = updated
  if (full || !route) return render()
  if (!changed && (!context.update || context.state===state)) return
  if (changed) chrome()
  if (route==='review' && !sessionID && state.sessions.length) return render()
  if (route==='settings') {
    const keys=['codex','codex_login','codex_message','dycast','dycast_error']
    if (keys.some(k=>previous.health[k]!==state.health[k])) $('#environment').innerHTML=environment(state.health)
    if (JSON.stringify(previous.update)!==JSON.stringify(state.update)) context.refreshUpdate(state.update)
    return context.update(state)
  }
  if (context.update) return context.update(state)
  if (route==='sessions') {
    $('#session-rows').innerHTML=sessionList(state,state.sessions)
    return filter()
  }
  if (!['home','anchors'].includes(route) || view.contains(document.activeElement) && document.activeElement !== view) return
  const query = $('#filter')?.value
  if (route==='home' && !state.anchors.length && !state.sessions.length && $('.hero .wave')) {
    const health = $('.system-line')
    if (health) {
      const staging = document.createElement('div')
      staging.innerHTML = home(state)
      health.replaceWith($('.system-line',staging))
    }
    return
  }
  render()
  if (query && $('#filter')) $('#filter').value=query
  filter()
}

function pop(title, body, accept, submit, danger=false) {
  if (uploading()) return
  if (sheet.open) sheet.close()
  sheet.innerHTML = `<form><div class="dialog-head"><h2 id="sheet-title">${esc(title)}</h2>${tool('close','关闭','close')}</div>
    <div class="dialog-body">${body}<div id="error" role="alert"></div></div>
    ${accept ? `<div class="form-actions">${action('close','取消')}<button type="submit" class="btn ${danger?'danger':'primary'}">${esc(accept)}</button></div>` : ''}</form>`
  const form = $('form',sheet)
  form.onsubmit = async event => {
    event.preventDefault()
    if (!submit || form.ariaBusy==='true' || uploading()) return
    const button = $('button[type=submit]',form)
    button.disabled=true
    button.textContent='正在处理…'
    // 上传进度的实时状态位于表单内，避免父级 aria-busy 延迟读屏播报。
    if (!form.elements.file) form.ariaBusy='true'
    $('#error',form).textContent=''
    let meter, locked
    try {
      const data = new FormData(form)
      if (data.has('file')) {
        const file = data.get('file')
        if (!file.size) throw new Error('请选择非空文件')
        meter = uploadMeter(form,file)
        locked = Array.from(form.elements).filter(control=>!control.disabled)
        for (const control of locked) control.disabled=true
        window.addEventListener('beforeunload',warnOnExit)
      }
      const result = await submit(data,form,meter?.update)
      if (sheet.contains(form) && sheet.open) sheet.close()
      if (result) toast(result)
    } catch(error) { failure(error) }
    finally {
      if (meter) {
        window.removeEventListener('beforeunload',warnOnExit)
        meter.remove()
        for (const control of locked) control.disabled=false
      }
      button.disabled=false
      button.textContent=accept
      form.ariaBusy='false'
    }
  }
  sheet.showModal()
  $('input:not([type=checkbox]),select,textarea',form)?.focus()
}

function edit(id) {
  const a=state.anchors.find(r=>r.id==id) || {}
  pop(id?'编辑主播':'添加主播',`
    <label>主播名称<input name="name" required maxlength="64" placeholder="填写主播名称" value="${esc(a.name)}"></label>
    <label>抖音直播间地址<input name="room_url" type="url" placeholder="https://live.douyin.com/数字房间号" value="${esc(a.room_url)}"><small>仅导入本地录像时留空。</small></label>
    <div class="split"><label>团队<input name="team" maxlength="80" value="${esc(a.team)}" placeholder="选填"></label>
    <label>绑定手机 ID<input name="phone_id" maxlength="160" placeholder="选填" value="${esc(a.phone_id)}"></label></div>
    ${[['auto_monitor','监控开播'],['auto_record','开播自动录制'],['auto_transcribe','本地自动转写']].map(([k,t])=>`<label class="setting">${t}${toggle(k,t,a[k]??true)}</label>`).join('')}
    ${reviewNotice(state.settings)}
    ${id ? action('remove','删除主播','delete','text danger-text',id) : ''}`, id?'保存更改':'添加主播',async data=>{
      const fields=Object.fromEntries(data)
      for (const k of ['auto_monitor','auto_record','auto_transcribe']) fields[k]=data.has(k)
      if (!fields.room_url.trim()) fields.auto_monitor=fields.auto_record=false
      await api.update(id,fields)
      await reload()
      return id?'主播信息已更新':'已添加主播'
    })
}

function importVideo(next) {
  pop(next?.title || '导入本地录像',`<label>关联主播<select name="anchor_id">
    ${options([...state.anchors.map(a=>[a.id,a.name]),['','新建本地主播']],next ? '' : state.anchors[0]?.id)}</select></label>
    <label id="new-anchor" ${!next && state.anchors.length?'hidden':''}>主播名称<input name="name" maxlength="64" placeholder="填写名称" ${!next && state.anchors.length?'':'required'}></label>
    <label>视频文件<input name="file" type="file" required accept="video/*,.ts,.mkv,.flv,.mov,.mp4,.webm,.m4v"></label>
    ${reviewNotice(state.settings)}`,'导入录像',async (data,form,progress)=>{
      if (!data.get('anchor_id')) {
        const name=String(data.get('name')).trim()
        if (!name) throw new Error('请填写主播名称')
        const result = await api.update(null,{name,room_url:'',auto_monitor:false,auto_record:false,auto_transcribe:true})
        const created=result.id
        if (!created) throw new Error('未能关联新主播，请重新选择')
        form.elements.name.required=false
        data.set('anchor_id',created)
        form.elements.anchor_id.add(new Option(name,created,true,true))
        $('#new-anchor').hidden=true
        await reload(false)
      }
      data.delete('name')
      const result=await api.importVideo(data,progress)
      try { await reload(false) }
      catch { return '录像已导入，列表刷新失败，请刷新看台' }
      navigate(result.session_id ? (next?.path(result.session_id) || 'review/'+result.session_id) : 'sessions')
      return '录像已导入'
    })
}

function filter() {
  const area = sheet.open ? sheet : view
  const term = ($('#filter',area)?.value || '').trim().toLocaleLowerCase()
  const status = $('#status-filter',area)?.value
  const rows = [...area.querySelectorAll('[data-search]')]
  for(const row of rows) row.hidden = !row.dataset.search.toLocaleLowerCase().includes(term) || !!status && row.dataset.status!==status
  $('.no-results',area)?.remove()
  if(rows.length && rows.every(row=>row.hidden)) ($('.search-results',area)||area).insertAdjacentHTML('beforeend','<p class="no-results">未找到符合条件的结果</p>')
}

function quickSearch() {
  pop('搜索主播或场次',search('输入主播名称、团队或日期')+`<div class="search-results">${
    state.anchors.map(a=>`<button class="btn" data-do="edit" data-value="${a.id}" type="button" data-search="${esc(a.name+' '+a.team)}">${icon('anchors')} ${esc(a.name)}<small>${esc(a.team)}</small></button>`).join('') +
    state.sessions.map(r=>`<a class="btn" href="#review/${r.id}" data-search="${esc(lookup(state,r.anchor_id)+' '+date(r.started_at))}">${icon('video')} ${esc(lookup(state,r.anchor_id))}<small>${date(r.started_at)}</small></a>`).join('')
  }${!state.anchors.length&&!state.sessions.length ? empty('还没有主播或场次',action('edit','添加主播','plus')) : ''}</div>`)
}

function confirmAction(id, remove) {
  const name=lookup(state,id)
  pop(remove?'删除主播':'结束录制',`<p>${remove ? `确定删除主播「${esc(name)}」？` : `将结束「${esc(name)}」的当前录制，并关闭该主播的自动录制。`}</p>`,
    remove?'删除主播':'停止录制',async()=>{
      await (remove ? api.remove(id) : api.stop(id))
      await reload()
      return remove?'已删除主播':'已发送停止录制请求'
    },true)
}

document.addEventListener('click',async event=>{
  if (uploading() && event.target.closest('dialog a, dialog button')) return event.preventDefault()
  if (event.target.closest('dialog a[href^="#"]')) sheet.close()
  const button = event.target.closest('[data-do]')
  if (!button) return
  const {do:key,value}=button.dataset
  try {
    switch(key) {
      case 'close': return sheet.close()
      case 'edit': return edit(value)
      case 'customize': return dimensionEditor({state,pop,reload})
      case 'remove': return confirmAction(value,true)
      case 'stop': return confirmAction(value,false)
      case 'import': return importVideo()
      case 'rail': return document.body.classList.toggle('collapsed')
      case 'reload': return await reload()
      case 'search': return quickSearch()
      case 'monitor':
        button.disabled=true
        await api.monitor(!state.monitoring)
        await reload(false)
        return
    }
  } catch(error) { failure(error) }
  finally { if (key==='monitor') button.disabled=false }
})

document.addEventListener('input', event=>{
  if (event.target.id==='filter') filter()
})
document.addEventListener('change', async event=>{
  const el=event.target
  if(el.id==='status-filter') filter()
  if(el.name==='anchor_id' && $('#new-anchor')) {
    $('#new-anchor').hidden=!!el.value
    $('#new-anchor input').required=!el.value
  }
  const row=el.closest('.anchor-row')
  if(!row) return
  el.disabled=true
  try {
    await api.update(row.dataset.id,{[el.name]:el.checked})
    await reload(false)
  } catch(error) { el.checked=!el.checked; failure(error) }
  finally { el.disabled=false }
})

document.addEventListener('submit',async event=>{
  const form=event.target
  if (form.id!=='settings-form') return
  event.preventDefault()
  const data=new FormData(form)
  const fields={}
  for(const key of ['codex_enabled','images_enabled','full_review','deepseek_enabled']) fields[key]=data.has(key)
  if (data.has('deepseek_delete')) fields.deepseek_delete=true
  else if (data.get('deepseek_key')?.trim()) fields.deepseek_key=data.get('deepseek_key').trim()
  for(const key of ['poll_seconds','dycast_port','frame_interval']) fields[key]=Number(data.get(key))
  if(fields.dycast_port && fields.dycast_port<1024) return toast('Dycast 端口应为 1024 至 65535，填 0 关闭',true)
  const button=$('[type=submit]',form)
  button.disabled=true
  try {
    await api.settings(fields)
    form.elements.deepseek_key.value=''
    await reload()
    toast('设置已保存')
  } catch(error) { failure(error) }
  finally { button.disabled=false }
})

document.addEventListener('dimensions',event=>dimensionEditor({state,pop,reload},null,event.detail))
document.addEventListener('keydown',event=>{
  if ((event.metaKey||event.ctrlKey) && event.key.toLowerCase()==='k' && !sheet.open && state) {
    event.preventDefault()
    quickSearch()
  }
})
document.addEventListener('error',event=>{
  if(event.target.matches?.('img[data-preview]')) event.target.hidden=true
},true)
window.addEventListener('hashchange',()=>{
  if(sheet.open && !uploading()) sheet.close()
  render()
  view.scrollTo(0,0)
})
reload().catch(e=>pageError(e))
let refreshing=false
setInterval(async()=>{
  if (refreshing || document.hidden || sheet.open || document.querySelector('form[aria-busy=true]')) return
  refreshing=true
  try {
    await reload(false)
    for (const img of document.querySelectorAll('[data-preview]')) {
      if (img.complete) { img.hidden=false; img.src=api.preview(img.dataset.preview) }
    }
  } catch(error) { failure(error) }
  finally { refreshing=false }
},8000)
