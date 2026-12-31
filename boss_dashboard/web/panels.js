import {api} from './api.js'
import {action, icon, esc, number, clock, empty, lookup, options, avatar, $, asText, metrics, stat, codexReady, codexAccess} from './ui.js'
import {heading, search} from './views.js'
import {radar} from './radar.js'
import {weeklyReport} from './commerce.js'

// 同一次看台会话中切换页面，仍能取回耗时较长的回答。
const assistant={question:'',answer:'',waiting:false}

function setupAsk(ctx) {
  const form=$('.ask form'), input=form.elements.question, button=$('button',form)
  input.value=assistant.question
  function refresh() {
    const {health,sessions}=ctx.state
    const ready=codexReady(health)
    const available=sessions.slice(0,50).some(row=>row.has_report)
    $('.ask .subtle').innerHTML=!ready ? `<a class="inline-link" href="#settings">${codexAccess(health)}，查看设置 →</a>`
      : !available ? '<a class="inline-link" href="#review">近期暂无可供问答的报告，前往复盘 →</a>'
      : '提问使用当前账号的 Codex 额度。看台从最近 50 场中选取最新的至多 6 份报告，发送你的问题、主播名称和报告摘录，可能包含统计、原话和评分。问答范围不受上方筛选影响。'
    form.hidden=(!ready || !available) && !assistant.waiting
    input.readOnly=button.disabled=assistant.waiting
    button.textContent=assistant.waiting ? '分析中…' : '发送'
    $('.ask output').textContent=assistant.waiting ? 'Codex 正在查阅近期报告，可以稍后回到团队对比查看回答。' : assistant.answer
  }
  input.oninput=()=>{assistant.question=input.value}
  form.onsubmit=async event=>{
    event.preventDefault()
    if (assistant.waiting || form.hidden) return
    assistant.question=input.value.trim()
    if (!assistant.question) { input.value=''; input.reportValidity(); return }
    assistant.waiting=true
    refresh()
    try { assistant.answer=(await api.ask(assistant.question)).answer }
    catch(error) { assistant.answer=error.message }
    finally {
      assistant.waiting=false
      document.dispatchEvent(new Event('codex-answer'))
    }
  }
  document.addEventListener('codex-answer',refresh,{signal:ctx.signal})
  refresh()
  return refresh
}

export async function team(ctx,library,days) {
  const {view,signal,navigate}=ctx
  const name=library?'话术库':'团队对比'
  view.innerHTML=heading(name)+empty('正在读取复盘记录…','','clock')
  let data=await api.team(days), refresh, refreshAsk
  if(signal.aborted) return
  const period=`<select id="period" aria-label="统计周期">${options([7,30,90,365].map(n=>[n,'最近 '+n+' 天']),days)}</select>`
  if(library) {
    view.innerHTML=heading(name,period)+`<div class="toolbar">${search('搜索话术或主播')}<select id="status-filter" aria-label="话术类别"></select></div><div id="quotes"></div>`
    refresh=()=>{
      const items=data.findings.filter(f=>f.quote?.trim())
      const categories=[...new Set(items.map(f=>f.category).filter(Boolean))]
      const category=$('#status-filter',view)
      category.innerHTML=options([['','全部类别'],...categories.map(c=>[c,c])],category.value)
      const findings=items.map(f=>`<article class="surface pad finding" data-status="${esc(f.category)}" data-search="${esc(f.quote+' '+lookup(ctx.state,f.anchor_id))}">
        <div class="identity">${avatar(lookup(ctx.state,f.anchor_id))}<b>${esc(lookup(ctx.state,f.anchor_id))}</b><small>${esc(f.category)}</small></div>
        <blockquote>${esc(f.quote)}</blockquote>
        <p>${esc(f.observation)}</p><small>${esc(asText(f.evidence))}</small>
        ${f.suggestion ? `<p class="advice">${esc(f.suggestion)}</p>`:''}
        <a href="#review/${Number(f.session_id)}/${Number(f.time)}" class="btn text">${icon('play',15)}${clock(f.time)}　回到原片</a>
      </article>`).join('')
      $('#quotes').innerHTML=items.length ? `<div class="library">${findings}</div>` : empty('在所选时间内，尚无带原话的复盘发现。','<a class="btn" href="#review">前往复盘</a>','library')
      $('#filter',view).dispatchEvent(new Event('input',{bubbles:true}))
    }
  } else {
    const keys=['sessions','duration','peak_online','avg_online','entered','comments','follows','clicks','orders','gmv']
    const groups=[...new Set(data.anchors.map(a=>a.team).filter(Boolean))]
    view.innerHTML=heading(name,period+action('customize','自定义指标','settings'))+`
      <div class="toolbar"><select id="group" aria-label="团队">${options([['','全部团队'],...groups.map(g=>[g,g])])}</select>
        <select id="sort-by" aria-label="排序">${options(keys.map(k=>[k,'按'+(metrics[k]||'场次')+'降序']))}</select>
      </div><div id="ranking"></div>
      <div id="weekly"></div>
      <section class="surface pad ask"><h2>问 Codex</h2><p class="subtle"></p>
        <form><input placeholder="最近哪些开场话术值得复用？" name="question" required maxlength="2000" aria-label="向 Codex 提问"><button class="btn primary">发送</button></form>
        <output aria-live="polite"></output></section>`
    let selected
    function rank() {
      const g=$('#group').value, sort=$('#sort-by').value
      const rows=data.anchors.filter(a=>!g||a.team===g).sort((a,b)=>(b[sort]??-1)-(a[sort]??-1))
      if(!rows.length) {
        $('#ranking').innerHTML=empty('暂无可比较的主播',action('edit','添加主播','plus'),'team')
        return
      }
      $('#ranking').innerHTML=`<div class="surface list-wrap"><table>
        <thead><tr><th>主播</th>${keys.map(k=>`<th>${metrics[k]||'场次'}</th>`).join('')}</tr></thead>
        <tbody>${rows.map((a,i)=>`<tr data-row="${i}"><td><button><span class="identity">${avatar(a.name)}${esc(a.name)}</span></button></td>
          ${keys.map(k=>`<td class="${k===sort?'focus-col':''}">${stat(k,a[k])}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
        <div class="section"><h2 id="team-title"></h2><small>只汇总评分标准相同的场次</small></div>
        <div id="team-radar"></div>`
      function pick(i) {
        selected=rows[i].id
        $('#team-title').textContent=rows[i].name+' · 六维均分'
        $('#ranking tbody .selected')?.classList.remove('selected')
        $('[data-row="'+i+'"]').classList.add('selected')
        radar(ctx,$('#team-radar'),rows[i].radar,null)
      }
      $('#ranking tbody').onclick=e=>{
        const row=e.target.closest('[data-row]')
        if(row) pick(Number(row.dataset.row))
      }
      pick(Math.max(0,rows.findIndex(row=>row.id===selected)))
    }
    $('#group').onchange=$('#sort-by').onchange=rank
    refresh=()=>{
      rank()
      $('#weekly').innerHTML=weeklyReport(data.weekly)
    }
    refreshAsk=setupAsk(ctx)
  }
  refresh()
  $('#period').onchange=e=>navigate((library?'library':'team')+'/'+e.target.value)
  const reports=s=>JSON.stringify(s.sessions.filter(row=>row.has_report).map(row=>[row.id,row.report_updated]))
  ctx.update=async next=>{
    const changed=reports(next)!==reports(ctx.state)
    const accessChanged=next.health.codex!==ctx.state.health.codex || next.health.codex_login!==ctx.state.health.codex_login
    if (changed) data=await api.team(days)
    if (signal.aborted) return
    ctx.state=next
    if (changed || accessChanged) refreshAsk?.()
    if (changed) refresh()
  }
}

export async function phones(ctx) {
  const {view,state,signal,toast,failure}=ctx
  const head=heading('手机控制',action('reload','刷新设备','refresh'))
  view.innerHTML=head+empty('正在连接本机 iPhone 服务…','','phones')
  let data
  while(!signal.aborted) {
    try {
      data=await api.phones()
      if(signal.aborted) return
      if(data.devices.length) break
      const usb=data.usb_count>0 ? 'USB 已发现 '+data.usb_count+' 台，正在等待画面。' : ''
      view.innerHTML=head+empty(usb+data.message,'','phones')
    } catch(error) {
      if(signal.aborted) return
      view.innerHTML=head+empty(error.message,'','phones')
    }
    await new Promise(done=>setTimeout(done,3000))
  }
  if(signal.aborted) return
  view.innerHTML=head+`<div class="phone-grid">
    <aside class="surface devices">${data.devices.map((d,i)=>`<button data-device="${i}">${icon('phones')}
      <div><b>${esc(d.name)}</b><small>${esc(d.id)}</small>
      <small>${esc(state.anchors.filter(a=>a.phone_id===d.id).map(a=>a.name).join('、'))}</small></div><span class="status ${d.connected?'ready':''}">${d.connected?'已采集':'等待画面'}</span>
    </button>`).join('')}</aside><section id="phone" class="surface pad"></section></div>`
  let active=-1,refresh
  signal.addEventListener('abort',()=>clearTimeout(refresh))
  function select(i) {
    clearTimeout(refresh)
    active=i
    const d=data.devices[i]
    $('.devices .selected')?.classList.remove('selected')
    $('[data-device="'+i+'"]').classList.add('selected')
    const node=$('#phone')
    if(!d.connected) {
      node.innerHTML=empty(d.message,'','phones')
      async function checkDevice() {
        if(active!==i||signal.aborted) return
        try {
          const device=(await api.phones()).devices.find(row=>row.id===d.id)
          if(active!==i||signal.aborted) return
          if(device?.connected) {
            data.devices[i]=device
            const badge=$('[data-device="'+i+'"] .status')
            badge.classList.add('ready')
            badge.textContent='已采集'
            select(i)
            return
          }
          node.innerHTML=empty(device?.message||'等待原设备重新接入。','','phones')
        } catch(error) {
          if(active!==i||signal.aborted) return
          node.innerHTML=empty(error.message,'','phones')
        }
        refresh=setTimeout(checkDevice,2500)
      }
      refresh=setTimeout(checkDevice,2500)
      return
    }
    node.innerHTML=`<div class="section"><h2>${esc(d.name)}</h2>${action('home-screen','主屏幕','home')}</div>
      <div class="handset"><img alt="iPhone 当前屏幕" draggable="false" src="${esc(api.screen(d.id))}"></div>
      <small id="device-status">在画面上点击或拖动即可操作设备。</small>
      <form><input name="text" required placeholder="输入到手机当前文本框" aria-label="发送文字"><button class="btn primary">发送</button></form>`
    const img=$('img',node)
    let start, sending=false
    function refreshScreen() {
      if(active!==i||signal.aborted||!img.isConnected) return
      if (!document.hidden) img.src=api.screen(d.id)
      else refresh=setTimeout(refreshScreen,1800)
    }
    function frameReady(ok) {
      if(active!==i||signal.aborted||!img.isConnected) return
      $('#device-status',node).textContent=ok ? (d.message||'在画面上点击或拖动即可操作设备。') : '等待画面恢复，正在重试…'
      clearTimeout(refresh)
      refresh=setTimeout(refreshScreen,ok?1400:2300)
    }
    img.onload=()=>frameReady(true)
    img.onerror=()=>frameReady(false)
    async function send(command) {
      if (sending||!img.naturalWidth) return false
      sending=true
      try {
        await api.control(d.id,command)
        if(active===i) refreshScreen()
        return true
      } catch(error) { failure(error);return false }
      finally {sending=false}
    }
    function coordinates(e) {
      const rect=img.getBoundingClientRect()
      const pixel=(x,n)=>Math.max(0,Math.min(n-1,Math.floor(x*n)))
      return {x:pixel((e.clientX-rect.left)/rect.width,d.width||img.naturalWidth),y:pixel((e.clientY-rect.top)/rect.height,d.height||img.naturalHeight)}
    }
    img.onpointerdown=e=>{
      if(!img.naturalWidth || e.button!==0 || !e.isPrimary) return
      img.setPointerCapture(e.pointerId)
      start={...coordinates(e),time:performance.now()}
    }
    img.onpointercancel=()=>start=null
    img.onpointerup=e=>{
      if(!start||!e.isPrimary) return
      const {x,y}=coordinates(e)
      if(Math.hypot(x-start.x,y-start.y)<12) send({action:'tap',x,y})
      else send({action:'swipe',x1:start.x,y1:start.y,x2:x,y2:y,duration_ms:Math.min(1500,Math.max(150,Math.round(performance.now()-start.time)))})
      start=null
    }
    $('[data-do=home-screen]',node).onclick=()=>send({action:'home'})
    $('form',node).onsubmit=async e=>{
      e.preventDefault()
      const input=e.target.elements.text
      if(await send({action:'type',text:input.value})) {input.value='';toast('已发送到设备')}
    }
  }
  $('.devices').onclick=e=>{
    const item=e.target.closest('[data-device]')
    if(item) select(Number(item.dataset.device))
  }
  if(data.devices.length===1) select(0)
  else $('#phone').innerHTML=empty('请选择要查看的手机。','','phones')
}
