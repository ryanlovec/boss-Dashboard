const path = value => encodeURIComponent(String(value))
const session = id => '/api/sessions/' + path(id)
const anchor = id => '/api/anchors/' + path(id)
const phone = id => '/api/phones/' + path(id)

async function request(url, data, signal) {
  const options = {signal, cache: 'no-store', credentials: 'same-origin', redirect: 'error'}
  if (data !== undefined) {
    options.method = 'POST'
    options.headers = {'X-Boss': '1', 'Content-Type': 'application/json'}
    options.body = JSON.stringify(data)
  }
  let response
  try { response = await fetch(url, options) }
  catch (error) {
    if (signal?.aborted) throw error
    throw new Error('无法连接本地服务，请检查服务是否正在运行')
  }
  const result = await response.json().catch(() => null)
  if (!response.ok || !result) throw new Error(result?.error || '本地服务返回异常，请稍后重试')
  return result
}

function upload(url, data, progress = () => {}) {
  // 与原生端共用二进制上传接口，进度只计算文件本身，不包含表单边界。
  const file = data.get('file')
  if (!file?.size) throw new Error('请选择非空文件')
  const suffix = file.name.match(/\.[^.]+$/)?.[0].toLowerCase() || ''
  const params = new URLSearchParams({suffix})
  for (const field of ['anchor_id','offset']) {
    if (data.has(field)) params.set(field, data.get(field))
  }
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', url + '?' + params)
    xhr.setRequestHeader('X-Boss', '1')
    xhr.setRequestHeader('Content-Type', 'application/octet-stream')
    xhr.responseType = 'json'
    let sent = false
    xhr.upload.onprogress = event => progress(event.loaded, file.size, 'sending')
    xhr.upload.onload = () => {
      sent = true
      progress(file.size, file.size, 'checking')
    }
    xhr.onload = () => {
      if (xhr.status < 200 || xhr.status >= 300 || !xhr.response) {
        reject(new Error(xhr.response?.error || '本机服务未能导入文件，请检查文件后重试'))
        return
      }
      progress(file.size, file.size, 'accepted')
      resolve(xhr.response)
    }
    xhr.onerror = xhr.onabort = xhr.ontimeout = () => reject(new Error(sent
      ? '文件已传完，但未收到确认。请先核对场次档案，避免重复导入。'
      : '上传中断，请检查本机服务后重试'))
    progress(0, file.size, 'sending')
    xhr.send(file)
  })
}

export const api = {
  trainingCatalog: signal => request('/api/training', undefined, signal),
  training: (action, data, signal) => request('/api/training/' + path(action), data, signal),
  state: () => request('/api/state'),
  monitor: enabled => request('/api/monitor', {enabled}),
  update: (id, data) => request(id ? anchor(id) : '/api/anchors', data),
  remove: id => request(anchor(id) + '/delete', {}),
  stop: id => request(anchor(id) + '/stop', {}),
  portal: (id, source, action, match) => request(anchor(id) + '/portals/' + path(source), {action, match}),
  preview: id => anchor(id) + '/preview?t=' + Date.now(),
  settings: data => request('/api/settings', data),
  appUpdate: action => request('/api/update', {action}),
  importVideo: (data, progress) => upload('/api/import', data, progress),
  session: id => request(session(id)),
  analysis: id => request(session(id) + '/analysis'),
  coaching: (id, span) => request(session(id) + '/coaching?span=' + path(span)),
  retry: id => request(session(id) + '/retry', {}),
  sync: id => request(session(id) + '/sync', {}),
  metrics: (id, data, progress) => upload(session(id) + '/metrics', data, progress),
  transcript: (id, data, progress) => upload(session(id) + '/transcript', data, progress),
  note: (id, data) => request(session(id) + '/notes', data),
  video: id => session(id) + '/video',
  clip: (id, start, end) => session(id) + '/clip?' + new URLSearchParams({start, end}),
  export: (id, format) => session(id) + '/export/' + path(format),
  frame: url => {
    const parsed = new URL(url, location.origin)
    return parsed.origin === location.origin && parsed.pathname.startsWith('/api/sessions/') ? parsed.href : ''
  },
  team: days => request('/api/team?days=' + path(days)),
  ask: question => request('/api/ask', {question}),
  phones: () => request('/api/phones'),
  screen: id => phone(id) + '/screen?t=' + Date.now(),
  control: (id, command) => request(phone(id) + '/control', command)
}
