import {api} from './api.js'
import {$, action, date, esc, toggle} from './ui.js'

const stages = {
  off:'自动升级已关闭，仍可手动检查和安装。', idle:'等待检查更新', checking:'正在检查更新…',
  current:'已是最新版本', available:'发现新版本', planning:'Codex 正在准备升级…',
  downloading:'正在下载更新…', verifying:'正在校验更新…', preparing:'正在准备安装…',
  waiting:'等待录制和复盘结束后重启', installing:'正在安装更新…', error:'更新失败，请重新检查。',
  unsupported:'请使用打包的 macOS 应用进行升级。'
}

export function updateSettings(ctx) {
  const panel=$('#app-update',ctx.view)
  panel.innerHTML=`<h2>应用更新</h2>
    <label class="setting">Codex 自动升级${toggle('auto_update','Codex 自动升级',false)}</label>
    <small class="guide">开启后每 30 分钟检查一次 GitHub。仅在发现新版本且校验通过后调用一次 Codex，消耗少量额度。录制或复盘期间会推迟重启。</small>
    <div class="versions"></div>
    <p role="status"></p>
    <div class="actions download"><progress max="100" aria-label="下载更新"></progress><small></small></div>
    <div class="actions commands">${action('app-update','立即检查','refresh','small','check')}
      ${action('app-update','安装更新',null,'small primary','install')}</div>`
  const enabled=$('input',panel)
  const check=$('[data-value=check]',panel)
  const install=$('[data-value=install]',panel)
  const status=$('[role=status]',panel)
  let sending=false

  function refresh(info={}) {
    const stage=info.supported ? info.stage : 'unsupported'
    const supported=stage!=='unsupported'
    const busy=sending || !['off','idle','current','available','error'].includes(stage)
    enabled.checked=!!info.enabled
    enabled.disabled=check.disabled=install.disabled=busy
    $('.guide',panel).hidden=$('.commands',panel).hidden=!supported
    install.hidden=stage!=='available'
    $('.versions',panel).innerHTML=`
      ${info.current ? `<small>当前版本　${esc(info.current)}</small>` : ''}
      ${info.latest && info.latest!==info.current ? `<small>最新版本　${esc(info.latest)}</small>` : ''}
      ${info.checked ? `<small>上次检查　${date(info.checked)}</small>` : ''}`
    status.textContent=info.message || stages[stage]
    status.classList.toggle('row-error',stage==='error')
    $('.download',panel).hidden=stage!=='downloading'
    if (stage==='downloading') {
      $('progress',panel).value=info.progress
      $('.download small',panel).textContent=info.progress+'%'
    }
  }
  async function send(command) {
    if (sending || enabled.disabled) return
    sending=true
    enabled.disabled=check.disabled=install.disabled=true
    try {
      await api.appUpdate(command)
      await ctx.reload(false)
    } catch(error) { ctx.failure(error) }
    finally {
      sending=false
      refresh(ctx.state.update)
    }
  }
  enabled.onchange=()=>send(enabled.checked?'enable':'disable')
  check.onclick=()=>send('check')
  install.onclick=()=>send('install')
  refresh(ctx.state.update)
  return refresh
}
