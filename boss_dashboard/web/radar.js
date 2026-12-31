import {api} from './api.js'
import {action, clock, date, esc, icon, number, $, asText, sessionBusy, sharedMaterials} from './ui.js'

const axes = [0,1,2,3,4,5]
const point = (i, r) => [240 + r*Math.sin(i*Math.PI/3),180 - r*Math.cos(i*Math.PI/3)]
const hex = r => axes.map(i => point(i,r).join(',')).join(' ')
const measured = d => Number.isFinite(d?.score)
const length = d => 1.16*d.score
const short = s => Array.from(String(s || '')).length > 6 ? Array.from(s).slice(0,5).join('')+'…' : s
const rank = (dims, d) => {
  const scores=dims.filter(measured).map(k=>k.score)
  if (!measured(d)) return '待评'
  if (Math.max(...scores) === Math.min(...scores)) return '已评'
  if (Math.max(...scores) === d.score) return '相对优势'
  if (Math.min(...scores) === d.score) return '提升重点'
  return '已评'
}

function difference(now, previous) {
  if (!measured(now)||!measured(previous)) return ''
  const delta=now.score-previous.score
  return (delta>0?'+':'')+number(delta)
}

function graph(dims, art = false, baseline = []) {
  const full = !art && dims.every(measured)
  const empty = art || !dims.some(measured)
  const names = axes.map(i => {
    const d=dims[i]
    const [x,y]=point(i,(i%3===0 ? 151 : 149))
    const align=i%3===0?'middle':i<3?'start':'end'
    const tag=rank(dims,d)
    const color=tag==='提升重点'?'var(--gold)':tag==='相对优势'?'var(--accent)':'var(--blue)'
    const delta=difference(d,baseline[i])
    const desc = art ? '设置'+d.name : d.name+' '+(measured(d)?number(d.score)+' 分':'待评')
    const [px,py]=point(i,measured(d)?length(d):116)
    return `<g class="axis" data-axis="${i}" role="button" tabindex="0" aria-label="${esc(desc)}">
      <title>${esc(desc)}</title><path d="M240 180 L${point(i,126)}" stroke="transparent" stroke-width="22"/>
      <rect fill="transparent" width="108" height="48" x="${x-(align==='middle'?54:align==='end'?108:0)}" y="${y-23}" rx="5"/>
      <text x="${x}" y="${empty?y+6:y-4}" text-anchor="${align}">${esc(short(d.name))}</text>
      ${empty?'':`<text x="${x}" y="${y+19}" text-anchor="${align}" class="value" fill="${measured(d)?color:'var(--dim)'}">${measured(d)?number(d.score):'待评'}${delta ? `<tspan dx="5" font-size="12" fill="${delta.startsWith('-')?'var(--gold)':'var(--accent-ink)'}">${delta}</tspan>`:''}</text>`}
      <circle class="axis-ring" cx="${px}" cy="${py}" r="10" fill="none" stroke="${color}"/>
      <circle cx="${px}" cy="${py}" r="${measured(d)?5:3}" fill="${measured(d)?color:'var(--surface)'}" stroke="${measured(d)?'var(--surface)':'var(--accent)'}" stroke-width="1.7"/>
    </g>`
  }).join('')
  const edge = axes.map(i=>{
    const current=dims[i], next=dims[(i+1)%6]
    if (!measured(current)) return ''
    if (!measured(next) && !measured(dims[(i+5)%6])) return `<path d="M240,180L${point(i,length(current))}" stroke="var(--accent)" stroke-width="2"/>`
    if (!measured(next)) return ''
    return `<path d="M${point(i,length(current))}L${point(i+1,length(next))}" stroke="var(--accent)" stroke-width="2"/>`
  }).join('')
  return `<svg class="radar ${art?'art':''}" viewBox="0 0 480 360" role="group" aria-label="六维能力图">
    <defs>
      <linearGradient id="metal" x1="10%" x2="93%" y1="30%" y2="80%">
        <stop stop-color="var(--accent-ink)"/><stop offset=".5" stop-color="var(--accent)"/><stop offset="1" stop-color="var(--blue)"/>
      </linearGradient>
      <radialGradient id="fill"><stop stop-color="var(--blue)" stop-opacity=".06"/><stop offset="1" stop-color="var(--accent)" stop-opacity=".42"/></radialGradient>
      <linearGradient id="beam" x2="0" y2="1"><stop stop-color="var(--axis-color)" stop-opacity=".28"/><stop offset="1" stop-color="var(--axis-color)" stop-opacity="0"/></linearGradient>
    </defs>
    <g fill="none" stroke="var(--muted)" stroke-opacity=".28">
      ${[1,2,3,4,5].map(n=>`<polygon points="${hex(n*23.2)}"/>`).join('')}
      ${axes.map(i=>`<path d="M240 180L${point(i,116)}"/>`).join('')}
      <circle cx="240" cy="180" r="124" pathLength="360" stroke-dasharray=".35 2.65" stroke-width="4"/>
    </g>
    ${art?'':`<g class="radar-beam">
      <path d="M240 180L178 73A124 124 0 0 1 302 73Z" fill="url(#beam)"/>
      <path d="M222 57A124 124 0 0 1 258 57" fill="none" stroke="var(--axis-color)" stroke-width="3" stroke-linecap="round"/>
    </g>`}
    <g fill="none" stroke="var(--muted)" opacity=".85" stroke-width="1.6" stroke-dasharray="4,4">
      ${baseline.map((d,i)=>{
        if(!measured(d))return ''
        const next=baseline[(i+1)%6]
        const [x,y]=point(i,length(d))
        return `<circle cx="${x}" cy="${y}" r="3" stroke-dasharray="none"/>${measured(next)?`<path d="M${x},${y}L${point(i+1,length(next))}"/>`:''}`
      }).join('')}
    </g>
    <g fill="none" stroke="url(#metal)" stroke-width="1.8">
      <polygon points="${hex(116)}" stroke-dasharray="36 80" stroke-dashoffset="18" stroke-opacity=".8"/>
    </g>
    ${empty ? `<g class="rotor">${Array.from({length:12},(_,i)=>`<polygon points="${hex(30+i*6.5)}" fill="none" stroke="url(#metal)" transform="rotate(${i*5} 240 180)" opacity="${.26+i/18}" stroke-width="1.4"/>`).join('')}</g>
        <circle class="radar-orbit" cx="240" cy="180" r="109" fill="none" stroke="url(#metal)" pathLength="360" stroke-dasharray="36 144" stroke-width="2.5"/>
        <path class="radar-core" d="M227 180H232L236 172L241 189L246 177L249 180H253" fill="none" stroke="var(--accent)" stroke-linecap="round" stroke-linejoin="round" stroke-width="2.6"/>` :
      full ? `<polygon points="${axes.map(i=>point(i,length(dims[i]))).join(' ')}" stroke="url(#metal)" stroke-width="2.2" fill="url(#fill)" class="score-shape"/>` : edge}
    ${names}
  </svg>`
}

export function drawWave(canvas, signal, settings) {
  if (settings.dimensions?.length !== 6) return
  const art=canvas.parentElement
  art.removeAttribute('aria-hidden')
  art.innerHTML=graph(settings.dimensions,true)
  function openAxis(e) {
    if(!e.target.closest('[data-axis]')) return
    document.dispatchEvent(new CustomEvent('dimensions',{detail:Number(e.target.closest('[data-axis]').dataset.axis)}))
  }
  art.addEventListener('click',openAxis,{signal})
  art.addEventListener('keydown',e=>{
    if(e.key==='Enter'||e.key===' ') {e.preventDefault();openAxis(e)}
  },{signal})
}

export function dimensionEditor(ctx, id, index=0) {
  const {state, pop, reload} = ctx
  const {dimensions:dims, commerce_dimensions:commerce, default_dimensions:defaults, custom_dimensions:custom}=state.settings
  const presets={commerce, defaults, custom:custom?.length===6 ? custom : dims}
  pop('自定义六维能力',`
    <div class="actions presets" role="group" aria-label="六维预设">
      ${commerce?.length===6 ? action('preset','电商六维',null,'small','commerce') : ''}
      ${action('preset','自定义',null,'small','custom')}
      ${defaults?.length===6 ? action('preset','恢复默认指标',null,'small','defaults') : ''}
    </div>
    <p class="subtle">保存后适用于所有主播的新复盘，历史报告不变。</p>
    <div class="dimensions">${dims.map((d,i)=>`<div>
      <span>0${i+1}</span>
      <input name="name${i}" required maxlength="16" aria-label="维度 ${i+1} 名称" value="${esc(d.name)}">
      <textarea name="description${i}" required maxlength="500" rows="2" aria-label="维度 ${i+1} 评估说明">${esc(d.description)}</textarea>
    </div>`).join('')}</div>
    ${id?'<label class="inline-check"><input type="checkbox" name="retry"> 保存后用 Codex 重新分析本场（使用 Codex 额度）</label>':''}`,'保存指标', async data=>{
      const dimensions=dims.map((_,i)=>({name:data.get('name'+i).trim(),description:data.get('description'+i).trim()}))
      if (dimensions.some(d=>!d.name||!d.description)) throw new Error('请填写每项指标的名称和评估说明')
      if (new Set(dimensions.map(d=>d.name)).size!==6) throw new Error('六项指标名称不能重复')
      await api.settings({dimensions})
      if (id && data.has('retry')) await api.retry(id)
      await reload()
      return data.has('retry')?'已保存指标并提交分析':'已保存六维指标'
    })
  const form=$('#sheet form')
  const choices=$('.presets',form)
  function mark(key) {
    for (const button of choices.children) button.setAttribute('aria-pressed',String(button.dataset.value===key))
  }
  const matches=rows=>rows?.every((d,i)=>d.name===dims[i].name && d.description===dims[i].description)
  mark(matches(commerce)?'commerce':matches(defaults)?'defaults':'custom')
  $('.dimensions',form).oninput=()=>{
    presets.custom=axes.map(i=>({name:form.elements['name'+i].value,description:form.elements['description'+i].value}))
    mark('custom')
  }
  choices.onclick=event=>{
    const key=event.target.closest('button')?.dataset.value
    if (!key) return
    presets[key].forEach((d,i)=>{
      form.elements['name'+i].value=d.name
      form.elements['description'+i].value=d.description
    })
    $('#error',form).textContent=''
    mark(key)
  }
  form.elements['name'+index].focus()
}

export function radar(ctx, node, rows, id, seek, previous, stage, skill) {
  const baseline = previous?.radar || []
  const dims=rows?.length===6 ? rows : (ctx.state.settings.dimensions||[]).map(d=>({...d,score:null}))
  if(dims.length!==6) { node.textContent='尚无六维指标配置'; return }
  const changed=rows?.length===6 && ctx.state.settings.dimensions?.some((d,i)=>d.name!==dims[i].name||d.description!==dims[i].description)
  const count=dims.filter(measured).length
  const scored=count===6 && skill?.rated===6 && Number.isFinite(skill.score)
  node.className='radar-panel surface'
  const pending=sessionBusy(stage)
  const remembered=id && node.dataset.selected
  const tags=dims.map(d=>rank(dims,d))
  const highlights=['提升重点','相对优势'].map(tag=>{
    const indices=axes.filter(i=>tags[i]===tag)
    if (!indices.length) return ''
    return `<div class="${tag==='提升重点'?'weak':'strong'}"><b>${tag}</b>
      ${indices.map(i=>`<button data-pick="${i}">${esc(dims[i].name)} <strong>${number(dims[i].score)}</strong></button>`).join('')}</div>`
  }).join('')
  node.innerHTML=`<section class="radar-plot">
      <div class="plot-heading">
        <div><h2>主播能力</h2>${skill?.name ? `<small>${esc(skill.name)} Skill · ${esc(skill.profile)}</small>` : ''}</div>
        ${scored ? `<strong class="skill-score">总分 <b>${number(skill.score)}</b> / 100</strong>` : `<span>${count} / 6 项已评</span>`}
      </div>
      ${graph(dims,false,baseline)}
      ${baseline.length ? `<a class="previous" href="#review/${Number(previous.session_id)}">同标准上场 · ${date(previous.started_at)} ${icon('right',13)}</a>` : ''}
    </section>
    <section class="radar-detail">
      ${highlights?`<div class="radar-picks">${highlights}</div>`:''}
      <div class="radar-focus" aria-live="polite"></div>
      <div class="actions">${action('dimensions','自定义指标','settings','small')}
        ${id&&!pending ? action('retry',stage==='pending_review'?'启动 Codex 复盘':'重新分析','refresh','small') : ''}</div>
      ${changed ? '<small>重新分析将替换历史指标。</small>' : ''}
      ${id&&!pending ? `<details class="review-usage"><summary>手动复盘使用 Codex 额度${ctx.state.settings.deepseek_enabled?'，DeepSeek 另计费':''} · 查看发送内容</summary><p>${sharedMaterials(ctx.state.settings)}。${ctx.state.settings.images_enabled?'':'关键帧仅保存在本机。'}</p></details>` : ''}
    </section>`
  const plot=$('.radar',node), detail=$('.radar-focus',node)
  let angle=0
  function select(i,manual=true) {
    const d=dims[i], delta=difference(d,baseline[i])
    if (manual) node.dataset.selected=i
    const color=tags[i]==='提升重点'?'var(--gold)':'var(--accent)'
    node.style.setProperty('--axis-color',color)
    // 复用原图，跨过首尾维度时沿最短方向旋转。
    angle+=((i*60-angle)%360+540)%360-180
    plot.style.setProperty('--angle',angle+'deg')
    for (const axis of node.querySelectorAll('[data-axis],[data-pick]')) {
      const active=Number(axis.dataset.axis??axis.dataset.pick)===i
      axis.classList.toggle('active',active)
      axis.setAttribute('aria-pressed',String(active))
    }
    const reason=asText(d.reason)
    const suggestion=asText(d.suggestion)
    const explanation=measured(d) ? [suggestion && reason,d.description].filter(Boolean).map(t=>`<p>${esc(t)}</p>`).join('') : ''
    detail.innerHTML=`<div class="axis-title"><h2>${esc(d.name)}</h2>
        ${measured(d)?`<b>${number(d.score)}</b>`:'<span class="trait">待评</span>'}
      </div>
      ${measured(d)?`<div class="gauge"><span class="bar"><i style="width:${Math.max(0,Math.min(d.score,100))}%"></i></span>
        ${delta?`<span>上场 ${number(baseline[i].score)}　${delta}</span>`:''}</div>`:''}
      ${suggestion?`<p class="advice">${icon('star',18)}${esc(suggestion)}</p>`:''}
      ${!measured(d)?`<p>${esc(d.description)}</p>`:''}
      ${!measured(d)&&id&&!pending&&stage!=='pending_review' ? `<p class="missing">${esc(reason||'材料不足，暂不评分。')}</p>` : ''}
      ${measured(d)&&!suggestion&&reason?`<p>${esc(reason)}</p>`:''}
      ${explanation?`<details><summary>评分依据</summary>${explanation}</details>`:''}
      ${Number.isFinite(d.time) && seek ? action('evidence','回看证据　'+clock(d.time),'play','primary',d.time) : ''}`
  }
  node.onclick=e=>{
    const axis=e.target.closest('[data-axis],[data-pick]')
    if(axis) select(Number(axis.dataset.axis??axis.dataset.pick))
    const btn=e.target.closest('[data-do]')
    if(btn?.dataset.do==='dimensions') dimensionEditor(ctx,pending ? null : id,Number($('.axis.active',plot).dataset.axis))
    if(btn?.dataset.do==='evidence') seek(Number(btn.dataset.value))
  }
  node.onkeydown=e=>{
    const axis=e.target.closest('[data-axis]')
    if(!axis || !['Enter',' ','ArrowRight','ArrowLeft'].includes(e.key)) return
    e.preventDefault()
    const i=(Number(axis.dataset.axis)+(e.key==='ArrowRight'?1:e.key==='ArrowLeft'?-1:0)+6)%6
    select(i)
    $('[data-axis="'+i+'"]',node).focus()
  }
  const focus = remembered!=null ? Number(remembered) : tags.indexOf('提升重点')
  select(Math.max(0,focus < 0 ? dims.findIndex(measured) : focus),false)
}
