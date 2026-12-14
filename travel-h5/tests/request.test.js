import test, { afterEach } from 'node:test'
import assert from 'node:assert/strict'
import { createPinia, setActivePinia } from 'pinia'
import { useAuthStore } from '../src/stores/auth.js'
import { useChatStore } from '../src/stores/chat.js'
import { requestJson, requestStream } from '../src/utils/request.js'

const originalFetch = globalThis.fetch
afterEach(() => { globalThis.fetch = originalFetch })
function setup() {
  const storage = () => {
    const values = new Map()
    return { getItem: key => values.get(key) ?? null, setItem: (k, v) => values.set(k, String(v)), removeItem: k => values.delete(k) }
  }
  globalThis.localStorage = storage()
  globalThis.sessionStorage = storage()
  globalThis.window = Object.assign(new EventTarget(), {
    location: { hash: '', reload() {} },
    history: { replaceState(state, title, url) { window.location.hash = url } }
  })
  setActivePinia(createPinia())
  const auth = useAuthStore()
  auth.setAuth('account-a', { userId: 1 })
  const chat = useChatStore()
  chat.addMessage('ai', 'private')
  chat.sessions = [{ sessionId: 'old-session' }]
  sessionStorage.setItem('travelPlan', 'private')
  sessionStorage.setItem('chatContext', 'private')
  return { auth, chat }
}

test('switching accounts in another tab blocks stale favorites even before the storage event', async () => {
  const { chat } = setup()
  localStorage.setItem('user', JSON.stringify({ userId: 2 }))
  localStorage.setItem('token', 'account-b')
  let requests = 0
  globalThis.fetch = async () => { requests++; return Response.json({ code: 200 }) }
  await assert.rejects(requestJson('/favorites', {
    method: 'POST', body: JSON.stringify({ question: '问', answer: chat.messages[0].content })
  }), { name: 'AbortError' })
  assert.equal(requests, 0)
  assert.deepEqual(chat.messages, [])
  assert.equal(localStorage.getItem('token'), 'account-b')
})

test('external logout clears private content and cancels active work without another click', async () => {
  const { auth, chat } = setup()
  globalThis.fetch = async () => new Response(new ReadableStream({ start() {} }), {
    headers: { 'content-type': 'text/event-stream' }
  })
  const pending = requestStream('/travel/chat', { timeout: 1000 }, { mode: 'chat' })
  await Promise.resolve()
  localStorage.removeItem('token')
  localStorage.removeItem('user')
  window.dispatchEvent(Object.assign(new Event('storage'), { key: 'token' }))
  await assert.rejects(pending, { name: 'AbortError' })
  assert.equal(auth.user, null)
  assert.deepEqual(chat.messages, [])
  assert.deepEqual(chat.sessions, [])
  assert.equal(sessionStorage.getItem('travelPlan'), null)
  assert.equal(sessionStorage.getItem('chatContext'), null)
  assert.equal(window.location.hash, '#/login')
})

test('REST 401 and SSE HTTP 401 share logout and private-state cleanup', async () => {
  for (const stream of [false, true]) {
    const { auth, chat } = setup()
    const oldId = chat.sessionId
    globalThis.fetch = async (url, options) => {
      assert.equal(options.headers.get('Authorization'), 'Bearer account-a')
      return Response.json({ code: 401, message: 'expired' }, { status: 401 })
    }
    const pending = stream ? requestStream('/travel/chat', {}, { mode: 'chat' }) : requestJson('/favorites')
    await assert.rejects(pending, error => error.name === 'AbortError')
    assert.equal(auth.isLoggedIn, false)
    assert.deepEqual(chat.messages, [])
    assert.deepEqual(chat.sessions, [])
    assert.notEqual(chat.sessionId, oldId)
    assert.equal(sessionStorage.getItem('travelPlan'), null)
    assert.equal(sessionStorage.getItem('chatContext'), null)
    assert.equal(window.location.hash, '#/login')
  }
})

test('403 preserves login and exposes the actual permission error', async () => {
  const { auth } = setup()
  globalThis.fetch = async () => Response.json({ error: '禁止访问', code: 'FORBIDDEN' }, { status: 403 })
  await assert.rejects(requestJson('/favorites'), error => error.code === 'FORBIDDEN' && error.message === '禁止访问')
  assert.equal(auth.isLoggedIn, true)
})

test('late 401 from account A cannot log out account B', async () => {
  const { auth } = setup()
  let resolve
  globalThis.fetch = () => new Promise(r => { resolve = r })
  const pending = requestJson('/favorites')
  auth.setAuth('account-b', { userId: 2 })
  resolve(Response.json({ code: 401 }, { status: 401 }))
  await assert.rejects(pending, error => error.name === 'AbortError')
  assert.equal(auth.token, 'account-b')
  assert.equal(auth.user.userId, 2)
})

test('timeout aborts a pending stream and reports timeout rather than success', async () => {
  setup()
  globalThis.fetch = async () => new Response(new ReadableStream({ start() {} }), { headers: { 'content-type': 'text/event-stream' } })
  await assert.rejects(requestStream('/travel/chat', { timeout: 10 }, { mode: 'chat' }), error => error.name === 'TimeoutError')
})

test('account switch cancels active SSE and prevents further event callbacks', async () => {
  const { auth } = setup()
  let enqueue
  globalThis.fetch = async () => new Response(new ReadableStream({ start(controller) { enqueue = value => controller.enqueue(new TextEncoder().encode(value)) } }), { headers: { 'content-type': 'text/event-stream' } })
  const events = []
  const pending = requestStream('/travel/chat', {}, { mode: 'chat', onEvent: event => {
    events.push(event.content)
    auth.setAuth('account-b', { userId: 2 })
  } })
  await Promise.resolve()
  enqueue('data: {"type":"chunk","content":"first"}\n\ndata: {"type":"chunk","content":"late"}\n\ndata: {"type":"done"}\n\n')
  await assert.rejects(pending, error => error.name === 'AbortError')
  assert.deepEqual(events, ['first'])
})
