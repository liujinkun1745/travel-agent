// Blank lines terminate events; multiple data fields form one JSON value.
export async function consumeSSE(body, { mode, onEvent = () => {}, signal } = {}) {
  if (!body) throw new Error('服务器未返回数据流')
  const reader = body.getReader()
  const decoder = new TextDecoder('utf-8', { fatal: true })
  let buffer = ''
  let data = []
  let eventType = ''
  let terminal
  let content = ''
  const abort = () => { reader.cancel().catch(() => {}) }
  signal?.addEventListener('abort', abort, { once: true })
  const checkAbort = () => {
    if (signal?.aborted) throw signal.reason || new DOMException('请求已取消', 'AbortError')
  }
  async function line(value) {
    if (value === '') {
      if (!data.length) { eventType = ''; return }
      let event
      try { event = JSON.parse(data.join('\n')) }
      catch { throw new Error('服务器返回了无效的流数据') }
      if (!event || typeof event !== 'object' || Array.isArray(event)) throw new Error('无效的事件数据')
      event.type = event.type || eventType
      data = []
      eventType = ''
      checkAbort()
      if (event.type === 'error') {
        const error = new Error(event.error || event.message || 'AI 服务请求失败')
        error.code = event.code
        throw error
      }
      if (event.type === 'chunk' && typeof event.content === 'string') content += event.content
      if (event.type === 'done' && mode === 'chat') {
        if (!content.trim()) throw new Error('AI 未返回有效回复，请重试')
        terminal = event
      }
      if (event.type === 'result' && mode === 'recommend') {
        if (!event.data || event.data.success === false) throw new Error(event.data?.error || '行程生成失败')
        terminal = event
      }
      await onEvent(event)
      return
    }
    if (value.startsWith(':')) return
    const colon = value.indexOf(':')
    const field = colon === -1 ? value : value.slice(0, colon)
    let fieldValue = colon === -1 ? '' : value.slice(colon + 1)
    if (fieldValue.startsWith(' ')) fieldValue = fieldValue.slice(1)
    if (field === 'data') data.push(fieldValue)
    if (field === 'event') eventType = fieldValue
  }
  try {
    while (!terminal) {
      checkAbort()
      const { done, value } = await reader.read()
      checkAbort()
      buffer += done ? decoder.decode() : decoder.decode(value, { stream: true })
      let match
      while (!terminal && (match = /\r\n|\r|\n/.exec(buffer))) {
        if (!done && match[0] === '\r' && match.index === buffer.length - 1) break
        const value = buffer.slice(0, match.index)
        buffer = buffer.slice(match.index + match[0].length)
        await line(value)
      }
      if (done) break
    }
    checkAbort()
    if (!terminal) throw new Error('响应中断，未收到完成事件，请重试')
    return terminal
  } finally {
    signal?.removeEventListener('abort', abort)
    await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}
