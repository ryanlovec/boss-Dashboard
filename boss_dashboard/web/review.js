import {api} from './api.js'
import {action, tool, esc, date, number, clock, empty, lookup, options, status, $, asText, metrics, stat} from './ui.js'
import {heading} from './views.js'
import {radar} from './radar.js'

function selectSession(s,id) {
  return `<select id="pick" aria-label="切换复盘场次">${options(s.sessions.map(r=>[r.id,lookup(s,r.anchor_id)+'　'+date(r.started_at)+'　#'+r.id]),id)}</select>`
}
function entries(rows) {
  return rows.map(f=>`<article class="finding">
    <div class="actions"><strong>${esc(f.category)}</strong>${Number.isFinite(f.time)?action('seek',clock(f.time),'play','text',f.time):''}</div>
    ${f.quote ? `<blockquote>${esc(f.quote)}</blockquote>` : ''}
    <p>${esc(f.observation)}</p><small>${esc(asText(f.evidence))}</small>
    ${f.suggestion?`<p class="advice">${esc(f.suggestion)}</p>`:''}</article>`).join('')
}
function reportDetails(report) {
  const items=(report.findings || []).map(f=>f.category)
  const sources=report.statistics?.findings || []
  const usage=report.usage
  return `<section class="surface pad report-text">
    <div class="section"><h2>复盘报告</h2><small>${esc(report.source)}</small></div>
    <p>${esc(report.overview || '暂无报告，导入文字稿或经营数据后可重新分析。')}</p>
    ${items.length?entries(report.findings):''}
    ${report.actions?.length ? `<h3>下场行动</h3><ul>${report.actions.map(item=>`<li>${esc(asText(item))}</li>`).join('')}</ul>`:''}
    ${sources.length ? `<details><summary>本地统计 · ${sources.length} 条关联</summary>${entries(sources)}</details>`:''}
    ${report.coverage?`<p class="subtle">${esc(asText(report.coverage))}</p>`:''}
    ${usage ? `<small>输入 ${number(usage.input_tokens)} · 输出 ${number(usage.output_tokens)} 个 Token</small>` : ''}
  </section>`
}

function exportMenu(ctx,id,session) {
  const formats=[['html','网页报告'],['pdf','打印为 PDF'],['docx','Word 文档'],['md','Markdown'],['json','JSON']]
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
  return `<div class="curve-scale"><small>最高 ${stat(key,hi)}</small><small>最低 ${stat(key,lo)}</small></div>
  <div class="curve" tabindex="0" aria-label="时间轴，左右方向键移动五秒">
    <svg viewBox="0 0 1000 120" preserveAspectRatio="none" aria-hidden="true">
      <polyline fill="none" stroke="var(--mint)" stroke-width="1.6" vector-effect="non-scaling-stroke" points="${plotted.map(p=>x(p).toFixed(2)+','+y(p).toFixed(2)).join(' ')}"/>
      ${plotted.length<80 ? plotted.map(p=>`<circle cx="${x(p)}" cy="${y(p)}" r="3" fill="var(--mint)"/>`).join('') : ''}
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
    ${!keys.length ? '<p class="subtle">这个时段缺少前后配对数据，请切换时间窗口或导入经营数据。</p>' :
      `<div class="compare-row labels"><span>指标</span><span>说话前</span><span>说话后</span><span>变化</span></div>
      ${keys.map(k=>{
        const [before,after] = window[k]
        const delta=Number.isFinite(before)&&Number.isFinite(after)?after-before:null
        return `<div class="compare-row"><span>${esc(metrics[k])}</span><button data-do="seek" data-value="${Math.max(0,segment.start-Number(span))}" title="回到前一时段起点">${stat(k,before)}</button><button data-do="seek" data-value="${Number(segment.end)}" title="回到后一时段起点">${stat(k,after)}</button><span class="${delta>0?'up':delta<0?'down':''}">${delta>0?'+':''}${stat(k,delta)}</span></div>`
      }).join('')}<small>点击前后数值回放对应时段。对比话术前后各 ${span} 秒，仅显示有记录的指标。相邻话术的窗口可能重叠。</small>`}`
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
      <div id="radar"></div>${empty('添加场次后，可按六个维度查看优势、短板与原片证据。',action('import','导入本地录像','upload'),'review')}`
    radar(ctx,$('#radar'),[],null)
    return
  }
  view.innerHTML=heading('复盘工作台')+empty('正在读取本场档案…','','clock')
  const data=await api.session(id)
  if(signal.aborted) return
  const r=data.session
  const segments=data.segments||[], frames=data.frames||[], rows=data.metrics||[], report=data.report || {}, notes=data.notes||[]
  const busy=['processing','queued','recording'].includes(r.status)
  const activeMetrics=Object.keys(metrics).filter(k=>rows.some(row=>Number.isFinite(row[k])))
  let duration=Math.max(1,r.summary?.duration||0,rows.at(-1)?.time||0,segments.at(-1)?.end||0,frames.at(-1)?.time||0)
  let current=initial, selected=-1, analysis, span='30', frameIndex=-1
  const summary=Object.keys(metrics).filter(k=>Number.isFinite(r.summary?.[k]))
  const warnings=(report.warnings || []).join('。')
  view.innerHTML=heading('复盘工作台',selectSession(s,id)+tool('reload','刷新场次','refresh')+action('export','导出','download'))+`
    <div class="review-bar"><div class="identity">${status(r.status)}<b>${esc(lookup(s,r.anchor_id))}</b> <small>${date(r.started_at)}</small></div>
      <div class="actions">${!busy ? action('transcript','导入文字稿','file','small')+action('metrics','导入数据','upload','small') : '处理完成后可导入数据'}</div>
    </div>
    ${r.error || warnings ? `<div class="notice">${esc(r.error || warnings)}</div>` : ''}
    <div id="radar"></div>
    ${!s.settings.cloud_enabled ? '<a class="cloud-tip" href="#settings">当前为本地模式。开启云端分析后可生成 AI 六维评估。　去设置 →</a>':''}
    ${summary.length?`<div class="summary-strip">${summary.map(k=>`<div><small>${metrics[k]}</small><b>${stat(k,r.summary[k])}</b></div>`).join('')}</div>`:''}
    <div class="review-grid" id="evidence">
      <section class="surface pad playback">
        <div class="section"><h2>录像回放</h2><div class="actions"><output id="time"></output>
          ${tool('note','添加时间标记','tag')}${r.has_video?tool('clip','导出片段','cut'):''}</div></div>
        ${r.has_video ? `<video controls playsinline preload="metadata" src="${api.video(id)}"></video>` : empty('本场暂无可回放的录像','','video')}
        ${frames.length ? `<div class="frames">${frames.map((f,i)=>`<button data-do="seek" data-value="${Number(f.time)}" data-frame="${i}">
          <img loading="lazy" src="${esc(api.frame(f.url))}" alt=""><span>${clock(f.time)}</span></button>`).join('')}</div>`:''}
        <div class="section"><h3>数据曲线</h3>${activeMetrics.length?`<select id="metric" aria-label="曲线指标">${options(activeMetrics.map(k=>[k,metrics[k]]))}</select>`:''}</div>
        <div id="plot">${activeMetrics.length?'':'<p class="subtle">导入带时间戳的经营数据后，可点击曲线定位录像。</p>'}</div>
        <div id="notes"></div>
      </section>
      <section class="surface pad script">
        <div class="section"><h2>逐句话术</h2><small>${segments.length} 段</small></div>
        ${segments.length ? `<input type="search" id="phrase" placeholder="搜索本场原话" aria-label="搜索本场原话">
        <div class="phrases">${segments.map((t,i)=>`<button data-line="${i}"><time>${clock(t.start)}</time>${esc(t.text)}</button>`).join('')}</div>
        <div class="section"><h3>话术前后对比</h3><select id="window" aria-label="对比时间窗口">${options([5,15,30,60,120,300].map(t=>[t,'前后各 '+t+' 秒']),span)}</select></div>
        <div id="compare"></div>` : empty('暂无文字稿，支持导入 SRT 或带时间戳的 JSON。',busy?'':action('transcript','导入文字稿','file'),'file')}
      </section></div>
      ${reportDetails(report)}`
  const player=$('video',view)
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
  radar(ctx,$('#radar'),report.radar,id,seek,data.previous)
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
  document.addEventListener('session-status',e=>{
    if(e.detail && (e.detail.status!==r.status || e.detail.has_report!==r.has_report) && (!player||player.paused)) reload().catch(failure)
  },{signal})
  view.addEventListener('click',async e=>{
    const line=e.target.closest('[data-line]')
    if(line) return seek(segments[Number(line.dataset.line)].start,false)
    const btn=e.target.closest('[data-do]')
    if(!btn) return
    const {do:key,value}=btn.dataset
    if(key==='seek') seek(Number(value), !btn.closest('.playback'))
    if(key==='export') exportMenu(ctx,id,r)
    if(key==='retry') {
      btn.disabled=true
      try {
        await api.retry(id)
        toast('已提交重新分析')
        await reload()
      } catch(error) {failure(error)}
      finally {btn.disabled=false}
    }
    if(key==='metrics'||key==='transcript') {
      const transcript=key==='transcript'
      pop(transcript?'导入带时间戳的文字稿':'导入经营数据',`<label>${transcript?'SRT 或 JSON 文件':'CSV、XLSX 或 JSONL 文件'}
        <input type="file" name="file" required accept="${transcript?'.srt,.json':'.csv,.xlsx,.jsonl'}"></label>
        ${transcript?'':'<label hidden id="offset-label">第一条互动对应的录像秒数（仅 JSONL，可为负数）<input type="number" name="offset" step="any" value="0" min="-604800" max="604800"></label>'}
        <p class="subtle">${transcript?'JSON 需含 segments 数组，每段含 start、end 和 text。':'时间以录像开始为原点，使用秒数或时分秒。支持在线人数、进场人数、评论、商品点击和支付订单等字段。'}</p>`,'导入',async data=>{
          await api[key](id,data)
          await reload()
          return '已导入'
        })
      if(!transcript) $('#sheet [name=file]').onchange=e=>{
        $('#offset-label').hidden=!e.target.files[0]?.name.toLowerCase().endsWith('.jsonl')
      }
    }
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
