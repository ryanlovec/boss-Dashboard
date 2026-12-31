import {api} from './api.js'
import {esc,clock,number,icon,$,options} from './ui.js'

const tabs=['原话对照','话术四榜','成长与榜样','下场训练','预筛用量']
const signed=v=>(v>0?'+':'')+number(v)
const blank=t=>`<p class="subtle coach-blank">${esc(t)}</p>`
const replay=t=>Number.isFinite(t)?`<button class="btn" data-replay="${t}">${icon('video',16)} 回看 ${clock(t)}</button>`:''
function pair(m) {
  const max=Math.max(m.before,m.after,1)
  const better=m.key==='left'?-m.delta:m.delta
  return `<div class="quote-pair"><span>${esc(m.name)}</span>
    <span class="pair-bars" aria-hidden="true"><i style="width:${100*m.before/max}%"></i><i style="width:${100*m.after/max}%"></i></span>
    <span>${number(m.before)} → <b>${number(m.after)}${esc(m.unit)}</b></span>
    <strong class="${better<0?'fall':better>0?'rise':''}">${signed(m.delta)}${m.unit==='%'?' 个百分点':''}</strong></div>`
}

function evidence(row,data) {
  if(!row) return blank('没有匹配的原话。')
  const audio=row.audio
  const voice=[['chars_per_minute',' 字/分'],['pause_before',' 秒句间隔'],['rms_dbfs',' dBFS 混音']]
    .filter(([k])=>Number.isFinite(audio[k])).map(([k,u])=>number(audio[k])+u)
  return `<div class="section"><b>${esc(row.label)} · 第 ${row.id} 句</b>${replay(row.time)}</div>
    <blockquote>${esc(row.quote)}</blockquote>
    <div class="observed"><b>动作</b> ${esc(row.actions.join('、')||(row.samples?'未发现明确动作':'本句无检测样本'))}
    ${voice.length?`<br><b>声音</b> ${voice.join(' · ')}`:''}
    ${row.during.length?`<br><b>同期</b> ${row.during.map(m=>esc(m.name)+' '+number(m.value)+esc(m.unit)).join(' · ')}`:''}</div>
    ${row.metrics.length ? `<div class="pair-key">前后各 ${data.span} 秒　<span>前</span> → <b>后</b>　·　变化</div>${row.metrics.map(pair).join('')}`:''}
    <p class="quote-caution">${row.caution?`<span>${esc(row.caution)}</span> · `:''}同期变化不归因到单句。</p>
    ${row.rewrite?`<p class="try-quote">试讲　${esc(row.rewrite)}</p>`:''}`
}

function ranks(data) {
  return `<div class="ranking-grid">${data.rankings.map(group=>`<div>
    <h3>${esc(group.name)} <small>${esc(group.metric)}</small></h3>
    ${group.items.map((item,i)=>{
      const row=data.rows[item.id-1]
      return `<button data-rank="${item.id}"><small>${i+1}</small><span>${esc(row.quote)}</span><b>+${number(item.delta)}${esc(item.unit)}</b></button>`
    }).join('')||blank('暂无可比较的正向变化')}</div>`).join('')}</div>
    <p class="quote-caution">按前后差值排序，每组数据只取一句。</p>`
}

function progress(data) {
  const trends=data.growth.filter(g=>g.points.length).map(g=>{
    const values=g.points
    const xy=values.map((p,i)=>[4+(i/Math.max(values.length-1,1))*142,40-p.score*.36])
    return `<div class="coach-trend"><div><b>${esc(g.name)}</b><small>${values.length} 场 · ${esc(values[0].date)} 至 ${esc(values.at(-1).date)}</small></div>
      <svg viewBox="0 0 150 44" role="img" aria-label="${esc(g.name)}逐场得分 ${values.map(p=>p.score).join('、')}">
      <path d="M4 40H146 M4 22H146 M4 4H146" stroke="var(--line)"/>
      <polyline points="${xy.map(v=>v.join(',')).join(' ')}" stroke="currentColor" fill="none" stroke-width="2"/>
      ${xy.map(([x,y],i)=>`<circle fill="currentColor" cx="${x}" cy="${y}" r="2.6"><title>${esc(values[i].date)} · ${values[i].score} 分</title></circle>`).join('')}</svg>
      <b>${values.at(-1).score} 分<small>${g.delta==null?'首场':'较首场 '+signed(g.delta)}</small></b></div>`
  }).join('')
  return `<div class="coach-split"><div><h3>同标准成绩 · 最近 30 场</h3>${trends||blank('尚无有效评分')}
      ${data.recurring.map(r=>`<p><b>${esc(r.name)}</b>　${esc(r.text)}</p>`).join('')}</div>
    <div><h3>团队示范</h3>
    ${data.benchmarks.map(b=>`<article><b>${esc(b.anchor)} · ${esc(b.name)} ${b.score} 分</b>　<small>本场 ${b.mine} 分</small>
       <blockquote>${esc(b.quote)}</blockquote><p>${esc(b.practice)}</p>
       <a class="inline-link" href="#review/${Number(b.sid)}/${Number(b.time)}">去看原片 · ${clock(b.time)} ↗</a></article>`).join('')||blank('暂无同标准的更高分片段')}</div></div>`
}

function training(data) {
  return data.training.map((t,i)=>`<article class="coach-drill"><div class="section">
    <h3>0${i+1}　${esc(t.title)}</h3>${replay(t.time)}</div>
    <p>${esc(t.reason)}</p>${t.quote?`<p class="subtle">原话　${esc(t.quote)}</p>`:''}
    <p><b>练习</b>　${esc(t.exercise)}</p><blockquote>试讲　${esc(t.rewrite)}</blockquote>
    <p><b>下场验证</b>　${esc(t.goal)}</p></article>`).join('') || blank('有原话或改进建议后生成训练计划。')
}

function usage({cache:c}) {
  if(!c.engine) return blank('本场未启用 DeepSeek 预筛，或没有预筛用量记录。')
  return `<h3>${esc(c.engine)} · 处理 ${number(c.covered)} 字</h3>
    <p>本机复用 ${number(c.local_batches)} 批，发起 ${number(c.requests)} 次请求。</p>
    <p>服务端 KV 命中 ${number(c.hit_tokens)} tokens，未命中 ${number(c.miss_tokens)} tokens。</p>
    ${c.hit_rate==null?blank('本轮没有服务端命中率数据。'):`<label class="kv-meter"><progress max="100" value="${c.hit_rate}"></progress> ${number(c.hit_rate)}% 命中</label>`}
    <p class="quote-caution">本地复用与服务端命中分开计算。</p>`
}

// 按原话顺序分格。长场次合并相邻格，亮格只表示有可对照的样本。
function quoteTrack(rows) {
  if (rows.length<2) return ''
  const size=Math.min(rows.length,300)
  const paired=Array(size).fill(false)
  rows.forEach((r,i)=>{if(r.metrics.length) paired[Math.round(i*(size-1)/(rows.length-1))]=true})
  return `<div class="quote-track">
    <svg viewBox="0 0 1000 32" preserveAspectRatio="none" aria-hidden="true">
      ${paired.map((hasPair,i)=>`<path d="M${(i*1000/(size-1)).toFixed(1)} ${hasPair?3:10}v${hasPair?26:12}" stroke="${hasPair?'var(--accent)':'var(--stroke)'}" stroke-width="${Math.min(6,640/size)}"/>`).join('')}
    </svg>
    <input type="range" min="0" max="${rows.length-1}" step="1" aria-label="逐句定位">
  </div>`
}

export function coaching(root,id,ctx,seek) {
  let tab=0,span=60,query='',selected=1,data,revision=0,filtered=[]
  root.innerHTML=`<div class="section"><h2>逐句复盘</h2>
    <select aria-label="逐句对照时间">${options([30,60,120].map(v=>[v,'前后各 '+v+' 秒']),String(span))}</select></div>
    <div class="coach-tabs">${tabs.map((t,i)=>`<button data-coach="${i}">${t}</button>`).join('')}</div>
    <div class="coach-content"></div>`
  const body=$('.coach-content',root)
  function choose(index,scroll=true) {
    const row=filtered[index]
    selected=row?.id||0
    const list=$('.coach-lines',body)
    $('[aria-pressed=true]',list)?.setAttribute('aria-pressed','false')
    const chosen=list.children[index]
    if(chosen) {
      chosen.setAttribute('aria-pressed','true')
      if(scroll) list.scrollTop=chosen.offsetTop-list.clientHeight/3
    }
    const track=$('.quote-track input',body)
    if(track) {
      track.value=index
      track.setAttribute('aria-valuetext',`第 ${row.id} 句，${clock(row.time)}`)
    }
    $('.coach-contrast',body).innerHTML=evidence(row,data)
  }
  function lines() {
    filtered=data.rows.filter(r=>!query||[r.quote,r.label,...r.actions].some(v=>v.toLowerCase().includes(query.toLowerCase())))
    $('.quote-position',body).innerHTML=quoteTrack(filtered)
    const track=$('.quote-track input',body)
    if(track) track.oninput=()=>choose(track.valueAsNumber)
    const list=$('.coach-lines',body)
    list.innerHTML=filtered.map((r,i)=>`<button data-quote="${r.id}" data-index="${i}" aria-pressed="false"><time>${clock(r.time)}</time>
      <span>${esc(r.quote)}</span><small>${esc(r.actions[0]||r.label)}</small></button>`).join('')
    choose(Math.max(0,filtered.findIndex(r=>r.id===selected)))
  }
  function render(){
    for(const btn of root.querySelectorAll('[data-coach]')) btn.setAttribute('aria-pressed',String(+btn.dataset.coach===tab))
    if(!data) return
    if(tab) {
      body.innerHTML=[null,ranks,progress,training,usage][tab](data)
      return
    }
    const m=data.motion
    body.innerHTML=`<div class="coach-motion">
      <div><b>${data.rows.length} 句</b><span>${data.rows.filter(r=>r.metrics.length).length} 句有前后对照</span></div>
      ${m.sample_count?`<details><summary>${esc(m.source)} · ${number(m.sample_count)} 帧</summary>
        ${m.summary.map(s=>esc(s.name)+' '+s.count+' 段 / '+number(s.seconds)+' 秒').join('　')}
        <p>${esc(m.message)}</p></details>`:`<span>${esc(m.message)}</span>`}</div>
      ${data.rows.length?`<div class="coach-split"><div><input type="search" aria-label="搜索原话或动作" placeholder="搜索原话、动作或类型" value="${esc(query)}">
       <div class="quote-position"></div>
       <div class="coach-lines"></div></div><div class="coach-contrast"></div></div>`:blank('请先转写或导入本场字幕。')}`
    if(!data.rows.length) return
    $('input[type=search]',body).oninput=e=>{query=e.target.value;lines()}
    lines()
  }
  async function refresh(){
    const pending=++revision
    body.innerHTML=blank('正在对齐原话与数据…')
    data=null
    try {
      const result=await api.coaching(id,span)
      if(ctx.signal.aborted||pending!==revision) return
      data=result
      render()
    } catch(e) {
      if(!ctx.signal.aborted && pending===revision) body.innerHTML=blank(e.message)+'<button class="btn" data-retry-coach>重试</button>'
    }
  }
  root.onclick=e=>{
    const b=e.target.closest('button')
    if(!b) return
    if(b.hasAttribute('data-retry-coach')) return refresh()
    if(b.dataset.coach!=null) {tab=+b.dataset.coach;render()}
    if(b.dataset.rank) {tab=0;selected=+b.dataset.rank;query='';render()}
    if(b.dataset.quote) choose(+b.dataset.index,false)
    if(b.dataset.replay!=null) seek(Number(b.dataset.replay))
  }
  $('select',root).onchange=e=>{span=+e.target.value;refresh()}
  refresh()
  return {refresh}
}

// 动画只标识当前处理状态，分段数来自实际已完成的工作，不推算总百分比。
export function processing(root,info) {
  if(!root) return
  if(!info) {root.replaceChildren();return}
  if(!root.firstElementChild) root.innerHTML=`<div class="analysis-live">
    <svg viewBox="0 0 128 128" aria-hidden="true" stroke="currentColor" fill="none">
      <circle cx="64" cy="64" r="57" opacity=".17"/><circle class="rotor" cx="64" cy="64" r="52" stroke-width="3" stroke-dasharray="1 6" opacity=".6"/>
      <circle class="sweep" cx="64" cy="64" r="47" stroke-width="2" stroke-dasharray="45 15 6 160" opacity=".7"/>
      <path id="outline-hex" d="M64 29L94 46V82L64 99L34 82V46Z" stroke-width="1.2" opacity=".38"/>
      <path class="scan-stroke" d="M64 29L94 46V82L64 99L34 82V46Z" stroke-width="2.1" pathLength="196"/>
      <g class="wave" stroke-width="2.6" stroke-linecap="round">${[4,9,7,17,12,20,6,14,10,5,8].map((v,i)=>
        `<line x1="${44+i*4}" x2="${44+i*4}" y1="${64-v}" y2="${64+v}" style="animation-delay:-${i*.31}s"/>`).join('')}</g>
    </svg><div role="status"><h3></h3><p></p><div class="batch-meter" aria-hidden="true"><i></i></div><ol></ol></div></div>`
  const panel=root.firstElementChild
  panel.dataset.active=String(info.active)
  $('h3',panel).textContent=(info.active?'正在分析 · ':'等待处理 · ')+info.label
  const showProgress=info.total>0 && Number.isFinite(info.done)
  const meter=$('.batch-meter',panel)
  meter.hidden=!showProgress
  if(showProgress) meter.style.setProperty('--done',info.done/info.total)
  $('p',panel).textContent=showProgress?'已完成 '+info.done+' / '+info.total:info.detail
  if(panel.dataset.step!==String(info.index)) {
    panel.dataset.step=info.index
    $('ol',panel).innerHTML=info.steps.map((step,i)=>`<li class="${i===info.index-1?'now':i<info.index-1?'past':''}">${esc(step)}</li>`).join('')
  }
}
