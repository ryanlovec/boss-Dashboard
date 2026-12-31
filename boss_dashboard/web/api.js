const path = value => encodeURIComponent(String(value))
const session = id => '/api/sessions/' + path(id)
const anchor = id => '/api/anchors/' + path(id)
const phone = id => '/api/phones/' + path(id)

async function request(url, data, signal) {
  const options = {signal, cache: 'no-store', credentials: 'same-origin', redirect: 'error'}
  if (data !== undefined) {
    options.method = 'POST'
    options.headers = {'X-Boss': '1'}
    if (data instanceof FormData) options.body = data
    else {
      options.headers['Content-Type'] = 'application/json'
      options.body = JSON.stringify(data)
    }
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

export const api = {
  state: () => request('/api/state'),
  monitor: enabled => request('/api/monitor', {enabled}),
  update: (id, data) => request(id ? anchor(id) : '/api/anchors', data),
  remove: id => request(anchor(id) + '/delete', {}),
  stop: id => request(anchor(id) + '/stop', {}),
  preview: id => anchor(id) + '/preview?t=' + Date.now(),
  settings: data => request('/api/settings', data),
  importVideo: data => request('/api/import', data),
  session: id => request(session(id)),
  analysis: id => request(session(id) + '/analysis'),
  retry: id => request(session(id) + '/retry', {}),
  metrics: (id, data) => request(session(id) + '/metrics', data),
  transcript: (id, data) => request(session(id) + '/transcript', data),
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
