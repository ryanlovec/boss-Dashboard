import {api} from './api.js'
import {$, clock, esc, lookup} from './ui.js'
import {supplement} from './review.js'
import * as ui from './training-views.js'

const route=(mid,sid,compare)=>`training/${mid||0}/${sid||0}/${compare?'compare':'teach'}`
const pageSize=100
let resume

export async function training(ctx,id,second,mode) {
  const {signal,view,navigate,toast,pop,failure}=ctx
  view.innerHTML='<div class="empty" role="status">正在读取本机训练样例…</div>'
  const catalog=await api.trainingCatalog(signal)
  if(signal.aborted) return
  let state=ctx.state
  const preferred=catalog.models.find(m=>id!=='source'||m.source_id===Number(second))
  const mid=id===undefined || id==='source' ? preferred?.id || 0 : Number(id)||0
  const compare=!!mid && mode==='compare'
  const initial=Number(second) || (id===undefined&&!compare&&!mid ? state.sessions.find(r=>r.has_transcript)?.id||0 : 0)
  const work=await api.training('open',{model_id:mid,session_id:initial,compare},signal)
  if(signal.aborted) return
  const {model,rows,report,session_id:sid}=work
  const current=()=>state.sessions.find(r=>r.id===sid)
  const entry=()=>model?.nodes.find(n=>n.id===editing)
  const chosen=()=>rows.filter(r=>selection.has(r.id))
  const common={session_id:sid,model_id:mid,revision:model?.revision||0}
  const tags=new Map()
  if (!compare) for (const n of model?.nodes||[]) if(!n.stale) for(const line of n.sample.lines) tags.set(line.id,n.purpose)
  let selection=new Set(), editing=0, fixing=false, filter='total', page=0, query='', manual=false
  let focus=report?.items[0]?.node_id, last=0, preview, timer, pending=false, version=0
  const item=()=>report?.items.find(r=>r.node_id===focus)
  const navigateTo=(m,s,c)=>navigate(route(m,s,c))
  const resultFor=kind=>report.items.find(r=>kind==='total'||(kind==='covered'?r.status==='matched':r.kinds.includes(kind)))
  const render=()=>{
    const container=$('.tr-body',view)
    if (!rows.length) {
      container.innerHTML=ui.blank(current(),compare,work.pending)
      return
    }
    if (report&&!fixing) {
      container.innerHTML=ui.comparison(model,report,sid,focus,filter)
      return
    }
    const active=entry()
    const content=fixing?ui.correction(model,active):ui.editor(catalog,model,active,lookup(state,current()?.anchor_id)+' · 话术模型')
    container.innerHTML=(fixing?'':ui.ribbon(model,editing))+`<div class="tr-grid">${ui.transcript(current(),rows.length)}${content}</div>`
    list()
    if(active) {
      const first=$('.tr-line:has(:checked)',view)
      first?.scrollIntoView({block:'nearest'})
      const video=$('video',view)
      if(video && selection.size) video.currentTime=chosen()[0].time
      if(!fixing) preset(active)
    }
    refreshSelection()
  }
  function list() {
    const matches=query?rows.filter(r=>r.quote.toLowerCase().includes(query)):rows
    const pages=Math.ceil(matches.length/pageSize)
    page=Math.min(page,Math.max(pages-1,0))
    const lines=$('.tr-lines',view)
    lines.innerHTML=ui.lineViews(matches.slice(page*pageSize,(page+1)*pageSize),selection,tags)
    lines.scrollTop=0
    $('.tr-pager',view).innerHTML=pages>1?`<button data-lab="prev" ${page?'':'disabled'}>上一页</button>
      <span>${page+1} / ${pages}</span><button data-lab="next" ${page+1<pages?'':'disabled'}>下一页</button>`:''
  }
  function edit(node, correction=false) {
    editing=node?.id || 0
    fixing=correction
    manual=!!node
    const lines=fixing ? item().match?.lines : (node?.stale?[]:node?.sample.lines)
    selection=new Set(lines?.map(l=>l.id))
    page=Math.floor(((lines?.[0]?.id||1)-1)/pageSize)
    query=''
    last=0
    ++version
    clearTimeout(timer)
    render()
    if(node?.stale && !fixing) toast('标杆字幕已更新，请重新勾选原话再保存。',true)
  }
  function preset(value) {
    const form=$('.tr-editor',view)
    const choice=$('[data-picker=purpose]',form)
    const custom=form.elements.purpose
    const known=catalog.presets.find(p=>p.purpose===value?.purpose)
    choice.value=known?.purpose||''
    custom.hidden=!!known
    custom.required=!known
    custom.value=known?'':value?.purpose||''
    if (value) {
      form.elements.goal.value=value.goal
      form.elements.metric.value=value.metric
    }
  }
  function showResult() {
    const form=$('.tr-editor',view)
    if(form) $('.tr-result',form).innerHTML=ui.evidence(preview,form.elements.metric.value)
  }
  function refreshSelection() {
    const active=chosen()
    const currentVersion=++version
    clearTimeout(timer)
    preview=null
    for(const box of view.querySelectorAll('[data-line]')) box.checked=selection.has(Number(box.dataset.line))
    $('[data-count]',view).textContent=active.length?`已选 ${active.length} 句 · ${clock(active[0].time)} – ${clock(active.at(-1).end)}`:'未选原话'
    $('[data-lab=range]',view).disabled=selection.size<2
    $('[data-lab=clear]',view).disabled=!selection.size
    if (fixing) {
      $('[data-lab=learn]',view).disabled=!selection.size
      return
    }
    const form=$('.tr-editor',view)
    $('button[type=submit]',form).disabled=true
    if(!selection.size) return showResult()
    $('.tr-result',form).textContent='正在对齐原话与声画…'
    timer=setTimeout(async()=>{
      try {
        const value=await api.training('preview',{session_id:sid,lines:active},signal)
        if(signal.aborted||version!==currentVersion) return
        preview=value
        if(!manual) preset(value.suggestion)
        showResult()
        $('button[type=submit]',form).disabled=false
      } catch(error) {
        if(!signal.aborted&&version===currentVersion) $('.tr-result',form).textContent=error.message
      }
    },100)
  }
  function replay(button) {
    const source=Number(button.dataset.replay)
    if(!state.sessions.find(r=>r.id===source)?.has_video) return toast('原始录像不可用，仍可查看对应原话。',true)
    const start=Number(button.dataset.at), end=Number(button.dataset.end)
    pop('片段回看 · '+clock(start),`<video class="tr-replay" controls playsinline preload="auto" src="${api.video(source)}"></video>`)
    const video=$('.tr-replay')
    video.currentTime=start
    let watching=true
    video.ontimeupdate=()=>{
      if (watching && end>start && video.currentTime>=end) { video.pause(); watching=false }
    }
    video.play().catch(()=>{})
    $('#sheet').addEventListener('close',()=>{ video.pause(); video.removeAttribute('src'); video.load() },{once:true})
  }
  async function write(action,body) {
    if(pending) return
    pending=true
    try {
      const result=await api.training(action,{...common,...body},signal)
      if(signal.aborted) return
      if(action==='correct') {
        const next=await api.training('open',{model_id:mid,session_id:sid,compare:true},signal)
        if(signal.aborted) return
        if(!next.report) return navigateTo(mid,sid,true)
        Object.assign(report,next.report)
        Object.assign(model,next.model)
        common.revision=model.revision
        fixing=false
        filter='total'
        render()
        toast(body.mode==='learn'?'已学习新说法':body.mode==='missing'?'已确认本场遗漏':'已撤回纠正')
      } else {
        if (action==='save') resume={mid:result.model_id,sid,after:body.lines.at(-1).id}
        navigateTo(result.model_id,sid,false)
        toast(action==='save'?'训练已保存，可继续标注或对标':'已删除，原始录像已保留')
      }
    } finally { pending=false }
  }
  function remove(whole) {
    const label=whole?'模型':'节点'
    pop('删除'+label,`<p>删除「${esc(whole?model.name:entry().purpose)}」及其已学说法？保留所有原始录像。</p>`,
      '删除'+label,()=>write('remove',{whole,node_id:whole?0:editing}),true)
  }
  function click(event) {
    const target=event.target.closest('button')
    if(!target||pending) return
    const d=target.dataset
    if(d.replay) return replay(target)
    if(d.seek!==undefined) {
      const video=$('.tr-script video',view)
      if(!video) return toast('本场没有可回放的录像。',true)
      video.currentTime=Number(d.seek)
      video.play().catch(()=>toast('无法播放，请检查本机录像。',true))
      return
    }
    if(d.kind) { filter=d.kind; focus=resultFor(filter)?.node_id; return render() }
    if(d.focus) { focus=Number(d.focus); return render() }
    if(d.edit) return edit(model.nodes.find(n=>n.id===Number(d.edit)))
    switch(d.lab) {
      case 'new': return navigateTo(0,0,false)
      case 'teach': if(compare) navigateTo(mid,0,false); return
      case 'compare': if(!compare) navigateTo(mid,0,true); return
      case 'upload': return ctx.importVideo({title:compare?'导入新人录屏':'导入标杆录屏',path:s=>route(mid,s,compare)})
      case 'transcript': return supplement(ctx,sid,'transcript')
      case 'reset': return edit()
      case 'delete-model': return remove(true)
      case 'delete-node': return remove(false)
      case 'prev': --page; return list()
      case 'next': ++page; return list()
      case 'range':
        for(let i=Math.min(...selection),end=Math.max(...selection);i<=end;++i) selection.add(i)
        return refreshSelection()
      case 'clear': selection.clear(); last=0; return refreshSelection()
      case 'fix': return edit(model.nodes.find(n=>n.id===focus),true)
      case 'cancel': fixing=false; return render()
      case 'learn': case 'undo': case 'missing':
        return write('correct',{mode:d.lab==='undo'?'clear':d.lab,node_id:focus,lines:chosen()}).catch(failure)
    }
  }
  view.innerHTML=`<div class="tr-lab">${ui.bar(state,catalog,model,sid,compare)}<div class="tr-body"></div></div>`
  const target=resume?.mid===mid && resume.sid===sid && !compare && rows.length ? rows[Math.min(resume.after,rows.length-1)] : null
  resume=null
  if(target) page=Math.floor((target.id-1)/pageSize)
  render()
  if(target) {
    const box=$('.tr-lines',view)
    const row=$(`[data-row="${target.id}"]`,view)
    box.scrollTop=row.getBoundingClientRect().top-box.getBoundingClientRect().top-box.clientHeight*.33
    const video=$('.tr-script video',view)
    if(video) video.currentTime=target.time
  }
  view.addEventListener('click',event=>{
    const box=event.target
    if (box.dataset.line && event.shiftKey && last && box.checked) {
      const end=Number(box.dataset.line)
      for(let i=Math.min(last,end);i<=Math.max(last,end);++i) selection.add(i)
    }
    click(event)
  },{signal})
  view.addEventListener('input',event=>{
    const el=event.target
    if(el.matches('[data-filter]')) { query=el.value.trim().toLowerCase();page=0;list() }
    if(el.name==='goal'||el.name==='purpose'||el.name==='metric') manual=true
  },{signal})
  view.addEventListener('change',event=>{
    const el=event.target
    if(el.dataset.line) {
      const i=Number(el.dataset.line)
      if(el.checked) selection.add(i); else selection.delete(i)
      last=i
      const video=$('.tr-script video',view)
      if(el.checked && video?.paused) video.currentTime=rows[i-1].time
      refreshSelection()
    }
    if(el.name==='metric') showResult()
    switch(el.dataset.picker) {
      case 'model': return navigateTo(Number(el.value),0,compare&&!!Number(el.value))
      case 'session': return navigateTo(mid,Number(el.value),compare)
      case 'purpose':
        manual=true
        preset(catalog.presets.find(p=>p.purpose===el.value))
        showResult()
    }
  },{signal})
  view.addEventListener('submit',async event=>{
    const form=event.target
    if(!form.matches('.tr-editor')) return
    event.preventDefault()
    if(!preview||pending) return
    const value=Object.fromEntries(new FormData(form))
    value.purpose=$('[data-picker=purpose]',form).value||value.purpose
    form.ariaBusy='true'
    try { await write('save',{...value,lines:chosen(),node_id:editing}) }
    catch(error) { if(!signal.aborted) failure(error) }
    finally { form.ariaBusy='false' }
  },{signal})
  ctx.update=next=>{
    ctx.state=state=next
    if(!work.pending) return
    const s=current()
    if(!s||!['queued','recording','processing'].includes(s.status)) return navigate(location.hash.slice(1))
    $('.tr-body',view).innerHTML=ui.blank(s,compare,true)
  }
  signal.addEventListener('abort',()=>{clearTimeout(timer);$('video',view)?.pause()},{once:true})
}
