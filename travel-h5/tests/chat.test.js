import test from 'node:test'
import assert from 'node:assert/strict'
import { mountView, flush, nextTick } from './vueSetup.js'

const { default: Chat } = await import('../src/views/Chat.vue')
const { useChatStore } = await import('../src/stores/chat.js')

async function mountChat(t, context) {
  const requests = []
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    if (url === '/api/travel/chat') {
      requests.push(JSON.parse(options.body))
      return new Response('data: {"type":"chunk","content":"推荐西湖"}\n\ndata: {"type":"done"}\n\n',
        { headers: { 'content-type': 'text/event-stream' } })
    }
    if (url === '/api/chat/sessions/beijing/messages') return Response.json({ data: [
      { role: 'user', content: '北京有哪些景点？', createdAt: '2026-10-14T08:15:11.123' },
      { role: 'ai', content: '推荐天坛', createdAt: '2026-10-14T08:16:09.456' }
    ] })
    return Response.json({ data: { content: [{ sessionId: 'beijing', lastMessage: '推荐天坛' }], number: 0, last: true } })
  })
  await mountView(t, Chat, { path: '/chat', beforeMount() {
    const chat = useChatStore()
    chat.startSession('beijing')
    chat.addMessage('user', '北京有哪些景点？')
    if (context) sessionStorage.setItem('chatContext', context)
  } })
  return { chat: useChatStore(), requests }
}

test('plan consultation starts a separate conversation and follow-ups stay in it', async t => {
  const { chat, requests } = await mountChat(t, '杭州一日游')
  assert.notEqual(requests[0].sessionId, 'beijing')
  assert.deepEqual(chat.messages.map(m => m.content), ['杭州一日游', '推荐西湖'])
  assert.equal(sessionStorage.getItem('chatContext'), null)
  const input = document.querySelector('.chat-input')
  input.value = '怎么去？'
  input.dispatchEvent(new window.Event('input'))
  await nextTick()
  document.querySelector('.send-btn').click()
  await flush()
  assert.deepEqual(requests[1], { sessionId: requests[0].sessionId, message: '怎么去？' })
})

test('replaying a session displays the original times of each message', async t => {
  await mountChat(t)
  document.querySelector('.van-icon-clock-o').click()
  await flush()
  document.querySelector('.history-item').click()
  await flush()
  assert.deepEqual([...document.querySelectorAll('.message-time')].map(el => el.textContent), ['08:15', '08:16'])
})
