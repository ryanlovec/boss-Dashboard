import {api} from './api.js'
import {action, clock, date, esc, icon, number, $, asText, sessionBusy, sharedMaterials} from './ui.js'

const axes = [0,1,2,3,4,5]
const point = (i, r) => [240 + r*Math.sin(i*Math.PI/3),180 - r*Math.cos(i*Math.PI/3)]
const hex = r => axes.map(i => point(i,r).join(',')).join(' ')
const measured = d => Number.isFinite(d?.score)
const length = d => 1.16*d.score
const short = s => Array.from(String(s || '')).length > 7 ? Array.from(s).slice(0,6).join('')+'…' : s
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

function graph(dims, selected, art = false, baseline = []) {
  const full = dims.every(measured)
  const sector = selected == null ? '' : `<polygon points="240,180 ${point(selected-.5,112)} ${point(selected,124)} ${point(selected+.5,112)}" fill="url(#beam)"/>`
  const names = axes.map(i => {
    const d=dims[i]
    const [x,y]=point(i,(i%3===0 ? 151 : 145))
    const align=i%3===0?'middle':i<3?'start':'end'
    const color=rank(dims,d)==='提升重点'?'var(--gold)':rank(dims,d)==='相对优势'?'var(--accent-ink)':'var(--blue)'
    const delta=difference(d,baseline[i])
    const desc = d.name+' '+(measured(d)?number(d.score)+' 分':'待评')
    return `<g class="axis ${i===selected?'active':''}" data-axis="${i}" role="button" tabindex="0" aria-label="${esc(desc)}" aria-pressed="${i===selected}">
      <title>${esc(desc)}</title><path d="M240 180 L${point(i,126)}" stroke="transparent" stroke-width="22"/>
      <rect fill="transparent" width="110" height="50" x="${x-(align==='middle'?55:align==='end'?110:0)}" y="${y-24}"/>
      <text x="${x}" y="${y-3}" text-anchor="${align}">${esc(short(d.name))}</text>
      <text x="${x}" y="${y+18}" text-anchor="${align}" class="value" fill="${measured(d)?color:'var(--dim)'}">${measured(d)?number(d.score):'待评'}${delta ? `<tspan dx="5" font-size="11" fill="${delta.startsWith('-')?'var(--gold)':'var(--accent-ink)'}">${delta}</tspan>`:''}</text>
      ${measured(d)?`<circle cx="${point(i,length(d))[0]}" cy="${point(i,length(d))[1]}" r="${i===selected?5:4}" fill="${color}" stroke="var(--surface)" stroke-width="2"/>`:''}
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
      <linearGradient id="fill" x2=".5" y2="1">
        <stop stop-color="var(--accent)" stop-opacity=".24"/><stop offset="1" stop-color="var(--blue)" stop-opacity=".08"/>
      </linearGradient>
      <radialGradient id="beam"><stop stop-color="var(--accent)" stop-opacity=".02"/><stop offset="1" stop-color="var(--accent)" stop-opacity=".15"/></radialGradient>
    </defs>
    <g fill="none" stroke="var(--muted)" stroke-opacity=".23">
      ${[1,2,3,4,5].map(n=>`<polygon points="${hex(n*23.2)}"/>`).join('')}
      ${axes.map(i=>`<path d="M240 180L${point(i,116)}"/>`).join('')}
      <polygon points="${hex(126)}" stroke-dasharray="1.5 5"/>
    </g>
    ${sector}
    <g fill="none" stroke="var(--muted)" opacity=".85" stroke-width="1.6" stroke-dasharray="4,4">
      ${baseline.map((d,i)=>{
        if(!measured(d))return ''
        const next=baseline[(i+1)%6]
        const [x,y]=point(i,length(d))
        return `<circle cx="${x}" cy="${y}" r="3" stroke-dasharray="none"/>${measured(next)?`<path d="M${x},${y}L${point(i+1,length(next))}"/>`:''}`
      }).join('')}
    </g>
    <g fill="none" stroke="url(#metal)" stroke-width="2">
      <polygon points="${hex(126)}" stroke-dasharray="48 78" stroke-dashoffset="24" stroke-opacity=".8"/>
    </g>
    ${art ? `<g class="rotor">${Array.from({length:13},(_,i)=>`<polygon points="${hex(31+i*6.5)}" fill="none" stroke="url(#metal)" transform="rotate(${i*5} 240 180)" opacity="${.25+i/21}" stroke-width="1.4"/>`).join('')}</g>
        <path d="M235 169l16 11-16 11Z" fill="var(--accent-ink)"/>` :
      full ? `<polygon points="${axes.map(i=>point(i,length(dims[i]))).join(' ')}" stroke="url(#metal)" stroke-width="2.2" fill="url(#fill)" class="score-shape"/>` : edge}
    ${names}
  </svg>`
}

export function drawWave(canvas, signal, settings) {
  if (settings.dimensions?.length !== 6) return
  const art=canvas.parentElement
  art.removeAttribute('aria-hidden')
  art.innerHTML=graph(settings.dimensions,null,true)
  function openAxis(e) {
    if(!e.target.closest('[data-axis]')) return
    document.dispatchEvent(new CustomEvent('dimensions',{detail:Number(e.target.closest('[data-axis]').dataset.axis)}))
  }
  art.addEventListener('click',openAxis,{signal})
  art.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' ')openAxis(e)},{signal})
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
    <p class="subtle">可直接编辑下方指标。保存后对所有主播的新复盘生效，历史报告保持原样。</p>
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
  const remembered=id && $('.axis.active',node)?.dataset.axis
  const reason=stage==='reviewing' ? 'Codex 正在根据本场材料评估这项能力。' :
    stage==='pending_review' ? '等待 Codex 复盘。可在下方查看本场已有材料。' :
    pending ? '本场材料正在准备中。' : !id && !rows?.length ? '有了场次报告后，这里会显示评分理由和改进建议。' : ''
  function select(i) {
    const d=dims[i], tag=rank(dims,d)
    node.innerHTML=`<section class="radar-plot">
      <div class="plot-heading">
        <div><h2>主播能力</h2>${skill?.name ? `<small>${esc(skill.name)} Skill · ${esc(skill.profile)}</small>` : ''}</div>
        ${scored ? `<strong class="skill-score">总分 ${number(skill.score)} / 100</strong>` : `<small>${count} / 6 项已评</small>`}
      </div>
      ${graph(dims,i,false,baseline)}
      ${baseline.length ? `<a class="previous" href="#review/${Number(previous.session_id)}">虚线为同标准上场 · ${date(previous.started_at)} ${icon('right',13)}</a>` : ''}
    </section>
    <section class="radar-detail">
      <div class="actions">${action('dimensions','自定义指标','settings','small')}
        ${id&&!pending ? action('retry',stage==='pending_review'?'启动 Codex 复盘':'重新分析','refresh','small') : ''}</div>
      <div class="axis-title"><span class="eyebrow">0${i+1} / 06</span><h2>${esc(d.name)}</h2>
        <span class="trait ${tag==='提升重点'?'weak':''}">${tag}</span>
      </div>
      <p class="subtle">${esc(d.description)}</p>
      <div class="gauge"><b>${measured(d)?number(d.score):'—'}</b><span> / 100</span>
        <span class="bar">${measured(d)?`<i style="width:${Math.max(0,Math.min(d.score,100))}%"></i>`:''}</span>
      </div>
      ${difference(d,baseline[i])?`<small>上场 ${number(baseline[i].score)} 分　·　本场变化 ${difference(d,baseline[i])} 分</small>`:''}
      <p>${esc((!measured(d) && reason) || asText(d.reason) || '当前材料不足，暂不评分。')}</p>
      ${d.suggestion ? `<p class="advice">${icon('star',16)}${esc(asText(d.suggestion))}</p>` : ''}
      ${Number.isFinite(d.time) && seek ? action('evidence','回看证据　'+clock(d.time),'play','primary small',d.time) : ''}
      ${changed ? '<small>这是历史指标，重新分析后将采用当前配置。</small>' : ''}
      ${id&&!pending ? `<small>手动复盘使用 Codex 额度，发送${sharedMaterials(ctx.state.settings)}。</small>` : ''}
    </section>`
    $('[data-do=dimensions]',node).onclick=()=>dimensionEditor(ctx,pending ? null : id,i)
    const evidence=$('[data-do=evidence]',node)
    if(evidence) evidence.onclick=()=>seek(d.time)
  }
  node.onclick=e=>{
    const axis=e.target.closest('[data-axis]')
    if(axis) select(Number(axis.dataset.axis))
  }
  node.onkeydown=e=>{
    const axis=e.target.closest('[data-axis]')
    if(!axis || !['Enter',' ','ArrowRight','ArrowLeft'].includes(e.key)) return
    e.preventDefault()
    const i=(Number(axis.dataset.axis)+(e.key==='ArrowRight'?1:e.key==='ArrowLeft'?-1:0)+6)%6
    select(i)
    $('[data-axis="'+i+'"]',node).focus()
  }
  const focus = remembered!=null ? Number(remembered) : dims.findIndex(d=>rank(dims,d)==='提升重点')
  select(Math.max(0,focus < 0 ? dims.findIndex(measured) : focus))
}
