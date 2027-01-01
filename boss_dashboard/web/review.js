import {api} from './api.js'
import {action, tool, icon, esc, date, number, clock, empty, lookup, options, status, $, asText, metrics, stat, sessionBusy, codexReady, codexAccess} from './ui.js'
import {heading, reviewNotice} from './views.js'
import {radar} from './radar.js'
import {commerceReport} from './commerce.js'
import {syncPanel} from './portals.js'
import {coaching,processing} from './coaching.js'

function selectSession(s,id) {
  return `<select id="pick" aria-label="切换复盘场次">${options(s.sessions.map(r=>[r.id,lookup(s,r.anchor_id)+'　'+date(r.started_at)+'　#'+r.id]),id)}</select>`
}
function entries(rows) {
  return rows.map(f=>`<article class="finding">
    <div class="actions"><strong>${esc(f.category)}</strong>${Number.isFinite(f.time)?action('seek',clock(f.time),'play','text',f.time):''}</div>
    ${f.quote ? `<blockquote>${esc(f.quote)}</blockquote>` : ''}
    ${f.observation?`<p>${esc(f.observation)}</p>`:''}
    ${f.suggestion?`<p class="advice">${icon('star',16)}${esc(f.suggestion)}</p>`:''}
    ${f.evidence?`<details><summary>关联证据</summary><p>${esc(asText(f.evidence))}</p></details>`:''}</article>`).join('')
}
function reviewHeader(s,r,report) {
  const busy=sessionBusy(r.status)
  const warnings=r.error || (report.warnings || []).join('。')
  const hint=[]
  if (r.status==='pending_review') {
    if (r.manual_review) hint.push('已提交手动复盘')
    else if (!s.settings.codex_enabled) hint.push('自动复盘已关闭')
  }
  if (!busy && !codexReady(s.health)) hint.push(codexAccess(s.health))
  return `<div class="review-bar"><div class="identity">${status(r.status)}<b>${esc(lookup(s,r.anchor_id))}</b> <time>${date(r.started_at)}</time></div>
    <div class="actions">${!busy ? action('transcript','导入文字稿','file','small')+action('metrics','导入数据','upload','small') : ''}</div>
    </div>
    ${warnings ? `<div class="notice">${esc(warnings)}</div>` : ''}
    ${hint.length ? `<div class="review-hint">${esc(hint.join(' · '))}　<a class="inline-link" href="#settings">复盘设置 →</a></div>` : ''}
    ${report.source==='Codex'&&report.overview?`<button class="review-verdict" data-do="report">
      ${icon('star',22)}<span>${esc(report.overview.split('\n')[0])}</span><b>完整报告 ${icon('right',15)}</b></button>`:''}`
}

function reportDetails(report,r) {
  const sources=report.statistics?.findings || []
  const source=report.source && !['Codex','本地统计'].includes(report.source) ? '历史报告' : report.source
  const findings=report.findings || []
  const sections=[
    ['话术高光',findings.filter(f=>f.kind==='高光')],
    ['改进建议',findings.filter(f=>f.kind==='改进')],
    ['复盘观察',findings.filter(f=>!['高光','改进'].includes(f.kind))]
  ]
  const placeholder=sessionBusy(r.status) ? '正在生成报告…' : '暂无报告，请导入文字稿或经营数据。'
  return `<section class="surface pad report-text">
    <div class="section"><h2>复盘报告</h2><small>${esc(source)}</small></div>
    <p class="overview">${esc(report.overview || placeholder)}</p>
    ${sections.map(([title,rows])=>rows.length ? `<section><h3>${title}</h3>${entries(rows)}</section>` : '').join('')}
    ${report.actions?.length ? `<h3>下场行动</h3><ul>${report.actions.map(item=>`<li>${esc(asText(item))}</li>`).join('')}</ul>`:''}
    ${sources.length ? `<details><summary>本地统计 · ${sources.length} 条关联</summary>${entries(sources)}</details>`:''}
    ${source==='Codex' && report.coverage?`<p class="subtle">${esc(asText(report.coverage))}</p>`:''}
  </section>`
}

function exportMenu(ctx,id,session) {
  const formats=session.has_report ? [['html','网页报告'],['pdf','打印为 PDF'],['docx','Word 文档'],['md','Markdown'],['json','JSON']] : []
  if (session.has_transcript) formats.push(['srt','SRT 字幕'],['txt','纯文字稿'])
  ctx.pop('导出本场',`<div class="export-grid">${formats.map(([key,label])=>
    `<a class="btn" href="${api.export(id,key)}" ${key==='pdf'?'target="_blank" rel="noopener"':'download'}>${esc(label)}</a>`).join('')}</div>`)
}

function samples(rows,key,duration) {
  const points=rows.filter(r=>Number.isFinite(r[key]) && Number.isFinite(r.time))
  if (!points.length) return empty('这个指标暂无可用采样','','pulse')
  let hi=-Infinity,lo=Infinity
  for (const p of points) { hi=Math.max(hi,p[key]); lo=Math.min(lo,p[key]) }
  const span=hi-lo
  const x=p=>Math.max(0,Math.min(p.time/duration,1))*1000
  const y=p=>span?108-98*(p[key]-lo)/span:59
  const plotted=[]
  // 保留每个像素列内的最高点与最低点，避免长场次压缩时丢失峰值。
  let min,max,bucket
  function push() {
    if(!min) return
    plotted.push(...(min===max?[min]:[min,max].sort((a,b)=>a.time-b.time)))
  }
  for (const p of points) {
    if(bucket!==Math.floor(x(p))) {
      push()
      min=max=p
      bucket=Math.floor(x(p))
    } else {
      if(p[key]<min[key]) min=p
      if(p[key]>max[key]) max=p
    }
  }
  push()
  const line=plotted.map(p=>x(p).toFixed(2)+','+y(p).toFixed(2)).join(' ')
  return `<div class="curve-scale"><span>最高 ${stat(key,hi)}</span><span>最低 ${stat(key,lo)}</span></div>
  <div class="curve" tabindex="0" aria-label="时间轴，左右方向键移动五秒">
    <svg viewBox="0 0 1000 120" preserveAspectRatio="none" aria-hidden="true">
      <defs><linearGradient id="curve-fill" x2="0" y2="1"><stop stop-color="var(--accent)" stop-opacity=".3"/><stop offset="1" stop-color="var(--accent)" stop-opacity="0"/></linearGradient></defs>
      <polygon points="${x(plotted[0])},120 ${line} ${x(plotted.at(-1))},120" fill="url(#curve-fill)"/>
      <polyline fill="none" stroke="var(--accent)" stroke-width="1.8" vector-effect="non-scaling-stroke" points="${line}"/>
      ${plotted.length<80 ? plotted.map(p=>`<circle cx="${x(p)}" cy="${y(p)}" r="3" fill="var(--accent)"/>`).join('') : ''}
    </svg><i id="cursor"></i><output></output>
  </div><div class="curve-scale"><small>00:00:00</small><small>${clock(duration)}</small></div>`
}

function comparison(row, span, segment) {
  const window=row?.windows?.[span] || {}
  const keys=Object.keys(metrics).filter(key=>window[key])
  const a=segment?.audio
  const audio = a ? [
    ['语速',a.chars_per_minute,'字或词 / 分'],['前停顿',a.pause_before,'秒'],['平均声级',a.rms_dbfs,'dBFS']
  ].filter(([,v])=>Number.isFinite(v)).map(([k,v,u])=>`<span>${k} ${number(v)} ${u}</span>`).join('') : ''
  return `${segment?`<blockquote>${esc(segment.text)}</blockquote>`:''}
    ${audio?`<div class="audio">${audio}</div>`:''}
    ${!keys.length ? '<p class="missing">缺少配对数据，请切换时间窗口或导入经营数据。</p>' :
      `<div class="compare-row labels"><span>指标</span><span>说话前</span><span>说话后</span><span>变化</span></div>
      ${keys.map(k=>{
        const [before,after] = window[k]
        const delta=Number.isFinite(before)&&Number.isFinite(after)?after-before:null
        return `<div class="compare-row"><span>${esc(metrics[k])}</span><button data-do="seek" data-value="${Math.max(0,segment.start-Number(span))}" title="回到前一时段起点">${stat(k,before)}</button><button data-do="seek" data-value="${Number(segment.end)}" title="回到后一时段起点">${stat(k,after)}</button><span class="${delta>0?'up':delta<0?'down':''}">${delta>0?'+':''}${stat(k,delta)}</span></div>`
      }).join('')}<p class="overlap-note">相邻话术的时间窗口可能重叠。</p>`}`
}

function nearest(rows, time, key='time') {
  let lo=0,hi=rows.length
  while(lo<hi) {
    const mid=(lo+hi)>>1
    if(rows[mid][key]<=time) lo=mid+1
    else hi=mid
  }
  return Math.max(0,lo-1)
}

export async function review(ctx,id,initial) {
  const {view,state:s,signal,navigate,toast,failure,pop,reload}=ctx
  if (!id) {
    view.innerHTML=heading('复盘工作台',action('import','导入录像','upload','primary'))+`
      <div id="radar"></div>`
    radar(ctx,$('#radar'),[],null)
    return
  }
  view.innerHTML=heading('复盘工作台')+empty('正在读取本场档案…','','clock')
  let data=await api.session(id)
  if(signal.aborted) return
  let r=data.session
  const segments=data.segments||[], frames=data.frames||[], rows=data.metrics||[], notes=data.notes||[]
  const activeMetrics=Object.keys(metrics).filter(k=>rows.some(row=>Number.isFinite(row[k])))
  let duration=Math.max(1,r.summary?.duration||0,rows.at(-1)?.time||0,segments.at(-1)?.end||0,frames.at(-1)?.time||0)
  let current=initial, selected=-1, analysis, span='30', frameIndex=-1
  const summary=Object.keys(metrics).filter(k=>Number.isFinite(r.summary?.[k]))
  view.innerHTML=heading('复盘工作台',selectSession(s,id)+tool('reload','刷新场次','refresh')+action('export','导出','download'))+`
    <div id="review-status" aria-live="polite"></div>
    <div id="review-processing"></div>
    <div id="radar"></div>
    ${summary.length?`<div class="summary-strip">${summary.map(k=>`<div class="${k==='gmv'||k==='peak_online'?'key-stat':''}"><small>${metrics[k]}</small><b>${stat(k,r.summary[k])}</b></div>`).join('')}</div>`:''}
    <section class="surface pad coach" id="coach"></section>
    <div class="review-grid" id="evidence">
      <section class="surface pad playback">
        <div class="section"><h2>录像回放</h2><div class="actions"><output id="time"></output>
          ${tool('note','添加时间标记','tag')}${r.has_video?tool('clip','导出片段','cut'):''}</div></div>
        ${r.has_video ? `<video controls playsinline preload="metadata" src="${api.video(id)}"></video>` : empty('本场暂无可回放的录像','','video')}
        ${frames.length ? `<div class="frames">${frames.map((f,i)=>`<button data-do="seek" data-value="${Number(f.time)}" data-frame="${i}">
          <img loading="lazy" src="${esc(api.frame(f.url))}" alt=""><span>${clock(f.time)}</span></button>`).join('')}</div>`:''}
        <div class="section"><h3>数据曲线</h3>${activeMetrics.length?`<select id="metric" aria-label="曲线指标">${options(activeMetrics.map(k=>[k,metrics[k]]))}</select>`:''}</div>
        <div id="plot">${activeMetrics.length?'':'<p class="missing">缺少带时间戳的经营数据。</p>'}</div>
        <div id="notes"></div>
      </section>
      <section class="surface pad script">
        <div class="section"><h2>逐句话术</h2>${segments.length?`<a class="btn text" href="#training/source/${id}">${icon('training')} 用本场作标杆</a>`:''}</div>
        ${segments.length ? `<input type="search" id="phrase" placeholder="搜索本场原话" aria-label="搜索本场原话">
        <div class="phrases">${segments.map((t,i)=>`<button data-line="${i}"><time>${clock(t.start)}</time>${esc(t.text)}</button>`).join('')}</div>
        <div class="section"><h3>话术前后对比</h3><select id="window" aria-label="对比时间窗口">${options([5,15,30,60,120,300].map(t=>[t,'前后各 '+t+' 秒']),span)}</select></div>
        <div id="compare"></div>` : empty('暂无文字稿，可导入 SRT 或 JSON。',action('transcript','导入文字稿','file'),'file')}
      </section></div>
      <div id="session-sync" aria-live="polite"></div>
      <div id="commerce"></div>
      <div id="report" tabindex="-1"></div>`
  const player=$('video',view)
  const coach=coaching($('#coach'),id,ctx,seek)
  processing($('#review-processing'),r.processing)
  const plot=$('#plot')
  $('#pick').onchange=e=>navigate('review/'+e.target.value)
  function compare() {
    if (selected<0) return
    $('#compare').innerHTML=analysis===undefined ? '读取关联数据…' : comparison(analysis[selected],span,segments[selected])
  }
  function sync(t, manual=false) {
    current=Math.max(0,Math.min(t,duration))
    $('#time').textContent=clock(current)
    const cursor=$('#cursor')
    if(cursor) cursor.style.left=current*100/duration+'%'
    if (frames.length) {
      const fi=nearest(frames,current)
      if (fi!==frameIndex || manual) {
        const target=$('[data-frame="'+fi+'"]')
        $('.frames .active')?.classList.remove('active')
        target.classList.add('active')
        $('.frames').scrollLeft=target.offsetLeft-$('.frames').clientWidth/2+target.offsetWidth/2
        frameIndex=fi
      }
    }
    if(segments.length) {
      const i=nearest(segments,current,'start')
      if(selected!==i || manual) {
        selected=i
        $('.phrases .active')?.classList.remove('active')
        const target=$('[data-line="'+i+'"]')
        target.classList.add('active')
        const box=$('.phrases')
        if(!$('#phrase').value && (manual || !box.matches(':hover'))) box.scrollTop=target.offsetTop-box.clientHeight/3
        compare()
      }
    }
  }
  function seek(t, scroll=true) {
    if(player) {
      player.pause()
      player.currentTime=t
    }
    sync(t,true)
    if (scroll) $('#evidence').scrollIntoView({block:'start'})
  }
  function showReport() {
    r=data.session
    const report=data.report || {}
    $('#review-status').innerHTML=reviewHeader(ctx.state,r,report)
    $('[data-do=export]',view).hidden=!r.has_report && !r.has_transcript
    if (!segments.length) $('.script [data-do=transcript]').hidden=sessionBusy(r.status)
    radar(ctx,$('#radar'),report.radar,id,seek,data.previous,r.status,report.skill)
    $('#commerce').innerHTML=commerceReport(report.commerce)
    $('#report').innerHTML=reportDetails(report,r)
  }
  let syncContent
  function showSync(session,items) {
    const content=syncPanel(ctx.state,session,items)
    if (content===syncContent) return
    $('#session-sync').innerHTML=content
    syncContent=content
  }
  showReport()
  showSync(r,data.sync)
  function showNotes() {
    $('#notes').innerHTML=notes.map(n=>`<div>${action('seek',clock(n.time),'tag','text',n.time)}${esc(n.text)}</div>`).join('')
  }
  function curve() {
    if(!activeMetrics.length) return
    const key=$('#metric').value
    plot.innerHTML=samples(rows,key,duration)
    const el=$('.curve',plot)
    if(!el) return
    const time=e=>duration*(e.clientX-el.getBoundingClientRect().left)/el.clientWidth
    el.onclick=e=>seek(time(e),false)
    el.onkeydown=e=>{
      if(['ArrowRight','ArrowLeft'].includes(e.key)) {e.preventDefault(); seek(Math.min(duration,Math.max(0,current+(e.key==='ArrowRight'?5:-5))),false)}
    }
    el.onpointermove=e=>{
      const row=rows[nearest(rows,time(e))]
      $('output',el).textContent=clock(row.time)+'  '+stat(key,row[key])
    }
    el.onpointerleave=()=>$('output',el).textContent=''
  }
  if (player) {
    player.onloadedmetadata=()=>{
      duration=Number.isFinite(player.duration)?player.duration:duration
      curve()
      if (initial) seek(initial)
      else sync(0)
    }
    player.ontimeupdate=()=>sync(player.currentTime)
    player.onerror=()=>toast('录像无法播放，请检查本地文件或编码格式',true)
    signal.addEventListener('abort',()=>{player.pause();player.ontimeupdate=player.onloadedmetadata=player.onerror=null})
  }
  if(activeMetrics.length) $('#metric').onchange=()=>{curve();sync(current)}
  if(segments.length) {
    $('#window').onchange=e=>{span=e.target.value;compare()}
    $('#phrase').oninput=e=>{
      const query=e.target.value.trim().toLowerCase()
      $('.phrases').querySelectorAll('button').forEach((node,i)=>node.hidden=!segments[i].text.toLowerCase().includes(query))
    }
    api.analysis(id).then(items=>{
      if(signal.aborted) return
      analysis=items || []
      compare()
    }).catch(error=>{if(!signal.aborted) $('#compare').textContent=error.message})
  }
  showNotes()
  curve()
  sync(initial,true)
  if (initial && !player) seek(initial)
  ctx.update=async next=>{
    const row=next.sessions.find(item=>item.id===id)
    if(!row) return navigate('sessions')
    processing($('#review-processing',view),row.processing)
    const changed=['status','error','has_report','report_updated','review_batch','manual_review'].some(k=>row[k]!==r[k])
    const accessChanged=next.health.codex_login!==ctx.state.health.codex_login || next.health.codex!==ctx.state.health.codex
    const settingsChanged=JSON.stringify(next.settings)!==JSON.stringify(ctx.state.settings)
    // 本地处理会改动整条时间轴。Codex 只写回报告，回看录像时保留播放、搜索和对比位置。
    const preparing=code=>['recording','queued','processing'].includes(code)
    if ((preparing(r.status) && !preparing(row.status)) || row.has_video!==r.has_video) return reload()
    if (changed) {
      data=await api.session(id)
      if(!signal.aborted) coach.refresh()
    }
    ctx.state=next
    if (signal.aborted) return
    showSync(row,row.sync)
    if (changed || accessChanged || settingsChanged) showReport()
  }
  view.addEventListener('click',async e=>{
    const line=e.target.closest('[data-line]')
    if(line) return seek(segments[Number(line.dataset.line)].start,false)
    const btn=e.target.closest('[data-do]')
    if(!btn) return
    const {do:key,value}=btn.dataset
    if(key==='report') {
      $('#report').focus({preventScroll:true})
      $('#report').scrollIntoView({block:'start'})
    }
    if(key==='seek') seek(Number(value), !btn.closest('.playback'))
    if(key==='export') exportMenu(ctx,id,r)
    if(key==='sync') {
      btn.disabled=true
      try {
        await api.sync(id)
        toast('已提交本场同步')
        await reload(false)
      } catch(error) {failure(error)}
      finally {btn.disabled=false}
    }
    if(key==='retry') {
      btn.disabled=true
      try {
        await api.retry(id)
        toast('已提交本场复盘')
        await reload()
      } catch(error) {failure(error)}
      finally {btn.disabled=false}
    }
    if(key==='metrics'||key==='transcript') supplement(ctx,id,key)
    if(key==='note') {
      const time=current
      pop('添加标记 · '+clock(time),'<label>复盘笔记<textarea name="text" rows="4" required maxlength="1000"></textarea></label>','保存标记',async data=>{
        const text=data.get('text').trim()
        if(!text) throw new Error('请填写笔记')
        await api.note(id,{time,text})
        notes.push({time,text})
        if(!signal.aborted) showNotes()
        return '已保存标记'
      })
    }
    if(key==='clip') {
      pop('导出录像片段',`<div class="split"><label>开始秒数<input type="number" step=".1" min="0" max="${duration}" id="start" value="${Math.max(0,Math.floor(current)-10)}"></label>
        <label>结束秒数<input type="number" step=".1" min="0" max="${duration}" id="end" value="${Math.min(Math.floor(duration*10)/10,Math.ceil(current)+20)}"></label></div>
        <a id="save-clip" class="btn primary" download>下载片段</a>`)
      const update=()=>{
        const start=$('#start').valueAsNumber,end=$('#end').valueAsNumber
        if(start>=0 && end>start && end<=duration && end-start<=600) {
          $('#save-clip').href=api.clip(id,start,end)
          $('#error').textContent=''
        } else {
          $('#save-clip').removeAttribute('href')
          $('#error').textContent='请选择录像时长内的片段，最长 600 秒'
        }
      }
      $('#start').oninput=$('#end').oninput=update
      update()
    }
  },{signal})
}

export function supplement(ctx,id,key) {
  const {pop,reload}=ctx
  const transcript=key==='transcript'
  pop(transcript?'导入带时间戳的文字稿':'导入经营数据',`<label>${transcript?'SRT 或 JSON 文件':'CSV、XLSX 或 JSONL 文件'}
    <input type="file" name="file" required accept="${transcript?'.srt,.json':'.csv,.xlsx,.jsonl'}"></label>
    ${transcript?'':'<label hidden id="offset-label">第一条互动对应的录像秒数（仅 JSONL，可为负数）<input type="number" name="offset" step="any" value="0" min="-604800" max="604800"></label>'}
    <p class="subtle">${transcript?'JSON 需含 segments 数组，每段含 start、end 和 text。':'时间以录像开始为原点，使用秒数或时分秒。表格可填写进场人数、离场人数、商品曝光、商品点击、支付订单、商品名（product）、投流消耗（spend）和投流支付额（ad_gmv）。未知值请留空。'}</p>
    ${reviewNotice(ctx.state.settings)}`,'导入',async (data,form,progress)=>{
      await api[key](id,data,progress)
      try { await reload() }
      catch { return '材料已导入，场次刷新失败，请刷新看台' }
      return '已导入'
    })
  if(!transcript) $('#sheet [name=file]').onchange=e=>{
    $('#offset-label').hidden=!e.target.files[0]?.name.toLowerCase().endsWith('.jsonl')
  }
}
