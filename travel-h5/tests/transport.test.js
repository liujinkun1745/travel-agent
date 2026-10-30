import test from 'node:test'
import assert from 'node:assert/strict'

async function moduleOrEmpty(path) {
  try { return await import(path) } catch (error) {
    if (error.code === 'ERR_MODULE_NOT_FOUND') return {}
    throw error
  }
}
const sse = await moduleOrEmpty('../src/utils/sse.js')
const lifecycle = await moduleOrEmpty('../src/utils/authSession.js')

function bytes(text, stride = 1) {
  const encoded = new TextEncoder().encode(text)
  return new ReadableStream({ start(controller) {
    for (let n = 0; n < encoded.length; n += stride) controller.enqueue(encoded.slice(n, n + stride))
    controller.close()
  } })
}

test('SSE preserves fragmented UTF-8, CRLF and multiline event data', async () => {
  assert.equal(typeof sse.consumeSSE, 'function', 'shared SSE consumer is required')
  const events = []
  await sse.consumeSSE(bytes(': hello\r\nevent: chunk\r\ndata: {"content":\r\ndata: "北京"}\r\n\r\ndata: {"type":"done"}\n\n'), { mode: 'chat', onEvent: e => events.push(e) })
  assert.deepEqual(events, [{ content: '北京', type: 'chunk' }, { type: 'done' }])
})

test('SSE rejects EOF, empty chat, malformed data and typed server errors', async () => {
  assert.equal(typeof sse.consumeSSE, 'function', 'shared SSE consumer is required')
  for (const text of ['data: {"type":"chunk","content":"partial"}\n\n', 'data: {"type":"done"}\n\n', 'data: broken\n\n']) {
    await assert.rejects(sse.consumeSSE(bytes(text), { mode: 'chat' }))
  }
  await assert.rejects(sse.consumeSSE(bytes('event: error\ndata: {"error":"限流","code":"RATE_LIMIT"}\n\n'), { mode: 'chat' }), e => e.message === '限流' && e.code === 'RATE_LIMIT')
})

test('recommend result is terminal and retains decimal amounts', async () => {
  assert.equal(typeof sse.consumeSSE, 'function', 'shared SSE consumer is required')
  const result = await sse.consumeSSE(bytes('data: {"type":"progress","content":"开始"}\n\ndata: {"type":"result","data":{"success":true,"totalBudget":100.75}}\n\n'), { mode: 'recommend' })
  assert.equal(result.data.totalBudget, 100.75)
  await assert.rejects(sse.consumeSSE(bytes('data: {"type":"done"}\n\n'), { mode: 'recommend' }))
})

test('cancel aborts pending readers and never reports successful completion', async () => {
  assert.equal(typeof sse.consumeSSE, 'function', 'shared SSE consumer is required')
  const controller = new AbortController()
  const pending = sse.consumeSSE(new ReadableStream({ start() {} }), { mode: 'chat', signal: controller.signal })
  controller.abort()
  await assert.rejects(pending, e => e.name === 'AbortError')
})

test('request generations invalidate old work after a new request or auth transition', () => {
  assert.equal(typeof lifecycle.createRequestScope, 'function', 'request lifecycle guard is required')
  const scope = lifecycle.createRequestScope()
  const first = scope.start()
  const next = scope.start()
  assert.equal(first.isCurrent(), false)
  assert.equal(first.signal.aborted, true)
  assert.equal(next.isCurrent(), true)
  lifecycle.invalidateAuth()
  assert.equal(next.isCurrent(), false)
  assert.equal(next.signal.aborted, true)
  scope.dispose()
})
